"""Reading what is wrong on a Mac, and putting it right, for repairs.py. Less can be done here than on Windows: `can` says what."""
from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess
import time
from datetime import datetime
from pathlib import Path

from .actions.pc import ActionError
from .fix_windows import clock_off
from .mac import osa

_PAGES = {"printers": "com.apple.Print-Scan-Settings.extension", "microphone": "com.apple.preference.security?Privacy_Microphone", "camera": "com.apple.preference.security?Privacy_Camera",
          "wifi": "com.apple.wifi-settings-extension", "bluetooth": "com.apple.BluetoothSettings", "clock": "com.apple.Date-Time-Settings.extension"}


def _run(*args: str, timeout: float = 15) -> str:
    try:
        return subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=timeout, env={**os.environ, "LC_ALL": "C"}).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def _do(*args: str):
    try:
        subprocess.run(args, check=True, capture_output=True, timeout=20)
    except (OSError, subprocess.SubprocessError) as e:
        raise ActionError("macOS wouldn't do that.") from e


class MacSide:
    can = frozenset({"resume_printer", "clear_queue", "use_printer", "unmute", "turn_up", "move_sound", "restart_sound", "wifi_on", "restart_desktop", "restart_app", "open_app", "open_settings"})

    def __init__(self, pc):
        self.pc = pc
        self._sound = None

    def service(self, name: str):
        return None

    def restart(self, name: str):
        """Only the sound. macOS asks for the user's password in its own window."""
        try:
            osa('do shell script "/usr/bin/killall coreaudiod" with administrator privileges', timeout=120)
        except ActionError as e:
            raise ActionError("macOS didn't get your permission, so nothing has changed.") from e

    # ---------- printers ----------
    def printers(self) -> list[dict]:
        usual = re.search(r"destination: (\S+)", _run("lpstat", "-d"))
        jobs = [m for m in re.finditer(r"^(\S+)-(\d+)\s+\S+\s+\d+\s+(.+)$", _run("lpstat", "-o"), re.M)]
        out = []
        for m in re.finditer(r"^printer (\S+) (.*(?:\n[ \t]+.*)*)", _run("lpstat", "-l", "-p"), re.M):
            name, says = m[1], m[2]
            mine = [{"id": int(j[2]), "age": self._age(j[3]), "printing": "now printing" in says and f"{name}-{j[2]}" in says, "wrong": False} for j in jobs if j[1] == name]
            wrong = {k for k, words in (("paper", "media-empty|media-needed"), ("jam", "media-jam"), ("open", "cover-open|door-open"), ("ink", "(?:toner|marker-supply)-empty")) if re.search(words, says)}
            out.append({"name": name, "driver": "", "default": bool(usual) and usual[1] == name, "off": "offline-report" in says, "paused": "disabled" in says.partition("\n")[0], "wrong": wrong, "jobs": mine})
        return out

    @staticmethod
    def _age(when: str) -> float:
        try:
            return max(0.0, (datetime.now() - datetime.strptime(when.strip(), "%a %b %d %H:%M:%S %Y")).total_seconds())
        except ValueError:
            return 0.0

    def resume(self, name: str):
        _do("cupsenable", name)

    def clear(self, name: str, jobs: list[int]):
        _do("cancel", *(f"{name}-{int(j)}" for j in jobs))

    def set_usual(self, name: str):
        _do("lpoptions", "-d", name)

    # ---------- sound ----------
    def _core(self):
        if self._sound is None:
            from .mac.sound import MacSound

            self._sound = MacSound()
        return self._sound

    def outputs(self):
        from .actions.sound import _spoken

        return [(o.id, _spoken(o)) for o in self._core().outputs()]

    def output(self) -> str:
        return self._core().current()

    def level(self):
        return self.pc.volume_now()

    def mic_level(self):
        level = osa("input volume of (get volume settings)")
        return (int(level), False) if level.isdigit() else False

    def mute(self, silent: bool):
        self.pc.set_mute(silent)

    def turn_up(self, to: int):
        self.pc.volume("set", to)

    def move_sound(self, to: str):
        self._core().switch(to)

    # ---------- the rest ----------
    def blocked(self, what: str) -> bool:
        return False  # each app has its own there

    def using(self, what: str) -> str:
        return ""

    @staticmethod
    def _wifi() -> str:
        m = re.search(r"Hardware Port: (?:Wi-Fi|AirPort)\nDevice: (\w+)", _run("networksetup", "-listallhardwareports"))
        return m[1] if m else ""

    def radios(self) -> dict | None:
        device = self._wifi()
        says = _run("networksetup", "-getairportpower", device) if device else ""
        return {**({"wifi": "off" if says.rstrip().endswith("Off") else "on"} if says else {}), "bluetooth": "unknown"}  # nothing here tells about that one

    def radio_on(self, which: str):
        _do("networksetup", "-setairportpower", self._wifi(), "on")

    def adapters(self) -> list:
        return []

    def net(self):
        from .readings import Readings

        return Readings().net()

    def proxy(self) -> str:
        return ""

    def devices(self, kind: str) -> list:
        return []

    def screens(self):
        return None

    def restart_desktop(self):
        for program in ("Dock", "SystemUIServer", "Finder"):  # macOS starts each again
            subprocess.run(["killall", program], capture_output=True, timeout=10)

    def app(self, what: str) -> dict | None:
        found, its = self.pc.resolve(what), self.pc.running(what)
        its = [n for n in its if n not in ("Finder", "Terminal")]
        if not its and not (found and found[0] in ("app", "builtin")):
            return None
        pids = [pid for pid, name, _ in self.pc._running(what) if name in its]
        chrome = self.pc.own_chrome
        if its and chrome and chrome.chrome and its[0] == Path(chrome.chrome).name:  # Jarvis's own copy isn't theirs
            theirs = {p.pid for p in chrome.others()}
            pids = [pid for pid in pids if pid in theirs]
        windows = len([w for w in self.pc.windows() if w[2] in {self._exe(n) for n in its}]) if its else 0
        return {"name": its[0] if its else found[1], "pids": sorted(pids), "windows": windows or 1, "stuck": False, "crashes": 0}  # one with no window is ordinary on a Mac

    @staticmethod
    def _exe(name: str) -> str:
        from .mac import native

        return native.exe_of(name)

    @staticmethod
    def end(pids: list[int]):
        for pid in pids:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            except PermissionError as e:
                raise ActionError("macOS won't let me close that one.") from e
        time.sleep(1)

    def open_app(self, what: str):
        self.pc.open(what)

    def restart_waiting(self) -> bool:
        return False

    def free_space(self) -> int:
        return shutil.disk_usage("/").free

    @staticmethod
    def clock_off() -> float | None:
        return clock_off()

    def open_settings(self, page: str):
        if page not in _PAGES:
            raise ActionError("Open System Settings and look there.")
        _do("open", f"x-apple.systempreferences:{_PAGES[page]}")
