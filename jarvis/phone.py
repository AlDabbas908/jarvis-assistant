"""Talking to Jarvis from the user's own phone: "connect my phone".

He can do anything on this computer, so nobody else may ever reach him. What stands in the way, all of it checked for
every request, the page itself included:
- The phone has its own small server, on 127.0.0.1 only, and only once a phone was asked for. The HUD's server isn't
  reachable from outside at all.
- Tailscale (the user's private network) is the one way in. `tailscale serve` passes the page on over HTTPS, which a
  phone also needs before it lets a page use the microphone. It is never made public (Tailscale calls that Funnel).
- Being in the private network is not enough, as computers in it can be shared with other people: Tailscale says who
  is calling (it takes that header off anything that comes in with one), and it has to be the user's own account.
- Nor is that: a phone gets in with a key of its own, made when it opens the code on Jarvis's screen. A code works once,
  for ten minutes. Only a fingerprint of each key is kept. "Disconnect my phone" makes a phone's worthless at once.

An iPad is let in the same way ("connect my iPad"), next to the phone, and each can be locked out without the other. The page
is the same one: with room for it he is large, with the day and his jobs beside him (wall).

The phone sends words or a recording, with a photo if there is one (photo.py), and gets lines of JSON back as they come: what was heard, the answer, and his
voice in pieces. What to do with a request is main.py's (_phone_answers); this file is about who may ask, and carrying it."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import queue
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import numpy as np

from .hud import STATIC, TYPES
from .personality import normalize
from .phone_alerts import PhoneAlerts
from .phone_button import FILE as SHORTCUT, PhoneButton
from .phone_car import FILE as CAR_SHORTCUT, NAME as CAR_NAME, Car
from .photo import PhotoError
from .qr import qr
from .voice_out import StreamingSpeaker

PORT = 7788                      # on this computer only
OUTSIDE = (7443, 7444, 7445)     # in the private network, the first that is free. Not one Funnel can make public (443, 8443, 10000)
CODE_SECONDS, CODE_TRIES = 600, 5
ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # nothing that looks like something else
SAMPLE_RATE = 16000              # of the recordings the phone sends: 16 bit, one channel
MOST_SOUND = SAMPLE_RATE * 2 * 60
MOST_TEXT = 4000
MOST_PHOTO = 8_000_000           # characters of a request with a photo in it. Only a phone that is let in may send that much
AHEAD = 5.0                      # seconds of his voice the phone is given in advance
PAGES = {"/": "phone/index.html", "/phone.css": "phone/phone.css", "/phone.js": "phone/phone.js", "/mic.js": "phone/mic.js",
         "/icon.png": "phone/icon.png", "/sw.js": "phone/sw.js", "/markdown.js": "markdown.js", "/board.js": "board.js", "/needs.js": "needs.js", "/holo.js": "holo.js", "/friday.js": "friday.js", "/saira.woff2": "saira.woff2"}
GUARD = {"Content-Security-Policy": "default-src 'none'; script-src 'self'; worker-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; "
                                    "img-src 'self' data:; font-src 'self'; manifest-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
         "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"}

_PAD = r"i ?pad|tablet"
_PHONE = rf"(?:i ?phone|phone|mobile(?: phone)?|cell ?phone|{_PAD})"
PADS = ("iPad", "tablet")  # as device() names them
_MY = r"(?:my |this |another |a |the |a new |my new |a second |the other )"
_CONNECT = re.compile(rf"(?:please )?(?:connect|pair|link|add|set up|hook up)(?: up)? {_MY}?{_PHONE}(?: (?:to|with) (?:you|yourself|jarvis))?(?: please)?|"
                      rf"(?:(?:let me|i want to|i'd like to|can i|could i|how do i|how can i) )(?:talk to|speak to|use|reach) you (?:from|on|through|with|using|by) {_MY}?{_PHONE}|"
                      rf"(?:put|get) (?:yourself|jarvis) on {_MY}?{_PHONE}|(?:show(?: me)?|give me) (?:the |my |a )?(?:new )?{_PHONE} code")
_DISCONNECT = re.compile(rf"(?:please )?(?:disconnect|unpair|unlink|forget|remove|block|lock out|kick (?:off|out)) (?:my |the |all |every |all my |my old |my lost )*{_PHONE}s?(?: please)?|"
                         rf"(?:please )?(?:disconnect|unpair|unlink|lock out) (?:my )?{_PHONE} and (?:my )?{_PHONE}(?: please)?|"
                         rf"(?:i(?:'ve| have)? lost|someone (?:stole|has|took)) my {_PHONE}|my {_PHONE} (?:was|got|is|has been|'s been) (?:stolen|lost)")
_STATUS = re.compile(rf"(?:is|are) (?:my |any |the )?{_PHONE}s? (?:connected|paired|linked)(?: to you)?|(?:which|what) {_PHONE}s? (?:(?:is|are) (?:connected|paired|linked)(?: to you)?|can (?:reach|talk to|use) you)|"
                     rf"who can (?:reach|talk to) you from (?:a|their|my) {_PHONE}")


def meant(said: str) -> str:
    """Which kind of device `said` is about: "phone", "iPad" or "tablet", or "" for both kinds."""
    pad, phone = re.search(rf"\b(?:{_PAD})", said), re.search(r"phone|\bmobile", said)
    return "" if bool(pad) == bool(phone) else "phone" if phone else "tablet" if pad[0] == "tablet" else "iPad"


def is_pad(p: dict) -> bool:
    return p.get("name") in PADS


def _of(phones: list[dict], what: str) -> list[dict]:
    """Those of the kind meant(): a browser that didn't say what it is is of both kinds, so that nothing is left in by mistake."""
    return [p for p in phones if not what or is_pad(p) == (what != "phone") or p.get("name") == "browser"]


def _listed(phones: list[dict]) -> str:
    return " and ".join(f"your {name}" for name in dict.fromkeys(p["name"] for p in phones if not p.get("button")))  # the home screen app counts as another


class PhoneError(Exception):
    """Something is missing. The message is what he says, `steps` what goes on the display."""

    def __init__(self, said: str, steps: str = ""):
        super().__init__(said)
        self.steps = steps


class Tailscale:
    """The little that is asked of Tailscale's own program on this computer."""

    def __init__(self, run=None):
        self._run = run or self._really

    @staticmethod
    def program() -> str | None:
        there = [shutil.which("tailscale"), os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Tailscale", "tailscale.exe"),
                 "/Applications/Tailscale.app/Contents/MacOS/Tailscale", "/usr/local/bin/tailscale", "/opt/homebrew/bin/tailscale"]
        return next((p for p in there if p and os.path.isfile(p)), None)

    def _really(self, *args: str, timeout: float = 15) -> tuple[int, str]:
        exe = self.program()
        if not exe:
            raise PhoneError("I need Tailscale on this computer for that. It's free, and keeps me private to you. The steps are on my display.",
                             "1. Get Tailscale from tailscale.com/download, on this computer and on your phone\n"
                             "2. Sign in to it with the same account on both\n3. Say “connect my phone” again")
        try:
            done = subprocess.run([exe, *args], capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            return done.returncode, (done.stdout + (done.stderr if done.returncode else b"")).decode("utf-8", "replace")
        except subprocess.TimeoutExpired as e:  # it waits for something to be allowed on its website, and says where
            return 1, ((e.stdout or b"") + (e.stderr or b"")).decode("utf-8", "replace")
        except OSError as e:
            raise PhoneError("Tailscale didn't answer on this computer. Open it, then ask me again.") from e

    def _json(self, *args: str) -> dict:
        code, out = self._run(*args)
        try:
            got = json.loads(out or "{}") if code == 0 else None
        except ValueError:
            got = None
        if not isinstance(got, dict):
            raise PhoneError("Tailscale didn't answer on this computer. Open it, then ask me again.")
        return got

    def me(self) -> tuple[str, str]:
        """(this computer's name in the private network, the account it is signed in with)"""
        s = self._json("status", "--json")
        mine = s.get("Self") or {}
        name = str(mine.get("DNSName") or "").rstrip(".").lower()
        login = str(((s.get("User") or {}).get(str(mine.get("UserID"))) or {}).get("LoginName") or "").lower()
        if s.get("BackendState") != "Running" or not name or "@" not in login:
            raise PhoneError("Tailscale is switched off or signed out on this computer. Turn it on, then ask me again.")
        return name, login

    def serve(self, name: str, local: int) -> int:
        """Pass the phone's page on, to the private network only. Returns the port it is on there."""
        port, there = self._free(name, local)
        if not there:
            code, out = self._run("serve", "--bg", f"--https={port}", f"http://127.0.0.1:{local}")
            port, there = self._free(name, local)
            if code or not there:
                link = re.search(r"https://login\.tailscale\.com/\S+", out)
                raise PhoneError("Tailscale wants you to allow one thing first. It's on my display." if link else "Tailscale wouldn't let me set that up. What it said is on my display.",
                                 f"1. Open this in your browser and allow it: {link[0]}\n2. Say “connect my phone” again" if link else out.strip()[:600])
        return port

    def _free(self, name: str, local: int) -> tuple[int, bool]:
        """The port to use there, and whether it is passed on to us already."""
        s = self._json("serve", "status", "--json")
        web, public = s.get("Web") or {}, s.get("AllowFunnel") or {}
        free = None
        for port in OUTSIDE:
            at = f"{name}:{port}"
            to = [h.get("Proxy") for h in ((web.get(at) or {}).get("Handlers") or {}).values()]
            if public.get(at):
                continue
            if to == [f"http://127.0.0.1:{local}"]:
                return port, True
            if not to and str(port) not in (s.get("TCP") or {}) and free is None:
                free = port
        if free is None:
            raise PhoneError("Everything I could use in Tailscale is taken by something else on this computer.")
        return free, False

    def stop(self, port: int):
        self._run("serve", f"--https={port}", "off")


class PhoneSpeaker(StreamingSpeaker):
    """His voice, sent to the phone instead of played in the room."""

    far = True  # nobody is in front of this computer

    def __init__(self, inner):
        """inner: the speaker of this computer, which makes the sound."""
        super().__init__()
        self.inner = getattr(inner, "inner", inner)
        self.send = lambda line: None
        self.wanted = True           # the phone wants to hear him, and not only read
        self.gone = False            # it has hung up
        self.driving = False         # they asked in the car (phone_car.py)
        self.ahead = AHEAD
        self._until = 0.0            # when what it was given will have been played
        self.telling = None          # called with each line he says, when nothing else would show it
        self.can = isinstance(self.inner, StreamingSpeaker)
        self.muted = lambda: not self.heard()

    def heard(self) -> bool:
        return self.can and self.wanted and not self.gone

    def _made(self, sentence: str, pace: float):
        return self.inner._made(sentence, pace)

    def become(self, guise):
        self.inner.become(guise) if self.can else None

    def say(self, text, began=None, pace: float = 1.0):
        self.sample_rate = getattr(self.inner, "sample_rate", self.sample_rate)
        if self.telling and isinstance(text, str) and not self._stop.is_set():
            self.telling(text)
        super().say(text, began and (lambda s: (self.send({"partial": str(s)}), began(s))), pace)

    def _play(self, q: queue.Queue, left: list, began=None):
        while not self._stop.is_set():
            try:
                chunk = q.get(timeout=0.05)
            except queue.Empty:
                continue
            if chunk is None:
                return
            while time.time() < self._until - self.ahead and self.heard() and not self._stop.is_set():
                time.sleep(0.05)  # so "stop" and "go back a bit" know how far he has got
            if self._stop.is_set() or self.muted():
                continue
            self.now_saying, audio = chunk
            self.recent.append(self.now_saying)
            if began:
                began(self.now_saying)
            sound = (np.clip(np.ravel(audio), -1, 1) * 32767).astype("<i2")
            self._until = max(self._until, time.time()) + len(sound) / self.sample_rate
            self.send({"sound": base64.b64encode(sound.tobytes()).decode("ascii"), "rate": self.sample_rate})

    def new_turn(self, wanted: bool, ahead: float = AHEAD, driving: bool = False):
        self.wanted, self.gone, self._until, self.ahead, self.driving = wanted, False, 0.0, ahead, driving
        self.resume()


def _print_of(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


class Line(ThreadingHTTPServer):
    """Nothing else may share the port. Windows would let it, unless told not to."""
    allow_reuse_address, allow_reuse_port = os.name != "nt", False

    def server_bind(self):
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class Phone:
    def __init__(self, file: Path, user: str = "sir", name: str = "Jarvis", tailscale: Tailscale | None = None, clock=time.time, local: int = PORT):
        self.local = local                    # the port on this computer. 0: any that is free
        self.file, self.user, self.name, self.net, self.clock = file, user, name, tailscale or Tailscale(), clock
        self.stage = None
        self.bus = None
        self.speaker: PhoneSpeaker | None = None
        self.answer = None                    # answer(text or None, sound or None): does the request. Set by main
        self.can_hear = False                 # speech recognition is there
        self.photos = None                    # a Photos (photo.py), if he takes them. Set by main
        self.needs = None                     # a Needs (needs.py): their day, for the cards on the page. Set by main
        self.announce = lambda text: None
        self.did = lambda what, **how: None   # for the list of what he has done (deeds.py)
        self.log = None
        self.server: ThreadingHTTPServer | None = None
        self.host = self.login = ""
        self.port = 0
        self.phones: list[dict] = []
        self.said: list[dict] = []            # the conversation lately, for a phone that comes back to it
        self._n = int(time.time())            # so a phone that knew the last Jarvis takes this one's lines for new
        self._codes: dict[str, tuple[float, str]] = {}  # fingerprint of a code: (until when, the fingerprint of the phone it is for again, or "")
        self._tries = 0
        self._lock = threading.RLock()
        self._turn = threading.Lock()
        self._setting = threading.Lock()     # held while Tailscale is being told something
        self._now: queue.Queue | None = None  # where this moment's events go
        self._board: tuple = (None, None)     # the drawing the phone has, and how far (whiteboard)
        self.used_at = 0.0                    # when something was last asked from a phone, or done for it
        self.alerts = PhoneAlerts(self)       # what he says by himself, sent there when they are out
        self.button = PhoneButton(self)       # one press on the iPhone, through Apple's Shortcuts
        self.car = Car(self)                  # "Hey Siri, talk to Jarvis", in CarPlay
        self._load()

    # ---------- what is kept ----------
    def _load(self):
        try:
            d = json.loads(self.file.read_text(encoding="utf-8"))
            self.host, self.login, self.port = str(d["host"]), str(d["login"]), int(d["port"])
            self.phones = [p for p in d["phones"] if isinstance(p, dict) and re.fullmatch(r"[0-9a-f]{64}", str(p.get("key")))]
            self.alerts.load(d.get("alerts") or {})
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, KeyError) as e:
            self.phones = []
            print(f"(phone: {self.file.name} couldn't be read, so no phone is let in: {e})")

    def _save(self):
        self.file.parent.mkdir(parents=True, exist_ok=True)
        new = self.file.with_suffix(".new")
        new.write_text(json.dumps({"host": self.host, "login": self.login, "port": self.port, "phones": self.phones, "alerts": self.alerts.kept()}), encoding="utf-8")
        os.replace(new, self.file)

    # ---------- asked ----------
    def handle(self, text: str) -> str | None:
        """What to say to "connect my phone", "disconnect my phone" or "is my phone connected?". None if it is none of these."""
        t = normalize(text)
        if _CONNECT.fullmatch(t):
            return self.connect(meant(t) or "phone")
        if _DISCONNECT.fullmatch(t):
            return self.disconnect("" if meant(t) == "phone" and re.search(r"\b(?:all|every)\b", t) else meant(t))
        if _STATUS.fullmatch(t):
            return self.status("" if re.match(r"which|what|who|(?:is|are) any", t) else meant(t))
        return self.button.handle(text) or self.car.handle(text)

    def connect(self, what: str = "phone") -> str:
        if self.answer is None:
            return f"I can't take calls from {'an' if what == 'iPad' else 'a'} {what} the way I was started, {self.user}."
        try:
            with self._setting:
                self._set_up()
        except PhoneError as e:
            if e.steps and self.stage:
                self.stage.put_up(f"Your {what}", e.steps.replace("your phone", f"your {what}").replace("my phone", f"my {what}"))
            return f"{e}"
        code = self.new_code()
        link = f"https://{self.host}:{self.port}"
        if self.stage:
            self.stage.put_up(f"Your {what}", f"1. Turn on Tailscale on your {what}, signed in as {self.login}\n2. Point its camera at this and open the link\n\n"
                              f"Or go to {link} and type **{code[:5]} {code[5:]}**. It works once, for ten minutes.",
                              kind="phone", qr=qr(f"{link}/?pair={code}"), key="phone", private=True)
            return f"Turn on Tailscale on your {what}, {self.user}, then point its camera at the code on my display."
        print(f"Phone: open {link}/?pair={code}")
        return f"Turn on Tailscale on your {what}, {self.user}, then open the link in my window."

    def _set_up(self):
        host, login = self.net.me()
        with self._lock:
            if self.phones and (host, login) != (self.host, self.login):
                self.phones = []  # another account, or another name: what was let in before is not known here
            self.host, self.login = host, login
        self.listen()
        self.port = self.net.serve(host, self.local)
        self._save()

    def disconnect(self, what: str = "") -> str:
        """what: only the phones ("phone") or only the iPads ("iPad", "tablet"). Every one of them without it."""
        with self._lock:
            out, port = _of(self.phones, what), self.port
            self.phones, self._codes = [p for p in self.phones if p not in out], {}  # the codes too: one may be for what is locked out
            left = _listed(self.phones)
            if self.host:
                self._save()
        still = f" {left[:1].upper()}{left[1:]} still can." if left else ""
        called = what or "phone"
        if out or not left:
            if self.speaker:
                self.speaker.interrupt()
            if self.photos:
                self.photos.forget()
        if not left:
            self.close()
            if port:
                threading.Thread(target=self._leave, args=(port,), daemon=True).start()
        if not out:
            return f"No {called} can reach me, {self.user}.{still}"
        named = _listed(out) if not what else f"your {called}"
        self.did(f"disconnected {named}", why=f"say “connect my {called}” to let it back in")
        return f"Done, {self.user}. Your {called} can't reach me any more.{still}" if left else f"Done, {self.user}. {'No phone' if called == 'phone' else 'Nothing else'} can reach me any more."

    def _leave(self, port: int):
        try:
            with self._setting:
                if self.server is None and self.net._free(self.host, self.local) == (port, True):  # still ours, and no phone was connected since
                    self.net.stop(port)
        except PhoneError as e:
            print(f"(phone: {e})")

    def status(self, what: str = "") -> str:
        with self._lock:
            phones = [p for p in self.phones if not p.get("button")]
        mine, called = _of(phones, what), what or "phone"
        if not mine:
            return f"No, {self.user}. {f'Only {_listed(phones)}. ' if phones else ''}Say connect my {called} to change that."
        if self.server is None:
            return f"It's allowed in, {self.user}, but I can't be reached just now. Say connect my {called} to set it up again."
        return f"Yes, {self.user}, {_listed([*mine, *(p for p in phones if p not in mine)])}. Nobody else can reach me."

    # ---------- being let in ----------
    def new_code(self, again: str = "") -> str:
        """again: the fingerprint of a phone that is in already, whose home screen app counts as another browser. Each has one code at a time."""
        code = "".join(secrets.choice(ALPHABET) for _ in range(10))
        with self._lock:
            self._codes = {k: v for k, v in self._codes.items() if v[0] > self.clock() and v[1] != again}
            self._codes[_print_of(code)] = self.clock() + CODE_SECONDS, again
            self._tries = 0 if not again else self._tries
        return code

    def let_in(self, code: str, device: str) -> str | None:
        """A key for the phone that has this code, or None."""
        mark = _print_of(re.sub(r"[^A-Z0-9]", "", str(code).upper()))
        with self._lock:
            known = next((k for k in self._codes if hmac.compare_digest(k, mark)), None)
            until, again = self._codes.pop(known) if known else (0.0, "")
            if until <= self.clock():
                self._tries += 1
                if self._tries >= CODE_TRIES:
                    self._codes = {}
                return None
            if again:  # it is what the one that asked for the code is, whatever it says: a lost phone can't stay in as an iPad
                device = next((p["name"] for p in self.phones if p["key"] == again), device)
            key = secrets.token_urlsafe(32)
            self.phones.append({"key": _print_of(key), "name": device, "since": self.today()})
            self._save()
        if self.log:
            self.log.write("phone", let_in=device, again=bool(again))
        if not again:
            word = device if device in PADS else "phone"
            self.did(f"let your {device} reach me", why=f"say “disconnect my {word}” for that")
            if self.stage and (self.stage.card or {}).get("kind") == "phone":
                self.stage.put_up(f"Your {word}", f"Your {device} is connected. Say “disconnect my {word}” if you ever lose it.", key="phone")
            threading.Thread(target=self.announce, args=(f"Your {device} is connected, {self.user}.",), daemon=True).start()
        return key

    @staticmethod
    def today() -> str:
        return date.today().isoformat()

    bytes_of = staticmethod(base64.b64decode)

    def in_use(self, key: str):
        """This phone is the one in their hand: it goes last, where the alerts look first."""
        mark = _print_of(key)
        with self._lock:
            mark = next((p["button"] for p in self.phones if p["key"] == mark and p.get("button")), mark)  # its button was pressed
            mine = next((p for p in self.phones if p["key"] == mark), None)
            if mine and mine is not self.phones[-1]:
                self.phones = [*(p for p in self.phones if p is not mine), mine]
                self._save()

    def asked_from(self) -> float:
        """Until when what happened on this computer was a phone's doing."""
        return self.clock() if self._turn.locked() else self.used_at

    def knows(self, key: str, button: bool = False) -> bool:
        """button: whether it is the key of a phone's button, which is good for nothing else, and the page's isn't for that."""
        mark = _print_of(key)
        with self._lock:
            return any([hmac.compare_digest(p["key"], mark) and bool(p.get("button")) == button for p in self.phones])

    def from_user(self, headers) -> bool:
        """Whether Tailscale says this comes from the user's own account, over the private network, to our own page."""
        host = f"{self.host}:{self.port}"
        origin = headers.get("Origin")
        return bool(self.host and self.login and headers.get("Host", "").lower() == host
                    and headers.get_all("Tailscale-User-Login", []) and [x.strip().lower() for x in headers.get_all("Tailscale-User-Login", [])] == [self.login]
                    and headers.get("Tailscale-Funnel-Request") is None and (origin is None or origin.lower() == f"https://{host}"))

    # ---------- the conversation ----------
    def tap(self, event: str, data: dict):
        """Everything that happens on the bus: what is said goes to a phone that is waiting, and is kept for one that asks later."""
        kind = {"heard": "you", "reply": "him", "error": "fault"}.get(event)
        now = self._now
        if kind:
            with self._lock:
                self._n += 1
                line = {"n": self._n, "who": kind, "text": str(data.get("text") or data.get("message") or ""), "at": self.clock()}
                self.said = [*self.said, line][-40:]
            if now is not None:
                now.put({"said": line})
        elif now is not None and event == "partial":
            now.put({"partial": data.get("text", "")})
        elif now is not None and event == "stage" and (data.get("card") or {}).get("kind") == "board":
            card = data["card"]
            if card["key"] != self._board[0]:  # a new drawing, then how far he is with it
                now.put({"card": {k: card[k] for k in ("title", "text", "key", "scene", "steps", "at")}})
            elif (card["at"], card.get("over", False)) != self._board[1]:
                now.put({"board": {"key": card["key"], "at": card["at"], "over": card.get("over", False)}})
            self._board = card["key"], (card["at"], card.get("over", False))
        elif now is not None and event == "state":
            now.put({"state": data.get("state", "")})

    def turn(self, text: str | None, sound: bytes | None, wanted: bool, allowed=lambda: True, ahead: float = AHEAD, photo: bytes | None = None, driving: bool = False):
        """Deal with one request, giving what comes of it line by line. A blank line now and then finds out that the phone has gone."""
        self.speaker.interrupt()  # a new request cuts him off, as talking over him would
        out: queue.Queue = queue.Queue()
        hung_up = threading.Event()

        def work():
            with self._turn:
                before = self.stage.card if self.stage else None
                self._board = (before or {}).get("key"), None
                self.speaker.new_turn(wanted, ahead, driving)
                self.speaker.send, self._now = out.put, out
                self.speaker.gone = hung_up.is_set()
                try:
                    if not allowed():  # disconnected while it waited for its turn
                        return
                    if photo is not None:
                        try:
                            self.photos.take(photo)
                        except PhotoError:
                            return out.put({"said": {"n": 0, "who": "fault", "text": "I couldn't open that photo. Try another."}})
                    if self.photos:
                        self.photos.marks = []
                    self.answer(text, None if sound is None else np.frombuffer(sound, dtype="<i2").astype(np.float32) / 32768)
                    if self.photos and self.photos.marks:
                        out.put({"marks": self.photos.marks})
                    card = self.stage.card if self.stage else None
                    if card and card is not before and card.get("kind") not in ("phone", "reading", "board", "spending"):
                        small = self.stage.pictures.small(card) if card.get("kind") == "pictures" and self.stage.pictures else []
                        out.put({"card": {"title": card["title"], "text": card["text"], "to": card.get("to", ""), **({"pictures": small} if small else {}),
                                          **({"link": card["link"]} if card.get("link") else {})}})
                except Exception as e:  # main has said what it could
                    print(f"[error] phone: {e.__class__.__name__}: {e}")
                    out.put({"said": {"n": 0, "who": "fault", "text": "Something went wrong on my side."}})
                finally:
                    if self.photos:
                        self.photos.settle()
                    self.used_at = self.clock()
                    self._now, self.speaker.send = None, lambda line: None
                    out.put(None)
        threading.Thread(target=work, name="phone", daemon=True).start()
        try:
            while True:
                try:
                    line = out.get(timeout=5)
                except queue.Empty:
                    yield b"\n"
                    continue
                if line is None:
                    yield b'{"done": true}\n'
                    return
                yield json.dumps(line).encode("utf-8") + b"\n"
        except GeneratorExit:  # closed, as it hung up. His voice may be for another request by now
            hung_up.set()
            if self._now is out:
                self.speaker.gone = True
            raise

    # ---------- the server ----------
    def start(self):
        """As Jarvis starts: be there for the phones he knows."""
        if self.phones and self.answer is not None:
            try:
                self.listen()
            except PhoneError as e:
                print(f"Phone: {e}")
                return
            threading.Thread(target=self._see_to_it, daemon=True).start()

    def _see_to_it(self):
        """Tailscale may not be up yet when the computer has just started."""
        for wait in (0, 20, 60, 300, 900):
            time.sleep(wait)
            if self.server is None:
                return
            try:
                host, login = self.net.me()
                if (host, login) != (self.host, self.login):
                    print("Phone: Tailscale has another account or name on this computer now. Say \"connect my phone\" again.")
                    return self.close()
                port = self.net.serve(host, self.local)
                if port != self.port:
                    self.port = port
                    self._save()
                print(f"Your phone can reach me at https://{self.host}:{self.port}")
                return
            except PhoneError as e:
                print(f"(phone: {e})")

    def listen(self):
        if self.server is not None:
            return
        phone = self

        class Handler(BaseHTTPRequestHandler):
            timeout = 60

            def log_message(self, *a):
                pass

            def _head(self, code: int, ctype: str, length: int | None):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                if length is not None:
                    self.send_header("Content-Length", str(length))
                for k, v in GUARD.items():
                    self.send_header(k, v)
                self.end_headers()

            def _json(self, data, code=200):
                body = json.dumps(data).encode("utf-8")
                self._head(code, "application/json", len(body))
                self.wfile.write(body)

            def _key(self) -> str:
                kind, _, key = self.headers.get("Authorization", "").partition(" ")
                return key.strip() if kind == "Bearer" else ""

            def _known(self) -> bool:
                return phone.knows(self._key())

            def do_GET(self):
                at = urlsplit(self.path)
                if not phone.from_user(self.headers):
                    return self._json({"error": "not for you"}, 403)
                if at.path == "/api/state":
                    if not self._known():
                        return self._json({"error": "not connected"}, 401)
                    try:
                        after = int(parse_qs(at.query).get("after", ["0"])[0])
                    except ValueError:
                        after = 0
                    return self._json({**phone.picture(after, _print_of(self._key())), "button": phone.button.shown(_print_of(self._key())), "car": phone.car.shown(_print_of(self._key()))})
                if at.path == "/api/day":
                    if not self._known():
                        return self._json({"error": "not connected"}, 401)
                    return self._json({**(phone.needs.day() if phone.needs else {}), **(phone.wall() if parse_qs(at.query).get("wall") else {})})
                if at.path == "/api/voice":
                    sound = phone.button.voice(_print_of(self._key())) if phone.knows(self._key(), button=True) else None
                    if sound is None:
                        return self._json({"error": "nothing to hear"}, 404)
                    self._head(200, "audio/wav", len(sound))
                    return self.wfile.write(sound)
                if at.path == "/Jarvis.shortcut" and phone.button.there() or at.path == CAR_NAME and phone.car.there():
                    body = (CAR_SHORTCUT if at.path == CAR_NAME else SHORTCUT).read_bytes()
                    self._head(200, "application/octet-stream", len(body))
                    return self.wfile.write(body)
                if at.path == "/app.json":
                    return self._json({"name": phone.name, "short_name": phone.name, "display": "standalone", "start_url": "/", "background_color": "#04060b",
                                       "theme_color": "#04060b", "icons": [{"src": "/icon.png", "sizes": "512x512", "type": "image/png"}]})
                file = PAGES.get(at.path)
                if file is None:
                    return self._json({"error": "not found"}, 404)
                body = (STATIC / file).read_bytes()
                self._head(200, TYPES.get(Path(file).suffix, "image/png"), len(body))
                self.wfile.write(body)

            def do_POST(self):
                try:
                    length = int(self.headers.get("Content-Length", ""))
                except ValueError:
                    length = -1
                most = MOST_PHOTO if phone.photos and urlsplit(self.path).path == "/api/say" and phone.from_user(self.headers) and self._known() else MOST_SOUND
                if not 0 <= length <= most:
                    self.close_connection = True
                    return self._json({"error": "too long"}, 413)
                body = self.rfile.read(length)  # before any answer: Windows drops the connection otherwise
                if not phone.from_user(self.headers) or self.headers.get("Origin") is None:
                    return self._json({"error": "not for you"}, 403)
                path, sound = urlsplit(self.path).path, self.headers.get("Content-Type", "").startswith("application/octet-stream")
                try:
                    sent = {} if sound else json.loads(body or b"{}")
                except ValueError:
                    sent = None
                if not isinstance(sent, dict):
                    return self._json({"error": "not understood"}, 400)
                if path == "/api/pair":
                    key = phone.let_in(str(sent.get("code", ""))[:40], device(self.headers.get("User-Agent", ""), sent.get("device")))
                    return self._json({"key": key} if key else {"error": "wrong code"}, 200 if key else 401)
                if path == "/api/press":
                    key = self._key()
                    if not phone.knows(key, button=True):  # the shortcut says it out loud
                        return self._json({"error": "not connected", "say": "This button is no longer connected. Open Jarvis on your phone to set it up again.", "next": "end"}, 401)
                    phone.in_use(key)
                    text, mark, allowed = str(sent.get("text", "")).strip()[:MOST_TEXT], _print_of(key), lambda: phone.knows(key, button=True)
                    if phone.car.is_key(mark):
                        told = phone.car.press(text, mark, allowed, sent.get("next") == "wait")
                        try:
                            return self._json(told)
                        except OSError:
                            return phone.car.missed(told) if text else None
                    return self._json(phone.button.press(text, mark, allowed))
                if not self._known():
                    return self._json({"error": "not connected"}, 401)
                if path == "/api/button":
                    it = phone.car if sent.get("car") else phone.button
                    paste = it.new_key(_print_of(self._key())) if it.there() else None
                    return self._json({"paste": paste} if paste else {"error": "not there"}, 200 if paste else 404)
                if path == "/api/again":
                    return self._json({"code": phone.new_code(again=_print_of(self._key()))})
                if path == "/api/alerts":
                    ok = phone.alerts.allow(_print_of(self._key()), sent)
                    return self._json({"ok": True} if ok else {"error": "not understood"}, 200 if ok else 400)
                if path == "/api/skip":  # one of the things that need them, waved away
                    return self._json({"ok": bool(phone.needs) and phone.needs.skip(str(sent.get("key", "")))})
                if path == "/api/stop":
                    phone.hush()
                    return self._json({"ok": True})
                if path != "/api/say":
                    return self._json({"error": "not found"}, 404)
                text = None if sound else str(sent.get("text", "")).strip()[:MOST_TEXT]
                photo = None
                if not sound and sent.get("photo") and phone.photos:  # with one, a recording comes in the JSON too
                    try:
                        photo = base64.b64decode(str(sent["photo"]), validate=True)
                        if not text and sent.get("sound"):
                            sound, body = True, base64.b64decode(str(sent["sound"]), validate=True)
                    except ValueError:
                        return self._json({"error": "not understood"}, 400)
                    text = None if sound else text
                if not text and not (sound and SAMPLE_RATE // 5 < len(body) <= MOST_SOUND and len(body) % 2 == 0):
                    return self._json({"error": "nothing to say"}, 400)
                phone.in_use(self._key())
                self._head(200, "application/x-ndjson; charset=utf-8", None)
                lines = phone.turn(text, body if sound else None, self.headers.get("X-Voice") != "off", self._known, photo=photo)
                try:
                    for line in lines:
                        self.wfile.write(line)
                        self.wfile.flush()
                except OSError:  # it hung up. What was asked is still done, and the answer kept for when it is back
                    lines.close()

        try:
            self.server = Line(("127.0.0.1", self.local), Handler)
        except OSError as e:
            raise PhoneError("Something else on this computer is using the line my phone connection needs.") from e
        self.server.daemon_threads = True
        self.local = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, args=(0.05,), name="phone line", daemon=True).start()

    def wall(self) -> dict:
        """What a page with room for it shows beside him: "today" by the hour, his "jobs" and what he has "done" today."""
        out = {"today": self.needs.today() if self.needs else None, "jobs": [], "done": []}
        try:
            helpers, centre, task = getattr(self.stage, "helpers", None), getattr(self.stage, "centre", None), getattr(self.stage, "task", None)
            if task and task.get("state") in ("working", "waiting"):  # what he does on this computer's screen
                steps = task.get("steps") or []
                on = next((s["label"] for s in steps if s["state"] in ("doing", "waiting")), "Working")
                out["jobs"].append({"title": task.get("title") or "Working on it", "detail": "Waiting for you" if task["state"] == "waiting" else on, "state": "asking" if task["state"] == "waiting" else "running",
                                    "progress": (sum(s["state"] == "done" for s in steps) + 0.4) / len(steps) if steps else None})
            out["jobs"] += [{k: j[k] for k in ("title", "detail", "state", "progress")} for j in (helpers.snapshot() if helpers else [])]
            out["done"] = centre.done() if centre else []
        except Exception as e:  # the day is there all the same
            print(f"[phone] his jobs: {e.__class__.__name__}: {e}")
        return out

    def picture(self, after: int = 0, mark: str = "") -> dict:
        with self._lock:
            said = [line for line in self.said if line["n"] > after or after > self._n]
        return {"name": self.name, "said": said, "n": self._n, "now": self.clock(), "busy": self._turn.locked(), "hears": self.can_hear, "photos": self.photos is not None, "voice": bool(self.speaker and self.speaker.can),
                "character": getattr(self.bus, "character", "jarvis"), "alerts": self.alerts.offered(mark)}

    def hush(self):
        """The phone's stop button: his voice, and the mouse if he is using it."""
        if self.speaker:
            self.speaker.interrupt()
        self.stopped()

    stopped = staticmethod(lambda: None)  # set by main: hands off the mouse and keyboard

    def close(self):
        server, self.server = self.server, None
        if server:
            server.shutdown()
            server.server_close()


def device(agent: str, says=None) -> str:
    """says: what the page found out by itself, as an iPad's browser says that it is a Mac."""
    if says == "iPad" and "iPhone" not in agent and "Android" not in agent:
        return "iPad"
    if "Android" in agent and "Mobile" not in agent:
        return "tablet"
    return next((name for mark, name in (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "phone")) if mark in agent), "browser")


def make_phone(cfg, tailscale: Tailscale | None = None) -> Phone | None:
    """From `phone:` in config.yaml (on when it's missing, though nothing listens until a phone is connected). None when off."""
    p = cfg.raw.get("phone") or {}
    if not p.get("enabled", True):
        return None
    phone = Phone(cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_phone.json", cfg.raw.get("user_name", "sir"),
                  cfg.raw.get("assistant_name", "Jarvis"), tailscale)
    phone.alerts.words = bool(p.get("alert_text", True))
    return phone
