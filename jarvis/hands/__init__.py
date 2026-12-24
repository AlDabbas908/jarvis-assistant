"""Hand gestures at the webcam: wave to dismiss Jarvis, raise a palm to pause the music (or to stop him talking).

The camera is off until the user says "turn on hand gestures", and off again when they say so or click "Camera on" on the HUD.
The looking is done by a program of its own (camera.py), on this computer. It isn't running, so the camera is free and nothing is
used, while gestures are off, a game is on, the lock screen is up or the user is on a call.

What a gesture does is decided in main.py (_watch_hands). This looks after the switch, the camera program and what the HUD shows.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from ..mac import IS_MAC, ask_to_allow
from ..personality import normalize

LOOK_EVERY = 1.0      # seconds between looks at whether the camera should be on
FIRST_PICTURE = 7.0   # how long "turn on hand gestures" waits for the camera before he answers
SILENT = 20.0         # the camera program tells us it is alive every 2 seconds. This long without: start it again
TRY_AGAIN = 30.0      # after losing the camera
SHOW_DONE = 3.0       # seconds the HUD says what a gesture did

_IT = r"(?:the |my |your )?(?:hand (?:gestures?|signals?|controls?)|gestures?(?: controls?)?)"
_CAMERA = r"(?:the |my |your )?(?:web ?)?cam(?:era)?"
_ON = re.compile(rf"(?:turn|switch|put) (?:back )?on {_IT}|(?:turn|switch|put) {_IT} (?:back )?on|(?:start|enable|activate|use) {_IT}|{_IT}(?: back)? on|"
                 r"(?:start watching|watch(?: out)?(?: for)?|look(?: out)? for) my hands?(?: gestures?| signals?)?|let me (?:control|use) you with my hands?")
_OFF = re.compile(rf"(?:turn|switch) off {_IT}|(?:turn|switch) {_IT} off|(?:stop|disable|deactivate|end) {_IT}|{_IT} off|"
                  r"(?:stop|quit) (?:watching|looking at) (?:me|my hands?)(?: gestures?)?")
_CAMERA_OFF = re.compile(rf"(?:turn|switch) off {_CAMERA}|(?:turn|switch) {_CAMERA} off|(?:stop|close|let go of) (?:using )?{_CAMERA}|{_CAMERA} off")
_IS_ON = re.compile(rf"(?:are|is) {_IT} (?:on|off|working)|(?:are you|is jarvis) (?:watching me|using {_CAMERA}|looking at me)|is your (?:web ?)?cam(?:era)? (?:on|off)|"
                    rf"(?:can you|do you) see (?:me|my hands?)")
_WHICH = re.compile(rf"what (?:hand )?(?:gestures?|signals?) (?:are there|can i (?:use|do|make)|do you (?:know|have|understand|see))|how do {_IT} work|(?:what|which) are {_IT}")
_POLITE = re.compile(r"^(?:(?:please|and|ok|okay|can you|could you|will you|would you|now) )+|(?: (?:please|sir|thanks|jarvis|for me|now|again))+$")

HOW = "Wave to dismiss me, or hold up a palm to pause the music"


def _asked(text: str) -> str:
    """on, off, camera off, is it on or which: what is asked about hand gestures. "" for anything else."""
    t = normalize(text)
    if _IS_ON.fullmatch(t):  # "can you see me" isn't "please see me"
        return "is on"
    while _POLITE.search(t):
        t = _POLITE.sub("", t)
    return next((what for what, p in (("on", _ON), ("off", _OFF), ("camera off", _CAMERA_OFF), ("is on", _IS_ON), ("which", _WHICH)) if p.fullmatch(t)), "")


class HandGestures:
    def __init__(self, user: str = "sir", *, models: Path, file: Path | None = None, camera: str = "", start=None, clock=time.monotonic):
        """models: the folder the two hand models are kept in. file: remembers whether gestures are on. camera: part of the name of the one to use.
        start: starts the camera program, for tests."""
        self.user, self.models, self.file, self.camera = user, models, file, camera
        self.busy = lambda: ""       # why the camera has to stay off just now ("a game"), or ""
        self.do = lambda move: ""    # acts on "wave" or "palm" and gives a few words for the HUD, or ""
        self.tell = lambda text: None     # says something out loud unprompted
        self.show = lambda **state: None  # tells the HUD
        self.on = bool(self._kept())
        self.name = ""               # the camera in use
        self._start, self._clock = start or self._program, clock
        self._program_now = None
        self._heard = 0.0            # when the camera program last said anything
        self._ready = threading.Event()   # it can see, or it has failed
        self._trouble: dict = {}     # why it failed
        self._note, self._seen, self._did, self._did_at = "", False, "", 0.0
        self._again = 0.0            # not to be started before this
        self._owed = False           # he said he would say when the camera is ready
        self._moving = threading.Lock()  # one gesture at a time
        self._lock = threading.RLock()
        self._wake = threading.Event()
        self._closed = False

    # ---------- by voice ----------
    def handle(self, text: str, away: bool = False) -> str | None:
        """The reply to something about hand gestures, or None. away: asked from the phone or the other computer."""
        asked = _asked(text)
        if asked == "on":
            if away:
                return f"I only turn the camera on when you ask me at the computer itself, {self.user}."
            return self._turn_on()
        if asked == "off" or (asked == "camera off" and self.on):
            was = self.on
            self.turn_off()
            return f"Hand gestures are off, and so is the camera, {self.user}." if was else f"They're already off, {self.user}. So is the camera."
        if asked == "is on":
            return self._about()
        if asked == "which":
            return f"{HOW}, {self.user}. Hold it up again and the music carries on. " + (
                "" if self.on else "They're off just now. Say “turn on hand gestures” first.")
        return None

    def _turn_on(self) -> str:
        if self.on and self._ready.is_set() and not self._trouble:
            return f"They're already on, {self.user}. {HOW}."
        from .reader import there

        first = not there(self.models)
        with self._lock:
            self.on, self._again, self._trouble = True, 0.0, {}
            self._ready.clear()
        self._keep()
        self.check()
        why = self.busy()
        if why:
            return f"They'll be on once you're done with {why}, {self.user}. {HOW}."
        self._ready.wait(FIRST_PICTURE)
        with self._lock:
            trouble, self._owed = dict(self._trouble), not self._ready.is_set()
        if trouble:
            self.turn_off()
            return self._why(trouble)
        if self._owed:
            return "I need to fetch what I use to see hands first. It's small, and only this once. I'll say when I'm ready." if first else \
                "The camera is taking its time. I'll say when I can see you."
        return self._can_see()

    def _can_see(self) -> str:
        return f"I'm watching through {self._named()}, {self.user}. {HOW}. The picture stays on this computer and is never kept. Say “hand gestures off” to stop."

    def _named(self) -> str:
        return f"the {self.name}" if self.name else "the camera"

    def _about(self) -> str:
        if not self.on:
            return f"No, {self.user}. Hand gestures are off, and so is the camera."
        if why := self.busy():
            return f"Hand gestures are on, but the camera is off because of {why}, {self.user}."
        if self._trouble:
            return self._why(self._trouble)
        if self._note:
            return f"They're on, but {self._named()} isn't giving me a moving picture, {self.user}.{self._phone_hint()}"
        return f"Yes, {self.user}. I can see through {self._named()}, only to catch a wave or a raised palm. Nothing is kept."

    def _why(self, trouble: dict) -> str:
        kind, name = trouble.get("kind"), trouble.get("camera") or ""
        if kind == "models":
            return f"I couldn't get what I need to see hands, {self.user}. Check the internet and ask me again."
        if kind == "unknown":
            return f"I can't find a camera called {name}, {self.user}. It's the name in my settings, under gestures."
        if kind == "none":
            return f"I can't find a camera on this computer, {self.user}."
        if IS_MAC and kind == "closed":
            return ask_to_allow("use the camera", "Camera")
        self.name = name or self.name
        return f"I couldn't get a picture from {self._named()}, {self.user}. Something else may be using it.{self._phone_hint()}"

    def _phone_hint(self) -> str:
        from .camera import LATER

        return " If it's your phone's camera, open its app there." if LATER.search(self.name) else ""

    # ---------- the switch ----------
    def turn_off(self):
        with self._lock:
            self.on, self._owed = False, False
            self._trouble = {}
            self._stop()
        self._keep()
        self._publish()

    def _kept(self) -> bool:
        try:
            return bool(self.file and json.loads(self.file.read_text(encoding="utf-8")).get("on"))
        except (OSError, ValueError, AttributeError):
            return False

    def _keep(self):
        if self.file:
            try:
                self.file.parent.mkdir(parents=True, exist_ok=True)
                self.file.write_text(json.dumps({"on": self.on}), encoding="utf-8")
            except OSError as e:
                print(f"(whether hand gestures are on couldn't be saved: {e})")

    # ---------- the camera program ----------
    def run(self):
        """Keep the camera on while it should be, for ever (on its own thread)."""
        while not self._closed:
            try:
                self.check()
            except Exception as e:
                print(f"[gestures] {e.__class__.__name__}: {e}")
            self._wake.wait(LOOK_EVERY)
            self._wake.clear()

    def check(self):
        why = self.busy() if self.on else ""
        with self._lock:
            now, running = self._clock(), self._program_now is not None
            if running and (not self.on or why or self._closed):
                self._stop()
            elif running and now - self._heard > SILENT:
                self._stop()
                self._again = now + TRY_AGAIN
                if not self._ready.is_set():
                    self._failed({"kind": "closed", "camera": self.name})
            elif not running and self.on and not why and not self._closed and now >= self._again:
                self._go()
        if self._did and self._clock() - self._did_at > SHOW_DONE:
            self._did = ""
        self._publish()

    def _go(self):
        self._ready.clear()
        self._trouble, self._note, self._seen, self._heard = {}, "", False, self._clock()
        try:
            self._program_now = program = self._start()
        except OSError as e:
            self._failed({"kind": "closed", "why": str(e)})
            return
        threading.Thread(target=self._listen, args=(program,), name="gestures", daemon=True).start()

    def _stop(self):
        program, self._program_now = self._program_now, None
        self._seen, self._note = False, ""
        if program:
            try:
                program.kill()  # which lets go of the camera at once
                program.wait(5)
            except (OSError, subprocess.SubprocessError):
                pass

    def _program(self):
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        args = [sys.executable, "-m", "jarvis.hands.camera", "--models", str(self.models.resolve()), *(["--camera", self.camera] if self.camera else [])]
        return subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                                cwd=Path(__file__).resolve().parents[2], creationflags=flags)

    def _listen(self, program):
        for line in program.stdout:
            try:
                told = json.loads(line)
            except ValueError:
                continue
            if self._program_now is not program:
                return
            self._heard = self._clock()
            self._take(told)
        with self._lock:
            if self._program_now is program:  # it stopped by itself
                self._program_now = None
                if not self._trouble:
                    self._failed({"kind": "gone", "camera": self.name})
        self._publish()

    def _take(self, told: dict):
        event = told.get("event")
        if event == "ready":
            self.name = str(told.get("camera") or "")
            with self._lock:
                self._ready.set()
                owed, self._owed = self._owed, False
            if owed:
                self._say(self._can_see())
        elif event == "failed":
            print(f"[gestures] no camera: {told.get('why') or told.get('kind')}")
            with self._lock:
                self._failed(told)
        elif event == "hand":
            self._seen = bool(told.get("seen"))
        elif event == "picture":
            self._note = "" if told.get("ok") else "No picture from the camera"
        elif event == "move":
            threading.Thread(target=self._act, args=(str(told.get("move")),), daemon=True).start()  # finding out what plays takes a second
        self._publish()

    def _failed(self, trouble: dict):
        self._trouble, self._seen = trouble, False
        self._again = self._clock() + TRY_AGAIN
        owed, self._owed = self._owed, False
        self._ready.set()
        if owed:
            self.on = False
            self._keep()
            self._say(self._why(trouble))

    def _say(self, text: str):
        """On a thread of its own: he may be in the middle of something that needs an answer from here first."""
        threading.Thread(target=self.tell, args=(text,), daemon=True).start()

    def _act(self, move: str):
        if not self._moving.acquire(blocking=False):
            return
        try:
            did = self.do(move)
        except Exception as e:
            print(f"[gestures] {e.__class__.__name__}: {e}")
            did = ""
        finally:
            self._moving.release()
        if did:
            self._did, self._did_at = did, self._clock()
            self._publish()

    # ---------- the HUD ----------
    def state(self) -> dict:
        """on: whether gestures are. live: whether the camera is, which is what has to be plain to see."""
        live = self._program_now is not None
        note = "" if live or not self.on else self.busy()
        text = (self._did or self._note or "Camera on") if live else f"Camera off: {note}" if note else "Camera lost" if self._trouble else "Camera off"
        return {"on": self.on, "live": live, "seen": live and self._seen, "done": live and bool(self._did), "text": text}

    def _publish(self):
        now = self.state()
        if now != getattr(self, "_shown", None):
            self._shown = now
            self.show(**now)

    def close(self):
        self._closed = True
        with self._lock:
            self._stop()
        self._wake.set()


def make_hands(cfg, keep: bool = True) -> HandGestures | None:
    """From the `gestures:` section of the config. keep=False: nothing is read or saved (tests)."""
    c = cfg.raw.get("gestures") or {}
    if not c.get("enabled", True):
        return None
    models = cfg.path(cfg.voice.get("voices_dir", "./voices")) / "hands"
    file = cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_gestures.json" if keep else None
    return HandGestures(cfg.raw.get("user_name", "sir"), models=models, file=file, camera=str(c.get("camera") or ""))
