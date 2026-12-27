"""Jarvis working on a monitor of his own, while the user's mouse and keyboard stay theirs (Windows only).

screen.py works the screen as a person does, with the one mouse and the one keyboard there are. Here he presses a button by
asking Windows to press it, puts words in a box by asking it to hold them, and sends a key to one window alone. Nothing the user
is typing, clicking or playing on the other monitor is touched. Which monitor is his is own_monitor.py's business.

- He sees, opens and presses things on that one monitor only. An app opened for a job is put there; the window the user has in
  front is never taken.
- While a job runs, Windows is told to let no program put itself in front of the one in use (HELD), as many do when they are pressed
  or typed in: a game would shrink away, and what the user types would land in his box. One that manages it all the same is sent back.
- Browsers, and apps made like one (Discord, Spotify), take letters and keys only while they think they are in front. He tells that one
  window so (_wake), which moves nothing, and tells it otherwise when he is done. There he only looks with the accessibility tools, and sends
  clicks and letters to the window itself: pressed the other way, a browser takes the keyboard from the user.
- Some programs can't be worked like this: they draw their own buttons and tell Windows nothing of them (games, most drawing
  programs, the page in Word and Google Docs), and nothing is dragged or right-clicked. Then NeedsHands is raised, and screen.py
  asks whether he may borrow the mouse and keyboard (Borrowed).
- The user stops him by clicking on his monitor, by "Hey Jarvis", or with "stop" on the display. Their mouse and Esc are for
  their own work now, so those don't.
"""
from __future__ import annotations

import queue
import re
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from .. import own_hand
from .pc import EXTENDED, KEYS, ActionError, pick_window
from .screen import Stopped, WindowsScreen
from .windows import BROWSERS, Desktop, Screen, Window, fills, screen_of

OPEN_SECONDS = 15.0  # how long a window gets to appear
HELD = 3_600_001     # milliseconds the user may touch nothing before a program may take the front from theirs. Windows' own is 200,000
CALL_SECONDS = 4.0   # a button that opens a dialog only answers once the dialog is closed
SETTLES = 1.5        # seconds after a step of his in which a window coming forward is his doing, not the user's
SINGLE = {"enter", "return", "escape", "esc", "up", "down", "left", "right", "home", "end", "pageup", "pagedown", "f5", "backspace", "delete", "tab", "space"}
SHELL = {"Shell_TrayWnd", "Shell_SecondaryTrayWnd", "Progman", "WorkerW"}  # the taskbar and the desktop itself
HOW = ("You are on a monitor of your own. The user is using the mouse and keyboard on another one, so you have neither: clicks press what is under\n"
       "them directly, and typing goes into the box you clicked last.\n"
       "- Always click a box before typing in it. Typing adds to the end of what is there; keys ctrl+a first replaces all of it.\n"
       "- The only keys there are: enter, escape, tab, arrows, home, end, pageup, pagedown, backspace, delete, f5, and ctrl+a. Use buttons and menus\n"
       "  for anything else. drag, hover, right_click and holding a key don't work.\n"
       "- To get to an app, folder or website, use open, with its name or its full address. Never use the taskbar, Start or an address bar.\n"
       "- If something can't be done like this, after one other try, use status stuck and say what it was.")


class NeedsHands(ActionError):
    """It takes the real mouse or keyboard."""


# ---------- which programs may come to the front ----------
_holding, _was = False, None  # _was: what it was before he changed it, if he knows


def _lock_now() -> int:
    import ctypes

    now = ctypes.c_uint()
    return now.value if ctypes.WinDLL("user32").SystemParametersInfoW(0x2000, 0, ctypes.byref(now), 0) else 0  # SPI_GETFOREGROUNDLOCKTIMEOUT


def _set_lock(value: int) -> bool:
    """Until it is set again or the user signs out: their own is what the registry keeps, which this leaves alone."""
    import ctypes

    u, k = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
    u.GetForegroundWindow.restype = ctypes.c_void_p
    ask = lambda: bool(u.SystemParametersInfoW(0x2001, 0, ctypes.c_void_p(value), 0)) and _lock_now() == value  # noqa: E731
    if ask():
        return True
    me, theirs = k.GetCurrentThreadId(), u.GetWindowThreadProcessId(ctypes.c_void_p(u.GetForegroundWindow()), None)
    u.AttachThreadInput(me, theirs, True)  # Windows only lets the program in use change it, and whoever shares its input
    try:
        return ask()
    finally:
        u.AttachThreadInput(me, theirs, False)


def _usual_lock() -> int:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\Desktop") as key:
            value = int(winreg.QueryValueEx(key, "ForegroundLockTimeout")[0])
            return 200_000 if value == HELD else value
    except (OSError, ValueError):
        return 200_000


def hold() -> bool:
    global _holding, _was
    _holding, now = True, _lock_now()
    if now == HELD:  # a job of his was cut short
        return True
    _was = now
    return _set_lock(HELD)


def let_go(wait: bool = True) -> bool:
    """Put it back as the user has it. Also done when Jarvis starts and closes, in case a job of his was cut short."""
    global _holding
    _holding = False
    if _lock_now() != HELD or _set_lock(_was if _was is not None else _usual_lock()):
        return True

    def again():
        for _ in range(300):
            time.sleep(2)
            if _holding or _lock_now() != HELD or _set_lock(_was if _was is not None else _usual_lock()):
                return
    if wait:
        threading.Thread(target=again, daemon=True, name="letting go of the front").start()
    return False


class _Hand:
    """One thread for everything asked of Windows' accessibility tools, so that a window which doesn't answer can't hold him up:
    it is left behind and another takes over."""

    def __init__(self, meanwhile=lambda: None):
        self._jobs: queue.Queue | None = None
        self.meanwhile = meanwhile  # done again and again while a window takes its time

    def _work(self, jobs):
        import comtypes
        import comtypes.client

        WindowsScreen()._user32()  # real pixels here too, or it finds another button than the one that was looked at
        try:
            comtypes.CoInitializeEx(0)  # COINIT_MULTITHREADED: what one of these threads found, the next may use
        except OSError:
            pass
        u = m = None
        while True:
            job, box, done = jobs.get()
            try:
                if u is None:
                    comtypes.client.GetModule("UIAutomationCore.dll")
                    from comtypes.gen import UIAutomationClient as m

                    u = comtypes.client.CreateObject("{e22ad333-b25f-460c-83d0-0581107395c9}", interface=m.IUIAutomation2)
                    u.AutoSetFocus = 0  # or it gives the keyboard to whatever it presses
                box["said"] = job(u, m)
            except Exception as e:
                box["error"] = e
                if not isinstance(e, ActionError):
                    print(f"(my monitor: Windows refused: {e.__class__.__name__}: {e})")
            done.set()

    def do(self, job, default=None, late=None):
        """job(uia, its names), and what it returns. default: if Windows refused. late: if the window took too long to answer."""
        import comtypes.client  # noqa: F401  here first, or it would set up the other thread its own way

        if self._jobs is None:
            self._jobs = queue.Queue()
            threading.Thread(target=self._work, args=(self._jobs,), daemon=True, name="his monitor").start()
        box, done = {}, threading.Event()
        self._jobs.put((job, box, done))
        until = time.monotonic() + CALL_SECONDS
        while not done.wait(0.03) and time.monotonic() < until:
            self.meanwhile()
        if not done.is_set():
            self._jobs = None
            return default if late is None else late
        if isinstance(box.get("error"), ActionError):
            raise box["error"]
        return box.get("said", default)


class HisMonitor(WindowsScreen):
    """Has the methods of WindowsScreen, for one monitor. Points are where they really are, among all the monitors."""
    hands = False  # whether it uses the real mouse and keyboard
    how = HOW

    def __init__(self, pc, desktop: Desktop, screen: Screen, user: str = "sir"):
        self.pc, self.desktop, self.screen, self.user = pc, desktop, screen, user
        self.origin = screen.full[:2]
        self._hand = _Hand(self._give_back)
        self.stopping = lambda: False  # whether he has been told to stop
        self.moved: list = []     # windows of the user's he has taken from elsewhere, and how they were (OwnMonitor keeps it between a question and its answer)
        self._users = 0           # the window the user is in
        self._box = None          # the box he clicked last
        self._last = 0            # the window he clicked in last
        self._last_part = 0       # and the part of it
        self._before: dict = {}   # what was open before he opened something
        self._awake = 0           # the browser window that takes itself to be in front
        self._all = False         # ctrl+a: the next words replace what is there
        self._acted = 0.0         # when he last did something
        self._used = 0.0          # when the user last clicked, or changed window by the keyboard
        self._clicked = False     # whether they clicked on his monitor
        self._kept_out = 0.0      # since when the user's window can't be put back in front
        self._where = None        # his monitor as Windows had it when the job began
        self.refused = ""         # what he couldn't do without the mouse and keyboard
        self._since = 0           # steps that have worked since

    # ---------- the user ----------
    def _on_mine(self, window: int) -> bool:
        import win32gui

        try:
            l, t, r, b = win32gui.GetWindowRect(window)
        except win32gui.error:
            return False
        if win32gui.IsIconic(window):
            return False
        x, y = (l + r) // 2, (t + b) // 2
        a = self.screen.full
        return a[0] <= x < a[2] and a[1] <= y < a[3]

    def clear(self):
        import ctypes

        u = self._user32()
        hud = u.FindWindowW(None, "Jarvis")
        if hud and not u.IsIconic(ctypes.c_void_p(hud)) and self._on_mine(hud):
            u.ShowWindow(ctypes.c_void_p(hud), 7)  # minimise, and leave the window in use as it is
            time.sleep(0.3)

    def prepare(self):
        u = self._user32()
        self._box, self._last, self._last_part, self._all, self.refused = None, 0, 0, False, ""
        self.clear()
        self._users = u.GetForegroundWindow() or 0
        self._clicked, self._kept_out, self._where = False, 0.0, self._as_it_is()
        hold()
        for key in (1, 2, 9):
            u.GetAsyncKeyState(key)  # forget old presses
        self._used = 0.0
        self._acted = time.monotonic()

    def _as_it_is(self):
        """What Windows says of the monitor where his is, and how many there are."""
        import win32api

        self._user32()
        a = self.screen.full
        at = win32api.MonitorFromPoint(((a[0] + a[2]) // 2, (a[1] + a[3]) // 2), 0)
        info = win32api.GetMonitorInfo(at) if at else {}
        return info.get("Device"), info.get("Monitor"), len(win32api.EnumDisplayMonitors())

    def _look_at_the_user(self):
        """Note what they have just clicked, or that they are changing window."""
        import win32gui

        u, now = self._user32(), time.monotonic()
        if any([u.GetAsyncKeyState(k) & 0x8001 for k in (1, 2)]):  # each of them, or the other's press would wait for next time
            self._used = now
            shown, _, (x, y) = win32gui.GetCursorInfo()
            a = self.screen.full
            if shown and a[0] <= x < a[2] and a[1] <= y < a[3]:  # a game hides the pointer and lets it wander
                self._clicked = True
        if u.GetAsyncKeyState(9) & 0x8001 and u.GetAsyncKeyState(0x12) & 0x8000:  # Alt and Tab
            self._used = now

    def touched(self) -> str:
        """What to say if the user has come onto his monitor or it is no longer there, else "". Also sends back a window of his that came to the front by itself."""
        if self._as_it_is() != self._where:
            return f"My monitor has changed or gone, {self.user}, so I've stopped."
        self._look_at_the_user()
        if self._clicked:
            return f"You've clicked on my monitor, {self.user}, so I've stopped."
        front, now = self._user32().GetForegroundWindow() or 0, time.monotonic()
        if front and front != self._users and self._on_mine(front) and now - self._acted > SETTLES and now - self._used < 0.7:
            return f"You've gone into the window I was working in, {self.user}, so I've stopped."
        self._give_back()
        if self._kept_out and now - self._kept_out > 1:
            return f"A window on my monitor keeps taking your keyboard, {self.user}, so I've stopped."
        return ""

    def _give_back(self, new: int = 0, opening: bool = False):
        """Put the user back in the window they were in, if one on his monitor has taken its place. new: or this one, on its way there.
        opening: a window that has come up elsewhere may be the one he is opening."""
        import ctypes

        import win32gui

        self._look_at_the_user()
        u = self._user32()
        front = u.GetForegroundWindow() or 0
        if front and front not in (self._users, new) and not self._on_mine(front):
            if not opening:
                self._users = front  # they have gone to another window of theirs
            return
        if not front or front == self._users or not win32gui.IsWindow(self._users) or win32gui.IsIconic(self._users):
            self._kept_out = 0.0
            return
        k = ctypes.WinDLL("kernel32")
        me, theirs = k.GetCurrentThreadId(), u.GetWindowThreadProcessId(ctypes.c_void_p(front), None)
        u.AttachThreadInput(me, theirs, True)  # Windows lets the program in front pass that on, and so whoever shares its input
        try:
            u.SetForegroundWindow(ctypes.c_void_p(self._users))
        finally:
            u.AttachThreadInput(me, theirs, False)
        # Never with a tap of Alt, as pc.py would: the user is typing, and it would join their next key.
        self._kept_out = 0.0 if (u.GetForegroundWindow() or 0) == self._users else self._kept_out or time.monotonic()

    @contextmanager
    def _step(self):
        self._acted = time.monotonic()
        try:
            yield
            time.sleep(0.05)
            self._since += 1
            if self._since > 3:  # he found another way
                self.refused = ""
        finally:
            self._acted = time.monotonic()
            self._give_back()

    # What screen.py watches to see whether the user wants their mouse back: not here (see touched).
    def still(self) -> tuple[int, int] | None:
        return None

    def escape_pressed(self) -> bool:
        return False

    # ---------- looking ----------
    def capture(self, path: Path, max_width: int):
        from PIL import ImageGrab

        self._user32()
        full = self.screen.full
        try:
            img = ImageGrab.grab(bbox=full, all_screens=True)
        except OSError as e:
            raise ActionError("I can't see my monitor just now. Is the PC locked?") from e
        real = img.size
        if img.width > max_width:
            img = img.resize((max_width, round(img.height * max_width / img.width)))
        img.convert("RGB").save(path)
        return img.size, real

    def _top(self) -> Window | None:
        """The window on top on his monitor."""
        screens = self.desktop.screens()
        return next((w for w in self.desktop.windows() if not w.minimised and screen_of(w, screens).name == self.screen.name and self._on_mine(w.id)), None)

    def top_window(self) -> str:
        w = self._top()
        return w.title if w else ""

    def _typed_in(self) -> int:
        """The whole window that letters and keys go to, which needn't be the one on top. 0 if there is none yet."""
        import win32gui

        window = self._key_window()
        return (win32gui.GetAncestor(window, 2) or window) if window else 0

    def front_window(self) -> str:
        import win32gui

        window = self._typed_in()
        return win32gui.GetWindowText(window) if window else ""

    def front_program(self) -> str:
        window = self._typed_in()
        return self._program(window) if window else ""

    # ---------- opening ----------
    def open(self, what: str):
        """Open something on his monitor. Raises ActionError if it can't be, or if the user is in the middle of using it."""
        what = what.strip()
        self._box, self._last_part = None, 0
        self._sleep()
        before = self._before = {w.id: w for w in self.desktop.windows()}
        found = ("website", what, what) if re.match(r"https?://\S+$", what) else self.pc.resolve(what)
        if not found:
            raise ActionError(f"I couldn't find an app, folder or site called {what}.")
        kind, name, target = found
        site = kind == "website"  # its window is known by being a browser's, not by its name
        fits = lambda w: True  # noqa: E731
        with self._step():
            if site:
                self.desktop.open_site(target)
                fits = lambda w: w.exe in BROWSERS  # noqa: E731
            elif kind in ("app", "builtin"):
                there = pick_window(name, [(w.id, w.title, w.exe) for w in before.values()])
                browser = there and before[there].exe in BROWSERS or re.search(r"\b(?:chrome|edge|brave|firefox|browser)\b", name, re.I)
                if browser:
                    site = True
                    self.desktop.open_site("https://www.google.com/")
                    fits = lambda w: w.exe in BROWSERS  # noqa: E731
                elif there:
                    return self._take(before[there], name)
                else:
                    self.pc.open(what)
            else:
                self.pc.open(what)
            w = self._came(before, fits, name, .5 if site else 3)
            self._take(w, name)
            if kind in ("app", "builtin") and not w.resizable and w.id not in before:
                self._after_the_splash(w, {**before, w.id: w}, name)

    def _after_the_splash(self, w: Window, before: dict, name: str):
        """Some programs show a picture first, and their own window a moment later."""
        until = time.monotonic() + 3
        while time.monotonic() < until:
            self._wait(opening=True)
            new = next((n for n in self.desktop.windows() if n.id not in before and n.exe == w.exe and not n.minimised), None)
            if new:
                return self._take(new, name)

    def _wait(self, new: int = 0, opening: bool = False):
        self._give_back(new, opening)
        if self.stopping():
            raise Stopped(f"Stopped, {self.user}.")
        time.sleep(0.04)

    def _came(self, before: dict, fits, name: str, patience: float = 3) -> Window:
        """The window that has opened, or one that was there and came forward. patience: seconds before one by another name will do."""
        began = time.monotonic()
        while time.monotonic() - began < OPEN_SECONDS:
            self._wait(opening=True)
            now = [w for w in self.desktop.windows() if not w.minimised and fits(w)]
            called = re.sub(r"^your | folder$", "", name)
            come = [w for w in now if w.id not in before]
            it = pick_window(called, [(w.id, w.title, w.exe) for w in come])
            new = next((w for w in come if w.id == it), None)
            if not new and time.monotonic() - began > patience:  # it goes by another name; but not one the user has just opened
                front = self._user32().GetForegroundWindow() or 0
                new = next((w for w in come if self._used < began or w.id != front), None)
            if new:
                self._give_back(new.id, opening=True)
                return new
            if time.monotonic() - began > 2 and now:  # it was open already, and stays where it is
                there = pick_window(called, [(w.id, w.title, w.exe) for w in now])
                if there:
                    return next(w for w in now if w.id == there)
        raise ActionError(f"{name[:1].upper()}{name[1:]} didn't open in time.")

    def _take(self, w: Window, name: str):
        """Bring a window to his monitor, over the others there."""
        if w.id == self._users and not self._on_mine(w.id):
            raise ActionError(f"{name[:1].upper()}{name[1:]} is what {self.user} is using, on the other monitor, so it has to stay there.")
        if not self._on_mine(w.id) and all(w.id != kept[0] for kept in self.moved):
            self.moved += [kept for kept in self.desktop.snapshot() if kept[0] == w.id and w.id in self._before]
        area = self.screen.work
        if not w.resizable:
            wide, high = w.rect[2] - w.rect[0], w.rect[3] - w.rect[1]
            x, y = (area[0] + area[2] - wide) // 2, max(area[1], (area[1] + area[3] - high) // 2)
            area = (x, y, x + wide, y + high)
        for _ in range(2):  # a new window may still be finding its own place
            self.desktop.place(w.id, area)
            for _ in range(10):
                self._wait(w.id, opening=True)
            if self._on_mine(w.id):
                break
        self._last = w.id
        self._last_part = 0

    # ---------- pressing ----------
    def _window_at(self, x: int, y: int) -> tuple[int, int]:
        """(the part of a window there, the whole window). ActionError if he shouldn't press it."""
        import win32gui

        self._user32()
        a = self.screen.full
        if not (a[0] <= x < a[2] and a[1] <= y < a[3]):
            raise ActionError("That point is off my monitor.")
        part = win32gui.WindowFromPoint((x, y))
        if not part:
            raise ActionError("There is nothing to press there.")
        whole = win32gui.GetAncestor(part, 2) or part
        if win32gui.GetClassName(whole) in SHELL:
            raise ActionError("That is the taskbar or the desktop. Use open instead.")
        if whole == self._users and not self._on_mine(whole):
            raise ActionError(f"That window is what {self.user} is using, so I leave it alone.")
        return part, whole

    def hover(self, x: int, y: int):
        raise self._cannot("point at things")

    def click(self, x: int, y: int, button: str = "left", times: int = 1, held: tuple = ()):
        if button != "left":
            raise self._cannot("right-click")
        if held:
            raise self._cannot("hold a key and click")
        part, whole = self._window_at(x, y)
        with self._step():
            self._box, self._all, self._last, self._last_part = None, False, whole, part
            if page := self._browser(part):
                self._wake(page)
            page = bool(self._browser(part))
            press = lambda: self._hand.do(lambda u, m: self._press(u, m, x, y, times, page), ("", None), late=("late", None))  # noqa: E731
            how, box = press()
            if how == "bare":  # it only describes its page once asked, and that takes a moment
                time.sleep(0.6)
                how, box = press()
            if how == "box":
                self._box = box
            if how in ("box", "", "bare"):  # a press sent to that window alone: the pointer stays where it is
                self._post_click(part, x, y, times)

    def _press(self, u, m, x, y, times, page=False):
        """Press what is at a point the way its own window offers. ("box", it) for somewhere to type, ("pressed", None), or ("", None) for neither.
        page: in a browser, so only look: "bare" if there is nothing there but the page."""
        from ctypes import wintypes

        def can(e, which, face):
            p = e.GetCurrentPattern(getattr(m, f"UIA_{which}PatternId"))
            return p.QueryInterface(getattr(m, f"IUIAutomation{face or which}Pattern")) if p else None
        first = e = u.ElementFromPoint(wintypes.POINT(x, y))
        walk = u.ControlViewWalker
        chosen = {m.UIA_ListItemControlTypeId, m.UIA_TabItemControlTypeId, m.UIA_RadioButtonControlTypeId, m.UIA_TreeItemControlTypeId, m.UIA_DataItemControlTypeId}
        for _ in range(5):
            if not e:
                break
            kind = e.CurrentControlType
            if kind in (m.UIA_EditControlTypeId, m.UIA_DocumentControlTypeId, m.UIA_ComboBoxControlTypeId):
                v = can(e, "Value", "")
                if v and not v.CurrentIsReadOnly:
                    return "box", e
                if kind == m.UIA_EditControlTypeId or kind == m.UIA_DocumentControlTypeId and e.CurrentNativeWindowHandle and "Chrome" not in (e.CurrentClassName or ""):
                    return "box", e
            if kind == m.UIA_GroupControlTypeId and e.CurrentIsKeyboardFocusable and can(e, "Text", "") and not can(e, "Invoke", ""):
                return "box", e  # words on a page that can be edited
            if kind in (m.UIA_WindowControlTypeId, m.UIA_DocumentControlTypeId) or kind == m.UIA_PaneControlTypeId and e is not first:
                break
            if not e.CurrentIsEnabled:
                raise ActionError("That is greyed out just now.")
            if page:
                e = walk.GetParentElement(e)
                continue
            if times == 1 and kind in chosen and (p := can(e, "SelectionItem", "")):
                p.Select()
                return "pressed", None
            for which, do in (("Invoke", "Invoke"), ("Toggle", "Toggle"), ("ExpandCollapse", ""), ("SelectionItem", "Select")):
                p = can(e, which, "")
                if p is None:
                    continue
                if which == "ExpandCollapse":
                    state = p.CurrentExpandCollapseState
                    if state == 3:  # a leaf: nothing to open
                        continue
                    (p.Collapse if state == 1 else p.Expand)()
                else:
                    getattr(p, do)()
                return "pressed", None
            e = walk.GetParentElement(e)
        if page:
            return "bare" if first and first.CurrentControlType in (m.UIA_PaneControlTypeId, m.UIA_DocumentControlTypeId) else "", None
        p = can(first, "LegacyIAccessible", "") if first else None
        if p and p.CurrentDefaultAction:
            p.DoDefaultAction()
            return "pressed", None
        return "", None

    def _post(self, window: int, message: int, w: int, l: int):
        import win32gui

        try:
            win32gui.PostMessage(window, message, w, l - (1 << 32) if l >= 1 << 31 else l)
        except win32gui.error as e:  # a program run as administrator
            raise self._cannot("work that program") from e

    def _post_click(self, part: int, x: int, y: int, times: int):
        import win32gui

        with self._as_it_sees(part, x, y) as (x, y):
            cx, cy = win32gui.ScreenToClient(part, (x, y))
            at = (cy & 0xFFFF) << 16 | cx & 0xFFFF
            self._post(part, 0x200, 0, at)
            for n in range(times):
                self._post(part, 0x203 if n else 0x201, 1, at)
                self._post(part, 0x202, 0, at)

    @contextmanager
    def _as_it_sees(self, window: int, x: int, y: int):
        """The same point as a window counts it: an older program doesn't know that its monitor is scaled."""
        import ctypes
        from ctypes import wintypes

        u, p = self._user32(), wintypes.POINT(x, y)
        u.GetWindowDpiAwarenessContext.argtypes = u.GetAwarenessFromDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        u.GetWindowDpiAwarenessContext.restype = ctypes.c_void_p
        its = u.GetWindowDpiAwarenessContext(window)
        if u.GetAwarenessFromDpiAwarenessContext(its) == 2 or not u.PhysicalToLogicalPointForPerMonitorDPI(ctypes.c_void_p(window), ctypes.byref(p)):
            yield x, y
            return
        u.SetThreadDpiAwarenessContext(ctypes.c_void_p(its))
        try:
            yield p.x, p.y
        finally:
            self._user32()

    def drag(self, x, y, x2, y2):
        raise self._cannot("drag things")

    def scroll(self, x: int, y: int, notches: int):
        part, _ = self._window_at(x, y)

        def by_itself(u, m):
            from ctypes import wintypes

            e = u.ElementFromPoint(wintypes.POINT(x, y))
            for _ in range(12):
                if not e:
                    return False
                p = e.GetCurrentPattern(m.UIA_ScrollPatternId)
                p = p.QueryInterface(m.IUIAutomationScrollPattern) if p else None
                if p and p.CurrentVerticallyScrollable:
                    was, big = p.CurrentVerticalScrollPercent, max(1, round(abs(notches) / 5))
                    for _ in range(big if abs(notches) >= 3 else abs(notches)):
                        p.Scroll(2, (3 if notches > 0 else 0) if abs(notches) >= 3 else (4 if notches > 0 else 1))
                    return p.CurrentVerticalScrollPercent != was or was in (0, 100)
                e = u.ControlViewWalker.GetParentElement(e)
            return False
        with self._step():
            if self._browser(part) or not self._hand.do(by_itself, False):
                with self._as_it_sees(part, x, y) as (x, y):
                    for _ in range(abs(notches)):
                        self._post(part, 0x20A, ((-120 if notches > 0 else 120) & 0xFFFF) << 16, (y & 0xFFFF) << 16 | x & 0xFFFF)
                        time.sleep(0.02)

    # ---------- typing ----------
    def _cannot(self, what: str) -> NeedsHands:
        self.refused, self._since = what, 0
        return NeedsHands(f"I can't {what} without the mouse and keyboard, which {self.user} is using. Try another way.")

    def type_text(self, text: str):
        if self._box is None:
            raise ActionError("Click the box it goes in first.")
        for i, line in enumerate(text.split("\n")):
            if i:
                self.press("enter")
            if line:
                with self._step():
                    self._write(line)

    @staticmethod
    def _words(box, m) -> str | None:
        """What a box holds now. None if it doesn't say."""
        p = box.GetCurrentPattern(m.UIA_ValuePatternId)
        if p:
            return p.QueryInterface(m.IUIAutomationValuePattern).CurrentValue or ""
        p = box.GetCurrentPattern(m.UIA_TextPatternId)
        return p.QueryInterface(m.IUIAutomationTextPattern).DocumentRange.GetText(100_000) or "" if p else None

    def _write(self, text: str):
        box, whole, page = self._box, self._all, self._browser(self._last_part)
        self._all = False

        def put(u, m):
            """How it went: "done", "by hand" (letter by letter), or "wrong"."""
            if box.CurrentIsPassword:
                raise ActionError("That is for a password, which I leave to the user.")
            if page:
                return "by hand"
            p = box.GetCurrentPattern(m.UIA_ValuePatternId)
            v = p.QueryInterface(m.IUIAutomationValuePattern) if p else None
            if v is None or v.CurrentIsReadOnly:
                return "by hand"
            was = "" if whole else (v.CurrentValue or "").rstrip("\r\n")
            v.SetValue(was + text)
            for _ in range(10):
                if _same_words(v.CurrentValue, was + text):
                    return "done"
                time.sleep(0.05)
            return "wrong"
        how = self._hand.do(put, "wrong", late="done")
        if how == "done":
            if window := self._own_window():
                self._post(window, 0xB1, 1 << 30, 1 << 30)  # EM_SETSEL: go on from the end
            return
        window = page or self._own_window()
        if not window or how == "wrong":
            raise self._cannot("type in there")
        was = "" if whole else self._hand.do(lambda u, m: self._words(box, m), "") or ""
        if page:
            self._wake(page)
            if whole:
                self._empty(page, box)
                was = ""
        elif whole:
            self._post(window, 0xB1, 0, -1)  # EM_SETSEL: all of it
            if not text:
                self._post(window, 0x303, 0, 0)  # WM_CLEAR
        raw = text.encode("utf-16-le")
        for i in range(0, len(raw), 2):
            self._post(window, 0x102, int.from_bytes(raw[i:i + 2], "little"), 1)
        if not text:
            return
        for _ in range(40):
            now = self._hand.do(lambda u, m: self._words(box, m), None)
            if now is None or now != was and _same_words(text, "") or _same_words(text, now[-len(text) - 2:]) or re.sub(r"\s+", " ", text).strip() in re.sub(r"\s+", " ", now):
                return
            time.sleep(0.05 + len(text) / 40000)
        raise self._cannot("type in there")

    def _empty(self, page: int, box):
        """Take out all that is in a box on a page. (Ctrl+A would need the real Ctrl.)"""
        words = lambda: re.sub(r"\s", "", self._hand.do(lambda u, m: self._words(box, m), "") or "")  # noqa: E731
        n = len(self._hand.do(lambda u, m: self._words(box, m), "") or "") if words() else 0
        if n > 3000:
            raise self._cannot("replace that much")
        for key in ("end", "backspace", "delete") if n else ():
            for _ in range(1 if key == "end" else n + 1):
                self._key(page, key)
        until = time.monotonic() + 3
        while words():  # letters sent before it is done would be lost among the keys
            if time.monotonic() > until:
                raise self._cannot("replace what is in there")
            time.sleep(0.05)
        time.sleep(0.1)

    # ---------- windows that are browsers inside ----------
    @staticmethod
    def _browser(part: int) -> int:
        """The browser's own window that `part` is in, 0 if it isn't a browser."""
        import win32gui

        while part:
            if win32gui.GetClassName(part).startswith("Chrome_WidgetWin"):
                return part
            part = win32gui.GetParent(part)
        return 0

    def _wake(self, window: int):
        if self._awake != window:
            self._sleep()
            self._post(window, 0x06, 1, 0)  # WM_ACTIVATE
            self._post(window, 0x07, 0, 0)  # WM_SETFOCUS
            self._awake = window
            time.sleep(0.05)

    def _sleep(self):
        import win32gui

        window, self._awake = self._awake, 0
        if window and win32gui.IsWindow(window) and self._user32().GetForegroundWindow() != window:
            self._post(window, 0x06, 0, 0)
            self._post(window, 0x08, 0, 0)  # WM_KILLFOCUS

    def _own_window(self) -> int:
        """The window of the box itself, for programs whose boxes are windows. 0 for one that is only drawn."""
        import win32gui

        window = self._hand.do(lambda u, m: self._box.CurrentNativeWindowHandle, 0) or 0
        return window if window and re.search(r"edit|scintilla", win32gui.GetClassName(window), re.I) else 0

    def press(self, combo: str):
        keys = re.sub(r"\s+", "", combo.lower()).replace("control+", "ctrl+")
        if keys == "ctrl+a":
            if self._box is None:
                raise ActionError("Click the box first.")
            self._all = True
            return
        if keys not in SINGLE:
            raise self._cannot(f"press {combo}")
        if keys in ("backspace", "delete") and self._all:
            with self._step():
                self._write("")
            return
        window = self._key_window()
        if not window:
            raise ActionError("Click in the window first.")
        with self._step():
            if self._browser(window):
                self._wake(window)
            self._key(window, keys)
            time.sleep(0.1)

    def _key(self, window: int, key: str):
        code = KEYS[{"return": "enter"}.get(key, key)]
        place = 1 | self._user32().MapVirtualKeyW(code, 0) << 16 | (code in EXTENDED) << 24
        self._post(window, 0x100, code, place)  # the program makes the character of it itself
        self._post(window, 0x101, code, place | 0xC0000000)

    def _key_window(self) -> int:
        """The window a key goes to: the box's own, or the one it is drawn in."""
        import win32gui

        if page := self._last_part and win32gui.IsWindow(self._last_part) and self._browser(self._last_part):
            return page

        def nearest(u, m):
            e = self._box
            for _ in range(60):
                if not e:
                    return 0
                if e.CurrentNativeWindowHandle:
                    return e.CurrentNativeWindowHandle
                e = u.RawViewWalker.GetParentElement(e)
            return 0
        window = self._hand.do(nearest, 0) if self._box is not None else 0
        window = window or self._last
        return window if window and win32gui.IsWindow(window) else 0

    def finish(self, over: bool = True):
        """over: False if he has only stopped to ask something."""
        for do in (self._sleep, self._give_back, *([self._put_back] if over else [])):
            try:
                do()
            except Exception as e:  # what is left still has to be done
                print(f"(couldn't leave my monitor tidily: {e.__class__.__name__}: {e})")
        let_go()

    def _put_back(self):
        """The user's windows that he took, where they were, behind the one they are using."""
        import win32con
        import win32gui

        screens = self.desktop.screens()
        theirs = next((w for w in self.desktop.windows() if w.id == self._users), None)
        if not self.moved or theirs and fills(theirs, screen_of(theirs, screens)):
            return  # nothing is put near a game or a film: next time
        there = {w.id for w in self.desktop.windows()}
        kept, self.moved[:] = list(self.moved), []
        for window, placed, seen in kept:
            if window not in there or window == self._users or not self._on_mine(window):
                continue  # closed, or the user has already moved it
            self.desktop.put_back([(window, placed, seen)])
            if theirs:
                win32gui.SetWindowPos(window, theirs.id, 0, 0, 0, 0, win32con.SWP_NOMOVE | win32con.SWP_NOSIZE | win32con.SWP_NOACTIVATE)
        self._give_back()


class Borrowed(HisMonitor):
    """The same monitor, worked with the real mouse and keyboard, which the user has lent him for one job. They get them back as they were."""
    hands = True
    how = ""

    def prepare(self):
        super().prepare()
        self._was = WindowsScreen.pointer(self)
        WindowsScreen.escape_pressed(self)

    def touched(self) -> str:
        return "" if self._as_it_is() == self._where else f"My monitor has changed or gone, {self.user}, so I've stopped."

    def _give_back(self, new: int = 0, opening: bool = False):
        pass

    # Here letters go to the window that is really in front.
    def front_window(self) -> str:
        return WindowsScreen.front_window(self)

    def front_program(self) -> str:
        return WindowsScreen.front_program(self)

    def still(self):
        return self.pointer()

    def escape_pressed(self) -> bool:
        return WindowsScreen.escape_pressed(self)

    def hover(self, x, y):
        self._window_at(x, y)
        WindowsScreen.hover(self, x, y)

    def click(self, x, y, button="left", times=1, held=()):
        self._window_at(x, y)
        WindowsScreen.click(self, x, y, button, times, held)

    def drag(self, x, y, x2, y2):
        self._window_at(x, y), self._window_at(x2, y2)
        WindowsScreen.drag(self, x, y, x2, y2)

    def scroll(self, x, y, notches):
        self._window_at(x, y)
        WindowsScreen.scroll(self, x, y, notches)

    def _ready(self):
        if not self._on_mine(self._user32().GetForegroundWindow() or 0):
            raise ActionError("Click in the window on my monitor first.")

    def type_text(self, text):
        self._ready()
        self.pc.type_text(text)

    def press(self, combo):
        self._ready()
        self.pc.press(combo)
        self.escape_pressed()  # forget an Esc he pressed himself

    def finish(self, over: bool = True):
        from .pc import _to_front

        def pointer():
            own_hand.moved()
            self._user32().SetCursorPos(*self._was)

        def window():
            if self._users and self._on_mine(self._user32().GetForegroundWindow() or 0):
                _to_front(self._users)
        for do in (pointer, window):
            try:
                do()
            except Exception as e:
                print(f"(couldn't give the mouse and keyboard back as they were: {e.__class__.__name__}: {e})")
        super().finish(over)


def _same_words(a: str | None, b: str) -> bool:
    return re.sub(r"\s+", " ", a or "").strip() == re.sub(r"\s+", " ", b).strip()
