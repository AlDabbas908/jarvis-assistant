"""The windows and screens of a Mac: the same methods as windows.py's Desktop."""
from __future__ import annotations

import subprocess
from pathlib import Path

from ..actions.pc import ActionError
from ..actions.windows import BROWSERS, HIS_APP, Desktop, Page, Rect, Screen, Window, is_display, page_title, web_address
from . import native, osa

SCRIPTED = {"chrome.exe": "Google Chrome", "msedge.exe": "Microsoft Edge", "brave.exe": "Brave Browser", "vivaldi.exe": "Vivaldi"}


def _near(a: Rect, b: Rect, by: int = 12) -> bool:
    return all(abs(x - y) <= by for x, y in zip(a, b))


class MacDesktop(Desktop):
    def screens(self) -> list[Screen]:
        found = [Screen(s["name"], s["full"], s["work"], s["main"], s["name"]) for s in native.screens()]
        return sorted(found, key=lambda s: (s.full[0], s.full[1]))

    def windows(self, own: bool | None = False) -> list[Window]:
        from .pc import own_window

        native.ax()
        shown = native.on_screen()
        order = {w["id"]: i for i, w in enumerate(shown)}
        titles = {w["id"]: w for w in shown}
        work = [s["work"] for s in native.screens()]
        skip = self._own_chrome()
        found = []
        for pid, app, path in native.running_apps():
            if pid in skip:
                continue
            exe = native.exe_of(app)
            for number, element in native.ax_windows(pid).items():
                d = native.described(element)
                if not (d["standard"] or exe == HIS_APP) or not (d["minimised"] or number in order):  # a dialog, or on another desktop
                    continue
                title = d["title"] or (titles.get(number) or {}).get("title") or app
                display = exe in BROWSERS | {HIS_APP} and is_display(title)
                if own_window({"title": title, "pid": pid}) or own not in (None, display):
                    continue
                full = d["full"]
                found.append(Window(number, title, exe, path, d["rect"], d["minimised"],
                                    not full and any(_near(d["rect"], w) for w in work), not full, pid=pid))
        return sorted(found, key=lambda w: order.get(w.id, len(order)))

    def _own_chrome(self) -> set[int]:
        own = getattr(self.pc, "own_chrome", None)
        if not own or not own.chrome:
            return set()
        from ..own_chrome import _main_processes

        return {p.pid for p in _main_processes(Path(own.chrome).name) if own.is_mine(p)}

    def _element(self, window: int):
        """(the window, its app's pid)."""
        shown = next((w["pid"] for w in native.on_screen() if w["id"] == window), None)
        for pid in [shown] if shown else [a[0] for a in native.running_apps()]:
            if (element := native.ax_windows(pid).get(window)) is not None:
                return element, pid
        raise ActionError("That window isn't there any more.")

    def front(self) -> int:
        mine = {w.id for w in self.windows() if not w.minimised}
        return next((w["id"] for w in native.on_screen() if w["id"] in mine), 0)

    def place(self, window: int, rect: Rect, maximise: bool = False):
        element, pid = self._element(window)
        if native.described(element)["full"]:
            raise ActionError("That one is in full screen, so I've left it. Take it out of full screen first.")
        native.set_flag(element, "AXMinimized", False)
        if maximise:
            x, y = (rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2
            rect = next((s.work for s in self.screens() if s.full[0] <= x < s.full[2] and s.full[1] <= y < s.full[3]), rect)
        native.set_rect(element, rect)
        native.raise_window(element, pid)

    def minimise(self, window: int):
        if not native.set_flag(self._element(window)[0], "AXMinimized", True):
            raise ActionError("macOS won't let me minimise that one.")

    def close(self, window: int):
        if not native.press_close(self._element(window)[0]):
            raise ActionError("That window won't let me close it.")

    def use(self, window: int):
        element, pid = self._element(window)
        native.raise_window(element, pid)

    restore_focus = use  # raising an Accessibility window needs no keystroke

    def snapshot(self, own: bool = False) -> list[tuple]:
        return [(w.id, w.minimised, w.rect) for w in reversed(self.windows(None if own else False))]

    def put_back(self, before: list[tuple]) -> int:
        done = 0
        now = {w.id: w for w in self.windows(None)}
        for window, minimised, rect in before:
            if window not in now:
                continue
            try:
                if minimised:
                    if tuple(now[window].rect) != tuple(rect):
                        self.place(window, rect)
                    self.minimise(window)
                else:
                    self.place(window, rect)
                done += 1
            except ActionError:
                continue
        return done

    def addresses(self, windows: list[Window]) -> dict[int, str]:
        out = {}
        for exe, app in {**SCRIPTED, "safari.exe": "Safari"}.items():
            here = [w for w in windows if w.exe == exe and not w.minimised]
            if not here:
                continue
            tab, name = ("current tab", "name") if app == "Safari" else ("active tab", "title")
            try:
                rows = osa(f'set out to ""\nset sep to character id 9\ntell application "{app}"\nrepeat with w in windows\ntry\n'
                           f'set out to out & ({name} of {tab} of w) & sep & (URL of {tab} of w) & linefeed\nend try\nend repeat\nend tell\nreturn out')
            except ActionError:
                continue
            for row in rows.splitlines():
                title, _, url = row.rpartition("\t")
                w = next((w for w in here if w.id not in out and title and w.title.startswith(title)), None)
                if w and web_address(url):
                    out[w.id] = web_address(url)
        return out

    def go_to(self, w: Window, was: str, url: str) -> bool:
        """Have the tab a browser window shows go to `url`, if it is still at `was`."""
        app = {**SCRIPTED, "safari.exe": "Safari"}.get(w.exe)
        if not app or self.addresses([w]).get(w.id) != was:
            return False
        tab = "current tab" if app == "Safari" else "active tab"
        return osa(f'tell application "{app}"\nrepeat with w in windows\ntry\nif (URL of {tab} of w) is item 1 of argv then\nset URL of {tab} of w to item 2 of argv\n'
                   'return "done"\nend if\nend try\nend repeat\nend tell\nreturn ""', was, url).strip() == "done"

    def page(self, w: Window) -> Page | None:
        """As on Windows. Safari doesn't say which of its windows are private, so what it shows is never told."""
        app = SCRIPTED.get(w.exe)
        if not app:
            return None
        try:  # Match a single window, including ones behind the front. An ambiguous or private one stays out.
            rows = osa(f'if application "{app}" is not running then return ""\nset wanted to item 1 of argv\nset bareTitle to item 2 of argv\ntell application "{app}"\n'
                       'set candidates to every window whose title is wanted or title is bareTitle\n'
                       'if (count of candidates) is not 1 then return ""\nset w to item 1 of candidates\nif mode of w is not "normal" then return ""\n'
                       'set out to (title of active tab of w) & (character id 9) & (URL of active tab of w)\nrepeat with t in tabs of w\n'
                       'set out to out & linefeed & (title of t)\nend repeat\nreturn out\nend tell', w.title, page_title(w.title)).splitlines()
        except ActionError:
            return None
        title, _, url = rows[0].rpartition("\t") if rows else ("", "", "")
        if not title or not w.title.startswith(title):
            return None
        return Page(url, page_title(title), tuple(page_title(t) for t in rows[1:]))

    def is_private(self, w: Window) -> bool:
        app = SCRIPTED.get(w.exe)
        if not app:
            return False
        try:
            names = osa(f'set out to ""\ntell application "{app}"\nrepeat with w in windows\nif mode of w is not "normal" then set out to out & (title of w) & linefeed\nend repeat\nend tell\nreturn out')
        except ActionError:
            return False
        return any(n and w.title.startswith(n) for n in names.splitlines())

    def folders(self) -> dict[int, str]:
        try:
            rows = osa('set found to {}\ntell application "Finder"\nrepeat with i from 1 to count of Finder windows\ntry\n'
                       'set end of found to {(id of Finder window i) as text, (target of Finder window i) as text}\nend try\nend repeat\nend tell\n'
                       'set out to ""\nrepeat with f in found\ntry\n'  # a search or the Trash has no path
                       'set out to out & item 1 of f & character id 9 & POSIX path of (item 2 of f) & linefeed\nend try\nend repeat\nreturn out')
        except ActionError:
            return {}
        return {int(i): p.rstrip("/") or "/" for i, _, p in (r.partition("\t") for r in rows.splitlines()) if i.isdigit() and p}

    def open_sites(self, urls: list[str], profile: str = "", exe: str = ""):
        from ..actions.profiles import command

        mine = self.pc.profiles.for_url(urls[0])
        if mine:
            args = command(mine, urls[0])
            if not args:
                raise ActionError(f"I can't find your {mine.name} profile on this Mac, so I haven't opened anyone else's.")
            args.insert(-1, "--new-window")
        else:
            args = _new_window(urls[0])
        try:
            subprocess.Popen([*args, *urls[1:]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            for url in urls:
                self.pc.open_url(url)


def _new_window(url: str) -> list[str]:
    """How to open an address in a new window of the user's usual browser."""
    try:
        from AppKit import NSWorkspace
        from Foundation import NSURL

        path = Path(str(NSWorkspace.sharedWorkspace().URLForApplicationToOpenURL_(NSURL.URLWithString_("https://example.com")).path()))
    except Exception:
        return ["open", url]
    if native.exe_of(path.stem) in SCRIPTED:
        return [str(path / "Contents/MacOS" / path.stem), "--new-window", url]
    return ["open", url]
