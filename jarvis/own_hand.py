"""When he last pressed a key or moved the mouse himself. The system can't tell his hand from the user's, so while he guards the computer
(guard.py) everything that presses for him says so here first."""
import time

_last = float("-inf")


def moved():
    global _last
    _last = time.monotonic()


def lately(within: float = 1.0) -> bool:
    return time.monotonic() - _last < within


def at() -> float:
    """When that was, by time.monotonic()."""
    return _last


# The user's phone can press and move here too (phone_remote.py). That isn't someone at this computer either.
phone = float("-inf")  # when it last did
_hand = 0.0            # and when somebody here last had, before it


def hand_left(when: float):
    global _hand
    _hand = when


def since_a_hand(idle: float) -> float:
    """The seconds since someone at this computer touched it, from the seconds since anything did."""
    now = time.monotonic()
    return max(idle, now - _hand) if now - idle <= phone + 0.5 else idle
