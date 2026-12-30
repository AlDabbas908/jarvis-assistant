"""Playing something in the Spotify app: "play some Drake", "play my gym playlist on Spotify".

There is no Spotify sign-in to set up. It uses the app's own quick search (Ctrl+K), where Shift+Enter
plays the first result, and reads the window's title, which shows the song, to see what came on.
A playlist, album or artist given by its Spotify address ("Gym spotify:playlist:...") is that exact one:
its page is opened and its own Play button pressed.
One of the user's own playlists is found by name in the library the app shows (see playlists.py), before
anything is searched for. Asking for a playlist never plays a song that only sounds like it.
"""
from __future__ import annotations

import re
import time
from contextlib import contextmanager
from pathlib import Path

from .. import slow_internet
from ..commands import without_here
from . import playlists
from .pc import IS_WINDOWS, ActionError, _to_front

IDLE = re.compile(r"spotify( (premium|free))?", re.I)  # the title when nothing is playing

_PLAY = re.compile(r"(?:play|put on|stick on)(?: me)? (?P<what>.+?)(?P<where> (?:on|in|from) (?:my )?spotify)?", re.I)
_NOT_MUSIC = re.compile(r"\b(youtube|videos?|movie|film|episode|netflix|game|games|chess|with me|again|next|previous|last|it|that|this|and|then|"
                        r"pause|on the tv|trailer|twitch|chrome)\b", re.I)

# How, where or whether to play it, which isn't part of a name: "Drake but quietly", "Drake on my phone".
_NOT_ITS_NAME = re.compile(r"\b(?:but|quietly|softly|loudly|(?:on|from) my (?:phone|iphone|mac|laptop|computer|ipad|tablet)|if (?:nothing|there's|it's|you)|unless|for (?:a bit|a while|(?:about )?(?:\w+ ){1,3}(?:minutes?|hours?)|(?:half )?an hour)|until|in the background|instead)\b", re.I)

# Said in full, these are something else to play or to put on, and hardly ever a song.
_ELSE = re.compile(r"(?:(?:a|another|the|some|my) )?(?:round of .+|trivia(?: .+)?|quiz(?: .+)?|charades|(?:twenty|20) questions|voice ?mails?|recordings?|.+ recording|voice (?:notes?|messages?)|"
                   r"(?:first|second|third|fourth|fifth|other) one|message from .+)|from (?:the )?(?:beginning|start|where .+)|against (?:me|you)|as (?:white|black)|"
                   r"(?:the )?(?:subtitles|captions|kettle|heating|tv|telly|do not disturb|night light|airplane mode|full ?screen|other screen|(?:dark|light|focus|silent|quiet|night) mode)", re.I)

_ADDRESS = re.compile(r"(?:spotify:|https://open\.spotify\.com/(?:intl-\w+/)?)(?P<kind>playlist|album|artist)[:/](?P<id>[A-Za-z0-9]{22})\b\S*")

# Prefixes are shared with the song menus and queue (spotify_app.py).
PLAY_BUTTON = r"^(?:Play|Reproducir|Lire|Écouter|Abspielen|Wiedergeben|Riproduci|Tocar|Reproduzir|تشغيل)\s+"
MORE_BUTTON = (r"^(?:More options for|Más opciones para|Más opciones de|Plus d['’]options pour|Weitere Optionen für|Mehr Optionen für|"
               r"Altre opzioni per|Mais opções para|Mais opções de|المزيد من الخيارات لـ?)\s*")
_LIBRARY_NAME = r"^(?:Your Library|Tu biblioteca|Bibliothèque|Votre Bibliothèque|Deine Bibliothek|La tua libreria|Sua Biblioteca|A tua biblioteca|مكتبتك)$"

# Presses the page's Play button through Windows' accessibility tools, so no key or click can land elsewhere.
# The button is the one named like the page's own "More options for ..." button.
_PRESS = """
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$want = '{name}'
$row = '{row}'
$auto = [Windows.Automation.AutomationElement]
$window = $auto::FromHandle([IntPtr]{window})
$buttons = New-Object Windows.Automation.PropertyCondition($auto::ControlTypeProperty, [Windows.Automation.ControlType]::Button)
if ($row) {{
  $found = $null
  $still = 0; $last = ''
  foreach ($try in 1..200) {{
    $grid = $window.FindAll('Descendants', (New-Object Windows.Automation.PropertyCondition($auto::ControlTypeProperty, [Windows.Automation.ControlType]::DataGrid))) |
      Where-Object {{ $_.Current.AutomationId -eq 'library' -or $_.Current.Name -match '{library}' }} | Select-Object -First 1
    if (-not $grid) {{ if ($try -gt 15) {{ break }}; Start-Sleep -Milliseconds 300; continue }}
    $rows = @($grid.FindAll('Descendants', $buttons))
    $found = $rows | Where-Object {{ $_.Current.Name -cmatch ('^' + [regex]::Escape($row) + '{kind}') }} | Select-Object -First 1
    if ($found) {{ break }}
    if ($try -eq 1) {{ foreach ($up in 1..20) {{ $first = $rows[0].Current.Name; {show_first}; Start-Sleep -Milliseconds 100
      $rows = @($grid.FindAll('Descendants', $buttons)); if ($rows[0].Current.Name -eq $first) {{ break }} }} }}
    elseif ($rows) {{ if ($rows[-1].Current.Name -eq $last) {{ $still++ }} else {{ $still = 0 }}
      if ($still -ge 4) {{ break }}
      $last = $rows[-1].Current.Name; $rows[-1].GetCurrentPattern([Windows.Automation.ScrollItemPattern]::Pattern).ScrollIntoView(); Start-Sleep -Milliseconds 100 }}
  }}
  if (-not $found) {{ "gone"; exit }}
  $found.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
}}
foreach ($try in 1..20) {{
  $all = @($window.FindAll('Descendants', $buttons))
  $names = @($all | Where-Object {{ $_.Current.Name -match '{more}' }} | ForEach-Object {{ $_.Current.Name -replace '{more}', '' }})
  foreach ($b in $all) {{
    $n = $b.Current.Name
    $pause = '^(?:Pause|Pausar|Mettre en pause|Anhalten|Pausieren|Metti in pausa|إيقاف مؤقت) '
    $on = $n -match $pause
    if (-not $on -and $n -notmatch '{play}') {{ continue }}
    $page = $n -replace $pause, '' -replace '{play}', ''
    if ($names -notcontains $page -or ($want -and $page -ne $want)) {{ continue }}
    if (-not $on) {{ $b.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke() }}
    "pressed"; exit
  }}
  Start-Sleep -Milliseconds 300
}}
"""

_SHOW_FIRST = "$rows[0].GetCurrentPattern([Windows.Automation.ScrollItemPattern]::Pattern).ScrollIntoView()"

# Reads the rows of "Your Library" at the side of the app, going down the list and back up. The app only
# holds the rows near the ones showing, and while other windows cover it the list doesn't move at all:
# "whole" is printed first when every row was read.
_LIBRARY = """
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$auto = [Windows.Automation.AutomationElement]
$window = $auto::FromHandle([IntPtr]{window})
$kind = {{ param($t) New-Object Windows.Automation.PropertyCondition($auto::ControlTypeProperty, $t) }}
$buttons = & $kind ([Windows.Automation.ControlType]::Button)
$grids = & $kind ([Windows.Automation.ControlType]::DataGrid)
foreach ($try in 1..15) {{
  $grid = $window.FindAll('Descendants', $grids) | Where-Object {{ $_.Current.AutomationId -eq 'library' -or $_.Current.Name -match '{library}' }} | Select-Object -First 1
  if ($grid) {{ break }}
  Start-Sleep -Milliseconds 300
}}
if (-not $grid) {{ exit }}
$seen = New-Object System.Collections.Specialized.OrderedDictionary
$still = 0
foreach ($step in 1..200) {{
  $rows = @($grid.FindAll('Descendants', $buttons)); $before = $seen.Count
  foreach ($r in $rows) {{ $seen[$r.Current.Name] = 1 }}
  if ($seen.Count -eq $before) {{ $still++ }} else {{ $still = 0 }}
  if ($still -ge 3 -or -not $rows) {{ break }}
  $rows[-1].GetCurrentPattern([Windows.Automation.ScrollItemPattern]::Pattern).ScrollIntoView()
  Start-Sleep -Milliseconds 100
}}
$count = $grid.GetCurrentPattern([Windows.Automation.GridPattern]::Pattern).Current.RowCount
if ($seen.Count -ge 0.9 * $count) {{ "whole" }}
$seen.Keys
$still = 0; $last = ''
foreach ($step in 1..200) {{
  $rows = @($grid.FindAll('Descendants', $buttons)); if (-not $rows) {{ break }}
  if ($rows[0].Current.Name -eq $last) {{ $still++ }} else {{ $still = 0 }}
  if ($still -ge 4) {{ break }}
  $last = $rows[0].Current.Name
  {show_first}
  if ($rows[0].Current.Name -eq @($seen.Keys)[0]) {{ break }}
  Start-Sleep -Milliseconds 100
}}
"""


_PLAYLIST = re.compile(r"(?:play|put on|stick on|start|put)(?: me)? (?P<what>(?:[^,;]+ )?playlist(?: (?:called|named) [^,;]+)?)(?: on)?(?: (?:on|in|from) (?:my )?spotify)?", re.I)


def wanted(text: str) -> str | None:
    """What to play for a plain "play ...", or None if it may not be music."""
    text = without_here(text)
    if (m := _PLAYLIST.fullmatch(text.strip(" .!?"))) and not re.search(r"\b(?:and|then|youtube)\b", m["what"], re.I):
        return m["what"]
    m = _PLAY.fullmatch(text.strip())
    if not m or len(m["what"].split()) > 10 or len(m["what"].split()) > 1 and _NOT_ITS_NAME.search(m["what"]) or (not m["where"] and (_NOT_MUSIC.search(m["what"]) or _ELSE.fullmatch(m["what"].strip(" .")))):
        return None
    what = re.sub(r"^(?:some|a bit of|a little|the song|the album|the artist|songs? by|music by|(?:some|something) by) ", "", m["what"], flags=re.I)
    what = re.sub(r"^(?:songs?|music|something) by ", "", what, flags=re.I)
    if re.fullmatch(r"(the |my |some )?(music|songs?|tracks?|spotify|something|anything|a song)", what, re.I):
        return None  # just carry on with whatever was playing
    return what.strip(" .") or None


def _windows() -> list[tuple[int, str]]:
    """(handle, title) of Spotify's visible windows."""
    import ctypes
    from ctypes import wintypes

    import psutil

    pids = {p.pid for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower() == "spotify.exe"}
    user32, out = ctypes.WinDLL("user32"), []
    kind = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [kind, wintypes.LPARAM]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]

    def each(window, _):
        owner, title = wintypes.DWORD(), ctypes.create_unicode_buffer(300)
        user32.GetWindowThreadProcessId(window, ctypes.byref(owner))
        if owner.value in pids and user32.IsWindowVisible(window) and user32.GetWindowTextW(window, title, 300):
            out.append((window, title.value))
        return True
    user32.EnumWindows(kind(each), 0)
    return out


def _in_front() -> int:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32")
    user32.GetForegroundWindow.restype = wintypes.HWND
    return user32.GetForegroundWindow() or 0


@contextmanager
def out_of_the_way():
    """Spotify only takes keys, and shows some of its buttons, while it is in front. Afterwards the window the
    user was in is put back there, and Spotify is minimised again if it was."""
    front, mine = _in_front(), _windows()
    away = [w for w, _ in mine if _minimised(w)]
    try:
        yield
    finally:
        spotify = {w for w, _ in _windows()}
        if front and front not in spotify and _in_front() != front:
            _to_front(front)
        for w in away:
            if w in spotify and not _minimised(w) and _in_front() != w:
                _minimise(w)


def _minimised(window: int) -> bool:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32")
    user32.IsIconic.argtypes = [wintypes.HWND]
    return bool(user32.IsIconic(window))


def _minimise(window: int):
    import win32con
    import win32gui

    win32gui.ShowWindow(window, win32con.SW_SHOWMINNOACTIVE)


_UNSEEN = re.compile(r"nothing started|couldn't (?:read your Spotify|find its Play|open the song's menu)|isn't showing me its controls|didn't (?:show|say)|no radio|no song on|can't change shuffle|won't turn")
SIGNED_OUT = "Spotify looks signed out. Open it and sign in, then ask me again."
NOT_ENGLISH = "Spotify isn't in English. I couldn't recognise its controls. Check that the app is open and try again."


def trouble() -> str:
    """Why nothing works in Spotify, as far as its own settings tell, in words for the user. "" if they show nothing wrong."""
    from ..welcome.places import Spotify

    app = Spotify()
    if app.kept() and not app.signed():
        return SIGNED_OUT
    language = app.language() or _windows_language()
    return NOT_ENGLISH if language and not language.lower().startswith("en") else ""


def _windows_language() -> str:
    """What Windows is shown in, such as "en" or "ar", which Spotify goes by unless it was told otherwise. "" if that can't be told."""
    import ctypes
    import locale

    try:
        return locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage(), "")
    except (AttributeError, OSError):
        return ""


@contextmanager
def explained():
    """What went wrong in Spotify, said as what is behind it where that can be seen. A question of his, or a song that isn't there, stays as it is."""
    try:
        yield
    except ActionError as e:
        why = trouble() if _UNSEEN.search(str(e)) else ""
        if why:
            print(f"[spotify] {e}")
            raise ActionError(why) from e
        raise


def play(pc, what: str, hint: bool = False) -> str:
    """Play what was asked for, leaving the user in the window they were in."""
    if not IS_WINDOWS:
        raise ActionError("I can only do that on Windows.")
    with slow_internet.waiting(), explained(), out_of_the_way():
        return _play(pc, what, hint)


def _play(pc, what: str, hint: bool = False) -> str:
    """Play the best match for `what`. Returns what to say. hint: the user spoke of a playlist, though `what` doesn't."""
    if (exact := _ADDRESS.search(what)):
        return _play_exactly(pc, exact, _ADDRESS.sub("", what).strip(" ,.-"))
    if (mine := _own_playlist(pc, what, hint)):
        return _play_mine(pc, mine)
    before = next((t for _, t in _windows()), "")
    started = not before
    pc.open("Spotify")  # also brings it to the front when it is running
    for _ in range(100 if started else 30):
        time.sleep(0.2)
        if _in_front() in {w for w, _ in _windows()}:
            break
    else:
        raise ActionError("Spotify didn't come to the front, so I haven't typed anything.")
    if started:
        time.sleep(4)  # it takes a moment to be ready for keys
    front = _in_front()

    def keys(do, *args):
        if _in_front() != front:  # never type a song name into someone's chat
            raise ActionError("Another window came to the front, so I stopped.")
        do(*args)
    keys(pc.press, "ctrl+k")
    time.sleep(0.5)
    keys(pc.press, "ctrl+a")
    keys(pc.type_text, what)
    time.sleep(1.5)  # the results come from the internet
    keys(pc.press, "shift+enter")
    time.sleep(0.3)
    if _in_front() == front:
        pc.press("esc")  # or the search box stays over the app
    for _ in range(25):
        time.sleep(0.2)
        now = next((t for w, t in _windows() if w == front), "")
        if now and now != before and not IDLE.fullmatch(now):
            return f"Playing {_spoken(now)}."
    if before and not IDLE.fullmatch(before):
        return f"I asked Spotify for {what}, but it's still on {_spoken(before)}."
    raise ActionError(f"I searched Spotify for {what}, but nothing started playing.")


def _window(pc) -> int:
    """Spotify's window, starting the app if it isn't running."""
    if not _windows():
        pc.open("Spotify")
    for _ in range(100):
        if (found := _windows()):
            return found[0][0]
        time.sleep(0.2)
    raise ActionError("Spotify didn't open.")


def _library(pc, forward: bool = False) -> tuple[list[str], bool]:
    """(the user's playlists, whether that is all of them). forward: bring Spotify to the front to see them all."""
    if forward:
        _bring_forward(pc)
    rows = pc._powershell(_LIBRARY.format(window=int(_window(pc)), show_first=_SHOW_FIRST, library=_LIBRARY_NAME), 40).splitlines()
    names = playlists.names_in(rows)
    if rows and rows[0].strip() == "whole":
        playlists.save(_kept(pc), names)
        return names, True
    known = playlists.load(_kept(pc))  # only ever saved whole
    return list(dict.fromkeys(names + known)), bool(known)


def _bring_forward(pc):
    pc.open("Spotify")
    for _ in range(25):
        time.sleep(0.2)
        if _in_front() in {w for w, _ in _windows()}:
            time.sleep(0.5)  # it draws the list again
            return


def _kept(pc):
    beside = getattr(pc, "cache_file", None)
    return beside.with_name(".jarvis_playlists.json") if isinstance(beside, Path) else None


def _own_playlist(pc, what: str, hint: bool = False) -> str | None:
    """The user's playlist called that. None: search for it instead, which is never done for "my ... playlist"."""
    asked = playlists.says_playlist(what)
    if asked:
        what = re.sub(r"^(?:(?:some|a few|any) )?(?:music|songs?|tunes|tracks|something) (?:from|off|on|in) (?=(?:my|the|our) )", "", what, flags=re.I)
    name, known = playlists.bare(what), playlists.load(_kept(pc))
    if asked and not name:
        raise ActionError("Which playlist?")
    exact = lambda names: next((n for n in names if playlists.likeness(name, n) == 1.0), None)
    if (found := exact(known)):
        return found
    if known and not (asked or hint):
        return None  # a song or an artist, most likely
    names, whole = _library(pc)
    if not whole and not exact(names) and not (asked or hint):  # never read before; searching brings it forward too
        names, whole = _library(pc, forward=True)
    if (found := exact(names)) or not (asked or hint):
        return found
    found, either = playlists.find(name, names)
    if not whole or (not found and not either):  # a better one may be further down
        names = _library(pc, forward=True)[0]
        found, either = playlists.find(name, names)
    if found or not asked:
        return found
    if either:
        raise ActionError(f"Which playlist: {', '.join(either[:3])}?" if len(either) != 2 else f"Which playlist: {either[0]} or {either[1]}?")
    if not names:
        raise ActionError("I couldn't read your Spotify library, so I haven't played anything.")
    near = playlists.nearest(name, names)
    raise ActionError(f"I can't find a playlist called {name} in your Spotify library.{f' The closest is {near}.' if near else ''}")


def _play_mine(pc, name: str) -> str:
    before = next((t for _, t in _windows()), "")
    window = _window(pc)
    return _press_play(pc, window, name, name, before, row=name)


def _play_exactly(pc, address: re.Match, name: str) -> str:
    before = next((t for _, t in _windows()), "")
    pc._start(f"spotify:{address['kind']}:{address['id']}")
    for _ in range(100):
        time.sleep(0.2)
        if (found := _windows()):
            break
    else:
        raise ActionError("Spotify didn't open.")
    if not name:
        time.sleep(2)  # with no name to look for, let the page before it go
    called = name or f"that {address['kind']}"
    return _press_play(pc, found[0][0], name, called, before)


def _quoted(s: str) -> str:
    """For between single quotes in PowerShell, which takes curly quotes for quotes too."""
    return re.sub("['\u2018\u2019\u201a\u201b]", lambda m: m[0] * 2, s)


def _press_play(pc, window: int, name: str, called: str, before: str, row: str = "", wait: int = 35) -> str:
    labels = dict(library=_LIBRARY_NAME, kind=playlists.ROW_KIND, more=_quoted(MORE_BUTTON), play=PLAY_BUTTON)
    script = _PRESS.format(name=_quoted(name), row=_quoted(row), window=int(window), show_first=_SHOW_FIRST, **labels)
    did = pc._powershell(script, 40)
    if "pressed" not in did:  # out of sight, or not drawn, while the app is covered or minimised
        _bring_forward(pc)
        did = pc._powershell(script, 40)
    if "gone" in did:
        _library(pc)  # renamed or removed since it was last read
        raise ActionError(f"{called} isn't in your Spotify library any more.")
    if "pressed" not in did:
        raise ActionError(f"I opened {called} in Spotify, but couldn't find its Play button.")
    for i in range(wait):
        time.sleep(0.2)
        if i == 12 and IDLE.fullmatch(next((t for w, t in _windows() if w == window), "")):
            pc._powershell(_PRESS.format(name=_quoted(name), row="", window=int(window), show_first=_SHOW_FIRST, **labels), 25)  # the press didn't take
        now = next((t for w, t in _windows() if w == window), "")
        if now and now != before and not IDLE.fullmatch(now):
            return f"Playing {called}, starting with {_spoken(now)}."
    if before and not IDLE.fullmatch(before):
        return f"Playing {called}."  # the song that was on is in it too
    raise ActionError(f"I pressed Play on {called}, but nothing started.")


def _spoken(title: str) -> str:
    """ "Drake - Passionfruit" -> "Passionfruit by Drake". """
    artist, _, song = title.partition(" - ")
    return f"{song} by {artist}" if song else title
