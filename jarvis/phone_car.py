"""Talking to Jarvis in the car: "Hey Siri, talk to Jarvis", through CarPlay or with the phone in a holder.

CarPlay opens no web page, and an app in it needs Apple's leave. But Siri runs the user's own shortcuts there, and asks for
what they need by voice. So this is a second shortcut (tools/make_shortcut.py car), next to the one for the button
(phone_button.py), which can't be used here: that one takes dictation on the phone's own screen. It comes in by the same line,
past the same checks, with a key of its own that does nothing else and that tells him they are driving.

Someone who drives can't look at an alert or at a page, and must not be left in silence. So where the button gives up and
sends an alert, this one keeps the line: every few seconds the phone is told what there is so far, and asks again ("next").
- "ask": he asked something, listen for the answer
- "wait": there is more to come, ask again at once
- "end": that was all"""
from __future__ import annotations

import json
import re
import threading
import time

import numpy as np

from .hud import STATIC
from .personality import normalize
from .phone_button import SHOWN_FOR, as_wav, kind

FILE = STATIC / "phone" / "jarvis-car.shortcut"  # signed by Apple's tool on a Mac, as an iPhone takes no other. It holds no key
NAME = "/Talk%20to%20Jarvis.shortcut"  # where the phone gets it. The shortcut is called after it, and Siri goes by that name
PATIENCE = 8.0         # seconds the phone waits before it hears that he is on it, and between looks after that
ENOUGH = 45.0          # seconds of sound that are worth going on the road with at once, rather than wait for more: an episode, say
QUIET = 3              # looks without a word, before he says again that he is on it
GIVE_UP = 120.0        # seconds without anything new, before they are told that it will take longer
SIRI = 8.0             # seconds from "Hey Siri" to the next thing asked, in which nothing more was heard
GONE = 30.0            # seconds after his voice has ended in which the phone should have asked for the rest. If not, it is an alert

_CAR = r"(?:(?:apple |my |the |my car's )?car ?play|(?:my|the) car)"
_YOU = r"(?:you|yourself|jarvis)"
_WANT = r"(?:help me |let me |i want to |can you |can i |how do i |how can i )?"
_ASKED = re.compile(rf"(?:please )?{_WANT}(?:(?:set {_YOU} up|(?:set up|add|connect|put|get|use|install) {_YOU}) (?:in|on|to|with|for|through) {_CAR}|(?:set up|connect) {_CAR}|(?:set up|add|connect|get|use|install) (?:apple )?car ?play)(?: please)?|"
                    rf"(?:let me |i want to |can i |how (?:do|can) i )(?:call|talk to|speak to|reach|use) {_YOU} (?:(?:in|from|on|through|with|over) {_CAR}|(?:while|when) (?:i'm |i am )?driving)")
_SIRIS = re.compile(r"(?:please )?(?:(?:use|speak (?:with|in)|talk (?:with|in)|answer (?:with|in)) siri(?:'s|s)? voice|let siri (?:speak|talk|answer|read)(?: for you)?|have siri (?:speak|talk|answer|read)(?: for you)?) (?:in|when i'm in) (?:my|the) car")
_HIS = re.compile(r"(?:please )?(?:use|speak (?:with|in)|talk (?:with|in)|answer (?:with|in)) your (?:own |normal )?voice (?:in|when i'm in) (?:my|the) car")


class _Request:
    """One thing asked from the car, from the question to its last word."""

    def __init__(self, lines, begun: threading.Event):
        self.lines, self.begun = lines, begun
        self.done, self.over = threading.Event(), threading.Event()  # dealt with; all of it told
        self.private = False
        self.said: list[str] = []      # not told yet
        self.sound: list[bytes] = []   # not told yet
        self.rate = 24000
        self.last = ""                 # his last words, whether told or not
        self.told = False              # something of the answer was
        self.quiet = 0                 # looks without a word
        self.playing = 0.0             # seconds of sound the phone was given last, and may not have played to the end
        self.given_at = 0.0
        self.read = False              # he is reading something out, and keeps the place in it
        self.lost = False
        self.until = self.new_at = 0.0
        self._lock = threading.Lock()

    def follow(self, bytes_of):
        try:
            for raw in self.lines:
                e = json.loads(raw) if raw.strip() else {}
                with self._lock:
                    if (e.get("said") or {}).get("who") in ("him", "fault"):
                        self.private |= bool(e["said"].get("private"))
                        self.last = e["said"]["text"]
                        self.said.append(self.last)
                    self.read = self.read or "read" in e
                    if "sound" in e:
                        self.sound.append(bytes_of(e["sound"]))
                        self.rate = e["rate"]
        finally:
            self.done.set()

    def length(self) -> float:
        """Seconds of sound that wait to be told."""
        with self._lock:
            return sum(map(len, self.sound)) / 2 / self.rate

    def wait(self, longest: float):
        """Until it is dealt with, there is enough to go on with, or it has taken that long."""
        by = time.monotonic() + longest
        while (left := by - time.monotonic()) > 0 and not self.done.wait(min(left, 0.1)):
            if self.length() >= ENOUGH:
                return

    def take(self, own: bool) -> tuple[str, list[bytes], bool]:
        """What is new, in words and as sound, and whether that is the end of it. own: in his own voice."""
        done = self.done.is_set()  # first, so nothing that comes meanwhile is left behind
        with self._lock:
            if own and self.sound or done or not own:
                said, sound, self.said, self.sound = self.said, self.sound, [], []
                return " ".join(said), sound, done
        return "", [], done  # the words are there before his voice is: they go together


class Car:
    KIND = "car"               # what its key is for (phone_button.py, kind)
    HOW = {"driving": True}    # how a request comes in (Phone.turn)

    def __init__(self, phone, clock=None):
        self.phone = phone
        self.clock = clock or phone.clock
        self.own_voice = lambda: True              # False: Siri reads his answers. Set by main, from phone.car_voice
        self.set_voice = lambda own: {"ok": False}  # keeps that. Set by main
        self.unheard = lambda secs: None           # the place in what he reads out goes back by that much. Set by main
        self._on: dict[str, _Request] = {}         # by the fingerprint of a car's key: what is being dealt with
        self._asked = float("-inf")                # when the steps were asked for by voice

    @staticmethod
    def there() -> bool:
        return FILE.is_file()

    @property
    def ready(self) -> bool:
        """The same, for what is listed only where he can do it: the guide and the settings."""
        return self.there()

    # ---------- setting it up ----------
    def handle(self, text: str) -> str | None:
        """What to say to "set yourself up in my car" or "use Siri's voice in the car", else None."""
        t, phone = normalize(text.replace("’", "'")), self.phone
        siris = bool(_SIRIS.fullmatch(t))
        if not siris and not _HIS.fullmatch(t) and not _ASKED.fullmatch(t):
            return None
        if not self.there():
            return f"This version of me can't do that yet, {phone.user}."
        if siris or _HIS.fullmatch(t):
            if not self.set_voice(not siris)["ok"]:
                return f"I couldn't keep that, {phone.user}."
            return f"Very good, {phone.user}. In the car, Siri will read my answers." if siris else f"Very good, {phone.user}. In the car you'll hear me."
        if not any(not p.get("button") and p["name"] not in ("iPad", "tablet") for p in phone.phones):  # CarPlay is an iPhone's
            return f"Your iPhone has to be connected first, {phone.user}. Say connect my phone, then ask me again."
        self._asked = phone.clock()
        return f"Open me on your iPhone before you drive, {phone.user}. The steps are there."

    def shown(self, mark: str) -> str:
        """What the page of the phone with this fingerprint does about it: "show" the steps, "offer" them, or nothing ("set", "")."""
        if not self.there():
            return ""
        if self.phone.clock() - self._asked < SHOWN_FOR:
            return "show"
        return "set" if any(p.get("button") == mark and kind(p) == self.KIND for p in self.phone.phones) else "offer"

    def new_key(self, mark: str) -> str | None:
        key = self.phone.button.new_key(mark, self.KIND)
        if key:
            self._asked = float("-inf")
        return key

    def is_key(self, mark: str) -> bool:
        """Whether this is the fingerprint of a key for this, and not a button's."""
        with self.phone._lock:
            return any(p["key"] == mark and kind(p) == self.KIND for p in self.phone.phones)

    # ---------- on the road ----------
    def press(self, text: str, mark: str, allowed, waiting: bool = False) -> dict:
        """What the shortcut does next: "say" in words, "voice" when /api/voice has it as sound, and "next". The first two are left
        out, not empty, when there is nothing to say. waiting: the phone asks for the rest of the last request."""
        phone = self.phone
        if waiting:
            r = self._on.get(mark)
            if r is None:  # he was started again meanwhile
                return self._tell(mark, f"I lost track of that, {phone.user}. Ask me once more.", "ask")
        elif not text:
            return self._tell(mark, f"I didn't hear anything, {phone.user}.", "end")
        else:
            r = self._begin(text, allowed, mark)
            self._on[mark] = r
        own = self._own()
        r.until = self.clock() + PATIENCE + GONE
        r.wait(PATIENCE)
        said, sound, done = r.take(own)
        new = bool(said or sound)
        r.playing, r.given_at = sum(map(len, sound)) / 2 / r.rate, self.clock()
        if new:
            r.told, r.quiet, r.new_at = True, 0, self.clock()
        if done and not (r.read and sound):  # the last of what he reads out is only over once they have heard it, and ask for more
            r.over.set()
            if self._on.get(mark) is r:
                del self._on[mark]
            if not r.begun.is_set():
                return self._tell(mark, "Stopped.", "end")
            asks = re.search(r"\?\s*$", r.last) or phone.button.asks()
            return self._tell(mark, said or ("" if r.told or sound else f"Done, {phone.user}."), "ask" if asks else "end", sound, r.rate, r.private)
        if not new and self.clock() - r.new_at > GIVE_UP:
            r.until = 0.0  # so it is seen to as if the phone had hung up
            self._on.pop(mark, None)
            return self._tell(mark, f"This will take a while, {phone.user}. I'll carry on, and you can ask me about it later.", "end")
        if new:
            out = self._tell(mark, said, "wait", sound, r.rate, r.private)
        elif r.quiet % (QUIET + 1) == 0:
            out = self._tell(mark, f"One moment, {phone.user}." if not (r.quiet or r.told) else f"Still on it, {phone.user}.", "wait")
        else:
            out = {"next": "wait"}
        r.quiet += not new
        r.until = self.clock() + GONE + sum(map(len, sound)) / 2 / r.rate + len(said) / 10  # it asks again once this has been heard
        return out

    def missed(self, told: dict):
        """The phone hung up before it had this. What was still to come is seen to by _see_to, but the last of it would be lost."""
        if told["next"] != "wait" and ("say" in told or "voice" in told) and self.phone.alerts.ready("phone"):
            self.phone.alerts.answered()

    def _own(self) -> bool:
        return bool(self.own_voice() and self.phone.speaker.can)

    def _put_back(self, r: _Request, secs: float):
        """The place in what he read out, by what the phone was given and never played. secs: of the last it was given."""
        with r._lock:
            if not r.read or r.lost:
                return
            r.lost = True
        self.unheard(secs + r.length())

    def _begin(self, text: str, allowed, mark: str = "") -> _Request:
        phone, begun = self.phone, threading.Event()
        old = self._on.get(mark)
        if old and old.read:  # they talked over what he was reading out: Siri stopped it some seconds ago
            if not old.done.is_set():
                phone.speaker.gone = True
                phone.speaker.interrupt()
                old.done.wait(5)
            self._put_back(old, min(old.playing, max(0.0, old.playing + SIRI - (self.clock() - old.given_at))))
            old.over.set()

        def may() -> bool:  # called as its turn begins
            begun.set()
            return allowed()
        r = _Request(phone.turn(text, None, self._own(), may, ahead=float("inf"), mark=mark, **self.HOW), begun)
        r.new_at, r.until = self.clock(), self.clock() + PATIENCE + GONE
        threading.Thread(target=r.follow, args=(phone.bytes_of,), name="car", daemon=True).start()
        threading.Thread(target=self._see_to, args=(r,), name="car, the rest", daemon=True).start()
        return r

    def _see_to(self, r: _Request):
        """When the phone no longer asks for the rest, the answer goes there as an alert, which only says that there is one."""
        while not r.over.wait(1.0):
            if self.clock() > r.until:
                break
        else:
            return
        if r.begun.is_set() and not r.done.is_set():
            self.phone.speaker.gone = True  # nobody hears the rest of it
        r.done.wait()
        self._put_back(r, r.playing)
        if (r.said or r.sound) and self.phone.alerts.ready("phone"):
            self.phone.alerts.answered()

    def brief(self, first: str, reminders: list[str]) -> dict:
        """A single spoken turn on connection. Never take dictation or answer a pending question with a place key."""
        from .conversation import shown

        return self._tell(None, shown(" ".join([first, *reminders])), "end")

    def _tell(self, mark: str | None, said: str, then: str, sound=(), rate: int = 0, private: bool = False) -> dict:
        out = {**({"say": said} if said else {}), "next": then}
        if mark is None:  # only the car shortcut may fetch voice or continue the conversation
            return out
        voices, speaker = self.phone.button._voices, self.phone.speaker
        voices.pop(mark, None)
        if private:
            return out
        if not sound and said and self._own():  # words that never had his voice
            try:
                rate = getattr(speaker.inner, "sample_rate", 24000)
                sound = [(np.clip(np.ravel(speaker._made(said, 1.0)), -1, 1) * 32767).astype("<i2").tobytes()]
            except Exception as e:  # the phone reads them itself
                print(f"(phone: no voice for the car: {e})")
        if sound:
            voices[mark] = as_wav(np.frombuffer(b"".join(sound), "<i2"), rate)
            out["voice"] = "yes"
        return out
