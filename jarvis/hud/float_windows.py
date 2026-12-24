"""The see-through windows floating.py draws in, on Windows. Each is made never to be activated, so none can take the focus even as it
is made, and is left out of screenshots; where Windows can't do that (before Windows 10 version 2004) nothing is shown."""
from __future__ import annotations

import ctypes
import os
import sys
import time
from ctypes import wintypes as w
from types import SimpleNamespace

LRESULT = ctypes.c_ssize_t
_callback = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)  # this file has to load anywhere (updates.check), though it only works on Windows
PROC = _callback(LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
LAYERED, THROUGH, TOOL, TOP, NEVER = 0x80000, 0x20, 0x80, 0x8, 0x08000000
ESC = 7  # the hotkey's number


class WindowClass(ctypes.Structure):
    _fields_ = [("style", w.UINT), ("proc", PROC), ("a", ctypes.c_int), ("b", ctypes.c_int), ("instance", w.HINSTANCE), ("icon", w.HANDLE),
                ("cursor", w.HANDLE), ("brush", w.HANDLE), ("menu", w.LPCWSTR), ("name", w.LPCWSTR)]


class Header(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("wide", w.LONG), ("high", w.LONG), ("planes", w.WORD), ("bits", w.WORD), ("compression", w.DWORD),
                ("bytes", w.DWORD), ("x", w.LONG), ("y", w.LONG), ("used", w.DWORD), ("important", w.DWORD)]


class Blend(ctypes.Structure):
    _fields_ = [("op", ctypes.c_byte), ("flags", ctypes.c_byte), ("alpha", ctypes.c_ubyte), ("format", ctypes.c_byte)]


def _library(name: str, **calls):
    if sys.platform != "win32":
        return None
    lib = ctypes.WinDLL(name, use_last_error=True)
    for call, (gives, *takes) in calls.items():
        fn = getattr(lib, call)
        fn.restype, fn.argtypes = gives, takes
    return lib


P = ctypes.POINTER
_ENUM = _callback(w.BOOL, w.HWND, w.LPARAM)
user = _library(
    "user32", DefWindowProcW=(LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM), RegisterClassW=(w.ATOM, P(WindowClass)), LoadCursorW=(w.HANDLE, w.HINSTANCE, ctypes.c_void_p),
    CreateWindowExW=(w.HWND, w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID),
    SetWindowDisplayAffinity=(w.BOOL, w.HWND, w.DWORD), ShowWindow=(w.BOOL, w.HWND, ctypes.c_int), GetDC=(w.HDC, w.HWND), ReleaseDC=(ctypes.c_int, w.HWND, w.HDC),
    SetWindowPos=(w.BOOL, w.HWND, w.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.UINT),
    UpdateLayeredWindow=(w.BOOL, w.HWND, w.HDC, P(w.POINT), P(w.SIZE), w.HDC, P(w.POINT), w.DWORD, P(Blend), w.DWORD),
    PeekMessageW=(w.BOOL, P(w.MSG), w.HWND, w.UINT, w.UINT, w.UINT), DispatchMessageW=(LRESULT, P(w.MSG)), GetCursorPos=(w.BOOL, P(w.POINT)),
    MsgWaitForMultipleObjects=(w.DWORD, w.DWORD, w.LPVOID, w.BOOL, w.DWORD, w.DWORD), RegisterHotKey=(w.BOOL, w.HWND, ctypes.c_int, w.UINT, w.UINT),
    UnregisterHotKey=(w.BOOL, w.HWND, ctypes.c_int), GetAsyncKeyState=(ctypes.c_short, ctypes.c_int), SystemParametersInfoW=(w.BOOL, w.UINT, w.UINT, w.LPVOID, w.UINT),
    GetSystemMetrics=(ctypes.c_int, ctypes.c_int), SetProcessDpiAwarenessContext=(w.BOOL, ctypes.c_void_p), EnumWindows=(w.BOOL, _ENUM, w.LPARAM),
    GetClassNameW=(ctypes.c_int, w.HWND, w.LPWSTR, ctypes.c_int), GetWindowTextW=(ctypes.c_int, w.HWND, w.LPWSTR, ctypes.c_int), IsIconic=(w.BOOL, w.HWND),
    IsWindowVisible=(w.BOOL, w.HWND), DestroyWindow=(w.BOOL, w.HWND))
gdi = _library("gdi32", CreateCompatibleDC=(w.HDC, w.HDC), DeleteDC=(w.BOOL, w.HDC), DeleteObject=(w.BOOL, w.HANDLE), SelectObject=(w.HANDLE, w.HDC, w.HANDLE),
               CreateDIBSection=(w.HANDLE, w.HDC, P(Header), w.UINT, P(ctypes.c_void_p), w.HANDLE, w.DWORD))
kernel = _library("kernel32", GetModuleHandleW=(w.HMODULE, w.LPCWSTR))


def minimised(titles: tuple[str, ...]) -> bool:
    """Whether his window is there, and minimised. titles: how it is called, the last being how its name may begin (in a lesson)."""
    found = []

    def look(hwnd, _):
        name = ctypes.create_unicode_buffer(64)
        user.GetClassNameW(hwnd, name, 64)
        if name.value == "Chrome_WidgetWin_1" and user.IsWindowVisible(hwnd):  # Edge's and Chrome's
            title = ctypes.create_unicode_buffer(128)
            user.GetWindowTextW(hwnd, title, 128)
            if title.value in titles[:-1] or title.value.startswith(titles[-1]):
                found.append(bool(user.IsIconic(hwnd)))
        return True
    user.EnumWindows(_ENUM(look), 0)
    return bool(found) and all(found)


class Pane:
    def __init__(self, click=None, *, require_exclusion=True):
        self.click, self.up, self._held, self._size = click, False, None, None
        style = LAYERED | TOOL | TOP | NEVER | (0 if click else THROUGH)
        self.hwnd = user.CreateWindowExW(style, "JarvisFloating", "Jarvis floating", 0x80000000, 0, 0, 1, 1, None, None, kernel.GetModuleHandleW(None), None)
        if not self.hwnd:
            raise ctypes.WinError(ctypes.get_last_error())
        if not user.SetWindowDisplayAffinity(self.hwnd, 0x11) and require_exclusion and not os.environ.get("JARVIS_FLOATING_SEEN"):  # WDA_EXCLUDEFROMCAPTURE
            user.DestroyWindow(self.hwnd)
            raise OSError("Windows can't leave it out of screenshots")
        if require_exclusion and os.environ.get("JARVIS_FLOATING_SEEN"):  # for a test that looks at the screen
            user.SetWindowDisplayAffinity(self.hwnd, 0)
        PANES[self.hwnd] = self

    def _paper(self, wide: int, high: int):
        """Somewhere to draw a picture this big, kept for the next one."""
        if self._size != (wide, high):
            self._let_go()
            dots = ctypes.c_void_p()
            head = Header(ctypes.sizeof(Header), wide, -high, 1, 32)
            dc = gdi.CreateCompatibleDC(None)
            bitmap = gdi.CreateDIBSection(dc, ctypes.byref(head), 0, ctypes.byref(dots), None, 0)
            if not dc or not bitmap or not dots:
                if bitmap:
                    gdi.DeleteObject(bitmap)
                if dc:
                    gdi.DeleteDC(dc)
                raise OSError("Windows couldn't draw the sign.")
            self._held, self._size = (dc, bitmap, gdi.SelectObject(dc, bitmap), dots), (wide, high)
        return self._held[0], self._held[3]

    def _let_go(self):
        if self._held:
            dc, bitmap, before, _ = self._held
            gdi.SelectObject(dc, before)
            gdi.DeleteObject(bitmap)
            gdi.DeleteDC(dc)
        self._held = self._size = None

    def show(self, picture, x: float, y: float, seen: float):
        high, wide = picture.shape[:2]
        dc, dots = self._paper(wide, high)
        ctypes.memmove(dots, picture.ctypes.data, picture.nbytes)
        drawn = user.UpdateLayeredWindow(self.hwnd, None, ctypes.byref(w.POINT(round(x), round(y))), ctypes.byref(w.SIZE(wide, high)), dc, ctypes.byref(w.POINT(0, 0)), 0,
                                         ctypes.byref(Blend(0, 0, round(255 * max(0.0, min(1.0, seen))), 1)), 2)
        if not self.up:
            user.SetWindowPos(self.hwnd, w.HWND(-1), 0, 0, 0, 0, 0x1 | 0x2 | 0x10 | 0x40)  # on top, where and as big as it is, not activated, shown
            self.up = True
        return bool(drawn)

    def close(self):
        self.hide()
        PANES.pop(self.hwnd, None)
        user.DestroyWindow(self.hwnd)

    def hide(self):
        if self.up:
            user.ShowWindow(self.hwnd, 0)
            self.up = False
            self._let_go()


PANES: dict[int, Pane] = {}


@PROC
def _proc(hwnd, message, a, b):
    if message == 0x21:  # WM_MOUSEACTIVATE: take the click, not the focus
        return 3
    pane = PANES.get(hwnd)
    if message == 0x201 and pane and pane.click:  # the left button went down
        scale = Screen.scale
        pane.click((b & 0xFFFF) / scale, (b >> 16 & 0xFFFF) / scale)
        return 0
    return user.DefWindowProcW(hwnd, message, a, b)


class Screen:
    scale, dots, top_gap = 1.0, 1, 0

    def __init__(self, own_process=True):
        if own_process:
            user.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # real pixels
        Screen.scale = max(1.0, user.GetSystemMetrics(1) / 1080)
        c = WindowClass(proc=_proc, instance=kernel.GetModuleHandleW(None), cursor=user.LoadCursorW(None, ctypes.c_void_p(32649)), name="JarvisFloating")  # a hand
        user.RegisterClassW(ctypes.byref(c))
        self._undo, self._hotkey, self._was_down = None, False, False

    def pane(self, click=None, *, require_exclusion=True) -> Pane:
        return Pane(click, require_exclusion=require_exclusion)

    def area(self):
        r = w.RECT()
        user.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0)  # without the taskbar
        return SimpleNamespace(full=(0, 0, user.GetSystemMetrics(0), user.GetSystemMetrics(1)), work=(r.left, r.top, r.right, r.bottom))

    def mouse(self) -> tuple[int, int]:
        p = w.POINT()
        user.GetCursorPos(ctypes.byref(p))
        return p.x, p.y

    def escape(self, undo):
        """Have Esc call `undo`, and reach nothing else, until told None."""
        if self._hotkey:
            user.UnregisterHotKey(None, ESC)
        self._undo = undo
        self._hotkey = bool(undo and user.RegisterHotKey(None, ESC, 0x4000, 0x1B))
        self._was_down = True  # one held down since before doesn't count

    def pump(self, seconds: float):
        """Let the windows deal with what has happened to them, for so long."""
        until, m = time.monotonic() + seconds, w.MSG()
        while True:
            while user.PeekMessageW(ctypes.byref(m), None, 0, 0, 1):
                if m.message == 0x312 and m.wParam == ESC and self._undo:
                    self._undo()
                user.DispatchMessageW(ctypes.byref(m))
            if self._undo and not self._hotkey:  # another program has taken Esc
                down = bool(user.GetAsyncKeyState(0x1B) & 0x8000)
                if down and not self._was_down:
                    self._undo()
                self._was_down = down
            left = until - time.monotonic()
            if left <= 0:
                return
            user.MsgWaitForMultipleObjects(0, None, False, max(1, round(left * 1000)), 0x4FF)
