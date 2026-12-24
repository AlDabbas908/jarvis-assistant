"""A return needs a local unlock or new input. The passage of time alone (including sleep) never counts."""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass

from .mac import IS_MAC
from .phone_alerts import OWN_DOING

SETTLE = 6.0  # MacLock reconnects within five seconds when it has only lost the connection
GAP = 30.0    # no samples for this long: take a fresh baseline before trusting the input clock


@dataclass(frozen=True)
class Presence:
    checked: float
    used: float                  # last local use before going away, held until the return is dealt with
    input_at: float
    locked: bool = False
    remote: bool = False
    back: float | None = None    # when the user came back, still waiting to speak


def observe(previous: Presence | None, now: float, idle: float | None, *, after: float, locked=False, remote=False,
            asked=0.0, elsewhere=0.0) -> Presence:
    """One clock, in seconds. Input on the lock screen, or caused by a request from elsewhere, isn't a return."""
    at = now - max(0, idle) if idle is not None else (previous.input_at if previous else now)
    if previous is None or now < previous.checked:
        return Presence(now, max(at, asked), at, locked, remote)
    used = previous.used
    heard = previous.checked < asked <= now
    if locked or remote:
        return Presence(now, used, at, locked, remote)  # even a request to unlock doesn't end a lock
    if previous.remote or (now - previous.checked > GAP and not previous.locked):
        return Presence(now, used, at)  # a wake or disconnect can reset the idle counter
    unlock = previous.locked and (not elsewhere or now > elsewhere + OWN_DOING)
    touched = idle is not None and idle <= SETTLE and at > previous.input_at + 0.2 and (not elsewhere or at > elsewhere + OWN_DOING)
    back = previous.back
    if back is None:
        local = max(now if unlock else used, at if touched else used, asked if heard else used)
        if local - used >= after:
            back = now
        else:
            used = local
    return Presence(now, used, at, back=back)


def session() -> tuple[bool, bool]:
    """(locked, remote or not on this console). Unknown sessions mustn't be taken for an unlock."""
    if os.environ.get("SSH_CONNECTION"):
        return False, True
    if IS_MAC:
        from .mac.native import session_state

        return session_state()
    if sys.platform != "win32":
        return False, True
    import ctypes

    kernel, user = ctypes.windll.kernel32, ctypes.windll.user32
    mine = ctypes.c_uint()
    if not kernel.ProcessIdToSessionId(os.getpid(), ctypes.byref(mine)) or mine.value != kernel.WTSGetActiveConsoleSessionId() or user.GetSystemMetrics(0x1000):
        return False, True
    # The input desktop is normally Default. Winlogon and the secure desktop are not ours to speak into.
    user.OpenInputDesktop.restype = ctypes.c_void_p
    desktop = user.OpenInputDesktop(0, False, 1)  # DESKTOP_READOBJECTS
    if not desktop:
        return True, False
    try:
        name, needed = ctypes.create_unicode_buffer(256), ctypes.c_uint()
        ok = user.GetUserObjectInformationW(ctypes.c_void_p(desktop), 2, name, ctypes.sizeof(name), ctypes.byref(needed))
        return not ok or name.value.lower() != "default", False
    finally:
        user.CloseDesktop(ctypes.c_void_p(desktop))
