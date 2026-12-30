"""Drag a rectangle on the Windows desktop. No Snipping Tool history, clipboard or temporary file."""
from __future__ import annotations

import ctypes
import io
import time
from ctypes import wintypes as w

from ..quick_ask import BoxProblem
from . import wall_windows as wall
from .float_windows import LAYERED, TOOL, TOP, _library, kernel, user

api = _library("user32", SetCapture=(w.HWND, w.HWND), ReleaseCapture=(w.BOOL,))
gdi = _library("gdi32", CombineRgn=(ctypes.c_int, w.HANDLE, w.HANDLE, w.HANDLE, ctypes.c_int),
               DeleteObject=(w.BOOL, w.HANDLE))
dwm = _library("dwmapi", DwmFlush=(ctypes.c_int,))


def rectangle(start, end):
    x, y = start
    a, b = end
    return min(x, a), min(y, b), max(x, a), max(y, b)


def shade(hwnd, size, rect):
    """Cut the selection out of the dimmed area. Windows takes ownership of the final region."""
    left, top, width, height = size
    x, y, right, bottom = rect
    region = wall.gdi.CreateRectRgn(0, 0, width, height)
    hole = wall.gdi.CreateRectRgn(x - left, y - top, right - left, bottom - top)
    try:
        if not gdi.CombineRgn(region, region, hole, 4) or not wall.user.SetWindowRgn(hwnd, region, True):  # RGN_DIFF
            gdi.DeleteObject(region)
            raise BoxProblem("Windows couldn't mark that area. Select a smaller one.")
    finally:
        gdi.DeleteObject(hole)


def choose(target, blocked, picker):
    from .quick_windows import mouse
    wall.real_pixels()
    size = tuple(user.GetSystemMetrics(n) for n in range(76, 80))  # virtual desktop, including negative coordinates
    hwnd = user.CreateWindowExW(LAYERED | TOOL | TOP, "STATIC", "", 0x80000104, *size, None, None, kernel.GetModuleHandleW(None), None)
    if not hwnd:
        raise BoxProblem("I couldn't show the selection box. Bring the window forward and try again.")
    try:
        if not wall.user.SetLayeredWindowAttributes(hwnd, 0, 100, 2) or blocked() or wall.in_front() != target:
            raise BoxProblem("I couldn't show the selection box. Bring the window forward and try again.")
        picker(hwnd)
        user.ShowWindow(hwnd, 4)
        wall.give_back(hwnd)
        start, until, msg = None, time.monotonic() + 120, w.MSG()
        while wall.in_front() == hwnd and time.monotonic() < until and not blocked():
            while user.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                if msg.message in (0x10, 0x204, 0x215) or msg.message == 0x100 and msg.wParam == 27:
                    raise BoxProblem("Nothing selected. Drag across the area you want.")
                if msg.message == 0x201:
                    start = mouse()
                    api.SetCapture(hwnd)
                elif start and msg.message == 0x200:
                    shade(hwnd, size, rectangle(start, mouse()))
                elif start and msg.message == 0x202:
                    x, y, right, bottom = rectangle(start, mouse())
                    if right - x < 3 or bottom - y < 3:
                        raise BoxProblem("Nothing selected. Drag across the area you want.")
                    return x, y, right, bottom
                else:
                    user.DispatchMessageW(ctypes.byref(msg))
            user.MsgWaitForMultipleObjects(0, None, False, 30, 0x4ff)
        raise BoxProblem("Nothing selected. Drag across the area you want.")
    finally:
        api.ReleaseCapture()
        if wall.in_front() == hwnd and wall.there(target):
            wall.user.SetForegroundWindow(target)
        user.DestroyWindow(hwnd)
        picker(None)
        dwm.DwmFlush()


def capture(target, blocked, picker):
    from PIL import ImageGrab
    from ..photo import smaller

    rect = choose(target, blocked, picker)
    if blocked() or wall.in_front() != target:
        raise BoxProblem("The window changed. Select the area again.")
    with ImageGrab.grab(bbox=rect, all_screens=True) as image:
        if blocked() or wall.in_front() != target:
            raise BoxProblem("The window changed. Select the area again.")
        buf = io.BytesIO()
        image.save(buf, "PNG")
        return smaller(buf.getvalue())
