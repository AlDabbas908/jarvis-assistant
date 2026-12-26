"""The mouse and keyboard of this computer, as the phone works them (phone_remote.py decides whether it may)."""
from __future__ import annotations

import time

from .actions.pc import IS_WINDOWS, ActionError
from .mac import IS_MAC

ONLY_THERE = "Only someone at the computer can answer what is on its screen now."
WHEEL = 2.0        # of a wheel's 120 to a notch, for each pixel a finger moves
LEAST_WHEEL = 30   # sent at a time: most programs scroll by parts of a notch
LINE = 18.0        # pixels a finger moves for a line, on a Mac
AGAIN = 0.4        # seconds in which a second click makes it a double click, on a Mac


def split(left: float, by: float) -> tuple[int, float]:
    """What of a movement can be done in whole steps, and what is kept for the next one."""
    whole = int(left + by)
    return whole, left + by - whole


def absolute(x: int, y: int, desk: tuple[int, int, int, int]) -> tuple[int, int]:
    """A pixel as Windows takes a place on the whole desk (left, top, width, height): from 0 to 65535 over all the monitors."""
    left, top, wide, high = desk
    x, y = max(0, min(wide - 1, x - left)), max(0, min(high - 1, y - top))
    return -(-x * 65536 // wide) if x else 0, -(-y * 65536 // high) if y else 0


class Hands:
    """What both kinds of computer have in common. pc: a WindowsPC or MacPC, screen: a WindowsScreen or MacScreen."""

    def __init__(self, pc, screen):
        self.pc, self.screen = pc, screen
        self._rest = [0.0, 0.0]
        self._wheel = [0.0, 0.0]

    def program(self, under: bool) -> str:
        """Which program would get it: the one under the pointer, or the one in front."""
        return self.screen.program_at(*self.screen.pointer()) if under else self.screen.front_program()

    def escaped(self) -> bool:
        return self.screen.escape_pressed()

    def _by(self, dx: float, dy: float) -> tuple[int, int]:
        (x, self._rest[0]), (y, self._rest[1]) = split(self._rest[0], dx), split(self._rest[1], dy)
        return x, y

    def text(self, words: str):
        self.pc.type_text(words)

    def key(self, combo: str):
        self.pc.press(combo)


class WindowsHands(Hands):
    MOVE, DESK, ABSOLUTE = 0x0001, 0x4000, 0x8000
    DOWN_UP = {"left": (0x02, 0x04), "right": (0x08, 0x10)}

    def _press(self, flags: int, data: int = 0, x: int = 0, y: int = 0):
        """As screen.py's, but it says so when Windows takes nothing: its lock screen, or "do you want to allow this app"."""
        import ctypes

        from . import own_hand
        from .actions import pc

        i = pc._INPUT()
        i.type = 0
        i.u.mi = pc._MOUSEINPUT(x, y, data & 0xFFFFFFFF, flags, 0, 0)
        own_hand.moved()
        if not ctypes.windll.user32.SendInput(1, (pc._INPUT * 1)(i), ctypes.sizeof(pc._INPUT)):
            raise ActionError(ONLY_THERE)

    def move(self, dx: float, dy: float, held: bool = False):
        x, y = self._by(dx, dy)
        if not (x or y):
            return
        u = self.screen._user32()
        at = self.screen.pointer()
        desk = tuple(u.GetSystemMetrics(n) for n in (76, 77, 78, 79))  # all the monitors together
        to = absolute(at[0] + x, at[1] + y, desk)
        self._press(self.MOVE | self.DESK | self.ABSOLUTE, x=to[0], y=to[1])

    def button(self, which: str, down: bool):
        self._press(self.DOWN_UP[which][0 if down else 1])

    def click(self, which: str):
        self.button(which, True)
        self.button(which, False)

    def scroll(self, dx: float, dy: float):
        for i, (by, flag) in enumerate(((-dx, 0x1000), (dy, 0x0800))):  # the page goes with the finger
            self._wheel[i] += by * WHEEL
            units = int(self._wheel[i] / LEAST_WHEEL) * LEAST_WHEEL
            if units:
                self._wheel[i] -= units
                self._press(flag, units)


class MacHands(Hands):
    def __init__(self, pc, screen):
        super().__init__(pc, screen)
        self._last, self._times = (0.0, (0, 0)), 0

    def move(self, dx: float, dy: float, held: bool = False):
        from .mac import native

        x, y = self._by(dx, dy)
        if not (x or y):
            return
        at = native.pointer()
        x, y = at[0] + x, at[1] + y
        screens = [s["full"] for s in native.screens()]
        if not any(f[0] <= x < f[2] and f[1] <= y < f[3] for f in screens):  # it stays on the screen it was on
            f = next((f for f in screens if f[0] <= at[0] < f[2] and f[1] <= at[1] < f[3]), screens[0])
            x, y = max(f[0], min(f[2] - 1, x)), max(f[1], min(f[3] - 1, y))
        native.mouse(6 if held else 5, x, y)

    def button(self, which: str, down: bool):
        from .mac import native

        kinds, at = self.screen.DOWN_UP[which], native.pointer()
        if down:
            when, where = self._last
            near = max(abs(at[0] - where[0]), abs(at[1] - where[1])) < 6
            self._times = self._times + 1 if time.monotonic() - when < AGAIN and near else 1
            self._last = time.monotonic(), at
        native.mouse(kinds[0 if down else 1], *at, kinds[2], max(1, self._times))

    def click(self, which: str):
        self.button(which, True)
        self.button(which, False)

    def scroll(self, dx: float, dy: float):
        from .mac import native

        self._wheel[1] += dy / LINE
        lines = int(self._wheel[1])
        if lines:
            self._wheel[1] -= lines
            native.scroll(lines)


def make_hands(pc, screen) -> Hands | None:
    """For this computer. None where there is no mouse to work."""
    return WindowsHands(pc, screen) if IS_WINDOWS else MacHands(pc, screen) if IS_MAC else None
