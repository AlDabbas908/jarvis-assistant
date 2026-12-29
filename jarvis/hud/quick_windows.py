"""The Windows host of the same local quick page as Jarvis.app."""
from __future__ import annotations

import ctypes
import re
import threading
import time
from ctypes import wintypes as w

from ..actions.pc import parse_keys
from ..hold_key import HELD, LOOK
from ..quick_ask import Front, TOKEN
from ..windows_capture import _unlocked
from . import wall_windows as wall
from .float_windows import TOOL, TOP, PROC, WindowClass, _library, kernel, user
from .quick_webview import WebView

api = _library("user32", TranslateMessage=(w.BOOL, ctypes.POINTER(w.MSG)),
               GetDpiForWindow=(w.UINT, w.HWND), MonitorFromWindow=(w.HMONITOR, w.HWND, w.DWORD),
               WindowFromPoint=(w.HWND, w.POINT), MonitorFromPoint=(w.HMONITOR, w.POINT, w.DWORD))

HOTKEY = 8  # the floating undo strip owns Esc
MODS = {"ctrl": 2, "alt": 1, "shift": 4}
DEFAULT = "alt j"


def shortcut(words):
    """RegisterHotKey takes virtual keys, independent of the character produced (e.g. Arabic)."""
    parts = words.lower().replace("+", " ").split()
    if len(parts) < 2 or not re.fullmatch(r"[a-z0-9]|space|f(?:[1-9]|1[01])", parts[-1]):
        return None  # Windows reserves F12
    mods = {"ctrl" if p == "control" else p for p in parts[:-1]}
    if not mods <= MODS.keys() or not mods & {"ctrl", "alt"}:
        return None
    name = " ".join([*(m for m in MODS if m in mods), parts[-1]])
    if name in ("alt f4", "alt space", "ctrl space", "ctrl c", "ctrl v", "ctrl x", "ctrl z", "ctrl a"):
        return None
    return {"key": name, "mods": sum(MODS[m] for m in mods), "code": parse_keys(parts[-1])[0]}


class Hotkey:
    """All registrations and WM_HOTKEY messages belong to the window thread. Only poll during a press."""
    def __init__(self, send):
        self.send = send
        self.wanted = self.name = ""
        self.code = 0
        self.since = None
        self.held = False

    def clear(self):
        if self.code:
            user.UnregisterHotKey(None, HOTKEY)
        self.wanted = self.name = ""
        self.code = 0
        self.since = None
        self.held = False

    def register(self, wanted):
        self.clear()
        self.wanted = wanted
        for name in dict.fromkeys((wanted, DEFAULT, "ctrl alt j", "alt shift j", "ctrl alt shift j")):
            key = shortcut(name)
            if key and user.RegisterHotKey(None, HOTKEY, 0x4000 | key["mods"], key["code"]):  # MOD_NOREPEAT
                self.code, self.name = key["code"], key["key"]
                if name == wanted:
                    return ""
                return f"Windows wouldn't give me {wanted.title()}. Use {self.name.title()}."
        return "No free shortcut. Say “open the quick box” or choose another shortcut under Screen."

    def press(self):
        if self.code and self.since is None:
            self.since = time.monotonic()
            self.send("down")

    def look(self):
        if self.since is None:
            return
        if not user.GetAsyncKeyState(self.code) & 0x8000:
            self.since = None
            if self.held:
                self.held = False
                self.send("up")
        elif not self.held and time.monotonic() - self.since >= HELD:
            self.held = True
            self.send("hold")


def front_window(brain, hwnd):
    """Read the exact window saved at key-down. No clipboard, key presses or guessing another window."""
    from ..actions.windows import BROWSERS, web_address
    from ..in_front import make_in_front
    from ..selection import off_limits
    reader = make_in_front(brain.actions.pc, brain.files)
    window = next((w for w in reader.desktop.windows() if w.id == hwnd and not w.minimised), None)
    if not window or not window.exe or off_limits(window.exe):
        return Front()
    chip = window.exe.removesuffix(".exe") + (" · " + window.title if window.title else "")
    front = Front(hwnd, window.title, chip[:100])
    try:
        if window.exe in BROWSERS:
            # Just the browser chrome. Don't start PowerShell, read into the page or touch a private tab.
            page = reader.desktop.page(window)
            if not page:
                return Front()
            if address := web_address(page.address):
                front.kind, front.value = "page", address
            return front
        front.kind, front.value = reader.look(window)
        if window.exe == "explorer.exe" and front.kind == "files":
            n = len(front.value)
            front.chip = f"{n} file{'s' if n != 1 else ''} in Explorer"
    except Exception:  # e.g. an Office document which hasn't been saved yet
        pass
    return front


def place(work, dpi, height, pinned=False, position=None):
    """Work area and result are physical pixels. WebView reports its height in CSS pixels."""
    left, top, right, bottom = work
    scale = dpi / 96
    width = min(round((460 if pinned else 580) * scale), right - left)
    high = min(round((470 if pinned else max(102, height)) * scale), round(.78 * (bottom - top)))
    gap = round(24 * scale)
    x, y = (position or (right - width - gap, bottom - high - gap)) if pinned else (
        (left + right - width) // 2, bottom - high - round(.14 * (bottom - top)))
    return max(left, min(x, right - width)), max(top, min(y, bottom - high)), width, high


def monitor(at):
    m = wall._Monitor(size=ctypes.sizeof(wall._Monitor))
    if not at or not wall.user.GetMonitorInfoW(at, ctypes.byref(m)):
        raise OSError("No monitor")
    return wall._box(m.full), wall._box(m.work)


def mouse():
    p = w.POINT()
    if not user.GetCursorPos(ctypes.byref(p)):
        raise OSError("No cursor")
    return p.x, p.y


def full_screen(hwnd):
    """Also check the window underneath while the box has focus."""
    if not hwnd or wall._class(hwnd) in wall.SHELL:
        return False
    if wall.user.GetWindowLongPtrW(hwnd, wall.STYLE) & 0x00c00000 == 0x00c00000:
        return False  # maximised with a title bar
    r = w.RECT()
    if not wall.user.GetWindowRect(hwnd, ctypes.byref(r)):
        return True
    (l, t, right, bottom), _ = monitor(api.MonitorFromWindow(hwnd, 2))
    return r.left <= l and r.top <= t and r.right >= right and r.bottom >= bottom


def screen_taken(screen, panel):
    """A film on the pointer's monitor needn't have the keyboard. Look outside our own window too."""
    (left, top, right, bottom), _ = monitor(screen)
    seen = {panel, None, 0}
    for x in (left + 5, right - 6):
        for y in (top + 5, bottom - 6):
            at = api.WindowFromPoint(w.POINT(x, y))
            root = wall.user.GetAncestor(at, 2) if at else None
            if root not in seen:
                if full_screen(root):
                    return True
                seen.add(root)
    return False


def make_window(proc):
    instance = kernel.GetModuleHandleW(None)
    cls = WindowClass(proc=proc, instance=instance, cursor=user.LoadCursorW(None, 32512), name="JarvisQuick")
    if not user.RegisterClassW(ctypes.byref(cls)):
        raise OSError("Couldn't register the quick window")
    # No title, no task-switcher entry, no activation until after 'prepare'.
    hwnd = user.CreateWindowExW(TOOL | TOP, cls.name, "", 0x80000000, 0, 0, 580, 158, None, None, instance, None)
    if not hwnd:
        raise OSError("Couldn't create the quick window")
    if not user.SetWindowDisplayAffinity(hwnd, 0x11):
        user.DestroyWindow(hwnd)
        raise OSError("Windows can't leave the quick box out of capture")
    return hwnd


class Box:
    def __init__(self, quick):
        self.quick = quick
        self.key = Hotkey(self.send)
        self.hwnd = self.web = self.box = self.target = self.screen = None
        self.pinned = self.visible = self.opening = self.reposition = False
        self.picker = None
        self.escape = False
        self.position = self.drag = None
        self.height, self.opened = 158, 0
        self.notice = ""
        self.assignment = ("", "")
        self.assigned = threading.Condition()
        self.capture_ready = False

    def report(self, key):
        """When the change was spoken, include Windows' answer in the spoken acknowledgement."""
        if self.box and not self.quick.blocked():
            with self.assigned:
                if self.assigned.wait_for(lambda: self.assignment[0] == key, timeout=.6):
                    return self.assignment[1] or f"The quick box shortcut is {key.title()}."
        return ""

    def selecting(self):
        # Our dimmer fills the desktop. Still check the actual lock and the window underneath.
        return self.picker and self.picker == wall.in_front()

    def unsafe(self):
        try:
            front = wall.in_front()
            return not _unlocked() or not front or (front in (self.hwnd, self.picker) and full_screen(self.target))
        except OSError:
            return True

    def front(self, brain):
        if not self.opening or wall.in_front() not in (self.target, self.hwnd):
            raise ValueError("Call me again over the app you want.")
        return front_window(brain, self.target)

    def capture(self):
        from .quick_capture import capture
        if not self.capture_ready or not self.returned(self.target):
            raise ValueError("Use the camera to select part of the screen.")
        self.capture_ready = False
        self.opening = True
        return capture(self.target, self.quick.blocked, lambda hwnd: setattr(self, "picker", hwnd))

    def keyboard_free(self):
        return bool(self.hwnd and (front := wall.in_front()) and front not in (self.hwnd, self.picker) and _unlocked())

    def returned(self, target):
        return bool(target and self.keyboard_free() and wall.in_front() == target)

    def still_here(self, req):
        from ..headsup import input_seconds
        return self.visible and self.returned(req.target) and input_seconds() >= time.monotonic() - req.asked_at

    def back(self, hide):
        """Only give focus away if we have it. Don't pull it back from a third app."""
        if wall.in_front() == self.hwnd and wall.there(self.target):
            if wall.user.SetForegroundWindow(self.target):
                # Activation across input queues may still be pending.
                wall.user.SendMessageTimeoutW(self.target, 0, 0, 0, 2, 200, None)
        if hide:
            user.ShowWindow(self.hwnd, 0)
            self.visible = False
        return self.returned(self.target)

    def close(self):
        self.opening = self.capture_ready = False
        self.key.since, self.key.held = None, False
        self.drag = None
        self.back(True)
        if self.box:
            self.quick.disconnected(self.box)

    def layout(self):
        _, work = monitor(self.screen)
        dpi = api.GetDpiForWindow(self.hwnd) or 96
        # Moving between screens changes the HWND's effective DPI.
        for _ in range(2):
            x, y, width, height = place(work, dpi, self.height, self.pinned, self.position)
            if not user.SetWindowPos(self.hwnd, w.HWND(-1), x, y, width, height, 0x10):  # SWP_NOACTIVATE
                raise OSError("Couldn't place the quick box")
            new = api.GetDpiForWindow(self.hwnd)
            if not new or new == dpi:
                break
            dpi = new
        self.web.resize(width, height)
        if self.pinned:
            self.position = x, y

    def send(self, action, pin=False, card=False):
        if self.quick.blocked() or self.picker:
            return
        if action == "down":
            target = wall.in_front()
            if target == self.hwnd:
                target = self.target
            if not wall.there(target):
                return
            self.target = target
            if not self.pinned or not self.visible:
                self.screen = api.MonitorFromPoint(w.POINT(*mouse()), 2)
            self.opening = True
            self.web.send(action=action, pin=pin, card=card, notice=self.notice)
            self.notice = ""
        else:
            self.web.send(action=action)

    def receive(self, data):
        action = data["do"]
        if action == "ready" and isinstance(data.get("box"), str) and TOKEN.fullmatch(data["box"]):
            if self.box:
                self.close()
            self.box = data["box"]
            return True
        if action == "close":
            self.close()
            return True
        if not self.box or self.quick.blocked():
            return False
        if action == "back":
            hide = data.get("hide") is True
            ok = self.back(hide)
            self.capture_ready = hide and ok
            return ok
        if action in ("show", "resume"):
            if not (self.opening if action == "show" else self.visible):
                return False
            self.opening = False
            if wall.in_front() not in (self.target, self.hwnd) or not wall.there(self.target):
                return False
            self.layout()
            if self.quick.blocked() or screen_taken(self.screen, self.hwnd):
                return False
            user.ShowWindow(self.hwnd, 4)  # SW_SHOWNOACTIVATE
            self.visible = True
            wall.give_back(self.hwnd)
            if wall.in_front() != self.hwnd:
                self.close()
                return False
            self.web.focus()
        elif action == "pin":
            self.pinned, self.position = data.get("on") is True, None
            if self.visible:
                self.layout()
        elif action == "move" and self.pinned and self.position:
            x, y = mouse()
            self.drag = x - self.position[0], y - self.position[1]
        elif action == "size" and type(data.get("height")) is int:
            self.height = min(4000, data["height"])
            if self.visible and not self.pinned:
                self.layout()
        else:
            return False
        return True

    def tick(self):
        if not self.box:
            return
        if self.quick.blocked() or self.visible and screen_taken(self.screen, self.hwnd):
            self.opened = self.quick.opened  # don't replay a request made behind the curtain
            self.key.clear()
            if self.visible or self.opening or self.capture_ready:
                self.close()
                self.web.send(action="hide")
            return
        scene = self.quick.scene()
        if self.key.wanted != scene["key"] and self.key.since is None:
            notice = self.key.register(scene["key"])
            with self.assigned:
                self.assignment = scene["key"], notice
                self.assigned.notify_all()
            if self.quick.notice != notice:
                self.notice = self.quick.notice = notice
                self.quick.hud.bus.publish("settings")
                if notice:
                    self.quick.hud.bus.publish("reply", text=notice, route="instant", model="instant", seconds=0)
        if scene["open"] != self.opened:
            self.opened = scene["open"]
            self.send("down", scene["pin"], scene["card"] == self.opened)
        self.key.look()
        if self.visible:
            # The page handles Esc while typing. During a reply the other app has
            # the keyboard. Don't register Esc globally over the floating undo.
            escape = bool(user.GetAsyncKeyState(0x1b) & 0x8000)
            if escape and not self.escape and wall.in_front() == self.target:
                self.close()
                self.web.send(action="hide")
            self.escape = escape
        if self.reposition and self.visible:
            self.reposition = False
            self.screen = api.MonitorFromWindow(self.hwnd, 2)
            self.layout()
        if self.drag:
            if not user.GetAsyncKeyState(1) & 0x8000:
                self.drag = None
            else:
                x, y = mouse()
                screen = api.MonitorFromPoint(w.POINT(x, y), 2)
                if screen != self.screen and screen_taken(screen, self.hwnd):
                    self.drag = None
                    return
                self.screen = screen
                self.position = x - self.drag[0], y - self.drag[1]
                self.layout()

    def proc(self, hwnd, msg, a, b):
        if msg == 0x10 and self.web:  # WM_CLOSE
            self.web.send(action="hide")
            return 0
        if msg == 6 and self.web:  # WM_ACTIVATE
            self.web.send(action="key", on=bool(a & 0xffff))
        if msg in (0x02e0, 0x7e):  # WM_DPICHANGED, WM_DISPLAYCHANGE
            self.reposition = True
        return user.DefWindowProcW(hwnd, msg, a, b)

    def run(self, stop):
        import pythoncom
        pythoncom.CoInitialize()
        proc = PROC(self.proc)
        try:
            wall.real_pixels()
            self.hwnd = make_window(proc)
            hud = self.quick.hud
            self.web = WebView(self.hwnd, hud.window.quick_page(hud.url), hud.window.folder / "Quick", self.receive)
            deadline, msg = time.monotonic() + 30, w.MSG()
            while not stop.is_set():
                while user.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                    if msg.message == 0x312 and msg.wParam == HOTKEY:
                        if not self.quick.blocked():
                            self.key.press()
                    else:
                        api.TranslateMessage(ctypes.byref(msg))
                        user.DispatchMessageW(ctypes.byref(msg))
                if self.web.error:
                    raise self.web.error
                if not self.box and time.monotonic() > deadline:
                    raise OSError("Quick page didn't start")
                self.tick()
                seconds = LOOK if self.visible or self.key.since is not None else .25
                user.MsgWaitForMultipleObjects(0, None, False, round(seconds * 1000), 0x4ff)
        except Exception as e:
            self.quick.notice = "The quick box couldn't start. Check WebView2 and Windows capture protection."
            print(f"[quick] {e.__class__.__name__}: {e}")
        finally:
            self.quick.available = False
            self.key.clear()
            if self.hwnd:
                self.close()
                if self.web:
                    self.web.close()
                user.DestroyWindow(self.hwnd)
                self.hwnd = None
            pythoncom.CoUninitialize()


def start(quick, stop):
    box = quick.host = Box(quick)
    quick.available = True
    quick.front, quick.capture = box.front, box.capture
    threading.Thread(target=box.run, args=(stop,), name="Windows quick box", daemon=True).start()
