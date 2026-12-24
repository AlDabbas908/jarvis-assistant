"""Tells a wave and a raised palm from the ordinary things hands do. No pictures here, only where the points of a hand are.

A palm: an open hand, fingers up and the palm to the camera, held still for most of a second.
A wave: an open hand going from side to side, there and back at least twice.
After either, the hand has to go down before anything else counts.
"""
from __future__ import annotations

from collections import deque

import numpy as np

HOLD = 0.8          # seconds a palm is held
STILL = 0.22        # and how far it may drift meanwhile, in palm lengths
WAVE_WITHIN = 2.2   # seconds for the whole wave
SWING = 0.45        # how far each swing goes, in palm lengths
SWINGS = 4          # there, back, there, back
SMALLEST = 0.09     # of the picture's height: wrist to knuckles. Smaller is somebody further away, or a hand on the desk
DOWN = 0.7          # seconds without an open hand before the next one counts
LOST = 0.35         # seconds a hand may be missing in the middle of a wave
FINGERS = ((5, 6, 8), (9, 10, 12), (13, 14, 16), (17, 18, 20))  # knuckle, middle joint, tip


def _length(points: np.ndarray) -> float:
    """Wrist to knuckles, or the width of the palm where that is foreshortened."""
    return float(max(np.linalg.norm(points[9] - points[0]), 1.2 * np.linalg.norm(points[17] - points[5]), 1e-6))


def fingers_out(points: np.ndarray) -> int:
    n = 0
    for knuckle, joint, tip in FINGERS:
        first, rest = points[joint] - points[knuckle], points[tip] - points[joint]
        long = np.linalg.norm(first) + np.linalg.norm(rest)
        straight = np.linalg.norm(points[tip] - points[knuckle]) > 0.93 * long
        n += bool(straight and long > 0.55 * _length(points) and np.linalg.norm(points[tip] - points[0]) > 1.25 * np.linalg.norm(points[joint] - points[0]))
    return n


def lean(points: np.ndarray) -> float:
    """Degrees the hand is off upright, fingers up."""
    x, y = points[9] - points[0]
    return float(abs(np.degrees(np.arctan2(x, -y))))


def faces(points: np.ndarray, right: float) -> bool:
    """Whether it is the palm the camera sees, not the back or the edge of the hand."""
    a, b = points[5] - points[0], points[17] - points[0]
    turn = (a[0] * b[1] - a[1] * b[0]) / _length(points) ** 2
    return bool((turn < -0.25 and right > 0.7) or (turn > 0.25 and right < 0.3))


def is_palm(points: np.ndarray, right: float) -> bool:
    return fingers_out(points) == 4 and lean(points) < 25 and faces(points, right)


def is_open(points: np.ndarray) -> bool:
    """Looser, as a waving hand blurs and leans."""
    return fingers_out(points) >= 3 and lean(points) < 55


class Moves:
    """hand() is given each picture's hand, or None, and says "wave" or "palm" once when one is made."""

    def __init__(self):
        self._path: deque[tuple[float, float, float]] = deque()  # (when, x of the fingers, palm length) while the hand is open
        self._still: deque[tuple[float, float, float]] = deque()  # (when, x, y) of the middle of a palm
        self._seen = -9.0     # when an open hand was last seen
        self._wait = False    # something was just done: the hand goes down first
        self.holding = 0.0    # how much of a palm's time has gone by, 0 to 1

    def hand(self, now: float, points: np.ndarray | None, right: float = 0.5, height: float = 480, hands: int = 1) -> str | None:
        good = points is not None and hands < 2 and _length(points) > SMALLEST * height and is_open(points)
        if not good:
            self.holding = 0.0
            self._still.clear()
            if now - self._seen > LOST:
                self._path.clear()
            if now - self._seen > DOWN:
                self._wait = False
            return None
        self._seen = now
        if self._wait:
            return None
        size = _length(points)
        self._path.append((now, float(points[[8, 12, 16, 20], 0].mean()), size))
        while now - self._path[0][0] > WAVE_WITHIN:
            self._path.popleft()
        if self._waved():
            return self._made("wave")
        if not is_palm(points, right):
            self._still.clear()
            self.holding = 0.0
            return None
        x, y = points[[0, 5, 9, 13, 17]].mean(0)
        self._still.append((now, float(x), float(y)))
        while len(self._still) > 1 and max(np.ptp([s[1] for s in self._still]), np.ptp([s[2] for s in self._still])) > STILL * size:
            self._still.popleft()
        self.holding = min(1.0, (now - self._still[0][0]) / HOLD)
        return self._made("palm") if self.holding >= 1 and len(self._still) >= 5 else None

    def _made(self, what: str) -> str:
        self._path.clear()
        self._still.clear()
        self._wait, self.holding = True, 0.0
        return what

    def _waved(self) -> bool:
        """Four swings one after the other, each far enough."""
        if len(self._path) < 6:
            return False
        far = SWING * float(np.median([p[2] for p in self._path]))
        swings, way, turn = 0, 0, self._path[0][1]  # turn: the furthest it has got this way
        for _, x, _ in self._path:
            if way == 0:
                if abs(x - turn) >= far:
                    swings, way, turn = 1, (1 if x > turn else -1), x
            elif (x - turn) * way > 0:
                turn = x
            elif (turn - x) * way >= far:
                swings, way, turn = swings + 1, -way, x
        return swings >= SWINGS
