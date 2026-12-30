"""Jarvis's eyes and hands on a Mac: the same methods as WindowsScreen, Eyes and dictation's Window."""
from __future__ import annotations

import functools
import subprocess
import tempfile
import time
from contextlib import contextmanager, nullcontext
from pathlib import Path

from ..actions.pc import ActionError
from ..actions.windows import BROWSERS, HIS_APP, is_display
from . import IS_MAC, ask_to_allow, native


def _picture(path: Path, *how: str):
    """A picture of the screen, at `path`, opened."""
    from PIL import Image

    if not native.may_see():
        raise ActionError(ask_to_allow("see the screen", "Screen Recording"))
    with tempfile.TemporaryDirectory(prefix="jarvis-look-") as tmp:
        shot = Path(tmp) / "screen.png"
        subprocess.run(["screencapture", "-x", *how, str(shot)], capture_output=True, timeout=20)
        if not shot.exists():
            raise ActionError("I can't see the screen just now. Is the Mac locked?")
        with Image.open(shot) as img:
            return img.convert("RGB")


def hud_windows() -> list[tuple[object, int]]:
    """(window, pid) for each window Jarvis's display is in, minimised ones too."""
    return [(w, pid) for pid, app, _ in native.running_apps() if native.exe_of(app) in BROWSERS | {"safari.exe", HIS_APP}
            for w in native.ax_windows(pid).values() if is_display(native.described(w)["title"])]


def hud_window(what: str) -> bool:
    """Minimise, restore or maximise the HUD's own window, or bring it to the front. False if there isn't one to move."""
    try:
        found = hud_windows()
        for window, pid in found[:1]:
            native.set_flag(window, "AXMinimized", what == "minimise")
            if what == "maximise":
                screen = next(s for s in native.screens() if s["main"])
                native.set_rect(window, screen["work"])
            if what != "minimise":
                native.raise_window(window, pid)
        return bool(found)
    except ActionError as e:
        print(f"({e})")
        return False


def close_old() -> bool:
    """Close his window of the old kind, in the user's own browser, if it is the one in front."""
    front = next(iter(native.on_screen()), None)
    if not front or native.exe_of(front["app"]) not in BROWSERS or front["title"] != "Jarvis":
        return False
    window = native.ax_windows(front["pid"]).get(front["id"])
    button = window is not None and native.get(window, "AXCloseButton")
    return bool(button) and native.act(button, "AXPress")


class MacScreen:
    sees_his_own = False
    origin = (0, 0)  # where the screen in use is among them all, as it was at the last picture
    monitors = 1
    _presses = None

    def prepare(self):
        """Get Jarvis's own display out of the way if it is on the main screen."""
        native.ax()
        try:  # the job may come from the user's other computer, with this screen gone dark
            subprocess.Popen(["caffeinate", "-u", "-t", "5"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass
        self.clear()

    def clear(self):
        self._put_away(next(s["full"] for s in native.screens() if s["main"]))

    @staticmethod
    def _put_away(full):
        """Minimise his own display if it is on this screen."""
        for window, _ in hud_windows():
            x, y = native.rect_of(window)[:2]
            if full[0] <= x < full[2] and full[1] <= y < full[3] and not native.get(window, "AXMinimized") and native.set_flag(window, "AXMinimized", True):
                time.sleep(0.6)

    def capture(self, path: Path, max_width: int):
        """Returns the picture's size, and the screen's in the points the mouse goes by."""
        full = self._in_use()
        self.origin = full[:2]
        if self.monitors > 1:
            self._put_away(full)
        img = _picture(path, f"-R{full[0]},{full[1]},{full[2] - full[0]},{full[3] - full[1]}")
        if img.width > max_width:
            img = img.resize((max_width, round(img.height * max_width / img.width)))
        img.save(path)
        return img.size, (full[2] - full[0], full[3] - full[1])

    def _in_use(self) -> tuple[int, int, int, int]:
        """The screen with the window in front, or the main one if that is Jarvis's own display."""
        screens, w = native.screens(), self._front()
        self.monitors = len(screens)
        main = next(s["full"] for s in screens if s["main"])
        if not w or is_display(w["title"]):
            return main
        x, y = (w["rect"][0] + w["rect"][2]) // 2, (w["rect"][1] + w["rect"][3]) // 2
        return next((s["full"] for s in screens if s["full"][0] <= x < s["full"][2] and s["full"][1] <= y < s["full"][3]), main)

    def pointer(self) -> tuple[int, int]:
        return native.pointer()

    def escape_pressed(self) -> bool:
        return native.esc_down()

    def pressed(self, *but: int) -> bool:
        """Whether a real key or mouse button has gone down since the last call. Jarvis's own don't count here, so `but` isn't needed."""
        before, self._presses = self._presses, native.presses()
        return before is not None and self._presses != before

    def idle(self) -> float:
        return 0.0 if native.button_down() else idle_seconds()

    def _front(self) -> dict | None:
        return next(iter(native.on_screen()), None)

    def front_window(self) -> str:
        w = self._front()
        return (w["title"] or w["app"]) if w else ""

    def front_program(self) -> str:
        w = self._front()
        return native.exe_of(w["app"]) if w else "explorer.exe"

    def program_at(self, x: int, y: int) -> str:
        return native.exe_of(native.at_point(x, y))

    # ---------- the mouse ----------
    MOVED, DRAGGED = 5, 6
    DOWN_UP = {"left": (1, 2, 0), "right": (3, 4, 1)}

    def _move(self, x, y, kind=MOVED):
        native.mouse(kind, x, y)
        time.sleep(0.05)

    def hover(self, x: int, y: int):
        self._move(x, y)
        time.sleep(0.3)  # what shows under it takes a moment

    def click(self, x: int, y: int, button: str = "left", times: int = 1, held: tuple = ()):
        down, up, which = self.DOWN_UP[button]
        self._move(x, y)
        for n in range(1, times + 1):
            native.mouse(down, x, y, which, n, *([held] if held else []))
            native.mouse(up, x, y, which, n, *([held] if held else []))
            time.sleep(0.05)

    def drag(self, x: int, y: int, x2: int, y2: int):
        self._move(x, y)
        native.mouse(1, x, y, 0, 1)
        try:
            for i in range(1, 11):
                self._move(x + (x2 - x) * i // 10, y + (y2 - y) * i // 10, self.DRAGGED)
        finally:
            native.mouse(2, x2, y2, 0, 1)

    def scroll(self, x: int, y: int, notches: int):
        self._move(x, y)
        for _ in range(abs(notches)):
            native.scroll(-3 if notches > 0 else 3)
            time.sleep(0.02)


class MacEyes(MacScreen):
    @staticmethod
    def colour_at_pointer(pc) -> tuple[int, int, int]:
        """Quartz uses global points for both calls. Keep the fraction to select one pixel on a Retina screen."""
        from math import floor

        if not native.may_see():
            raise ActionError(ask_to_allow("see the screen", "Screen Recording"))
        q = native.quartz()
        point = q.CGEventGetLocation(q.CGEventCreate(None))
        x, y = floor(point.x), floor(point.y)
        rect = q.CGRectMake(x, y, 1, 1)
        shot = q.CGWindowListCreateImage(rect, q.kCGWindowListOptionOnScreenOnly, q.kCGNullWindowID, q.kCGWindowImageBestResolution)
        if shot is None:
            raise ActionError("I couldn't see the colour there.")
        # Use this point's actual backing size, never the main screen's scale. No resizing or averaging.
        w, h = q.CGImageGetWidth(shot), q.CGImageGetHeight(shot)
        pixel = q.CGImageCreateWithImageInRect(shot, q.CGRectMake(int((point.x - x) * w), int((point.y - y) * h), 1, 1))
        data = bytearray(4)
        space = q.CGColorSpaceCreateWithName(q.kCGColorSpaceSRGB)
        context = q.CGBitmapContextCreate(data, 1, 1, 8, 4, space, q.kCGImageAlphaPremultipliedLast | q.kCGBitmapByteOrder32Big)
        if pixel is None or context is None:
            raise ActionError("I couldn't read that colour.")
        q.CGContextDrawImage(context, q.CGRectMake(0, 0, 1, 1), pixel)
        if data[3] != 255:
            raise ActionError("I couldn't see the colour there.")
        return data[0], data[1], data[2]

    def front(self) -> tuple[str, str]:
        return self.front_window(), self.front_program()

    @contextmanager
    def uncovered(self):
        """With Jarvis's own display out of the way, if it is what is in front."""
        w = self._front()
        if not (w and native.exe_of(w["app"]) in BROWSERS | {HIS_APP} and is_display(w["title"]) and native.may_control()):
            yield
            return
        window = native.ax_windows(w["pid"]).get(w["id"])
        native.set_flag(window, "AXMinimized", True)
        try:
            time.sleep(0.6)
            yield
        finally:
            native.set_flag(window, "AXMinimized", False)

    def _screen_in_use(self) -> tuple[int, int, int, int]:
        w, screens = self._front(), native.screens()
        at = w["rect"] if w else screens[0]["full"]
        x, y = (at[0] + at[2]) // 2, (at[1] + at[3]) // 2
        return next((s["full"] for s in screens if s["full"][0] <= x < s["full"][2] and s["full"][1] <= y < s["full"][3]), screens[0]["full"])

    @staticmethod
    def _of(full, path: Path | None = None):
        return _picture(path, f"-R{full[0]},{full[1]},{full[2] - full[0]},{full[3] - full[1]}")

    def look(self, path: Path):
        from ..screen_help import MAX_WIDTH

        img = self._of(self._screen_in_use(), path)
        if img.width > MAX_WIDTH:
            img = img.resize((MAX_WIDTH, round(img.height * MAX_WIDTH / img.width)))
        img.save(path, quality=92, subsampling=0)

    # ---------- for show_how.py and circling.py ----------
    def pointed(self, rect):
        """Only the element under the pointer, even on a second monitor."""
        return self._of(rect)

    def photo(self):
        """The screen in use, and where it is in the points the mouse goes by (a show_how.Look)."""
        from ..show_how import Look

        full = self._screen_in_use()
        return Look(self._of(full), full, self.front_program(), self.front_window())

    def photo_aside(self):
        """The same, with Jarvis's own display put away first, and left there."""
        full = self._screen_in_use()
        for window, _ in hud_windows() if native.may_control() else ():
            x, y = native.rect_of(window)[:2]
            if full[0] <= x < full[2] and full[1] <= y < full[3] and native.set_flag(window, "AXMinimized", True):
                time.sleep(0.6)
        return self.photo()

    def photos(self) -> list:
        """Every screen."""
        from ..show_how import Look

        return [Look(self._of(s["full"]), s["full"]) for s in native.screens()]

    def thing_at(self, x: int, y: int):
        """What macOS itself says is at a spot, by name, and where it is. None if it doesn't say."""
        try:
            return native.named_at(x, y)
        except Exception:
            return None

    def pressed(self) -> tuple[int, int] | None:
        """Where a mouse button is down or was pressed since the last call, or None."""
        before, self._clicks = getattr(self, "_clicks", None), native.clicks()
        return self.pointer() if native.button_down() or before not in (None, self._clicks) else None

    def entered(self) -> bool:
        """Whether Enter is down. (macOS keeps no count of one key, so a very quick press can be missed.)"""
        return native.key_down("enter")


class MacWindow:
    """For dictation: the window in front, and whether the user has pressed or clicked anything since settle()."""

    def __init__(self):
        self._screen, self._presses = MacScreen(), 0

    def front(self) -> tuple[int, str, bool]:
        from .pc import own_window

        w = self._screen._front()
        if not w:
            return 0, "", False
        return w["id"], native.exe_of(w["app"]), own_window(w) or native.exe_of(w["app"]) in BROWSERS | {HIS_APP} and is_display(w["title"])

    def settle(self):
        self._presses = native.presses()

    def touched(self) -> bool:
        before, self._presses = self._presses, native.presses()
        return self._presses != before


def idle_seconds() -> float:
    try:
        return native.idle_seconds()
    except Exception:
        return 0.0


# ---------- Screen rewind. Never call _picture here, even as a fallback. ----------
# Window names aren't proof of what owns them. Unknown apps might be browsers or
# vaults. Only ordinary windows of recognised apps can go into the composite.
_DOCUMENTS = {
    "com.apple.finder", "com.apple.TextEdit", "com.apple.Preview", "com.apple.Notes", "com.apple.Stickies",
    "com.apple.iWork.Pages", "com.apple.iWork.Keynote", "com.apple.iWork.Numbers", "com.apple.iCal",
    "com.apple.mail", "com.apple.MobileSMS", "com.apple.iChat", "com.apple.reminders", "com.apple.calculator",
    "com.apple.Photos", "com.apple.Music", "com.apple.Dictionary", "com.apple.dt.Xcode",
    "com.microsoft.Word", "com.microsoft.Excel", "com.microsoft.Powerpoint", "com.microsoft.Outlook",
    "com.microsoft.onenote.mac", "com.microsoft.VSCode", "md.obsidian", "com.sublimetext.4",
    "com.tinyspeck.slackmacgap", "com.hnc.Discord", "net.whatsapp.WhatsApp", "com.spotify.client",
}
_BROWSERS = {"com.google.Chrome": "chrome.exe", "com.microsoft.edgemac": "msedge.exe",
             "com.brave.Browser": "brave.exe", "com.vivaldi.Vivaldi": "vivaldi.exe"}


def _bundle(pid):
    from AppKit import NSRunningApplication

    app = NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
    return str(app.bundleIdentifier() or "") if app else ""


@functools.lru_cache(1)
def _scripting_bridge():
    import objc

    objc.loadBundle("ScriptingBridge", {}, bundle_path="/System/Library/Frameworks/ScriptingBridge.framework", scan_classes=False)
    return objc.lookUpClass("SBApplication")


def _browser(pid):
    """Scripting Bridge, as in tab_browser, addressed by process. No shell, window titles in arguments or files."""
    app = _scripting_bridge().applicationWithProcessIdentifier_(pid)
    if app:
        app.setTimeout_(60)  # one second, in Apple event ticks
    return app


def _normal_address(w):
    """Like MacDesktop.page, require an unambiguous normal window. Don't mistake another profile's copy for this one."""
    from ..actions.windows import page_title

    app = _browser(w.pid)
    if not app or not app.isRunning():
        return ""
    matches = [win for win in app.windows() if win.activeTab().title() in (w.title, page_title(w.title))]
    if len(matches) != 1 or app.lastError() or matches[0].mode() != "normal":
        return ""
    tab = matches[0].activeTab()
    title, address = tab.title(), tab.URL()
    return str(address) if title and address and w.title.startswith(title) and not app.lastError() else ""


def _packed_screen(full, ids):
    """Only the checked window IDs, front to back. Quartz clips in global points, including negative origins.
    Draw into a bounded RGB buffer, never a full Retina bitmap in Python."""
    from PIL import Image

    q = native.quartz()
    x, y, right, bottom = full
    width, height = right - x, bottom - y
    rect = q.CGRectMake(x, y, width, height)
    shot = q.CGWindowListCreateImageFromArray(rect, ids, q.kCGWindowImageNominalResolution)
    if shot is None:
        return None
    scale = min(1, 1440 / width, 1000 / height)
    w, h = round(width * scale), round(height * scale)
    data = bytearray(4 * w * h)
    context = q.CGBitmapContextCreate(data, w, h, 8, w * 4, q.CGColorSpaceCreateDeviceRGB(), q.kCGImageAlphaNoneSkipLast)
    if context is None:
        return None
    q.CGContextDrawImage(context, q.CGRectMake(0, 0, w, h), shot)
    return Image.frombytes("RGB", (w, h), data, "raw", "RGBX")


class MacRewindEyes:
    """Look without moving windows, waking the display or making a temporary screenshot."""

    def __init__(self, desktop, leave_out=()):
        from .watching import MacLook

        self.desktop = desktop
        self.leave_out = [str(w).strip().casefold() for w in leave_out if str(w).strip()]
        look = MacLook()

        def focused():
            spot = look.focus()
            return spot if spot and native.get(spot.ref, "AXRole") else None

        self.focus = focused
        self.grab = _packed_screen

        self.pool = nullcontext
        if IS_MAC:
            import objc
            self.pool = objc.autorelease_pool

    @contextmanager
    def watch_lock(self, stop, clear):
        """Listen for locks shorter than the sampling interval. Keep polling the session as well."""
        try:
            from Foundation import NSDate, NSDistributedNotificationCenter, NSRunLoop

            center = NSDistributedNotificationCenter.defaultCenter()
            loop = NSRunLoop.currentRunLoop()
            observer = center.addObserverForName_object_queue_usingBlock_(
                "com.apple.screenIsLocked", None, None, lambda note: None if stop.is_set() else clear())
        except Exception:
            yield stop.wait
            return

        def wait(seconds):
            end = time.monotonic() + seconds
            with self.pool():
                loop.runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(seconds))
            stop.wait(max(0, end - time.monotonic()))  # a run loop with no sources can return immediately

        try:
            yield wait
        finally:
            center.removeObserver_(observer)

    def permit(self):
        from . import setup

        try:
            if setup._screen():
                if not native.may_control():
                    return ask_to_allow("check for password fields", "Accessibility")
                return ""
        except Exception:
            pass
        return self.denied()

    @staticmethod
    def denied():
        return ask_to_allow("keep your screen", "Screen Recording") + " macOS may ask again every month."

    def session(self):
        with self.pool():
            if any(native.session_state()):
                return "locked"
            q = native.quartz()
            if q.CGDisplayIsAsleep(q.CGMainDisplayID()):
                return "asleep"
            return "" if native.may_see() else "permission"

    def _safe(self):
        from ..actions.windows import Window, screen_of, web_address
        from ..rewind_eyes import hidden, safe_focus
        from ..screen_share import _PRIVATE_WINDOW

        if self.session() or native.secure_input():
            return None
        rows = [r for r in native.on_screen(layers=True)
                if r["app"] not in ("Window Server", "Dock", "SystemUIServer", "Control Center", "WindowManager")]
        front = next((r for r in rows if r["layer"] == 0), None)
        if not front:
            return None
        full = screen_of(Window(front["id"], "", "", rect=front["rect"]), self.desktop.screens()).full
        seen = []
        for r in rows:
            x, y, right, bottom = r["rect"]
            if right <= full[0] or bottom <= full[1] or x >= full[2] or y >= full[3]:
                continue
            if r["layer"] or not r["app"] or not r["title"].strip() or not r["id"] or right <= x or bottom <= y:
                return None
            bundle = _bundle(r["pid"])
            exe = native.exe_of(r["app"])
            if bundle not in _DOCUMENTS and (bundle not in _BROWSERS or _BROWSERS[bundle] != exe):
                return None
            if any(word in (r["app"] + " " + bundle).casefold() for word in self.leave_out):
                return None
            w = Window(r["id"], r["title"], exe, rect=r["rect"], pid=r["pid"])
            address = _normal_address(w) if bundle in _BROWSERS else ""
            if _PRIVATE_WINDOW.search(w.title) or (bundle in _BROWSERS and not web_address(address)) or hidden(w, self.leave_out, address):
                return None
            seen.append((w.id, w.pid, w.rect, w.title, address))
        if not seen or seen[0][0] != front["id"] or not safe_focus(self.focus()) or native.secure_input() or self.session():
            return None
        return full, seen

    def see(self):
        from ..screenshot_reader import low_battery

        if low_battery():
            return None
        with self.pool():
            before = self._safe()
            if not before:
                return None
            full, seen = before
            image = self.grab(full, [w[0] for w in seen])
            if image is not None and self._safe() == before:
                return image, seen[0][3]
        return None
