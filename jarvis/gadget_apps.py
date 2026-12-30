"""An app of its own out of a little tool he built (gadgets.py): "make it an app", "send my grade calculator to Omar", "add the app Omar sent me".

The app is a window with nothing but the tool in it, an icon of its own (app_face.py) and what was typed into it. It opens without Jarvis, and
stays when he is taken off the computer. What a tool is made of is code a model wrote, or a friend's Jarvis brought, so the app can do no more
than the tool could on his display: the box is in the page (app_page.py), and round it here is one more wall:

- Windows: a shortcut on the desktop and in the Start menu opens the page in a window of Edge or Chrome, in a browser of that app's own, where
  nobody is signed in to anything and which has no way out: whatever it asks for goes to a door on this computer that nobody opens (SHUT).
- A Mac: an app in the user's own Applications folder, with a window of its own (mac/app/LittleApp.swift) that loads nothing at all. Without
  Apple's command line tools it can't be built, and the app opens the page in Chrome or Edge as on Windows.

A friend gets the tool, never what was typed into it: straight to their Jarvis if the two are connected (friend_tricks.py), and else as a file, which
opens in any browser with a double click. What comes from a friend is taken apart, read through and tried out like a tool a model has
just written, and only added after a yes.

Kept outside his folder, in one named Jarvis apps: apps.json, and a folder for each. One that is taken away stays there for two days, for "undo that".
"""
from __future__ import annotations

import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from . import failures
from . import app_face, app_page, file_io
from .gadget_page import CantUse, NoBrowser, read

ROOT = Path(__file__).resolve().parent.parent
SWIFT = "jarvis/mac/app/LittleApp.swift"
GONE_FOR = timedelta(days=2)
FOLDER = "Jarvis apps"
SHUT = ("--proxy-server=http://127.0.0.1:9", "--proxy-bypass-list=<-loopback>")  # with a proxy that isn't there, not even a name is looked up
FLAGS = ("--window-size=900,820", "--no-first-run", "--no-default-browser-check", "--disable-sync", "--disable-extensions", "--disable-background-mode", "--disable-background-networking", "--disable-component-update",
         "--disable-features=msEdgeSidebarV2", *SHUT)
_KEY = re.compile(r"[0-9a-f]{12}")


class Cannot(Exception):
    """Why it can't be an app, to be said."""


# ---------- on the computer ----------
class Apps:
    """The apps there are on this computer. What is the computer's own way of having one is in Windows and Mac."""
    where = "on your desktop"

    def __init__(self, home: Path, now=datetime.now):
        self.home, self.now = Path(home), now
        self._lock = threading.RLock()
        self.kept: dict[str, dict] = {}  # by the tool's key: name, first (what it was called when it was made), rev, at (what the user sees of it), gone
        try:
            file = self.home / "apps.json"
            for key, x in (json.loads(file.read_text(encoding="utf-8")) if file.exists() else {}).items():
                if _KEY.fullmatch(key):
                    self.kept[key] = {"name": str(x["name"]), "first": str(x["first"]), "rev": str(x["rev"]), "at": [str(p) for p in x["at"]], "gone": str(x["gone"])}
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            print(f"[apps] what I made couldn't be read: {e.__class__.__name__}")
        if self.kept:
            self._tidy()

    def all(self) -> dict[str, dict]:
        """Those that are there now, the oldest first."""
        return {k: x for k, x in list(self.kept.items()) if not x["gone"] and self._there(k, x)}

    def folder(self, key: str) -> Path:
        if not _KEY.fullmatch(key):
            raise ValueError(key)
        return self.home / key

    def make(self, key: str, name: str, rev: str, parts: dict, typed: str = "") -> dict:
        """Make it, or bring it up to date. typed: what is in the tool now, which a new one starts with. Raises Cannot or OSError."""
        with self._lock:
            old = self.kept.get(key)
            folder = self.folder(key)
            folder.mkdir(parents=True, exist_ok=True)
            try:
                at = self._put(key, name, parts, typed, old["at"] if old else [])
                (folder / "tool.json").write_text(json.dumps({"parts": parts}, ensure_ascii=False), encoding="utf-8")  # for "undo that" when he has the tool no more
            except (Cannot, OSError):
                if not old:
                    shutil.rmtree(folder, ignore_errors=True)
                raise
            self.kept.pop(key, None)
            self.kept[key] = {"name": name, "first": old["first"] if old and not old["gone"] else name, "rev": rev, "at": [str(p) for p in at], "gone": ""}
            self._save()
            return self.kept[key]

    def remove(self, key: str, for_good: bool = False):
        """Take it away. Not for good: what was typed into it is there for two days, for "undo that"."""
        with self._lock:
            x = self.kept.get(key)
            if not x:
                return
            for p in map(Path, x["at"]):
                self._take(p, key)
            x["at"], x["gone"] = [], self.now().isoformat(timespec="seconds")
            if for_good:
                self._clear(key)
            self._save()

    def follow(self, key: str, now):
        """Bring one up to date with its tool. now(): the tool as it is when it gets its turn, or None."""
        with self._lock:
            app, tool = self.all().get(key), now()
            if tool and app and (app["rev"], app["name"]) != (tool["rev"], tool["name"]):
                self.make(key, tool["name"], tool["rev"], tool["parts"], tool["kept"])

    def again(self, key: str):
        """Put one back that was taken away, from what was kept of it."""
        with self._lock:
            x = self.kept.get(key)
            try:
                parts = read(json.loads((self.folder(key) / "tool.json").read_text(encoding="utf-8"))["parts"])
            except (OSError, ValueError, KeyError, TypeError) as e:
                raise Cannot("I don't have what it was made of any more") from e
            if not x:
                raise Cannot("I don't have what it was made of any more")
            self.make(key, x["name"], x["rev"], parts)

    def get_ready(self):
        """Do what takes long the first time, before it is asked for."""

    def _tidy(self):
        with self._lock:
            old = [k for k, x in self.kept.items() if x["gone"] and self.now() - datetime.fromisoformat(x["gone"]) > GONE_FOR]
            for k in old:
                self._clear(k)
            if old:
                self._save()

    def _clear(self, key: str):
        """Its folder, with what was typed. It is tried again another day if its window is still open, as Windows holds on to it then."""
        folder = self.folder(key)
        shutil.rmtree(folder, ignore_errors=True)
        if folder.exists():
            self.kept[key]["gone"] = datetime.min.isoformat()
        else:
            del self.kept[key]

    def _save(self):
        self.home.mkdir(parents=True, exist_ok=True)
        part = self.home / "apps.part"
        part.write_text(json.dumps(self.kept, ensure_ascii=False, indent=1), encoding="utf-8")
        part.replace(self.home / "apps.json")

    def _page(self, key: str, name: str, parts: dict, typed: str = "") -> str:
        return app_page.standalone(name, parts, key, app_face.png(name, key), typed, own=True)

    def _free(self, folder: Path, name: str, ending: str, key: str) -> Path:
        """Where it can go without taking the place of something else."""
        base = re.sub(r"[^\w '&+-]", "", name).strip(" .")[:40] or "App"
        if re.fullmatch(r"con|prn|aux|nul|com\d|lpt\d|jarvis", base, re.I):
            base += " app"
        return next(p for n in range(1, 1000) if not (p := folder / f"{base}{f' {n}' if n > 1 else ''}{ending}").exists() or self._mine(p, key))

    # What each computer has a way of its own for:
    def _there(self, key: str, x: dict) -> bool:
        raise NotImplementedError

    def _put(self, key: str, name: str, parts: dict, typed: str, old: list[str]) -> list[Path]:
        raise NotImplementedError

    def _mine(self, path: Path, key: str) -> bool:
        """Whether what is at `path` opens this app, and so may be written over or taken away."""
        raise NotImplementedError

    def _take(self, path: Path, key: str):
        raise NotImplementedError

    def start(self, key: str):
        raise NotImplementedError


def opened_with(page: Path, own: Path) -> list[str]:
    """What a browser is told, to open it in a window of its own with no way out."""
    return [f"--app={page.as_uri()}", f"--user-data-dir={own}", *FLAGS]


class Windows(Apps):
    where = "on your desktop and in the Start menu"

    def __init__(self, home: Path, browsers, places=None, now=datetime.now):
        self.browsers, self.places = browsers, places or _places
        super().__init__(home, now)

    def _there(self, key, x):
        return (self.folder(key) / "app.html").is_file()

    def _order(self, key: str) -> list[str]:
        """The program that opens it, and what that is told."""
        found = self.browsers()
        if not found:
            raise Cannot("it needs Edge or Chrome on this computer")
        folder = self.folder(key)
        return [str(found[0]), *opened_with(folder / "app.html", folder / "browser")]

    def _put(self, key, name, parts, typed, old):
        folder, (exe, *told) = self.folder(key), self._order(key)
        file_io.write(folder / "app.html", self._page(key, name, parts, typed), replace=True)
        icon = folder / f"{re.sub(r'[^a-z0-9]', '', name.lower()) or 'app'}.ico"  # Windows goes on showing the old picture of a file it knows
        app_face.save(icon, name, key)
        links = [self._free(place, name, ".lnk", key) for place in self.places()]
        try:
            for link in links:
                _shortcut(link, exe, told, icon, name, folder)
        except (Cannot, OSError):
            for link in links:
                if str(link) not in old:
                    self._take(link, key)
            raise
        for p in map(Path, old):  # it had another name
            if p not in links:
                self._take(p, key)
        return links

    def _mine(self, path, key):
        return path.suffix == ".lnk" and str(self.folder(key) / "browser").lower() in _shortcut_says(path).lower()

    def _take(self, path, key):
        if path.exists() and self._mine(path, key):
            path.unlink()

    def start(self, key):
        subprocess.Popen(self._order(key), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _places() -> list[Path]:
    from .app_icon import _places

    return [p.parent for p in _places()]


def _shortcut(at: Path, exe: str, told: list[str], icon: Path, name: str, folder: Path):
    import pythoncom

    from .app_icon import _link

    pythoncom.CoInitialize()
    try:
        link = _link()
        link.SetPath(exe)
        link.SetArguments(subprocess.list2cmdline(told))
        link.SetWorkingDirectory(str(folder))
        link.SetIconLocation(str(icon), 0)
        link.SetDescription(f"{name}, made with Jarvis")
        at.parent.mkdir(parents=True, exist_ok=True)
        link.QueryInterface(pythoncom.IID_IPersistFile).Save(str(at), True)
    except pythoncom.com_error as e:  # not an OSError
        raise Cannot("Windows wouldn't let me put its icon there") from e
    finally:
        pythoncom.CoUninitialize()


def _shortcut_says(at: Path) -> str:
    """What the shortcut tells the program it opens, or "" if it isn't one."""
    import pythoncom

    from .app_icon import _link

    pythoncom.CoInitialize()
    try:
        return str(_link(at).GetArguments())
    except pythoncom.com_error:
        return ""
    finally:
        pythoncom.CoUninitialize()


class Mac(Apps):
    where = "in your Applications folder"

    def __init__(self, home: Path, browsers, places=None, now=datetime.now, root: Path = ROOT):
        self.browsers, self.place, self.root = browsers, (places() if places else [Path.home() / "Applications"])[0], root
        super().__init__(home, now)

    def _there(self, key, x):
        return any(Path(p).exists() for p in x["at"])

    def _put(self, key, name, parts, typed, old):
        folder = self.folder(key)
        self.place.mkdir(parents=True, exist_ok=True)
        app = self._free(self.place, name, ".app", key)
        with tempfile.TemporaryDirectory(prefix=".jarvis-app-", dir=self.place) as tmp:  # beside it, so that it is put in place in one go
            new = Path(tmp) / app.name
            program = self._program()
            if program:
                (new / "Contents/MacOS").mkdir(parents=True)
                (new / "Contents/Resources").mkdir()
                shutil.copy(program, new / "Contents/MacOS/app")
                (new / "Contents/Resources/app.html").write_text(self._page(key, name, parts), encoding="utf-8")  # nothing typed in it, as this is what the user might hand on
                if typed and not (folder / "kept.json").exists():
                    file_io.write(folder / "kept.json", typed, replace=True)
            else:
                self._plain(new, key, name, parts, typed)
            self._dress(new, key, name, bool(program))
            for p in map(Path, old):
                if p != app:
                    self._take(p, key)
            if app.exists():
                app.rename(Path(tmp) / "old.app")
            new.rename(app)
        subprocess.run(["/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister", "-f", str(app)], capture_output=True)
        return [app]

    def get_ready(self):
        with self._lock:
            self.home.mkdir(parents=True, exist_ok=True)
            self._program()

    def _program(self) -> Path | None:
        """The window all of them share, built once. None if this Mac can't."""
        import hashlib

        source = self.root / SWIFT
        built = self.home / f"window-{hashlib.sha256(source.read_bytes()).hexdigest()[:12]}"
        if built.is_file():
            return built
        if subprocess.run(["xcode-select", "-p"], capture_output=True).returncode:  # else asking for swiftc would have macOS offer to install it
            return None
        from .app_icon import LOWEST

        part = built.with_suffix(".part")
        try:
            done = subprocess.run(["xcrun", "swiftc", "-O", "-target", f"{os.uname().machine}-apple-macos{LOWEST}", "-framework", "Cocoa", "-framework", "WebKit", str(source), "-o", str(part)],
                                  capture_output=True, text=True, timeout=300)
        except (OSError, subprocess.SubprocessError) as e:
            print(f"[apps] the window couldn't be built: {e}")
            return None
        if done.returncode:
            print(f"[apps] the window couldn't be built: {done.stderr.strip()[-600:]}")
            return None
        for old in self.home.glob("window-*"):
            if old != part:
                old.unlink(missing_ok=True)
        part.replace(built)
        return built

    def _plain(self, new: Path, key: str, name: str, parts: dict, typed: str):
        """An app that opens the page in a browser's window."""
        found, folder = self.browsers(), self.folder(key)
        if not found:
            raise Cannot("it needs Apple's command line tools or Chrome on this Mac")
        file_io.write(folder / "app.html", self._page(key, name, parts, typed), replace=True)
        browser = next(p for p in Path(found[0]).parents if p.suffix == ".app")
        words = ["/usr/bin/open", "-n", "-a", browser.as_posix(), "--args", *opened_with(folder / "app.html", folder / "browser")]
        quoted = " & \" \" & ".join('quoted form of "' + w.replace("\\", "\\\\").replace('"', '\\"') + '"' for w in words)
        done = subprocess.run(["osacompile", "-o", str(new), "-e", f"do shell script {quoted}"], capture_output=True, text=True)
        if done.returncode:
            raise Cannot("this Mac wouldn't make it")

    def _dress(self, app: Path, key: str, name: str, window: bool):
        from .app_icon import LOWEST, _info

        contents = app / "Contents"
        app_face.save(contents / "Resources/face.icns", name, key)
        info = _info(app)
        info.pop("CFBundleIconName", None)  # what macOS would otherwise look for first
        info.update(CFBundleIconFile="face", CFBundleName=name, CFBundleDisplayName=name, CFBundleIdentifier=f"local.jarvis.app.{key}", JarvisApp=key, JarvisAppFolder=str(self.folder(key)))
        if window:
            info.update(CFBundleExecutable="app", CFBundlePackageType="APPL", CFBundleInfoDictionaryVersion="6.0", CFBundleShortVersionString="1.0", CFBundleVersion="1", LSMinimumSystemVersion=LOWEST,
                        NSHighResolutionCapable=True, NSPrincipalClass="NSApplication", LSApplicationCategoryType="public.app-category.utilities")
        (contents / "Info.plist").write_bytes(plistlib.dumps(info))
        subprocess.run(["codesign", "--force", "--deep", "--sign", "-", str(app)], capture_output=True)  # by this Mac, for this Mac

    def _mine(self, path, key):
        from .app_icon import _info

        return path.suffix == ".app" and _info(path).get("JarvisApp") == key

    def _take(self, path, key):
        if path.exists() and self._mine(path, key):
            shutil.rmtree(path)

    def start(self, key):
        at = next((p for p in self.kept[key]["at"] if Path(p).exists()), None)
        if not at or subprocess.run(["open", at], capture_output=True).returncode:
            raise Cannot("this Mac wouldn't open it")


def make_apps() -> Apps | None:
    """The apps of this computer, or None where he can't make any."""
    from .hud import browsers

    if os.environ.get("JARVIS_CHECK_SAYS"):  # tests/live_start.py runs him, perhaps on a computer somebody is using
        return None
    if sys.platform == "win32" and os.environ.get("LOCALAPPDATA"):
        return Windows(Path(os.environ["LOCALAPPDATA"]) / FOLDER, browsers)
    if sys.platform == "darwin":
        return Mac(Path.home() / "Library/Application Support" / FOLDER, browsers)
    return None


# ---------- what is said ----------
_IT = r"(?:it|this|that|(?:this|that|the)(?: little)? (?:tool|gadget|one))"
_KIND = r"(?:(?:real|proper|actual|separate|stand-?alone|desktop|windows|mac|full|normal|little) )*(?:app|application|program)"
_ITS_OWN = r"(?: (?:of its own|with (?:its own|an) icon|(?:on|for) (?:my|the|this) (?:computer|pc|mac|laptop|desktop)|(?:that |which )?i can (?:open|send|share|give|use)\b.*|(?:that|which) (?:opens|works|runs) (?:without you|by itself|on its own|offline|alone)))*"
_X = r"(?P<x>.+?)"
_MAKE = [re.compile(p) for p in (
    rf"(?:make|turn|convert|change|save|install|export|package|wrap|get|let|have) {_X}(?: (?:into|to|as|in|be|become))? (?:an?|its own) {_KIND}{_ITS_OWN}",
    rf"(?:make|build|create)(?: me)? an? {_KIND} (?:out of|from|of|with) {_X}",
    rf"(?:put|add|pin|save|install) {_X} (?:on|to|onto|in) (?:my |the )?(?:desktop|start menu|dock|applications(?: folder)?|computer|pc|mac)(?: as an app)?",
    rf"(?:give|get) {_X} (?:its own|an) (?:app )?icon(?: of its own| on (?:my|the) desktop)?",
    rf"(?:can i have|(?:i'd like|i want|give me)(?: to have)?) {_X} as an? {_KIND}{_ITS_OWN}",
    rf"install {_X}")]
_OPEN = re.compile(rf"(?:open|start|launch|run)(?: up)? (?:the |my )?{_X}(?P<app> app)?")
_AWAY = [re.compile(p) for p in (rf"(?:delete|remove|uninstall|get rid of|throw away|bin|scrap) (?:the |my )?(?:{_X} )?app(?: (?:again|from (?:my|the) (?:desktop|computer|pc|mac|applications(?: folder)?)))?",
                                 rf"(?:take|remove|delete) {_X} (?:off|from) (?:my |the )?(?:desktop|start menu|dock|applications(?: folder)?)", rf"uninstall {_X}")]
_LIST = re.compile(r"(?:(?:what|which) (?:little )?apps (?:have you|did you) (?:made|make|build|built)(?: (?:for )?me)?|(?:show me|list|what are) (?:all )?(?:the|my) (?:little )?apps (?:that )?(?:you(?:'ve| have)? (?:made|built)(?: (?:for )?me)?|from you))")
_NOBODY = r"(?:my|the|me|a|an|it|this|that|your|our|him|her|us|you|now|then|later|again|today|tonight|tomorrow|at|on|in|when|if|and|so|please|too|instead|by|before|after|\w+day)\b"
_SOME = r"(?:a |my |some )?(?:friends?|mates?|classmates?)"  # nobody by name
_WHO = rf"(?P<who>{_SOME}|(?!{_NOBODY})[\w'-]+(?: (?!{_NOBODY})[\w'-]+)?)"
_SEND = [re.compile(p) for p in (rf"(?:send|share|give|pass|hand)(?: on| over)? {_X} (?:to|with|over to|on to) {_WHO}(?: (?:as an app|on whatsapp))?",
                                 rf"(?:send|give|share with) {_WHO} (?P<x>(?:my |the ).+?|{_IT})(?: as an app)?",
                                 rf"(?:share|export) {_X}(?: (?:as|in|to) a file)?", rf"(?:make|save|turn|put|give me) {_X} (?:as |into |in )?a file(?: (?:i can|to|that i can) (?:send|share|give).*)?",
                                 rf"make a file (?:of|out of|from|with) {_X}")]
_FRIENDS = re.compile(_SOME + r"|someone|somebody|people|others|everyone|them")
_NOT_ONES = re.compile(r"\b(?:tricks?|pipelines?|routines?|workflows?|plugins?|skills?|files?|folder|jarvis|update|version|photos?|pictures?|messages?|emails?)\b")


def _added():
    from .pipeline_files import _FROM

    return re.compile(rf"(?:add|import|install|load|take) (?:the |a |an |that |this |my )?(?:new )?(?:shared |downloaded )?(?:(?P<name>(?!(?:app|tool|gadget)\b).+?) )?(?:app|tool|gadget)(?: file)? {_FROM}(?: from (?P<of>.+))?|"
                      r"add (?P<whose>(?!that|this|it|what)\w+)'s (?:jarvis's )?(?:app|tool|gadget)")


@dataclass
class _File:
    path: Path
    called: str


class GadgetApps:
    """What the user asks about them. gadgets: the Gadgets whose tools they are. apps: this computer's Apps, or None."""

    def __init__(self, gadgets, apps: Apps | None, folder=None):
        self.gadgets, self.apps = gadgets, apps
        self.user = gadgets.user
        self.folder = folder or _downloads   # where a file goes, and where one that was downloaded is
        self.runner = None                   # the ActionRunner, to send with
        self.names = lambda: ()              # people he knows, to say that one is named in it
        self.yes = None                      # what a yes to what he has just said does
        self.asks = False                    # what he has just said is a question already asked
        self.later = lambda work: threading.Thread(target=work, name="apps", daemon=True).start()  # nobody waits for an app to follow its tool

    # ---------- which one ----------
    def _tool(self, x: str, just: str, up: str) -> str:
        """The key of the tool that is meant, or ""."""
        if re.fullmatch(_IT, x):
            return just or up
        x = re.sub(r" (?:app|tool|gadget)$", "", x)
        return self.gadgets.find(x, mine=x.startswith("my "))

    def _app(self, x: str) -> str:
        """The key of the app that is called this, whether or not he still has the tool it came from. All of its name: "uninstall Spotify" isn't
        about the Spotify stats, and "the calculator app" may well be the computer's own."""
        from .gadgets import _words

        words = _words(x)
        there = {k: _words(a["name"]) for k, a in self.all().items()}
        return next((k for k, n in reversed(there.items()) if words and n == words), "")

    def all(self) -> dict[str, dict]:
        return self.apps.all() if self.apps else {}

    # ---------- by voice ----------
    def takes(self, text: str) -> bool:
        """Whether this is about one of these, and not about an app of someone else's making (app_manager.py)."""
        from .gadgets import _plain

        t = _plain(text)
        def named(*forms):
            return [m["x"] for rx in forms if (m := rx.fullmatch(t)) and m["x"] and not re.fullmatch(_IT, m["x"])]
        return bool((m := _added().fullmatch(t)) and self._brought(*self._whose(m), "download" in t)) or any(self._app(x) for x in named(*_AWAY, _OPEN)) or any(self._tool(x, "", "") for x in named(*_MAKE))

    def handle(self, t: str, just: str = "", up: str = "", building: bool = False) -> str | None:
        """What to say if `t` is about an app made of a tool, else None. just: the key of the tool "it" is about. up: of the one on the display.
        building: "it" is one that isn't finished yet."""
        self.yes, self.asks = None, False
        if m := _added().fullmatch(t):
            name, who = self._whose(m)
            if said := self.take(name, who, "download" in t):
                return said
            # Not one of ours, then. It is only plain that one was meant if they said add, and not where some other program comes from.
            return f"There's no {name + ' ' if name else ''}app from a Jarvis in your Downloads, {self.user}." if t.startswith("add ") and not who else None
        if _LIST.fullmatch(t):
            return self.listed()
        if _NOT_ONES.search(re.sub(r"\ba file\b", "", t)):
            return None
        for rx in _MAKE:
            if m := rx.fullmatch(t):
                if key := self._tool(m["x"], just, up):
                    return self.make(key)
                if building and re.fullmatch(_IT, m["x"]):
                    return f"It isn't finished yet, {self.user}. Ask me again once it's up."
        if m := _OPEN.fullmatch(t):
            if m["app"] and (key := self._app(m["x"])):
                return self.open(key)
            if key := self._tool(m["x"], "", ""):
                return self.gadgets.open(key) if m["app"] else None  # by its name alone, it opens here
            if key := self._app(m["x"]):
                return self.open(key)
        for rx in _AWAY:
            if m := rx.fullmatch(t):
                x = m["x"] or "it"
                key = (just if just in self.all() else "") if re.fullmatch(_IT, x) else self._app(re.sub(r" app$", "", x))
                if key:
                    return self.delete(key)
        for rx in _SEND:
            if (m := rx.fullmatch(t)) and (key := self._tool(m["x"], just, "")):
                who = m.groupdict().get("who") or ""
                return self.send(key, "" if _FRIENDS.fullmatch(who) else re.sub(r"'s(?: jarvis)?$", "", who).title())
        return None

    def listed(self) -> str:
        from .pipelines import _and

        names = [a["name"].lower() for a in self.all().values()]
        if not names:
            return f"None yet, {self.user}. With one of your little tools up, say make it an app."
        return f"{'One' if len(names) == 1 else len(names)}, {self.user}: {_and(names)}. {'It is' if len(names) == 1 else 'They are'} {self.apps.where}."

    def make(self, key: str) -> str:
        tool = self.gadgets.tools[key]
        name = tool["name"].lower()
        self.gadgets._about(key)
        if self.apps is None:
            return f"I can only make apps on Windows and on a Mac, {self.user}. Say share my {name}, and you get it as a file that opens in any browser."
        had = key in self.all()
        try:
            self.apps.make(key, tool["name"], tool["rev"], tool["parts"], tool["kept"])
        except (Cannot, OSError) as e:
            print(f"[apps] {e.__class__.__name__}: {e}")
            return f"I couldn't make your {name} an app, {self.user}: {e if isinstance(e, Cannot) else 'the computer would not let me write it'}."
        self.gadgets._renew(key)  # its card has a button for this
        there = f"{self.apps.where}{' at the computer' if self.gadgets.far() else ''}"
        if had:
            return f"Your {name} is an app already, {self.user}. I've made sure it's {there}, just as you have it here."
        return f"Your {name} is an app now, {self.user}, {there}. It opens without me, and it still can't get at your files or the internet. To give it to a friend, say send it to, and their name."

    def open(self, key: str) -> str:
        name = self.all()[key]["name"].lower()
        if self.gadgets.far():
            return f"Your {name} only opens at the computer, {self.user}."
        try:
            self.apps.start(key)
        except (Cannot, OSError) as e:
            return f"I couldn't open your {name}, {self.user}{f': {e}' if isinstance(e, Cannot) else ''}."
        return f"Opening your {name}, {self.user}."

    def delete(self, key: str) -> str:
        name = self.all()[key]["name"].lower()
        try:
            self.apps.remove(key)
        except OSError as e:
            return f"I couldn't take your {name} away, {self.user}. {failures.caught(e, 'remove')}"
        if key in self.gadgets.tools:
            self.gadgets._renew(key)
        return f"The {name} app is gone, {self.user}." + (" You still have it here with me." if key in self.gadgets.tools else "") + " Say undo that if you want it back."

    def renew(self, key: str):
        """The tool was changed or renamed, so the app is as well, from when it is next opened."""
        def work():
            try:
                self.apps.follow(key, lambda: self.gadgets.tools.get(key))
            except Exception as e:  # the tool itself is changed all the same
                print(f"[apps] one is still the version before: {e.__class__.__name__}: {e}")
        if key in self.all():
            self.later(work)

    def get_ready(self):
        """A tool is up, so it may soon be asked for as an app."""
        def work():
            try:
                self.apps.get_ready()
            except OSError as e:
                print(f"[apps] {e.__class__.__name__}: {e}")
        if self.apps:
            self.later(work)

    # ---------- for "undo that" (deeds_kept.py) ----------
    def state(self) -> dict[str, str]:
        return {k: a["first"] for k, a in self.all().items()}

    def put_back(self, key: str, was: str | None) -> bool:
        tool = self.gadgets.tools.get(key) or self.gadgets.gone.get(key)
        try:
            if was is None:
                self.apps.remove(key)
            elif tool:
                self.apps.make(key, tool["name"], tool["rev"], tool["parts"], tool["kept"])
            else:
                self.apps.again(key)
        except (Cannot, OSError):
            return False
        if key in self.gadgets.tools:
            self.gadgets._renew(key)
        return True

    # ---------- to a friend ----------
    def send(self, key: str, who: str = "") -> str:
        """To the friend's Jarvis if the two are connected, else as a file: on WhatsApp if it is for somebody, and in Downloads."""
        from .actions.pc import ActionError
        from .clips import send_clip

        tool = self.gadgets.tools[key]
        name, parts = tool["name"], tool["parts"]
        self.gadgets._about(key)
        warn = self._named_in(parts)
        try:
            app_page.checked(app_page.body(name, parts))
        except app_page.NotAnApp as e:
            return f"A friend's Jarvis wouldn't take it, {self.user}: {e}. Say call it, and another name."
        direct = getattr(self.runner, "friend_tricks", None) if who else None
        if direct:
            def instead() -> str:
                try:
                    return f"It's in your Downloads instead, {self.user}, as {self._file(key).name}."
                except OSError:
                    return f"I couldn't put it in your Downloads either, {self.user}."
            if asked := direct.offer(who, f"your {name.lower()}", json.dumps(app_page.body(name, parts)), instead):
                self.asks = True
                return " ".join(x for x in (warn, "What you typed into it stays here.", asked) if x)
        try:
            at = self._file(key)
        except OSError as e:
            return f"I couldn't save it, {self.user}. {failures.caught(e)}"
        said = f"It's in your Downloads, {self.user}, as {at.name}. It opens in any browser with a double click, and what you typed isn't in it."
        whole = " ".join(x for x in (said, warn) if x)
        if not who or self.runner is None or getattr(self.runner, "messages", None) is None:
            return f"{whole} If your friend has a Jarvis too, they say add the app I downloaded."
        try:
            asked = send_clip(self.runner, _File(at, f"the app {name}"), who, "", lambda: at, lambda: False)
        except ActionError as e:
            return f"{whole} I couldn't send it, though. {e}"
        self.asks = self.runner.awaiting()
        return " ".join(x for x in (warn, asked) if x)

    def _file(self, key: str) -> Path:
        tool, folder = self.gadgets.tools[key], self.folder()
        folder.mkdir(parents=True, exist_ok=True)
        text = app_page.standalone(tool["name"], tool["parts"], key, app_face.png(tool["name"], key))
        base = re.sub(r"[^\w '&+-]", "", tool["name"]).strip() or "App"
        at = next(p for n in range(1, 1000) if not (p := folder / f"{base}{f' {n}' if n > 1 else ''}.html").exists() or p.read_text(encoding="utf-8", errors="replace") == text)
        if not at.exists():
            file_io.write(at, text)
        return at

    def _named_in(self, parts: dict) -> str:
        """Who of the user's people is named in the tool itself, which goes along."""
        from .pipelines import _and

        text = f"{parts['body']}\n{parts['js']}"
        found = [n for n in dict.fromkeys(self.names()) if len(n) > 2 and n[:1].isupper() and re.search(rf"\b{re.escape(n)}\b", text)]
        return f"{_and(found[:4])} {'is' if len(found) == 1 else 'are'} named in it, {self.user}." if found else ""

    # ---------- from a friend ----------
    @staticmethod
    def _whose(m) -> tuple[str, str]:
        """(what it is called, who it is from), as far as they said."""
        from .pipeline_files import _from

        return m["name"] or "", _from(next((m[g] for g in ("by", "of", "giver", "whose") if m[g]), ""))

    def _brought(self, name: str, who: str, downloaded: bool):
        """The one that is meant: what FriendTricks has of it, or its file in Downloads. None if there is neither."""
        direct = getattr(self.runner, "friend_tricks", None)
        return direct and not downloaded and direct.asked_for(name, who, apps=True) or self._downloaded(name)

    def take(self, name: str = "", who: str = "", downloaded: bool = False) -> str:
        """ "Add the app Omar sent me": ask whether to add the newest that fits. "" if there is none."""
        at = self._brought(name, who, downloaded)
        if not at:
            return ""
        if isinstance(at, tuple):
            return self._asked(at)
        try:
            return self._asked(self.offered(app_page.of_file(at.read_text(encoding="utf-8")), who, f"From **{at.name}** in your Downloads."))
        except (OSError, UnicodeDecodeError):
            return f"I couldn't read {at.name}, {self.user}."
        except app_page.NotAnApp as e:
            return f"I won't use the file {at.stem}, {self.user}: {e}."

    def _asked(self, came: tuple) -> str:
        said, card, self.yes = came
        self.gadgets.card = card
        return said

    def _downloaded(self, name: str) -> Path | None:
        """The newest app among the pages in Downloads."""
        from .gadgets import _words

        found = []
        try:
            for p in self.folder().glob("*.htm*"):
                if p.is_file() and p.stat().st_size <= app_page.LARGEST and _words(name) <= _words(p.stem):
                    found.append((p.stat().st_mtime, p))
        except OSError:
            return None
        for _, p in sorted(found, reverse=True)[:200]:
            try:
                with p.open("rb") as f:
                    if app_page.MARK.encode() in f.read(200):
                        return p
            except OSError:
                continue
        return None

    def offered(self, d, who: str = "", where: str = "") -> tuple:
        """(what to say, a card, what a yes does) for one from somebody else. Raises NotAnApp. Nothing is added before the yes."""
        from .gadgets import MOST_TOOLS

        name, parts = app_page.checked(d)
        friend = who or "a friend"
        if any(t["parts"] == parts for t in self.gadgets.tools.values()):
            return f"You already have {name}, {self.user}, just the same.", None, None
        if len(self.gadgets.tools) >= MOST_TOOLS:
            return f"I keep {MOST_TOOLS} tools at most, {self.user}, so there's no room for {name}. Delete one you don't need first.", None, None
        card = {"title": f"{name}, from {friend}", "text": f"{where or f'From {friend}.'} Nothing has been added yet.\n\nIt runs in a closed box: it can't open your files, use your camera or reach the internet. What you type into it stays on this computer.", "private": True}
        return f"{name} is an app from {friend}. It can't get at your files or the internet. Shall I add it, {self.user}?", card, lambda: self._add(name, parts, friend)

    def _add(self, name: str, parts: dict, friend: str) -> str:
        unsure = ""
        try:
            self.gadgets.try_out(parts, "")
        except NoBrowser:
            unsure = " I couldn't try it out here first, so check its first answer."
        except CantUse as e:
            print(f"[apps] {name}, from a friend: {e}")
            return f"I tried {name} out first, {self.user}, and it doesn't work, so I've left it out."
        key = self.gadgets.take_in(name, parts, friend)
        name = self.gadgets.tools[key]["name"].lower()
        if self.apps:
            try:
                self.apps.make(key, self.gadgets.tools[key]["name"], self.gadgets.tools[key]["rev"], parts)
                return f"Added, {self.user}. Your {name} is {self.apps.where}, and it opens here too.{unsure}"
            except (Cannot, OSError) as e:
                print(f"[apps] {e.__class__.__name__}: {e}")
        return f"Added, {self.user}. Say open my {name}.{unsure}"


def _downloads() -> Path:
    from .actions.outlook import _downloads as folder

    return folder()
