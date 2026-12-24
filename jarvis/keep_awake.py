"""Keep awake: the computer doesn't go to sleep by itself until told otherwise. "Keep my Mac awake", "turn off keep awake".

On a Mac with Vorssaint (a menu bar tool) it is Vorssaint's own switch that is used, so its icon and rules stay right. It takes
no commands, so Jarvis presses the shortcut set in it and then looks whether it worked: macOS lists what keeps it awake, and why.
Without Vorssaint, or for a set time, Jarvis does it himself. Nothing here stops the user closing the lid or choosing Sleep.
"""
from __future__ import annotations

import os
import plistlib
import re
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta

from .actions.pc import ActionError
from .mac import IS_MAC
from .reminders import _SPAN, say_when, span, tidy

VORSSAINT = "com.vorssaint.utils"
SHORTCUT = "control+option+command:40"  # the one it comes with: Control Option Command K
_NAMES = {"control": "ctrl", "option": "alt", "shift": "shift", "command": "cmd"}
_FROM_2001 = 978307200                  # its times count from 2001, as a Mac's do
WAIT = 4.0                              # seconds for it to do as the shortcut says

# ---------- what was said ----------
_PC = r"(?:(?:the|my|this) )?(?:whole )?(?:pc|computer|laptop|machine|screen|display)"
_IT = rf"(?:{_PC}|it)"
_KEPT = r"(?:the )?(?:keep ?awake|keeping awake|stay awake)(?: mode| thing| feature)?"
_BY = r"(?: (?:with|using|through|via|in|on|from) (?:the )?(?P<by>[vfwb][\w']*(?: s[\w']*)?)(?: app)?)?"  # Vorssaint, however it was heard
_ON = re.compile(rf"(?:keep {_IT} (?:awake|from (?:going to sleep|sleeping|falling asleep))|keep {_PC} on|(?:turn|switch|put) on {_KEPT}|(?:turn|switch|put) {_KEPT} (?:back )?on|"
                 rf"keep ?awake|(?:start|enable|activate) {_KEPT}|(?:don't|do not|never) let {_IT} (?:go to sleep|sleep|fall asleep)|(?:stop|prevent) {_IT} (?:from )?(?:going to sleep|sleeping|falling asleep)){_BY}")
_OFF = re.compile(rf"(?:(?:turn|switch) off {_KEPT}|(?:turn|switch) {_KEPT} (?:back )?off|(?:stop|end|disable|deactivate|cancel) {_KEPT}|(?:stop|quit) keeping {_IT} awake|"
                  rf"(?:don't|do not) keep {_IT} awake(?: any ?more)?|(?:let|allow) {_IT} (?:to )?(?:go to )?sleep (?:again|normally|by itself|on its own|as usual)|no more {_KEPT}){_BY}")
_ASKS = re.compile(rf"is {_KEPT} (?:on|off|running|active|enabled)|is {_IT} (?:being )?kept awake|(?:is|are you) (?:something |anything )?keeping {_IT} awake|what(?:'s| is) keeping {_IT} awake")
_FOR = re.compile(rf"(.+?) for (?:the next )?({_SPAN})")
_VORSSAINT = re.compile(r"v[aeou]\w*? ?s+(?:ai?|e|ei?)nt\w*")


def asked(text: str) -> tuple[str, int, bool] | None:
    """(on, off or status; minutes, or 0 for until told; whether Vorssaint was named), or None if it isn't about that."""
    t = re.sub(r"^(?:(?:ok|okay|so|and|actually|now|then) )+|(?: (?:please|now|for me))+$", "", tidy(text))
    minutes = 0
    if m := _FOR.fullmatch(t):
        t, minutes = m[1], round((span(m[2]) or timedelta()).total_seconds() / 60)
    if m := _ON.fullmatch(t):
        return "on", minutes, _named(m)
    if minutes:
        return None
    if m := _OFF.fullmatch(t):
        return "off", 0, _named(m)
    return ("status", 0, False) if _ASKS.fullmatch(t) else None


def _named(m) -> bool:
    return bool(m["by"] and _VORSSAINT.fullmatch(m["by"]))


# ---------- doing it ----------
class KeepAwake:
    """What Jarvis holds awake himself. Belongs to a WindowsPC or MacPC."""

    def __init__(self, press=None, open_app=None, installed=lambda: False):
        """On a Mac: press(keys) and open_app(name) as native.press and `open -a`, and whether Vorssaint is there."""
        self.press, self.open_app, self.installed = press, open_app, installed
        self._held, self._until = None, None  # what ends it, and when it ends by itself

    # himself
    def _hold(self, minutes: int):
        self._let_go()
        if IS_MAC:
            for_ = ["-t", str(minutes * 60)] if minutes else ["-w", str(os.getpid())]
            try:
                p = subprocess.Popen(["caffeinate", "-di", *for_], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError as e:
                raise ActionError("macOS wouldn't let me keep it awake.") from e
            self._held = p.terminate
        elif sys.platform == "win32":
            over, worked = threading.Event(), []
            ready = threading.Event()
            # It counts for as long as the thread that asked for it is there.
            threading.Thread(target=self._windows, args=(over, ready, worked, minutes * 60 or None), name="keep awake", daemon=True).start()
            if not ready.wait(5) or not worked:
                raise ActionError("Windows wouldn't let me keep it awake.")
            self._held = over.set
        else:
            raise ActionError("I can't keep this computer awake.")
        self._until = datetime.now() + timedelta(minutes=minutes) if minutes else None

    @staticmethod
    def _windows(over, ready, worked, seconds):
        import ctypes

        tell = ctypes.windll.kernel32.SetThreadExecutionState
        tell.argtypes, tell.restype = [ctypes.c_uint], ctypes.c_uint
        if tell(0x80000003):  # until told otherwise, the computer and its screen are in use
            worked.append(True)
        ready.set()
        over.wait(seconds)
        tell(0x80000000)

    def _let_go(self) -> bool:
        held, self._held = self.holding(), None
        if held:
            held()
        return bool(held)

    def holding(self):
        return None if self._until and datetime.now() >= self._until else self._held

    # Vorssaint
    @staticmethod
    def by_vorssaint() -> bool:
        """Whether macOS says that Vorssaint is keeping it awake."""
        try:
            out = subprocess.run(["pmset", "-g", "assertions"], capture_output=True, text=True, errors="replace", timeout=10).stdout
        except (OSError, subprocess.TimeoutExpired) as e:
            raise ActionError("macOS didn't tell me whether it is being kept awake.") from e
        return bool(re.search(r"^\s*pid \d+\(Vorssaint\):.*PreventUserIdleSystemSleep", out, re.M))

    @staticmethod
    def _settings() -> dict:
        try:
            return plistlib.loads(subprocess.run(["defaults", "export", VORSSAINT, "-"], capture_output=True, timeout=10).stdout)
        except (OSError, subprocess.TimeoutExpired, plistlib.InvalidFileException, ValueError):
            return {}

    def _shortcut(self) -> list[str]:
        from .mac.native import KEYS

        s = self._settings()
        held, _, code = str(s.get("keepAwakeShortcut") or SHORTCUT).partition(":")
        key = next((k for k, n in KEYS.items() if str(n) == code), None)
        mods = [_NAMES.get(m) for m in held.split("+")]
        if not s.get("hotkeyEnabled", True) or not key or None in mods:
            raise ActionError("Vorssaint's Keep Awake shortcut is switched off, and it is all I can work it by. Switch it on in Vorssaint's settings, under Shortcuts.")
        return [*mods, key]

    def _ends(self) -> datetime | None:
        """When the session that was switched on by hand ends by itself."""
        kept = self._settings().get("keepAwakeSessionEnd")
        end = kept.get("end") if isinstance(kept, dict) else 0
        return datetime.fromtimestamp(end + _FROM_2001) if isinstance(end, (int, float)) and end > 0 else None

    def _switch(self, on: bool):
        """Vorssaint's own switch. The shortcut only switches to and fro, so it is pressed once, and only when it is needed."""
        if self.by_vorssaint() == on:
            return
        keys = self._shortcut()
        if on and not self._running():
            self.open_app("Vorssaint")
            if self._wait(self._running, 10):
                self._wait(self.by_vorssaint, 2)  # it may carry on by itself from where it was
            if self.by_vorssaint():
                return
        self.press(keys)
        if not self._wait(lambda: self.by_vorssaint() == on, WAIT):
            raise ActionError(f"I pressed Vorssaint's shortcut, but Keep Awake is still {'off' if on else 'on'}. Have a look at it in the menu bar.")

    @staticmethod
    def _running() -> bool:
        try:
            return not subprocess.run(["pgrep", "-x", "Vorssaint"], capture_output=True, timeout=10).returncode
        except (OSError, subprocess.TimeoutExpired):
            return False

    @staticmethod
    def _wait(true, seconds: float) -> bool:
        end = time.monotonic() + seconds
        while not true():
            if time.monotonic() >= end:
                return False
            time.sleep(0.2)
        return True

    # both
    def act(self, what: str, minutes: int = 0, vorssaint: bool = False) -> str:
        """Returns what to say."""
        here = IS_MAC and self.installed()
        if vorssaint and not here:
            raise ActionError("Vorssaint isn't on this Mac." if IS_MAC else "Vorssaint is a Mac app, so it isn't on this computer. Say “turn on keep awake on my Mac” and I'll do it there.")
        if what == "status":
            return self._status(here)
        if what == "off":
            mine = self._let_go()
            theirs = here and self.by_vorssaint()
            if theirs:
                self._switch(False)
            return "Keep awake is off. The PC can go to sleep by itself again." if mine or theirs else "Keep awake wasn't on. The PC goes to sleep by itself as usual."
        if what != "on":
            raise ActionError("I didn't catch whether to keep it awake or not.")
        if minutes:
            self._hold(minutes)
            also = " Vorssaint is keeping it awake as well, so it may stay up longer." if here and self.by_vorssaint() else ""
            return f"I'll keep the PC awake until {say_when(self._until, datetime.now()).removeprefix('at ')}.{also}"
        if not here:
            self._hold(0)
            return "I'll keep the PC awake until you tell me to stop, or close me."
        self._switch(True)
        self._let_go()
        end = self._ends()
        return "Keep awake is on in Vorssaint" + (f", until {say_when(end, datetime.now()).removeprefix('at ')}." if end else ".")

    def _status(self, here: bool) -> str:
        if here and self.by_vorssaint():
            end = self._ends()
            return "Keep awake is on in Vorssaint" + (f", until {say_when(end, datetime.now()).removeprefix('at ')}." if end else ".")
        if self.holding():
            return "Yes, I'm keeping the PC awake" + (f" until {say_when(self._until, datetime.now()).removeprefix('at ')}." if self._until else ".")
        return "Keep awake is off."
