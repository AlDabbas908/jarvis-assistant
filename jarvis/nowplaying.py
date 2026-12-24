"""What is playing on this PC, read from Windows' own media controls (the ones the volume keys show).

That covers Spotify, YouTube in a browser and most players, with no sign-in to any of them. If
Windows won't say, the title of Spotify's window ("Artist - Song") is the fallback.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from dataclasses import dataclass

from .mac import IS_MAC

IS_WINDOWS = sys.platform == "win32"


@dataclass
class Track:
    title: str
    artist: str = ""
    album: str = ""
    app: str = ""
    playing: bool = True


# Windows PowerShell can use these controls directly, so nothing has to be installed.
_SCRIPT = r"""
[Console]::OutputEncoding=[Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$as = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and
  $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
function Await($op, $type) { $t = $as.MakeGenericMethod($type).Invoke($null, @($op)); if ($t.Wait(3000)) { $t.Result } }
$Manager = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager,Windows.Media.Control,ContentType=WindowsRuntime]
$Properties = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties,Windows.Media.Control,ContentType=WindowsRuntime]
$m = Await ($Manager::RequestAsync()) $Manager
$now = $m.GetCurrentSession()
$all = @(foreach ($s in $m.GetSessions()) { try {
  $p = Await ($s.TryGetMediaPropertiesAsync()) $Properties
  @{ title = [string]$p.Title; artist = [string]$p.Artist; album = [string]$p.AlbumTitle; app = [string]$s.SourceAppUserModelId
     status = [string]$s.GetPlaybackInfo().PlaybackStatus; current = [bool]($now -and $now.SourceAppUserModelId -eq $s.SourceAppUserModelId) }
} catch {} })
ConvertTo-Json -Compress -InputObject $all
"""


def now_playing() -> Track | None:
    """What is playing, or else what is paused. None if nothing is, or it can't be told. Takes about a second."""
    if IS_MAC:
        from .mac import music

        return music.now_playing()
    if not IS_WINDOWS:
        return None
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _SCRIPT], capture_output=True,
                             text=True, encoding="utf-8", errors="replace", timeout=10,
                             creationflags=subprocess.CREATE_NO_WINDOW).stdout
        found = pick_track(out)
        if found and found.playing:
            return found
    except (OSError, subprocess.SubprocessError):
        found = None
    return _from_spotify() or found


def pick_track(out: str) -> Track | None:
    """The script's answer as a Track: one that is playing if any is, the one Windows shows first otherwise."""
    try:
        rows = json.loads(out)
    except ValueError:
        return None
    rows = [r for r in (rows if isinstance(rows, list) else [rows]) if isinstance(r, dict) and str(r.get("title") or "").strip()]
    if not rows:
        return None
    r = max(rows, key=lambda r: (r.get("status") == "Playing", bool(r.get("current"))))
    title, artist = str(r["title"]).strip(), re.sub(r" - Topic$", "", str(r.get("artist") or "").strip())
    return Track(title, artist, str(r.get("album") or "").strip(), _app(str(r.get("app") or "")), r.get("status") == "Playing")


def _app(source: str) -> str:
    for known in ("Spotify", "Chrome", "Edge", "Firefox", "Brave", "Opera", "VLC"):
        if known.lower() in source.lower():
            return known
    return ""


def spotify_title(title: str) -> Track | None:
    """Spotify's window says "Artist - Song" while it plays, and just "Spotify Premium" when it doesn't."""
    artist, dash, song = title.partition(" - ")
    return Track(song.strip(), artist.strip(), app="Spotify") if dash and song.strip() else None


def _from_spotify() -> Track | None:
    try:
        import psutil
        import win32gui
        import win32process
    except ImportError:
        return None
    found = []

    def look(window, _):
        title = win32gui.GetWindowText(window)
        if " - " in title and win32gui.IsWindowVisible(window):
            try:
                if psutil.Process(win32process.GetWindowThreadProcessId(window)[1]).name().lower() == "spotify.exe":
                    found.append(spotify_title(title))
            except psutil.Error:
                pass
    try:
        win32gui.EnumWindows(look, None)
    except Exception:
        pass
    return next((t for t in found if t), None)


# ---------- the question ----------
_SONG = r"(?:song|track|music|tune)"
_WHAT = r"(?:what's|whats|what is|what|which)"
_NOW = r"(?: right now| now| currently| at the moment)?"
_ASKED = [re.compile(p) for p in (
    rf"{_WHAT} {_SONG}(?: is|'s) (?:this|that|it|playing|on){_NOW}",           # what song is this
    rf"{_WHAT} {_SONG} (?:this|that) is",                                      # (tell me) what song this is
    rf"{_WHAT} (?:this|that) {_SONG}(?: called)?",                             # what's this song called
    rf"{_WHAT} (?:the )?{_SONG}(?: that's)? (?:playing|on){_NOW}",             # what's the song playing now
    rf"(?:{_WHAT} )?(?:the )?name of (?:this|that|the) {_SONG}(?: playing)?",  # what's the name of this song
    rf"name (?:this|that) {_SONG}",
    rf"{_WHAT}(?: currently| now)? playing{_NOW}(?: on spotify)?",             # what's playing
    rf"what am i listening to{_NOW}",
    rf"who (?:sings|sang|made|wrote|is singing) (?:this|that) {_SONG}",
    r"who (?:sings|sang|is singing) (?:this|that|it)", r"who's singing(?: this| that)?",
    rf"who(?:'s| is) (?:this|that)(?: {_SONG})? by", rf"who(?:'s| is) (?:the )?(?:artist|singer)(?: of (?:this|that) {_SONG})?",
)]
_LEAD = re.compile(r"^(?:(?:so|and|um|uh|wait|yo|bro|please|do you know|can you tell me|could you tell me|tell me) )+")
_TAIL = re.compile(r"(?: (?:please|sir|jarvis|bro))+$")


def asked(text: str) -> bool:
    """ "What song is this?", "what's playing?", "who sings this?" """
    from .personality import normalize

    t = _TAIL.sub("", _LEAD.sub("", normalize(text)))
    return any(p.fullmatch(t) for p in _ASKED)


def say(track: Track | None, user: str = "sir") -> str:
    if track is None:
        return f"Nothing is playing on this PC, {user}, as far as I can tell."
    by = f" by {track.artist}" if track.artist else ""
    said = f"{track.title}{by}"
    return f"That's {said}." if track.playing else f"Nothing right now. {said} is paused."
