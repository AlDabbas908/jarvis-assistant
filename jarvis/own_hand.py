"""When he last pressed a key or moved the mouse himself. The system can't tell his hand from the user's, so while he guards the computer
(guard.py) everything that presses for him says so here first."""
import time

_last = float("-inf")


def moved():
    global _last
    _last = time.monotonic()


def lately(within: float = 1.0) -> bool:
    return time.monotonic() - _last < within
