"""Hanging a window behind the desktop icons on Windows, and telling when nobody could see it there.

Windows keeps the desktop's picture in a window of its own, under the one with the icons, once Explorer is asked to split the two (a
message it has understood since Windows 8). A window made a child of that shows as the wallpaper: the icons stay in front, clicks go
to them, and the user's own picture is still there, untouched, when it leaves. From Windows 11 24H2 the icons and the picture are both
inside Explorer's desktop window, and it goes between them.
"""
from __future__ import annotations

import ctypes
import sys
import time
from ctypes import wintypes as w
from typing import NamedTuple

_callback = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)  # this file has to load anywhere (updates.check), though it only works on Windows
_EACH = _callback(w.BOOL, w.HWND, w.LPARAM)
_SCREEN = _callback(w.BOOL, w.HMONITOR, w.HDC, ctypes.POINTER(w.RECT), w.LPARAM)
STYLE, EXSTYLE = -16, -20
CHILD, FRAME = 0x40000000, 0x80000000 | 0x00C00000 | 0x00040000 | 0x00080000 | 0x00020000 | 0x00010000  # popup, title, border, menu and buttons
TRANSPARENT, TOOL, APP, LAYERED, NEVER, NO_BITMAP = 0x20, 0x80, 0x40000, 0x80000, 0x08000000, 0x200000
SHELL = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "JarvisFloating"}
ACROSS, DOWN = 32, 18  # points looked at on each screen
MOSTLY = 0.97          # of them under other windows, and he is covered

Box = tuple[int, int, int, int]  # left, top, right, bottom


class Screen(NamedTuple):
    full: Box
    work: Box  # without the taskbar
    main: bool


class Place(NamedTuple):
    parent: int
    icons: int | None  # the window he goes right under, when the icons are inside the same one


class _Monitor(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("full", w.RECT), ("work", w.RECT), ("flags", w.DWORD)]


def _library(name: str, **calls):
    if sys.platform != "win32":
        return None
    lib = ctypes.WinDLL(name, use_last_error=True)
    for call, (gives, *takes) in calls.items():
        fn = getattr(lib, call)
        fn.restype, fn.argtypes = gives, takes
    return lib


P, INT, LONG = ctypes.POINTER, ctypes.c_int, ctypes.c_ssize_t
user = _library(
    "user32", FindWindowW=(w.HWND, w.LPCWSTR, w.LPCWSTR), FindWindowExW=(w.HWND, w.HWND, w.HWND, w.LPCWSTR, w.LPCWSTR), EnumWindows=(w.BOOL, _EACH, w.LPARAM),
    SendMessageTimeoutW=(LONG, w.HWND, w.UINT, w.WPARAM, w.LPARAM, w.UINT, w.UINT, P(ctypes.c_size_t)), PostMessageW=(w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM),
    GetWindowLongPtrW=(LONG, w.HWND, INT), SetWindowLongPtrW=(LONG, w.HWND, INT, LONG), SetParent=(w.HWND, w.HWND, w.HWND), GetAncestor=(w.HWND, w.HWND, w.UINT),
    SetWindowPos=(w.BOOL, w.HWND, w.HWND, INT, INT, INT, INT, w.UINT), ShowWindow=(w.BOOL, w.HWND, INT), IsWindow=(w.BOOL, w.HWND), IsWindowVisible=(w.BOOL, w.HWND),
    IsIconic=(w.BOOL, w.HWND), GetClassNameW=(INT, w.HWND, w.LPWSTR, INT), GetWindowTextW=(INT, w.HWND, w.LPWSTR, INT), GetWindowRect=(w.BOOL, w.HWND, P(w.RECT)),
    GetClientRect=(w.BOOL, w.HWND, P(w.RECT)), MapWindowPoints=(INT, w.HWND, w.HWND, P(w.POINT), w.UINT), SetWindowRgn=(INT, w.HWND, w.HANDLE, w.BOOL),
    GetLayeredWindowAttributes=(w.BOOL, w.HWND, P(w.DWORD), P(ctypes.c_ubyte), P(w.DWORD)), SetLayeredWindowAttributes=(w.BOOL, w.HWND, w.DWORD, ctypes.c_ubyte, w.DWORD),
    EnumDisplayMonitors=(w.BOOL, w.HDC, P(w.RECT), _SCREEN, w.LPARAM), GetMonitorInfoW=(w.BOOL, w.HMONITOR, P(_Monitor)), GetForegroundWindow=(w.HWND,),
    SetForegroundWindow=(w.BOOL, w.HWND), SetThreadDpiAwarenessContext=(ctypes.c_void_p, ctypes.c_void_p), GetWindowThreadProcessId=(w.DWORD, w.HWND, P(w.DWORD)),
    OpenInputDesktop=(w.HANDLE, w.DWORD, w.BOOL, w.DWORD), CloseDesktop=(w.BOOL, w.HANDLE), RedrawWindow=(w.BOOL, w.HWND, P(w.RECT), w.HANDLE, w.UINT),
    AttachThreadInput=(w.BOOL, w.DWORD, w.DWORD, w.BOOL))
gdi = _library("gdi32", CreateRectRgn=(w.HANDLE, INT, INT, INT, INT))
kernel = _library("kernel32", GetCurrentThreadId=(w.DWORD,))
dwm = _library("dwmapi", DwmGetWindowAttribute=(LONG, w.HWND, w.DWORD, w.LPVOID, w.DWORD))


def real_pixels():
    """Have this thread told of windows in real pixels, whatever each screen's scale."""
    user.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))


def screens() -> list[Screen]:
    """The main one first, then from left to right."""
    found: list[Screen] = []

    def look(monitor, *_):
        m = _Monitor(size=ctypes.sizeof(_Monitor))
        if user.GetMonitorInfoW(monitor, ctypes.byref(m)):
            found.append(Screen(_box(m.full), _box(m.work), bool(m.flags & 1)))
        return True
    user.EnumDisplayMonitors(None, None, _SCREEN(look), 0)
    return sorted(found, key=lambda s: (not s.main, s.full))


def _box(r) -> Box:
    return r.left, r.top, r.right, r.bottom


def _class(hwnd) -> str:
    name = ctypes.create_unicode_buffer(64)
    user.GetClassNameW(hwnd, name, 64)
    return name.value


def _title(hwnd) -> str:
    title = ctypes.create_unicode_buffer(128)
    user.GetWindowTextW(hwnd, title, 128)
    return title.value


def _top_windows() -> list[int]:
    """Every window on the desktop, front to back."""
    found: list[int] = []
    user.EnumWindows(_EACH(lambda hwnd, _: found.append(hwnd) or True), 0)
    return found


# ---------- hanging it ----------
def place() -> Place | None:
    """Where a wallpaper goes, or None where there is no desktop to go behind."""
    desk = user.FindWindowW("Progman", None)
    if not desk:
        return None
    got = _find_place(desk)
    if got is None:  # Explorer hasn't split them yet
        for a, b in ((0xD, 0), (0xD, 1)):
            user.SendMessageTimeoutW(desk, 0x052C, a, b, 0, 1000, ctypes.byref(ctypes.c_size_t()))
        until = time.monotonic() + 2
        while got is None and time.monotonic() < until:
            time.sleep(0.05)
            got = _find_place(desk)
    return got


def _find_place(desk) -> Place | None:
    icons = user.FindWindowExW(desk, None, "SHELLDLL_DefView", None)
    if icons and user.GetWindowLongPtrW(desk, EXSTYLE) & NO_BITMAP:
        return Place(desk, icons) if user.FindWindowExW(desk, None, "WorkerW", None) else None
    for hwnd in _top_windows():
        if user.FindWindowExW(hwnd, None, "SHELLDLL_DefView", None):
            behind = user.FindWindowExW(None, hwnd, "WorkerW", None)
            return Place(behind, None) if behind else None
    return None


def find(title: str) -> int | None:
    """The browser window with this title, hung up already or not."""
    at = place()
    inside = None
    while at and (inside := user.FindWindowExW(at.parent, inside, "Chrome_WidgetWin_1", None)):
        if _title(inside) == title:
            return inside
    return next((h for h in _top_windows() if _class(h) == "Chrome_WidgetWin_1" and _title(h) == title), None)


def there(hwnd) -> bool:
    return bool(hwnd and user.IsWindow(hwnd))


def _page(hwnd):
    """The part of a browser window that is the page."""
    return user.FindWindowExW(hwnd, None, "Chrome_RenderWidgetHostHWND", None)


def hang(hwnd, at: Place, box: Box) -> bool:
    """Put a browser window behind the icons, its page covering `box` exactly and nothing else of it to be seen. Doing it again is harmless."""
    if user.GetAncestor(hwnd, 1) != at.parent:
        user.ShowWindow(hwnd, 0)
        style, more = user.GetWindowLongPtrW(hwnd, STYLE), user.GetWindowLongPtrW(hwnd, EXSTYLE)
        user.SetWindowLongPtrW(hwnd, EXSTYLE, more & ~APP | TOOL | NEVER | (LAYERED if at.icons else 0))
        if at.icons:  # there it has to be a layered window to show at all
            user.SetLayeredWindowAttributes(hwnd, 0, 255, 2)
        user.SetWindowLongPtrW(hwnd, STYLE, style & ~FRAME | CHILD)
        if not user.SetParent(hwnd, at.parent):
            return False
    corner = w.POINT(box[0], box[1])
    user.MapWindowPoints(None, at.parent, ctypes.byref(corner), 1)
    wide, high = box[2] - box[0], box[3] - box[1]
    left = top = right = low = 0
    for _ in range(6):  # the browser moves its page a moment after its window
        user.SetWindowPos(hwnd, at.icons, corner.x - left, corner.y - top, wide + left + right, high + top + low, 0x10 | 0x40 | 0x20 | (0 if at.icons else 0x4))
        time.sleep(0.1)
        off = _off(hwnd, box)
        if off is None:
            break
        if off == (0, 0, 0, 0):
            if any((left, top, right, low)):  # what is left of its frame is outside `box`, perhaps on the next screen: cut away
                user.SetWindowRgn(hwnd, gdi.CreateRectRgn(left, top, left + wide, top + high), True)
            return True
        left, top, right, low = left + off[0], top + off[1], right + off[2], low + off[3]
    return hung(hwnd, at, box)


def _off(hwnd, box: Box) -> tuple[int, int, int, int] | None:
    """How far inside `box` each side of the page still is."""
    page, r = _page(hwnd), w.RECT()
    if not page or not user.GetWindowRect(page, ctypes.byref(r)):
        return None
    return r.left - box[0], r.top - box[1], box[2] - r.right, box[3] - r.bottom


def hung(hwnd, at: Place, box: Box) -> bool:
    return user.GetAncestor(hwnd, 1) == at.parent and _off(hwnd, box) in (None, (0, 0, 0, 0))


def hang_out_of_sight(hwnd):
    """Hidden until it is hung up, which also has Windows hand the keyboard on."""
    user.ShowWindow(hwnd, 0)


def take_down(hwnd, wait: float = 3):
    user.PostMessageW(hwnd, 0x10, 0, 0)
    until = time.monotonic() + wait
    while there(hwnd) and time.monotonic() < until:
        time.sleep(0.05)
    if there(hwnd):
        user.ShowWindow(hwnd, 0)


def repaint():
    """Have the user's own picture drawn again: Windows leaves the last of him standing there. Where the wallpaper has a window to itself,
    only being shown afresh makes it draw."""
    at = place()
    if at and not at.icons:
        user.ShowWindow(at.parent, 0)
        user.ShowWindow(at.parent, 8)  # without being activated
    if at:
        user.RedrawWindow(at.parent, None, None, 0x1 | 0x4 | 0x80 | 0x100)  # all of it, now


def owner(hwnd) -> int:
    pid = w.DWORD()
    user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def in_front() -> int | None:
    return user.GetForegroundWindow()


def give_back(hwnd):
    """A new window took the keyboard from this one."""
    front = user.GetForegroundWindow()
    if not there(hwnd) or front == hwnd or user.SetForegroundWindow(hwnd) and user.GetForegroundWindow() == hwnd:
        return
    theirs, mine = user.GetWindowThreadProcessId(front, None), kernel.GetCurrentThreadId()  # Windows only lets whoever has it pass it on
    if theirs and theirs != mine and user.AttachThreadInput(mine, theirs, True):
        user.SetForegroundWindow(hwnd)
        user.AttachThreadInput(mine, theirs, False)


# ---------- can he be seen? ----------
def locked() -> bool:
    """Windows' own lock screen, or a question from it that dims everything, is up."""
    desk = user.OpenInputDesktop(0, False, 0x1)
    if desk:
        user.CloseDesktop(desk)
    return not desk


def covering() -> list[Box]:
    """Where the windows are that hide what is behind them."""
    out = []
    for hwnd in _top_windows():
        if not user.IsWindowVisible(hwnd) or user.IsIconic(hwnd):
            continue
        more = user.GetWindowLongPtrW(hwnd, EXSTYLE)
        if more & (TRANSPARENT | NEVER) or _class(hwnd) in SHELL:
            continue  # clicks go through it, or it can't be used: something drawn over the screen, not a window to work in
        if more & LAYERED:
            alpha, how = ctypes.c_ubyte(), w.DWORD()
            if not user.GetLayeredWindowAttributes(hwnd, None, ctypes.byref(alpha), ctypes.byref(how)) or how.value & 1 or how.value & 2 and alpha.value < 240:
                continue  # see-through
        cloaked = w.DWORD()
        dwm.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), 4)
        if cloaked.value:
            continue  # on another virtual desktop, or an app that is asleep
        r = w.RECT()
        if dwm.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(r), ctypes.sizeof(r)) != 0:  # without the invisible edge round it
            user.GetWindowRect(hwnd, ctypes.byref(r))
        if r.right > r.left and r.bottom > r.top:
            out.append(_box(r))
    return out


def covered(box: Box, by: list[Box]) -> bool:
    """Whether next to nothing of `box` can be seen behind these windows."""
    left, top, right, low = box
    near = [b for b in by if b[0] < right and b[2] > left and b[1] < low and b[3] > top]
    if any(b[0] <= left and b[1] <= top and b[2] >= right and b[3] >= low for b in near):
        return True
    xs = [left + (right - left) * (i + 0.5) / ACROSS for i in range(ACROSS)]
    ys = [top + (low - top) * (i + 0.5) / DOWN for i in range(DOWN)]
    hidden = sum(any(b[0] <= x < b[2] and b[1] <= y < b[3] for b in near) for y in ys for x in xs)
    return hidden >= MOSTLY * ACROSS * DOWN
