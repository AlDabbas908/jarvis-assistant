"""Works the Spotify app for dj.py, by pressing its own buttons through Windows' accessibility tools.

Nothing is clicked or typed, so nothing can land in another app, and Spotify can stay where it is.
What is on comes from the bar at the bottom, which names the song even while it is paused.
"""
from __future__ import annotations

import json
import re
import subprocess
import time
from difflib import SequenceMatcher
from urllib.parse import quote

from .. import slow_internet
from .music import MORE_BUTTON, PLAY_BUTTON, _bring_forward, _in_front, _minimised, _own_playlist, _press_play, _quoted, _window, _windows, explained, out_of_the_way
from .pc import ActionError

# Controls without an id. Keep the actual label (including the song name) for the exact match when the menu opens.
_LABELS = {
    "bar": r"^(?:Now playing bar|Barra de reproducción|Barre de lecture|Wiedergabeleiste|Barra di riproduzione|Barra de reprodução|شريط التشغيل الآن|شريط التشغيل)$",
    "playing": r"(?:Now playing|Sonando|En reproducción|Reproduciendo|Lecture en cours|Aktuelle Wiedergabe|Läuft gerade|In riproduzione|Tocando agora|Em reprodução|قيد التشغيل الآن|يتم التشغيل الآن)",
    "queue": r"^(?:Queue|Cola(?: de reproducción)?|File d['’]attente|Warteschlange|Coda|Fila(?: de reprodução)?|قائمة الانتظار)$",
    "shuffle": r"shuffle|aleatori[ao]|riproduzione casuale|aléatoire|zufallswiedergabe|aleatóri[ao]|عشوائي",
    "enable": r"^(?:Enable Shuffle|Activar (?:la )?(?:reproducción )?aleatori[ao]|Activer (?:la )?lecture aléatoire|Shuffle aktivieren|Zufallswiedergabe aktivieren|Attiva (?:la )?riproduzione casuale|Ativar (?:a )?(?:reprodução )?aleatóri[ao]|تفعيل التشغيل العشوائي|تشغيل عشوائي)",
    "more": MORE_BUTTON, "play": PLAY_BUTTON,
    "enqueue": r"^(?:Add to queue|Añadir a la cola|Agregar a la cola|Ajouter à la file d['’]attente|In die Warteschlange|Zur Warteschlange hinzufügen|Aggiungi alla coda|Adicionar à fila|إضافة إلى قائمة الانتظار)$",
    "queued": r"^(?:Added to queue|Añadid[ao] a la cola|Se agregó a la cola|Ajouté à la file d['’]attente|Zur Warteschlange hinzugefügt|Aggiunt[ao] alla coda|Adicionad[ao] à fila|تمت الإضافة إلى قائمة الانتظار)$",
    "like": r"(?:Add to Liked Songs|Añadir a Tus me gusta|Guardar en Tus me gusta|Ajouter aux Titres likés|Zu Lieblingssongs hinzufügen|Aggiungi ai brani che ti piacciono|Adicionar às músicas curtidas|إضافة إلى الأغاني التي أعجبتك)$",
    "unlike": r"(?:Remove from Liked Songs|Quitar de Tus me gusta|Eliminar de Tus me gusta|Retirer des Titres likés|Aus Lieblingssongs entfernen|Rimuovi dai brani che ti piacciono|Remover das músicas curtidas|إزالة من الأغاني التي أعجبتك)$",
    "to_list": r"^(?:Add to playlist|Añadir a (?:una )?(?:lista|playlist)|Agregar a playlist|Ajouter à (?:une )?(?:la )?playlist|Zu Playlist hinzufügen|Aggiungi alla playlist|Adicionar (?:à|a uma) playlist|إضافة إلى قائمة تشغيل)$",
    "new_list": r"^(?:New playlist|Nueva (?:lista|playlist)|Nouvelle playlist|Neue Playlist|Nuova playlist|Nova playlist|قائمة تشغيل جديدة)$",
    "find_list": r"^(?:Find a playlist|Buscar (?:una )?(?:lista|playlist)|Rechercher une playlist|Playlist suchen|Cerca una playlist|Buscar playlist|العثور على قائمة تشغيل)$",
    "added": r"^(?:Added to|Añadid[ao] a|Se agregó a|Ajouté à|Hinzugefügt zu|Aggiunt[ao] a|Adicionad[ao] (?:a|à)|تمت الإضافة إلى) ",
    "cancel": r"^(?:Don['’]t add|No añadir|No agregar|Ne pas ajouter|Nicht hinzufügen|Non aggiungere|Não adicionar|عدم الإضافة)$",
    "radio": r"^(?:Go to song radio|Ir a (?:la )?radio de la canción|Accéder à la radio du titre|Zum Song-Radio|Vai alla radio del brano|Ir para a rádio da música|الانتقال إلى راديو الأغنية)$",
    "results": r"^(?:All songs for|Todas las canciones (?:para|de)|Tous les titres pour|Alle Songs für|Tutti i brani per|Todas as músicas para|كل الأغاني لـ?)",
}
_BY = r"(?:by|de|par|von|di|por|بواسطة|لـ)"

# Shared by every script: finding things in the window by what they are and are called.
_START = """
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$auto = [Windows.Automation.AutomationElement]; $types = [Windows.Automation.ControlType]
$window = $auto::FromHandle([IntPtr]{window})
function All($in, $type) {{ @($in.FindAll('Descendants', (New-Object Windows.Automation.PropertyCondition($auto::ControlTypeProperty, $types::$type)))) }}
function One($in, $type, $like, $id) {{
  $all = @(All $in $type)
  if ($id) {{ $found = $all | Where-Object {{ $_.Current.AutomationId -eq $id }} | Select-Object -First 1; if ($found) {{ return $found }} }}
  $all | Where-Object {{ $_.Current.Name -match $like }} | Select-Object -First 1
}}
function Named($in, $type, $name) {{ All $in $type | Where-Object {{ $_.Current.Name -ceq $name }} | Select-Object -First 1 }}
function Wait($in, $type, $like, $tries = 15, $id) {{ foreach ($i in 1..$tries) {{ $x = One $in $type $like $id; if ($x) {{ return $x }}; Start-Sleep -Milliseconds 200 }} }}
function Press($x) {{ $x.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke() }}
function Flip($x) {{ $x.GetCurrentPattern([Windows.Automation.TogglePattern]::Pattern).Toggle() }}
function IsOn($x) {{ $x.GetCurrentPattern([Windows.Automation.TogglePattern]::Pattern).Current.ToggleState -eq 'On' }}
function Out($o) {{ ConvertTo-Json -Compress -Depth 4 -InputObject $o; exit }}
$bar = Wait $window 'Group' '{bar}' 15 'now-playing-bar'
if (-not $bar) {{ Out @{{ error = 'hidden' }} }}
$prefix = '^{playing} *: *'
$song = One $bar 'Group' $prefix
$on = if ($song) {{ $song.Current.Name -replace $prefix, '' }} else {{ '' }}
"""

_SHUFFLE = """
$b = One $bar 'Button' '{shuffle}' 'control-button-shuffle'
if (-not $b -or -not $b.Current.IsEnabled) {{ Out @{{ error = 'no shuffle' }} }}
$off = {{ $b.Current.Name -match '{enable}' }}
$was = & $off
foreach ($press in 1..2) {{  # turning it off can go by way of smart shuffle
  if ((& $off) -ne ${want}) {{ break }}
  $name = $b.Current.Name; Press $b
  foreach ($i in 1..15) {{ Start-Sleep -Milliseconds 200; $b = One $bar 'Button' '{shuffle}' 'control-button-shuffle'; if ($b.Current.Name -ne $name) {{ break }} }}
}}
Out @{{ was = -not $was; now = -not (& $off) }}
"""

# The menu of the song that is on is in the queue's panel. It is opened if it isn't, and closed again afterwards.
_THIS_SONG = """
$q = One $bar 'CheckBox' '{queue}' 'control-button-queue'; if (-not $q) {{ $q = One $bar 'Button' '{queue}' 'control-button-queue' }}
if (-not $q -or -not $on) {{ Out @{{ error = 'nothing on' }} }}
$panel = IsOn $q
if (-not $panel) {{ Flip $q; Start-Sleep -Milliseconds 400 }}
function Row {{ $g = Wait $window 'DataGrid' '^{playing}$'; if ($g) {{ Wait $g 'Button' '{more}' }} }}
function Tidy {{ if (-not $panel) {{ $q = One $bar 'CheckBox' '{queue}' 'control-button-queue'; if (-not $q) {{ $q = One $bar 'Button' '{queue}' 'control-button-queue' }}; if (IsOn $q) {{ Flip $q }} }} }}
"""

# A song in the results of a search, by the name of its own menu's button.
_FOUND_SONG = """
function Row {{ foreach ($i in 1..10) {{ $x = Named $window 'Button' '{row}'; if ($x) {{ return $x }}; Start-Sleep -Milliseconds 200 }} }}
function Tidy {{ }}
$on = '{row}' -replace '{more}', ''
"""

_MENU = """
function Menu {{ foreach ($i in 1..3) {{ $r = Row; if ($r) {{ try {{ $r.GetCurrentPattern([Windows.Automation.ExpandCollapsePattern]::Pattern).Expand() }} catch {{}}
  if (Wait $window 'MenuItem' '{enqueue}' 8) {{ return $true }} }} }} }}
function Shut {{ foreach ($i in 1..4) {{
  if (-not (One $window 'MenuItem' '{enqueue}')) {{ return }}
  # Its button can say it is closed while it is open. Collapse fails then, and Expand is a press that closes it.
  try {{ $x = (Row).GetCurrentPattern([Windows.Automation.ExpandCollapsePattern]::Pattern)
    if ($x.Current.ExpandCollapseState -eq 'Collapsed') {{ $x.Expand() }} else {{ $x.Collapse() }} }} catch {{}}
  foreach ($j in 1..6) {{ Start-Sleep -Milliseconds 100; if (-not (One $window 'MenuItem' '{enqueue}')) {{ return }} }} }}
  $script:left = $true }}
function Done($o) {{ if (-not $left) {{ Tidy }}; $o.on = $on; $o.left = [bool]$left; Out $o }}
$left = $false
$song = (Row).Current.Name -replace '{more}', ''
if (-not (Menu)) {{ Done @{{ error = 'no menu' }} }}
"""

_LIKE = """
$add = One $window 'MenuItem' '{like}'
if (-not $add) {{ $had = [bool](One $window 'MenuItem' '{unlike}'); Shut; Done @{{ did = $(if ($had) {{ 'already' }} else {{ 'unsure' }}) }} }}
Press $add
Start-Sleep -Milliseconds 900
$ok = (Menu) -and (Wait $window 'MenuItem' '{unlike}' 5); Shut
Done @{{ did = $(if ($ok) {{ 'added' }} else {{ 'unsure' }}) }}
"""

_UNLIKE = """
$less = One $window 'MenuItem' '{unlike}'
if (-not $less) {{ $gone = [bool](One $window 'MenuItem' '{like}'); Shut; Done @{{ did = $(if ($gone) {{ 'already' }} else {{ 'unsure' }}) }} }}
Press $less
Start-Sleep -Milliseconds 900
$ok = (Menu) -and (Wait $window 'MenuItem' '{like}' 5); Shut
Done @{{ did = $(if ($ok) {{ 'removed' }} else {{ 'unsure' }}) }}
"""

# Spotify's messages stay up a while, so only one that wasn't there before counts.
_NOTED = """
function Notes($text) {{ @(All $window 'Text' | Where-Object {{ $_.Current.Name.TrimEnd('.') -match $text }} | ForEach-Object {{ $_.GetRuntimeId() -join '.' }}) }}
"""

_QUEUE = _NOTED + """
$before = Notes '{queued}'
Press (One $window 'MenuItem' '{enqueue}')
$did = 'unsure'
foreach ($i in 1..15) {{ Start-Sleep -Milliseconds 200; if (Notes '{queued}' | Where-Object {{ $before -notcontains $_ }}) {{ $did = 'added'; break }} }}
Done @{{ did = $did }}
"""

_ADD = _NOTED + """
$list = '{playlist}'
$notice = '{added}' + [regex]::Escape($list) + '$'
$before = Notes $notice
(One $window 'MenuItem' '{to_list}').GetCurrentPattern([Windows.Automation.ExpandCollapsePattern]::Pattern).Expand()
$menu = Wait $window 'MenuItem' '{new_list}'
function Mine {{ $all = @(All $window 'Menu' | Where-Object {{ $_.Current.Name -match '{to_list}' }}); if ($all) {{ Named $all[-1] 'MenuItem' $list }} }}
$item = $null
foreach ($i in 1..8) {{ $item = Mine; if ($item) {{ break }}; Start-Sleep -Milliseconds 150 }}
if ($menu -and -not $item) {{  # further down than the menu shows
  try {{ (One $window 'Edit' '{find_list}').GetCurrentPattern([Windows.Automation.ValuePattern]::Pattern).SetValue($list) }} catch {{}}
  foreach ($i in 1..10) {{ Start-Sleep -Milliseconds 200; $item = Mine; if ($item) {{ break }} }}
}}
if (-not $item) {{ Shut; Done @{{ error = 'not theirs' }} }}
Press $item
$did = 'unsure'
foreach ($i in 1..15) {{
  Start-Sleep -Milliseconds 200
  $no = One $window 'Button' '{cancel}'
  if ($no) {{ Press $no; $did = 'already'; break }}
  if (Notes $notice | Where-Object {{ $before -notcontains $_ }}) {{ $did = 'added'; break }}
}}
Done @{{ did = $did }}
"""

_RADIO = """
$go = One $window 'MenuItem' '{radio}'
if (-not $go) {{ Shut; Done @{{ error = 'no radio' }} }}
Press $go
Start-Sleep -Milliseconds 600
Done @{{ did = 'opened'; song = $song }}
"""

# For a second or so after the page's title has changed, its "Songs" link still goes to the search before. So the link's own address is checked.
_RESULTS = """
$letters = {{ param($s) ($s -replace '[^\\p{{L}}\\p{{N}}]', '').ToLower() }}
$query = & $letters '{query}'
function Tab {{ foreach ($x in (All $window 'Hyperlink')) {{
  try {{ $to = $x.GetCurrentPattern([Windows.Automation.ValuePattern]::Pattern).Current.Value }} catch {{ continue }}
  if ($to -match '/search/(.+)/tracks' -and (& $letters ([uri]::UnescapeDataString($matches[1]))) -eq $query) {{ return $x }} }} }}
$tab = $null
foreach ($i in 1..40) {{ $tab = Tab; if ($tab) {{ break }}; Start-Sleep -Milliseconds 200 }}
if (-not $tab) {{ Out @{{ rows = @() }} }}
Press $tab
foreach ($i in 1..40) {{
  $grid = All $window 'DataGrid' | Where-Object {{ $_.Current.Name -match '{results}' -and (& $letters ([uri]::UnescapeDataString($_.Current.Name) -replace '{results}', '')) -eq $query }} | Select-Object -First 1
  $rows = if ($grid) {{ @(All $grid 'Button' | Where-Object {{ $_.Current.Name -match '{more}' }} | Select-Object -First 8 | ForEach-Object {{ $_.Current.Name }}) }}
  if ($rows) {{ break }}
  if ($i % 8 -eq 0) {{ $tab = Tab; if ($tab) {{ Press $tab }} }}  # the page was still changing
  Start-Sleep -Milliseconds 200
}}
Out @{{ rows = @($rows) }}
"""

# The queue's panel is opened if it isn't, and closed again afterwards.
_NEXT = """
$q = One $bar 'CheckBox' '{queue}' 'control-button-queue'; if (-not $q) {{ $q = One $bar 'Button' '{queue}' 'control-button-queue' }}
if (-not $q) {{ Out @{{ error = 'no queue' }} }}
$open = IsOn $q
if (-not $open) {{ Flip $q; Start-Sleep -Milliseconds 400 }}
$rows = @(); $from = ''
foreach ($i in 1..15) {{
  $pane = One $window 'Pane' '{queue}' 'queue-panel'
  if ($pane) {{
    $from = (All $pane 'Text' | Where-Object {{ $_.Current.Name -match '^next from' }} | Select-Object -First 1).Current.Name
    foreach ($g in (All $pane 'DataGrid' | Where-Object {{ $_.Current.Name -notmatch '^{playing}$' }})) {{
      foreach ($r in (All $g 'TreeItem' | Select-Object -First 3)) {{
        $rows += @{{ list = $g.Current.Name; song = $r.Current.Name; play = [string](One $r 'Button' '{play}').Current.Name }} }} }}
    if ($rows) {{ break }} }}
  Start-Sleep -Milliseconds 200
}}
if (-not $open) {{ Flip $q }}
Out @{{ on = $on; from = [string]$from; rows = @($rows) }}
"""


@slow_internet.waiting()
def _run(pc, script: str, **fill) -> dict:
    window = _window(pc)
    labels = {key: _quoted(pattern) for key, pattern in _LABELS.items()}
    full = (_START + script).format(window=int(window), **labels, **fill)
    for again in (False, True):
        # Only the search script reads without pressing a button. A lost reply to
        # Add or Queue doesn't mean that Spotify didn't act on it.
        try:
            out = pc._powershell(full, 12 if script == _RESULTS else 40).strip()
        except (OSError, ActionError) as e:
            if isinstance(e, ActionError) and not isinstance(e.__cause__, subprocess.TimeoutExpired):
                raise
            if not again and script == _RESULTS and (slow_internet.transient(e) or isinstance(e.__cause__, subprocess.TimeoutExpired)):
                continue
            raise ActionError("Spotify isn't answering just now.") from None
        try:
            got = json.loads(out.splitlines()[-1]) if out else {}
        except ValueError:
            got = {}
        if got and got.get("error") != "hidden":
            return got
        if not got and script != _RESULTS:
            break
        if not again:
            _bring_forward(pc)  # now and then it shows Windows none of its controls
    raise ActionError("Spotify isn't showing me its controls just now. Try again in a minute.")


def do(pc, what: str, text: str = "", to: str = "") -> str:
    """One of dj.WHAT. A press brings Spotify forward by itself, so what was in front is put back there."""
    with slow_internet.waiting(), explained(), out_of_the_way():
        return {"shuffle": lambda: _shuffle(pc, text), "next": lambda: _next(pc), "like": lambda: _like(pc), "unlike": lambda: _unlike(pc, text), "queue": lambda: _queue(pc, text),
                "add": lambda: _add(pc, text, to), "similar": lambda: _similar(pc)}[what]()


def _menu(pc, script: str, row: str = "", **fill) -> dict:
    """Do something from a song's own menu: the one that is on, or `row` of the search results."""
    if _minimised(_window(pc)):  # its menus don't open then
        _bring_forward(pc)
    got = _run(pc, (_FOUND_SONG if row else _THIS_SONG) + _MENU + script, row=_quoted(row), **{k: _quoted(v) for k, v in fill.items()})
    if got.get("left") and _in_front() in {w for w, _ in _windows()}:
        pc.press("esc")  # the menu wouldn't close by itself
    if got.get("error") == "nothing on":
        raise ActionError("There's no song on in Spotify.")
    if got.get("error") == "no menu":
        raise ActionError("I couldn't open the song's menu in Spotify.")
    return got


def _like(pc) -> str:
    got = _menu(pc, _LIKE)
    song = on_now(got["on"])
    if got["did"] == "unsure":
        raise ActionError(f"I tried to like {song}, but Spotify didn't show that it worked.")
    return f"{song} is already in your Liked Songs." if got["did"] == "already" else f"Added {song} to your Liked Songs."


def _unlike(pc, song: str) -> str:
    """Take back a like. Another song may be on by now, so then this one is looked up."""
    name = song.rpartition(" by ")[0] or song
    on = next((t for _, t in _windows()), "")  # "Artist - Song" while it plays
    row = "" if on.lower().endswith(f"- {name.lower()}") else _find(pc, song, sure=True)
    got = _menu(pc, _UNLIKE, row)
    if got["did"] == "unsure":
        raise ActionError(f"I tried to take {song} out of your Liked Songs, but Spotify didn't show that it worked.")
    return f"{song} {'was already' if got['did'] == 'already' else 'is'} out of your Liked Songs."


def _add(pc, text: str, to: str) -> str:
    playlist = _own_playlist(pc, f"{to} playlist")
    row = _find(pc, text, sure=True) if text else ""
    got = _menu(pc, _ADD, row, playlist=playlist)
    song = on_now(got["on"])
    if got.get("error"):
        raise ActionError(f"Spotify won't let me add to {playlist}. It may be someone else's playlist.")
    if got["did"] == "unsure":
        raise ActionError(f"I tried to add {song} to {playlist}, but Spotify didn't say it worked.")
    return f"{song} is already in {playlist}." if got["did"] == "already" else f"Added {song} to {playlist}."


def _queue(pc, text: str) -> str:
    if not text:
        raise ActionError("Which song?")
    got = _menu(pc, _QUEUE, _find(pc, text))
    song = on_now(got["on"])
    if got["did"] == "unsure":
        raise ActionError(f"I tried to queue {song}, but Spotify didn't say it worked.")
    return f"Queued {song}."


def _similar(pc) -> str:
    before = next((t for _, t in _windows()), "")
    got = _menu(pc, _RADIO)
    if got.get("error"):
        raise ActionError("Spotify has no radio for this song.")
    # It usually starts with the same song, so there is no other title to wait long for.
    return _press_play(pc, _window(pc), f"{got['song']} Radio", f"more like {on_now(got['on'])}", before, wait=15)


def _find(pc, asked: str, sure: bool = False) -> str:
    """The search results' row for a song, as its menu's button is called. sure: for a change that is kept, only one that is really alike."""
    query = re.sub(r" by (?=\S)", " ", asked)
    pc._start(f"spotify:search:{quote(query)}")
    time.sleep(1)
    rows = _run(pc, _RESULTS, query=_quoted(query)).get("rows") or []
    best = pick(asked, rows)
    if not best:
        raise ActionError(f"I can't find {asked} on Spotify.")
    if sure and _alike(asked, best) < 0.6:
        raise ActionError(f"I can't find {asked} on Spotify, so I haven't added anything. The closest is {on_now(_title(best))}.")
    return best


def _title(row: str) -> str:
    return re.sub(MORE_BUTTON, "", row, flags=re.I)


def _alike(asked: str, row: str) -> float:
    clean = lambda s: " ".join(re.findall(r"\w+", re.sub(r"\((?:feat|with|ft)[^)]*\)", "", s.lower())))
    name = _title(row)
    song, _, by = _split(name)
    said, _, artist = asked.rpartition(" by ")
    ratio = lambda a, b: SequenceMatcher(None, clean(a), clean(b)).ratio()
    whole = ratio(asked, song or name)
    if not said:
        return whole
    return max(whole, 0.6 * ratio(said, song) + 0.4 * max(ratio(artist, a) for a in by.split(", ")))


def pick(asked: str, rows: list[str]) -> str | None:
    """The row that was meant. Spotify's own order decides between ones as alike, as the best known comes first."""
    return max(rows, key=lambda r: round(_alike(asked, r), 1), default=None)


def _shuffle(pc, how: str) -> str:
    want = how.strip().lower() != "off"
    got = _run(pc, _SHUFFLE, want=str(want).lower())
    if got.get("error"):
        raise ActionError("I can't change shuffle on what's playing.")
    if got["now"] != want:
        raise ActionError(f"I tried, but Spotify's shuffle won't turn {'on' if want else 'off'}.")
    return f"Shuffle is {'already ' if got['was'] == want else ''}{'on' if want else 'off'}."


def _next(pc) -> str:
    got = _run(pc, _NEXT)
    rows = got.get("rows") or []
    if got.get("error") or not rows:
        return "There's nothing next in Spotify." if not got.get("error") else "I couldn't open Spotify's queue."
    said = [_song(r) for r in rows[:3]]
    return f"Next is {said[0]}." + (f" Then {' and '.join(said[1:])}." if said[1:] else "")


def _song(row: dict) -> str:
    song = str(row.get("song") or "")
    play = re.sub(PLAY_BUTTON, "", str(row.get("play") or ""), flags=re.I)
    match = re.fullmatch(rf"{re.escape(song)} {_BY} (.+)", play, re.I)
    by = match[1] if match else ""
    return f"{song} by {_artists(by)}" if by else song


def _artists(names: str) -> str:
    first, *rest = [n.strip() for n in names.split(", ")]
    return f"{first} and {rest[0]}" if len(rest) == 1 else first


def _split(said: str):
    if " by " in said:
        return said.rpartition(" by ")
    m = re.fullmatch(rf"(.+) ({_BY}) (.+)", said, re.I)
    return m.groups() if m else ("", "", said)


def on_now(said: str) -> str:
    """ "Nights by Frank Ocean" from the bar's "Now playing: Nights by Frank Ocean"."""
    song, by, artists = _split(said)
    return f"{song} by {_artists(artists)}" if by else re.sub(r"\s+", " ", said).strip()
