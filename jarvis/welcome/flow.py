"""The first-run setup itself: what its page can ask for, and what it shows. The page is in page/.

He leads: as a step opens he says what it is for (lines.py), opens what has to be signed in to one after another, sees by himself when
each is done, and the page moves on. How far they are is kept as they go, so closing the window halfway loses nothing.
"""
from __future__ import annotations

import importlib.util
import json
import re
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

from .. import release
from ..config import read_settings, save_settings
from ..interpreter import asked_for
from ..own_port import OwnPort
from . import choices, finish, folder, keep, kept, lines, places
from .accounts import ChatGPT, Claude
from .sound import Sound, open_settings

PAGE = Path(__file__).resolve().parent / "page"
FONT = Path(__file__).resolve().parent.parent / "hud" / "static" / "saira.woff2"
FILES = {"/": (PAGE / "index.html", "text/html; charset=utf-8"), "/setup.css": (PAGE / "setup.css", "text/css; charset=utf-8"),
         "/setup.js": (PAGE / "setup.js", "text/javascript; charset=utf-8"), "/saira.woff2": (FONT, "font/woff2")}
LEFT_SECONDS = 240  # without a word from the page for this long, its window was closed. A browser lets a hidden page look once a minute
BACK_SECONDS = 8    # how long a page left open takes to find him again
MAC = sys.platform == "darwin"
STEPS = ("you", "minds", "github", "uses", "places", "sound", "permissions", "ready")
LOOKING_SECONDS = 15  # how long pressing Start waits to hear whether ChatGPT and Claude are signed in
BREATH = 1.0       # seconds of quiet before he opens the next thing
TALKED_LONG = 9.0  # he isn't waited for longer than this
TRIES = 2          # how often he listens by himself, before they have to press for it


class _Server(OwnPort, ThreadingHTTPServer):
    """His setup's page, on the port his own page has afterwards."""


class Setup:
    """accounts: ChatGPT and Claude, one of which he needs. others: the rest they may sign in to."""

    def __init__(self, cfg, *, returning: bool = False, accounts=None, others=None, sound=None, open_window=None, mac: bool = MAC, mac_steps=None):
        self.cfg, self.returning, self.mac = cfg, returning, mac
        self.workspace = folder(cfg)
        self.accounts = [ChatGPT(), Claude()] if accounts is None else accounts
        self.others = _others(cfg, mac) if others is None else others
        self.every = [*self.accounts, *self.others]
        self.web_mail = any(isinstance(a, places.WebMail) for a in self.others)
        self.sound = sound or Sound(cfg)
        self._open_window = open_window or self._in_his_own
        self.window = None              # his own window, on Windows
        self.port = int((cfg.raw.get("hud") or {}).get("port", 7777))
        self.vaults = importlib.util.find_spec("jarvis.vault_maker") is not None  # made for them once he is running
        self.permissions = _permissions(mac_steps) if mac else []
        before = kept(self.workspace)
        self.answers = choices.clean(before.get("answers") or _as_set(cfg)) if before or read_settings() else choices.clean({"called": "sir"})
        halfway = {} if before.get("done") and not before.get("at") else before
        self.at = halfway["at"] if halfway.get("at") in STEPS else ""  # the step they are at
        self.passed = [k for k in halfway.get("passed") or [] if k in STEPS]
        self.skipped = set(halfway.get("skipped") or [])
        self.back = bool(self.at)       # until he has said that they carry on
        self.begun: set[str] = set()    # what was opened this time, and so is spoken of
        self.queue: list[str] = []      # what is opened next, one after another
        self.going = ""                 # what is open now
        self.tries = 0                  # how often he has listened by himself
        for a in self.others:           # a site can't tell without being opened
            if a.key in (before.get("connected") or []):
                a.state = "ready"
        self.over = threading.Event()   # finished, or given up on
        self.finished = False
        self.opened = self.seen = 0.0   # when the window was opened, and when its page last asked for anything
        self.server: ThreadingHTTPServer | None = None

    # ---------- the page ----------
    def shown(self) -> dict:
        self.seen = time.monotonic()
        return {"setup": True, "mac": self.mac, "accounts": {a.key: a.shown() for a in self.every}, "sound": self.sound.shown(), "finished": self.finished,
                "understood": self._understood(), "soon": self._should_listen(), "going": self.going, "queue": self.queue, "skipped": sorted(self.skipped),
                "permissions": [{"what": p["what"], "state": p["state"]} for p in self.permissions]}

    def first(self) -> dict:
        """What doesn't change while it is open."""
        return {**self.shown(), "answers": self.answers, "at": self.at, "passed": self.passed, "extras": choices.extras(self.mac, self.web_mail), "levels": list(choices.LEVELS),
                "vaults": self.vaults, "reports": importlib.util.find_spec("jarvis.reports") is not None, "version": (release.installed() or {}).get("version", "")}

    def do(self, what: str, sent: dict) -> dict:
        if "answers" in sent:
            self.answers = choices.clean(sent["answers"])
        account = next((a for a in self.every if a.key == sent.get("which")), None)
        if account and what == "connect":
            self._line_up([account.key], pressed=True)
        elif account and what == "cancel":
            self.queue, self.going = [], ""
            account.cancel()
        elif account and what == "later":
            self._later(account)
        elif account and what == "confirm":
            account.confirm()
        elif account and what == "code":
            account.code(str(sent.get("code") or ""))
        elif what == "together":
            wanted = sent.get("which") if isinstance(sent.get("which"), list) else []
            self._line_up([k for k in wanted if isinstance(k, str)])
        elif what == "at":
            self._arrive(str(sent.get("step")), sent.get("passed"))
        elif what == "say":
            self.sound.tell(self.sound.line)
        elif what == "quiet":
            self.sound.hush(bool(sent.get("quiet")))
        elif what == "hear":
            self.tries = TRIES
            self.sound.hear()
        elif what == "again":
            self.sound.again()
        elif what == "settings":
            open_settings(str(sent.get("page")))
        elif what == "browse":          # in their own browser, where they are signed in, and not in this window
            page = str((account.join if sent.get("page") == "join" else account.link) or "") if account else ""
            if page.startswith("https://"):
                webbrowser.open(page)
        elif what == "allow":
            self._allow()
        elif what == "keep":
            self._keep()
        elif what == "finish":
            return self.finish(sent.get("invitation") if sent.get("connect_friend") is True else None)
        else:
            return {"error": "unknown"}
        return self.shown()

    def _keep(self):
        """How far they are, so that closing the window loses nothing."""
        keep(self.workspace, answers=self.answers, at=self.at, passed=self.passed, skipped=sorted(self.skipped), connected=self._connected(), **self._installed())

    def _connected(self) -> list[str]:
        return [a.key for a in self.others if a.ready]

    def finish(self, invitation=None) -> dict:
        until = time.monotonic() + LOOKING_SECONDS  # one that isn't looked at yet would be switched off
        while any(a.state == "checking" for a in self.accounts) and time.monotonic() < until:
            time.sleep(0.05)
        ready = {a.key: a.ready or a.has_sign_in for a in self.accounts}
        if not any(ready.values()):
            return {**self.shown(), "error": "I need ChatGPT or Claude to think with. Sign in to one of them first."}
        answers = dict(self.answers)
        if answers["typed"] is False and self.sound.ears == "failed":
            answers["typed"] = True
        chosen = choices.settings(answers, ready["chatgpt"], ready["claude"], self.sound.changed)
        save_settings(choices.on_a_mac(chosen) if self.mac else chosen)
        self.at, self.passed, self.skipped = "", [], set()
        self._keep()
        left = choices.left_to_do({**answers, "typed": answers["typed"] or self.sound.mic == "none"}, self.mac, self.vaults, self._connected(), any(a.key == "github" and not a.ready for a in self.others), self.web_mail)
        if isinstance(invitation, str) and invitation:
            left["card"]["text"] += "\n\n" + self._friend(invitation)
        finish(self.cfg, answers, left)
        self.finished = True
        threading.Timer(0.8, self.over.set).start()  # once the page has been told
        if self.window and (self.cfg.raw.get("hud") or {}).get("fullscreen", True):  # his display opens in it
            threading.Thread(target=self.window.fill, args=(True,), daemon=True).start()
        return self.shown()

    def _friend(self, text: str) -> str:
        """Leave the handshake for normal startup. The pasted message never goes in setup.json."""
        from ..friends import make_friends

        try:
            friends = make_friends(self.cfg)
            if not friends:
                return "Connections with friends are switched off."
            given = friends.read(text)
            if given and not given["mine"]:
                friends.accept(given, given["name"] or "Guest")
                return "I'll let you know when your friend's Jarvis answers."
        except Exception:  # An unusable invitation or a missing dependency mustn't hold up setup.
            pass
        return "I couldn't use that invitation. Ask your friend for a new one, copy it and say “Use the invitation I copied.”"

    def _installed(self) -> dict:
        """Which tools the setup itself put on this computer, so that removing Jarvis can offer to take them too."""
        before = kept(self.workspace).get("installed") or []
        return {"installed": sorted({*before, *(a.key for a in self.accounts if a.installed_here)})}

    # ---------- leading ----------
    def _arrive(self, step: str, passed):
        if step not in STEPS:
            return
        self.at, self.tries = step, 0
        if isinstance(passed, list):
            self.passed = [k for k in STEPS if k in passed]
        self._keep()
        self.sound.tell(lines.step(step, self.answers["name"], self.back, {a.key: a.ready for a in self.every}, self.answers["typed"]))
        self.back = False

    def _line_up(self, wanted: list[str], pressed: bool = False):
        """Open these, one after another. pressed: by its own button, so at once, and again if it is connected already."""
        self.skipped -= set(wanted)
        for a in self.every:
            if a.key == self.going and a.key not in wanted:
                a.cancel()
        self.queue, self.going = [a.key for a in self.every if a.key in wanted and (pressed or not a.ready)], ""
        if pressed:
            self._next()

    def _next(self):
        self.going = self.queue.pop(0)
        self.begun.add(self.going)
        next(a for a in self.every if a.key == self.going).connect()

    def _later(self, account):
        self.skipped.add(account.key)
        self.begun.discard(account.key)
        self.queue = [k for k in self.queue if k != account.key]
        if self.going == account.key:
            self.going = ""
        account.cancel()
        self._keep()

    def _lead(self):
        """Watch what happens, say so, and go on to what comes next."""
        was, mic, talking, since = {a.key: a.state for a in self.every}, self.sound.mic, False, time.monotonic()
        while not self.over.wait(0.1):
            try:
                for a in self.every:
                    state, before = a.state, was[a.key]
                    was[a.key] = state
                    if state != before and a.key in self.begun:
                        self._changed(a, before)
                if self.sound.mic != mic:
                    mic = self.sound.mic
                    said = lines.DIFFERENT if mic == "heard" and not self._understood() else lines.heard(mic)
                    if said:
                        self.sound.tell(said)
                now = time.monotonic()
                if self.sound.saying != talking:
                    talking, since = self.sound.saying, now
                if now - since < (TALKED_LONG if talking else BREATH):
                    continue
                if self.queue and not self.going:
                    self._next()
                elif self._should_listen():
                    self.tries += 1
                    self.sound.hear()
            except Exception as e:  # a bug here must not leave the page without him
                print(f"[setup] {e.__class__.__name__}: {e}")

    def _changed(self, a, before: str):
        said = lines.account(a, before)
        if said:
            self.sound.tell(said)
        if a.ready:
            if self.going == a.key:
                self.going = ""
            self._keep()
            places.bring_back("Set up Jarvis")

    def _should_listen(self) -> bool:
        s = self.sound
        return self.at == "sound" and not self.answers["typed"] and s.ears == "ready" and s.voice != "loading" and s.mic in ("", "nothing") and self.tries < TRIES

    def _understood(self) -> bool:
        return self.sound.mic == "heard" and bool(re.search(r"jarvis|hear me", self.sound.heard, re.I))

    # ---------- macOS's questions ----------
    def _allow(self):
        def ask():
            for p in self.permissions:
                if p["state"] == "yes":
                    continue
                p["state"] = "asking"
                try:
                    p["state"] = "yes" if p["ask"]() else "no"
                except Exception as e:
                    print(f"[setup] {p['what']}: {e}")
                    p["state"] = "no"
        if not any(p["state"] == "asking" for p in self.permissions):
            threading.Thread(target=ask, daemon=True).start()

    # ---------- running ----------
    def run(self) -> bool:
        """Show it, until they have finished it (True) or closed it."""
        self.serve()
        url = f"http://127.0.0.1:{self.port}/"
        print(f"Jarvis's setup is open at {url}")
        threading.Thread(target=self._open, args=(url,), daemon=True).start()
        self.opened = time.monotonic()
        self.sound.start()
        for a in self.every:
            if not a.ready:
                a.look()
        threading.Thread(target=self._lead, daemon=True, name="setup").start()
        try:
            self.sound.work(self._is_over)
        finally:
            self.over.set()
            for a in self.every:
                a.close()
            self.sound.close()
            self.server.shutdown()
            self.server.server_close()
        if not self.finished:
            print("The setup was closed before the end. Start Jarvis again to carry on with it.")
        return self.finished

    def _is_over(self) -> bool:
        busy = any(a.state in ("installing", "waiting") for a in self.every)
        return self.over.is_set() or (not busy and time.monotonic() - max(self.seen, self.opened) > LEFT_SECONDS)

    def _open(self, url: str):
        until = time.monotonic() + (BACK_SECONDS if self.returning else 0)
        while time.monotonic() < until:
            if self.seen:
                return
            time.sleep(0.2)
        self._open_window(url)

    def _in_his_own(self, url: str):
        """On Windows, the window he will have once he is running, but not filling the screen: sign-in pages open beside it. In the user's own
        browser it could be hidden, as Edge covers everything with its own welcome when it is opened for the first time."""
        from ..hud import browsers, open_app_window
        from ..hud.window import AppWindow

        if sys.platform == "win32":
            window = AppWindow(SimpleNamespace(publish=lambda *a, **k: None), self.workspace / "window", fullscreen=False, browsers=browsers)
            if window.open(url):
                self.window = window
                return
        open_app_window(url)

    def serve(self):
        setup = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code: int, body: bytes, kind: str = "application/json"):
                self.send_response(code)
                for name, value in (("Content-Type", kind), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"), ("X-Frame-Options", "DENY"),
                                    ("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'")):
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(body)

            def _trusted(self, changing: bool) -> bool:
                """Only the setup's own page on this computer, as for his display (hud.Hud). Whatever changes something has to say
                where it comes from: a program is installed from here."""
                from ..hud import is_local

                origin = self.headers.get("Origin") or ""
                return is_local(self.headers.get("Host", ""), setup.port) and \
                    (is_local(origin[7:], setup.port) and origin.startswith("http://") if origin or changing else True)

            def do_GET(self):
                if not self._trusted(False):
                    return self._send(403, b"forbidden", "text/plain")
                path = self.path.split("?")[0]
                if path == "/api/setup":
                    return self._send(200, json.dumps(setup.shown()).encode())
                if path == "/api/setup/first":
                    return self._send(200, json.dumps(setup.first()).encode())
                if path == "/api/info":  # his display, left open since before: it loads again when its page has changed
                    return self._send(200, b'{"page": "setup", "setup": true}')
                file, kind = FILES.get(path, (None, ""))
                return self._send(200, file.read_bytes(), kind) if file else self._send(404, b"not found", "text/plain")

            def do_POST(self):
                try:
                    length = max(0, min(int(self.headers.get("Content-Length", 0)), 20_000))
                except ValueError:
                    length = 0
                body = self.rfile.read(length)
                if self.path != "/api/setup":
                    return self._send(404, b"not found", "text/plain")
                if not self._trusted(True):
                    return self._send(403, b"forbidden", "text/plain")
                try:
                    sent = json.loads(body or b"{}")
                except ValueError:
                    sent = {}
                sent = sent if isinstance(sent, dict) else {}
                self._send(200, json.dumps(setup.do(str(sent.get("do") or ""), sent)).encode())

        self.server = _Server(("127.0.0.1", self.port), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True, name="setup page").start()


def _others(cfg, mac: bool) -> list:
    from ..own_chrome import own_chrome

    found = places.make(own_chrome(cfg), mac)
    if importlib.util.find_spec("jarvis.welcome.github"):
        from .github import account

        github = account(cfg)  # None where this copy can't sign anyone in
        if github:
            github.join = "https://github.com/signup"
            found.insert(0, github)
    return found


def _permissions(steps=None) -> list[dict]:
    if steps is None:
        from ..mac.setup import STEPS as steps
    return [{"what": what[:1].upper() + what[1:], "ask": ask, "state": "ask"} for what, ask in steps]


def _as_set(cfg) -> dict:
    """The answers that would give the settings he has now, for someone whose setup.json is gone."""
    raw = cfg.raw

    def on(section: str, key: str = "enabled") -> bool:
        return bool((raw.get(section) or {}).get(key, True))
    level = str((raw.get("quiz") or {}).get("level") or "")
    called = str(raw.get("user_name") or "")
    return {"name": raw.get("user_real_name"), "called": called, "level": level, "country": (raw.get("messages") or {}).get("country_code"),
            "extras": {"email": on("actions", "outlook") and on("actions", "email"), "whatsapp": on("messages") and on("messages", "whatsapp"),
                       "discord": on("messages") and on("messages", "discord"), "spotify": not raw.get("not_used"), "toddle": on("toddle"),
                       "arabic": on("arabic"), **dict.fromkeys(asked_for(raw.get("languages") or {}), True)},
            "typed": (raw.get("voice") or {}).get("input_mode") == "text"}


def run(cfg, returning: bool = False) -> bool:
    return Setup(cfg, returning=returning).run()
