"""Windows Do Not Disturb and, on the Mac, the user’s two Set Focus shortcuts.

Windows gives programs no documented way to do this. What its Settings page uses is an object of its own (IQuietHoursSettings), and which
of its functions is which is known only from others having looked: gist.github.com/riverar/085d98ffb1343e92225a10817109b2e3. So:

- it is only ever spoken to from a short-lived process of its own. If a version of Windows has it differently, that process ends, not Jarvis;
- what was set is read back, and only that is believed. set() says what is on now, or "" when that can't be told.
"""
from __future__ import annotations

import ctypes
import subprocess
import sys
import threading
from datetime import datetime, timedelta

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


class MacFocus:
    """Only the user's own Set Focus shortcuts can do this. No API tells us the previous Focus."""
    def __init__(self, shortcuts, config, direct):
        self.shortcuts, self.direct = shortcuts, direct
        self.on = config.get("focus_on") or "Jarvis Focus On"
        self.off = config.get("focus_off") or "Jarvis Focus Off"
        self._lock = threading.Lock()
        self._automatic = {}  # reason -> the original input, including any end time

    def _setup(self, stage):
        from .mac import osa

        steps = (f"1. Make a Study Focus in Settings and two shortcuts named “{self.on}” and “{self.off}”.\n"
                 f"2. In “{self.on}”, Get Text from Shortcut Input. Split Text by New Lines. Get the first and last items.\n"
                 "3. If the first is Study, use Set Focus for Study. Otherwise use Do Not Disturb. In each branch, if the last item is manual, "
                 "turn it on until turned off. Otherwise get the date from the last item and turn it on until that time.\n"
                 f"4. In “{self.off}”, use Set Focus to turn Study off and Do Not Disturb off.\n"
                 "5. Ask me to turn Focus on and then off to approve each shortcut.")
        osa('tell application "Shortcuts" to activate')
        if stage:
            stage.put_up("Set up Focus in Shortcuts", steps)
            return f"I opened Shortcuts. The steps for “{self.on}” and “{self.off}” are on your display."
        return steps

    def _named(self):
        items = self.shortcuts.items()

        def one(name):
            matches = [s for s in items if s.name.casefold() == name.casefold()]
            return matches[0] if len(matches) == 1 else None
        return one(self.on), one(self.off)

    @staticmethod
    def _input(mode, length):
        from .actions.pc import ActionError

        if mode == "off":
            return ""
        if length is not None and not timedelta(minutes=1) <= length <= timedelta(days=1):
            raise ActionError("Choose a Focus time between a minute and a day.")
        until = (datetime.now() + length).isoformat(timespec="seconds") if length else "manual"
        return f"{mode}\n{until}"

    def request(self, mode, length, ask, stage):
        from .reminders import say_length

        on, off = self._named()
        if not on or not off or on == off:
            return self._setup(stage)

        def finished(_):
            self._automatic.clear()  # ending a workspace later mustn't undo this new choice
            if mode == "off":
                return "The Focus Off shortcut finished."
            name = "Study Focus" if mode == "Study" else mode
            return f"{name} is on" + (f" for {say_length(length)}." if length else ".")
        return self.shortcuts.request(off if mode == "off" else on, ask, self._input(mode, length), focus=True, finished=finished)

    def start(self, why, length=None):
        """No setup or new permissions in the middle of sharing or arranging windows."""
        from .actions.pc import ActionError

        if not self.direct() or not self.shortcuts.file.exists():
            return False
        with self._lock:
            try:
                on, off = self._named()
                if not on or not off or on == off or not all(map(self.shortcuts.approved, (on, off))):
                    return False
                if why == "study" and "sharing" in self._automatic:
                    return False  # keep Do Not Disturb while others can see the screen
                mode = "Study" if why == "study" else "Do Not Disturb"
                value = self._input(mode, length)
                self.shortcuts.checked(on, value, focus=True)
                self._automatic[why] = value
                return True
            except (ActionError, OSError):
                return False

    def stop(self, why):
        from .actions.pc import ActionError

        with self._lock:
            if why not in self._automatic:
                return True
            if not self.direct():
                return False

            previous = self._automatic.pop(why)
            if "sharing" in self._automatic:
                return True

            def ended(value):
                until = value.splitlines()[-1]
                return until != "manual" and datetime.fromisoformat(until) <= datetime.now()

            if "study" in self._automatic and ended(self._automatic["study"]):
                self._automatic.pop("study")  # it ended while the screen was shared
            if why == "study" and ended(previous):
                return True  # macOS already ended it
            try:
                on, off = self._named()
                value = self._automatic.get("study", "")
                item = on if value else off
                if not item or on == off:
                    return False
                self.shortcuts.checked(item, value, focus=True)
                return True
            except (ActionError, OSError):
                return False


if __name__ == "__main__":
    wanted = sys.argv[1] if len(sys.argv) > 1 else ""
    if sys.platform != "win32" or wanted and wanted not in PROFILES:
        sys.exit(2)
    print(_on_windows(wanted))
