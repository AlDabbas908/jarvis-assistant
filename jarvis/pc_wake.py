"""Waking the computer at a set time, and keeping it up while there is something to do (one_job.py).

Windows: a waitable timer wakes a PC from sleep. It does so only with "Allow wake timers" on in the power plan, and it isn't
certain on PCs that sleep the newer way (Modern Standby), which most new laptops do. There, and on a Mac, where it takes an
administrator, Jarvis keeps the computer from falling asleep by itself instead, as long as it is plugged in.
After waking by itself Windows goes back to sleep once nothing keeps it up any more, so nobody has to send it there.
Nothing here wakes a computer that is switched off.
"""
from __future__ import annotations

import sys
from datetime import datetime

IS_MAC = sys.platform == "darwin"
_NOT_SUPPORTED = 50
_SLEEP = "238c9fa8-0aad-41ed-83f4-97be242c8f20"   # the power plan's settings for sleep
_TIMERS = "bd3b718a-0680-4d9d-8ab2-e1d2b4ac806d"  # and among them, "Allow wake timers": 0 no, 1 yes, 2 only Windows's own


class Windows:
    """The calls themselves."""

    def __init__(self):
        self._handle = None

    def timer(self, at: datetime | None) -> bool:
        """Wake the PC then (None: don't after all). Whether Windows took it."""
        import ctypes
        from ctypes import wintypes

        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateWaitableTimerW.restype = wintypes.HANDLE
        k.CreateWaitableTimerW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        k.SetWaitableTimer.argtypes = [wintypes.HANDLE, ctypes.POINTER(ctypes.c_longlong), wintypes.LONG, ctypes.c_void_p, ctypes.c_void_p, wintypes.BOOL]
        k.CancelWaitableTimer.argtypes = [wintypes.HANDLE]
        if self._handle is None:
            if at is None:
                return True
            self._handle = k.CreateWaitableTimerW(None, True, None)
            if not self._handle:
                self._handle = None
                return False
        if at is None:
            return bool(k.CancelWaitableTimer(self._handle))
        due = ctypes.c_longlong(int((at.timestamp() + 11644473600) * 10_000_000))  # since 1601, in UTC
        ctypes.set_last_error(0)
        return bool(k.SetWaitableTimer(self._handle, ctypes.byref(due), 0, None, None, True)) and ctypes.get_last_error() != _NOT_SUPPORTED

    def allowed(self, plugged: bool) -> bool:
        """Whether a PC that sleeps would be woken: it sleeps the older way (S3), and its power plan lets timers wake it."""
        import ctypes
        import uuid

        p = ctypes.WinDLL("powrprof")
        p.GetPwrCapabilities.restype = ctypes.c_ubyte
        can = (ctypes.c_ubyte * 256)()  # a SYSTEM_POWER_CAPABILITIES, of which SystemS3 is the sixth byte
        if not p.GetPwrCapabilities(ctypes.byref(can)) or not can[5]:
            return False
        plan, value = ctypes.c_void_p(), ctypes.c_uint32()
        guid = lambda s: (ctypes.c_ubyte * 16)(*uuid.UUID(s).bytes_le)
        p.PowerGetActiveScheme.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        if p.PowerGetActiveScheme(None, ctypes.byref(plan)):
            return False
        try:
            read = p.PowerReadACValueIndex if plugged else p.PowerReadDCValueIndex
            read.argtypes = [ctypes.c_void_p] * 5
            return read(None, plan, ctypes.byref(guid(_SLEEP)), ctypes.byref(guid(_TIMERS)), ctypes.byref(value)) == 0 and value.value == 1
        finally:
            free = ctypes.WinDLL("kernel32").LocalFree
            free.argtypes = [ctypes.c_void_p]
            free(plan)


class Waker:
    """Used from one thread only (one_job.py's own), but for way()."""

    def __init__(self, hands=None, awake=None, plugged=None):
        from .lessons import Awake
        from .wake_up import plugged_in

        self.hands = hands if hands is not None else Windows() if sys.platform == "win32" else None
        self.awake, self.plugged = awake or Awake, plugged or plugged_in
        self._set: datetime | None = None
        self._refused = False
        self._up = None

    def way(self) -> str:
        """How a job gets done at a time when the computer would be asleep: "wake" it then, "stay" up until then, or "" if neither
        can be counted on."""
        plugged = bool(self.plugged())
        try:
            if self.hands and not self._refused and self.hands.allowed(plugged):
                return "wake"
        except Exception as e:
            print(f"[wake] couldn't ask Windows about its wake timers: {e.__class__.__name__}: {e}")
        return "stay" if plugged else ""

    def at(self, when: datetime | None):
        """Wake the computer then, instead of at whatever was set before."""
        if when == self._set or self.hands is None:
            return
        self._set = when
        try:
            took = self.hands.timer(when)
        except Exception as e:
            print(f"[wake] {e.__class__.__name__}: {e}")
            took = False
        if when is not None:
            self._refused = not took
        if not took:
            self._set = None  # so it is tried again

    def hold(self, wanted: bool):
        """Keep it from going to sleep by itself, or let it. The display may go off."""
        if wanted and self._up is None:
            self._up = self.awake()
            self._up.on()
        elif not wanted and self._up is not None:
            up, self._up = self._up, None
            up.off()
