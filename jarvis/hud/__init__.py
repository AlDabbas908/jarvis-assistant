"""The Jarvis HUD: a local web page that shows what Jarvis is doing, live.

A small built-in web server (standard library only) serves the page on
http://127.0.0.1:<port>, pushes events to it with Server-Sent Events, and takes
typed requests back. On Windows it opens in a borderless Edge app window.
"""
from __future__ import annotations

import json
import os
import platform
import queue
import re
import secrets
import shutil
import sys
import threading
import time
import uuid
import webbrowser
import zlib
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .. import corrections, known_as, quick_ask
from ..deed_changes import page as page_change
from ..mac import IS_MAC
from ..guest import GuestMode, Question, active as visiting
from ..song_panel import picture_type
from .bar import Bar
from .easy import Easy
from .floating import Floating
from ..model_names import job
from ..own_port import OwnPort
from ..style import colour_of
from ..weather import for_screen
from .lock import LockScreen
from .overlay import Overlay
from .stage import PANELS, Stage, hud_there
from .wallpaper import Wallpaper
from .window import AppWindow

STATIC = Path(__file__).resolve().parent / "static"
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".js": "text/javascript; charset=utf-8", ".svg": "image/svg+xml", ".woff2": "font/woff2", ".png": "image/png", ".ico": "image/x-icon"}


# What the page may still be told when the user's phone last had the mouse and keyboard (phone_remote.py): what it says by itself, and what only shows, hides
# or turns something off. The rest, above all what is typed to him, counts as coming from someone at this computer, and that isn't known then.
FROM_THE_REMOTE = {"/api/entrance", "/api/week", "/api/window", "/api/pictures", "/api/replay", "/api/place", "/api/easy", "/api/stage", "/api/card", "/api/talk", "/api/paper", "/api/centre", "/api/undo",
                   "/api/hands", "/api/always-allow", "/api/missed", "/api/subtitles", "/api/room", "/api/rewind", "/api/remote", "/api/stop-recording"}
_LEVELS = ("level", "voice_level")  # ten times a second, and only numbers
_PUBLIC = {"off_record": ("on",), "state": ("state",), "voice": ("on",), "mic": ("mode",), "mute": ("mic", "voice", "until"),
           "alert": (), "level": ("value",), "voice_level": ("value",), "hands": ("on", "live"),
           "window": ("do", "can", "full"), "easy": ("captions", "text_size", "contrast", "movement", "keys"), "wallpaper": ("screen", "draw"), "away": ("to",), "recording": ("on", "label", "paused", "countdown", "voice", "seconds")}  # that he is recording is never hidden


def _off_wallpaper(card):
    """The editor and its saved-file notice share a key but have different kinds."""
    return bool(card and (card.get("kind") in ("spending", "rewind", "reusable_texts", "video-captions", "went_wrong", "lab_results", "newsletters", "black_out", "what_colour")
                          or card.get("key") in ("video-captions", "group_answers")))


class EventBus:
    """Fan-out of events to every open HUD page."""

    def __init__(self, *, pages=False):
        self.pages = pages  # a live HUD has asynchronous displays, not just synchronous taps
        self._notice = self._warning = self._drawn = None
        self._clients: dict[queue.Queue, tuple | set] = {}  # and the events each has no use for
        self._boxes = {}
        self._behind: set[queue.Queue] = set()  # those that are the wallpaper: it hears what goes on, but nobody is looking at a page
        self._lock = threading.Lock()
        self.state = "idle"
        self.off_record = False
        # What the microphone is doing right now, shown on the HUD so it's always clear
        # whether talking will be heard: off, wake (only "Hey Jarvis"), open (anything you
        # say is heard) or interrupt (talking cuts Jarvis off).
        self.mic: dict = {"mode": "off"}
        self.entrance = False  # he has just been started, and his window may be making a noise about it
        self.character = "jarvis"  # who has the voice: he, "friday", "ultron", "edith" or "own" (cast.py)
        self.own: dict | None = None  # the name, look and colour of the character the user made up, if there is one (own_character.py)
        self.away = ""  # the screen he has gone to, "iPad" (follow.py), or "" when he is on this one
        self.council: dict = {}  # and who of the three has the floor, while they sit together (council.py)
        self.muted = {"voice": False, "mic": False}  # the two mute buttons; both off again on a restart
        self.muted_until: dict[str, float] = {}  # when one comes back by itself, if a time was asked for
        self._unmuting: dict[str, threading.Timer] = {}
        self.call = threading.Event()  # the core was clicked: listen now, without "Hey Jarvis"
        self.enough = threading.Event()  # and clicked again: stop listening, and forget what was said
        self.voice = False  # Jarvis's voice is playing (also during "one moment" lines)
        self.log: list[dict] = []  # recent conversation, replayed to new pages
        self._film, self._taken = None, threading.Event()  # the user's week being offered to the pages, and whether one took it
        self.taps: list = []  # called with (event, data) before the pages are told
        self.showcase: dict | None = None  # the only picture allowed out while a visitor is watching
        self.show_number = 0
        self.share = None  # a ScreenShare (screen_share.py) while the user shares their screen: the picture is its curtain, and it says what may be heard
        self.camera = None

    def subscribe(self, without: tuple | set = (), behind: bool = False, *, quick=None) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=200)
        with self._lock:
            self._clients[q] = without
            if quick:
                self._boxes[q] = quick
            if self.showcase and "stage" not in without:
                q.put_nowait({"event": "stage", **self.showcase})
            if self._warning and not self.showcase and not behind and "leaving" not in without:
                q.put_nowait(self._warning)
            if behind:
                self._behind.add(q)
        return q

    def watched(self, event=None) -> bool:
        with self._lock:
            return any(q not in self._behind and (not event or event not in without)
                       for q, without in self._clients.items())

    def wants(self, event: str) -> bool:
        """Whether anyone is there to be told of this kind of event."""
        with self._lock:
            return any(event not in without for without in self._clients.values())

    def unsubscribe(self, q: queue.Queue):
        with self._lock:
            self._clients.pop(q, None)
            self._behind.discard(q)
            self._boxes.pop(q, None)

    def end_streams(self):
        """Wake even an idle page so its handler can release the connection."""
        with self._lock:
            self._send("again", {})

    def mute(self, what: str, on: bool, seconds: float = 0):
        """what: "voice" (Jarvis's own sound) or "mic". Whoever plays or listens checks `muted`.
        seconds: it is switched on again after so long, unless something is pressed or asked before then."""
        with self._lock:
            self.muted_until.pop(what, None)
            waiting = self._unmuting.pop(what, None)
            if waiting:
                waiting.cancel()
            self.muted[what] = on
            if on and seconds > 0:
                back = threading.Timer(seconds, lambda: self._time_is_up(what, back))
                back.daemon = True
                self._unmuting[what], self.muted_until[what] = back, time.time() + seconds
                back.start()
        self.publish("mute", **self.muted, until=dict(self.muted_until))

    def _time_is_up(self, what: str, timer):
        with self._lock:
            if self._unmuting.get(what) is not timer:
                return  # muted afresh, or switched on by hand, at that very moment
        self.mute(what, False)

    def expect_warning(self, drawn):
        with self._lock:
            self._notice, self._drawn = uuid.uuid4().hex, drawn
            return self._notice

    def shown(self, notice):
        """A page or the floating process has painted this particular Undo button."""
        with self._lock:
            if not notice or notice != self._notice or self.showcase:
                return False
            self._drawn.set()
            self._clear_warning()
            return True

    def _clear_warning(self):
        self._notice = self._warning = self._drawn = None

    def offer_week(self, film: dict, wait: float) -> bool:
        """Offer the user's week (week.py) to whichever page is in sight. False if none takes it."""
        self._film, self._taken = uuid.uuid4().hex, threading.Event()
        self.publish("week", do="offer", id=self._film, scenes=film["scenes"])
        taken = self._taken.wait(wait)
        with self._lock:
            self._film = None
            return taken or self._taken.is_set()

    def claim_week(self, film) -> bool:
        """The first page to ask gets it."""
        with self._lock:
            ok = bool(film) and film == self._film
            if ok:
                self._film = None
                self._taken.set()
        return ok

    def project(self, picture: dict):
        """Replace the whole stage at once, including anything queued for a slow page."""
        with self._lock:
            cue, before = (picture.get("show") or {}).get("cue"), self.showcase
            if isinstance(self.share, GuestMode) and self.share.on and not (picture.get("show") or {}).get("guest"):
                return  # a late show or screen-sharing frame cannot replace guest mode
            self.showcase = picture if picture.get("show") else None
            changed = bool((picture.get("show") or {}).get("guest")) != bool(((before or {}).get("show") or {}).get("guest"))
            new = changed or cue == "ready" or cue == "sharing" and before is None
            if new:
                self._clear_warning()
                self.show_number += 1
            if cue == "ready":
                self.log.clear()
            for q in self._clients:
                if new or q.full():  # levels may be dropped, never the last clear screen
                    try:
                        while True:
                            q.get_nowait()
                    except queue.Empty:
                        pass
            self._send("stage", picture)

    def stop_listening(self) -> bool:
        """The core was clicked while he listened. False if he wasn't, so that it can't end what he hears next."""
        if self.state not in ("listening", "transcribing"):
            return False
        self.call.clear()  # a click from just before the page knew he was listening
        self.enough.set()
        return True

    def publish(self, event: str, **data):
        log_text = data.pop("log_text", None)  # a private readback is for the live display only
        as_asked = data.pop("as_asked", None)  # before it was translated or put his way, for the phone to know the question by
        picture = self.showcase
        if event == "off_record":
            self.off_record = data["on"]
        if self.off_record and event in ("heard", "partial"):
            return
        if event == "private_reply":
            # Only the live display. No taps, lock screen, replay queue or phone history.
            with self._lock:
                if not self.showcase and not self.share:
                    self._send(event, data)
            return
        if (turn := quick_ask.current.get()) and "quick" not in data:
            data["quick"] = turn.id
        elif data.get("quick", "") is None:  # said meanwhile, and no answer to that box
            del data["quick"]
        if data.pop("_quick_private", False):
            # Do not put unkept answers in the menu, replay buffer, or other HUD clients.
            with self._lock:
                if turn and not self.showcase:
                    self._send(event, data, only=turn.box)
            return
        if event == "hands":
            self.camera = {"on": bool(data.get("on")), "live": bool(data.get("live")), "text": "Camera on" if data.get("live") else "Camera off"}
        if picture:
            # Even state, voice and alerts normally carry words. The lines of the show come only from project().
            if (picture.get("show") or {}).get("guest") and event in ("recording", "away", "off_record"):
                return
            if event not in _PUBLIC:
                return
            data = self.camera if event == "hands" else {k: data[k] for k in _PUBLIC[event] if k in data}
        if event == "state":
            self.state = data.get("state", "idle")
        elif event == "mic":
            self.mic = {k: v for k, v in data.items()}
        elif event == "voice":
            self.voice = bool(data.get("on"))
        elif event == "character":
            self.character, self.own = data["who"], data.get("own", self.own)
        elif event == "away":
            self.away = data.get("to", "")
        elif event == "council":
            self.council = dict(data) if data.get("who") else {}
        elif event == "reply" and self.character != "jarvis":
            data = {**data, "who": self.own["name"] if self.character == "own" and self.own else self.character.capitalize()}
        # A phone delivers the live line and keeps its own short replay.
        if not (event == "partial" and data.get("private")):
            tapped = {**data, **({} if log_text is None else {"log_text": log_text}), **({} if as_asked is None else {"as_asked": as_asked})} if log_text is not None or as_asked is not None else data
            for tap in self.taps:
                tap(event, tapped)
            if tapped is not data and "reply_number" in tapped:
                data["reply_number"] = tapped["reply_number"]  # the menu's row and the page's are the same one
        with self._lock:
            if self.showcase is not picture:
                return
            if event in ("heard", "reply", "error", "route") and data.get("route") != "match" and (log_text is not None or not data.get("private")):
                saved = data if log_text is None else {**data, "text": log_text}
                self.log = (self.log + [{"event": event, **saved}])[-40:]
            self._send(event, data)

    def _send(self, event, data, *, only=None):
        picture = self.showcase
        guest = isinstance(picture, dict) and (picture.get("show") or {}).get("guest")
        msg = {"event": event, "time": time.time(), **(data if event in _LEVELS or guest else known_as.shown(data))}
        if event == "leaving":
            if not data.get("on"):
                self._clear_warning()
            elif self._notice and data.get("page") and not self.showcase:
                self._warning = msg = dict(msg, notice=self._notice)
        for q, without in self._clients.items():
            if only and self._boxes.get(q) != only or event == "partial" and data.get("private") and q in self._behind:
                continue
            if event in without or data.get("route") == "match" and "match" in without:
                continue
            try:
                q.put_nowait({**msg, "card": None} if q in self._behind and _off_wallpaper(msg.get("card")) else msg)
            except queue.Full:  # a page that is asleep, or stuck: it starts over from how things are by then
                if self.showcase:  # project() sees to it that the last clear screen gets there
                    continue
                with q.mutex:
                    q.queue.clear()
                q.put_nowait({"event": "again"})


def system_stats() -> dict:
    stats = {"host": platform.node(), "os": f"{platform.system()} {platform.release()}"}
    try:
        import psutil

        stats["cpu"] = psutil.cpu_percent(interval=None)
        stats["ram"] = psutil.virtual_memory().percent
        stats["disk"] = psutil.disk_usage(os.path.abspath(os.sep)).percent
        bat = psutil.sensors_battery()
        if bat:
            stats["battery"] = round(bat.percent)
            stats["plugged"] = bool(bat.power_plugged)
        stats["uptime"] = time.time() - psutil.boot_time()
    except Exception:
        pass
    return stats


CALENDAR_SECONDS = 300
FRAMES = "frame-src 'self' https://www.youtube-nocookie.com/embed/"  # nothing in a frame of his page can leave for elsewhere, taking what was typed into it along (gadget_page.py)
ENTRANCE_SECONDS = 60  # how long after he was started a page may still play his entrance
BACK_SECONDS = 8  # how long an open page takes to find Jarvis again after he restarted


def page_version() -> str:
    """Changes when the page itself does, so one left open through an update knows to load again."""
    return str(zlib.crc32("".join(f"{p.name}{p.stat().st_size}{p.stat().st_mtime_ns}" for p in sorted(STATIC.glob("*"))).encode()))


def is_local(host: str, port: int) -> bool:
    return host.lower() in (f"127.0.0.1:{port}", f"localhost:{port}")


class PageServer(ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        # A page can close even while we are still sending its headers. BrokenPipeError is a ConnectionError too.
        if not isinstance(sys.exc_info()[1], ConnectionError):
            super().handle_error(request, client_address)


class Server(OwnPort, PageServer):
    # A page asks for all its files at once. Windows refuses whoever doesn't fit in the queue (5 unless told otherwise), and a page
    # that is missing one of its scripts comes up blank.
    request_queue_size = 64


def listen(port: int, handler) -> Server:
    """On that port, or on any that is free if another copy of him keeps it: his window then still shows him, and not the other one."""
    try:
        return Server(("127.0.0.1", port), handler)
    except OSError as e:
        print(f"Port {port} is taken ({e}), perhaps by another copy of me. My window gets a port of its own.")
        return Server(("127.0.0.1", 0), handler)


class Hud:
    def __init__(self, cfg, weather=None, port: int = 7777):
        from ..centre import make_centre

        self.cfg, self.weather, self.port = cfg, weather, port
        self.bus = EventBus()
        h = cfg.raw.get("hud") or {}
        self.stage = Stage(self.bus, show_work=bool(h.get("show_work", True)), start=h.get("panels") or (),
                           overlay=Overlay() if h.get("overlay", True) else None)
        self.stage.colour = self.stage.usual_colour = colour_of(h.get("colour")) or "gold"
        self.stage.star_answers = bool(h.get("stars", True))
        self.stage.space = bool(h.get("space", True))
        self.stage.dance = bool(h.get("music", True))
        self.easy = self.stage.easy = Easy(self.bus, h.get("easy"))  # captions, larger text, contrast and less movement
        self.stage.song = bool(h.get("now_playing", True))
        self.stage.form = "figure" if str(h.get("form", "")).lower() == "figure" else "sphere"
        self.floating = self.stage.floating = Floating(self.bus, self.stage, orb=bool(h.get("orb", True)), corner=str(h.get("orb_corner", "bottom-right")),
                                                       name=str(cfg.raw.get("assistant_name", "Jarvis")))  # the small Jarvis over other windows
        folder = cfg.path(cfg.codex.get("workspace", "./workspace")) if hasattr(cfg, "codex") else Path("workspace")
        self.window = self.stage.own_window = AppWindow(self.bus, folder / "window", fullscreen=bool(h.get("fullscreen", True)), browsers=browsers)
        self.wallpaper = self.stage.wallpaper = Wallpaper(
            self.bus, folder / "wallpaper", lambda: self.url, on=bool(h.get("wallpaper", False)), where=str(h.get("wallpaper_screen", "main")).lower(),
            show_next=bool(h.get("wallpaper_next", True)), browsers=browsers, mac=self.window if IS_MAC else None,
            on_battery=h.get("wallpaper_on_battery") is True)
        self.stage.window = self.window.move
        self.centre = self.stage.centre = make_centre(cfg, self.stage, folder)  # his window as a wall of panels
        self.centre.window, self.centre.reopen = self.window, self.reopen
        self._known = (0.0, "")  # when the page of what he knows was asked for with no window open, and which part
        look = self.floating.minimised  # his app on a Mac says so itself, which needs no permission
        self.floating.minimised = lambda: self.window.away if self.window.by_app else look()
        self.brain = None  # set once there is one, for the reminders and pipelines panels
        self.requests: queue.Queue[str] = queue.Queue()  # typed on the HUD
        self.server: ThreadingHTTPServer | None = None
        self.can_mute = {"voice": True, "mic": True}  # which mute buttons have something to mute
        self.url = ""
        self.can_call = False  # clicking the core can start listening (voice mode with a wake word)
        self.home = bool(h.get("home", True))
        self._events: list[dict] | None = None  # today's calendar; None until it could be read
        self._events_day, self._events_at = None, 0.0
        self._reading = threading.Lock()
        self._entrance, self._claiming = 0.0, threading.Lock()  # until when his entrance can be played
        self.lock = LockScreen(self, str(h.get("lock_screen", "private")))
        self.wallpaper.lock = self.lock
        self.bar = Bar(self)
        self.quick = quick_ask.Quick(self)
        self.banners = None  # his notifications on a Mac (mac/banners.py), once there is somebody to have them
        self.song = None  # a SongPanel (song_panel.py), when the panel is on
        self.pick = lambda route: route  # the route with the model that would answer it now

    # --- what the page asks for -------------------------------------------
    def info(self) -> dict:
        if picture := self.bus.showcase:
            return {"name": "Jarvis", "user": "", "routes": [], "home": False, "log": [], "song": {"title": ""},
                    "state": self.bus.state, "off_record": self.bus.off_record and not visiting(self.brain), "away": "" if visiting(self.brain) else self.bus.away, "mic": {"mode": self.bus.mic.get("mode")}, "voice": self.bus.voice,
                    "window": self.window.info(), "hands": self.bus.camera, "recording": {} if visiting(self.brain) else recorder.shown() if (recorder := getattr(self.brain, "recordings", None)) else {},
                    "muted": self.bus.muted, "can_mute": self.can_mute, "can_call": self.can_call, "stage": picture, "easy": self.easy.now(), "page": page_version()}
        c = self.cfg
        return {
            "name": known_as.name(),
            "user": c.raw.get("user_name", "sir"),
            "routes": [{"name": r.name, "model": r.model, "effort": r.effort,
                        "fast": r.fast, **job(r)} for r in map(self.pick, c.routes.values())],
            "router": {"mode": c.router.get("mode", "llm"), "model": c.router.get("model", "")},
            "state": self.bus.state,
            "off_record": self.bus.off_record,
            "character": self.bus.character,
            "own": self.bus.own,
            "council": self.bus.council,
            "away": self.bus.away,
            "mic": self.bus.mic,
            "window": self.window.info(),
            "voice": self.bus.voice,
            "muted": self.bus.muted,
            "muted_until": self.bus.muted_until,
            "hands": hands.state() if (hands := getattr(self.brain, "hands", None)) else None,
            "missed": missed.state() if (missed := getattr(self.brain, "missed", None)) else {"on": False},
            "rewind": rewind.state() if (rewind := getattr(self.brain, "rewind", None)) else {"on": False},
            "subtitles": subtitles.state() if (subtitles := getattr(self.brain, "subtitles", None)) else {"on": False},
            "room": ears.state() if (ears := getattr(self.brain, "room_ears", None)) else {"on": False},
            "walkie": walkie.state() if (walkie := getattr(self.brain, "walkie", None)) else {"on": False},
            "always_allow": allow.shown() if (allow := getattr(self.brain, "always_allow", None)) else {"on": False},
            "remote": remote.shown() if (remote := getattr(self.brain, "remote", None)) else {"on": False},
            "can_mute": self.can_mute,
            "can_call": self.can_call,
            "home": self.home,
            "lesson": brain_lessons.shown() if (brain_lessons := getattr(self.brain, "lessons", None)) else {},
            "between": between.shown() if (between := getattr(self.brain, "between", None)) else {},
            "recording": recorder.shown() if (recorder := getattr(self.brain, "recordings", None)) else {},
            "watching": shown.shown_now() if (shown := getattr(self.brain, "shown", None)) else {},
            "wake": wake.shown() if (wake := getattr(self.brain, "wake_up", None)) else {"do": "end"},
            "fireworks": slate.shown() if (slate := getattr(self.brain, "clean_slate", None)) else None,
            "game": getattr(getattr(self.brain, "gaming", None), "playing", None),
            "sounds": bool((c.raw.get("hud") or {}).get("sounds", True)),
            "song": self.song.shown() if self.song else {"title": ""},
            "match": match.shown() if (match := getattr(self.brain, "match", None)) else {},
            "lyrics": self.stage.lyrics.shown() if self.stage.lyrics else {"on": False},
            "log": known_as.shown(self.bus.log),
            "stage": known_as.shown(self.stage.snapshot()),
            "easy": self.easy.now(),
            "helpers": self.stage.work(),
            "entrance": time.time() < self._entrance,
            "page": page_version(),
            "known": self._known[1] if time.time() - self._known[0] < 30 else None,
        }

    def claim_entrance(self) -> bool:
        """His entrance is played once each time he is started, by the first page to ask."""
        with self._claiming:
            due, self._entrance = time.time() < self._entrance, 0.0
        return due

    def status(self) -> dict:
        """What Jarvis is doing, for other programs on this PC (see lock.py). It may end up on
        a lock screen, so it never holds anything that was said."""
        return {"app": "jarvis", "name": "Jarvis" if visiting(self.brain) else known_as.name(), "state": self.bus.state,
                "mic": "open" if (lessons := getattr(self.brain, "lessons", None)) and lessons.shown()["on"] else self.bus.mic.get("mode", "off"), "speaking": self.bus.voice, "muted": self.bus.muted}

    def lists(self) -> dict:
        """What the home screen and the timers and pipelines panels show."""
        if self.bus.showcase:
            return {"timers": [], "pipelines": [], "events": None, "usage": [], "needs": {"items": [], "sure": False}, "centre": None}
        reminders = getattr(self.brain, "reminders", None)
        timers = [{"due": r.instant or r.due, "kind": r.kind, "what": r.what} for r in (reminders.coming() if reminders else [])]
        known = getattr(self.brain, "pipelines", None)
        learned = sorted(known.active() if known else [], key=lambda p: (-p.runs, -p.last_used))
        pipelines = [{"name": p.name, "triggers": list(p.triggers)[:3], "steps": len(p.steps),
                      # A phrase with nothing to fill in can be a button.
                      "run": next((t for t in p.triggers if "{" not in t), "") if p.steps else ""} for p in learned]
        return {"timers": timers, "pipelines": pipelines, "events": self.today(), "usage": self.usage(), "needs": self.needs(),
                "try": guide.starters() if (guide := getattr(self.brain, "guide", None)) else None, "centre": self.centre.data()}

    def needs(self) -> dict:
        """What needs the user today (needs.py)."""
        needs = getattr(self.brain, "needs", None)
        return needs.picture() if needs else {"items": [], "sure": False}

    def today(self) -> list[dict] | None:
        """Today's calendar as last read. Outlook can be slow, so it is read in the background."""
        outlook = getattr(getattr(self.brain, "actions", None), "outlook", None)
        if not self.home or not hasattr(outlook, "events"):
            return None
        due = time.time() - self._events_at > CALENDAR_SECONDS or self.stage.calendar_changed.is_set()
        if due and self._reading.acquire(blocking=False):
            self._events_at = time.time()
            self.stage.calendar_changed.clear()

            def read():
                try:
                    day = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
                    events = outlook.events(day, day + timedelta(days=1), launch=False)
                    if events is not None:  # Outlook was closed since: what it last said still holds
                        self._events = [{"start": e["start"].isoformat(), "end": e["end"].isoformat(), "all_day": e["all_day"],
                                         "title": e["subject"], "where": e["location"]} for e in events]
                        self._events_day = day.date()
                except Exception:  # not on Windows, or Outlook is busy: the home screen does without
                    pass
                finally:
                    self._reading.release()
            threading.Thread(target=read, name="calendar", daemon=True).start()
        return corrections.without(self._events, lambda e: e["title"] or "") if self._events_day == date.today() else None

    def usage(self) -> list[dict]:
        """How much of each plan is used, for the meters that count for every model."""
        s = getattr(self.brain, "services", None)
        if s is None:
            return []
        plans = [(name, list(m)) for name, m in s.meters.items() if name != "Claude"]
        if s.claude:
            plans.append(("Claude", list(s.claude.meters.values())))
        return [{"service": name, "period": "this week" if m.kind.startswith("weekly") else "this session",
                 "used": round(m.now()), "resets": m.resets_at} for name, meters in plans for m in meters if not m.model]

    def weather_json(self, shown: bool = False) -> dict:
        """The weather at home, or (shown) wherever Jarvis was last asked about."""
        if self.bus.showcase:
            return {"error": "Off for the show."}
        if not self.weather:
            return {"error": "Weather is off. Turn it on in Settings."}
        place = self.stage.forecast["place"] if shown else ""
        w = self.weather.at(place) if place else self.weather.latest()
        if w:
            return for_screen(w)
        if place:
            return {"error": "I can't get the weather there just now. Try a nearby city."}
        if self.weather.error:
            print(f"[weather] {self.weather.error}")
            return {"error": "Weather is offline. Check your internet connection."}
        return {"error": "No weather yet."}

    # --- server -------------------------------------------------------------
    def start(self, open_window: bool = True, returning: bool = False, quiet_app: bool = False):
        """returning: only away for an update, so the page is probably still open."""
        hud = self
        self.bus.pages = True
        h = self.cfg.raw.get("hud") or {}
        in_bar = h.get("start_in") == "top_bar" and h.get("top_bar", True) and self.window.app()
        if not quiet_app and not in_bar and not returning and (self.cfg.raw.get("hud") or {}).get("entrance", True) and self.bus.character == "jarvis":  # it is Jarvis who is put together in it
            self._entrance, self.bus.entrance = time.time() + ENTRANCE_SECONDS, True

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):  # keep the console for Jarvis
                pass

            def end_headers(self):
                """No other site may put any of this in a frame, where a click meant for that site would land on him."""
                self.send_header("X-Frame-Options", "SAMEORIGIN")
                self.send_header("Content-Security-Policy", "frame-ancestors 'self'")
                super().end_headers()

            def _send(self, code: int, body: bytes, ctype: str = "application/json", **headers: str):
                if getattr(self, "show_number", hud.bus.show_number) != hud.bus.show_number:
                    code, body = 409, b""  # a private request came back after the curtain went up
                self.send_response(code)
                for name, value in headers.items():
                    self.send_header(name.replace("_", "-"), value)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def _video(self, path: Path | None):
                """A video a piece at a time, from wherever the page asks: it can be far larger than the memory it should take."""
                try:
                    size = path.stat().st_size if path else 0
                except OSError:
                    size = 0
                if not size:
                    return self._send(404, b"", "text/plain")
                asked = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", "").strip())
                first, last = 0, size - 1
                if asked and asked[1]:
                    first, last = int(asked[1]), min(int(asked[2] or last), last)
                elif asked and asked[2]:
                    first = max(0, size - int(asked[2]))
                if first > last:
                    return self._send(416, b"", "text/plain", Content_Range=f"bytes */{size}")
                self.send_response(206 if asked else 200)
                self.send_header("Content-Type", "video/webm" if path.suffix.lower() == ".webm" else "video/mp4")
                self.send_header("Content-Length", str(last - first + 1))
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Cache-Control", "no-store")
                if asked:
                    self.send_header("Content-Range", f"bytes {first}-{last}/{size}")
                self.end_headers()
                left = last - first + 1
                try:
                    while left > 0 and not hud.bus.showcase:
                        with path.open("rb") as file:  # not kept open: the page can take minutes, and nobody could move or delete it
                            file.seek(last + 1 - left)
                            piece = file.read(min(left, 1_048_576))
                        if not piece:
                            break
                        self.wfile.write(piece)
                        left -= len(piece)
                except ConnectionError:  # the page has what it wanted, or is gone
                    pass
                self.close_connection = self.close_connection or left > 0

            def _json(self, data, code=200):
                self._send(code, json.dumps(data).encode("utf-8"))

            def _trusted(self) -> bool:
                """Only this PC's own HUD page. Checking Host as well as Origin keeps out web pages
                that point their own domain name at this address to read or command Jarvis."""
                if not is_local(self.headers.get("Host", ""), hud.port):
                    return False
                path = self.path.partition("?")[0]
                if path in ("/api/quick", "/api/bar", "/api/banner", "/quick/index.html"):
                    # Loopback also admits other logins. Only Jarvis.app gets the handoff key.
                    key = self.headers.get("X-Jarvis-App", "")
                    if not key and path == "/api/quick":
                        for cookie in self.headers.get("Cookie", "").split(";"):
                            if cookie.strip().startswith("jarvis_quick="):
                                key = cookie.strip().partition("=")[2]
                    once = path == "/quick/index.html" and hud.window.came_with(parse_qs(urlsplit(self.path).query).get("once", [""])[0])
                    if not once and (not key.isascii() or not secrets.compare_digest(key, hud.window.app_key)):
                        return False
                    if self.headers.get("Sec-Fetch-Site", "none") not in ("same-origin", "none"):
                        return False
                origin = self.headers.get("Origin")
                return not origin or (origin.startswith("http://") and is_local(origin[7:], hud.port))

            def _private_page(self):
                guard = getattr(hud.brain, "guard", None)
                remote = getattr(hud.brain, "remote", None)
                runner = getattr(hud.brain, "actions", None)
                return not (guard and guard.guarding or remote and remote.at_it()
                            or runner and runner._locked())

            def do_GET(self):
                if not self._trusted():
                    return self._send(403, b"forbidden", "text/plain")
                path = self.path.split("?")[0]
                if visiting(hud.brain) and (path.startswith("/quick/") or path == "/paper"):
                    return self._send(404, b"")
                if path.startswith("/api/") or path == "/paper":
                    self.show_number = hud.bus.show_number
                    if visiting(hud.brain) and not hud.bus.showcase:
                        return self._send(409, b"")  # between loading the switch and putting up the curtain
                    if hud.bus.showcase and path not in ("/api/info", "/api/status", "/api/lock", "/api/bar", "/api/lists", "/api/weather"):
                        return self._send(404, b"")
                    guard = getattr(hud.brain, "guard", None)
                    if guard and guard.guarding and path in ("/paper", "/api/settings", "/api/stars", "/api/view.jpg", "/api/rewind-picture"):
                        return self._send(404, b"")  # not for whoever is there
                if path == "/events":
                    return self._events()
                if path == "/api/info":
                    info = hud.info()
                    if "wallpaper=" in self.path and _off_wallpaper(info["stage"].get("card")):
                        info["stage"] = {**info["stage"], "card": None}
                    return self._json(info)
                if path == "/api/status":
                    return self._json(hud.status())
                if path == "/api/quick":
                    box = parse_qs(urlsplit(self.path).query).get("box", [""])[0]
                    if not hud.quick.allowed_box(box) or hud.quick.blocked():
                        return self._json({"ok": False}, 409)
                    return self._quick(box)
                if path == "/api/bar":
                    self.send_response(200)
                    self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    return hud.bar.stream(self.wfile)
                if path == "/api/lock":
                    return self._lock_screen()
                if path == "/api/weather":
                    return self._json(hud.weather_json(shown="shown" in self.path.partition("?")[2]))
                if path == "/api/lists":
                    return self._json(hud.lists())
                if path == "/api/guide":
                    return self._json(known_as.shown(hud.stage.guide()) if hud.stage.guide else {"topics": []})
                if path == "/api/settings":
                    return self._json(known_as.shown(hud.stage.settings()) if hud.stage.settings else {"pages": []})
                if path == "/paper":
                    paper = hud.stage.paper
                    return self._send(200, paper["page"].encode("utf-8"), "text/html; charset=utf-8") if paper else self._send(404, b"", "text/plain")
                if path == "/api/stars":
                    return self._json(hud.stage.stars() if hud.stage.stars else {"vaults": []})
                if path == "/api/view.jpg":
                    frame = hud.stage.frame
                    return self._send(200, frame, "image/jpeg") if frame else self._send(404, b"", "text/plain")
                if path == "/api/gadget":  # one of the little tools (gadget_page.py)
                    gadgets = getattr(hud.brain, "gadgets", None)
                    page, policy = gadgets.page(parse_qs(urlsplit(self.path).query).get("n", [""])[0]) if gadgets else ("", "")
                    return self._send(200, page.encode("utf-8"), "text/html; charset=utf-8", Content_Security_Policy=policy, **gadgets.headers) if page else self._send(404, b"", "text/plain")
                if path == "/api/cover":
                    art = hud.song.art if hud.song else b""
                    kind = picture_type(art)
                    return self._send(200, art, kind) if kind else self._send(404, b"", "text/plain")
                if path == "/api/edited":
                    from ..media_preview import serve

                    return serve(self, hud)
                if path == "/api/signing":  # the page with the user's signature on it, before they have said yes (sign_it.py)
                    from ..sign_it import serve

                    return serve(self, hud)
                if path == "/api/guard-photo":  # who touched the computer (guard.py)
                    guard = getattr(hud.brain, "guard", None)
                    got = guard.photo(parse_qs(urlsplit(self.path).query).get("id", [""])[0]) if guard else b""
                    return self._send(200, got, "image/jpeg") if got else self._send(404, b"", "text/plain")
                if path in ("/api/photo-review", "/api/file-review"):
                    review = getattr(hud.brain, "double_files" if path == "/api/file-review" else "double_photos", None)
                    key = parse_qs(urlsplit(self.path).query).get("key", [""])[0]
                    page = review.page(key) if review else None
                    return self._json(page) if page else self._send(404, b"")
                if path == "/api/picture":  # one of the pictures on a card (pictures.py)
                    asked, pictures = parse_qs(urlsplit(self.path).query), hud.stage.pictures
                    key, n = asked.get("key", [""])[0], asked.get("n", [""])[0]
                    got = pictures.picture(key, int(n)) if pictures and re.fullmatch(r"\d{1,2}", n) else b""
                    return self._send(200, got, "image/jpeg") if got else self._send(404, b"", "text/plain")
                if path == "/api/rewind-picture":  # the screen as it was (rewind.py), for the card that is up
                    asked, rewind = parse_qs(urlsplit(self.path).query), getattr(hud.brain, "rewind", None)
                    n = asked.get("n", [""])[0]
                    got = rewind.picture(asked.get("card", [""])[0], int(n)) if rewind and re.fullmatch(r"\d{1,9}", n) else b""
                    return self._send(200, got, "image/jpeg") if got else self._send(404, b"", "text/plain")
                if path == "/api/replay-video":  # the clip he goes through (replays.py), and no other file
                    replays = hud.stage.replays
                    return self._video(replays.file(parse_qs(urlsplit(self.path).query).get("key", [""])[0]) if replays else None)
                if path == "/api/preview":  # a drawing by a model (project_room.py), in a frame that can reach nothing
                    from ..project_room import PREVIEW_POLICY

                    room = getattr(hud.brain, "room", None)
                    page = room.page(self.path.partition("?n=")[2]) if room else ""
                    return self._send(200 if page else 404, page.encode("utf-8"), "text/html; charset=utf-8", Content_Security_Policy=PREVIEW_POLICY)
                if path == "/api/design":  # what the workshop has on its plate, to be drawn (workshop.py)
                    workshop = getattr(hud.brain, "workshop", None)
                    got = workshop.drawn(parse_qs(urlsplit(self.path).query).get("n", [""])[0]) if workshop else b""
                    return self._send(200 if got else 404, got, "application/json")
                if path == "/api/known":  # what he keeps about the user (known.py), or the things of one kind
                    if not self._private_page():
                        return self._json({"ok": False}, 403)
                    known, kind = getattr(hud.brain, "known", None), parse_qs(urlsplit(self.path).query).get("kind", [""])[0]
                    told = (known.rows(kind) if kind else known.page()) if known else None
                    return self._json(told or {"ok": False}, 200 if told else 404)
                if path == "/api/system":
                    return self._json(system_stats())
                name = "index.html" if path in ("/", "") else path.lstrip("/")
                file = (STATIC / name).resolve()
                if STATIC in file.parents and file.is_file():
                    more = {"Content_Security_Policy": FRAMES} if file.suffix == ".html" else {}
                    if file == STATIC / "quick/index.html":
                        if path != "/quick/index.html":
                            return self._send(403, b"")
                        more = {"Set_Cookie": f"jarvis_quick={hud.window.app_key}; Path=/api/quick; HttpOnly; SameSite=Strict",
                                "Content_Security_Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"}
                    return self._send(200, file.read_bytes(), TYPES.get(file.suffix, "application/octet-stream"), **more)
                self._send(404, b"not found", "text/plain")

            def do_POST(self):
                # Read the body before any answer: closing with it unread makes Windows drop the
                # connection, and the browser then sees an error instead of the 403.
                curtain = hud.bus.show_number
                visit = getattr(visiting(hud.brain), "visit", "")
                if not visit:
                    self.show_number = curtain
                most = {"/api/gadget": 100_000, "/api/helpers": 30_000, "/api/quick": 500_000, "/api/ask": 130_000}.get(self.path, 10_000)  # what is typed into a little tool is saved whole, and a right-click brings the whole text
                try:
                    size = int(self.headers.get("Content-Length", 0))
                    if self.path == "/api/quick" and size > most and not visit:
                        return self._json({"ok": False, "why": "That request is too long."}, 413)
                    length = max(0, min(size, most))
                except ValueError:
                    length = 0
                body = self.rfile.read(length)
                if not self._trusted():
                    return self._send(403, b"forbidden", "text/plain")
                guest = visiting(hud.brain)
                page = self.headers.get("X-Jarvis-Visit")
                if curtain != hud.bus.show_number or page is not None and (not guest or page != guest.page):
                    return self._json({"ok": False}, 409)
                if visit != getattr(guest, "visit", "") or guest and self.path not in ("/api/guest", "/api/ask", "/api/talk", "/api/mute", "/api/hands", "/api/window"):
                    return self._json({"ok": False}, 409)
                if self.path not in ("/api/guest", "/api/quick", "/api/banner", "/api/ask", "/api/stage", "/api/mute", "/api/card", "/api/talk", "/api/remote", "/api/entrance", "/api/hands", "/api/week", "/api/paper", "/api/needs", "/api/file-review", "/api/photo-review", "/api/pictures", "/api/replay", "/api/undo", "/api/leaving", "/api/missed", "/api/subtitles", "/api/room", "/api/walkie", "/api/rewind", "/api/video-captions", "/api/always-allow", "/api/helpers", "/api/thread", "/api/stop-recording", "/api/window", "/api/easy", "/api/settings", "/api/known", "/api/gadget", "/api/centre", "/api/guard", "/api/place", "/api/black-out"):
                    return self._send(404, b"not found", "text/plain")
                try:
                    sent = json.loads(body or b"{}")
                except (ValueError, RecursionError):
                    sent = {}
                sent = sent if isinstance(sent, dict) else {}
                guard = getattr(hud.brain, "guard", None)
                if self.path == "/api/guard":  # the PIN that calls him off, or a new one. It goes nowhere else
                    return self._json(guard.from_page(sent) if guard else {"ok": False})
                if hud.bus.showcase and self.path not in ("/api/guest", "/api/ask", "/api/talk", "/api/mute", "/api/hands", "/api/stop-recording", "/api/window", "/api/easy"):
                    return self._json({"ok": False}, 409)
                if guard and guard.guarding and self.path != "/api/entrance":  # whoever is at his window isn't known to be the user
                    return self._json({"ok": False}, 409)
                remote = getattr(hud.brain, "remote", None)
                if remote and (self.path not in FROM_THE_REMOTE or self.path == "/api/talk" and sent.get("on") is not False) and remote.at_it():  # there it can only be silenced
                    remote.refused()
                    return self._json({"ok": False}, 409)
                if self.path == "/api/guest":
                    if not guest:
                        return self._json({"ok": False}, 409)
                    try:
                        return self._json(guest.from_page(sent, visit))
                    except OSError:
                        return self._json({"ok": False, "said": "I couldn't save the owner check."}, 503)
                if self.path == "/api/banner":  # what was pressed on one of his notifications
                    return self._json(*hud.banners.post(sent)) if hud.banners else self._json({"ok": False}, 409)
                if self.path == "/api/quick":
                    return self._json(*hud.quick.post(sent))
                if self.path == "/api/black-out":
                    self.show_number = hud.bus.show_number
                    review = getattr(hud.brain, "black_out", None)
                    return self._json(review.from_page(sent) if review and not hud.lock.up else {})
                if self.path == "/api/remote":  # the page can only end it
                    return self._json({"ok": bool(remote and remote.end("his window"))})
                if self.path == "/api/helpers":
                    key, confirmed = sent.get("id"), sent.get("confirmed", False)
                    if "question" in sent:  # what is typed under a job's question
                        words = [sent.get(k) for k in ("question", "text")]
                        if set(sent) != {"id", "question", "text"} or not isinstance(key, str) or not all(isinstance(w, str) for w in words):
                            return self._json({"ok": False}, 400)
                        helpers = hud.stage.helpers
                        ok = bool(helpers and not hud.stage.presenting and helpers.answer(key, *words))
                        return self._json({"ok": ok, "jobs": hud.stage.work()})
                    if "open" in sent:  # a file that a finished job made
                        if set(sent) != {"id", "open"} or not isinstance(key, str) or type(sent["open"]) is not int:
                            return self._json({"ok": False}, 400)
                        helpers = hud.stage.helpers
                        return self._json({"ok": bool(helpers and not hud.stage.presenting and helpers.open(key, sent["open"]))})
                    if set(sent) - {"id", "confirmed"} or not isinstance(key, str) or not re.fullmatch(r"[0-9a-f]{32}", key) or type(confirmed) is not bool:
                        return self._json({"ok": False}, 400)
                    helpers = hud.stage.helpers
                    ok = bool(helpers and helpers.stop(key, confirmed, from_page=True))
                    return self._json({"ok": ok, "jobs": hud.stage.work()})
                if self.path == "/api/thread":  # the page of a longer job (thread_page.py)
                    page = getattr(getattr(hud.brain, "errands", None), "page", None)
                    if str(sent.get("id")).startswith("hands-"):  # what somebody and he said on WhatsApp (hands_free.py)
                        page = getattr(getattr(hud.brain, "actions", None), "hands_free", None)
                    return self._json(page.from_page(sent) if page else {"ok": False})
                if self.path == "/api/gadget":  # what is typed into a little tool, or that it went wrong
                    gadgets = getattr(hud.brain, "gadgets", None)
                    return self._json({"ok": bool(gadgets and gadgets.from_page(sent))})
                if self.path == "/api/known":  # something deleted there, or the page opened or closed by hand
                    if not self._private_page():
                        return self._json({"ok": False}, 403)
                    known = getattr(hud.brain, "known", None)
                    if "do" in sent:
                        hud._known = (0.0, "")
                    return self._json(*(known.from_page(sent) if known else ({"ok": False}, 404)))
                if self.path == "/api/stage":  # a panel opened or closed by hand
                    if sent.get("do") == "stop_party":
                        with page_change(hud.brain, "party"):
                            hud.stage.party_mode(False)
                        return self._json({"ok": True})
                    panel = sent.get("panel")
                    if panel not in PANELS or sent.get("do") not in ("show", "hide", "focus"):
                        return self._json({"ok": False}, 400)
                    if sent["do"] == "hide":
                        hud.stage.hide(panel)
                    elif panel == "guide":
                        hud.stage.show_guide(str(sent.get("topic") or ""))
                    elif panel == "settings":
                        hud.stage.show_settings(str(sent.get("page") or "")[:40])
                    else:
                        hud.stage.show(panel, focus=sent["do"] == "focus")
                    return self._json({"ok": True})
                if self.path == "/api/settings":  # one of his settings, or a page of them put back
                    settings = getattr(hud.brain, "settings", None)
                    if settings and isinstance(sent.get("hear"), str):  # a line in one of his voices (style.py)
                        return self._json(hud.brain.style.hear(sent["hear"]))
                    if not settings or not isinstance(sent.get("reset", sent.get("key")), str) or "reset" not in sent and "value" not in sent:
                        return self._json({"ok": False}, 400)
                    with page_change(hud.brain, "easy", "headsup", "welcome_back", "character"):
                        done = settings.reset(sent["reset"]) if "reset" in sent else settings.change(sent["key"], sent["value"])
                    return self._json({**done, "settings": settings.picture()})
                if self.path == "/api/card":  # an earlier or later card, or a line ticked off
                    n = sent.get("n")
                    do = {"turn": hud.stage.turn_card, "tick": hud.stage.tick}.get(str(sent.get("do")))
                    if do is None or not isinstance(n, int):
                        return self._json({"ok": False}, 400)
                    return self._json({"ok": do(n)})
                if self.path == "/api/talk" and sent.get("on") is False:
                    return self._json({"ok": hud.bus.stop_listening()})
                if self.path == "/api/talk":
                    ok = hud.can_call and not hud.bus.muted["mic"]
                    if ok:
                        hud.bus.call.set()
                    return self._json({"ok": ok})
                if self.path == "/api/entrance":
                    return self._json({"ok": hud.claim_entrance()})
                if self.path == "/api/stop-recording":
                    recorder = getattr(hud.brain, "recordings", None)
                    return self._json({"ok": bool(recorder and recorder.stop())})
                if self.path == "/api/hands":  # the page can only turn the camera off
                    hands = getattr(hud.brain, "hands", None)
                    if hands:
                        hands.turn_off()
                    return self._json({"ok": bool(hands)})
                if self.path == "/api/always-allow":  # nor can it turn that on: only off
                    allow = getattr(hud.brain, "always_allow", None)
                    if allow:
                        allow.turn_off()
                    return self._json({"ok": bool(allow)})
                if self.path == "/api/missed":  # likewise, it can only stop him hearing this PC
                    missed = getattr(hud.brain, "missed", None)
                    if missed:
                        missed.turn_off()
                    return self._json({"ok": bool(missed)})
                if self.path == "/api/video-captions":
                    editor = getattr(hud.brain, "video_captions", None)
                    if not editor or hud.stage.presenting or self.client_address[0] not in ("127.0.0.1", "::1"):
                        return self._json({"ok": False}, 403)
                    return self._json(editor.from_page(hud.stage, sent))
                if self.path == "/api/rewind":  # which picture is up. Otherwise only off
                    rewind = getattr(hud.brain, "rewind", None)
                    if rewind and sent.get("off") is True:
                        rewind.turn_off()
                        return self._json({"ok": True})
                    if not rewind or type(sent.get("n")) is not int:
                        return self._json({"ok": False}, 400)
                    return self._json({"ok": rewind.from_page(str(sent.get("card")), sent["n"])})
                if self.path == "/api/subtitles":  # and only turn these off
                    subtitles = getattr(hud.brain, "subtitles", None)
                    if subtitles:
                        subtitles.turn_off()
                    return self._json({"ok": bool(subtitles)})
                if self.path == "/api/room":  # and only stop listening to the room
                    ears = getattr(hud.brain, "room_ears", None)
                    if ears:
                        ears.turn_off()
                    return self._json({"ok": bool(ears)})
                if self.path == "/api/walkie":  # and only shut the microphone, or stop a friend's voice
                    walkie = getattr(hud.brain, "walkie", None)
                    return self._json({"ok": bool(walkie and walkie.hush())})
                if self.path == "/api/paper":  # folded away by hand
                    return self._json({"ok": hud.stage.paper_away()})
                if self.path == "/api/needs":  # one waved away
                    needs = getattr(hud.brain, "needs", None)
                    return self._json({"ok": bool(needs) and needs.skip(str(sent.get("skip") or ""))})
                if self.path == "/api/centre":  # a panel's cross, or the button that closes the wall
                    if sent.get("do") == "close":
                        hud.centre.close()
                        return self._json({"ok": True})
                    with page_change(hud.brain, "centre"):
                        removed = sent.get("do") == "hide" and hud.centre.take(sent.get("panel"))
                    return self._json({"ok": removed})
                if self.path in ("/api/photo-review", "/api/file-review"):
                    review = getattr(hud.brain, "double_files" if self.path == "/api/file-review" else "double_photos", None)
                    return self._json({"ok": bool(review and review.choose(sent))})
                if self.path == "/api/pictures":  # one was clicked, or the player says how the video is going
                    n, at, pictures = sent.get("n"), sent.get("at"), hud.stage.pictures
                    if not pictures or n is not None and type(n) is not int or at is not None and type(at) not in (int, float):
                        return self._json({"ok": False}, 400)
                    return self._json({"ok": pictures.from_page(str(sent.get("key")), str(sent.get("do")), n, at)})
                if self.path == "/api/replay":  # the clip has stopped where it was to, runs, or a moment was clicked
                    n, replays = sent.get("n"), hud.stage.replays
                    if not replays or n is not None and type(n) is not int:
                        return self._json({"ok": False}, 400)
                    return self._json({"ok": replays.from_page(str(sent.get("key")), str(sent.get("do")), n)})
                if self.path == "/api/place":  # they walked up to something in a memory palace by themselves
                    palaces = hud.stage.palaces
                    return self._json({"ok": bool(palaces) and palaces.from_page(str(sent.get("key")), str(sent.get("spot")))})
                if self.path == "/api/window":  # how his own window is, or a press of one of its buttons
                    if sent.get("do") == "open":  # also when started a second time (supervisor.py)
                        if sent.get("full") is True and hud.window.app():
                            if hud.bar.blocked():
                                return self._json({"ok": False})
                            hud.window.tell_app(fill=True, fullscreen=True)
                            return self._json({"ok": hud.window.raise_app()})
                        open_app_window(hud.url)
                        return self._json({"ok": True})
                    return self._json({"ok": hud.window.told(sent)})
                if self.path == "/api/easy":  # captions, larger text, contrast or less movement, chosen on the page
                    try:
                        with page_change(hud.brain, "easy"):
                            ok = hud.easy.set(**sent)
                        return self._json({"ok": ok})
                    except (ValueError, TypeError):
                        return self._json({"ok": False}, 400)
                if self.path == "/api/leaving":
                    return self._json({"ok": hud.bus.shown(sent.get("notice"))})
                if self.path == "/api/undo":  # the message that is about to go
                    actions = getattr(hud.brain, "actions", None)
                    return self._json({"ok": bool(actions and actions.last_moment.undo())})
                if self.path == "/api/week":  # a page that is in sight will show the user's week
                    return self._json({"ok": hud.bus.claim_week(sent.get("id"))})
                if self.path == "/api/mute":
                    what, on = sent.get("what"), sent.get("on")
                    if what not in ("voice", "mic") or not isinstance(on, bool):
                        return self._json({"ok": False}, 400)
                    from ..actions.noted import own_sound

                    before = dict(hud.bus.muted)
                    hud.bus.mute(what, on)
                    if not guest and getattr(hud.brain, "own_sound", None) and hud.brain.actions:
                        with page_change(hud.brain):
                            own_sound(hud.brain.actions, before)
                    return self._json({"ok": True})
                text = str(sent.get("text", "")).strip()
                if not text:
                    return self._json({"ok": False}, 400)
                if guest:
                    if "preview" in sent:
                        return self._json({"ok": False}, 409)
                    hud.requests.put(Question(text, visit))
                    return self._json({"ok": True})
                if "preview" in sent:
                    signing = getattr(hud.brain, "sign_it", None)
                    ready = signing and signing.ready
                    if (not ready or ready.source or ready.key != sent["preview"] or not ready.seen
                            or not signing._in_front(ready) or signing.brain.actions.pending is not ready.asked):
                        return self._json({"ok": False}, 409)
                hud.requests.put(known_as.heard(text))
                self._json({"ok": True})

            def _quick(self, box):
                """No unfiltered page events, even on a connection made before the screen was shared."""
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                q = hud.bus.subscribe(without=("music", "song", "match", "lyrics", "voice_level", "level"), behind=True, quick=box)
                hud.quick.connected(box, q)
                def send(event):
                    self.wfile.write(f"data: {json.dumps(event)}\n\n".encode())
                    self.wfile.flush()
                try:
                    if hud.quick.blocked():
                        return
                    ready = {"event": "ready", "easy": hud.easy.now(), "colour": hud.stage.colour,
                             "pending": hud.quick.pending(box),
                             "log": [e for row in hud.bus.log if row.get("quick") and (e := hud.quick.for_box(row, box))]}
                    if self.show_number != hud.bus.show_number or hud.quick.blocked():
                        return send({"event": "blocked"})
                    send(ready)
                    sweep = time.monotonic()
                    while self.server.fileno() >= 0:
                        try:
                            msg = q.get(timeout=2)
                        except queue.Empty:
                            msg = {"event": "ping"}
                        if time.monotonic() - sweep >= 2:
                            hud.quick.expire()
                            sweep = time.monotonic()
                        if msg["event"] == "again" or hud.quick.streams.get(box) is not q:
                            return
                        event = hud.quick.for_box(msg, box)
                        if self.show_number != hud.bus.show_number or not hud.quick.allowed_box(box) or hud.quick.blocked():
                            return send({"event": "blocked"})
                        if event or msg["event"] == "ping":
                            send(event or msg)
                finally:
                    hud.bus.unsubscribe(q)
                    hud.quick.disconnected(box, q)

            def _lock_screen(self):
                """For MacLock (see lock.py): a line of JSON whenever what it should draw changes, and short
                ones with how loud he ("loud") or the user ("level") is. A blank line now and then finds out
                that it has gone."""
                asked = parse_qs(urlsplit(self.path).query)
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                q, last, sent = hud.bus.subscribe(without=("music", "song", "lyrics", "match")), None, 0.0
                q.put({"event": "lock"})  # the first picture straight away
                hud.lock.arrived([v for v in "".join(asked.get("vaults", [])).split("|") if v][:60])
                try:
                    while self.server.fileno() >= 0:
                        events = []
                        try:
                            events.append(q.get(timeout=1))
                            while True:
                                events.append(q.get_nowait())
                        except queue.Empty:
                            pass
                        scene = hud.lock.scene()
                        lines = [scene] if scene != last else []
                        last = scene
                        for name, key in (("voice_level", "loud"), ("level", "level")):
                            heard = [e["value"] for e in events if e["event"] == name]
                            lines += [{key: heard[-1]}] if heard else []
                        if lines or time.time() - sent > 5:
                            self.wfile.write(("\n".join(map(json.dumps, lines)) + "\n").encode("utf-8"))
                            self.wfile.flush()
                            sent = time.time()
                finally:
                    hud.lock.left()
                    hud.bus.unsubscribe(q)

            def _events(self):
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(b"retry: 1000\n\n")  # so a page left open finds him soon after he is started again
                on = re.search(r"[?&]wallpaper=(\d)", self.path)  # his wallpaper, on this screen
                q = hud.bus.subscribe(hud.wallpaper.quiet(int(on[1])), behind=True) if on else hud.bus.subscribe()
                if on:
                    hud.wallpaper.joined(int(on[1]))
                    q.put({"event": "wallpaper", "screen": int(on[1]), "draw": hud.wallpaper.drawing(int(on[1]))})
                elif hud.stage.helpers and not hud.bus.showcase:
                    q.put_nowait({"event": "helpers"})  # work may have started between /api/info and subscribing
                try:
                    while self.server.fileno() >= 0:
                        try:
                            msg = q.get(timeout=15)
                            if msg["event"] == "again":  # it looks for him afresh once this has ended
                                return
                            if msg["event"] == "quick_done":
                                continue  # the confirmation detail belongs to the quick page alone
                            if hud.bus.showcase and msg["event"] not in (*_PUBLIC, "stage"):
                                continue
                            if msg["event"] == "stage":
                                page = ((msg.get("show") or {}).get("guest") or {}).get("page")
                                if page != getattr(visiting(hud.brain), "page", None):
                                    continue
                            if msg["event"] == "helpers":
                                msg = {**msg, "jobs": hud.stage.work()}
                            self.wfile.write(f"data: {json.dumps(msg)}\n\n".encode("utf-8"))
                        except queue.Empty:
                            self.wfile.write(b": keepalive\n\n")
                        self.wfile.flush()
                finally:
                    hud.bus.unsubscribe(q)

        self.server = listen(self.port, Handler)
        if self.port and self.port == self.server.server_address[1]:
            self.lock.started(self.port)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]  # in case port 0 asked for any free port, or his was taken
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{self.port}/"
        self.url = url
        print(f"HUD running at {url}")
        self.window.url = url
        if quick_ask.IS_MAC and self.window.app():
            self.window.tell_app()  # an app already open across a restart also needs the new key
        WINDOWS[url] = self.window
        if self.weather:
            threading.Thread(target=self.weather.latest, daemon=True).start()
        wallpaper = self.wallpaper.mac and self.wallpaper.on and self.wallpaper.available
        if ((in_bar or quiet_app) and (h.get("top_bar", True) or self.quick.available) or wallpaper and not open_window) and self.window.app():
            self.window.quiet()
        elif open_window and (returning or hud_there()):  # or his window is still open from before, with his wreck in it
            threading.Thread(target=self._open_unless_back, args=(url,), daemon=True).start()
        elif open_window:
            open_app_window(url)
        return url

    def reopen(self):
        """Open his window again, if it was closed."""
        if self.url and not self.bus.watched():
            open_app_window(self.url)

    def show_known(self, do: str, about: str = ""):
        """Open or close the page of what he knows about the user (known.py). A window that has to be opened first asks for it itself."""
        if do == "forget":  # the conversation was deleted, which his window shows too
            self.bus.log.clear()
            self.stage.forget_cards()
        elif do == "open" and not self.bus.watched():
            self._known = (time.time(), about)
            self.reopen()
            return
        else:
            self._known = (0.0, "")
        self.bus.publish("known", do=do, about=about)
        if do == "open":
            self.stage.window("front")

    def _open_unless_back(self, url: str):
        until = time.time() + BACK_SECONDS
        while time.time() < until:
            if self.bus.watched():
                if self.window.take_over():  # that was the kind he had before he had a window of his own
                    time.sleep(0.5)
                    open_app_window(url)
                return
            time.sleep(0.2)
        open_app_window(url)

    def stop(self):
        self.quick.stop()
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.bus.end_streams()
            if WINDOWS.get(self.url) is self.window:
                WINDOWS.pop(self.url)


WINDOWS: dict[str, AppWindow] = {}  # his own window, by the address of the page in it


def browsers() -> list[Path]:
    """The browsers on this computer that can open a window with nothing but a page in it, best first."""
    if os.environ.get("JARVIS_CHECK_SAYS"):  # tests/live_start.py runs him, perhaps on a computer somebody is using
        return []
    candidates = []
    if sys.platform == "win32":
        for base in (os.environ.get("ProgramFiles(x86)", ""), os.environ.get("ProgramFiles", ""),
                     os.environ.get("LOCALAPPDATA", "")):
            if base:
                candidates += [Path(base) / "Microsoft/Edge/Application/msedge.exe",
                               Path(base) / "Google/Chrome/Application/chrome.exe"]
    if sys.platform == "darwin":
        candidates += [Path(base).expanduser() / f"{app}.app/Contents/MacOS/{app}" for app in ("Google Chrome", "Microsoft Edge", "Brave Browser")
                       for base in ("/Applications", "~/Applications")]
    for name in ("msedge", "google-chrome", "chromium", "chrome"):
        found = shutil.which(name)
        if found:
            candidates.append(Path(found))
    return [exe for exe in candidates if exe.is_file()]


def open_app_window(url: str):
    """Open the HUD in a window of its own (window.py), else in a normal tab."""
    if os.environ.get("JARVIS_CHECK_SAYS"):  # tests/live_start.py runs him, perhaps on a computer somebody is using
        return
    if url in WINDOWS and WINDOWS[url].open(url):
        return
    webbrowser.open(url)


class HudSpeaker:
    """Wraps a speaker so the HUD knows when Jarvis is talking.

    A "one moment" line said while a model is thinking keeps the HUD on THINKING
    (with the voice shown on top), so the state doesn't flicker between the two.
    While Jarvis talks and barge-in is on, the mic shows "interrupt".
    """

    def __init__(self, inner, bus: EventBus):
        self.inner, self.bus = inner, bus
        inner.muted = lambda: bus.muted["voice"]
        inner.on_level = lambda level: bus.publish("voice_level", value=round(level, 3))
        from ..voice_out import PrivateLine

        def caption(sentence):
            if not isinstance(sentence, PrivateLine):
                bus.publish("caption", text=str(sentence))
        inner.on_sentence = caption
        self.barge_armed = False  # set by the voice loop when talking over Jarvis cuts in
        self._turn = threading.RLock()  # one thing at a time, or the end of one would say that he is quiet while the next is heard
        self._cut: tuple[str, dict] | None = None  # the state and the mic from before what he was cut off in

    def __getattr__(self, name):  # interrupt(), resume(), speaking... come from the real speaker
        return getattr(self.inner, name)

    def say(self, text, began=None, pace: float = 1.0):
        with self._turn:  # the curtain may have gone up while waiting for the previous line
            if self.bus.showcase:
                text = self.bus.share.aloud(text) if self.bus.share else None
                if text is None:
                    return
            self._say(text, began, pace)

    def resume(self):
        getattr(self.inner, "resume", lambda: None)()  # the built-in voice has none
        cut, self._cut = self._cut, None
        if cut and self.bus.state == "speaking":  # hushed by typing or by hand, so the voice loop isn't listening instead
            if self.bus.mic.get("mode") == "interrupt":
                self.bus.publish("mic", **cut[1])
            self.bus.publish("state", state=cut[0])

    def say_public(self, text, began=None, pace: float = 1.0):
        """text: a string, or pieces of a streamed answer (shown by the caller as they come).
        began and pace: for reading aloud (see StreamingSpeaker.say). Each line is then shown as it starts."""
        with self._turn:
            self._say(text, began, pace)

    def _say(self, text, began, pace):
        before, mic_before = self.bus.state, dict(self.bus.mic)
        filler = before in ("routing", "thinking") or bool(self.bus.showcase and self.bus.showcase["show"]["cue"] not in ("end", "sharing"))
        shown = text if isinstance(text, str) else ""
        if not filler:
            self.bus.publish("state", state="speaking", text=shown)
        self.bus.publish("voice", on=True, text=shown)
        if self.barge_armed:
            self.bus.publish("mic", mode="interrupt")
        try:
            if began is None:
                self.inner.say(text)
            else:
                self.inner.say(text, lambda s: (self.bus.publish("partial", text=str(s)), began(s)), pace)
        finally:
            self.bus.publish("voice", on=False)
            if getattr(self.inner, "last_interrupted", False):
                self._cut = (before if before != "speaking" else "idle", mic_before)
                return  # the user cut in: the voice loop has already switched to listening
            if self.barge_armed:
                self.bus.publish("mic", **mic_before)
            if not filler:
                self.bus.publish("state", state=before if before != "speaking" else "idle")
