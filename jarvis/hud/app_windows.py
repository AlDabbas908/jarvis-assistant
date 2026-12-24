"""Jarvis's own window as Windows sees it: which one it is, and his icon and name on it in the taskbar. The browser would put its own there,
and a click on the icon once it is pinned would open the browser's page, not start him."""
from __future__ import annotations

import ctypes
import sys
import time
import uuid
from ctypes import wintypes as w
from pathlib import Path

from ..app_icon import APP_ID, ICO, ROOT

_callback = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)  # this file has to load anywhere (updates.check), though it only works on Windows
_ENUM = _callback(w.BOOL, w.HWND, w.LPARAM)
CLASS = "Chrome_WidgetWin_1"  # Edge's and Chrome's


def _user():
    u = ctypes.WinDLL("user32", use_last_error=True)
    u.GetForegroundWindow.restype = w.HWND
    u.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
    u.GetClassNameW.argtypes = u.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
    u.EnumWindows.argtypes = [_ENUM, w.LPARAM]
    u.IsWindowVisible.argtypes = u.IsIconic.argtypes = [w.HWND]
    u.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
    return u


def _his(u, hwnd, folder: Path) -> bool:
    """Whether this window belongs to the browser that keeps its things in `folder`."""
    import psutil

    if not hwnd:
        return False
    pid, name = w.DWORD(), ctypes.create_unicode_buffer(64)
    u.GetClassNameW(hwnd, name, 64)
    u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if name.value != CLASS:
        return False
    try:
        return f"--user-data-dir={folder}".lower() in (a.lower() for a in psutil.Process(pid.value).cmdline())
    except psutil.Error:
        return False


def _title(u, hwnd) -> str:
    text = ctypes.create_unicode_buffer(256)
    u.GetWindowTextW(hwnd, text, 256)
    return text.value


def find(folder: Path) -> int | None:
    u, found = _user(), []

    @_ENUM
    def look(hwnd, _):
        if u.IsWindowVisible(hwnd) and _title(u, hwnd) and _his(u, hwnd, folder):
            found.append(hwnd)
        return True
    u.EnumWindows(look, 0)
    return found[0] if found else None


def titled(title: str) -> list[int]:
    """The browser windows called this."""
    u, found, name = _user(), [], ctypes.create_unicode_buffer(64)

    @_ENUM
    def look(hwnd, _):
        u.GetClassNameW(hwnd, name, 64)
        if name.value == CLASS and u.IsWindowVisible(hwnd) and _title(u, hwnd) == title:
            found.append(hwnd)
        return True
    u.EnumWindows(look, 0)
    return found


def front() -> int | None:
    return _user().GetForegroundWindow()


def tuck_away(hwnd: int, before: int | None):
    """Minimise his window, and put the user back in the one they were in."""
    u = _user()
    u.ShowWindow.argtypes, u.SetForegroundWindow.argtypes = [w.HWND, ctypes.c_int], [w.HWND]
    until = time.monotonic() + 2
    while time.monotonic() < until:  # the browser may still be about to show it
        if not u.IsIconic(hwnd):
            u.ShowWindow(hwnd, 7)  # minimised, without activating another
        if before and u.GetForegroundWindow() in (None, hwnd):
            u.SetForegroundWindow(before)
        time.sleep(0.05)


def in_front(folder: Path) -> bool:
    u = _user()
    return _his(u, u.GetForegroundWindow(), folder)


def close_old(title: str = "Jarvis") -> bool:
    """Close his window of the old kind, in the user's own browser, if it is the one in front. Its title says it holds nothing but his page."""
    u = _user()
    hwnd, name = u.GetForegroundWindow(), ctypes.create_unicode_buffer(64)
    if not hwnd:
        return False
    u.GetClassNameW(hwnd, name, 64)
    if name.value != CLASS or _title(u, hwnd) != title:
        return False
    return bool(u.PostMessageW(hwnd, 0x10, 0, 0))  # WM_CLOSE


# ---------- his icon ----------
class _Guid(ctypes.Structure):
    _fields_ = [("bytes", ctypes.c_ubyte * 16)]

    @classmethod
    def of(cls, text: str):
        return cls((ctypes.c_ubyte * 16)(*uuid.UUID(text).bytes_le))


class _Key(ctypes.Structure):
    _fields_ = [("group", _Guid), ("n", w.DWORD)]


class _Value(ctypes.Structure):
    _fields_ = [("kind", ctypes.c_ushort), ("a", ctypes.c_ushort), ("b", ctypes.c_ushort), ("c", ctypes.c_ushort), ("text", ctypes.c_wchar_p), ("more", ctypes.c_void_p)]


def brand(hwnd: int, app_id: str = APP_ID, root: Path = ROOT):
    """Give the window his name, his icon and what a click on it starts once it is pinned."""
    shell, ole = ctypes.WinDLL("shell32"), ctypes.WinDLL("ole32")
    ole.CoInitializeEx.argtypes = [ctypes.c_void_p, w.DWORD]
    shell.SHGetPropertyStoreForWindow.argtypes = [w.HWND, ctypes.POINTER(_Guid), ctypes.POINTER(ctypes.c_void_p)]
    shell.SHGetPropertyStoreForWindow.restype = ctypes.c_long
    begun = ole.CoInitializeEx(None, 2) >= 0
    try:
        store = ctypes.c_void_p()
        wrong = shell.SHGetPropertyStoreForWindow(hwnd, ctypes.byref(_Guid.of("886d8eeb-8cf2-4446-8d02-cdba1dbdcf99")), ctypes.byref(store))
        if wrong:
            raise OSError(f"SHGetPropertyStoreForWindow {wrong & 0xFFFFFFFF:#x}")
        calls = ctypes.cast(ctypes.cast(store, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))
        call = lambda at, *kinds: ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *kinds)(calls[at])
        put, group = call(6, ctypes.POINTER(_Key), ctypes.POINTER(_Value)), _Guid.of("9f4c2855-9f79-4b39-a8d0-e1d42de1d5f3")
        try:
            for n, text in ((2, f'"{root / "run_jarvis.bat"}"'), (3, f"{root / ICO},0"), (4, "Jarvis"), (5, app_id)):  # the name it goes by last: Windows reads the rest then
                wrong = put(store, ctypes.byref(_Key(group, n)), ctypes.byref(_Value(kind=31, text=text)))
                if wrong:
                    raise OSError(f"property {n}: {wrong & 0xFFFFFFFF:#x}")
            call(7)(store)
        finally:
            call(2)(store)
    finally:
        if begun:
            ole.CoUninitialize()


if __name__ == "__main__":
    print(find(Path(sys.argv[1])))
