"""Windows' own Do Not Disturb, switched on and off for screen_share.py.

Windows gives programs no documented way to do this. What its Settings page uses is an object of its own (IQuietHoursSettings), and which
of its functions is which is known only from others having looked: gist.github.com/riverar/085d98ffb1343e92225a10817109b2e3. So:

- it is only ever spoken to from a short-lived process of its own. If a version of Windows has it differently, that process ends, not Jarvis;
- what was set is read back, and only that is believed. set() says what is on now, or "" when that can't be told.
"""
from __future__ import annotations

import ctypes
import subprocess
import sys

OFF, PRIORITY, ALARMS = (f"Microsoft.QuietHoursProfile.{name}" for name in ("Unrestricted", "PriorityOnly", "AlarmsOnly"))
PROFILES = (OFF, PRIORITY, ALARMS)
SECONDS = 8
_CLASS, _INTERFACE = "{f53321fa-34f8-4b7f-b9a3-361877cb94cf}", "{6bff4732-81ec-4ffb-ae67-b6c1bc29631f}"
_RELEASE, _GET, _SET = 2, 3, 4  # places in its table of functions: the first three are every object's
_CALL = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)


def _function(thing: ctypes.c_void_p, place: int, *takes):
    table = ctypes.cast(thing, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    return _CALL(ctypes.c_long, ctypes.c_void_p, *takes)(table[place])


def read(thing: ctypes.c_void_p, free) -> str:
    """Which profile is chosen. free: gives the text it hands over back to Windows."""
    out = ctypes.c_void_p()
    if _function(thing, _GET, ctypes.POINTER(ctypes.c_void_p))(thing, ctypes.byref(out)) < 0 or not out.value:
        return ""
    try:
        return ctypes.wstring_at(out.value)
    finally:
        free(out)


def choose(thing: ctypes.c_void_p, profile: str) -> bool:
    return _function(thing, _SET, ctypes.c_wchar_p)(thing, profile) >= 0


def _on_windows(profile: str) -> str:
    ole = ctypes.OleDLL("ole32")
    ole.CoTaskMemFree.argtypes, ole.CoTaskMemFree.restype = [ctypes.c_void_p], None
    ole.CoInitialize(None)
    names = [(ctypes.c_byte * 16)(), (ctypes.c_byte * 16)()]
    for text, name in zip((_CLASS, _INTERFACE), names):
        ole.CLSIDFromString(ctypes.c_wchar_p(text), ctypes.byref(name))
    thing = ctypes.c_void_p()
    ole.CoCreateInstance(ctypes.byref(names[0]), None, 4, ctypes.byref(names[1]), ctypes.byref(thing))  # 4: it lives in a program of Windows' own
    try:
        if profile:
            choose(thing, profile)
        return read(thing, ole.CoTaskMemFree)
    finally:
        _function(thing, _RELEASE)(thing)


class QuietHours:
    def __init__(self, run=subprocess.run):
        self._run = run

    def _ask(self, profile: str = "") -> str:
        try:
            done = self._run([sys.executable, "-m", "jarvis.quiet_hours", *([profile] if profile else [])], capture_output=True, text=True, timeout=SECONDS,
                             stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.SubprocessError):
            return ""
        said = (done.stdout or "").strip()
        return said if done.returncode == 0 and said in PROFILES else ""

    def now(self) -> str:
        """One of PROFILES, or "" if it can't be told."""
        return self._ask()

    def set(self, profile: str) -> str:
        """Choose one. What is on afterwards, "" if that can't be told."""
        return self._ask(profile) if profile in PROFILES else ""


if __name__ == "__main__":
    wanted = sys.argv[1] if len(sys.argv) > 1 else ""
    if sys.platform != "win32" or wanted and wanted not in PROFILES:
        sys.exit(2)
    print(_on_windows(wanted))
