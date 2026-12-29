"""Jarvis's own window, as an app: it opens filling the screen, with his icon, and he can leave full screen again by voice or by key.

On Windows it is Edge's or Chrome's app window (nothing but the page in it), in a browser of its own, apart from the one the user has open:
only then can he tell it to fill the screen without pressing keys in it, and give it his own icon and place in the taskbar (app_windows.py).
On a Mac it is a small app of his own (mac/app/Jarvis.swift, built by app_icon.py), or the same kind of browser window where that isn't there.

He never comes up over a game, a film or a presentation: his window opens when that is over, minimised, and fills the screen when the user
next looks at it. Nor does he do it by himself at any other time than when he opens: once left, full screen is left until it is asked for
or he is started again.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import subprocess
import tempfile
import sys
import threading
import time
from pathlib import Path

from ..mac import IS_MAC

START_SECONDS = 25
LOOK_EVERY = 2.0   # seconds between looks at whether a game is over
FLAGS = ("--window-size=1600,900", "--autoplay-policy=no-user-gesture-required", "--no-first-run", "--no-default-browser-check", "--disable-sync",
         "--disable-extensions", "--disable-background-mode", "--disable-features=msEdgeSidebarV2", "--remote-debugging-port=0")

_SELF = r"(?:yourself|(?:the |your |my )?(?:hud|display|interface|jarvis(?: window)?)|your (?:own )?window)"
_FULL = r"(?:the )?full[ -]?screen(?: mode)?"
_FILL = rf"(?:(?:go|be|run|open|appear|get|stay) (?:in(?:to)? )?{_FULL}|full[ -]?screen {_SELF}|(?:make|put|turn|show|set|switch) {_SELF} (?:in(?:to)? |to )?{_FULL}|" \
        rf"maximi[sz]e {_SELF}|fill (?:the|my) (?:whole )?screen(?: with yourself)?)"
_LEAVE = r"(?:exit|leave|stop|quit|end|close|come out of|get out of|go out of|turn off|switch off|no more)"
FILL = re.compile(rf"(?:{_FILL})(?: again)?")
LEAVE = re.compile(rf"{_LEAVE} (?:being )?{_FULL}")
OWN_LEAVE = re.compile(rf"(?:take|bring|get) {_SELF} out of {_FULL}|(?:stop|quit) (?:being|running|filling) (?:in )?(?:{_FULL}|(?:the|my) (?:whole )?screen)|(?:don't|do not) (?:be|go|run) (?:in )?{_FULL}|"
                       rf"(?:go|be|put yourself|go back|get|get back|run) (?:back )?(?:in(?:to)?|to|to being) (?:a |your )?(?:normal |ordinary |small |smaller )?window(?:ed)?(?: mode)?|{_LEAVE} {_FULL} (?:on|for|with) {_SELF}")
OWN_FILL = re.compile(rf"(?:be|run|open|appear|stay) (?:in )?{_FULL}(?: again)?|.*\b{_SELF}\b.*|fill .*")  # said of nothing but himself


class AppWindow:
    """browsers: gives the browsers to try, best first. covered: whether a game or a film has the screen."""

    def __init__(self, bus, folder: Path, *, fullscreen: bool = True, browsers=lambda: [], covered=None, app=None, open_=subprocess.Popen):
        self.bus, self.folder, self.fullscreen, self.browsers = bus, Path(folder), fullscreen, browsers
        self.covered = covered or _covered
        self.app = app or _mac_app  # his own app on a Mac, or None
        self.url = ""
        self.app_key = secrets.token_hex(32)
        self._once = set()  # addresses for the Windows quick box, each good for one opening
        self.full = self.away = self.front = False  # as his page or his app last said
        self.by_app = False   # it is his own app that has it
        self._told_at = 0.0
        self._waiting = False  # for a game to be over, to open
        self.due = False      # it is to fill the screen as soon as the user looks at it
        self._open, self._work = open_, threading.Lock()

    # ---------- opening ----------
    def open(self, url: str) -> bool:
        """Open it, or bring it back up. False if there is nothing here to open it with. The rest is done meanwhile: it takes a moment."""
        self.url, covered = url, self.covered()
        app = self.app()
        if app:
            self.due = self.fullscreen and covered
            self.tell_app(fill=True, quiet=covered)
            return subprocess.run(["open", *(("-g",) if covered else ()), "-a", str(app)], capture_output=True).returncode == 0
        if not self.browsers():
            return False
        if self._page() is not None:  # open already
            threading.Thread(target=self._again, args=(covered,), name="own window", daemon=True).start()
            return True
        if covered:  # a browser always takes the keyboard as it opens, which can throw the user out of a game
            if not self._waiting:
                self._waiting = True
                threading.Thread(target=self._later, name="own window", daemon=True).start()
            return True
        return self._start()

    def quick_page(self, url: str) -> str:
        """For the quick box on Windows: a WebView2 opens an address and can't add a header, so its first request brings this instead of the key."""
        self._once.add(once := secrets.token_hex(32))
        return f"{url}quick/index.html?once={once}"

    def came_with(self, once: str) -> bool:
        """Whether that address was given out and not used yet. It isn't good for a second time."""
        try:
            self._once.remove(once)
        except KeyError:
            return False
        return True

    def raise_app(self):
        return bool((app := self.app()) and subprocess.run(["open", "-a", str(app)], capture_output=True).returncode == 0)

    def quiet(self):
        """Leave his window entirely out of sight. Never fall back to a browser for a menu."""
        if app := self.app():
            self.tell_app(quiet=True)
            return subprocess.run(["open", "-g", "-a", str(app)], capture_output=True).returncode == 0
        return False

    def _start(self, quietly: bool = False) -> bool:
        for exe in self.browsers():
            try:
                self.folder.mkdir(parents=True, exist_ok=True)
                (self.folder / "DevToolsActivePort").unlink(missing_ok=True)
                before = _in_front() if quietly else None
                self._open([str(exe), f"--app={self.url}", f"--user-data-dir={self.folder}", *FLAGS], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                threading.Thread(target=self._opened, args=(quietly, before), name="own window", daemon=True).start()
                return True
            except OSError as e:
                print(f"[window] {e.__class__.__name__}: {e}")
        return False

    def tell_app(self, **what):
        """What his Mac app should do when it is next opened. It reads this file, as it may not be running yet."""
        file = self.folder.parent / "app_window.json"
        file.parent.mkdir(parents=True, exist_ok=True)
        # Only this login may read the key. Replace even an old, world-readable file atomically.
        with tempfile.NamedTemporaryFile(dir=file.parent, mode="w", encoding="utf-8", delete=False) as out:
            json.dump({"url": self.url, "at": time.time(), "fullscreen": self.fullscreen, "app_key": self.app_key, **what}, out)
        os.replace(out.name, file)

    def _later(self):
        """Open it once what has the screen is over. Not in the way even then: the user is on to something else."""
        while self.covered():
            time.sleep(LOOK_EVERY)
        self._waiting = False
        if self._page() is None:
            self._start(quietly=True)

    def _opened(self, quietly: bool, before=None):
        if quietly:
            self._tuck_away(before)
        until = time.monotonic() + START_SECONDS
        while self._page() is None:
            if time.monotonic() > until:
                print("[window] my window is slow to open, so I've left it as it is")
                return
            time.sleep(0.1)
        try:
            self._brand()
        except Exception as e:  # only his icon
            print(f"[window] my icon isn't on my window: {e.__class__.__name__}: {e}")
        if self.fullscreen and not quietly:
            self.fill(True)
        self.due = self.fullscreen and quietly
        self._tell()

    def _tuck_away(self, before):
        """Minimise it the moment it is there, and give the keyboard back to the window that had it."""
        if sys.platform != "win32":
            return
        from . import app_windows

        until = time.monotonic() + START_SECONDS
        while not (window := app_windows.find(self.folder)) and time.monotonic() < until:
            time.sleep(0.02)
        if window:
            app_windows.tuck_away(window, before)

    def _again(self, covered: bool):
        if not covered:
            self.move("front")
            if self.fullscreen:
                self.fill(True)
        self._tell()

    def _brand(self):
        if sys.platform != "win32":
            return
        from . import app_windows

        until = time.monotonic() + 5
        while not (window := app_windows.find(self.folder)) and time.monotonic() < until:
            time.sleep(0.1)
        if window:
            app_windows.brand(window)

    def take_over(self) -> bool:
        """His window is open from before he had one of this kind, in the user's own browser. Close that one if the user is looking at it,
        so that he can open his own in its place. False if there is no need, or now isn't the time."""
        if self.mine() or not (self.app() or self.browsers()) or self.covered():
            return False
        try:
            if sys.platform == "win32":
                from . import app_windows

                return app_windows.close_old()
            if IS_MAC:
                from ..mac.screen import close_old

                return close_old()
        except Exception as e:
            print(f"[window] {e.__class__.__name__}: {e}")
        return False

    # ---------- what it is told, and tells ----------
    def told(self, sent: dict) -> bool:
        """From his page ("full"; "seen": it has come into sight), or his Mac app (all of them, with "app")."""
        do = sent.get("do")
        if do is not None:
            return bool({"full": lambda: self.fill(True), "leave": lambda: self.fill(False), "minimise": lambda: self.move("minimise")}.get(do, bool)())
        at = sent.get("at")
        if isinstance(at, (int, float)):
            if at < self._told_at:  # sent before what is known already: two on their way at once can change places
                return True
            self._told_at = at
        for key in ("full", "away", "front"):
            if isinstance(sent.get(key), bool):
                setattr(self, key, sent[key])
        if isinstance(sent.get("app"), bool):
            self.by_app = sent["app"]
        if self.due and (sent.get("seen") is True or sent.get("front") is True) and not self.covered():
            self.due = False
            threading.Thread(target=self.fill, args=(True,), name="own window", daemon=True).start()
        self._tell()
        return True

    def _tell(self):
        self.bus.publish("window", **self.info())

    def info(self) -> dict:
        return {"can": self.mine(), "full": self.full}

    def mine(self) -> bool:
        """Whether his window is one he can tell what to do."""
        return self.by_app or self._page() is not None

    # ---------- moving it ----------
    def fill(self, on: bool) -> bool:
        """Fill the screen, or leave that. It doesn't take the keyboard. False if it can't be done."""
        self.due = False
        if self.by_app:
            self.bus.publish("window", do="full" if on else "leave", **self.info())
            return True
        try:
            with self._work, _Browser(self.folder) as b:
                window = b.window(self.url)
                state = window["bounds"].get("windowState")
                if (state == "fullscreen") != on:
                    if on and state != "normal":  # it only goes there from an ordinary window
                        b.ask("Browser.setWindowBounds", windowId=window["windowId"], bounds={"windowState": "normal"})
                    b.ask("Browser.setWindowBounds", windowId=window["windowId"], bounds={"windowState": "fullscreen" if on else "normal"})
            self.full = on
            self._tell()
            return True
        except (_Gone, OSError, ValueError, KeyError) as e:
            print(f"[window] {e.__class__.__name__}: {e}")
            return False

    def unfill(self) -> bool:
        """Leave full screen, so that the window can be put somewhere. False if it wasn't filling it."""
        if not self.full or not self.fill(False):
            return False
        time.sleep(0.4)
        return True

    def move(self, what: str) -> bool:
        """Stage.window: minimise, restore, front, maximise."""
        from .stage import hud_window

        if what == "maximise" and self.mine():
            if not self.fill(True):
                return False
            self.move("front")
            return True
        if self.by_app:
            if what == "minimise":
                self.bus.publish("window", do="minimise", **self.info())
                return True
            app = self.app()
            if app:
                self.tell_app()
                return self.raise_app()
        elif what in ("front", "restore") and self.url and self.app() and not self.mine():  # his app has been closed
            return self.open(self.url)
        return hud_window(what)

    def in_front(self) -> bool:
        """Whether his is the window the user is in."""
        try:
            if self.by_app:
                return self.front
            if sys.platform == "win32":
                from . import app_windows

                return app_windows.in_front(self.folder)
            if IS_MAC:
                from ..actions.windows import is_display
                from ..mac import native

                return is_display(next((w["title"] for w in native.on_screen()), "")) and self.mine()
        except Exception as e:
            print(f"[window] {e.__class__.__name__}: {e}")
        return False

    # ---------- asked for ----------
    def command(self, t: str) -> str | None:
        """ "Go full screen", "leave full screen". None if it is about something else: with another window in front, that is the one meant."""
        leave = bool(LEAVE.fullmatch(t) or OWN_LEAVE.fullmatch(t))
        fill = not leave and (FILL.fullmatch(t) or re.fullmatch(r"full[ -]?screen", t))
        if not (leave or fill) or not self.mine():
            return None
        if not (OWN_LEAVE if leave else OWN_FILL).fullmatch(t) and not self.in_front():
            return None
        if leave:
            self.due = False
            return ("Back in a window." if self.fill(False) else None) if self.full else "I'm in a window already."
        return self.show_full()

    def show_full(self) -> str | None:
        if self.covered() and not self.in_front():
            self.due = True
            return "Not over what's on now. I'll fill the screen when you next look at me."
        return "Full screen. Press Escape, or say leave full screen." if self.move("maximise") else None

    def _page(self) -> dict | None:
        """His page in the browser of his own, if that is running."""
        if not self.url or not (self.folder / "DevToolsActivePort").exists():
            return None
        try:
            with _Browser(self.folder) as b:
                return b.page(self.url)
        except (_Gone, OSError, ValueError, KeyError):
            return None


class _Gone(Exception):
    """The browser of his own isn't running, or didn't do it."""


class _Browser:
    """A word with the browser of his own, through the port it keeps for that. Only this computer can reach it."""

    def __init__(self, folder: Path):
        self.folder, self.n = folder, 0

    def __enter__(self):
        import websocket

        self.wrong = websocket.WebSocketException
        try:
            port, path = (self.folder / "DevToolsActivePort").read_text(encoding="utf-8").split()[:2]
            self.socket = websocket.create_connection(f"ws://127.0.0.1:{int(port)}{path}", timeout=3, suppress_origin=True, http_no_proxy=["127.0.0.1"])
        except self.wrong as e:
            raise _Gone(str(e)) from e
        return self

    def __exit__(self, *_):
        self.socket.close()

    def ask(self, method: str, **params) -> dict:
        self.n += 1
        try:
            self.socket.send(json.dumps({"id": self.n, "method": method, "params": params}))
            while True:
                got = json.loads(self.socket.recv() or "{}")
                if got.get("id") == self.n:
                    break
        except self.wrong as e:
            raise _Gone(str(e)) from e
        if "error" in got:
            raise _Gone(f"{method}: {got['error'].get('message')}")
        return got["result"]

    def page(self, url: str) -> dict | None:
        return next((p for p in self.ask("Target.getTargets")["targetInfos"] if p["type"] == "page" and p["url"].startswith(url)), None)

    def window(self, url: str) -> dict:
        page = self.page(url)
        if not page:
            raise _Gone("my window is closed")
        return self.ask("Browser.getWindowForTarget", targetId=page["targetId"])


def _covered() -> bool:
    """Whether something that isn't to be disturbed has the screen."""
    from .floating import something_fills_the_screen

    try:
        return sys.platform in ("win32", "darwin") and something_fills_the_screen() and not _his_own_in_front()
    except Exception as e:
        print(f"[window] {e.__class__.__name__}: {e}")
        return False


def _his_own_in_front() -> bool:
    if sys.platform == "win32":
        from ..actions.windows import is_display
        from ..games import _front_window

        front = _front_window()
        return bool(front and re.search(r"(?:msedge|chrome|brave)\.exe$", front[0], re.I) and is_display(front[1]))
    from ..actions.windows import is_display
    from ..mac import native

    return any(w["app"] == "Jarvis" or is_display(w["title"]) for w in native.on_screen()[:1])


def _in_front():
    if sys.platform != "win32":
        return None
    from . import app_windows

    return app_windows.front()


def _mac_app() -> Path | None:
    if not IS_MAC or os.environ.get("JARVIS_CHECK_SAYS"):
        return None
    from ..app_icon import mac_app

    return mac_app()
