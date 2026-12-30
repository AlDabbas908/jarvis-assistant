"""Jarvis's own Chrome: a browser separate from yours, where you sign in once to the sites he reads for you.

Its sign-ins are kept in workspace/chrome on this PC, by Chrome itself, like in any Chrome. You type them
in its window by hand, so Jarvis never sees a password. He reads sites there with no window showing. What
you ask him to open for yourself still opens in your own Chrome, unless you say "in your Chrome".
"""
from __future__ import annotations

import atexit
import json
import re
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from . import online, slow_internet

IS_WINDOWS = sys.platform == "win32"
KEEP_SECONDS = 180  # how long a page asked to be kept stays open for the next request, which then needn't load it again
OPEN_ALREADY = "My own Chrome window is open, and I can't look while it is. Close it, then ask me again."


BUSY_SECONDS = 150  # the longest anything waits for its turn: more than any one thing in it takes


class ChromeError(RuntimeError):
    """Something Jarvis can say out loud."""


class WindowOpen(ChromeError):
    """The user has its window open, so there is no looking now."""


class WindowClosed(ChromeError):
    """They closed the window they were to sign in in."""


_YOURS = r"your (?:own )?(?:google )?(?:chrome|browser)(?: (?:window|profile|account))?"
_ASKED = re.compile(rf"(?:open|show me|bring up|launch)(?: up)? {_YOURS}|"
                    rf"(?:open|go to|bring up|pull up|load)(?: up)? (?:my )?(?P<a>.+?) (?:in|on|with|using) {_YOURS}|"
                    rf"(?:let me |i want to |i'll )?(?:sign|log)(?: me| you| yourself)? ?in(?:to| to)? (?:my )?(?P<b>.+?)(?: (?:in|on|with) {_YOURS})?", re.I)


def asked(text: str) -> str | None:
    """The site for "open Gmail in your Chrome" or "sign in to Classroom"; "" for just "open your Chrome"."""
    m = _ASKED.fullmatch(text.strip())
    return (m["a"] or m["b"] or "").strip() if m else None


# The sites he reads by himself. A window there is only for signing in, so he may close it to look: while it is open he can't.
_READ_BY_HIM = re.compile(r"(?:.+\.)?(?:outlook\.com|hotmail\.com|toddleapp\.com)|outlook\.(?:office|office365|live)\.com|outlook\.cloud\.microsoft|web\.whatsapp\.com", re.I)


def only_to_sign_in(url: str) -> bool:
    return bool(_READ_BY_HIM.fullmatch(urlsplit(url).hostname or ""))


def _chrome() -> str | None:
    import os
    import shutil

    if IS_WINDOWS:
        roots = [os.environ.get(k) for k in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")]
        for tail in (r"Google\Chrome\Application\chrome.exe", r"Microsoft\Edge\Application\msedge.exe"):
            for root in roots:
                if root and (Path(root) / tail).exists():
                    return str(Path(root) / tail)
    if sys.platform == "darwin":
        found = (Path(root).expanduser() / f"{app}.app/Contents/MacOS/{app}" for app in ("Google Chrome", "Microsoft Edge") for root in ("/Applications", "~/Applications"))
        return next((str(p) for p in found if p.exists()), None)
    return next((p for p in map(shutil.which, ("google-chrome", "chromium", "chromium-browser")) if p), None)


def _main_processes(image: str) -> list:
    """The browser process of each running copy of `image` (each profile folder has one), not its helpers."""
    import psutil

    out = []
    for p in psutil.process_iter(["name", "cmdline"]):
        if (p.info["name"] or "").lower() == image.lower() and not any(a.startswith("--type=") for a in p.info["cmdline"] or []):
            out.append(p)
    return out


def _hidden(process) -> bool:
    return any(a.startswith("--headless") for a in process.info["cmdline"] or [])


def _no_windows(process) -> bool:
    """On a Mac, closing Chrome's last window leaves Chrome running, with nothing to see or close."""
    if sys.platform != "darwin":
        return False
    from .actions.pc import ActionError
    from .mac import native

    try:
        return not native.ax_windows(process.pid)
    except ActionError:  # not allowed to look
        return False


class OwnChrome:
    """Chrome with a profile of its own. The user signs in there in a normal window; reading happens with no window."""

    def __init__(self, folder: Path, chrome: str | None = None, flags=()):
        self.folder, self.chrome, self.flags = Path(folder), chrome or _chrome(), tuple(flags)
        self._window: subprocess.Popen | None = None
        self._just_to_sign_in = False
        self._lock = threading.Lock()  # Chrome can't be used twice at once on one profile
        self._asking, self._count = 0, threading.Lock()  # how many are waiting for it
        self._kept: _Kept | None = None  # a page left open for the next request. Only touched while holding _lock

    @property
    def wanted(self) -> bool:
        """Someone is waiting for it. Whoever holds a page with patient=True should let go of it soon."""
        return self._asking > 0

    @property
    def in_use(self) -> bool:
        return self._lock.locked()

    @contextmanager
    def _turn(self, patient: bool = False):
        if not patient:
            with self._count:
                self._asking += 1
        try:
            wait = 12 if slow_internet.foreground() else BUSY_SECONDS
            if not self._lock.acquire(timeout=slow_internet.remaining(min(wait, BUSY_SECONDS))):
                raise ChromeError("My own Chrome is busy with something else, so I haven't done that. Try again when it's free.")
        finally:
            if not patient:
                with self._count:
                    self._asking -= 1
        try:
            yield
        finally:
            self._lock.release()

    def is_mine(self, process) -> bool:
        """Whether a Chrome process belongs to this one, not to the user's."""
        return any(str(self.folder).lower() in a.lower() for a in process.info["cmdline"] or [])

    def others(self) -> list:
        """The user's own Chrome, when both may be running."""
        return [p for p in _main_processes(Path(self.chrome or "").name) if not self.is_mine(p)]

    def close(self) -> bool:
        """Close this Chrome's window, as its X would. False if it wasn't open."""
        mine = [p for p in _main_processes(Path(self.chrome or "").name) if self.is_mine(p) and not _hidden(p)]
        for p in mine:
            if IS_WINDOWS:  # asks it to close, so sign-ins are saved
                subprocess.run(["taskkill", "/PID", str(p.pid)], capture_output=True, creationflags=0x08000000)
            else:
                p.terminate()
        return bool(mine)

    def _start(self, *args) -> subprocess.Popen:
        if not self.chrome:
            raise ChromeError("I need Google Chrome on this PC for that.")
        self.folder.mkdir(parents=True, exist_ok=True)
        return subprocess.Popen([self.chrome, f"--user-data-dir={self.folder}", "--no-first-run", "--no-default-browser-check",
                                 # Sites follow the computer's language, and what he looks for on them is in English.
                                 "--lang=en-US", "--accept-lang=en-US", *self.flags, *args], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def open(self, url: str = "", *, sign_in: bool = False):
        """Show a window at `url`. sign_in: it's only for signing in, so it may be closed once that's needed."""
        with self._turn():
            self._drop()
            p = self._start("--new-window", *([url] if url else []))
            if self._window is None or self._window.poll() is not None:  # else it opened in the window already there
                self._window, self._just_to_sign_in = p, sign_in
            else:
                self._just_to_sign_in = self._just_to_sign_in and sign_in

    def _open_now(self) -> bool:
        """Whether the user still has its window open."""
        return bool(self._window and self._window.poll() is None and not _no_windows(self._window))

    def _close_window(self):
        if self._window and self._window.poll() is None:
            if not self._just_to_sign_in and self._open_now():
                raise ChromeError(OPEN_ALREADY)
            if IS_WINDOWS:  # asks it to close, so the sign-in is saved
                subprocess.run(["taskkill", "/PID", str(self._window.pid)], capture_output=True, creationflags=0x08000000)
            else:
                self._window.terminate()
            try:
                self._window.wait(10)
            except subprocess.TimeoutExpired:
                raise ChromeError(OPEN_ALREADY) from None
        self._window = None

    def _end_leftovers(self) -> bool:
        """End one with no window that was left behind when Jarvis was stopped short. Nobody can see or close it."""
        left = [p for p in _main_processes(Path(self.chrome or "").name) if self.is_mine(p) and (_hidden(p) or _no_windows(p))]
        for p in left:
            try:
                p.kill() if _hidden(p) else p.terminate()  # one that had a window has sign-ins to save
                p.wait(5)
            except Exception as e:  # gone already
                print(f"[chrome] {e.__class__.__name__}: {e}")
        return bool(left)

    def _running(self) -> bool:
        return any(self.is_mine(p) for p in _main_processes(Path(self.chrome or "").name))

    def _launch(self) -> tuple[subprocess.Popen, str]:
        """Start it, and find its tab."""
        port_file = self.folder / "DevToolsActivePort"
        for again in (True, False):
            port_file.unlink(missing_ok=True)
            # Port 0: a free one, on this PC only. Chrome refuses web pages that try to connect to it.
            p = self._start("--headless=new", "--remote-debugging-port=0", "--mute-audio", "about:blank")
            try:
                return p, self._target(p, port_file)
            except ChromeError:
                handed_over = p.poll() is not None  # to one that has the profile already
                if not handed_over:
                    p.kill()
                if not (again and handed_over and (self._end_leftovers() or not self._running())):
                    raise
                time.sleep(0.5)  # the one before it may still be closing

    @contextmanager
    def signing_in(self, url: str):
        """A window at `url` for them to sign in in, and its page, to see when they have. It closes once this is over. As with any
        window for signing in, nothing is typed or pressed for them."""
        import socket

        import websocket

        with self._turn():
            self._drop()
            self._close_window()
            self._end_leftovers()
            with socket.socket() as s:  # a port by number: with 0 Chrome tells the site that a program drives it, and Google then refuses the sign-in
                s.bind(("127.0.0.1", 0))
                port = s.getsockname()[1]
            p = self._start(f"--remote-debugging-port={port}", "--new-window", url)
            self._window, self._just_to_sign_in, page = p, True, None
            try:
                page = Page(websocket, self._target(p, port=port))
                yield page
            except (websocket.WebSocketException, OSError) as e:
                raise WindowClosed("The window was closed before you were signed in.") from e
            finally:
                self._window = None
                if page:
                    self._shut(p, page)
                elif p.poll() is None:
                    p.terminate()

    @contextmanager
    def page(self, patient: bool = False, keep: str = "", spare: bool = False):
        """A tab to read with, in a Chrome that shows no window and closes again afterwards.
        patient: it's for something in the background, which leaves a sign-in window alone. See `wanted`.
        spare: it takes its turn like anyone, but leaves a window the user has open alone: raises WindowOpen.
        keep: a name for the page, for whoever will want it again soon. If they set page.keep before they are done, it stays
        open for KEEP_SECONDS, and the next to ask by that name gets it as it was left, with page.kept true."""
        try:
            import websocket
        except ImportError:
            raise ChromeError("I'm missing a part I need for that. Run my setup again.") from None
        with self._turn(patient):
            if (patient or spare) and self._open_now():
                raise WindowOpen(OPEN_ALREADY)
            p, page = self._take(keep)
            if not page:
                self._close_window()
                p, url = self._launch()
            fine = False
            try:
                page = page or Page(websocket, url)
                page.keep = False
                yield page
                fine = True
            except (websocket.WebSocketException, OSError) as e:
                print(f"[chrome] {e.__class__.__name__}: {e}")
                raise ChromeError("My own Chrome stopped working just now. Open Chrome to check it's working.") from e
            finally:
                if fine and keep and page.keep:
                    self._kept = _Kept(keep, p, page, time.time() + KEEP_SECONDS)
                    timer = threading.Timer(KEEP_SECONDS, self._expire, [self._kept])
                    timer.daemon = True
                    timer.start()
                else:
                    self._shut(p, page)

    def _take(self, name: str) -> tuple:
        """The page kept by that name and its Chrome, if it still works. Any other is closed, as only one Chrome can run."""
        kept = self._kept
        if not kept:
            return None, None
        # By the clock too: the timer stands still while the PC sleeps.
        if name == kept.name and time.time() < kept.until and kept.process.poll() is None and kept.page.works():
            self._kept, kept.page.kept = None, True
            return kept.process, kept.page
        self._drop()
        return None, None

    def _drop(self):
        kept, self._kept = self._kept, None
        if kept:
            self._shut(kept.process, kept.page)

    def _expire(self, kept):
        with self._turn(patient=True):
            if self._kept is kept:
                self._drop()

    def let_go(self):
        """Close a page that was kept, as Jarvis is shutting down."""
        if self._lock.acquire(timeout=2):
            try:
                self._drop()
            finally:
                self._lock.release()

    @staticmethod
    def _shut(p: subprocess.Popen, page):
        if page:
            try:
                page.call("Browser.close")  # rather than killing it: a refreshed sign-in gets saved
            except Exception:
                pass
            page.ws.close()
        try:
            p.wait(8)
        except subprocess.TimeoutExpired:
            p.kill()

    @staticmethod
    def _target(p: subprocess.Popen, port_file: Path | None = None, port: int = 0) -> str:
        import urllib.request

        for _ in range(150):
            if p.poll() is not None:
                raise ChromeError(OPEN_ALREADY)
            try:
                port = port or int(port_file.read_text().split()[0])
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                with opener.open(f"http://127.0.0.1:{port}/json/list", timeout=5) as r:
                    pages = [t for t in json.load(r) if t.get("type") == "page"]
                if pages:
                    return pages[0]["webSocketDebuggerUrl"]
            except (OSError, ValueError, IndexError):
                pass
            time.sleep(0.1)
        raise ChromeError("My own Chrome didn't start. Check that Chrome opens on its own.")


class PageError(Exception):
    pass


def or_offline(said: str, undone: str = "") -> str:
    """What to say when a site didn't do as it should: `said`, unless there is no internet. A site that keeps itself in the browser
    opens without any, so opening it doesn't tell. undone: what hasn't happened, such as "nothing was sent"."""
    return said if online.reachable() else f"There's no internet just now{f', so {undone}' if undone else ''}. Ask me again once it's back."


@dataclass(eq=False)
class _Kept:
    name: str
    process: subprocess.Popen
    page: Page
    until: float


class _Disconnected(ChromeError):
    """A failed navigation, before anything on the page was touched."""


def visit(page, url):
    """Only for loading a list or inbox. No clicks, sign-ins, drafts or sends are replayed."""
    for again in (False, True):
        try:
            return page.go(url)
        except (_Disconnected, OSError) as e:
            if not isinstance(e, _Disconnected) and not slow_internet.transient(e):
                raise
            if again or not slow_internet.remaining(1):
                raise ChromeError(slow_internet.FAILED) from None


class Page:
    """One browser tab, over Chrome's DevTools protocol."""

    def __init__(self, websocket, url: str):
        self.ws = websocket.create_connection(url, timeout=30, suppress_origin=True, http_no_proxy=["127.0.0.1"])
        self._n = 0
        self.kept = self.keep = False  # see OwnChrome.page
        self.chooser = None  # the last box for choosing a file that the page asked for, with Page.setInterceptFileChooserDialog

    def works(self) -> bool:
        """Whether a page left open still answers, and is online."""
        try:
            self.ws.settimeout(8)  # it may be busy, still loading
            fine = self.eval("navigator.onLine")
            self.ws.settimeout(30)
            return bool(fine)
        except Exception as e:  # its Chrome is gone, or stuck
            print(f"[chrome] the page left open is no use any more: {e.__class__.__name__}")
            return False

    def call(self, method: str, **params) -> dict:
        # Some callers already set a shorter limit for this tab.
        previous = self.ws.gettimeout()
        try:
            return self._call(method, params, slow_internet.remaining(previous or 30))
        finally:
            self.ws.settimeout(previous)

    def _call(self, method, params, timeout):
        if not timeout:
            raise ChromeError(slow_internet.FAILED)
        end = time.monotonic() + timeout
        self.ws.settimeout(timeout)
        self._n += 1
        self.ws.send(json.dumps({"id": self._n, "method": method, "params": params}))
        while True:
            left = end - time.monotonic()
            if left <= 0:
                raise ChromeError(slow_internet.FAILED)
            self.ws.settimeout(left)
            m = json.loads(self.ws.recv())
            if m.get("method") == "Page.fileChooserOpened":
                self.chooser = m["params"]
            if m.get("id") == self._n:
                if "error" in m:
                    raise PageError(m["error"].get("message"))
                return m.get("result") or {}

    def go(self, url: str):
        got = self.call("Page.navigate", url=url)
        if error := got.get("errorText"):
            if re.search(r"ERR_(?:CONNECTION_(?:RESET|CLOSED|TIMED_OUT)|TIMED_OUT|EMPTY_RESPONSE|NETWORK_CHANGED|NAME_NOT_RESOLVED)", error):
                raise _Disconnected(slow_internet.FAILED)
            if url.startswith("file:"):
                raise ChromeError("The browser couldn't open the local copy. Check that local files can open in Chrome.")
            if "ERR_BLOCKED" in error:
                raise ChromeError("The browser blocked that page. Check the site's permissions.")
            if "ERR_CERT" in error:
                raise ChromeError("I couldn't verify the site. Check the address before continuing.")
            raise ChromeError(or_offline("I can't reach that site just now. Check the address."))
        for _ in range(100):
            try:
                if self.eval("location.href !== 'about:blank' && document.readyState !== 'loading'"):
                    if url.startswith(("https://", "http://")) and self.eval(r"/(?:wi-?fi|hotspot|captive portal|network login)/i.test(document.title) && !!document.querySelector('form')"):
                        raise ChromeError(slow_internet.SIGN_IN)
                    return
            except PageError:
                pass
            time.sleep(0.1)

    def eval(self, code: str):
        r = self.call("Runtime.evaluate", expression=code, awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in r:
            e = r["exceptionDetails"]
            raise PageError(((e.get("exception") or {}).get("description") or e.get("text") or "")[:400])
        return (r.get("result") or {}).get("value")




_made: dict[str, OwnChrome] = {}


def own_chrome(cfg) -> OwnChrome:
    """The one OwnChrome for this config, shared by everything that reads a site."""
    folder = Path(cfg.path(cfg.codex.get("workspace", "./workspace"))) / "chrome"
    return _made.setdefault(str(folder), OwnChrome(folder))


@atexit.register
def let_go():
    """Leave no hidden Chrome behind as Jarvis shuts down."""
    for chrome in _made.values():
        chrome.let_go()
