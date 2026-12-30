"""Hold a key, talk, let go, and it is typed at the cursor: voice typing for one sentence, with no "start typing" and "stop typing".

The key is the right Ctrl, or the right Option on a Mac (`dictation: hold_key`). It does what it always did as well: a quick press,
or one with any other key, is an ordinary shortcut and nothing is recorded. While it is held what is said goes only here, so
"Jarvis" in the middle of a sentence doesn't call him. It is off in games, in a lesson, on the lock screen and while the microphone is muted.

The keyboard is only asked whether that one key is down, and, while it is, whether another is too.
"""
from __future__ import annotations

import threading
import time

import numpy as np

from .mac import IS_MAC

HELD = 0.3          # seconds before it counts as holding it
LOOK = 0.03
LONGEST = 120.0     # seconds of talking
SHORTEST = 0.4      # less of it than this is nothing said

_WINDOWS = {"right ctrl": 0xA3, "right control": 0xA3, "right shift": 0xA1, "right alt": 0xA5, "menu": 0x5D, "insert": 0x2D, "pause": 0x13, "scroll lock": 0x91,
            **{f"f{n}": 0x6F + n for n in range(1, 25)}}
_ALSO = {0xA3: (0x11,), 0xA1: (0x10,), 0xA5: (0x12, 0x11, 0xA2)}  # what else is down with it. The right Alt is also Ctrl+Alt on many keyboards
_MAC = {"right option": 61, "right alt": 61, "right command": 54, "right cmd": 54, "right ctrl": 62, "right control": 62, "right shift": 60,
        "f5": 96, "f6": 97, "f7": 98, "f8": 100, "f9": 101, "f10": 109, "f11": 103, "f12": 111, "f13": 105, "f14": 107, "f15": 113, "f16": 106, "f17": 64, "f18": 79, "f19": 80}
_OFF = {"", "off", "none", "no", "false"}


class WindowsKey:
    def __init__(self, name: str):
        import ctypes

        self.code = _WINDOWS[name]
        self.own = {self.code, *_ALSO.get(self.code, ())}
        self._state = ctypes.windll.user32.GetAsyncKeyState

    def down(self) -> bool:
        return bool(self._state(self.code) & 0x8000)

    def others(self) -> bool:
        """Not asked unless the key is down, and never about the mouse: asking takes note of a press, which Window.touched() goes by."""
        return any([self._state(k) & 0x8000 for k in range(8, 0xFF) if k not in self.own])


class MacKey:
    def __init__(self, name: str):
        from .mac import native

        self.code, self.own, self._quartz, self._hid = _MAC[name], set(), native.quartz(), native.HID
        self._modifier, self._typed = 54 <= self.code <= 63, 0

    def _count(self) -> int:
        return int(self._quartz.CGEventSourceCounterForEventType(self._hid, 10))

    def down(self) -> bool:
        down = bool(self._quartz.CGEventSourceKeyState(self._hid, self.code))
        if not down:
            self._typed = self._count()
        return down

    def others(self) -> bool:
        return self._modifier and self._count() != self._typed  # an F key counts itself, again and again


def the_key(name: str):
    """Raises KeyError for one it doesn't know."""
    name = " ".join(str(name).lower().replace("_", " ").replace("+", " ").split())
    if name == "auto":
        name = "right option" if IS_MAC else "right ctrl"
    return MacKey(name) if IS_MAC else WindowsKey(name)


def said_key(name: str) -> str:
    name = " ".join(str(name).lower().replace("_", " ").split())
    return ("right Option" if IS_MAC else "right Ctrl") if name == "auto" else name.title().replace("Right", "right")


class HoldKey:
    def __init__(self, key, start, finish, cancel, clock=time.monotonic):
        """start(): it is being held; False if this isn't a time for it. finish(): let go. cancel(): it was a shortcut after all, also when start() wasn't reached."""
        self.key, self.start, self.finish, self.cancel, self.clock = key, start, finish, cancel, clock
        self._since: float | None = None
        self._doing = ""  # "", "held" or "ignored" (until it is let go)

    def look(self):
        """Call it many times a second."""
        if not self.key.down():
            doing, self._doing, self._since = self._doing, "", None
            if doing == "held":
                self.finish()
            return
        if self._doing == "ignored":
            return
        now = self.clock()
        if self.key.others():
            self._doing = "ignored"
            self.cancel()
        elif self._since is None:
            self._since = now
        elif self._doing != "held":
            if now - self._since >= HELD:
                self._doing = "held" if self.start() else "ignored"
        elif now - self._since > LONGEST:
            self._doing = "ignored"
            self.finish()

    def run(self, stop):
        while not stop.wait(LOOK):
            try:
                self.look()
            except Exception as e:  # once mustn't be the end of it
                self._doing, self._since = "ignored", None
                print(f"[hold key] {e.__class__.__name__}: {e}")
                stop.wait(1)


class HoldToType:
    """What happens between pressing and letting go."""

    def __init__(self, mic, hear, put, may=lambda: "", show=lambda on: None, say=lambda text: None, hush=lambda: None, log=None, *, level=None, nothing=lambda: None):
        """hear(audio): speech to text. put(text): types it, and returns (what was typed, what to say if it couldn't be).
        may(): "" or why not now. show(on): on his screen. say(text): out loud. hush(): stops him talking."""
        self.mic, self.hear, self.put, self.may, self.show, self.say, self.hush, self.log = mic, hear, put, may, show, say, hush, log
        self.level, self.nothing = level, nothing
        self.on = False
        self.curtain = lambda: 0
        self.allowed = lambda: True  # rechecked when a recording or transcription finishes
        self._frames: list[np.ndarray] = []
        self._writing = threading.Lock()  # one after the other, in the order they were said

    def _collect(self, frame):
        self._frames.append(frame)
        if self.level:
            self.level(min(1.0, float(np.abs(frame.astype(np.float32)).mean()) / 4000))

    def start(self) -> bool:
        self._started = self.curtain()
        if self.may() or not self.allowed():
            return False
        self._frames = list(self.mic.recent())  # they began to talk as they pressed it
        self.on, self.mic.aside = True, self._collect
        threading.Thread(target=self.hush, daemon=True).start()
        self.show(True)
        return True

    def cancel(self):
        if not self.on:
            return
        self.on, self.mic.aside = False, None
        self._frames = []
        self.show(False)

    def finish(self):
        self.on, self.mic.aside = False, None
        frames, self._frames = self._frames, []
        self.show(False)
        threading.Thread(target=self._write, args=(frames, self._started), daemon=True).start()

    def _write(self, frames: list[np.ndarray], started=None):
        def allowed():
            return self.allowed() and (started is None or started == self.curtain())

        with self._writing:
            try:
                if not allowed() or len(frames) * 0.08 < SHORTEST or not any(f.any() for f in frames):
                    return self.nothing()
                text = self.hear(np.concatenate(frames).astype(np.float32) / 32768.0)
                if not text or not allowed():
                    return self.nothing()
                typed, problem = self.put(text)
                if self.log:
                    self.log.write("heard", text=text, note="held the key to type", typed=typed or None)
                if problem:
                    self.say(problem)
            except Exception as e:
                self.nothing()
                print(f"[dictation] {e.__class__.__name__}: {e}")
                if self.log:
                    self.log.error("hold_key", e)


def off(name) -> bool:
    return name is None or name is False or str(name).strip().lower() in _OFF
