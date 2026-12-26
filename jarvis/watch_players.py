"""The players that two people's videos can be kept in step in (watch_step.py): YouTube's on Jarvis's own screen (pictures.py), and on Windows whatever the user has
a video open in, as a browser with Netflix or the Media Player.

The second goes through Windows' own media controls, the ones the volume keys show. They need no sign-in, no extension and no key presses, and see only the names of
what is on. Chrome, Edge, Firefox (125 or later) and the Media Player say where they are and can be moved. One PowerShell is kept open for it, only while it is needed.
"""
from __future__ import annotations

import atexit
import json
import os
import re
import subprocess
import tempfile
import threading
import time
from contextlib import suppress
from dataclasses import dataclass

from .nowplaying import IS_WINDOWS, _app
from .song_panel import is_music
from .watch_step import Player, Reading, number

FIRST = 6.0             # seconds PowerShell gets to say something. It takes about two
LONGEST = 24 * 3600.0   # a live stream says it is longer, or endless
SILENT = 15.0           # nothing from PowerShell for so long, and it is gone
OTHER = 5.0             # something else has been on for this long, so it isn't between two states of the same video
# Moving a video there breaks its player, as Netflix's stops with an error. The user has to do it by hand.
FIXED = re.compile(r"\bnetflix\b", re.I)

# A line of JSON for every look. The orders come in a file, a line each: "seek 12.5 <the player's id> <the title>", with tabs. Not in its input, which PowerShell reads by itself for the
# script's own $input, so that some of them would never arrive. It ends when he has.
_SCRIPT = r"""
[Console]::OutputEncoding=New-Object Text.UTF8Encoding $false
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$as = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and
  $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
function Await($op, $type) { $t = $as.MakeGenericMethod($type).Invoke($null, @($op)); if ($t.Wait(2000)) { $t.Result } }
$Manager = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager,Windows.Media.Control,ContentType=WindowsRuntime]
$Properties = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties,Windows.Media.Control,ContentType=WindowsRuntime]
$m = Await ($Manager::RequestAsync()) $Manager
$file = New-Object IO.FileStream -ArgumentList $env:JARVIS_ORDERS, ([IO.FileMode]::Open), ([IO.FileAccess]::Read), ([IO.FileShare]'ReadWrite, Delete')
$given = New-Object IO.StreamReader -ArgumentList $file, (New-Object Text.UTF8Encoding $false)
$his = Get-Process -Id HIS_ID
while ($his -and -not $his.HasExited) {
  for ($i = 0; $i -lt 6; $i++) {
    $order = $given.ReadLine()
    if ($null -eq $order) { Start-Sleep -Milliseconds 50; continue }
    $do, $at, $app, $title = $order -split "`t", 4
    try { foreach ($s in $m.GetSessions()) { if ([string]$s.SourceAppUserModelId -eq $app -and ([string](Await ($s.TryGetMediaPropertiesAsync()) $Properties).Title).Trim() -ceq $title) {
      if ($do -eq 'play') { $null = Await ($s.TryPlayAsync()) ([bool]) }
      if ($do -eq 'pause') { $null = Await ($s.TryPauseAsync()) ([bool]) }
      if ($do -eq 'seek') { $null = Await ($s.TryChangePlaybackPositionAsync([long]([double]::Parse($at, [Globalization.CultureInfo]::InvariantCulture) * 10000000))) ([bool]) }
    } } } catch {}
  }
  $now = $m.GetCurrentSession()
  $all = @(foreach ($s in $m.GetSessions()) { try {
    $p = Await ($s.TryGetMediaPropertiesAsync()) $Properties
    $line = $s.GetTimelineProperties(); $info = $s.GetPlaybackInfo(); $on = [string]$info.PlaybackStatus
    $at = $line.Position.TotalSeconds
    if ($on -eq 'Playing' -and $line.LastUpdatedTime.Year -gt 2000) {
      $speed = 1.0; if ($null -ne $info.PlaybackRate) { $speed = [double]$info.PlaybackRate }
      $at += ([DateTimeOffset]::Now - $line.LastUpdatedTime).TotalSeconds * $speed }
    @{ title = [string]$p.Title; artist = [string]$p.Artist; album = [string]$p.AlbumTitle; app = [string]$s.SourceAppUserModelId; status = $on
       current = [bool]($now -and $now.SourceAppUserModelId -eq $s.SourceAppUserModelId)
       position = [Math]::Round($at, 2); duration = [Math]::Round(($line.EndTime - $line.StartTime).TotalSeconds, 1) }
  } catch {} })
  try { [Console]::Out.WriteLine((ConvertTo-Json -Compress -InputObject $all)); [Console]::Out.Flush() } catch { exit }
}
"""


class Controls:
    """Windows' media controls, read all the time while it is open."""

    def __init__(self):
        self.rows: list[dict] = []
        self.when = 0.0
        self._first = threading.Event()
        fd, self._path = tempfile.mkstemp(prefix="jarvis-watching-", suffix=".txt")
        self._orders = os.fdopen(fd, "w", encoding="utf-8", newline="\n")
        self._ps = subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-Command", _SCRIPT.replace("HIS_ID", str(os.getpid()))], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace", creationflags=subprocess.CREATE_NO_WINDOW, env={**os.environ, "JARVIS_ORDERS": self._path})
        atexit.register(self._end)
        threading.Thread(target=self._read, name="watching together, looking", daemon=True).start()

    def _read(self):
        try:
            for line in self._ps.stdout:
                self.rows, self.when = rows_in(line), time.monotonic()
                self._first.set()
        except (OSError, ValueError):
            pass
        self._first.set()

    def look(self) -> list[dict]:
        self._first.wait(FIRST)
        return self.rows

    def tell(self, do: str, app: str, title: str, at: float = 0.0):
        """Only the video with that name in that player is meant."""
        try:
            self._orders.write(f"{do}\t{at:.2f}\t{app}\t{title}\n")
            self._orders.flush()
        except (OSError, ValueError):  # it is closed
            pass

    def close(self):
        """What it was told just before is still done."""
        threading.Thread(target=lambda: time.sleep(1) or self._end(), name="watching together, letting go", daemon=True).start()

    def _end(self):
        atexit.unregister(self._end)
        with suppress(OSError, subprocess.SubprocessError):
            self._ps.kill()
            self._ps.wait(5)
        with suppress(OSError, ValueError):
            self._orders.close()
        with suppress(OSError):
            os.unlink(self._path)


def rows_in(line: str) -> list[dict]:
    """The players, with only what is as it should be."""
    try:
        rows = json.loads(line)
    except ValueError:
        return []
    out = []
    for r in rows if isinstance(rows, list) else [rows]:
        if isinstance(r, dict) and all(isinstance(r.get(k), str) for k in ("title", "app", "status")) and r["app"] and not re.search(r"[\t\r\n]", r["app"] + r["title"]):
            out.append(r)
    return out


@dataclass
class Seen:
    """A video that is open somewhere on this computer."""
    title: str
    app: str
    at: float
    on: bool

    @property
    def where(self) -> str:
        return _app(self.app) or "the player"


def video(rows: list[dict]) -> Seen | None:
    """The one that is meant: a video that runs, or else the one Windows shows first."""
    films = [r for r in rows if not is_music(r) and (number(r.get("duration"), 1, LONGEST)) and number(r.get("position"), -5, LONGEST) is not None]
    if not films:
        return None
    r = max(films, key=lambda r: (r["status"] == "Playing", bool(r.get("current"))))
    return Seen(r["title"].strip(), r["app"], max(0.0, float(r["position"])), r["status"] == "Playing")


class OwnPlayer(Player):
    """The one the user has it open in. It is held to that video: once something else is on there, this is over, and the friend learns nothing of it."""
    near = 0.8

    def __init__(self, controls, seen: Seen, fixed: bool = False, clock=time.monotonic):
        self.controls, self.app, self.title, self.clock = controls, seen.app, seen.title, clock
        self.movable = not (fixed or FIXED.search(seen.title))
        self.gone = ""                 # why it is no longer that video: closed or other
        self._away: float | None = None

    def read(self) -> Reading | None:
        if self.clock() - self.controls.when > SILENT:
            self.gone = "closed"  # Windows doesn't say anything any more
            return None
        r = next((r for r in self.controls.rows if r["app"] == self.app and r["title"].strip() == self.title), None)
        length = r and number(r.get("duration"), 1, LONGEST)
        at = r and number(r.get("position"), -5, LONGEST)
        if not length or at is None:
            now = self.clock()
            self._away = now if self._away is None else self._away
            if now - self._away > OTHER:
                self.gone = "other" if any(x["app"] == self.app for x in self.controls.rows) else "closed"
            return None
        self._away = None
        at, on = min(max(0.0, at), length), r["status"] == "Playing"
        return Reading(at, on, self.controls.when, over=not on and at > length - 1.5)

    def _tell(self, do: str, at: float = 0.0):
        if self._away is None and not self.gone:
            self.controls.tell(do, self.app, self.title, at)

    def play(self):
        self._tell("play")

    def pause(self):
        self._tell("pause")

    def go(self, at: float, on: bool):
        self._tell("seek", at)
        self.play() if on else self.pause()

    def close(self):
        self.controls.close()


class TubePlayer(Player):
    """YouTube's player on Jarvis's own screen. The page says how it is going (hud/static/pictures.js), and is told what to do on its card."""
    near = 0.3
    rates = True

    def __init__(self, pictures, id: str, title: str, by: str, at: float, clock=time.monotonic):
        self.pictures, self.id, self.clock, self.gone = pictures, id, clock, ""
        self._now: Reading | None = None
        self._run = False
        self._back: float | None = None      # something else lies over it, and the page forgets where it was
        self.up = pictures.together(id, title, by, at, self._heard)

    def _heard(self, what: str, at: float = 0.0):
        """what: on, off, loading, ready (it has never run), over or failed (only YouTube itself may play it)."""
        if what == "failed":
            self.gone = "failed"
            return
        if self._back is not None:
            return
        if what in ("on", "off"):
            self._run = what == "on"     # also when it was pressed there
        soon = what in ("loading", "ready") and self._run
        self._now = Reading(at, what == "on" or soon, self.clock(), loading=soon, over=what == "over")

    def read(self) -> Reading | None:
        covered = self.pictures.covered(self.up)
        if covered is None:
            self.gone = self.gone or "closed"
            return None
        now = self.clock()
        if covered:
            self._back = self._now.at if self._back is None and self._now else self._back or 0.0
            self._now = Reading(self._back, self._run, now, loading=True)
        elif self._back is not None:
            at, self._back, self._now = self._back, None, None
            self.go(at, self._run)
        return self._now

    def play(self):
        self._run = True
        self.pictures.told(self.up, "play")

    def pause(self):
        self._run = False
        self.pictures.told(self.up, "pause")

    def go(self, at: float, on: bool):
        self._run = on
        self.pictures.told(self.up, "seek" if on else "place", at)

    def rate(self, by: float):
        self.pictures.told(self.up, "rate", by)

    def label(self, text: str):
        self.pictures.label(self.up, text)

    def close(self):
        self.pictures.apart(self.up)


def possible() -> bool:
    return IS_WINDOWS
