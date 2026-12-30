"""The windows and screens of this PC: what is open and where, and moving it about. Closing one is only ever asked of it, as its X does."""
from __future__ import annotations

import os
import re
import subprocess
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from .pc import NO_WINDOW, ActionError

HIS_APP = "jarvis.exe"  # the app with his window in it, on a Mac (mac/app)
BROWSERS = {"chrome.exe", "msedge.exe", "brave.exe", "firefox.exe", "opera.exe", "vivaldi.exe", "arc.exe"}
Rect = tuple[int, int, int, int]  # left, top, right, bottom, in real pixels


def is_display(title: str) -> bool:
    """Whether a browser window's title is Jarvis's own page: "Jarvis" in a window of its own, "Jarvis - Google Chrome"
    as a tab. "Jarvis - Claude - Google Chrome" is the user's Claude project about him."""
    return bool(re.fullmatch(r"Jarvis(?: - Google Chrome.*|(?: and \d+ more pages?)?(?: - (?!Claude\b)[^-]+)? - Microsoft\W*Edge)?", title))


@dataclass
class Screen:
    name: str
    full: Rect
    work: Rect  # without the taskbar
    main: bool = False
    label: str = ""  # what the screen calls itself: "SAMSUNG", "VG271 S"


@dataclass
class Window:
    id: int
    title: str
    exe: str             # "chrome.exe"
    path: str = ""
    rect: Rect = (0, 0, 0, 0)  # as seen, without the invisible border
    minimised: bool = False
    maximised: bool = False
    resizable: bool = True
    on_top: bool = False  # always on top, such as picture in picture
    pid: int = 0


@dataclass
class Page:
    """What a browser window shows. Only ever of an ordinary window: see Desktop.page."""
    address: str         # as the address bar has it
    title: str
    tabs: tuple = ()     # the names of all its tabs, () if they can't be told
    profile: str = ""    # the folder of its browser profile ("Profile 4"), "" for the usual one or if it can't be told


_BROWSER = r"Google Chrome|Microsoft Edge|Brave|Vivaldi|Opera|Chromium"


def private(name: str) -> bool:
    """Whether a browser window's own full name says it is a private one: "... - Google Chrome (Incognito)". What follows
    the browser's name in brackets is always that or a guest, in any language; a profile comes after a dash."""
    name = name.replace("\u200b", "")
    after = re.split(rf"(?:{_BROWSER})(?: (?:Beta|Dev|Canary))?", name)
    return len(after) < 2 or after[-1].lstrip().startswith("(") or "InPrivate" in name or "Incognito" in after[-1]


def tab_open(title: str, tabs) -> bool:
    """Whether one of `tabs` is the page called `title`. A tab adds to it: "Moles - Memory usage - 120 MB"."""
    return any(t == title or t.startswith(f"{title} - ") for t in map(page_title, tabs))


def screen_of(w: Window, screens: list[Screen]) -> Screen:
    """The screen most of the window is on."""
    def shared(s: Screen) -> int:
        return max(0, min(w.rect[2], s.full[2]) - max(w.rect[0], s.full[0])) * max(0, min(w.rect[3], s.full[3]) - max(w.rect[1], s.full[1]))
    best = max(screens, key=shared)
    return best if shared(best) else next((s for s in screens if s.main), screens[0])


def fills(w: Window, s: Screen) -> bool:
    """Full screen, over the taskbar: a game or a video. (A maximised window leaves the taskbar.)"""
    r = w.rect
    return not w.maximised and not w.minimised and r[0] <= s.full[0] and r[1] <= s.full[1] and r[2] >= s.full[2] and r[3] >= s.full[3]


# The address in each browser window's bar, read through Windows' accessibility tools: "<window>\t<address>".
_ADDRESSES = """
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$auto = [Windows.Automation.AutomationElement]
$edit = New-Object Windows.Automation.PropertyCondition($auto::ControlTypeProperty, [Windows.Automation.ControlType]::Edit)
$bar = New-Object Windows.Automation.OrCondition((New-Object Windows.Automation.PropertyCondition($auto::AccessKeyProperty, 'Ctrl+L')),
  (New-Object Windows.Automation.PropertyCondition($auto::NameProperty, 'Address and search bar')))
$both = New-Object Windows.Automation.AndCondition($edit, $bar)
foreach ($id in {ids}) {{
  try {{
    $found = $auto::FromHandle([IntPtr]$id).FindFirst('Descendants', $both)
    if ($found) {{ "$id`t" + $found.GetCurrentPattern([Windows.Automation.ValuePattern]::Pattern).Current.Value }}
  }} catch {{ }}
}}
"""


def web_address(shown: str) -> str:
    """The address bar leaves out "https://". "" if what is in it isn't a web address."""
    shown = shown.strip()
    if re.match(r"https?://\S+$", shown):
        return shown
    return f"https://{shown}" if re.fullmatch(r"[\w-]+(\.[\w-]+)+(:\d+)?([/?#]\S*)?", shown) else ""


def page_title(name: str) -> str:
    """The page's own title, from its window's full name or its tab's: "(3) Moles - Google Chrome - Sara" is "Moles"."""
    t = re.split(rf" [-—–] (?:{_BROWSER})\b", name.replace("\u200b", ""))[0]
    return re.sub(r"^\(\d+\+?\) ", "", t).strip()


class Desktop:
    """The real thing. Works in real pixels, whatever each screen's scaling."""

    def __init__(self, pc):
        self.pc = pc

    @contextmanager
    def _pixels(self):
        import ctypes

        self.pc._need_windows()
        u = ctypes.WinDLL("user32")
        u.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        u.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
        before = u.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
        try:
            yield before
        finally:
            if before:
                u.SetThreadDpiAwarenessContext(ctypes.c_void_p(before))

    def screens(self) -> list[Screen]:
        """Left to right."""
        import win32api

        labels = self._labels()
        with self._pixels():
            found = [win32api.GetMonitorInfo(m) for m, _, _ in win32api.EnumDisplayMonitors()]
        if not found:
            raise ActionError("I can't see your screens just now.")
        return sorted((Screen(i["Device"], tuple(i["Monitor"]), tuple(i["Work"]), bool(i["Flags"] & 1), labels.get(i["Device"], "")) for i in found),
                      key=lambda s: (s.full[0], s.full[1]))

    @staticmethod
    def _labels() -> dict[str, str]:
        """Each screen's own name, by the one Windows gives it ("\\\\.\\DISPLAY2"). {} if Windows won't say."""
        import ctypes
        import struct

        u = ctypes.WinDLL("user32")
        try:
            paths, modes = ctypes.c_uint32(), ctypes.c_uint32()
            if u.GetDisplayConfigBufferSizes(2, ctypes.byref(paths), ctypes.byref(modes)):  # 2: the screens in use
                return {}
            path, mode = ctypes.create_string_buffer(72 * paths.value), ctypes.create_string_buffer(64 * modes.value)
            if u.QueryDisplayConfig(2, ctypes.byref(paths), path, ctypes.byref(modes), mode, None):
                return {}
            out = {}
            for i in range(paths.value):
                p = path.raw[72 * i:72 * (i + 1)]  # a DISPLAYCONFIG_PATH_INFO: the graphics card's end, then the screen's
                names = []
                for kind, size, at, end, start in ((1, 84, 20, 84, 0), (2, 420, 36, 164, 20)):
                    ask = ctypes.create_string_buffer(struct.pack("<II", kind, size) + p[start:start + 12], size)
                    if u.DisplayConfigGetDeviceInfo(ask):
                        break
                    names.append(ask.raw[at:end].decode("utf-16-le", "replace").split("\0")[0])
                if len(names) == 2:
                    out[names[0]] = names[1]
            return out
        except (AttributeError, OSError):
            return {}

    def own(self) -> Window | None:
        """The window Jarvis himself is shown in, or None if it isn't open."""
        mine = self.windows(own=True)
        return next((w for w in mine if not w.minimised), mine[0] if mine else None)

    def windows(self, own: bool | None = False) -> list[Window]:
        """The user's own windows, front to back. Not Jarvis's, nor dialogs, which go with their window.
        own: Jarvis's display instead, whether in a window of its own or the tab showing in a browser. None: both."""
        import ctypes

        import psutil
        import win32con
        import win32gui
        import win32process

        found, programs = [], {}
        with self._pixels():
            mine = self._jarvis()

            def look(window, _):
                title, hidden = win32gui.GetWindowText(window), ctypes.c_int(0)
                if not title or window in mine or not win32gui.IsWindowVisible(window) or win32gui.GetWindow(window, win32con.GW_OWNER) \
                        or win32gui.GetClassName(window) in ("Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"):
                    return
                ctypes.windll.dwmapi.DwmGetWindowAttribute(ctypes.c_void_p(window), 14, ctypes.byref(hidden), 4)
                looks, extra = win32gui.GetWindowLong(window, win32con.GWL_STYLE), win32gui.GetWindowLong(window, win32con.GWL_EXSTYLE)
                if hidden.value or extra & (win32con.WS_EX_TOOLWINDOW | win32con.WS_EX_NOACTIVATE):
                    return
                pid = win32process.GetWindowThreadProcessId(window)[1]
                if pid not in programs:
                    programs[pid] = self._program(psutil, pid)
                exe, path = programs[pid]
                display = exe in BROWSERS and is_display(title)
                if pid == os.getpid() or exe is None or own not in (None, display) or title.startswith("Jarvis at work"):
                    return
                flags, show, _, _, normal = win32gui.GetWindowPlacement(window)
                small = bool(win32gui.IsIconic(window))
                # Iconic windows can report a rectangle at -32000 instead of their place on the monitor.
                found.append(Window(window, title, exe, path, tuple(normal) if small else self._seen(window), small,
                                    show == win32con.SW_SHOWMAXIMIZED or small and bool(flags & 2),
                                    bool(looks & win32con.WS_THICKFRAME), bool(extra & win32con.WS_EX_TOPMOST), pid))
            win32gui.EnumWindows(look, None)
        return found

    def _program(self, psutil, pid: int) -> tuple[str | None, str]:
        """(file name, full path). (None, "") for Jarvis's own Chrome."""
        own = getattr(self.pc, "own_chrome", None)
        try:
            p = psutil.Process(pid)
            name = p.name().lower()
            if own and name in BROWSERS and any(str(own.folder).lower() in a.lower() for a in p.cmdline()):
                return None, ""
            try:
                return name, p.exe()
            except psutil.Error:
                return name, ""
        except psutil.Error:
            return "", ""

    @staticmethod
    def _jarvis() -> set[int]:
        """The window Jarvis's own text goes to."""
        import ctypes

        import win32gui

        k = ctypes.WinDLL("kernel32")
        k.GetConsoleWindow.restype = ctypes.c_void_p
        console = k.GetConsoleWindow()
        return {console, win32gui.GetAncestor(console, 3)} if console else set()  # 3: its owner, if a terminal hosts it

    @staticmethod
    def _seen(window: int) -> Rect:
        import ctypes
        from ctypes import wintypes

        import win32gui

        u = ctypes.WinDLL("user32")
        u.GetWindowDpiAwarenessContext.argtypes = u.GetAwarenessFromDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        u.GetWindowDpiAwarenessContext.restype = ctypes.c_void_p
        r = wintypes.RECT()
        # An older program that leaves scaling to Windows is thrown about if even its border touches a screen with
        # other scaling, so its border counts as part of it, which leaves a gap of a few pixels.
        old = u.GetAwarenessFromDpiAwarenessContext(u.GetWindowDpiAwarenessContext(window)) != 2
        if old or ctypes.windll.dwmapi.DwmGetWindowAttribute(ctypes.c_void_p(window), 9, ctypes.byref(r), ctypes.sizeof(r)):
            return win32gui.GetWindowRect(window)
        return r.left, r.top, r.right, r.bottom

    def front(self) -> int:
        """The window in use, even if one of Jarvis's is over it (a request typed there). 0 if there is none."""
        import win32gui

        now, open_ = win32gui.GetForegroundWindow(), [w for w in self.windows() if not w.minimised]
        return next((w.id for w in open_ if w.id == now), None) or next((w.id for w in open_ if not w.on_top), 0)

    # ---------- moving ----------
    def _check(self, window: int):
        import ctypes

        if ctypes.windll.user32.IsHungAppWindow(ctypes.c_void_p(window)):
            raise ActionError("That window isn't responding, so I've left it.")

    def place(self, window: int, rect: Rect, maximise: bool = False):
        """Move a window to `rect` and bring it above the others. maximise: fill the screen that is on."""
        import win32con
        import win32gui

        flags = win32con.SWP_NOZORDER | win32con.SWP_NOACTIVATE
        with self._pixels():
            self._check(window)
            try:
                if win32gui.IsIconic(window):
                    win32gui.ShowWindow(window, win32con.SW_SHOWNOACTIVATE)
                if win32gui.GetWindowPlacement(window)[1] == win32con.SW_SHOWMAXIMIZED:
                    win32gui.ShowWindow(window, win32con.SW_RESTORE)
                want = rect
                for _ in range(5):
                    win32gui.SetWindowPos(window, 0, want[0], want[1], want[2] - want[0], want[3] - want[1], flags)
                    outer, seen = win32gui.GetWindowRect(window), self._seen(window)
                    if tuple(outer) != want and want == rect:
                        continue  # it resizes itself on reaching a screen with other scaling, so once more
                    if all(abs(a - b) <= 1 for a, b in zip(seen, rect)):
                        break
                    want = tuple(r + o - s for r, o, s in zip(rect, outer, seen))  # make up for the invisible border
                if maximise:
                    win32gui.ShowWindow(window, win32con.SW_SHOWMAXIMIZED)
                self._raise(window)
            except win32gui.error as e:
                raise ActionError("Windows won't let me move that one.") from e

    @staticmethod
    def _raise(window: int):
        import win32con
        import win32gui

        if win32gui.GetWindowLong(window, win32con.GWL_EXSTYLE) & win32con.WS_EX_TOPMOST:
            return
        flags = win32con.SWP_NOMOVE | win32con.SWP_NOSIZE | win32con.SWP_NOACTIVATE
        for order in (win32con.HWND_TOPMOST, win32con.HWND_NOTOPMOST):  # the way to the top that needs no focus
            win32gui.SetWindowPos(window, order, 0, 0, 0, 0, flags)

    def minimise(self, window: int):
        import win32con
        import win32gui

        self._check(window)
        win32gui.ShowWindow(window, win32con.SW_SHOWMINNOACTIVE)

    def close(self, window: int):
        """Ask a window to close, as its X does, so that it can still ask about anything unsaved. Whether it did is for the caller to see."""
        import win32con
        import win32gui

        self._check(window)
        if not win32gui.IsWindowEnabled(window):
            raise ActionError("That window is waiting for an answer from you, so I've left it.")
        try:
            win32gui.PostMessage(window, win32con.WM_CLOSE, 0, 0)
        except win32gui.error as e:
            raise ActionError("Windows won't let me close that one.") from e

    def use(self, window: int):
        """Give a window the keyboard."""
        from .pc import _to_front

        _to_front(window)

    def restore_focus(self, window: int):
        """Ask for the keyboard without the Alt key used when switching apps by voice."""
        import win32gui

        try:
            win32gui.SetForegroundWindow(window)
        except win32gui.error:
            pass  # the caller checks which window actually got it

    # ---------- putting back ----------
    def snapshot(self, own: bool = False) -> list[tuple]:
        """Where every window is, back to front, for put_back. own: Jarvis's display too."""
        import win32gui

        with self._pixels():
            return [(w.id, win32gui.GetWindowPlacement(w.id), None if w.maximised or w.minimised else w.rect) for w in reversed(self.windows(None if own else False))]

    def put_back(self, before: list[tuple]) -> int:
        """Returns how many windows were put back. Ones closed or opened since are left alone."""
        import win32con
        import win32gui

        done, now = 0, {w.id for w in self.windows(None)}
        for window, (flags, show, small, big, normal), seen in before:
            if window not in now:
                continue
            try:
                self._check(window)
                if seen:
                    self.place(window, seen)
                else:
                    with self._pixels():
                        if show == win32con.SW_SHOWMAXIMIZED:  # it fills the screen its normal place is on
                            win32gui.ShowWindow(window, win32con.SW_RESTORE)
                        elif show == win32con.SW_SHOWMINIMIZED:
                            show = win32con.SW_SHOWMINNOACTIVE
                        win32gui.SetWindowPlacement(window, (flags, show, small, big, normal))
                        if show == win32con.SW_SHOWMAXIMIZED:
                            self._raise(window)
                done += 1
            except (ActionError, win32gui.error):
                continue
        return done

    # ---------- what is in them ----------
    def addresses(self, windows: list[Window]) -> dict[int, str]:
        """The web address showing in each browser window."""
        ids = [w.id for w in windows if w.exe in BROWSERS and not w.minimised]
        if not ids:
            return {}
        try:
            out = self.pc._powershell(_ADDRESSES.format(ids=",".join(map(str, ids))), 20)
        except (OSError, ActionError, subprocess.SubprocessError):
            return {}
        rows = [line.split("\t", 1) for line in out.splitlines() if "\t" in line]
        return {int(i): url for i, shown in rows if i.isdigit() and (url := web_address(shown))}

    def page(self, w: Window) -> Page | None:
        """The page in front in a browser window. None for a private or guest window, or one that can't be told from those:
        Chrome keeps "Incognito" out of the window's title, so the title alone won't do.

        The browser's own buttons and bars are walked, never the page itself: reading into that makes the browser keep
        a description of every page for good, which slows it down."""
        if w.exe not in BROWSERS:
            return None
        try:
            u, m, root = self._browser_window(w.id)
            if not root or private(root.CurrentName or ""):
                return None
            bar, tabs, left = None, [], [600]
            walk = u.ControlViewWalker

            def look(e, deep):
                nonlocal bar
                c = walk.GetFirstChildElement(e)
                while c and left[0] > 0:
                    left[0] -= 1
                    kind, called = c.CurrentControlType, c.CurrentClassName or ""
                    if kind == m.UIA_TabItemControlTypeId:
                        tabs.append(c.CurrentName or "")
                    elif kind == m.UIA_EditControlTypeId and "Omnibox" in called:
                        bar = bar or c
                    elif deep and kind not in (m.UIA_DocumentControlTypeId, m.UIA_ButtonControlTypeId) and "Contents" not in called and "Chrome_" not in called:
                        look(c, deep - 1)
                    c = walk.GetNextSiblingElement(c)
            look(root, 10)
            if not bar or bar.CurrentHasKeyboardFocus:  # something is being typed there
                return None
            pattern = bar.GetCurrentPattern(m.UIA_ValuePatternId)
            shown = (pattern.QueryInterface(m.IUIAutomationValuePattern).CurrentValue or "") if pattern else ""
            return Page(shown, page_title(root.CurrentName), tuple(tabs), self._profile(w.id)) if shown else None
        except Exception:  # it closed or changed while it was read
            return None

    def is_private(self, w: Window) -> bool:
        """Whether this browser window says it is a private one."""
        try:
            root = self._browser_window(w.id)[2]
            return bool(root) and private(root.CurrentName or "")
        except Exception:
            return False

    @staticmethod
    def _browser_window(window: int):
        """(UI Automation, its names, the part of a browser window that has its full name)"""
        import comtypes
        import comtypes.client

        try:
            comtypes.CoInitialize()  # requests may come from any thread
        except OSError:
            pass
        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen import UIAutomationClient as m

        u = comtypes.client.CreateObject("{ff48dba4-60ef-4201-aa87-54103eef594e}", interface=m.IUIAutomation)
        return u, m, u.ElementFromHandle(window).FindFirst(m.TreeScope_Children, u.CreatePropertyCondition(m.UIA_ClassNamePropertyId, "BrowserRootView"))

    @staticmethod
    def _profile(window: int) -> str:
        """The browser profile a window belongs to, which Windows keeps to group them on the taskbar: "Chrome.UserData.Profile4"."""
        try:
            from win32com.propsys import propsys, pscon

            name = propsys.SHGetPropertyStoreForWindow(window, propsys.IID_IPropertyStore).GetValue(pscon.PKEY_AppUserModel_ID).GetValue()
            return re.sub(r"(?<=Profile)(?=\d)", " ", str(name or "").split(".")[2]) if str(name or "").count(".") >= 2 else ""
        except Exception:
            return ""

    def folders(self) -> dict[int, str]:
        """The folder each File Explorer window shows."""
        try:
            from urllib.parse import unquote, urlsplit

            import pythoncom
            import win32com.client

            pythoncom.CoInitialize()
            out = {}
            for w in win32com.client.Dispatch("Shell.Application").Windows():
                url = str(w.LocationURL or "")
                if url.startswith("file:///"):
                    out[int(w.HWND)] = unquote(urlsplit(url).path).lstrip("/").replace("/", "\\")
            return out
        except Exception:  # Explorer busy, or a window closing as it is read
            return {}

    # ---------- opening ----------
    def open_site(self, url: str):
        """Open an address in a window of its own, so placing it doesn't move the user's other tabs."""
        self.open_sites([url])

    def open_sites(self, urls: list[str], profile: str = "", exe: str = ""):
        """Open addresses as the tabs of one new window, the first in front. profile, exe: the browser profile (its folder)
        and program they were in, if known. A site kept to one of the user's own profiles goes there all the same."""
        from .profiles import BROWSERS as INSTALLED
        from .profiles import command

        mine = self.pc.profiles.for_url(urls[0])
        if mine:
            args = command(mine, urls[0])
            if not args:
                raise ActionError(f"I can't find your {mine.name} profile on this PC, so I haven't opened anyone else's.")
            args.insert(-1, "--new-window")
        else:
            program = exe if profile and re.fullmatch(r"Default|Profile \d+", profile) and os.path.basename(exe).lower() in BROWSERS and os.path.isfile(exe) else ""
            usual = program or self._browser(INSTALLED)
            args = [usual, *([f"--profile-directory={profile}"] if program else []), "--new-window", urls[0]] if usual else None
        if args:
            try:
                subprocess.Popen([*args, *urls[1:]], creationflags=NO_WINDOW)
                return
            except OSError:
                pass
        for url in urls:
            self.pc.open_url(url)

    @staticmethod
    def _browser(installed: dict) -> str | None:
        """The program of the user's usual browser, if it is one that takes --new-window."""
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice") as k:
                kind = str(winreg.QueryValueEx(k, "ProgId")[0]).lower()
        except OSError:
            return None
        name = next((n for sign, n in (("chrome", "chrome"), ("msedge", "edge"), ("brave", "brave")) if kind.startswith(sign)), None)
        roots = [os.environ.get(r, "") for r in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
        return next((str(p) for r in roots if name and r and (p := Path(r) / installed[name][1]).exists()), None)

    def open_target(self, target: str):
        self.pc._start(target)

    def wait(self, seconds: float):
        time.sleep(seconds)
