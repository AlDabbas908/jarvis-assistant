"""Doing things on the Windows PC: open apps and sites, type, press keys, volume, media."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path
from urllib.parse import quote_plus

from .. import failures, my_games, own_hand, programs
from . import apps as names
from .profiles import Profiles, open_in

IS_WINDOWS = sys.platform == "win32"
NO_WINDOW = 0x08000000 if IS_WINDOWS else 0  # CREATE_NO_WINDOW: no console flashes up


class ActionError(RuntimeError):
    """Something Jarvis can say out loud, e.g. "I couldn't find an app called Zoom"."""


class WhichOne(ActionError):
    """Several people fit the name. people: [(address, name)]."""

    def __init__(self, name: str, people: list):
        super().__init__(f"Which {name} do you mean: {' or '.join(f'{who}, at {address}' for address, who in people[:3])}?")
        self.name, self.people = name, people


class NotSent(ActionError):
    """A message that was to go hasn't, for certain. again: whether trying once more in a minute may help."""

    def __init__(self, why: str, again: bool = True):
        super().__init__(why)
        self.again = again


# Virtual key codes (https://learn.microsoft.com/windows/win32/inputdev/virtual-key-codes).
KEYS = {
    "ctrl": 0x11, "control": 0x11, "alt": 0x12, "shift": 0x10, "win": 0x5B, "windows": 0x5B,
    "enter": 0x0D, "return": 0x0D, "tab": 0x09, "esc": 0x1B, "escape": 0x1B, "space": 0x20,
    "backspace": 0x08, "delete": 0x2E, "del": 0x2E, "insert": 0x2D, "home": 0x24, "end": 0x23,
    "pageup": 0x21, "page up": 0x21, "pagedown": 0x22, "page down": 0x22,
    "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27, "printscreen": 0x2C, "print screen": 0x2C,
    "volume_mute": 0xAD, "volume_down": 0xAE, "volume_up": 0xAF,
    "media_next": 0xB0, "media_previous": 0xB1, "media_play_pause": 0xB3,
    **{f"f{i}": 0x6F + i for i in range(1, 13)},
}
EXTENDED = {0x2E, 0x2D, 0x24, 0x23, 0x21, 0x22, 0x26, 0x28, 0x25, 0x27, 0x5B}


def parse_keys(combo: str) -> list[int]:
    """ "ctrl+shift+s" / "alt tab" -> virtual key codes, modifiers first."""
    parts = [p for p in re.split(r"\s*\+\s*|\s+(?:and\s+)?", combo.lower().strip()) if p]
    joined = []
    i = 0
    while i < len(parts):  # rejoin two-word keys like "page up"
        two = " ".join(parts[i:i + 2])
        if two in KEYS and i + 1 < len(parts):
            joined.append(two); i += 2
        else:
            joined.append(parts[i]); i += 1
    codes = []
    for p in joined:
        if p in KEYS:
            codes.append(KEYS[p])
        elif len(p) == 1 and p.isalnum():
            codes.append(ord(p.upper()))
        else:
            raise ActionError(f"I don't know the key {p}.")
    return codes


EXE_NAMES = {"word": "winword", "powerpoint": "powerpnt", "microsoft edge": "msedge", "edge": "msedge",
             "google chrome": "chrome", "microsoft teams": "ms-teams", "teams": "ms-teams", "file explorer": "explorer",
             "visual studio code": "code", "paint": "mspaint", "task manager": "taskmgr"}


def pick_window(want: str, windows: list[tuple[int, str, str]]) -> int | None:
    """The window meant by "Discord" or "my physics notes", from (window, title, program) front to back.
    A program of that name comes first, then a title that is it or ends with it, then one with it inside."""
    norm = names._norm
    q = norm(want)
    if not q:
        return None
    alias = norm(names.APP_ALIASES.get(q, q))
    exe = EXE_NAMES.get(alias, alias).replace(" ", "")
    for fits in (lambda t, p: p == exe, lambda t, p: t in (q, alias), lambda t, p: t.endswith((" " + q, " " + alias)),
                 lambda t, p: f" {q} " in f" {t} "):
        for window, title, program in windows:
            if fits(norm(title), re.sub(r"\.exe$", "", program.lower()).replace(" ", "")):
                return window
    return None


def _open_windows() -> list[tuple[int, str, str]]:
    """(window, title, program) of each window the user could switch to, front to back."""
    import ctypes

    import psutil
    import win32gui
    import win32process

    found = []

    def look(window, _):
        title, hidden = win32gui.GetWindowText(window), ctypes.c_int(0)
        if not title or not win32gui.IsWindowVisible(window) or win32gui.GetClassName(window) in ("Progman", "WorkerW"):
            return
        ctypes.windll.dwmapi.DwmGetWindowAttribute(ctypes.c_void_p(window), 14, ctypes.byref(hidden), 4)
        if hidden.value:  # a Store app asleep in the background, or on another desktop
            return
        try:
            program = psutil.Process(win32process.GetWindowThreadProcessId(window)[1]).name()
        except psutil.Error:
            program = ""
        found.append((window, title, program))
    win32gui.EnumWindows(look, None)
    return found


def _to_front(window: int) -> bool:
    """Windows only lets the program last used do this, and a tap of Alt counts as use."""
    import win32con
    import win32gui

    if win32gui.IsIconic(window):
        win32gui.ShowWindow(window, win32con.SW_RESTORE)
    for _ in range(3):
        if win32gui.GetForegroundWindow() == window:
            return True
        _send_combo([KEYS["alt"]])
        try:
            win32gui.SetForegroundWindow(window)
        except win32gui.error:
            pass  # refused: once more
        time.sleep(0.1)
    return win32gui.GetForegroundWindow() == window


def match_processes(want: str, running: list[str]) -> list[str]:
    """The process that is exactly the app; only if there is none, ones that start with its name
    ("steam" -> steamwebhelper.exe). Never helpers other programs rely on: "close code" must not
    reach codex.exe (which answers for Jarvis), nor "close edge" every app's web view."""
    names_ = {n for n in running if n and n.lower() not in PROTECTED}
    exact = {n for n in names_ if n.lower().removesuffix(".exe").removeprefix("microsoft.") == want}
    return sorted(exact or {n for n in names_ if len(want) >= 5 and n.lower().startswith(want) and n.lower() not in OWN_APPS})


OWN_APPS = {"photoshop.exe", "notepad++.exe"}  # not Photos, nor Notepad
PROTECTED = {"codex.exe", "msedgewebview2.exe", "explorer.exe", "python.exe", "pythonw.exe"}


def _is_program(path: Path) -> bool:
    """Whether opening it would run it, as far as is known. A path can come from what someone else wrote."""
    from ..files import OPENABLE

    ext = path.suffix.lower().lstrip(".")
    return ext == "app" if path.is_dir() else ext not in OPENABLE


class WindowsPC:
    """The real thing. Every method raises ActionError with a speakable message on failure."""

    def __init__(self, cache_file: Path | None = None, profiles: Profiles | None = None):
        self.cache_file = cache_file
        self.own_chrome = None  # Jarvis's own Chrome, which "close Chrome" doesn't mean; set by Brain
        self.own_window: Path | None = None  # the folder of the browser his own window is in, which "close Edge" doesn't mean either
        self.profiles = profiles or Profiles()  # the user's own browser profiles
        self._sound = None  # Windows' sound settings, once muting needs them
        self._apps: list[dict] | None = None
        self._programs: list[dict] = []  # those the Start menu doesn't have (programs.py)
        self._apps_lock = threading.Lock()
        self._awake = None    # what keeps the computer awake, once asked for
        self._leaving: threading.Timer | None = None  # a shutdown or the like about to happen
        self.heard_file = cache_file.with_name(".jarvis_heard_as.json") if cache_file else None
        self._heard_as: dict[str, str] = {}  # misheard names, once the user has said what they meant
        try:
            saved = json.loads(self.heard_file.read_text(encoding="utf-8")) if self.heard_file else {}
            self._heard_as = {str(k): str(v) for k, v in saved.items()} if isinstance(saved, dict) else {}
        except (OSError, ValueError):
            pass
        if IS_WINDOWS:
            self._load_cached_apps()
            threading.Thread(target=self.refresh_apps, daemon=True).start()

    # ---------- the Start menu app list ----------
    def _load_cached_apps(self):
        try:
            if self.cache_file and self.cache_file.exists():
                self._apps = json.loads(self.cache_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self._apps = None

    def refresh_apps(self) -> list[dict]:
        """Every app in the Start menu (desktop and Store apps), via Get-StartApps."""
        if not IS_WINDOWS:
            return []
        with self._apps_lock:
            try:
                out = self._powershell("Get-StartApps | Select-Object Name, AppID | ConvertTo-Json -Compress", 30)
                data = json.loads(out) if out.strip() else []
                if not data:  # it went wrong: there is always something in there
                    raise ValueError("no apps")
                self._apps = my_games.with_games([data] if isinstance(data, dict) else list(data))
                if self.cache_file:
                    self.cache_file.parent.mkdir(parents=True, exist_ok=True)
                    self.cache_file.write_text(json.dumps(self._apps), encoding="utf-8")
            except (OSError, ValueError, ActionError, subprocess.SubprocessError):
                self._apps = self._apps or []
            try:
                self._programs = programs.known()
            except Exception as e:  # the apps matter more
                print(f"[programs] couldn't look for programs: {e.__class__.__name__}: {e}")
            return self._apps

    def apps(self) -> list[dict]:
        return self._apps if self._apps is not None else self.refresh_apps()

    def _listed(self) -> list[dict]:
        return self.apps() if IS_WINDOWS else []

    def _powershell(self, script: str, timeout: float = 15) -> str:
        script = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + script
        try:
            proc = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                                  capture_output=True, text=True, encoding="utf-8", errors="replace",
                                  timeout=timeout, creationflags=NO_WINDOW)
        except subprocess.TimeoutExpired as e:  # it asks a window something, and that window hangs
            raise ActionError("The app I need for that isn't answering, so I stopped waiting. It may be busy or stuck: try again in a minute, or close it and open it again.") from e
        return proc.stdout

    def _need_windows(self):
        if not IS_WINDOWS:
            raise ActionError("I can only do that on Windows.")

    def _start(self, target: str, folder: str = ""):
        """folder: the one it is to work in, for a program that looks for its own files there."""
        self._need_windows()
        try:
            os.startfile(target, **({"cwd": folder} if folder else {}))  # type: ignore[attr-defined]
        except OSError as e:
            raise ActionError(f"Windows wouldn't open that. {failures.caught(e)}") from e

    # ---------- opening things ----------
    def closest(self, what: str, an_app: bool = False) -> str | None:
        """An app or site that sounds like a name nothing is called, or None. an_app: they've said it is an app, so one that is less like it will do."""
        near = names.closest(what, self._listed())
        if not near and an_app:
            near = names.closest(what, [*self._listed(), *self._programs], 0.6, sites=False)
        return near if near and self.resolve(near) else None

    def look_for(self, what: str) -> tuple[str, str] | None:
        """(name, target) of a program by that name that Windows has written down nowhere, from the folders on this computer. It takes a few seconds."""
        path = programs.search(what)
        return (programs.called(path), programs.PROGRAM + path) if path else None

    def start_program(self, target: str):
        """Start one that look_for() found, once the user has said yes to it."""
        path = programs.at(target)
        if not path:
            raise ActionError("It isn't there any more.")
        self._start(path, os.path.dirname(path))

    def learn(self, heard: str, meant: str):
        """The user said `heard` was `meant`: open it straight away next time."""
        self._heard_as[names._norm(heard)] = meant
        if self.heard_file:
            try:
                self.heard_file.parent.mkdir(parents=True, exist_ok=True)
                self.heard_file.write_text(json.dumps(self._heard_as, indent=1), encoding="utf-8")
            except OSError:
                pass  # still remembered until he's closed

    def resolve(self, what: str) -> tuple[str, str, str] | None:
        found = self._resolve(what)
        meant = None if found else self._heard_as.get(names._norm(what))
        if meant and meant.startswith(programs.PROGRAM):  # one they've said yes to (see look_for). Only from there: never a path that someone asks for
            path = programs.at(meant)
            return ("app", programs.called(path) or what, meant) if path else None
        return self._resolve(meant) if meant else found

    def _resolve(self, what: str) -> tuple[str, str, str] | None:
        """(kind, display name, target) for "spotify", "downloads", "wifi settings", "youtube"..."""
        what = what.strip()
        if not what:
            return None
        if (mine := self.profiles.match(what)):
            return "profile", what.removeprefix("my ").removeprefix("the "), " ".join((mine[0].name, mine[1])).strip()
        if self.profiles.unset(what):  # one the user hasn't said is theirs yet
            return "which profile", what, ""
        if (s := names.find_setting(what)):
            return "setting", what, s
        if (f := names.find_folder(what)):
            return "folder", f"your {what.removeprefix('my ').removeprefix('the ')} folder", f
        if (v := names.find_vault(what)):
            return "vault", f"your {v[0]} vault", v[1]
        site_said = re.search(r"\b(website|site|dot com)\b|\.\w{2,}", what.lower())
        if site_said and (u := names.find_website(what)):
            return "website", what, u
        if (a := self._app(what)):
            return "app", a["Name"], a["AppID"]
        alias = names.APP_ALIASES.get(names._norm(what))
        if alias and alias in names.BUILTIN:
            return "builtin", alias, names.BUILTIN[alias]
        if (u := names.find_website(what)):
            return "website", what, u
        what = os.path.expandvars(what)
        if re.match(r"[\\/]{2}", what):  # on another computer: only looking there would send it the user's Windows sign-in
            return None
        p = Path(what).expanduser()
        if len(what) > 2 and (p.is_absolute() and p.exists()):
            return "path", p.name or str(p), str(p)
        return None

    def _app(self, what: str) -> dict | None:
        apps = self._listed()
        a = names.find_app(what, apps)
        if a and names._norm(a["Name"]) == names._norm(names.APP_ALIASES.get(names._norm(what), what)):
            return a
        if (game := my_games.find(what, apps)):  # "GTA 5" and "Witcher 3" are nearly nobody's full names
            return game
        a = my_games.nearly(what, apps) if a and my_games.is_game(a["AppID"]) else a  # never another part of a series
        if a and names._norm(what) in names._norm(a["Name"]):
            return a
        return programs.find(what, self._programs) or a  # one called just that, before one that is only spelt like it

    def game(self, what: str) -> dict | None:
        """The installed game that is meant, as {"Name", "AppID"}. Only for when a game is meant for certain."""
        return my_games.find(what, self._listed()) or my_games.nearly(what, self._listed())

    def game_asked(self, text: str) -> str | None:
        """The game's name in "open Elden Ring", if it's one that is here."""
        return my_games.asked(text, self._listed())

    def _found(self, what: str) -> tuple[str, str, str] | None:
        """resolve, looking again if need be: it may have been installed since he started."""
        return self.resolve(what) or (self.refresh_apps() or None) and self.resolve(what)

    def open(self, what: str) -> str:
        found = self._found(what)
        if not found:
            raise ActionError(f"I couldn't find an app, folder or site called {what}.")
        kind, name, target = found
        if kind == "app" and my_games.is_game(target):
            self._start(target)
        elif kind == "app" and target.startswith(programs.PROGRAM):
            self.start_program(target)
        elif kind == "app":
            self._need_windows()
            subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{target}"], creationflags=NO_WINDOW)
        elif kind == "folder":
            self._need_windows()
            subprocess.Popen(["explorer.exe", target], creationflags=NO_WINDOW)
        elif kind == "profile":
            open_in(*self.profiles.match(what))
        elif kind == "which profile":
            raise ActionError("I don't know yet which browser profile is yours. Ask me to open it by itself first.")
        elif kind == "website":
            self._browse(target)
        elif kind == "path" and _is_program(Path(target)):
            raise ActionError(f"I leave starting {name} to you: I only open programs by their name.")
        else:  # setting, builtin, path
            self._start(target)
        return name

    def open_url(self, url: str):
        if not re.match(r"https?://", url):
            url = names.find_website(url) or ("https://" + url.strip())
        self._browse(url)

    def open_profile(self, profile, url: str = ""):
        open_in(profile, url)

    def _browse(self, url: str):
        """Open an address in the browser: in the user's own profile, if it's one of that profile's sites."""
        mine = self.profiles.for_url(url)
        if mine:
            open_in(mine, url)
        else:
            webbrowser.open(url)

    def search_web(self, query: str):
        webbrowser.open("https://www.google.com/search?q=" + quote_plus(query))

    def search_youtube(self, query: str):
        webbrowser.open("https://www.youtube.com/results?search_query=" + quote_plus(query))

    def play_music(self, what: str, hint: bool = False) -> str:
        from .music import play  # it needs this module

        return play(self, what, hint)

    def spotify_volume_now(self) -> int | None:
        from .spotify_volume import current

        return current(self)

    def spotify_volume(self, how: str, amount: int = 0) -> int | None:
        """Spotify's own volume, not the PC's: up or down by `amount` percent, or set to it. Returns where it is now, if known."""
        from .spotify_volume import change

        return change(self, how, amount)

    def spotify(self, what: str, text: str = "", to: str = "") -> str:
        """Like, add, queue, next, shuffle or similar (see dj.py), in the Spotify app. Returns what to say."""
        from .spotify_app import do

        self._need_windows()
        return do(self, what, text, to)

    def spotify_playlists(self) -> list[str]:
        """The user's own playlists, as last read from the app."""
        from .music import _kept
        from .playlists import load

        return load(_kept(self))

    def spotify_playing(self) -> bool:
        from .music import IDLE, _windows

        return IS_WINDOWS and any(title and not IDLE.fullmatch(title) for _, title in _windows())

    def spotify_resume(self):
        """Carry on with whatever Spotify had on, starting the app if need be."""
        from .music import _window

        self._need_windows()
        _window(self)
        self.media("play")

    # ---------- windows and apps ----------
    def switch_to(self, title: str) -> bool:
        self._need_windows()
        if (mine := self.profiles.match(title)):  # window titles don't say whose profile it is
            open_in(*mine)
            return True
        window = pick_window(title, _open_windows())
        return bool(window) and _to_front(window)

    def close_front(self) -> str:
        """Ask the window in front to close, as its X does, so it can still offer to save. Returns its title."""
        self._need_windows()
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32")  # its own copy, so these types don't leak into other callers
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.GetWindowTextW.argtypes = user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        from ..quick_ask import current, keys_back
        keys_back()
        window = user32.GetForegroundWindow()
        req = current.get()
        if not window or req and req.host and window != req.target:
            return ""
        title, kind, owner = ctypes.create_unicode_buffer(300), ctypes.create_unicode_buffer(100), wintypes.DWORD()
        user32.GetWindowTextW(window, title, 300)
        user32.GetClassNameW(window, kind, 100)
        user32.GetWindowThreadProcessId(window, ctypes.byref(owner))
        from .windows import is_display

        if kind.value in ("Progman", "WorkerW", "Shell_TrayWnd") or owner.value == os.getpid() or kind.value.startswith("Chrome_WidgetWin") and is_display(title.value):
            return ""  # the desktop, the taskbar or Jarvis himself
        user32.PostMessageW(window, 0x0010, 0, 0)  # WM_CLOSE
        return "it" if req and req.host else title.value or "it"

    def windows(self) -> list[tuple[int, str, str]]:
        """(window, title, program) of each open window, front to back."""
        return _open_windows() if IS_WINDOWS else []

    def windows_now(self) -> dict:
        """The windows there are and the one in front, to tell later whether an app really opened. Empty if that can't be told."""
        if not IS_WINDOWS:
            return {}
        import win32gui

        return {"all": {w for w, *_ in _open_windows()}, "front": win32gui.GetForegroundWindow()}

    def missing(self, apps: list[str], was: dict, wait: float) -> list[str]:
        """Which of these apps, asked to open since windows_now, there is no sign of `wait` seconds from now. Some run under a name
        nobody would guess, so a new window of any other program counts for one of them."""
        if not was:
            return []
        end = time.monotonic() + wait
        while True:
            there = _open_windows()
            left = [a for a in apps if not self._is_there(a, there)]
            others = [w for w in there if w[0] not in was["all"] and not any(self._is_there(a, [w], running=False) for a in apps)]
            if len(others) >= len(left):
                return []
            if time.monotonic() >= end:
                return left
            time.sleep(0.25)

    def _is_there(self, app: str, windows: list, running: bool = True) -> bool:
        called = {app, re.sub(r"(?i)^microsoft ", "", app)}
        return any(pick_window(c, windows) or (running and self.running(c)) for c in called)

    def came_up(self, app: str, was: dict, wait: float) -> bool:
        """Whether `app`, just opened, is in front within `wait` seconds: by its name, or because something new is."""
        import win32gui

        end = time.monotonic() + wait
        while True:
            front = win32gui.GetForegroundWindow()
            if (front and front not in was["all"]) or self._is_there(app, [w for w in _open_windows() if w[0] == front], running=False):
                return True
            if time.monotonic() >= end:
                return False
            time.sleep(0.2)

    def running(self, name: str) -> list[str]:
        """Process names (e.g. "spotify.exe") that match what the user called the app."""
        import psutil

        want = names._norm(names.APP_ALIASES.get(names._norm(name), name))
        want = EXE_NAMES.get(want, want).replace(" ", "")
        there = [p.info.get("name") or "" for p in psutil.process_iter(["name"])]
        found = match_processes(want, there) or (match_processes("olk", there) if want == "outlook" else [])  # the new Outlook
        if self._shared(found) and not self.own_chrome.others():
            return []  # only Jarvis's own Chrome is running
        return [p for p in found if self._but_his_window(p) != []]

    def _shared(self, procs: list[str]) -> bool:
        """Whether that is the browser Jarvis also has a copy of (own_chrome.py)."""
        return bool(self.own_chrome and self.own_chrome.chrome) and [p.lower() for p in procs] == [Path(self.own_chrome.chrome).name.lower()]

    def _but_his_window(self, image: str, running: list | None = None) -> list | None:
        """The user's own running copies of the browser that Jarvis's window is in (hud/window.py, hud/wallpaper.py). None if his window isn't in that one."""
        if not self.own_window or image.lower() not in ("msedge.exe", "chrome.exe"):
            return None
        from ..own_chrome import _main_processes

        his = {f"--user-data-dir={folder}".lower() for folder in (self.own_window, self.own_window.with_name("wallpaper"))}  # and he as the wallpaper
        running = _main_processes(image) if running is None else running
        theirs = [p for p in running if not his & {a.lower() for a in p.info["cmdline"] or []}]
        return theirs if len(theirs) < len(running) else None

    def close(self, name: str) -> list[str]:
        """Ask the app to close (like clicking X), so it can still offer to save."""
        self._need_windows()
        procs = [p for p in self.running(name) if p.lower() not in {"explorer.exe", "python.exe", "pythonw.exe"}]
        if not procs:
            raise ActionError(f"{name} doesn't seem to be running.")
        if self._shared(procs):  # leave Jarvis's own alone
            for p in self._but_his_window(procs[0], self.own_chrome.others()) or self.own_chrome.others():
                subprocess.run(["taskkill", "/PID", str(p.pid)], capture_output=True, creationflags=NO_WINDOW)
            return procs
        for p in procs:
            theirs = self._but_his_window(p)
            if theirs is None:
                subprocess.run(["taskkill", "/IM", p], capture_output=True, creationflags=NO_WINDOW)
            for one in theirs or ():
                subprocess.run(["taskkill", "/PID", str(one.pid)], capture_output=True, creationflags=NO_WINDOW)
        return procs

    # ---------- keyboard ----------
    def type_text(self, text: str):
        self._need_windows()
        _send_unicode(text)

    def press(self, combo: str):
        self._need_windows()
        _send_combo(parse_keys(combo))

    def tap(self, key: str, times: int = 1):
        self._need_windows()
        for _ in range(max(1, times)):
            _send_combo([KEYS[key]])
            time.sleep(0.02)

    # ---------- system ----------
    def volume(self, how: str, amount: int = 0):
        """up/down by `amount` percent (Windows steps by 2), mute/unmute, or set to `amount`."""
        steps = max(1, round((amount or 10) / 2))
        if how == "up":
            self.tap("volume_up", steps)
        elif how == "down":
            self.tap("volume_down", steps)
        elif how in ("mute", "unmute"):
            try:
                self.set_mute(how == "mute")
            except ActionError:
                self.tap("volume_mute")  # only switches back and forth, but better than nothing
        elif how == "set":
            self.tap("volume_down", 50)
            self.tap("volume_up", max(0, min(100, amount)) // 2)
        else:
            raise ActionError(f"I can't turn the volume {how}.")

    def set_mute(self, silent: bool):
        from .sound import WindowsSound

        if self._sound is None:
            self._sound = WindowsSound()
        self._sound.mute(silent)

    def volume_now(self) -> tuple[int, bool] | None:
        """How loud the PC is, in percent, and whether it is muted. None if Windows won't say."""
        from .sound import WindowsSound

        if not IS_WINDOWS:
            return None
        if self._sound is None:
            self._sound = WindowsSound()
        try:
            return self._sound.level()
        except ActionError:
            return None

    def front_title(self) -> str:
        """The title of the window in front, or ""."""
        if not IS_WINDOWS:
            return ""
        import ctypes

        user32, title = ctypes.WinDLL("user32"), ctypes.create_unicode_buffer(300)
        user32.GetForegroundWindow.restype = ctypes.c_void_p
        user32.GetWindowTextW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
        user32.GetWindowTextW(user32.GetForegroundWindow(), title, 300)
        return title.value

    def media(self, what: str):
        key = {"play": "media_play_pause", "pause": "media_play_pause", "play_pause": "media_play_pause",
               "next": "media_next", "previous": "media_previous"}.get(what)
        if not key:
            raise ActionError(f"I can't do {what} on the music.")
        if what in ("play", "pause"):  # one key does both, so "pause" with nothing playing would start the music
            from ..nowplaying import now_playing

            track = now_playing()
            if track and track.playing == (what == "play"):
                return
        self.tap(key)

    def screenshot(self) -> str:
        self.press("win+printscreen")  # Windows saves it to Pictures\Screenshots
        return "your Pictures, Screenshots folder"

    def show_desktop(self):
        self.press("win+d")

    def lock(self):
        self._need_windows()
        import ctypes

        ctypes.windll.user32.LockWorkStation()

    def locked(self) -> bool:
        """Whether the computer's own lock screen is up. On Windows a picture of the screen can't be taken then, which says so."""
        return False

    def keep_awake(self, what: str, minutes: int = 0, vorssaint: bool = False) -> str:
        """on, off or status. Returns what to say."""
        if self._awake is None:
            self._awake = self._awake_with()
        return self._awake.act(what, minutes, vorssaint)

    def _awake_with(self):
        from ..keep_awake import KeepAwake

        return KeepAwake()

    def ask_for_control(self) -> str:
        """Have the system ask the user for what he needs to work the screen. What to say if anything is missing, else ""."""
        return ""

    def power(self, what: str, after: float = 10):
        """Shut down, restart, sleep, hibernate or sign out, `after` seconds from now unless cancel_power() comes first.

        The wait is ours: given one, Windows' own shutdown command forces programs closed and unsaved work is lost.
        Told to go at once, it shows what isn't saved and waits for the user."""
        self._need_windows()
        cmd = {"shutdown": ["shutdown", "/s", "/t", "0"], "restart": ["shutdown", "/r", "/t", "0"], "sleep": [],
               "hibernate": ["shutdown", "/h"], "sign out": ["shutdown", "/l"]}.get(what)
        if cmd is None:
            raise ActionError(f"I don't know how to {what} the PC.")
        if what in ("sleep", "hibernate") and not self._can_rest(what):
            raise ActionError(f"Windows says this PC can't {what}.")
        self.cancel_power()
        self._leaving = threading.Timer(after, lambda: subprocess.Popen(cmd, creationflags=NO_WINDOW) if cmd else self._sleep_now())
        self._leaving.start()

    def cancel_power(self) -> bool:
        """Call off what power() is about to do. False if there is nothing to call off."""
        leaving, self._leaving = self._leaving, None
        if leaving is None or not leaving.is_alive():
            return False
        leaving.cancel()
        return True

    def _can_rest(self, what: str) -> bool:
        import ctypes

        power = ctypes.windll.powrprof
        if what == "hibernate":
            return bool(power.IsPwrHibernateAllowed() & 0xFF)
        return True  # IsPwrSuspendAllowed says no on newer PCs that do sleep

    def _sleep_now(self):
        import ctypes

        if not ctypes.windll.powrprof.SetSuspendState(False, False, False):
            print("(Windows wouldn't put the PC to sleep)")

    def recycle_bin(self) -> tuple[int, int]:
        """How many things are in it, on all drives, and their size in bytes."""
        self._need_windows()
        import ctypes

        class Info(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_ulong), ("i64Size", ctypes.c_longlong), ("i64NumItems", ctypes.c_longlong)]
        info = Info(ctypes.sizeof(Info))
        if ctypes.windll.shell32.SHQueryRecycleBinW(None, ctypes.byref(info)):
            raise ActionError("Windows wouldn't tell me what's in the recycle bin.")
        return info.i64NumItems, info.i64Size

    def empty_recycle_bin(self):
        """For good. No windows and no sound; the user has said yes by now."""
        self._need_windows()
        import ctypes

        if ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, 7):
            raise ActionError("Windows wouldn't empty the recycle bin.")


# ---------- SendInput (no extra packages needed) ----------
def _send(inputs):
    import ctypes

    from ..quick_ask import keys_back
    keys_back()
    arr = (_INPUT * len(inputs))(*inputs)
    own_hand.moved()
    ctypes.windll.user32.SendInput(len(inputs), arr, ctypes.sizeof(_INPUT))


def _key(vk=0, scan=0, flags=0):
    i = _INPUT()
    i.type = 1  # INPUT_KEYBOARD
    i.u.ki = _KEYBDINPUT(vk, scan, flags, 0, 0)
    return i


def _send_combo(codes: list[int]):
    down = [_key(vk=c, flags=1 if c in EXTENDED else 0) for c in codes]
    up = [_key(vk=c, flags=(1 if c in EXTENDED else 0) | 2) for c in reversed(codes)]
    _send(down + up)


def _send_unicode(text: str):
    text = text.replace("\r\n", "\n")
    for ch in text:
        if ch == "\n":
            _send_combo([KEYS["enter"]])
            continue
        units = ch.encode("utf-16-le")
        for k in range(0, len(units), 2):
            code = int.from_bytes(units[k:k + 2], "little")
            _send([_key(scan=code, flags=4), _key(scan=code, flags=4 | 2)])  # KEYEVENTF_UNICODE
        time.sleep(0.004)


if IS_WINDOWS:
    import ctypes
    from ctypes import wintypes

    class _KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", wintypes.WPARAM)]

    class _MOUSEINPUT(ctypes.Structure):  # only here so the union has the right size
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                    ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", wintypes.WPARAM)]

    class _UNION(ctypes.Union):
        _fields_ = [("ki", _KEYBDINPUT), ("mi", _MOUSEINPUT)]

    class _INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", _UNION)]
