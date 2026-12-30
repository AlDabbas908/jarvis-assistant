"""Jarvis as the desktop's live wallpaper: "be my wallpaper".

He is the same page as on his display (?wallpaper=1, see static/wallpaper.js), with everything but himself and what is next left out, in a
browser window hung behind the desktop icons (wall_windows.py). It is a browser of its own, apart from the one the user has open, so
neither can hold the other up. The user's own wallpaper isn't changed: it is there again when he leaves, or if anything goes wrong.

On a Mac Jarvis.app owns the windows instead. The top bar stream carries their settings and what to draw (mac/wallpaper.py).
He stops drawing in a game, on a lock screen and when windows cover the desktop.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from ..request_words import after_preface
from .. import file_io

WHERE = ("main", "other", "all")
LOOK_EVERY = 0.4   # seconds between looks at whether he can be seen
MOST_STARTS = 3    # tries at opening the browser, before he leaves it
START_SECONDS = 20
JOIN_SECONDS = 45  # his page has reached him by then, or it is opened afresh
UNUSED = ("song", "match", "lyrics", "week", "wake", "fireworks", "missed", "rewind", "subtitles", "room", "alert", "leaving", "hands", "watching", "lesson", "between", "partial", "doing", "route", "recalled", "error", "window", "helpers", "recording", "caption", "easy", "settings")  # events his wallpaper has no use for
FLAGS = ("--window-position=-32000,-32000", "--window-size=1280,720",  # out of sight until it is hung up
         "--no-first-run", "--no-default-browser-check", "--disable-sync", "--disable-extensions", "--disable-background-mode",
         # Windows' own idea of which windows are covered is wrong for one behind the icons, so he looks for himself
         "--disable-features=CalculateNativeWinOcclusion,msEdgeSidebarV2", "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding", "--mute-audio")

_ME = r"(?:(?:can|could|would|will) you )?(?:(?:i want|i'd like|can i have) you (?:to |as )|let's have you as )?"
_WALL = r"(?:(?:live|desktop|animated|moving|computer|pc) )*(?:wallpaper|(?:desktop |screen )?background)"
_MY = r"(?:(?:my|the|a|your) )?"
_WHERE = (r"(?: (?:on|across|for) (?:(?P<all>(?:both|all|every|each)(?: of)?(?: (?:my|the))?)|(?:my |the )?(?P<other>other|second|2nd|left|right|side)|(?:my |the )?(?P<main>main|first|this))"
          r" (?:screens?|monitors?|displays?))?")
ON = re.compile(rf"{_ME}(?:(?:be|become|turn (?:yourself )?into|(?:act|run|work) as|go back to being|switch to being|(?:make|set|use) yourself(?: as| to)?|(?:put|show) yourself(?: up)? (?:on|as|in)|live (?:on|in)|go (?:on|in))? ?"
                rf"{_MY}{_WALL}|(?:put yourself|live|go and live) (?:on|behind) {_MY}(?:desktop|desktop icons)|(?:turn|switch) on {_MY}{_WALL}|(?:turn|switch) {_MY}{_WALL} on|{_MY}{_WALL} on){_WHERE}")
_ASKS = re.compile(r"\b(?:be|become|turn|act|run|work|being|yourself|live|go|switch|on|you)\b")  # "my wallpaper" on its own asks for nothing
OFF = re.compile(rf"(?:(?:stop|quit) being|don't be|do not be|you're not|(?:get|come|go) (?:off|away from)|leave|(?:take|remove) yourself (?:off|from)|(?:turn|switch) off|no longer be) (?:of )?{_MY}{_WALL}"
                 rf"|(?:turn|switch) {_MY}{_WALL} off|{_MY}{_WALL} off|(?:take yourself|get) off {_MY}desktop"
                 rf"|(?P<own>(?:(?:give me|put|bring|i want|can i have) (?:back )?{_MY}(?:(?:old|normal|usual|own|real|other|last) )?{_WALL} back"
                 rf"|(?:give me|put|bring|i want|can i have)(?: back)? {_MY}(?:old|normal|usual|own|real) {_WALL}|bring back {_MY}{_WALL}))")


class Wallpaper:
    """windows: wall_windows, or a stand-in. browsers: gives the browsers to try, best first."""

    def __init__(self, bus, folder: Path, url=lambda: "", *, on: bool = False, where: str = "main", show_next: bool = True, browsers=lambda: [], windows=None, open_=subprocess.Popen,
                 mac=None, on_battery: bool = False):
        self.bus, self.folder, self.url, self.browsers = bus, Path(folder), url, browsers
        self.on, self.where = on, where if where in WHERE else WHERE[0]
        self.show_next = show_next
        self.windows, self._open = windows, open_
        self.mac, self.on_battery = mac, on_battery  # his AppWindow, or None
        self._battery_choice = None  # a config default can still change until he is asked
        self.available = bool(mac.app()) if mac else windows is not None or sys.platform == "win32"
        self.game = lambda: False
        self.lock = None  # a LockScreen (lock.py)
        self.trouble = ""
        self._up: dict[int, int] = {}  # screen -> his window there
        self._drawing: dict[int, bool] = {}
        self._quiet: dict[int, set] = {}
        self._waiting: dict[int, float] = {}  # screens whose page hasn't been heard from, and since when
        self._starts, self._proc = 0, None
        self._news, self._work, self._closed = threading.Event(), threading.RLock(), False
        self._file = self.folder.parent / ".jarvis_wallpaper.json"
        try:
            kept = json.loads(self._file.read_text(encoding="utf-8"))
            self.on, self.where = bool(kept["on"]), kept["where"] if kept["where"] in WHERE else self.where
            if mac and isinstance(kept.get("battery"), bool):
                self._battery_choice = self.on_battery = kept["battery"]
        except (OSError, ValueError, KeyError, TypeError):
            pass
        bus.taps.append(self._heard)

    # ---------- asked for ----------
    def command(self, t: str) -> str | None:
        """ "Be my wallpaper", "stop being my wallpaper". t: normalised. None if it is about something else."""
        t = after_preface(t)
        if self.mac and t == "be my wallpaper on battery":
            return self.turn(True, battery=True)
        if self.mac and t == "pause my wallpaper on battery":
            self._battery_choice = self.on_battery = False
            self._save()
            return "I'll pause the wallpaper on battery."
        m = OFF.fullmatch(t)
        if m:
            was = self.on
            if m["own"] and not was:
                return None
            self.turn(False)
            return "Your own wallpaper's back." if was else "I'm not on your desktop."
        m = ON.fullmatch(t)
        if not m or not _ASKS.search(t):
            return None
        return self.turn(True, "all" if m["all"] else "other" if m["other"] else "main" if m["main"] else "")

    def turn(self, on: bool, where: str = "", *, battery: bool = False) -> str:
        if on and not self.available:
            if self.mac:
                return "I need Jarvis.app built with Apple's command line tools to be your wallpaper."
            return "I can only be the wallpaper on Windows or in Jarvis.app on a Mac."
        if on and self.mac and not self.mac.by_app:
            try:
                if not self.mac.quiet():
                    return "I couldn't open Jarvis.app for the wallpaper."
            except OSError:
                return "I couldn't open Jarvis.app for the wallpaper."
        if on and not self.mac and not self.browsers():
            return "I need Edge or Chrome to be your wallpaper, and I can't find either."
        there, moved = self.on and not self.trouble, where and where != self.where
        self.on, self.where = on, where or self.where
        self._starts, self.trouble = 0, ""
        if battery:
            self._battery_choice = self.on_battery = True
        self._save()
        self._news.set()
        if battery:
            return "I'll be your wallpaper on battery too, unless Low Power Mode is on."
        if on and there and not moved:
            return "I'm there already, behind your icons."
        if on and self.game():
            return "I'll be there when your game is over."
        return "I'll be behind your icons in a moment." if on else "Your own wallpaper's back."

    def _save(self):
        try:
            self._file.parent.mkdir(parents=True, exist_ok=True)
            kept = {"on": self.on, "where": self.where}
            if self._battery_choice is not None:
                kept["battery"] = self._battery_choice
            file_io.write(self._file, json.dumps(kept), replace=True)
        except OSError as e:
            print(f"[wallpaper] can't remember that: {e.__class__.__name__}")

    def quiet(self, screen: int) -> set:
        """The events his page on this screen isn't sent. While he can't be seen, that is the music too, so nobody listens to it for him."""
        return self._quiet.setdefault(screen, set(UNUSED))

    def joined(self, screen: int):
        """His page there has found him."""
        self._waiting.pop(screen, None)
        self._starts = 0

    def drawing(self, screen: int) -> bool:
        return self._drawing.get(screen, True)

    # ---------- keeping him there ----------
    def _heard(self, event: str, data: dict):
        if event == "game":
            self._news.set()
        elif event == "state" and data.get("state") == "offline" and data.get("goodbye"):
            self._closed = True  # shut down. When he only restarts, his page waits for him
            self._news.set()

    def run(self, stop: threading.Event | None = None):
        if self.mac or not self.available:
            return
        self._windows()
        while not self._closed and not (stop and stop.is_set()):
            try:
                self.look()
            except Exception as e:  # he is only for show
                print(f"[wallpaper] {e.__class__.__name__}: {e}")
                time.sleep(5)
            self._news.wait(LOOK_EVERY if self.on else 5)
            self._news.clear()
        until = time.monotonic() + 3
        while stop and stop.is_set() and not self._closed and time.monotonic() < until:
            time.sleep(0.1)
        if self._closed:
            self.close()

    def _windows(self):
        if self.windows is None:
            from . import wall_windows

            self.windows = wall_windows
        self.windows.real_pixels()
        return self.windows

    def look(self):
        with self._work:
            if self._closed:
                return
            w = self.windows
            if not self.on or self.trouble:
                return self._leave(list(self._up))
            screens = w.screens()
            wanted = {n: s for n, s in enumerate(screens, 1) if self.where == "all" or s.main == (self.where == "main") or len(screens) == 1}
            self._leave([n for n in self._up if n not in wanted])
            game = self.game()
            for n, screen in wanted.items():
                if not w.there(self._up.get(n)):
                    self._up.pop(n, None)
                    got = w.find(title(n)) or (None if game else self._start(n))  # opening a window in the middle of a game could take the keyboard from it
                    if not got:
                        continue
                    self._up[n], self._waiting[n] = got, time.monotonic()
                elif n in self._waiting and time.monotonic() - self._waiting[n] > JOIN_SECONDS:
                    self._leave([n], again=True)
                    continue
                at = w.place()
                if at and not w.hung(self._up[n], at, screen.full) and not w.hang(self._up[n], at, screen.full):
                    self._give_up("Windows wouldn't have it there")
                    return self._leave(list(self._up))
            if not self._up:
                return
            away = game or bool(self.lock and self.lock.up) or w.locked()
            by = [] if away else w.covering()
            for n in self._up:
                self._draw(n, not away and not w.covered(wanted[n].work, by))

    def _draw(self, screen: int, on: bool):
        quiet = self.quiet(screen)
        quiet.discard("music") if on else quiet.add("music")
        if on != self.drawing(screen):
            self._drawing[screen] = on
            self.bus.publish("wallpaper", screen=screen, draw=on)

    def _start(self, n: int) -> int | None:
        """Open his window, out of sight. It would take the keyboard for a second, so that is handed back at once."""
        w, exe = self.windows, next(iter(self.browsers()), None)
        if self._starts >= MOST_STARTS or not exe or not self.url():
            if exe and self.url():
                self._give_up("the window for it didn't open")
            return None
        self._starts += 1
        before = w.in_front()
        page = f"{self.url()}?wallpaper={n}{'' if self.show_next else '&next=0'}"
        proc = self._open([str(exe), f"--app={page}", f"--user-data-dir={self.folder}", *FLAGS], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                          creationflags=getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0))  # everything else on the computer comes first
        if self._proc is None or self._proc.poll() is not None:
            self._proc = proc  # for a second screen, the first browser opens it
        ours = {proc.pid, self._proc.pid}
        until = time.monotonic() + START_SECONDS
        while time.monotonic() < until and self.on and not self._closed:
            front = w.in_front()
            if front and front != before:
                if w.owner(front) in ours:
                    w.give_back(before)
                else:
                    before = front  # the user went to another one meanwhile
            got = w.find(title(n))
            if got:
                w.hang_out_of_sight(got)
                w.give_back(before) if w.owner(w.in_front() or 0) in ours else None
                return got
            time.sleep(0.02)
        return None

    def _give_up(self, why: str):
        self.trouble = why
        if self._proc and self._proc.poll() is None:  # only ever the browser he opened for this
            self._proc.terminate()
        print(f"[wallpaper] {why}, so I'm leaving your own wallpaper up. \"Be my wallpaper\" tries again.")

    def _leave(self, screens: list[int], again: bool = False):
        for n in screens:
            hwnd = self._up.pop(n)
            self._drawing.pop(n, None)
            self._waiting.pop(n, None)
            if self.windows.there(hwnd):
                self.windows.take_down(hwnd)
        if screens:
            self._starts = self._starts if again else 0
            self.windows.repaint()

    def close(self):
        """He is shutting down: give the desktop back."""
        self._closed = True
        if self.windows is None:
            return
        try:
            self.windows.real_pixels()
            with self._work:
                self._leave(list(self._up))
        except Exception as e:
            print(f"[wallpaper] {e.__class__.__name__}: {e}")


def title(screen: int) -> str:
    """What the page calls itself (wallpaper.js), which is how its window is found."""
    return f"Jarvis wallpaper {screen}"
