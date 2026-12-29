"""What sees the user's hands on Windows, for "watch me" (shown_watch.py).

Clicks and keys come through Raw Input, which Windows hands out afterwards: unlike a keyboard hook it can't slow the mouse or
the keyboard down, or lose a press. Of a key only this much goes on: a shortcut's name, a key like Enter, or that something
was typed. What was clicked, and what a box says, comes from Windows' accessibility tools.
"""
from __future__ import annotations

import ctypes
import io
import threading
from ctypes import wintypes

from ..shown_watch import MOST_VALUE, Front, Spot
from .front_text import FrontText
from .pc import ActionError
from .windows import BROWSERS, Desktop, Window, is_display

WM_INPUT, WM_QUIT = 0x00FF, 0x0012
SINK, REMOVE = 0x100, 0x1               # hear it whichever window is in front; stop
MOUSE, KEYBOARD = 2, 6                  # HID usages
CTRL, ALT, SHIFT, WIN = "ctrl", "alt", "shift", "win"
HELD = {0x10: SHIFT, 0xA0: SHIFT, 0xA1: SHIFT, 0x11: CTRL, 0xA2: CTRL, 0xA3: CTRL, 0x12: ALT, 0xA4: ALT, 0xA5: ALT, 0x5B: WIN, 0x5C: WIN}
NAMED = {0x0D: "enter", 0x09: "tab", 0x1B: "esc", 0x08: "backspace", 0x2E: "delete", 0x24: "home", 0x23: "end", 0x21: "page up", 0x22: "page down",
         0x26: "up", 0x28: "down", 0x25: "left", 0x27: "right", **{0x6F + i: f"f{i}" for i in range(1, 13)}}
_TYPES = {50000: "button", 50002: "checkbox", 50003: "combobox", 50004: "edit", 50005: "link", 50006: "image", 50007: "listitem", 50011: "menuitem", 50013: "radio", 50015: "slider",
          50019: "tab", 50020: "text", 50024: "treeitem", 50029: "row", 50030: "document", 50031: "button", 50035: "row"}
_PRESSED = {"button", "link", "menuitem", "tab", "checkbox", "radio", "listitem", "treeitem", "combobox", "edit", "row", "slider"}
AROUND = (280, 180)      # pixels each way of a click, for a picture of something with no name


class _DEVICE(ctypes.Structure):
    _fields_ = [("page", wintypes.USHORT), ("usage", wintypes.USHORT), ("flags", wintypes.DWORD), ("window", wintypes.HWND)]


class _HEADER(ctypes.Structure):
    _fields_ = [("kind", wintypes.DWORD), ("size", wintypes.DWORD), ("device", wintypes.HANDLE), ("wparam", wintypes.WPARAM)]


class _BUTTONS(ctypes.Structure):
    _fields_ = [("flags", wintypes.USHORT), ("data", ctypes.c_short)]


class _MOUSE(ctypes.Structure):
    # In Windows' own header the buttons share their place with a ULONG, so they start on a multiple of four.
    _fields_ = [("flags", wintypes.USHORT), ("_pad", wintypes.USHORT), ("buttons", _BUTTONS), ("raw", wintypes.ULONG), ("x", wintypes.LONG), ("y", wintypes.LONG), ("extra", wintypes.ULONG)]


class _KEY(ctypes.Structure):
    _fields_ = [("code", wintypes.USHORT), ("flags", wintypes.USHORT), ("reserved", wintypes.USHORT), ("vk", wintypes.USHORT), ("message", wintypes.UINT), ("extra", wintypes.ULONG)]


class _DATA(ctypes.Union):
    _fields_ = [("mouse", _MOUSE), ("key", _KEY)]


class _RAW(ctypes.Structure):
    _fields_ = [("header", _HEADER), ("data", _DATA)]


class Keys:
    """Which keys are held, and what one that goes down comes to: ("key", "ctrl+s"), ("key", "enter"), ("text",) or None."""

    def __init__(self):
        self.held: set[str] = set()
        self._alt_gr = False

    def pressed(self, vk: int, up: bool, right: bool = False) -> tuple | None:
        name = HELD.get(vk)
        if name:
            if name == ALT and right:
                self._alt_gr = not up  # it types letters, though Windows also says that Ctrl is held
            (self.held.discard if up else self.held.add)(name)
            return None
        if up or vk in (0xFF, 0x14, 0x90, 0x91) or 0xA6 <= vk <= 0xB7:  # locks, and the volume and media keys
            return None
        named = NAMED.get(vk)
        letter = chr(vk).lower() if 0x30 <= vk <= 0x39 or 0x41 <= vk <= 0x5A else ""
        with_ = [] if self._alt_gr else [k for k in (CTRL, ALT, SHIFT, WIN) if k in self.held]
        if named:
            return "key", "+".join([*with_, named])
        if set(with_) - {SHIFT}:
            return ("key", "+".join([*with_, letter])) if letter else None
        return ("text",)


class WindowsLook:
    def __init__(self, pc):
        self.desktop = Desktop(pc)
        self._see = FrontText(self.desktop)
        self._uia = self._mod = None
        self._thread: threading.Thread | None = None
        self._id = 0
        self._pages: tuple = (None, 0.0, None)

    # ---------- the hands ----------
    def start(self, put):
        started, wrong = threading.Event(), []
        self._thread = threading.Thread(target=self._listen, args=(put, started, wrong), name="raw input", daemon=True)
        self._thread.start()
        if not started.wait(5) or wrong:
            raise ActionError("Windows won't let me see your clicks just now.")

    def stop(self):
        if self._thread and self._id:
            ctypes.WinDLL("user32").PostThreadMessageW(self._id, WM_QUIT, 0, 0)
            self._thread.join(2)

    def _listen(self, put, started: threading.Event, wrong: list):
        u, k = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("kernel32")
        u.CreateWindowExW.restype = wintypes.HWND
        u.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, *[ctypes.c_int] * 4, wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
        u.GetRawInputData.argtypes = [wintypes.HANDLE, wintypes.UINT, wintypes.LPVOID, ctypes.POINTER(wintypes.UINT), wintypes.UINT]
        u.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        u.DestroyWindow.argtypes = [wintypes.HWND]
        _real_pixels(u)
        window = u.CreateWindowExW(0, "STATIC", "Jarvis watching", 0, 0, 0, 0, 0, wintypes.HWND(-3), None, None, None)  # -3: never shown

        def register(flags, target) -> bool:
            devices = (_DEVICE * 2)(*[_DEVICE(1, usage, flags, target) for usage in (MOUSE, KEYBOARD)])
            return bool(u.RegisterRawInputDevices(devices, 2, ctypes.sizeof(_DEVICE)))
        if not window or not register(SINK, window):
            wrong.append(ctypes.get_last_error())
            started.set()
            return
        self._id = k.GetCurrentThreadId()
        keys, swapped = Keys(), bool(u.GetSystemMetrics(23))
        started.set()
        m, at = wintypes.MSG(), wintypes.POINT()
        while u.GetMessageW(ctypes.byref(m), None, 0, 0) > 0:
            try:
                if m.message == WM_INPUT:
                    raw, size = _RAW(), wintypes.UINT(ctypes.sizeof(_RAW))
                    if u.GetRawInputData(m.lParam, 0x10000003, ctypes.byref(raw), ctypes.byref(size), ctypes.sizeof(_HEADER)) not in (0, 0xFFFFFFFF, -1):
                        if raw.header.kind == 1:
                            what = keys.pressed(raw.data.key.vk, bool(raw.data.key.flags & 1), bool(raw.data.key.flags & 2))
                            if what:
                                put(*what)
                        elif raw.header.kind == 0 and raw.data.mouse.buttons.flags:
                            u.GetCursorPos(ctypes.byref(at))
                            for what in presses(raw.data.mouse.buttons.flags, raw.data.mouse.buttons.data, swapped):
                                put(what[0], *([at.x, at.y] if what[0] != "wheel" else []), *what[1:])
            except Exception as e:  # one press that couldn't be made out mustn't end it
                print(f"(watching: {e.__class__.__name__}: {e})")
            u.DefWindowProcW(m.hWnd, m.message, m.wParam, m.lParam)
        register(REMOVE, None)
        u.DestroyWindow(window)

    # ---------- what is there ----------
    def ready(self):
        """On the thread that asks from now on. Browsers only describe a page once somebody has asked, so they are asked now."""
        _real_pixels(ctypes.WinDLL("user32"))
        self._uia, self._mod = self._see._start()
        self.focus()

    def window(self, x: int | None = None, y: int | None = None) -> Front:
        import os

        import psutil
        import win32gui
        import win32process

        if x is None:
            id = win32gui.GetForegroundWindow()
        else:
            id = win32gui.GetAncestor(win32gui.WindowFromPoint((x, y)), 2)
        if not id:
            return Front()
        title, pid = win32gui.GetWindowText(id), win32process.GetWindowThreadProcessId(id)[1]
        try:
            exe = psutil.Process(pid).name()
        except psutil.Error:
            exe = ""
        own = pid == os.getpid() or title == "Jarvis at work" or (exe.lower() in BROWSERS and is_display(title))
        return Front(id, title, exe, own=own)

    def page(self, front: Front) -> Front:
        """The same, with the address of the page if it is a browser."""
        import time

        if front.exe.lower() not in BROWSERS or front.address or front.private:
            return front
        key, when, page = self._pages
        if key != (front.id, front.title) or time.monotonic() - when > 1.5:
            page = self.desktop.page(Window(front.id, front.title, front.exe.lower()))
            self._pages = ((front.id, front.title), time.monotonic(), page)
        front.private, front.address = page is None, page.address if page else ""
        return front

    def controls(self, window, kinds, limit):
        """Named controls for a list. Never read edit fields or their values."""
        u, m = self._uia, self._mod
        top = u.ElementFromHandle(window)
        want = None
        for code, kind in _TYPES.items():
            if kind in kinds:
                one = u.CreatePropertyCondition(m.UIA_ControlTypePropertyId, code)
                want = one if want is None else u.CreateOrCondition(want, one)
        found = top.FindAll(m.TreeScope_Descendants, want)
        if found.Length > limit:
            return []
        return [self._spot(found.GetElement(i)) for i in range(found.Length)]

    def at(self, x: int, y: int) -> Spot:
        import comtypes

        try:
            e = self._uia.ElementFromPoint(self._mod.tagPOINT(x, y))
        except comtypes.COMError:
            return Spot()
        return self._spot(self._pressable(e)) if e else Spot()

    def _pressable(self, e):
        """The button a word is on, rather than the word."""
        import comtypes

        first, walk = e, self._uia.ControlViewWalker
        for _ in range(5):
            try:
                if _TYPES.get(e.CurrentControlType) in _PRESSED:
                    return e
                e = walk.GetParentElement(e)
            except comtypes.COMError:
                break
            if not e:
                break
        return first

    def focus(self) -> Spot | None:
        import comtypes

        try:
            e = self._uia.GetFocusedElement()
            return self._spot(e) if e else None
        except comtypes.COMError:
            return None

    def _spot(self, e) -> Spot:
        import comtypes

        try:
            kind = _TYPES.get(e.CurrentControlType, "")
            secret = bool(e.CurrentIsPassword)
            edit = secret or kind in ("edit", "document") or (kind == "combobox" and bool(e.GetCurrentPattern(self._mod.UIA_ValuePatternId)))
            if not edit and e.CurrentIsKeyboardFocusable and self._value(e) is not None:  # a page's own kind of box
                edit = not self._read_only(e)
            name = e.CurrentName or (e.CurrentHelpText if not secret else "") or ""
            return Spot(name, kind or ("edit" if edit else ""), secret, edit, tuple(e.GetRuntimeId() or ()) or None, e)
        except comtypes.COMError:
            return Spot()

    def _value(self, e):
        p = e.GetCurrentPattern(self._mod.UIA_ValuePatternId)
        return p.QueryInterface(self._mod.IUIAutomationValuePattern) if p else None

    def _read_only(self, e) -> bool:
        p = self._value(e)
        return p is None or bool(p.CurrentIsReadOnly)

    def value(self, spot: Spot) -> str | None:
        """What a box says. Never asked of a box for a password."""
        import comtypes

        m = self._mod
        try:
            if spot.ref.CurrentIsPassword:
                return None
            p = self._value(spot.ref)
            if p is not None and spot.kind != "document":
                return p.CurrentValue or ""
            t = spot.ref.GetCurrentPattern(m.UIA_TextPatternId)
            return (t.QueryInterface(m.IUIAutomationTextPattern).DocumentRange.GetText(MOST_VALUE) or "").rstrip("\r\n") if t else None
        except comtypes.COMError:
            return None

    def picture(self, x: int, y: int) -> bytes | None:
        from PIL import ImageDraw, ImageGrab

        w, h = AROUND
        try:
            img = ImageGrab.grab(bbox=(x - w, y - h, x + w, y + h), all_screens=True).convert("RGB")
        except OSError:
            return None
        ImageDraw.Draw(img).ellipse((w - 22, h - 22, w + 22, h + 22), outline=(255, 0, 0), width=3)
        out = io.BytesIO()
        img.save(out, "JPEG", quality=85)
        return out.getvalue()


def presses(flags: int, data: int, swapped: bool = False) -> list[tuple]:
    """What a mouse's button flags say: ("down", "left"), ("up",) or ("wheel", notches)."""
    left, right = ("right", "left") if swapped else ("left", "right")
    out = []
    for bit, what in ((0x1, ("down", left)), (0x4, ("down", right)), (0x2, ("up",)), (0x8, ("up",))):
        if flags & bit:
            out.append(what)
    if flags & 0x400 and data:
        out.append(("wheel", -data / 120))  # positive is down, as in screen.py
    return out


def called_at(x: int, y: int) -> tuple[str, str]:
    """(name, kind) of what is at a point, for a last look before Jarvis presses it himself. ("", "") if that can't be told."""
    look = WindowsLook(None)
    try:
        _real_pixels(ctypes.WinDLL("user32"))
        look._uia, look._mod = look._see._start()
        spot = look.at(x, y)
        return spot.name, spot.kind
    except Exception:
        return "", ""


def _real_pixels(u):
    u.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
    u.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
    u.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
