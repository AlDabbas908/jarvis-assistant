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

The phone sends words or a recording, with photos if there are any (photo.py), and gets lines of JSON back as they come: what was heard, the answer, and his
voice in pieces. What to do with a request is main.py's (_phone_answers); this file is about who may ask, and carrying it."""
from __future__ import annotations

import base64
import functools
import gzip
import hashlib
import hmac
import json
import math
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
from contextvars import ContextVar
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import numpy as np

from . import failures
from . import unreadable
from .request_words import after_preface
from . import phone_buttons, phone_places
from .holo_table import angle
from .hud import STATIC, TYPES, PageServer
from .personality import normalize
from . import phone_share
from .phone_alerts import PhoneAlerts
from .phone_button import FILE as SHORTCUT, OTHERS, SHOWN_FOR, PhoneButton, kind, supports
from .phone_outbox import Answer, Outbox, page_reply, shown, valid_id
from .phone_car import FILE as CAR_SHORTCUT, NAME as CAR_NAME, Car
from .phone_files import PhoneFiles
from .phone_watch import FILE as WATCH_SHORTCUT, NAME as WATCH_NAME, Watch
from .photo import MOST_PHOTOS, PhotoError
from .voice_out import StreamingSpeaker

_live_turn = ContextVar("phone_turn", default=None)

PORT = 7788                      # on this computer only
OUTSIDE = (7443, 7444, 7445)     # in the private network, the first that is free. Not one Funnel can make public (443, 8443, 10000)
CODE_SECONDS, CODE_TRIES = 600, 5
ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # nothing that looks like something else
SAMPLE_RATE = 16000              # of the recordings the phone sends: 16 bit, one channel
MOST_SOUND = SAMPLE_RATE * 2 * 60
MOST_TEXT = 20_000               # letters of one request. The page takes no more than that either
MOST_PHOTO = 40_000_000          # characters of a request with photos in it, up to a dozen. Only a phone that is let in may send that much
LOOK_AGAIN = 300                 # seconds between looks at whether Tailscale still passes the page on
NEAR = 20.0                      # seconds an open page waits for news before it asks again
TURN_WAIT = 120.0  # maximum age of a request still waiting to start
AHEAD = 5.0                      # seconds of his voice the phone is given in advance
PAGES = {"/buttons.js": "phone/buttons.js", "/lesson.js": "phone/lesson.js", "/": "phone/index.html", "/phone.css": "phone/phone.css", "/phone.js": "phone/phone.js", "/outbox.js": "phone/outbox.js", "/mic.js": "phone/mic.js",
         "/table.js": "phone/table.js", "/table.css": "phone/table.css", "/sketch.js": "phone/sketch.js", "/sketch.css": "phone/sketch.css", "/scan.js": "phone/scan.js", "/scan.css": "phone/scan.css", "/remote.js": "phone/remote.js", "/remote.css": "phone/remote.css", "/party.js": "phone/party.js", "/party.css": "phone/party.css", "/solid.js": "solid.js",
         "/icon.png": "phone/icon.png", "/sw.js": "phone/sw.js", "/markdown.js": "markdown.js", "/board.js": "board.js", "/needs.js": "needs.js", "/holo.js": "holo.js", "/track.js": "phone/track.js", "/vision.js": "phone/vision.js", "/vision.css": "phone/vision.css", "/friday.js": "friday.js", "/own.js": "own.js", "/saira.woff2": "saira.woff2"}
GUARD = {"Content-Security-Policy": "default-src 'none'; script-src 'self'; worker-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; "
                                    "img-src 'self' data:; media-src 'self' blob:; font-src 'self'; manifest-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
         "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"}

_PAD = r"i ?pad|tablet"
_PHONE = rf"(?:i ?phone|phone|mobile(?: phone)?|cell ?phone|{_PAD})"
PADS = ("iPad", "tablet")  # as device() names them
_MY = r"(?:my |this |another |a |the |a new |my new |a second |the other )"
_CONNECT = re.compile(rf"(?:please )?(?:connect|pair|link|add|set up|hook up)(?: up)? {_MY}?{_PHONE}(?: (?:to|with) (?:you|yourself|jarvis))?(?: please)?|"
                      rf"(?:(?:let me|i want to|i'd like to|can i|could i|how do i|how can i) )(?:talk to|speak to|use|reach) you (?:from|on|through|with|using|by) {_MY}?{_PHONE}|"
                      rf"(?:put|get) (?:yourself|jarvis) on {_MY}?{_PHONE}|(?:show(?: me)?|give me) (?:the |my |a )?(?:new )?{_PHONE} code|"
                      rf"(?:(?:please|can you|could you|will you|help me(?: to)?|i want to|i need to|i'd like to|let's|how do i|how can i) )*(?:(?:do|start|begin)(?: with)? )?(?:the first step (?:of|in|to|for) )?"
                      rf"(?:(?:connect|pair|link|set up|hook up)|(?:connecting|pairing|linking|setting up)) {_MY}?{_PHONE}(?: (?:to|with) (?:you|yourself|jarvis))?(?: for me)?(?: please)?|"
                      rf"(?:(?:please|can you|could you|help me(?: to)?|how do i) )*(?:set up|connect|link) (?:my )?tailscale(?: (?:on|with|to|for) {_MY}?{_PHONE})?(?: for me)?(?: please)?")
_TROUBLE = re.compile(rf"(?:(?:help|please|why|how come|still) )*(?:(?:my |the )?{_PHONE} (?:still )?"
                      rf"(?:won't|wont|will not|can't|cant|cannot|doesn't|doesnt|does not|fails to|isn't|is not) (?:connect|connecting|pair|pairing|reach (?:you|jarvis))|"
                      rf"(?:i (?:can't|cant|cannot)|i'm having trouble) (?:connect|connecting|pair|pairing) (?:my |the )?{_PHONE}|"
                      rf"(?:won't|doesn't|can't) my {_PHONE} (?:connect|pair)|(?:fix|troubleshoot|check) (?:my |the )?{_PHONE} connection)"
                      rf"(?: to (?:you|jarvis))?(?: again| please| for some reason)?")
_DISCONNECT = re.compile(rf"(?:please )?(?:disconnect|unpair|unlink|forget|remove|block|lock out|kick (?:off|out)) (?:my |the |all |every |all my |my old |my lost )*{_PHONE}s?(?: please)?|"
                         rf"(?:please )?(?:disconnect|unpair|unlink|lock out) (?:my )?{_PHONE} and (?:my )?{_PHONE}(?: please)?|"
                         rf"(?:i(?:'ve| have)? lost|someone (?:stole|has|took)) my {_PHONE}|my {_PHONE} (?:was|got|is|has been|'s been) (?:stolen|lost)")
_STATUS = re.compile(rf"(?:is|are) (?:my |any |the )?{_PHONE}s? (?:connected|paired|linked)(?: to you)?|(?:which|what) {_PHONE}s? (?:(?:is|are) (?:connected|paired|linked)(?: to you)?|can (?:reach|talk to|use) you)|"
                     rf"who can (?:reach|talk to) you from (?:a|their|my) {_PHONE}")
_LEFT = re.compile(rf"(?:what(?:'s| is| else is)? (?:(?:still )?(?:left|missing)(?: to (?:set up|do))?|not set up(?: yet)?)|what (?:else )?(?:can|should|do) i (?:still )?(?:need to )?set up|finish setting up)"
                   rf"(?: (?:on|for|with))? (?:my |the )?{_PHONE}")
_TO_DO = {"alerts": "alerts", "button": "the one-press button", "car": "the car", "watch": "your watch", "share": "Send to Jarvis", "place": "places"}
_OWN_PHONES = {"iOS", "android"}  # as Tailscale names a phone's system, an iPad's too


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

    def __init__(self, said: str, steps: str = "", app: str = ""):
        super().__init__(said)
        self.steps, self.app = steps, app  # app: the program that isn't here, which he can offer to install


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
            raise PhoneError("I need Tailscale on this computer for that. Follow the steps on my display.",
                             "1. Get Tailscale from tailscale.com/download, on this computer and on your phone\n"
                             "2. Sign in to it with the same account on both\n3. Say “connect my phone” again", app="Tailscale")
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

    def status(self) -> dict:
        return self._json("status", "--json")

    def turn_on(self):
        # Never reset the user's options or follow a sign-in URL on their behalf.
        self._run("up", timeout=8)

    @staticmethod
    def identity(s: dict) -> tuple[str, str]:
        mine = s.get("Self") or {}
        name = str(mine.get("DNSName") or "").rstrip(".").lower()
        login = str(((s.get("User") or {}).get(str(mine.get("UserID"))) or {}).get("LoginName") or "").lower()
        return name, login

    def me(self, status=None) -> tuple[str, str]:
        """(this computer's name in the private network, the account it is signed in with)"""
        s = self.status() if status is None else status
        name, login = self.identity(s)
        if s.get("BackendState") == "NeedsLogin":
            raise PhoneError("Tailscale is signed out on this computer. Open it and sign in with the account that's on your phone, then ask me again.")
        if s.get("BackendState") == "NeedsMachineAuth":
            raise PhoneError("Tailscale is waiting for this computer to be approved. Ask your account manager to approve it.",
                             "Check this computer at https://login.tailscale.com/admin/machines")
        if s.get("BackendState") != "Running" or not name or "@" not in login:
            raise PhoneError("Tailscale is switched off or signed out on this computer. Turn it on, then ask me again.")
        return name, login

    @staticmethod
    def mobiles(s: dict) -> list | None:
        """Only this user's devices. Tailscale may leave the list out, or report an iPad as iOS too."""
        peers, mine = s.get("Peer"), (s.get("Self") or {}).get("UserID")
        if not isinstance(peers, dict) or mine is None:
            return None
        return [p for p in peers.values() if isinstance(p, dict) and p.get("UserID") == mine and p.get("OS") in _OWN_PHONES]

    def phones_on(self, status=None) -> bool | None:
        """Whether a phone or iPad of the user's own account is in the private network and switched on. None when Tailscale doesn't say."""
        devices = self.mobiles(self.status() if status is None else status)
        return None if devices is None else any(p.get("Online") is True for p in devices)

    def names_on(self, status=None) -> bool:
        """Whether computers in the private network can be opened by name, as the phone does. True when Tailscale doesn't say."""
        s = self.status() if status is None else status
        return (s.get("CurrentTailnet") or {}).get("MagicDNSEnabled") is not False

    def serve(self, name: str, local: int) -> int:
        """Pass the phone's page on, to the private network only. Returns the port it is on there."""
        port, there = self._free(name, local)
        if not there:
            code, out = self._run("serve", "--bg", f"--https={port}", f"http://127.0.0.1:{local}")
            port, there = self._free(name, local)
            if code or not there:
                link = re.search(r"https://login\.tailscale\.com/\S+", out)
                if link:
                    raise PhoneError("Tailscale needs permission. Use the link on my display to allow private access.", f"Allow private access at {link[0]}")
                raise PhoneError("Tailscale couldn't share my private page. Check Tailscale on this computer.")
        return port

    def _free(self, name: str, local: int) -> tuple[int, bool]:
        """The port to use there, and whether it is passed on to us already."""
        s = self._json("serve", "status", "--json")
        web, public, tcp = s.get("Web") or {}, s.get("AllowFunnel") or {}, s.get("TCP") or {}
        free = None
        for port in OUTSIDE:
            at = f"{name}:{port}"
            handlers = (web.get(at) or {}).get("Handlers") or {}
            if public.get(at):
                continue
            https = (tcp.get(str(port)) or {}).get("HTTPS")
            if https and list(handlers) == ["/"] and handlers["/"].get("Proxy") == f"http://127.0.0.1:{local}":
                return port, True
            if at not in web and str(port) not in tcp and free is None:
                free = port
        if free is None:
            raise PhoneError("My private connections are all in use. Check whether Jarvis is already open.",
                             "All private Tailscale ports from 7443 to 7445 are occupied.")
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
        self.wrist = False           # they asked from their watch (phone_watch.py)
        self.plays = False           # the page asked, which can play a recording by itself (podcast.py)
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

    def new_turn(self, wanted: bool, ahead: float = AHEAD, driving: bool = False, plays: bool = False, two: bool = False, wrist: bool = False):
        """two: it was recorded while he interpreted between two people, so it is never a request (between.py)."""
        self.wanted, self.gone, self._until, self.ahead, self.driving, self.plays, self.two, self.wrist = wanted, False, 0.0, ahead, driving, plays, two, wrist
        self.resume()


@functools.lru_cache(maxsize=64)
def _file(name: str, _changed: float) -> tuple[bytes, bytes, str]:
    """One of the page's files: as it is, packed ("" when that saves nothing), and its mark, by which a phone knows whether it has it already."""
    body = (STATIC / name).read_bytes()
    packed = gzip.compress(body, mtime=0) if not name.endswith((".png", ".woff2")) else b""
    return body, packed, f'"{hashlib.sha256(body).hexdigest()[:20]}"'


def _print_of(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


class Line(PageServer):
    """Nothing else may share the port. Windows would let it, unless told not to."""
    allow_reuse_address, allow_reuse_port = os.name != "nt", False
    # The page asks for all its files at once, and Windows refuses whoever doesn't fit in the queue, which is 5 unless told otherwise (see hud.Server).
    request_queue_size = 64

    def server_bind(self):
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class Phone:
    def __init__(self, file: Path, user: str = "sir", name: str = "Jarvis", tailscale: Tailscale | None = None, clock=time.time, local: int = PORT, *, places_path=None):
        self.local = local                    # the port on this computer. 0: any that is free
        self.file, self.user, self.name, self.net, self.clock = file, user, name, tailscale or Tailscale(), clock
        self.stage = None
        self.bus = None
        self.speaker: PhoneSpeaker | None = None
        self.answer = None                    # answer(text or None, sound or None): does the request. Set by main
        self.between = lambda: []             # the languages of two people he interprets between on the phone (between.py). Set by main
        self.lessons = None
        self.can_start_lesson = lambda: True
        self.can_hear = False                 # speech recognition is there
        self.photos = None                    # a Photos (photo.py), if he takes them. Set by main
        self.vision = None                    # a Vision (vision.py), if he may look through its camera. Set by main
        self.scan = None                      # a Scanner (scan.py), for films of real things. Set by main
        self.sketches = None                  # a Sketches (sketch.py), for what they draw on the page. Set by main
        self.episodes = None                  # a Podcasts (podcast.py): what the page can play by itself. Set by main
        self.live_show = None                 # read-only presentation clock, set by Brain
        self.guest = None  # only a previously paired mobile page may end a visit
        self.guard = None                     # a Guard (guard.py), for the photo of who touched the computer. Set by Brain
        self.needs = None                     # a Needs (needs.py): their day, for the cards on the page. Set by main
        self.remote = None                    # a Remote (phone_remote.py): this computer's mouse and keyboard, from the page. Set by Brain
        self.table = None                     # a HoloTable (holo_table.py): an iPad as a table with things of light on it. Set by the Brain
        self.install = None                   # install(name, why, after): asks whether to put a program on that is missing here (app_manager.py). Set by Brain
        self.announce = lambda text: None
        self.did = lambda what, **how: None   # for the list of what he has done (deeds.py)
        self.log = None
        self.record = None
        self.server: ThreadingHTTPServer | None = None
        self.host = self.login = ""
        self.port = 0
        self.phones: list[dict] = []
        self.said: list[dict] = []            # the conversation lately, for a phone that comes back to it
        self._n = int(time.time())            # so a phone that knew the last Jarvis takes this one's lines for new
        self._checking = None  # the device on the current connection card, for “check again”
        self._list_asked = float("-inf")      # when "what's left to set up on my phone" was asked
        self._codes: dict[str, tuple[float, str]] = {}  # fingerprint of a code: (until when, the fingerprint of the phone it is for again, or "")
        self._tries = 0
        self._lock = threading.RLock()
        self._turn = threading.Lock()
        self._waiting: dict[queue.Queue, str] = {}  # replies waiting for a turn, by the phone that asked
        self._kept_up = False                # whether a thread sees to it that Tailscale passes the page on
        self._setting = threading.Lock()     # held while Tailscale is being told something
        self._now: queue.Queue | None = None  # where this moment's events go
        self._board: tuple = (None, None)     # the drawing the phone has, and how far (whiteboard)
        self._solid: tuple = (None, None)     # the thing in 3D that it has, and how that stands (solids)
        self.used_at = 0.0                    # when something was last asked from a phone, or done for it
        self.follow = None                    # a Follow (follow.py): which screen he is on. Set by brain
        self.house = None                     # a HouseParty (house_party.py). Set by brain
        self.seen: dict[str, float] = {}      # by a phone's fingerprint: when its page was last open
        self._open: dict[str, int] = {}       # and how many of its pages are waiting for news just now
        self._shut: set[str] = set()          # those whose page has said that it was put away
        self._stirred, self._stirs = threading.Condition(), 0
        self.alerts = PhoneAlerts(self)       # what he says by himself, sent there when they are out
        self.button = PhoneButton(self)       # one press on the iPhone, through Apple's Shortcuts
        self.car = Car(self)                  # "Hey Siri, talk to Jarvis", in CarPlay
        self.share = phone_share.PhoneShare(self)
        self.places = phone_places.Places(self, places_path)
        self.watch = Watch(self)              # "Hey Siri, ask Jarvis", on an Apple Watch
        self.files = PhoneFiles(self)
        self.signing = None  # keeps the signature drawn on the page (sign_it.py), set by the brain
        self.buttons = phone_buttons.Buttons(self)
        self.outbox = Outbox(self)
        self.pending = lambda: None
        self._load()

    # ---------- what is kept ----------
    def _load(self):
        try:
            d = json.loads(self.file.read_text(encoding="utf-8"))
            phones, alerts = d["phones"], d.get("alerts", {})
            if not isinstance(phones, list) or not isinstance(d["host"], str) or not isinstance(d["login"], str) or type(d["port"]) is not int:
                raise ValueError
            if type(alerts.get("on", True)) is not bool or not isinstance(alerts.get("off", []), list):
                raise ValueError
            if not all(isinstance(p, dict) and isinstance(p.get("name"), str) and isinstance(p.get("key"), str)
                       and re.fullmatch(r"[0-9a-f]{64}", p["key"]) for p in phones):
                raise ValueError
            pages = {p["key"]: p["name"] for p in phones if "button" not in p}
            if len({p["key"] for p in phones}) != len(phones):
                raise ValueError
            for p in phones:
                # A broken shortcut must never turn into a page key, or a place key into a general shortcut.
                flags = [k for k in OTHERS if k in p]
                if flags and ("button" not in p or len(flags) != 1 or p[flags[0]] is not True):
                    raise ValueError
                if "button" in p and pages.get(p["button"]) != p["name"]:
                    raise ValueError
            self.alerts.load(alerts)
            self.host, self.login, self.port = d["host"], d["login"], d["port"]
            self.phones = phones
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
            self.phones = []
            unreadable.keep(self.file, move=True)
            print("I couldn't read the phone settings, so no phone is let in. Set up your phone again here.")

    def _save(self):
        phone_places.save_private(self.file, {"host": self.host, "login": self.login, "port": self.port,
                                             "phones": self.phones, "alerts": self.alerts.kept()})

    # ---------- asked ----------
    def handle(self, text: str, confirm=None) -> str | None:
        """What to say to "connect my phone", "disconnect my phone" or "is my phone connected?". None if it is none of these."""
        t = normalize(text.replace("’", "'"))
        trouble = _TROUBLE.fullmatch(after_preface(t))
        if _CONNECT.fullmatch(t) or trouble:
            return self.connect(meant(t) or "phone", confirm=confirm, trouble=bool(trouble))
        if t in ("check again", "check it again") and self._checking and self.stage and (self.stage.card or {}).get("key") == "phone":
            what, until = self._checking
            if self.clock() < until:
                return self.connect(what, confirm=confirm, trouble=True)
        if t == "what if my phone loses connection":
            return ("I'll keep trying with the same request number. Tap Cancel to stop retries. "
                    "Keep the page open for photos and recordings. If I asked a question, answer it live.")
        if re.fullmatch(r"(?:(?:please|can you|could you|would you) )*(?:how does (?:my |the )?phone out ?box work|"
                        r"(?:what(?:'s| is)|explain|tell me about) (?:my |the )?phone out ?box|"
                        r"(?:my |the )?phone out ?box how does (?:it|that) work)(?: again)?(?: please)?", after_preface(t)):
            return ("Open my paired page once online. When the computer is off, type there. It waits on that phone until I'm back, "
                    "unless we were off the record. Tap Cancel to drop it. I ask again for actions and after ten minutes.")
        if _DISCONNECT.fullmatch(t):
            return self.disconnect("" if meant(t) == "phone" and re.search(r"\b(?:all|every)\b", t) else meant(t))
        if _STATUS.fullmatch(t):
            return self.status("" if re.match(r"which|what|who|(?:is|are) any", t) else meant(t))
        if _LEFT.fullmatch(t):
            return self.left(meant(t) or "phone")
        if re.fullmatch(r"set up (?:my |iphone )?places", t):
            return self.places.steps()
        return self.button.handle(text) or self.car.handle(text) or self.watch.handle(text) or self.share.handle(text)

    # ---------- what is still to set up ----------
    def unseen(self, what: str) -> str:
        """What is missing for it to reach this computer, as far as Tailscale can tell: "" when nothing is, or it can't."""
        try:
            on = self.net.phones_on()
        except PhoneError:
            return ""
        return "" if on is not False else f"I can't see your {what} in Tailscale: open Tailscale on it, signed in as {self.login}, and switch it on."

    def setup(self, mark: str) -> dict:
        """For the list on the page with this fingerprint: each shortcut there is, as "new" (no key yet), "untried" (it has one,
        which was never used) or "ok". The home screen app and the browser it came from count as one phone."""
        with self._lock:
            name = next((p.get("name") for p in self.phones if p["key"] == mark), None)
            keys = [p for p in self.phones if p.get("button") and p.get("name") == name]
        out = {"show": self.clock() - self._list_asked < SHOWN_FOR}
        for what in ("button", "car", "watch", "share", "place"):
            if not supports(name, what):
                continue
            it = self.places if what == "place" else getattr(self, what)
            if it.there():
                mine = [p for p in keys if kind(p) == what and (what not in ("place", "share") or p["button"] == mark)]
                if what == "place":
                    out["forPlace"] = self.places.shown()
                    out["places"] = sorted({w for p in mine for w in p.get("places", [])})
                out[what] = "new" if not mine else "ok" if any(p.get("tried") for p in mine) else "untried"
        return out

    def tried(self, mark: str):
        """The shortcut with this key has reached him, so it is known to work."""
        with self._lock:
            mine = next((p for p in self.phones if p["key"] == mark), None)
            if mine and not mine.get("tried"):
                mine["tried"] = True
                self._save()

    def left(self, what: str = "phone") -> str:
        with self._lock:
            mine = [p for p in _of(self.phones, what) if not p.get("button")]
        if not mine:
            return f"No {what} is connected yet, {self.user}. Say connect my {what} first."
        found = self.setup(mine[-1]["key"])
        todo = [] if any(p.get("push") for p in mine) or ("pad" if what in PADS else "phone") in self.alerts.off else ["alerts"]
        todo += [k for k in _TO_DO if found.get(k) in ("new", "untried")]
        unseen = self.unseen(what)
        if not todo:
            return f"Everything is set up on your {what}, {self.user}. {unseen}".strip()
        self._list_asked = self.clock()
        names = [_TO_DO[k] for k in todo]
        listed = " and ".join([", ".join(names[:-1]), names[-1]] if names[1:] else names)
        return f"Still to do on your {what}, {self.user}: {listed}. Open me on it, and they're listed there. {unseen}".strip()

    def connect(self, what: str = "phone", *, confirm=None, trouble=False) -> str:
        from .phone_doctor import Check

        return Check(self, what, confirm, trouble).run()

    def _set_up(self, host: str, login: str):
        with self._lock:
            if self.phones and (host, login) != (self.host, self.login):
                self.phones = []  # a fresh setup on another account can't keep the old permissions
            self.host, self.login = host, login
        self.listen()
        self.port = self.net.serve(host, self.local)
        self._save()
        self._keep_it_up()

    def disconnect(self, what: str = "") -> str:
        """what: only the phones ("phone") or only the iPads ("iPad", "tablet"). Every one of them without it."""
        with self._lock:
            self._checking = None
            out, port = _of(self.phones, what), self.port
            self.phones, self._codes = [p for p in self.phones if p not in out], {}  # the codes too: one may be for what is locked out
            left = _listed(self.phones)
            if self.host:
                self._save()
        if self.signing:
            for device in out:
                self.signing.away(device["key"])
        if self.follow:
            self.follow.look()  # he can't be on a phone that is locked out
        self.stir()
        still = f" {left[:1].upper()}{left[1:]} still can." if left else ""
        called = what or "phone"
        if out or not left:
            if self.speaker:
                self.speaker.interrupt()
            for sent in (self.photos, self.sketches):
                if sent:
                    sent.forget()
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
        unseen = self.unseen(called)
        return f"Yes, {self.user}, {_listed([*mine, *(p for p in phones if p not in mine)])}. Nobody else can reach me.{' ' + unseen if unseen else ''}"

    # ---------- being let in ----------
    def pause_pairing(self):
        with self._lock:
            self._codes.clear()

    def new_code(self, again: str = "") -> str:
        """again: the fingerprint of a phone that is in already, whose home screen app counts as another browser. Each has one code at a time."""
        code = "".join(secrets.choice(ALPHABET) for _ in range(10))
        with self._lock:
            if self.guest and self.guest.on:
                return ""
            self._codes = {k: v for k, v in self._codes.items() if v[0] > self.clock() and v[1] != again}
            self._codes[_print_of(code)] = self.clock() + CODE_SECONDS, again
            self._tries = 0 if not again else self._tries
        return code

    def let_in(self, code: str, device: str) -> str | None:
        """A key for the phone that has this code, or None."""
        mark = _print_of(re.sub(r"[^A-Z0-9]", "", str(code).upper()))
        with self._lock:
            if self.guest and self.guest.on:
                return None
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
                self._checking = (word, self.clock() + CODE_SECONDS)
                self.stage.put_up(f"Your {word}", f'Your {device} is paired. Say “check again” to check the page.\n\nSay “disconnect my {word}” if you ever lose it.', key="phone", private=True)
            threading.Thread(target=self.announce, args=(f"Your {device} is connected, {self.user}.",), daemon=True).start()
        return key

    @staticmethod
    def today() -> str:
        return date.today().isoformat()

    bytes_of = staticmethod(base64.b64decode)

    def _page(self, mark: str) -> str:
        """A shortcut belongs to the phone that set it up."""
        return next((p["button"] for p in self.phones if p["key"] == mark and p.get("button")), mark)

    def in_use(self, key: str):
        """This phone is the one in their hand: it goes last, where the alerts look first."""
        mark = _print_of(key)
        with self._lock:
            mark = self._page(mark)
            mine = next((p for p in self.phones if p["key"] == mark), None)
            if mine and mine is not self.phones[-1]:
                self.phones = [*(p for p in self.phones if p is not mine), mine]
                self._save()

    # ---------- pages that are open ----------
    def is_open(self, mark: str) -> bool:
        """Whether the page of the phone with this fingerprint is in sight on it."""
        return mark not in self._shut and (self._open.get(mark, 0) > 0 or 0 <= self.clock() - self.seen.get(mark, float("-inf")) < 2)

    def shut(self, mark: str):
        self._shut.add(mark)
        if self.signing:
            self.signing.away(mark)
        self.stir()  # what still waits for it can go

    def stir(self):
        """Something has changed that an open page waits for."""
        with self._stirred:
            self._stirs += 1
            self._stirred.notify_all()

    def near(self, key: str, n: int, after: int, party: int | None = None) -> dict:
        """What an open page asks for all the time: answered as soon as he has moved, something new was said or a party began or ended, or after NEAR seconds.
        party: the number of the last one that page was told of."""
        mark, until = _print_of(key), time.monotonic() + NEAR
        status = lambda: (self.record.on, self.record.revision) if self.record else (False, 0)
        before = status()
        tell = lambda: self.follow.seen_from(mark) if self.follow else {"n": n, "where": ""}
        house = lambda: self.house.for_page() if self.house else {"id": 0, "on": False}
        with self._stirred:
            self._open[mark] = self._open.get(mark, 0) + 1
            self._shut.discard(mark)
        try:
            while True:
                stirs, now, said, left = self._stirs, tell(), self._n, until - time.monotonic()
                if self.guest and self.guest.on:
                    return {}
                if before != status() or now["n"] != n or said != after or party not in (None, house()["id"]) or left <= 0 or self.server is None or mark in self._shut or not self.knows(key):
                    break
                with self._stirred:  # not held for the rest: he may be moving meanwhile
                    self._stirred.wait_for(lambda: self._stirs != stirs, min(left, 5.0))
            if now["where"] == "coming" and self.stage and (card := self._to_show(self.stage.card)):
                now["card"] = card  # what they were looking at comes along
            on = house()
            if on["on"]:
                self.house.joined(mark)
            if self.record:
                now = {**now, "off_record": self.record.on, "forgot": self.record.revision}
            return {**now, "said": said, "party": on}
        finally:
            with self._stirred:
                self.seen[mark] = self.clock()
                self._open[mark] -= 1

    def _to_show(self, card: dict | None, *, fresh=False) -> dict | None:
        """What a phone is given of something on the display."""
        if getattr(self, "guest", None) and self.guest.on:
            return None
        # A scan needs a preview before the phone user can approve saving it.
        # Never pass it along to a page following the display later.
        if card and card.get("private") and "about" in card and not (fresh and card.get("kind") == "scanned"):
            return None
        if not card or card.get("local_photos") or card.get("kind") in ("phone", "reading", "spending", "rewind", "signing", "went_wrong", "reusable_texts", "black_out") or card.get("key") in (
                "phone", "remote", "compare_documents", "compare_folders", "recording_notes", "video-captions", "reference_check", "what_heard"):  # connecting one is for this screen, and so is its code
            return None
        if card.get("kind") == "board":
            return {k: card[k] for k in ("title", "text", "key", "scene", "steps", "at")}
        small = self.stage.pictures.small(card) if card.get("kind") == "pictures" and self.stage.pictures else self.guard.small(card["shot"]) if card.get("kind") == "touched" and card.get("far") and self.guard else []
        return {"title": card["title"], "text": card["text"], "to": card.get("to", ""), **({"pictures": small} if small else {}), **({"link": card["link"]} if card.get("link") else {}), **({"figures": card["figures"]} if card.get("figures") else {})}

    def asked_from(self) -> float:
        """Until when what happened on this computer was a phone's doing."""
        return self.clock() if self._turn.locked() else self.used_at

    def knows(self, key: str, button: bool = False, *, place: bool = False, visiting: bool = False) -> bool:
        """Page, interactive shortcuts and places have disjoint keys. visiting: whether it is one of the user's, though guest mode keeps it out for now."""
        mark = _print_of(key)
        with self._lock:
            return any([hmac.compare_digest(p["key"], mark) and bool(p.get("button")) == (button or place)
                        and bool(p.get("place")) == place and (visiting or not self.guest or not self.guest.on or
                        not (button or place) and p.get("name") in ("phone", "iPhone", "iPad", "tablet")) for p in self.phones])

    def from_user(self, headers) -> bool:
        """Whether Tailscale says this comes from the user's own account, over the private network, to our own page."""
        host = f"{self.host}:{self.port}"
        origin = headers.get("Origin")
        return bool(self.host and self.login and len(headers.get_all("Host", [])) == 1
                    and len(headers.get_all("Origin", [])) <= 1 and headers.get("Host", "").lower() == host
                    and headers.get_all("Tailscale-User-Login", []) and [x.strip().lower() for x in headers.get_all("Tailscale-User-Login", [])] == [self.login]
                    and headers.get("Tailscale-Funnel-Request") is None and (origin is None or origin.lower() == f"https://{host}"))

    # ---------- the conversation ----------
    def tap(self, event: str, data: dict):
        """Everything that happens on the bus: what is said goes to a phone that is waiting, and is kept for one that asks later."""
        kind = {"heard": "you", "reply": "him", "error": "fault"}.get(event)
        now = self._now
        # Room and quick-box replies still belong in their usual history, never in this turn's answer.
        if (kind or event == "partial") and now is not _live_turn.get():
            now = None
        if kind:
            with self._lock:
                self._n += 1
                line = {"n": self._n, "who": kind, "text": str(data.get("text") or data.get("said") or data.get("message") or ""), "at": self.clock()}
                if kind == "him" and (number := shown(self.pending(), data.get("as_asked", line["text"]), data.get("log_text"))):
                    line["question"] = number
                # An unkept reply belongs to this turn, never to another page’s catch-up history.
                saved = {**line, "text": data["log_text"]} if "log_text" in data else line
                if saved is not line or not data.get("private"):
                    self.said = [*self.said, saved][-40:]
            self.stir()
            if now is not None:
                now.put({"said": line})
        elif now is not None and event == "partial":
            now.put({"partial": data.get("text", "")})
        elif now is not None and event == "stage" and (data.get("card") or {}).get("kind") == "board":
            card = data["card"]
            if card["key"] != self._board[0]:  # a new drawing, then how far he is with it
                now.put({"card": {k: card[k] for k in ("title", "text", "key", "scene", "steps", "at", "sketch") if k in card}})
            elif (card["at"], card.get("over", False)) != self._board[1]:
                now.put({"board": {"key": card["key"], "at": card["at"], "over": card.get("over", False)}})
            self._board = card["key"], (card["at"], card.get("over", False))
        elif now is not None and event == "stage" and (data.get("card") or {}).get("sketch") and data["card"].get("kind") == "model":
            card = data["card"]
            stands = {k: card[k] for k in ("apart", "part", "order")}
            if card["key"] != self._solid[0]:
                now.put({"card": {**{k: card[k] for k in ("title", "text", "key", "kind", "model")}, **stands, "sketch": True, "id": card.get("id")}})
            elif stands != self._solid[1]:
                now.put({"solid": {"key": card["key"], **stands}})
            self._solid = card["key"], stands
        elif now is not None and event == "doing":
            now.put({"doing": str(data.get("text", ""))})
        elif now is not None and event == "state":
            now.put({"state": data.get("state", ""), **({"stop": True} if data.get("stop") else {})})  # stop: a tap would end it

    def turn(self, text: str | None, sound: bytes | None, wanted: bool, allowed=lambda: True, ahead: float = AHEAD, photos: list[bytes] = (), driving: bool = False, page: bool = False, live: bool = False, table: str | None = None, sketch: bool = False, plays: bool = False, playing: tuple[str, float] | None = None, sent_s: float = 0.0, two: bool = False, wrist: bool = False, mark: str = "", shared: tuple[Path, bool] | None = None, signing_key: str | None = None, question="", button="", remove=""):
        """Deal with one request, giving what comes of it line by line. A blank line now and then finds out that the phone has gone.
        page: it was asked on his page, which can open the camera. live: with the camera open, and the photo is what it sees.
        table: how the page's table is (holo_table.py, begin). None from what can't be one. sketch: the photo was drawn on the page (sketch.py).
        plays: it can play an episode by itself. playing: the one that was on when they spoke, and how far it was.
        sent_s: how long it took to get here.
        two: it was recorded while he interpreted between two people (between.py). wrist: it comes from their watch (phone_watch.py)."""
        if self.guest and self.guest.on:
            return
        out: queue.Queue = queue.Queue()
        with self._lock:
            self._waiting[out] = self._page(mark)
        self.speaker.interrupt()  # a new request cuts him off, as talking over him would
        if self.remote:
            self.remote.no_code()  # "what's on my screen?" mustn't give it away
        was_private = bool(self.record and self.record.on)
        hung_up, came = threading.Event(), time.monotonic()
        number = self.photos.coming() if photos and self.photos and not sketch else 0
        if page and self._turn.locked():
            out.put({"doing": "Finishing what you asked before"})

        def work():
            while not self._turn.acquire(timeout=0.25):
                with self._lock:
                    if out not in self._waiting:
                        return
                    if time.monotonic() - came >= TURN_WAIT:
                        del self._waiting[out]
                        out.put({"said": {"n": 0, "who": "fault", "text": "Still busy. Please ask again."}})
                        out.put(None)
                        return
            try:
                with self._lock:
                    if self._waiting.pop(out, None) is None:  # stop has already ended its reply
                        return
                waited = time.monotonic() - came
                if self.remote:
                    self.remote.no_code()
                before = self.stage.card if self.stage else None
                self._board = (before or {}).get("key"), None
                if self.vision:
                    self.vision.tell = out.put if page else None
                if self.scan:
                    self.scan.tell = out.put if page else None
                self._solid = (before or {}).get("key"), {k: (before or {}).get(k) for k in ("apart", "part", "order")}
                self.speaker.message_turn = (self._page(mark), came)
                self.speaker.page_mark = mark if page else ""
                self.speaker.signing_key = signing_key
                self.speaker.requested_at = came  # a queued answer may predate the question
                self.speaker.page = page
                self.speaker.new_turn(wanted and not (self.lessons and self.lessons.quiet()), ahead, driving, plays, two, wrist)
                self.speaker.send, self._now = out.put, out
                _live_turn.set(out)
                self.speaker.gone = hung_up.is_set()
                try:
                    if not allowed() or self.guest and (self.guest.on or came < self.guest.changed) or self.live_show and self.live_show.on:  # disconnected or presenting while it waited
                        return
                    if was_private and not self.record.on:
                        return out.put({"said": {"n": 0, "who": "fault", "text": "Back on the record. I left that request alone."}})
                    if self.record and self.record.on and photos:
                        return out.put({"said": {"n": 0, "who": "fault", "text": "I can't use photos off the record."}, "unopened": True})
                    if playing and self.episodes:
                        self.episodes.heard(*playing, on=True)
                    if sound is not None and page:
                        out.put({"doing": "Making out what you said"})
                    if self.photos:
                        self.photos.tell = out.put if page else (lambda line: None)
                        if number:
                            self.photos.begin(number)
                            if self.log:  # with the times of the answer, this tells where a long wait went
                                self.log.write("phone_photo", photos=len(photos), kb=sum(map(len, photos)) // 1000, sent_s=round(sent_s, 2), waited_s=round(waited, 2))
                    if photos:
                        if sound is None and page and not live:
                            out.put({"doing": "Opening your sketch" if sketch else f"Looking at your photo{'s' * (len(photos) > 1)}"})
                        try:
                            self.sketches.take(photos[0]) if sketch else self.photos.take(*photos, live=live)
                        except PhotoError as error:
                            if str(error) == "too large":
                                return out.put({"said": {"n": 0, "who": "fault", "text": "That picture is too large. Choose a smaller copy."}, "unopened": True})
                            return out.put({"said": {"n": 0, "who": "fault", "text": "I couldn't open that sketch. Try again." if sketch else "I couldn't open that photo. Try another." if len(photos) == 1 else "I couldn't open one of those photos. Try them again."}, "unopened": True})
                    if self.photos:
                        self.photos.marks = []
                    if self.table:
                        self.table.begin(table, out.put)
                    if shared is not None:
                        from .given_files import shared_check, shared_file

                        owner = self._page(mark)
                        def still_here(brain):
                            return bool(owner and getattr(brain.away_speaker, "page_mark", "") == owner
                                        and not (brain.on_schedule or brain.perhaps_not_me or brain.always_allow.standing_in
                                                 or brain.actions._locked()) and allowed())

                        shared_check.set(still_here)
                        shared_file.set(shared[0])  # local to this one turn's thread
                        phone_share.as_link.set(shared[1])
                    if page:
                        page_reply.set((question, allowed))
                        phone_buttons.pressed.set(button)
                        phone_buttons.removing.set(remove)
                    self.answer(text, None if sound is None else np.frombuffer(sound, dtype="<i2").astype(np.float32) / 32768)
                    if page and not (button or photos or remove or two or was_private or self.record and self.record.on) and allowed() and (suggest := self.buttons.suggest(text)):
                        out.put({"suggest": suggest})
                    if plays and self.episodes and (its_own := self.episodes.go_on()):
                        out.put({"episode": its_own})
                    if self.photos and self.photos.marks and not live:
                        out.put({"marks": self.photos.marks})
                    card = self.stage.card if self.stage else None
                    if card and card is not before and card.get("kind") != "board" and not (card.get("kind") == "model" and card.get("sketch")) and (new := self._to_show(card, fresh=True)):
                        out.put({"card": new})
                except Exception as e:  # main has said what it could
                    if not (was_private or self.record and self.record.on):
                        print(f"[error] phone: {e.__class__.__name__}: {e}")
                    out.put({"said": {"n": 0, "who": "fault", "text": failures.caught(e)}})
                finally:
                    for sent in (self.photos, self.sketches):
                        if sent:
                            sent.settle()
                    if self.photos:
                        self.photos.tell = lambda line: None
                    if self.vision:
                        self.vision.tell = None
                    if self.scan:
                        self.scan.tell = None
                    if self.table:
                        try:
                            self.table.end()
                        except Exception as e:  # a design that can't be drawn mustn't leave the line open
                            print(f"[error] holo table: {e.__class__.__name__}: {e}")
                    self.used_at = self.clock()
                    self._now, self.speaker.send = None, lambda line: None
                    out.put(None)
            finally:
                self._turn.release()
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
                if self.signing and (key := (line.get("card") or {}).get("signing")) and allowed():
                    self.signing.delivered(mark, key)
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
            self._keep_it_up((0, 20, 60))

    def _keep_it_up(self, waits=()):
        with self._lock:
            if self._kept_up:
                return
            self._kept_up = True
        threading.Thread(target=self._see_to_it, args=(waits,), name="phone line kept up", daemon=True).start()

    def pause(self, seconds):
        # close() wakes the pages here too. Don't hold the phone and its brain
        # until the next five-minute check after the line has gone away.
        with self._stirred:
            self._stirred.wait_for(lambda: self.server is None, seconds)

    def _see_to_it(self, waits):
        """Tailscale may not be up yet when the computer has just started, or be signed in to only hours later. And what it was told can
        be lost while it runs, when it is updated or set up afresh. So this goes on for as long as he does."""
        waits, said = iter(waits), ""
        while True:
            self.pause(next(waits, LOOK_AGAIN))
            with self._lock:
                if self.server is None:
                    self._kept_up = False
                    return
            try:
                with self._setting:
                    if self.server is None:
                        continue  # disconnected meanwhile
                    host, login = self.net.me()
                    if (host, login) == (self.host, self.login):
                        port = self.net.serve(host, self.local)
                        if port != self.port:
                            self.port = port
                            self._save()
                        now = f"Your phone can reach me at https://{self.host}:{self.port}"
                        waits = iter(())
                    else:  # nobody gets in by it (from_user), and it may be switched back
                        now = "Phone: Tailscale has another account or name on this computer now. Switch back, or say \"connect my phone\" again."
            except PhoneError as e:
                now = f"(phone: {e})"
            except Exception as e:  # it has to go on looking
                now = f"[error] phone line: {e.__class__.__name__}: {e}"
            if now != said:
                print(now)
            said = now

    def listen(self):
        if self.server is not None:
            return
        phone = self

        class Handler(BaseHTTPRequestHandler):
            timeout = 60

            def log_message(self, *a):
                pass

            def _head(self, code: int, ctype: str, length: int | None, more: dict | None = None):
                self.send_response(code)
                if ctype:
                    self.send_header("Content-Type", ctype)
                if length is not None:
                    self.send_header("Content-Length", str(length))
                for k, v in {**GUARD, **(more or {})}.items():
                    self.send_header(k, v)
                self.end_headers()

            def _json(self, data, code=200):
                if not self._same_visit():
                    code, data = 409, {"error": "visit changed"}
                body = json.dumps(data).encode("utf-8")
                self._head(code, "application/json", len(body))
                self.wfile.write(body)

            def _key(self) -> str:
                if len(self.headers.get_all("Authorization", [])) != 1:
                    return ""
                kind, _, key = self.headers.get("Authorization", "").partition(" ")
                return key.strip() if kind == "Bearer" else ""

            def _kept_out(self, **kind) -> bool:
                """One of the user's own, which has to wait until the visit is over. Told that it isn't connected, its page would forget its key."""
                return bool(phone.guest and phone.guest.on and phone.knows(self._key(), visiting=True, **kind))

            def _known(self) -> bool:
                return phone.knows(self._key()) and self._same_visit()

            def _same_visit(self):
                return not phone.guest or self.visit_change == phone.guest.changed

            def do_GET(self):
                self.visit_change = phone.guest.changed if phone.guest else 0
                at = urlsplit(self.path)
                if not phone.from_user(self.headers):
                    return self._json({"error": "not for you"}, 403)
                if phone.guest and phone.guest.on and at.path.startswith("/api/"):
                    if not self._known():
                        return self._json(*(({"error": "guest mode"}, 409) if self._kept_out() else ({"error": "not connected"}, 401)))
                    if at.path == "/api/state":
                        return self._json({"guest": phone.guest.visit, "busy": True, "said": [], "n": 0})
                    return self._json({"error": "guest mode"}, 409)
                if at.path == "/api/state":
                    if not self._known():
                        return self._json({"error": "not connected"}, 401)
                    try:
                        after = int(parse_qs(at.query).get("after", ["0"])[0])
                    except ValueError:
                        after = 0
                    mark = _print_of(self._key())
                    if parse_qs(at.query).get("clock") == ["1"]:
                        return self._json((phone.live_show.timing() if phone.live_show else None) or {})
                    phone.seen[mark] = phone.clock()  # the page reached us, even before its first long poll
                    return self._json({**phone.picture(after, mark), "button": phone.button.shown(mark), "car": phone.car.shown(mark), "watch": phone.watch.shown(mark), "setup": phone.setup(mark)})
                if at.path == "/api/near":
                    if not self._known():
                        return self._json({"error": "not connected"}, 401)
                    try:
                        asked = parse_qs(at.query)
                        n, after = (int(asked.get(k, ["0"])[0]) for k in ("n", "after"))
                        party = int(asked["party"][0]) if "party" in asked else None
                    except ValueError:
                        return self._json({"error": "not understood"}, 400)
                    try:
                        state = phone.near(self._key(), n, after, party)
                        if not self._known():  # may have become a guest while waiting
                            return self._json({"error": "not connected"}, 401)
                        return self._json(state)
                    except ConnectionError:  # it was put away meanwhile
                        return
                if at.path == "/api/day":
                    if not self._known():
                        return self._json({"error": "not connected"}, 401)
                    return self._json({**(phone.needs.day() if phone.needs else {}), **(phone.wall() if parse_qs(at.query).get("wall") else {}), **({"episodes": rows} if (rows := phone.episodes.rows() if phone.episodes else []) else {})})
                if at.path == "/api/table":  # what can stand on it, or one of those whole
                    if not self._known():
                        return self._json({"error": "not connected"}, 401)
                    name = parse_qs(at.query).get("n", [""])[0][:200]
                    got = None if not phone.table else phone.table.thing(name) if name else {"things": phone.table.shelf()}
                    return self._json(got or {"error": "not there"}, 200 if got else 404)
                if at.path == "/api/scan":  # how far the scans are, or one that is done, to be drawn
                    if not self._known():
                        return self._json({"error": "not connected"}, 401)
                    if not phone.scan:
                        return self._json({"error": "not there"}, 404)
                    key = parse_qs(at.query).get("n", [""])[0]
                    if not key:
                        return self._json(phone.scan.state())
                    if not (body := phone.scan.workshop.drawn(key)):
                        return self._json({"error": "not there"}, 404)
                    if not self._known():
                        return self._json({"error": "not connected"}, 401)
                    self._head(200, "application/json; charset=utf-8", len(body))
                    return self.wfile.write(body)
                if at.path.startswith("/api/file/"):
                    if not self._known():
                        return self._json({"error": "not connected"}, 401)
                    return phone.files.stream(self, _print_of(self._key()), at.path[len("/api/file/"):])
                if at.path == "/api/episode":
                    if not self._known():
                        return self._json({"error": "not connected"}, 401)
                    file = phone.episodes.sound(parse_qs(at.query).get("id", [""])[0]) if phone.episodes else None
                    if file is None:
                        return self._json({"error": "not there"}, 404)
                    with file.open("rb") as f:
                        self._head(200, "audio/mp4", os.fstat(f.fileno()).st_size)
                        for chunk in iter(lambda: f.read(1 << 16), b""):
                            if not self._known():
                                break
                            self.wfile.write(chunk)
                        return
                if at.path == "/api/voice":
                    allowed = phone.knows(self._key(), button=True) and not phone.share.is_key(_print_of(self._key()))
                    if not allowed and phone.guest and phone.guest.on:
                        return self._json({"error": "not connected"}, 401)
                    sound = phone.button.voice(_print_of(self._key())) if allowed else None
                    if sound is None:
                        return self._json({"error": "nothing to hear"}, 404)
                    if not self._same_visit():
                        return self._json({}, 409)
                    self._head(200, "audio/wav", len(sound))
                    return self.wfile.write(sound)
                it, its_file = {"/Jarvis.shortcut": (phone.button, SHORTCUT), CAR_NAME: (phone.car, CAR_SHORTCUT), WATCH_NAME: (phone.watch, WATCH_SHORTCUT),
                                phone_share.NAME: (phone.share, phone_share.FILE),
                                phone_places.NAME: (phone.places, phone_places.FILE)}.get(at.path, (None, None))
                if it and it.there():
                    body = its_file.read_bytes()
                    self._head(200, "application/octet-stream", len(body))
                    return self.wfile.write(body)
                if at.path == "/app.json":
                    return self._json({"name": phone.name, "short_name": phone.name, "display": "standalone", "start_url": "/", "background_color": "#04060b",
                                       "theme_color": "#04060b", "icons": [{"src": "/icon.png", "sizes": "512x512", "type": "image/png"}]})
                file = PAGES.get(at.path)
                if file is None:
                    return self._json({"error": "not found"}, 404)
                body, packed, mark = _file(file, (STATIC / file).stat().st_mtime)
                kept = {"Cache-Control": "no-cache", "ETag": mark, "Vary": "Accept-Encoding"}  # it asks each time, and only what is new travels: the way there can be slow
                if mark in re.findall(r'"[^"]*"', self.headers.get("If-None-Match", "")):
                    return self._head(304, "", None, kept)
                if packed and re.search(r"\bgzip\b", ", ".join(self.headers.get_all("Accept-Encoding") or [])):
                    body, kept = packed, {**kept, "Content-Encoding": "gzip"}
                self._head(200, TYPES.get(Path(file).suffix, "image/png"), len(body), kept)
                self.wfile.write(body)

            def do_POST(self):
                self.visit_change = changed = phone.guest.changed if phone.guest else 0
                try:
                    length = int(self.headers.get("Content-Length", ""))
                except ValueError:
                    length = -1
                if urlsplit(self.path).path == "/api/share":
                    self.close_connection = True  # a refusal can leave an unread body
                    code, say = phone.share.receive(self._key(), self.headers, self.rfile, length)
                    if isinstance(say, str):
                        return self._json({"say": say}, code)
                    self._head(code, "application/json", None)
                    return self._pass_on(say)
                most = MOST_PHOTO if (phone.photos or phone.sketches or phone.scan) and urlsplit(self.path).path in ("/api/say", "/api/look", *(("/api/scan",) if phone.scan else ())) and phone.from_user(self.headers) and self._known() else MOST_SOUND
                if not 0 <= length <= most:
                    self.close_connection = True
                    return self._json({"error": "too long"}, 413)
                # Older live pages have no request number. Pin them to what was
                # pending before the body arrived, never to a later question.
                before = phone.pending() if urlsplit(self.path).path in ("/api/say", "/api/outbox") else None
                legacy = before, before.question if before else ""
                began = time.monotonic()
                body = self.rfile.read(length)  # before any answer: Windows drops the connection otherwise
                sent_s = time.monotonic() - began
                if not phone.from_user(self.headers) or self.headers.get("Origin") is None:
                    return self._json({"error": "not for you"}, 403)
                path, sound = urlsplit(self.path).path, self.headers.get("Content-Type", "").startswith("application/octet-stream")
                try:
                    sent = {} if sound else json.loads(body or b"{}")
                except ValueError:
                    sent = None
                if not isinstance(sent, dict):
                    return self._json({"error": "not understood"}, 400)
                if phone.guest and changed != phone.guest.changed:
                    return self._json({"error": "visit changed"}, 409)
                if path == "/api/pair":
                    key = phone.let_in(str(sent.get("code", ""))[:40], device(self.headers.get("User-Agent", ""), sent.get("device")))
                    return self._json({"key": key} if key else {"error": "wrong code"}, 200 if key else 401)
                if path == "/api/place":
                    key = self._key()
                    if self._kept_out(place=True):
                        return self._json({"error": "guest mode"}, 409)
                    if not phone.knows(key, place=True):
                        return self._json({"error": "not connected"}, 401)
                    answer, status = phone.places.receive(_print_of(key), sent)
                    return self._json(answer, status)
                if path == "/api/press":
                    key = self._key()
                    if self._kept_out(button=True):
                        return self._json({"error": "guest mode", "say": "Guest mode is on. End it at the computer or on my page first.", "next": "end"}, 409)
                    if not phone.knows(key, button=True) or phone.share.is_key(_print_of(key)):  # the shortcut says it out loud
                        return self._json({"error": "not connected", "say": "This button is no longer connected. Open Jarvis on your phone to set it up again.", "next": "end"}, 401)
                    phone.in_use(key)
                    phone.tried(_print_of(key))
                    text, mark, allowed = str(sent.get("text", "")).strip()[:MOST_TEXT], _print_of(key), lambda: phone.knows(key, button=True)
                    it = next((it for it in (phone.car, phone.watch) if it.is_key(mark)), None)
                    if it:
                        told = it.press(text, mark, allowed, sent.get("next") == "wait")
                        try:
                            return self._json(told)
                        except ConnectionError:
                            return it.missed(told) if text else None
                    return self._json(phone.button.press(text, mark, allowed))
                if not self._known():
                    return self._json(*(({"ok": False, "error": "guest mode"}, 409) if self._kept_out() else ({"error": "not connected"}, 401)))
                if path == "/api/guest":
                    # after both from_user (including Origin) and the page key check, never a shortcut
                    result = phone.guest.by_phone(sent.get("visit"), self._known) if phone.guest else {"ok": False}
                    if result["ok"]:
                        self.visit_change = phone.guest.changed  # the authorised transition itself
                    return self._json(result)
                if phone.guest and phone.guest.on:
                    return self._json({"ok": False, "error": "guest mode"}, 409)
                if path == "/api/piece":
                    try:
                        offset = int(self.headers.get("X-Offset", ""))
                    except ValueError:
                        offset = -1
                    if not sound or len(body) != length:
                        return self._json({"error": "incomplete piece"}, 400)
                    limit = MOST_PHOTO if phone.photos or phone.sketches else MOST_SOUND
                    status, data = phone.outbox.piece(_print_of(self._key()), self.headers.get("X-Request"), offset, body, limit)
                    return self._json(data, status)
                if path == "/api/lesson":
                    if not phone.lessons or sent.get("do") == "start" and not phone.can_start_lesson():
                        return self._json({"error": "Lesson notes aren't available right now."}, 409)
                    if sound:
                        try:
                            sent = dict(do="piece", id=self.headers.get("X-Lesson"), n=int(self.headers.get("X-Piece", "")),
                                        at=int(self.headers.get("X-Start", "")))
                        except ValueError:
                            return self._json({"error": "Invalid piece."}, 400)
                    got = phone.lessons.phone(_print_of(self._key()), sent, body if sound else None)
                    return self._json(got, 409 if got.get("error") else 200)
                if path == "/api/buttons":
                    status, data = phone.buttons.edit(_print_of(self._key()), sent)
                    return self._json(data, status)
                if path == "/api/button":
                    it = phone.share if sent.get("share") else phone.places if sent.get("place") else phone.car if sent.get("car") else phone.watch if sent.get("watch") else phone.button
                    paste = it.new_key(_print_of(self._key())) if it.there() else None
                    return self._json({"paste": paste} if paste else {"error": "not there"}, 200 if paste else 404)
                if path == "/api/away":  # the page was put away, or the screen switched off
                    phone.shut(_print_of(self._key()))
                    return self._json({"ok": True})
                if path == "/api/arrived":  # the page shows him, so he may leave the other screen
                    ok = bool(phone.follow) and phone.follow.arrived(_print_of(self._key()), sent.get("n"))
                    if ok:
                        phone.in_use(self._key())
                    return self._json({"ok": ok})
                if path == "/api/again":
                    return self._json({"code": phone.new_code(again=_print_of(self._key()))})
                if path == "/api/alerts":
                    ok = phone.alerts.allow(_print_of(self._key()), sent)
                    return self._json({"ok": True} if ok else {"error": "not understood"}, 200 if ok else 400)
                if path == "/api/episode":  # how far they have got in one
                    id, secs = str(sent.get("id", "")), sent.get("at")
                    ok = isinstance(secs, (int, float)) and 0 <= secs < 1e5 and bool(phone.episodes) and not phone.busy_with_one() and phone.episodes.heard(id, float(secs))
                    return self._json({"ok": bool(ok)})
                if path == "/api/skip":  # one of the things that need them, waved away
                    return self._json({"ok": bool(phone.needs) and phone.needs.skip(str(sent.get("key", "")))})
                if path in ("/api/table/throw", "/api/table/back"):  # a flick, and calling it back
                    if not phone.table:
                        return self._json({"error": "not there"}, 404)
                    name = str(sent.get("id", ""))[:200]
                    if path == "/api/table/back":
                        return self._json({"ok": phone.table.back(name)})
                    wrong = phone.table.throw(name, angle(sent.get("yaw"), -0.55) % (2 * math.pi), max(-1.5, min(1.5, angle(sent.get("pitch"), 0.32))), sent.get("apart") is True)
                    return self._json({"ok": not wrong, "why": wrong})
                if path == "/api/remote":
                    if not phone.remote:
                        return self._json({"error": "not there"}, 404)
                    if sent.get("do") in ("make", "open", "allow"):
                        phone.in_use(self._key())
                    got = phone.remote.ask(_print_of(self._key()), sent)
                    return self._json(got, 400 if got.get("error") else 200)
                if path == "/api/signature":  # drawn on the page, for this computer to keep (sign_it.py)
                    return self._sign(sent)
                if path == "/api/stop":
                    phone.hush(_print_of(self._key()))
                    return self._json({"ok": True})
                if path == "/api/scan":
                    phone.in_use(self._key())
                    return self._json(phone.scan.begin(sent) if phone.scan else {"error": "not found"}, 200 if phone.scan else 404)
                if path == "/api/look":
                    return self._look(sent)
                if path not in ("/api/say", "/api/outbox"):
                    return self._json({"error": "not found"}, 404)
                queued = path == "/api/outbox"
                if queued and (sound or any(k in sent for k in ("photo", "sound", "sketch", "live", "upload"))):
                    return self._json({"error": "text only"}, 400)
                mark, request = _print_of(self._key()), sent
                resume = "after" in request
                upload = ""
                if resume:
                    token, after = request.get("id"), request["after"]
                    if reply := phone.outbox.replay(mark, token, after):
                        return self._replay(reply, token, after)
                    if "upload" in request:
                        upload = request["upload"]
                        body = phone.outbox.upload(mark, token, upload)
                        if body is None:
                            return self._json({"id": token, "restart": True}, 409)
                        sound = request.get("format") == "audio"
                        try:
                            sent = {} if sound else json.loads(body)
                        except ValueError:
                            sent = None
                        if not isinstance(sent, dict) or not sound and not (sent.get("photo") and (phone.photos or phone.sketches and sent.get("sketch"))):
                            return self._json({"error": "not understood"}, 400)
                text = None if sound else str(sent.get("text", "")).strip()[:MOST_TEXT]
                photos, sketch = [], not sound and bool(sent.get("sketch")) and phone.sketches is not None
                if not sound and sent.get("photo") and (sketch or phone.photos):  # with one, a recording comes in the JSON too
                    try:
                        given = sent["photo"] if isinstance(sent["photo"], list) else [sent["photo"]]
                        photos = [base64.b64decode(str(p), validate=True) for p in given[:MOST_PHOTOS]]
                        if not text and sent.get("sound"):
                            sound, body = True, base64.b64decode(str(sent["sound"]), validate=True)
                    except ValueError:
                        return self._json({"error": "not understood"}, 400)
                    text = None if sound else text
                if not text and not (sound and SAMPLE_RATE // 5 < len(body) <= MOST_SOUND and len(body) % 2 == 0):
                    return self._json({"error": "nothing to say"}, 400)
                phone.in_use(self._key())
                on = re.fullmatch(r"([0-9a-f]{12})@(\d{1,5}(?:\.\d{1,3})?)", self.headers.get("X-Episode", ""))
                button, remove = request.get("button", ""), request.get("remove", "")
                if ("button" in request or "remove" in request) and not (queued and resume and (
                        valid_id(button) and not remove or valid_id(remove) and not button and text == "Take that button off")):
                    return self._json({"error": "invalid phone button"}, 400)
                question = legacy if not queued or sent.get("waiting") is False else ""  # what waited on the phone answers nothing
                if resume:
                    question = request.get("question", "") if request.get("waiting") is False else ""
                if button:  # a press is always a new request, never an answer: "Cancel padel" pressed twice is no yes to "Cancel padel?"
                    question = ""
                lines = phone.turn(text, body if sound else None, self.headers.get("X-Voice") != "off", self._known, photos=photos, page=True, live=len(photos) == 1 and sent.get("live") is True and phone.vision is not None,
                                   table=self.headers.get("X-Table"), sketch=sketch, sent_s=sent_s,
                                   signing_key=self.headers.get("X-Signing"), plays=True, playing=(on[1], float(on[2])) if on else None, two=self.headers.get("X-Two") == "on", mark=mark,
                                   question=question, button=button, remove=remove)
                if queued or resume:
                    item = dict(request, text="Media") if upload else request
                    # Keep the live stream even if privacy ends and drops its replay before the first byte.
                    with phone._lock:
                        reply = phone.outbox.accept(mark, item, MOST_TEXT, resume=resume, media=upload)
                        if resume and not reply:
                            answer = phone.outbox.answers[mark, token]
                    if reply:
                        if resume:
                            return self._replay(reply, token, after)
                        status, data = reply
                        return self._json(data, status)
                    if resume:
                        # Drain the producer independently, even if the first response byte is lost.
                        if button and (reason := phone.buttons.press(mark, button, text)):
                            # Keep a receipt for the second tap too, even if it arrives much later on retry.
                            answer.append({"said": {"n": 0, "who": "tip", "text": reason}})
                            answer.record([b'{"done": true}'])
                            return self._replay(answer, token, after)
                        threading.Thread(target=answer.record, args=(lines,), name="phone answer", daemon=True).start()
                        return self._replay(answer, token, after)
                # Start an accepted turn even if writing the very first byte back fails.
                first = next(lines) if queued else None
                try:
                    self._head(200, "application/x-ndjson; charset=utf-8", None)
                    if first:
                        self.wfile.write(first)
                except OSError:
                    lines.close()
                    return
                self._pass_on(lines)  # if it hangs up, what was asked is still done, and the answer kept for when it is back

            def _replay(self, reply, token, after):
                if not isinstance(reply, Answer):
                    status, data = reply
                    return self._json(dict(data, id=token), status)
                try:
                    self._head(200, "application/x-ndjson; charset=utf-8", None)
                    self._pass_on(reply.read(after, self._known))
                except OSError:
                    pass  # the page will come back with the last complete number

            def _pass_on(self, lines):
                try:
                    for line in lines:
                        if not self._same_visit():
                            break
                        self.wfile.write(line)
                        self.wfile.flush()
                finally:
                    lines.close()

            def _sign(self, sent: dict):
                if phone.signing is None:
                    return self._json({"error": "not there"}, 404)
                try:
                    kept = phone.signing.keep(base64.b64decode(str(sent.get("picture", "")), validate=True), replace=sent.get("replace") is True)
                except ValueError:
                    return self._json({"error": "not understood"}, 400)
                except OSError:
                    return self._json({"error": "not kept"}, 500)
                phone.in_use(self._key())
                return self._json({"ok": True} if kept else {"error": "there is one"}, 200 if kept else 409)

            def _look(self, sent: dict):
                """What the page's camera sees, held still, or that it was opened or shut."""
                it = phone.vision
                if it is None:
                    return self._json({"error": "not there"}, 404)
                if not sent.get("photo"):
                    it.ready() if sent.get("open") else it.rest()
                    return self._json({"ok": True})
                if it.busy():
                    return self._json({"error": "one at a time"}, 429)
                try:
                    looking = it.look(base64.b64decode(str(sent["photo"]), validate=True), str(sent.get("before") or ""))
                    first = next(looking)
                except ValueError:  # a PhotoError too
                    return self._json({"error": "not understood"}, 400)
                phone.in_use(self._key())
                phone.used_at = phone.clock()
                self._head(200, "application/x-ndjson; charset=utf-8", None)

                def lines():
                    yield b"\n" if first is None else json.dumps(first).encode("utf-8") + b"\n"
                    for line in looking:
                        yield b"\n" if line is None else json.dumps(line).encode("utf-8") + b"\n"
                self._pass_on(lines())

        try:
            self.server = Line(("127.0.0.1", self.local), Handler)
        except OSError as e:
            raise PhoneError("Something else is using my phone connection. Check whether Jarvis is already open on this computer.") from e
        self.server.daemon_threads = True
        self.local = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, args=(0.05,), name="phone line", daemon=True).start()

    def wall(self) -> dict:
        """What a page with room for it shows beside him: "today" by the hour, his "jobs" and what he has "done" today."""
        if self.guest and self.guest.on:
            return {"today": None, "jobs": [], "done": []}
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
        if self.guest and self.guest.on:
            return {"guest": self.guest.visit, "busy": True, "said": [], "n": 0}
        with self._lock:
            said = [line for line in self.said if line["n"] > after or after > self._n]
        return {"guest": self.guest.visit if self.guest else "", "off_record": bool(self.record and self.record.on), "forgot": self.record.revision if self.record else 0,
                "presenting": bool(self.live_show and self.live_show.on),
                "lesson": self.lessons.phone_state(mark) if self.lessons else {}, "name": self.name, "said": said, "n": self._n, "now": self.clock(), "busy": self._turn.locked(), "hears": self.can_hear, "between": self.between(), "photos": self.photos is not None, "sketches": self.sketches is not None, "sees": self.vision is not None, "scans": self.scan is not None, "remote": self.remote is not None, "voice": bool(self.speaker and self.speaker.can),
                "character": getattr(self.bus, "character", "jarvis"), "own": getattr(self.bus, "own", None), "alerts": self.alerts.offered(mark), "files": self.files.cards(mark), "signs": self.signing and ("kept" if self.signing.have() else "none"), "buttons": self.buttons.state(mark)}

    def busy_with_one(self) -> bool:
        """Whether the place in an episode is not the page's to say: it is just being asked about."""
        return self._turn.locked()

    def hush(self, mark: str = ""):
        """Stop his voice and hands, and drop this phone's requests that haven't begun."""
        with self._lock:
            for out, who in list(self._waiting.items()):
                if who == mark:
                    del self._waiting[out]
                    out.put(None)
        if self.speaker:
            self.speaker.interrupt()
        self.stopped()

    stopped = staticmethod(lambda: None)  # set by main: hands off the mouse and keyboard

    def close(self):
        server, self.server = self.server, None
        self.stir()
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
    workspace = cfg.path(cfg.codex.get("workspace", "./workspace"))
    phone = Phone(workspace / ".jarvis_phone.json", cfg.raw.get("user_name", "sir"),
                  cfg.raw.get("assistant_name", "Jarvis"), tailscale, places_path=phone_places.local_record(workspace))
    phone.buttons.enabled = bool(p.get("buttons", True))
    phone.outbox.minutes = max(5, min(60, int(p.get("answer_minutes", 30))))
    phone.share.limit = max(0, int(p.get("share_mb", phone_share.DEFAULT_MB))) * 1_000_000
    phone.places.enabled = bool(p.get("places", True))
    phone.alerts.words = bool(p.get("alert_text", True))
    return phone
