"""Works the Spotify app for dj.py, by pressing its own buttons through Windows' accessibility tools.

Nothing is clicked or typed, so nothing can land in another app, and Spotify can stay where it is.
What is on comes from the bar at the bottom, which names the song even while it is paused.
"""
from __future__ import annotations

import json
import re
import time
from difflib import SequenceMatcher
from urllib.parse import quote

from .music import _bring_forward, _in_front, _minimised, _own_playlist, _press_play, _quoted, _window, _windows, explained, out_of_the_way
from .pc import ActionError

# Shared by every script: finding things in the window by what they are and are called.
_START = """
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$auto = [Windows.Automation.AutomationElement]; $types = [Windows.Automation.ControlType]
$window = $auto::FromHandle([IntPtr]{window})
function All($in, $type) {{ @($in.FindAll('Descendants', (New-Object Windows.Automation.PropertyCondition($auto::ControlTypeProperty, $types::$type)))) }}
function One($in, $type, $like) {{ All $in $type | Where-Object {{ $_.Current.Name -match $like }} | Select-Object -First 1 }}
function Named($in, $type, $name) {{ All $in $type | Where-Object {{ $_.Current.Name -ceq $name }} | Select-Object -First 1 }}
function Wait($in, $type, $like, $tries = 15) {{ foreach ($i in 1..$tries) {{ $x = One $in $type $like; if ($x) {{ return $x }}; Start-Sleep -Milliseconds 200 }} }}
function Press($x) {{ $x.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke() }}
function Flip($x) {{ $x.GetCurrentPattern([Windows.Automation.TogglePattern]::Pattern).Toggle() }}
function IsOn($x) {{ $x.GetCurrentPattern([Windows.Automation.TogglePattern]::Pattern).Current.ToggleState -eq 'On' }}
function Out($o) {{ ConvertTo-Json -Compress -Depth 4 -InputObject $o; exit }}
$bar = Wait $window 'Group' '^Now playing bar$'
if (-not $bar) {{ Out @{{ error = 'hidden' }} }}
$song = One $bar 'Group' '^Now playing: '
$on = if ($song) {{ $song.Current.Name.Substring(13) }} else {{ '' }}
"""

_SHUFFLE = """
$b = One $bar 'Button' 'shuffle'
if (-not $b -or -not $b.Current.IsEnabled) {{ Out @{{ error = 'no shuffle' }} }}
$off = {{ $b.Current.Name -match '^Enable Shuffle' }}
$was = & $off
foreach ($press in 1..2) {{  # turning it off can go by way of smart shuffle
  if ((& $off) -ne ${want}) {{ break }}
  $name = $b.Current.Name; Press $b
  foreach ($i in 1..15) {{ Start-Sleep -Milliseconds 200; $b = One $bar 'Button' 'shuffle'; if ($b.Current.Name -ne $name) {{ break }} }}
}}
Out @{{ was = -not $was; now = -not (& $off) }}
"""

# The menu of the song that is on is in the queue's panel. It is opened if it isn't, and closed again afterwards.
_THIS_SONG = """
$q = One $bar 'CheckBox' '^Queue$'; if (-not $q) {{ $q = One $bar 'Button' '^Queue$' }}
if (-not $q -or -not $on) {{ Out @{{ error = 'nothing on' }} }}
$panel = IsOn $q
if (-not $panel) {{ Flip $q; Start-Sleep -Milliseconds 400 }}
function Row {{ $g = Wait $window 'DataGrid' '^Now playing$'; if ($g) {{ Wait $g 'Button' '^More options for ' }} }}
function Tidy {{ if (-not $panel) {{ $q = One $bar 'CheckBox' '^Queue$'; if (-not $q) {{ $q = One $bar 'Button' '^Queue$' }}; if (IsOn $q) {{ Flip $q }} }} }}
"""

# A song in the results of a search, by the name of its own menu's button.
_FOUND_SONG = """
function Row {{ foreach ($i in 1..10) {{ $x = Named $window 'Button' '{row}'; if ($x) {{ return $x }}; Start-Sleep -Milliseconds 200 }} }}
function Tidy {{ }}
$on = '{row}'.Substring(17)
"""

_MENU = """
function Menu {{ foreach ($i in 1..3) {{ $r = Row; if ($r) {{ try {{ $r.GetCurrentPattern([Windows.Automation.ExpandCollapsePattern]::Pattern).Expand() }} catch {{}}
  if (Wait $window 'MenuItem' '^Add to queue$' 8) {{ return $true }} }} }} }}
function Shut {{ foreach ($i in 1..4) {{
  if (-not (One $window 'MenuItem' '^Add to queue$')) {{ return }}
  # Its button can say it is closed while it is open. Collapse fails then, and Expand is a press that closes it.
  try {{ $x = (Row).GetCurrentPattern([Windows.Automation.ExpandCollapsePattern]::Pattern)
    if ($x.Current.ExpandCollapseState -eq 'Collapsed') {{ $x.Expand() }} else {{ $x.Collapse() }} }} catch {{}}
  foreach ($j in 1..6) {{ Start-Sleep -Milliseconds 100; if (-not (One $window 'MenuItem' '^Add to queue$')) {{ return }} }} }}
  $script:left = $true }}
function Done($o) {{ if (-not $left) {{ Tidy }}; $o.on = $on; $o.left = [bool]$left; Out $o }}
$left = $false
$song = (Row).Current.Name -replace '^More options for ', ''
if (-not (Menu)) {{ Done @{{ error = 'no menu' }} }}
"""

_LIKE = """
$add = One $window 'MenuItem' 'Add to Liked Songs$'
if (-not $add) {{ $had = [bool](One $window 'MenuItem' 'Remove from Liked Songs$'); Shut; Done @{{ did = $(if ($had) {{ 'already' }} else {{ 'unsure' }}) }} }}
Press $add
Start-Sleep -Milliseconds 900
$ok = (Menu) -and (Wait $window 'MenuItem' 'Remove from Liked Songs$' 5); Shut
Done @{{ did = $(if ($ok) {{ 'added' }} else {{ 'unsure' }}) }}
"""

_UNLIKE = """
$less = One $window 'MenuItem' 'Remove from Liked Songs$'
if (-not $less) {{ $gone = [bool](One $window 'MenuItem' 'Add to Liked Songs$'); Shut; Done @{{ did = $(if ($gone) {{ 'already' }} else {{ 'unsure' }}) }} }}
Press $less
Start-Sleep -Milliseconds 900
$ok = (Menu) -and (Wait $window 'MenuItem' 'Add to Liked Songs$' 5); Shut
Done @{{ did = $(if ($ok) {{ 'removed' }} else {{ 'unsure' }}) }}
"""

# Spotify's messages stay up a while, so only one that wasn't there before counts.
_NOTED = """
function Notes($text) {{ @(All $window 'Text' | Where-Object {{ $_.Current.Name.TrimEnd('.') -ceq $text }} | ForEach-Object {{ $_.GetRuntimeId() -join '.' }}) }}
"""

_QUEUE = _NOTED + """
$before = Notes 'Added to queue'
Press (One $window 'MenuItem' '^Add to queue$')
$did = 'unsure'
foreach ($i in 1..15) {{ Start-Sleep -Milliseconds 200; if (Notes 'Added to queue' | Where-Object {{ $before -notcontains $_ }}) {{ $did = 'added'; break }} }}
Done @{{ did = $did }}
"""

_ADD = _NOTED + """
$list = '{playlist}'
$before = Notes "Added to $list"
(Named $window 'MenuItem' 'Add to playlist').GetCurrentPattern([Windows.Automation.ExpandCollapsePattern]::Pattern).Expand()
$menu = Wait $window 'MenuItem' '^New playlist$'
function Mine {{ $all = @(All $window 'Menu' | Where-Object {{ $_.Current.Name -ceq 'Add to playlist' }}); if ($all) {{ Named $all[-1] 'MenuItem' $list }} }}
$item = $null
foreach ($i in 1..8) {{ $item = Mine; if ($item) {{ break }}; Start-Sleep -Milliseconds 150 }}
if ($menu -and -not $item) {{  # further down than the menu shows
  try {{ (One $window 'Edit' '^Find a playlist$').GetCurrentPattern([Windows.Automation.ValuePattern]::Pattern).SetValue($list) }} catch {{}}
  foreach ($i in 1..10) {{ Start-Sleep -Milliseconds 200; $item = Mine; if ($item) {{ break }} }}
}}
if (-not $item) {{ Shut; Done @{{ error = 'not theirs' }} }}
Press $item
$did = 'unsure'
foreach ($i in 1..15) {{
  Start-Sleep -Milliseconds 200
  $no = Named $window 'Button' "Don't add"
  if ($no) {{ Press $no; $did = 'already'; break }}
  if (Notes "Added to $list" | Where-Object {{ $before -notcontains $_ }}) {{ $did = 'added'; break }}
}}
Done @{{ did = $did }}
"""

_RADIO = """
$go = One $window 'MenuItem' '^Go to song radio$'
if (-not $go) {{ Shut; Done @{{ error = 'no radio' }} }}
Press $go
Start-Sleep -Milliseconds 600
Done @{{ did = 'opened'; song = $song }}
"""

# For a second or so after the page's title has changed, its "Songs" link still goes to the search before. So the link's own address is checked.
_RESULTS = """
$letters = {{ param($s) ($s -replace '[^\\p{{L}}\\p{{N}}]', '').ToLower() }}
$query = & $letters '{query}'
$want = 'allsongsfor' + $query
function Tab {{ foreach ($x in (All $window 'Hyperlink' | Where-Object {{ $_.Current.Name -eq 'Songs' }})) {{
  $to = $x.GetCurrentPattern([Windows.Automation.ValuePattern]::Pattern).Current.Value
  if ($to -match '/search/(.+)/tracks' -and (& $letters ([uri]::UnescapeDataString($matches[1]))) -eq $query) {{ return $x }} }} }}
$tab = $null
foreach ($i in 1..40) {{ $tab = Tab; if ($tab) {{ break }}; Start-Sleep -Milliseconds 200 }}
if (-not $tab) {{ Out @{{ rows = @() }} }}
Press $tab
foreach ($i in 1..40) {{
  $grid = All $window 'DataGrid' | Where-Object {{ (& $letters ([uri]::UnescapeDataString($_.Current.Name))) -eq $want }} | Select-Object -First 1
  $rows = if ($grid) {{ @(All $grid 'Button' | Where-Object {{ $_.Current.Name -match '^More options for ' }} | Select-Object -First 8 | ForEach-Object {{ $_.Current.Name }}) }}
  if ($rows) {{ break }}
  if ($i % 8 -eq 0) {{ $tab = Tab; if ($tab) {{ Press $tab }} }}  # the page was still changing
  Start-Sleep -Milliseconds 200
}}
Out @{{ rows = @($rows) }}
"""

# The queue's panel is opened if it isn't, and closed again afterwards.
_NEXT = """
$q = One $bar 'CheckBox' '^Queue$'; if (-not $q) {{ $q = One $bar 'Button' '^Queue$' }}
if (-not $q) {{ Out @{{ error = 'no queue' }} }}
$open = IsOn $q
if (-not $open) {{ Flip $q; Start-Sleep -Milliseconds 400 }}
$rows = @(); $from = ''
foreach ($i in 1..15) {{
  $pane = All $window 'Pane' | Where-Object {{ $_.Current.AutomationId -eq 'queue-panel' -or $_.Current.Name -eq 'Queue' }} | Select-Object -First 1
  if ($pane) {{
    $from = (All $pane 'Text' | Where-Object {{ $_.Current.Name -match '^next from' }} | Select-Object -First 1).Current.Name
    foreach ($g in (All $pane 'DataGrid' | Where-Object {{ $_.Current.Name -ne 'Now playing' }})) {{
      foreach ($r in (All $g 'TreeItem' | Select-Object -First 3)) {{
        $rows += @{{ list = $g.Current.Name; song = $r.Current.Name; play = [string](One $r 'Button' '^Play ').Current.Name }} }} }}
    if ($rows) {{ break }} }}
  Start-Sleep -Milliseconds 200
}}
if (-not $open) {{ Flip $q }}
Out @{{ on = $on; from = [string]$from; rows = @($rows) }}
"""


def _run(pc, script: str, **fill) -> dict:
    window = _window(pc)
    full = (_START + script).format(window=int(window), **fill)
    for again in (False, True):
        out = pc._powershell(full, 40).strip()
        try:
            got = json.loads(out.splitlines()[-1]) if out else {}
        except ValueError:
            got = {}
        if got and got.get("error") != "hidden":
            return got
        if not again:
            _bring_forward(pc)  # now and then it shows Windows none of its controls
    raise ActionError("Spotify isn't showing me its controls just now. Try again in a minute.")


def do(pc, what: str, text: str = "", to: str = "") -> str:
    """One of dj.WHAT. A press brings Spotify forward by itself, so what was in front is put back there."""
    with explained(), out_of_the_way():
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
        raise ActionError(f"I can't find {asked} on Spotify, so I haven't added anything. The closest is {on_now(best[17:])}.")
    return best


def _alike(asked: str, row: str) -> float:
    clean = lambda s: " ".join(re.findall(r"\w+", re.sub(r"\((?:feat|with|ft)[^)]*\)", "", s.lower())))
    name = row[17:]  # after "More options for "
    song, _, by = name.rpartition(" by ")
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
    by = str(row.get("play") or "").removeprefix(f"Play {song}").removeprefix(" by ").strip()
    return f"{song} by {_artists(by)}" if by else song


def _artists(names: str) -> str:
    first, *rest = [n.strip() for n in names.split(", ")]
    return f"{first} and {rest[0]}" if len(rest) == 1 else first


def on_now(said: str) -> str:
    """ "Nights by Frank Ocean" from the bar's "Now playing: Nights by Frank Ocean"."""
    song, by, artists = said.rpartition(" by ")
    return f"{song} by {_artists(artists)}" if by else re.sub(r"\s+", " ", said).strip()
