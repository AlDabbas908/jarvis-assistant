"""Is the user on a call? Windows keeps a note of which programs are using the microphone; one that is for talking to people means a call."""
from __future__ import annotations

import re
import sys
import time

IS_WINDOWS = sys.platform == "win32"
_NOTES = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone"
_CALLS = re.compile(r"discord|zoom|teams|whatsapp|skype|telegram|slack|webex|facetime|signal|chrome|msedge|firefox|brave|opera", re.I)  # a browser: Meet

LOOK_EVERY = 4.0  # seconds
_last = (-99.0, False)  # when it was last looked at, and what was found


def on_a_call() -> bool:
    """Never raises, and False off Windows, where it can't be told."""
    global _last
    if not IS_WINDOWS:
        return False
    if time.monotonic() - _last[0] > LOOK_EVERY:
        try:
            _last = time.monotonic(), in_use(_read(), _running)
        except Exception:
            _last = time.monotonic(), False
    return _last[1]


def in_use(notes: list[tuple[str, int]], running) -> bool:
    """notes: (program, when it stopped using the microphone: 0 for not yet). A program that crashed, or was replaced by an update, can
    leave a 0 behind, so an ordinary one also has to be running. running(): full paths of those that are, small letters."""
    for name, stopped in notes:
        path = name.replace("#", "\\").lower()
        if stopped == 0 and _CALLS.search(path.rsplit("\\", 1)[-1]) and ("\\" not in path or path in running()):
            return True
    return False


def _read() -> list[tuple[str, int]]:
    import winreg

    out = []
    for where in (_NOTES, _NOTES + r"\NonPackaged"):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, where) as key:
                for i in range(winreg.QueryInfoKey(key)[0]):
                    name = winreg.EnumKey(key, i)
                    try:
                        with winreg.OpenKey(key, name) as app:
                            out.append((name, int(winreg.QueryValueEx(app, "LastUsedTimeStop")[0])))
                    except OSError:  # never used it
                        pass
        except OSError:
            pass
    return out


def _running() -> set[str]:
    import psutil

    out = set()
    for p in psutil.process_iter(["name"]):
        if _CALLS.search(p.info["name"] or ""):
            try:
                out.add(p.exe().lower())
            except (psutil.Error, OSError):
                pass
    return out
