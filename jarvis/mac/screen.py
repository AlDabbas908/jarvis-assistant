"""Jarvis's eyes and hands on a Mac: the same methods as WindowsScreen, Eyes and dictation's Window."""
from __future__ import annotations

import subprocess
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from ..actions.pc import ActionError
from ..actions.windows import BROWSERS, HIS_APP, is_display
from . import ask_to_allow, native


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
