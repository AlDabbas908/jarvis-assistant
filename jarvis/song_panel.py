"""The Now Playing panel on the HUD: the song that is on, who it is by, its cover and how far in it is.

Windows' own media controls say all of that with no sign-in (see nowplaying.py), the cover included, so nothing is fetched
from the internet. Reading them takes a second to get going, so one PowerShell is kept open for it, only while the HUD is
open and no game is on. Music only: a video in the browser is left out, by having no album.
"""
from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import threading
import time
from dataclasses import dataclass

from .mac import IS_MAC
from .nowplaying import IS_WINDOWS, _app, now_playing

PAUSED_FOR = 30.0      # a paused song stays up this long, in case it is only a moment
JUMP = 2.0             # seconds out of step before the page is told where the song is again
FOLLOWING = 0.4        # the same while the lyrics are up, which are only right to the moment
MAC_EVERY = 3.0
_PLAYERS = re.compile(r"spotify|music|itunes|tidal|deezer|foobar|winamp|musicbee", re.IGNORECASE)

# One line of JSON a second: every player, with the cover only for a second or two after its song changes (it can come late).
# It ends when Jarvis has. Writing to nobody is no sign of that: PowerShell takes it as written, and stayed behind each time he restarted.
_SCRIPT = r"""
[Console]::OutputEncoding=New-Object Text.UTF8Encoding $false
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$as = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and
  $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
function Await($op, $type) { $t = $as.MakeGenericMethod($type).Invoke($null, @($op)); if ($t.Wait(3000)) { $t.Result } }
$Manager = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager,Windows.Media.Control,ContentType=WindowsRuntime]
$Properties = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties,Windows.Media.Control,ContentType=WindowsRuntime]
$Stream = [Windows.Storage.Streams.IRandomAccessStreamWithContentType,Windows.Storage.Streams,ContentType=WindowsRuntime]
$null = [Windows.Storage.Streams.IInputStream,Windows.Storage.Streams,ContentType=WindowsRuntime]
$open = [System.IO.WindowsRuntimeStreamExtensions].GetMethod('AsStreamForRead', [Type[]]@([Windows.Storage.Streams.IInputStream]))
$m = Await ($Manager::RequestAsync()) $Manager
$seen = @{}
$his = Get-Process -Id HIS_ID
while ($his -and -not $his.HasExited) {
  $all = @(foreach ($s in $m.GetSessions()) { try {
    $p = Await ($s.TryGetMediaPropertiesAsync()) $Properties
    $app = [string]$s.SourceAppUserModelId; $line = $s.GetTimelineProperties(); $on = [string]$s.GetPlaybackInfo().PlaybackStatus
    $at = $line.Position.TotalSeconds
    if ($on -eq 'Playing' -and $line.LastUpdatedTime.Year -gt 2000) { $at += ([DateTimeOffset]::Now - $line.LastUpdatedTime).TotalSeconds }
    $row = @{ title = [string]$p.Title; artist = [string]$p.Artist; album = [string]$p.AlbumTitle; app = $app; status = $on
              position = [Math]::Round($at, 1); duration = [Math]::Round(($line.EndTime - $line.StartTime).TotalSeconds, 1) }
    $key = $row.title + '|' + $row.artist + '|' + $row.album
    if (-not $seen[$app] -or $seen[$app].key -ne $key) { $seen[$app] = @{ key = $key; looks = 0 } }
    if ($seen[$app].looks -lt 4) {
      $seen[$app].looks++
      if ($p.Thumbnail) { $r = Await ($p.Thumbnail.OpenReadAsync()) $Stream
        if ($r) { $n = $open.Invoke($null, @($r)); $b = New-Object IO.MemoryStream; $n.CopyTo($b); $n.Dispose()
          if ($b.Length -lt 2000000) { $row.art = [Convert]::ToBase64String($b.ToArray()) } } } }
    $row
  } catch {} })
  try { [Console]::Out.WriteLine((ConvertTo-Json -Compress -InputObject $all)); [Console]::Out.Flush() } catch { exit }
  Start-Sleep -Milliseconds 1000
}
"""


@dataclass
class Song:
    title: str
    artist: str = ""
    album: str = ""
    app: str = ""
    playing: bool = True
    position: float | None = None  # seconds in; None if the player doesn't say
    duration: float = 0.0
    art: bytes = b""

    @property
    def key(self) -> tuple:
        return self.title, self.artist, self.album


def is_music(row: dict) -> bool:
    """A music app, or a page that gives an album, as music sites do and videos don't."""
    return bool(_PLAYERS.search(str(row.get("app") or "")) or str(row.get("album") or "").strip())


def pick(line: str, covers: dict | None = None) -> Song | None:
    """The song among what the players say: one that is playing if any is, then Spotify's. covers keeps each player's
    cover from line to line, since it is only sent when its song is new."""
    try:
        rows = json.loads(line)
    except ValueError:
        return None
    rows = [r for r in (rows if isinstance(rows, list) else [rows]) if isinstance(r, dict) and str(r.get("title") or "").strip() and is_music(r)]
    covers = {} if covers is None else covers
    for row in rows:
        app, song = row.get("app"), (row["title"], row.get("artist"), row.get("album"))
        if row.get("art") or covers.get(app, (song,))[0] != song:
            covers[app] = song, row.get("art") or ""
    if not rows:
        return None
    r = max(rows, key=lambda r: (r.get("status") == "Playing", "spotify" in str(r.get("app") or "").lower()))
    length = float(r.get("duration") or 0)
    try:
        art = base64.b64decode(covers.get(r.get("app"), ("", ""))[1])
    except ValueError:
        art = b""
    return Song(str(r["title"]).strip(), re.sub(r" - Topic$", "", str(r.get("artist") or "").strip()), str(r.get("album") or "").strip(),
                _app(str(r.get("app") or "")), r.get("status") == "Playing",
                min(max(0.0, float(r.get("position") or 0)), length) if length > 0 else None, max(0.0, length), art)


def picture_type(art: bytes) -> str:
    return "image/png" if art.startswith(b"\x89PNG") else "image/jpeg" if art.startswith(b"\xff\xd8") else ""


class SongPanel:
    """Publishes `song` when what is on changes: the song, playing or paused, or the place in it. No title: nothing is on."""

    def __init__(self, bus, busy=lambda: False, lines=None, party=lambda: False):
        self.bus, self.busy = bus, busy  # busy(): a game is on, or the panel isn't wanted
        self._lines = lines or ((lambda: mac_songs(lambda: self.following, party)) if IS_MAC else windows_songs)
        self.following = False       # the lyrics are up (lyrics.py)
        self.tell = lambda song: None  # told of every change, after the page
        self.stop = threading.Event()
        self._song: Song | None = None
        self._at = 0.0          # when _song.position was right
        self._paused = 0.0      # since when it has been paused
        self._n = 0             # goes up with every new cover, so the page knows to fetch it

    @property
    def song(self) -> Song | None:
        return self._song

    @property
    def art(self) -> bytes:
        song = self._song
        return song.art if song else b""

    def shown(self) -> dict:
        """What the page draws. `position` is where the song is now."""
        s = self._song
        if s is None:
            return {"title": ""}
        at = None if s.position is None else round(min(self._now_at(), s.duration), 1)
        return {"title": s.title, "artist": s.artist, "album": s.album, "app": s.app, "playing": s.playing,
                "position": at, "duration": s.duration, "art": self._n if picture_type(s.art) else 0}

    def _now_at(self) -> float:
        return self._song.position + (time.monotonic() - self._at if self._song.playing else 0)

    def hear(self, new: Song | None):
        """What is on now."""
        old, now = self._song, time.monotonic()
        if new and new.playing:
            self._paused = 0.0
        elif new:
            self._paused = self._paused or now
            if old is None or old.key != new.key or now - self._paused > PAUSED_FOR:  # one that was paused all along isn't news
                new = None
        if new is None:
            if old is not None:
                self._song = None
                self.bus.publish("song", title="")
                self.tell(None)
            return
        fresh = old is None or old.key != new.key
        if not new.art and not fresh:
            new.art = old.art
        changed = fresh or old.playing != new.playing or old.art != new.art or old.duration != new.duration or (old.position is None) != (new.position is None) or \
            (new.position is not None and abs(new.position - self._now_at()) > (FOLLOWING if self.following else JUMP))
        if not changed:
            return
        if new.art and (fresh or old.art != new.art):
            self._n += 1
        self._song, self._at = new, now
        self.bus.publish("song", **self.shown())
        self.tell(new)

    def wanted(self) -> bool:
        return self.bus.wants("song") and not self.busy()

    def run(self):
        failed = 0
        while not self.stop.is_set() and failed < 3:
            if not self.wanted():
                self.hear(None)
                self.stop.wait(2)
                continue
            began = time.monotonic()
            try:
                for song in self._lines():
                    self.hear(song)
                    if self.stop.is_set() or not self.wanted():
                        break
                else:
                    raise OSError("it stopped answering")
                failed = 0
            except Exception as e:
                failed = 1 if time.monotonic() - began > 60 else failed + 1
                self.hear(None)
                if failed == 3:
                    print(f"[music] can't see what is playing, so the Now Playing panel stays away: {e}")
                self.stop.wait(5)


def windows_songs():
    if not IS_WINDOWS:
        return
    ps = subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-Command", _SCRIPT.replace("HIS_ID", str(os.getpid()))], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace", creationflags=subprocess.CREATE_NO_WINDOW)
    covers: dict = {}
    try:
        for line in ps.stdout:
            yield pick(line, covers)
    finally:
        ps.kill()
        ps.stdout.close()
        ps.wait(5)


def mac_songs(following=lambda: False, party=lambda: False):
    """Spotify or Apple Music on a Mac: the names only, since the cover and the place would need more questions each time.
    The place is asked for too while following() says the lyrics need it, and the cover, once a song, while party() does.
    All on this thread, never on the voice loop."""
    from .mac import music
    from .mac.cover import cover

    last, art = None, b""
    while True:
        t, close = now_playing(), following()
        at, length = music.place(t.app) if t and close else (None, 0.0)
        song = Song(t.title, t.artist, t.album, t.app, t.playing, at, length) if t else None
        if not song or (song.app, song.key) != last:
            last, art = None, b""
        if song and song.playing and party() and last is None:
            last, art = (song.app, song.key), cover(song)
        if song:
            song.art = art
        yield song
        end = time.monotonic() + (1.0 if close else MAC_EVERY)
        while time.monotonic() < end and following() == close:
            time.sleep(0.1)
