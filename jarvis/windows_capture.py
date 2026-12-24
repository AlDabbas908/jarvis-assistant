"""Windows Graphics Capture. Pin a window, never a rectangle of desktop someone else could move into.

gdigrab uses GDI (some accelerated windows paint black) and ddagrab gets a whole display. Windows' compositor
can give us either, with the cursor. The small piece of WinRT/D3D11 below uses the system DLLs directly.
"""
from __future__ import annotations

import ctypes as c
import sys
import threading
from contextlib import ExitStack, contextmanager
from ctypes import wintypes as w
from dataclasses import dataclass
from functools import cache
from uuid import UUID

from .actions.pc import ActionError
from .screen_video import FPS

LOCKED = "I can't record while the computer is locked."
SECRET = "I can't record with a password box in focus."
PRIVATE = "I couldn't check whether it's safe to record."
GONE = "The window closed, so I stopped."
P = c.c_void_p
N = c.c_uint


@cache
def _user():
    user = c.WinDLL("user32")
    user.OpenInputDesktop.restype = P
    user.SetThreadDpiAwarenessContext.restype = P
    return user


def _unlocked():
    user = _user()
    desktop = user.OpenInputDesktop(0, False, 1)  # DESKTOP_READOBJECTS, never switch desktops
    if not desktop:
        return False
    try:
        name = c.create_unicode_buffer(256)
        return bool(user.GetUserObjectInformationW(P(desktop), 2, name, c.sizeof(name), None) and name.value.lower() == "default")
    finally:
        user.CloseDesktop(P(desktop))


@dataclass(frozen=True)
class Target:
    name: str
    monitor: int = 0
    windows: tuple = ()


def pin(name: str) -> Target:
    """Remember which display or window he meant before he hears the reply. No pictures or titles."""
    if sys.platform != "win32" or sys.getwindowsversion().build < 19041:
        raise ActionError("I need Windows 10 version 2004 or later to record the screen.")
    import win32api
    import win32gui as gui
    import win32process

    if not _unlocked():
        raise ActionError(LOCKED)
    if name == "screen":
        user = _user()
        before = user.SetThreadDpiAwarenessContext(P(-4))
        try:
            return Target(name, int(win32api.MonitorFromPoint(gui.GetCursorPos(), 2)))
        finally:
            user.SetThreadDpiAwarenessContext(P(before))
    if name == "window":
        hwnd = gui.GetForegroundWindow()
        if not hwnd or gui.GetClassName(hwnd) in ("Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"):
            raise ActionError("Bring the window you want to the front first.")
        return Target(name, windows=((hwnd, win32process.GetWindowThreadProcessId(hwnd)),))
    windows = []

    def look(hwnd, _):
        if gui.IsWindowVisible(hwnd) and not gui.IsIconic(hwnd):
            windows.append((hwnd, win32process.GetWindowThreadProcessId(hwnd)))

    gui.EnumWindows(look, None)
    return Target(name, windows=tuple(windows))


def _cloaked(hwnd) -> bool:
    hidden = w.DWORD()
    c.windll.dwmapi.DwmGetWindowAttribute(P(hwnd), 14, c.byref(hidden), c.sizeof(hidden))  # another virtual desktop
    return bool(hidden.value)


def _window(target: Target):
    import win32gui as gui
    from .actions.screen import WindowsScreen
    from .actions.windows import is_display

    if target.name == "window":
        return target.windows[0]
    for hwnd, owner in target.windows:
        if not gui.IsWindow(hwnd) or _cloaked(hwnd) or not gui.GetWindowTextLength(hwnd):
            continue
        if WindowsScreen()._program(hwnd).lower() == target.name + ".exe" and not is_display(gui.GetWindowText(hwnd)):
            return hwnd, owner
    raise ActionError("Open that app and bring its window up first.")


def _automation():
    from .actions.front_text import FrontText

    return FrontText(None)._start()[0], c.WinDLL("ole32").CoUninitialize


class Focus:
    """One outstanding request at most. UI Automation may wait on a hung app, but the stop button can't."""

    def __init__(self, connect=None):
        self._ask, self._done = threading.Event(), threading.Event()
        self._done.set()
        self._closed, self._password = False, None
        threading.Thread(target=self._run, args=(connect or _automation,), daemon=True, name="recording focus").start()

    def _run(self, connect):
        try:
            uia, release = connect()  # create, use and release the COM object on this thread
        except Exception:
            return  # the recorder will time out without permission
        try:
            while True:
                self._ask.wait()
                self._ask.clear()
                if self._closed:
                    return
                try:
                    element = uia.GetFocusedElement()
                    self._password = bool(element.CurrentIsPassword) if element else None
                except Exception:
                    self._password = None
                finally:
                    element = None
                self._done.set()
        finally:
            del uia
            release()

    def password(self) -> bool | None:
        if not self._done.is_set():
            return None
        if self._password:
            return True  # even a late warning counts. A late all-clear never does.
        self._done.clear()
        self._ask.set()
        return self._password if self._done.wait(1 / FPS) else None

    def close(self):
        self._closed = True
        self._ask.set()  # never join a thread that could still be inside GetFocusedElement


class Desktop:
    def __init__(self, target: Target):
        self.window, self.monitor = None, target.monitor
        if not self.monitor:
            self.window, self.owner = _window(target)
        self.focus = Focus()

    def check(self) -> bool:
        """False means focus is uncertain. A locked desktop, lost window or password still ends the take."""
        import win32api
        import win32gui
        import win32process

        if not _unlocked():
            raise ActionError(LOCKED)
        if self.window:
            if not win32gui.IsWindow(self.window) or win32process.GetWindowThreadProcessId(self.window) != self.owner:
                raise ActionError(GONE)
            if win32gui.IsIconic(self.window) or not win32gui.IsWindowVisible(self.window) or _cloaked(self.window):
                raise ActionError("The window was minimised or hidden, so I stopped.")
            self.monitor = win32api.MonitorFromWindow(self.window, 2)
        try:
            self.area = win32api.GetMonitorInfo(self.monitor)["Work"]
        except Exception:
            raise ActionError("That display isn't connected any more.") from None
        secret = self.focus.password()
        if secret:
            raise ActionError(SECRET)
        return secret is False

    def open(self):
        return Capture(self.window, int(self.monitor))


@contextmanager
def desktop(target: Target):
    _user().SetThreadDpiAwarenessContext(P(-4))  # physical pixels, including across monitors
    if not _unlocked():
        raise ActionError(LOCKED)
    runtime = c.OleDLL("combase")
    runtime.RoInitialize(0)
    try:
        here = Desktop(target)
        try:
            yield here
        finally:
            here.focus.close()
    finally:
        c.WinDLL("combase").RoUninitialize()


# The vtable slots here are those in windows.graphics.capture.h, its interop headers, and d3d11.h.
def _iid(guid):
    return (c.c_byte * 16).from_buffer_copy(UUID(guid).bytes_le)


def _call(obj, slot, *args, result="HRESULT"):
    if not obj:
        raise OSError("Windows didn't return a capture object")
    types = [w.SIZE if isinstance(a, w.SIZE) else N if isinstance(a, int) else P for a in args]
    fn = c.WINFUNCTYPE(c.HRESULT if result == "HRESULT" else result, P, *types)
    method = c.cast(obj, c.POINTER(c.POINTER(P)))[0][slot]
    return fn(method)(obj, *args)


def _release(obj):
    if obj:
        _call(obj, 2, result=N)


def _close(obj):
    closer = P()
    _call(obj, 0, _iid("30d5a829-7fa4-4026-83bb-d75bae4ea99e"), c.byref(closer))  # IClosable
    try:
        _call(closer, 6)
    finally:
        _release(closer)


def _get(held, obj, slot, *args, close=False):
    got = P()
    _call(obj, slot, *args, c.byref(got))
    if got:
        held.callback(_release, got)
        if close:
            held.callback(_close, got)
    return got


def _factory(held, name, iid):
    rt = c.OleDLL("combase")
    name = "Windows.Graphics.Capture." + name
    string, factory = P(), P()
    rt.WindowsCreateString(c.c_wchar_p(name), len(name), c.byref(string))
    try:
        rt.RoGetActivationFactory(string, _iid(iid), c.byref(factory))
    finally:
        rt.WindowsDeleteString(string)
    held.callback(_release, factory)
    return factory


class _Map(c.Structure):
    _fields_ = [("data", P), ("pitch", N), ("depth", N)]


class Capture:
    """Poll a free-threaded two-frame pool. Return the last texture to Windows before encoding it."""

    def __init__(self, window, monitor):
        with ExitStack() as held:
            d3d = c.OleDLL("d3d11")
            self.device, self.context, inspectable = P(), P(), P()
            d3d.D3D11CreateDevice(None, 1, None, 0x20, None, 0, 7, c.byref(self.device), None, c.byref(self.context))
            held.callback(_release, self.device)
            held.callback(_release, self.context)
            dxgi = _get(held, self.device, 0, _iid("54ec77fa-1377-44e6-8c32-88fd5f44c84c"))
            d3d.CreateDirect3D11DeviceFromDXGIDevice(dxgi, c.byref(inspectable))
            held.callback(_release, inspectable)
            self.runtime = _get(held, inspectable, 0, _iid("a37624ab-8d5f-4650-9d3e-9eae3d9bc670"))
            items = _factory(held, "GraphicsCaptureItem", "3628e81b-3cac-4c60-b7f4-23ce0e0c3356")
            item = _get(held, items, 3 if window else 4, P(window or monitor), _iid("79c3f95b-31f7-4ec2-a464-632ef5d30760"))
            self.size = w.SIZE()
            _call(item, 7, c.byref(self.size))
            pools = _factory(held, "Direct3D11CaptureFramePool", "589b103f-6bbc-5df5-a991-02e28b3b66d5")
            self.pool = _get(held, pools, 6, self.runtime, 87, 2, self.size, close=True)  # B8G8R8A8_UNORM
            session = _get(held, self.pool, 10, item, close=True)
            cursor = _get(held, session, 0, _iid("2c39ae40-7d2e-5044-804e-8b6799d4cf9e"))
            _call(cursor, 7, 1)
            self.staging = P()
            _call(session, 6)  # StartCapture
            self.held = held.pop_all()

    def read(self):
        with ExitStack() as held:
            frame = _get(held, self.pool, 7, close=True)  # TryGetNextFrame
            if not frame:
                return None
            size = w.SIZE()
            _call(frame, 8, c.byref(size))
            if min(size.cx, size.cy) < 1:
                raise ActionError("The window is no longer visible.")
            if (size.cx, size.cy) == (self.size.cx, self.size.cy):
                surface = _get(held, frame, 6)
                access = _get(held, surface, 0, _iid("a9b3d012-3df2-4ee3-b8d1-8695f457d3c1"))
                texture = _get(held, access, 3, _iid("6f15aaf2-d208-4e89-9ab4-489535d34f9c"))
                return self._pixels(texture)
        # Recreate only after releasing the outstanding frame. Never copy undefined pixels around a resized window.
        _call(self.pool, 6, self.runtime, 87, 2, size)
        _release(self.staging)
        self.staging, self.size = P(), size
        return None

    def _pixels(self, texture):
        import av
        import numpy as np

        w, h = self.size.cx, self.size.cy
        if not self.staging:
            desc = (N * 11)(w, h, 1, 1, 87, 1, 0, 3, 0, 0x20000, 0)  # D3D11_TEXTURE2D_DESC, staging, CPU read
            _call(self.device, 5, desc, None, c.byref(self.staging))
        _call(self.context, 47, self.staging, texture, result=None)  # CopyResource
        mapped = _Map()
        _call(self.context, 14, self.staging, 0, 1, 0, c.byref(mapped))  # Map for reading
        try:
            if not mapped.data or mapped.pitch < w * 4:
                raise OSError("No picture")
            data = (c.c_ubyte * (h * mapped.pitch)).from_address(mapped.data)
            pixels = np.ndarray((h, w, 4), np.uint8, data, strides=(mapped.pitch, 4, 1))
            return av.VideoFrame.from_ndarray(pixels, format="bgra")
        finally:
            _call(self.context, 15, self.staging, 0, result=None)

    def close(self):
        _release(self.staging)
        self.staging = P()
        self.held.close()
