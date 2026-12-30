"""Room ears: with headphones on, the user hears neither the doorbell nor somebody calling them. He does, and says so.

"Tell me if the doorbell rings", "listen out for my name", "stop listening to the room". Off until the user says so, and shown on his
screen all the while it is on. Everything is heard on this computer. The last two seconds of sound are in memory and nowhere else, no
words are made of them, and no sound is written down: only what he listens for, and in his log, as all he says, that he told the user of a ring or a call.

Two small models do it on the processor, so a game keeps the graphics card to itself. When there is something to hear at all:
- doorbell.py looks at the last two seconds, twice a second (about ten milliseconds each time), and says how much of a doorbell is in it;
- name_spotter.py, which also knows "Hey Nova", listens for the user's name.

A doorbell can sound like anything. So he can be taught the one that is here ("learn my doorbell", and ring it), as a row of numbers per ring and
never the sound, and "that wasn't the doorbell" has him leave that sound alone. Teaching it also shows whether he hears it at all: many headsets
and NVIDIA Broadcast take out of the microphone all that isn't a voice.
"""
from __future__ import annotations

import json
import queue
import re
import threading
import time
import unicodedata
from collections import deque
from pathlib import Path

import numpy as np

from .personality import normalize
from .request_words import pattern
from .voice_in import FRAME, SAMPLE_RATE, rms

FRAMES = SAMPLE_RATE / FRAME        # a second's worth
WINDOW = round(2.0 * FRAMES)        # frames looked at for the doorbell
STEP = 6                            # and every so many of them, about half a second
STANDS_OUT, LEAST = 1.6, 40.0       # louder than the room is by this, and than this of 32768: there is something to hear
AFTER = 12                          # frames gone on with once it is quiet again: a name is only known once it has been said
LEAD = 6                            # and from before
TWICE = 1.6                         # seconds within which a second look has to agree

AGAIN = {"bell": 20.0, "name": 30.0}   # seconds in which the same thing isn't said again
MINE = 2.5                          # seconds of sound asked whose voice it is
TEACH_SECONDS, RINGS = 120.0, 2     # how long he waits for the bell to be rung, and how often he has to hear it
RING_APART = 1.2                    # seconds of quiet between two rings
FRESH = 300.0                       # "that wasn't the doorbell" is about one this recent
RING = "Ring your bell twice, a few seconds apart, and keep quiet meanwhile. You have two minutes, and I'll say when I've got it."
FOR_EVER = float("inf")
MOST_KEPT = 12                      # rings, and sounds that weren't one
SAME_BELL = 0.65                    # how alike (1 is the same) a sound is to their own bell
SAME_RING = 0.75                     # how alike two rings are while he learns it
TALK = 1.5                          # above this much speech, a sound is somebody talking
SURE_NAME, PUSH_NAME = 0.1, 3.0        # of a name, 0 to 1, and how eagerly one is looked for (name_spotter.py)

# One name, said the same and written in several ways: the model may spell it either way
SPELT = (("Mohammed", "Mohamed", "Mohammad", "Muhammad", "Muhammed"), ("Omar", "Umar", "Oh Mar"), ("Yousef", "Youssef", "Yusuf", "Yusef"), ("Khaled", "Khalid"), ("Sara", "Sarah"),
         ("Layla", "Leila", "Laila"), ("Ahmed", "Ahmad"), ("Hussein", "Hussain"))

# ---------- what is said to him ----------
_POLITE = re.compile(r"^(?:(?:hey|ok|okay|so|and|now|please|jarvis|sir|just|also|can you|could you|would you|will you|i want you to|i'd like you to|i need you to) )+|"
                     r"(?: (?:please|jarvis|sir|for me|now|thanks|thank you|again|from now on|too))+$")
_AS = (r"(?:(?:while|when|as long as|whenever) (?:i have |i've got |i'm (?:wearing|using) |i am (?:wearing|using) |i wear |i'm |i am )?"
          r"(?:(?:my |a |the )?(?:headset|headphones?|earphones?|earbuds|airpods)(?: (?:is |are )?on)?|gaming|playing|in (?:a |my )?game|on a call))")
_WHILE = f"(?: {_AS})?"
_BELL = r"(?:(?:the|my|our) )?(?:door ?bell|bell|buzzer|intercom|front door|door)"
_RINGS = r"(?:rings?|ringing|goes(?: off)?|going(?: off)?|buzzes|buzzing|sounds)"
_VISIT = rf"(?:{_BELL} (?:{_RINGS}|is {_RINGS})|you hear {_BELL}|(?:someone|somebody|anyone|anybody)(?: is|'s| comes)?(?: at| rings| to) {_BELL}|there(?:'s| is) (?:someone|somebody|anyone|anybody) at {_BELL})"
_WHO = r"(?:someone|somebody|anyone|anybody|people|my (?:mum|mom|mother|dad|father|parents|brother|sister|family|wife|husband))"
_CALLED = (rf"(?:{_WHO} (?:calls?|calling|is calling|says?|shouts?|yells?|is shouting)(?: out)?(?: for)? (?:my name|me)|"
           r"my name(?: is|'s)? (?:called|said|shouted|mentioned)|i(?:'m| am|'m being| get) called|you hear my name)")
_TELL = r"(?:(?:tell|warn|alert|notify) me|let me know|say(?: so)?|give me a shout)"
_HEAR = r"(?:listen(?: out| up)?|keep (?:an|your) ears? (?:out|open)) for"
_NAME = r"(?:my name|" + _WHO + r" (?:calling|shouting)(?: out)?(?: for)? (?:me|my name))"
_THING = rf"(?:(?P<bell>{_BELL}(?: {_RINGS})?|{_VISIT})|(?P<name>{_NAME}|{_CALLED}))"
_THINGS = rf"(?:{_THING}(?: (?:and|or)(?: for| if| when)? (?:(?P<bell2>{_BELL}(?: {_RINGS})?|{_VISIT})|(?P<name2>{_NAME}|{_CALLED})))?)"
_THINGS_TOO = re.sub(r"\?P<(bell|name)(2?)>", r"?P<\1\2_>", _THINGS)  # a name can be in a pattern only once
_ROOM = r"(?:(?:the |your )?room ears|(?:the |my )?(?:room|house)(?: around me)?)"
# The long on/off and status patterns all name a sound, the room or someone calling.
_LISTEN_FOR = re.compile(r"\b(?:door|doorbell|bell|buzzer|intercom|room|house|name|called|me)\b")
_ON = (
    rf"{_TELL} (?:if|when|whenever|any time|every time) {_THINGS}{_WHILE}", rf"{_HEAR} {_THINGS}{_WHILE}", rf"{_AS} {_TELL} (?:if|when|whenever) {_THINGS}",
    rf"(?:start )?listen(?:ing)? (?:out )?(?:to|for) {_ROOM}{_WHILE}", r"(?:turn|switch) (?:on )?(?:your |the )?room ears(?: on)?|room ears(?: on)?|(?:start|use) (?:your |the )?room ears")
_OFF = (
    rf"(?:stop|quit|don't|do not) (?:listening|listen)(?: out)? (?:for|to) {_THINGS}{_WHILE}", rf"(?:stop|quit) listening (?:out )?(?:to|for) {_ROOM}", rf"(?:don't|do not|stop) listen(?:ing)? to {_ROOM}",
    rf"(?:stop telling me|don't tell me|do not tell me|no need to tell me) (?:if|when|whenever|that) {_THINGS}",
    r"(?:turn|switch) (?:off )?(?:your |the )?room ears(?: off)?|room ears off|stop (?:your |the )?room ears")
_STATUS = (rf"are you (?:still )?listening (?:out )?(?:for|to) (?:{_THINGS}|{_ROOM})|are (?:your |the )?room ears on|(?:do|would|can|could) you (?:hear|know|tell me) (?:if|when) {_THINGS_TOO}")
_HEARS = (r"(?:(?:can|do) you )?hear (?P<bell>(?:my|our|the) (?:door ?bell|buzzer|intercom))")
_DID = (rf"did (?:the |my )?(?P<bell>door ?bell|bell) (?:just )?(?:ring|go(?: off)?)|(?:was|is) (?P<bell2>that the (?:door ?bell|door)|(?:there )?(?:someone|somebody|anyone|anybody) at the door)|"
                  r"did (?:someone|somebody|anyone|anybody) (?:just )?(?P<name>(?:call|say|shout) my name|call me from .+)|has (?:someone|somebody|anyone|anybody) (?:called|said) (?P<name2>my name)")
_LEARN = re.compile(rf"(?:learn|remember|get to know|recogni[sz]e) (?:what )?(?:the sound of )?(?:my|our|the) (?:door ?bell|buzzer|intercom)(?: sounds like)?|(?:let me |i'll |i want to )?(?:teach|show|play) you (?:the sound of )?(?:my|our|the) (?:door ?bell|buzzer|intercom)|"
                    r"this is (?:what )?(?:my|our|the) (?:door ?bell|buzzer|intercom)(?: sounds like)?|test (?:my|our|the) (?:door ?bell|buzzer|intercom)")
_STOP_LEARNING = re.compile(r"(?:never ?mind|cancel|stop|forget it|leave it)")
_FORGET = re.compile(r"(?:forget|delete|unlearn) (?:the sound of )?(?:my|our|the) (?:door ?bell|buzzer|intercom)(?: sound)?")
_WRONG = re.compile(r"(?:no )?(?:that|it) (?:wasn't|was not|isn't|is not) (?:the|my|a|our) (?:door ?bell|bell|door|buzzer)|(?:there's|there is|there was) (?:no one|nobody|no-one) (?:there|at the door)|the (?:door ?bell|bell) (?:didn't|did not) ring")
_ALSO = re.compile(r"(?:also |and )?listen (?:out )?for (?:the (?:name|word) )(?!(?:of|for|in|on|that|this) )(?P<x>[a-z' -]{2,30}?)(?: (?:as well|too|also))?|(?:people|they|my (?:mum|mom|dad|parents|family|brother|sister)) (?:also )?calls? me (?P<y>[a-z'-]{2,20})(?: (?:as well|too|also))?(?: so)? (?:and )?listen (?:out )?for (?:that|it)(?: too| as well)?")
_NOT_ALSO = re.compile(r"(?:stop listening|don't listen|do not listen) (?:out )?for (?:the (?:name|word) )(?!(?:of|for|in|on|that|this) )(?P<x>[a-z' -]{2,30})")


def _plain(text: str) -> str:
    t, was = re.sub(r"\bdont\b", "don't", normalize(text.replace("’", "'"))), None
    while t != was:
        was, t = t, _POLITE.sub("", t).strip()
    return t


def _which(m) -> set[str]:
    got = m.groupdict()
    return {k for k in ("bell", "name") if any(v and g.startswith(k) for g, v in got.items())} or {"bell", "name"}


def understand(text: str) -> tuple[str, object] | None:
    """What is asked of his room ears: ("on", {"bell"}), ("off", ...), ("status", ...), ("did", ...), ("learn", None), ("forget", None),
    ("wrong", None), ("also", "moe"), ("not also", "moe"), or None."""
    t = _plain(text)
    if not t or len(t.split()) > 24:
        return None
    for what, asks in (("learn", _LEARN), ("forget", _FORGET), ("wrong", _WRONG)):
        if asks.fullmatch(t):
            return what, None
    for what, asks in (("not also", _NOT_ALSO), ("also", _ALSO)):
        if m := asks.fullmatch(t):
            return what, next(v for v in m.groupdict().values() if v).strip()
    if not _LISTEN_FOR.search(t):
        return None
    for what, asks in (("off", _OFF), ("on", _ON), ("status", [_STATUS, _HEARS]), ("did", [_DID])):
        for p in asks:
            if m := pattern(p).fullmatch(t):
                return what, _which(m)
    return None


def _and(items) -> str:
    items = list(items)
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}" if items else ""


# ---------- listening ----------
class Listener:
    """Goes over the sound of the room on a thread of its own. told(what, look) is called when something is heard, ring(look) for every sound that
    stands out while he is being taught."""

    def __init__(self, bell, spotter, floor, told, ring=None, clock=time.monotonic):
        """bell: a doorbell.Doorbell, or None. spotter: a name_spotter.Spotter, or None. floor(): how loud the room is by itself."""
        self.bell, self.spotter, self.floor, self.told, self.ring, self.clock = bell, spotter, floor, told, ring, clock
        self.known = lambda look: 0.0      # how much it is the doorbell that he was taught
        self._q: queue.Queue = queue.Queue(maxsize=round(8 * FRAMES))
        self._stop = threading.Event()
        self._sound: deque = deque(maxlen=max(WINDOW, round(MINE * FRAMES)))
        self._thread = None
        self._n = 0
        self._maybe = -99.0         # when it last sounded like the bell
        self._time = 0.0            # seconds of sound gone by
        self._in_ring, self._ring_quiet, self._loudest = False, 0, None
        self._since = AFTER + 1

    def tap(self, frame):
        """On the audio thread: only passed on. When the computer can't keep up, a piece is left out."""
        try:
            self._q.put_nowait(frame)
        except queue.Full:
            pass

    def start(self):
        self._thread = threading.Thread(target=self._run, name="room-ears", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    def ended(self):
        """Wait for it to put the models down, a second at the most."""
        if self._thread:
            self._thread.join(1)

    def _run(self):
        while not self._stop.is_set():
            try:
                frame = self._q.get(timeout=0.5)
            except queue.Empty:
                continue
            try:
                self.hear(frame)
            except Exception as e:
                print(f"[room ears] {e.__class__.__name__}: {e}")
                self._stop.wait(5)

    def recent(self, seconds: float) -> np.ndarray:
        """The last sound, -1 to 1."""
        n = max(1, round(seconds * FRAMES))
        return np.concatenate(list(self._sound)[-n:]).astype(np.float32) / 32768

    def hear(self, frame: np.ndarray):
        """The next 80 ms."""
        self._sound.append(frame)
        self._time += len(frame) / SAMPLE_RATE
        loud = rms(frame) > max(LEAST, self.floor() * STANDS_OUT)
        was = self._since
        self._since = 0 if loud else self._since + 1
        if self.spotter and self._since <= AFTER:
            if was > AFTER:  # it was quiet: a new beginning
                self.spotter.reset()
                for f in list(self._sound)[-LEAD:-1]:
                    self.spotter.predict(f)
            if self.spotter.predict(frame)["name"]:
                self.told("name", None)
        if not self.bell:
            return
        self._n += 1
        if self._since > AFTER or self._n % STEP or len(self._sound) < STEP:
            if self.ring:
                self._ringing(None)
            return
        look = self.bell.look(self.recent(WINDOW / FRAMES))
        if self.ring:
            self._ringing(look)
            return
        if max(self.bell.sure(look), self.known(look)) < 0.5:
            return
        if self._time - self._maybe <= TWICE:
            self._maybe = -99.0
            self.told("bell", look)
        else:
            self._maybe = self._time

    def _ringing(self, look):
        """While he is taught: one look for each time something was heard, from the middle of it."""
        if look is not None:
            self._in_ring = True
            self._loudest = [*(self._loudest or []), look]
        if self._in_ring and self._since > RING_APART * FRAMES:
            looks, self._in_ring, self._loudest = self._loudest, False, None
            self.ring(looks)


# ---------- the whole of it ----------
class RoomEars:
    def __init__(self, *, user: str = "sir", names=(), file: Path | None = None, voices: Path = Path("voices"), bell=None, spotter=None, clock=time.monotonic, now=time.time):
        """names: what the user is called. file: what he listens for is kept there. bell(folder) and spotter(names, folder) make the two models."""
        self.user, self._names, self.file, self.voices, self.clock, self.now = user, [n for n in dict.fromkeys(_tidy(n) for n in names) if _latin(n)], file, voices, clock, now
        self._make_bell, self._make_spotter = bell or _doorbell, spotter or _spotter
        self.tell = lambda text: None            # says something by himself
        self.changed = lambda **what: None       # for his screen
        self.log = lambda **what: None
        self.talking = lambda: False             # he is, so that may be what is heard
        self.where_unknown = lambda: False       # he can't tell whether it is a speaker or a headset
        self.on_speaker = lambda: False          # the sound comes out of a speaker: the user hears the room, and the microphone what is played
        self.muted = lambda: False               # the user has muted the microphone
        self.not_now = lambda: False             # nothing is to be said: he guards the computer, or a lesson is on
        self.mine = lambda audio: None           # whether that is the user's own voice: True, False or None
        self.floor = lambda: 100.0
        self.wants: set[str] = set()             # "bell", "name"
        self.also: list[str] = []                # other names they are called by
        self.bells: list[np.ndarray] = []        # rings of their own doorbell, as numbers
        self.nots: list[np.ndarray] = []         # what sounded like it and wasn't
        self.heard: dict[str, float] = {}        # when each was last heard. Not kept
        self.can_hear = False                    # there is a microphone he listens to
        self._said_at: dict[str, float] = {}
        self._last_look = None                   # of what was last taken for the bell, and when
        self._spoke_at = -99.0
        self._teaching = 0.0                     # until when he waits for the bell to be rung. For ever, while he gets ready for it
        self._loading = threading.Lock()         # one download at a time
        self._closed = False
        self._rings: list[list[np.ndarray]] = []
        self._listener: Listener | None = None
        self._lock = threading.RLock()
        self._made: dict = {}                    # the models, once loaded
        self._turn = 0                           # so that a load that was overtaken does nothing
        self.trouble = ""
        self._read()

    # ---------- what is kept ----------
    def _read(self):
        try:
            d = json.loads(self.file.read_text(encoding="utf-8")) if self.file else {}
            self.wants = {w for w in d.get("listens_for", ()) if w in ("bell", "name")}
            self.also = [n for n in (_tidy(str(n)) for n in d.get("names", ())) if _latin(n)]
            self.bells, self.nots = ([v for v in (np.asarray(x, np.float32) for x in d.get(k, ())) if v.shape == (527,) and np.isfinite(v).all()] for k in ("bell", "not_bell"))
        except (OSError, ValueError, TypeError, AttributeError):
            pass

    def _save(self):
        if not self.file:
            return
        d = {"listens_for": sorted(self.wants), "names": self.also, "bell": [np.round(v, 2).tolist() for v in self.bells], "not_bell": [np.round(v, 2).tolist() for v in self.nots]}
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            part = self.file.with_name(self.file.name + ".part")
            part.write_text(json.dumps(d), encoding="utf-8")
            part.replace(self.file)
        except OSError as e:
            print(f"(couldn't keep what I listen for: {e})")

    @property
    def names(self) -> list[str]:
        return list(dict.fromkeys([*self._names, *self.also]))

    @property
    def on(self) -> bool:
        return bool(self.wants)

    def state(self) -> dict:
        return {"on": self.can_hear and (self.on or self._waiting()), "text": "Ring your bell" if self._waiting() else "Room ears on"}

    def _show(self):
        self.changed(**self.state())

    # ---------- starting and stopping ----------
    def listen_to(self, mic):
        """What was on when he was closed goes on."""
        self.can_hear, self.floor = True, lambda: mic.noise_floor
        mic.room = self._tap
        self._begin()

    def _tap(self, frame):
        listener = self._listener  # on the audio thread: only pass it on
        if listener and not self.muted():
            listener.tap(frame)

    def _waiting(self) -> bool:
        return self.clock() < self._teaching

    def _begin(self):
        """Listen for what is wanted now. The models are loaded, and the first time downloaded, on a thread of their own."""
        with self._lock:
            if self._closed:
                return
            self._turn += 1
            turn, bell, names = self._turn, "bell" in self.wants or self._waiting(), self.names if "name" in self.wants else []
            old, self._listener = self._listener, None
        if old:
            old.stop()
        self._show()
        if not self.can_hear or not (bell or names):
            self._made.clear()
            return
        threading.Thread(target=self._load, args=(turn, bell, tuple(names), old), name="room-ears-load", daemon=True).start()

    def _load(self, turn: int, bell: bool, names: tuple, old=None):
        made, failed, ready = {}, [], False
        with self._loading:
            if old:
                old.ended()  # the name's model remembers what it heard, so only one may use it
            for what, key, make in (("your doorbell", "bell", lambda: self._make_bell(self.voices)), ("your name", names, lambda: self._make_spotter(names, self.voices))):
                if not (bell if key == "bell" else names) or turn != self._turn:
                    continue
                try:
                    made[key] = self._made[key] = self._made.get(key) or make()
                except Exception as e:
                    failed.append(what)
                    print(f"[room ears] can't listen for {what} ({e.__class__.__name__}: {e})")
                    self.log(failed=what, error=f"{e.__class__.__name__}: {e}")
            with self._lock:
                if turn != self._turn:
                    return
                self._made, self.trouble = made, _and(failed)
                if self._waiting() and "bell" not in made:
                    self._teaching = 0.0
                elif self._teaching == FOR_EVER:
                    self._teaching, ready = self.clock() + TEACH_SECONDS, True
                until = self._teaching if self._waiting() else 0.0
                if made:
                    self._listener = Listener(made.get("bell"), made.get(names), self.floor, self._told, self._rung if until else None)
                    self._listener.known = self._known
                    self._listener.start()
        self._show()
        if until:
            threading.Thread(target=self._give_up, args=(until,), name="room-ears-wait", daemon=True).start()
        if failed:
            self.tell(f"I can't listen for {self.trouble} yet, {self.user}. What I need for it didn't load. I'll try again the next time I start, or when you ask.")
        elif ready:
            self.tell(f"I'm ready, {self.user}. {RING}")

    def turn_on(self, what=("bell", "name")):
        self.wants |= set(what)
        self._save()
        self._begin()

    def turn_off(self, what=("bell", "name")):
        self.wants -= set(what)
        if "bell" in what:
            self._teaching = 0.0
        self._save()
        self._begin()

    def close(self):
        with self._lock:
            self._closed = True
            self._turn += 1
            old, self._listener = self._listener, None
        if old:
            old.stop()

    # ---------- something is heard ----------
    def _known(self, look) -> float:
        """How much this is their own doorbell, which he was taught, or -1 for a sound he was told isn't one."""
        from .doorbell import alike

        near = max((alike(look, b) for b in self.bells), default=0.0)
        return 1.0 if near >= SAME_BELL else 0.0

    def _not_it(self, look) -> bool:
        from .doorbell import alike

        wrong = max((alike(look, b) for b in self.nots), default=0.0)
        return wrong >= SAME_BELL and wrong > max((alike(look, b) for b in self.bells), default=0.0)

    def _told(self, what: str, look):
        """The doorbell, or the name. On the listener's thread."""
        now = self.clock()
        if what not in self.wants or now - self._said_at.get(what, -99.0) < AGAIN[what] or self.muted() or self.not_now():
            return
        if self.on_speaker():
            return  # it may be a film's, and without headphones they hear the room themselves
        if what == "name" and (self.talking() or now - self._spoke_at < 1.5):
            return  # he says it himself now and then
        if what == "bell":
            if self._not_it(look):
                return
            self._last_look = (now, look)
        else:
            listener = self._listener
            try:
                if listener and self.mine(listener.recent(MINE)):
                    return  # on a call people do say their own name
            except Exception as e:
                print(f"[room ears] couldn't tell whose voice it was ({e.__class__.__name__}: {e})")
        again = now - self._said_at.get(what, -999.0) < 120
        self._said_at[what], self.heard[what] = now, self.now()
        self.log(heard=what)
        said = (f"The doorbell{' again' if again else ' just rang'}, {self.user}." if what == "bell" else f"Someone {'is still calling you' if again else 'just called your name'}, {self.user}.")
        threading.Thread(target=self.tell, args=(said,), name="room-ears-say", daemon=True).start()  # he may be in the middle of an answer

    # ---------- learning their doorbell ----------
    def _teach(self) -> str:
        if not self.can_hear:
            return f"I have no microphone to hear it with, {self.user}."
        if self.muted():
            return f"The microphone is muted, {self.user}. Unmute it and ask me again."
        loaded = "bell" in self._made
        self._rings, self._teaching = [], self.clock() + TEACH_SECONDS if loaded else FOR_EVER
        self._begin()
        return f"Very good, {self.user}. {RING}" if loaded else f"One moment, {self.user}. I'm getting ready to hear it, and I'll say when to ring."

    def _rung(self, looks: list[np.ndarray]):
        """Something was heard while he waits for the bell. Two that are alike, and no talking, are taken for it."""
        from .doorbell import SPEECH, alike

        if not self._waiting() or self.talking():
            return
        bell = self._made.get("bell")
        looks = [v for v in looks if v[SPEECH] < TALK or bell and bell.sure(v) >= 0.5]
        if not looks:
            return
        # A long ring has several sounds in it, so the two moments most alike are what counts
        likeness, pair, look = max(((alike(old, new), old, new) for ring in self._rings for old in ring for new in looks), key=lambda x: x[0], default=(0.0, None, None))
        self._rings.append(looks)
        if likeness < SAME_RING:
            return
        self._teaching = 0.0
        self.bells = [*self.bells, pair, look][-MOST_KEPT:]
        self.nots = [n for n in self.nots if max(alike(n, b) for b in (pair, look)) < SAME_BELL]
        self.wants |= {"bell"}
        self._save()
        self._begin()
        self.tell(f"Got it, {self.user}. I'll know your doorbell from now on, and I'm listening for it.")

    def _give_up(self, until: float):
        while self.clock() < until:
            time.sleep(0.5)
            if self._closed or self._teaching != until:
                return
        with self._lock:
            if self._teaching != until:
                return
            self._teaching = 0.0
        self._begin()
        if self.muted():
            self.tell(f"The microphone is muted, {self.user}, so I couldn't hear your bell. Unmute it and say “learn my doorbell” to try again.")
            return
        self.tell(f"I heard {'only one sound that could be it' if len(self._rings) == 1 else 'a few sounds, but no two alike' if self._rings else 'no bell'}, {self.user}. "
                  "If it did ring, your headset or an app such as NVIDIA Broadcast is probably taking it out as noise. Turn its noise removal off, and say “learn my doorbell” to try again.")

    # ---------- by voice ----------
    def handle(self, text: str, away: bool = False, sure: bool = True) -> str | None:
        """away: it wasn't asked at this computer. sure: these are the user's own words. Only then does he start to listen to a room."""
        if self._waiting() and _STOP_LEARNING.fullmatch(_plain(text)):
            self._teaching = 0.0
            self._begin()
            return f"All right, {self.user}. I've stopped waiting for the bell."
        asked = understand(text)
        if not asked:
            return None
        do, what = asked
        if do in ("on", "learn", "also") and (away or not sure):
            return f"I only start listening to the room when you ask me yourself, at the computer, {self.user}."
        if do == "wrong":
            return self._wrong()
        if do == "learn":
            return self._teach()
        if do == "forget":
            had, self.bells = bool(self.bells), []
            self._save()
            return f"I've forgotten how your doorbell sounds, {self.user}.{' I still listen for doorbells in general.' if 'bell' in self.wants else ''}" if had else f"I was never taught yours, {self.user}."
        if do in ("also", "not also"):
            return self._name(what, do == "also")
        if do == "on":
            return self._start(what)
        if do == "off":
            had = self.wants & what
            self.turn_off(what)
            left = f" I still listen for {self._words(self.wants)}." if self.wants else ""
            return (f"I've stopped listening for {self._words(had)}, {self.user}." if had else f"I wasn't listening for {'that' if self.wants else 'anything'}, {self.user}.") + left
        if do == "status":
            return self._status(what)
        return self._did(what)

    def _words(self, wants) -> str:
        return _and([{"bell": "the doorbell", "name": "your name" if len(self.names) < 2 else f"{_and(self.names)}"}[w] for w in sorted(wants)])

    def _start(self, what: set[str]) -> str:
        if not self.can_hear:
            return f"I have no microphone to listen with, {self.user}."
        nameless = "name" in what and not self.names
        what = what - {"name"} if nameless else what
        ask = "What do people call you? Say “listen for the name”, and then the name."
        if nameless and not what:
            return f"I don't know your name yet, {self.user}. {ask}"
        self.turn_on(what)
        said = f"I'm listening for {self._words(what)}, {self.user}, and I'll tell you when I hear {'either' if len(what) > 1 else 'it'}."
        if self.muted():
            said += " The microphone is muted, though, so I hear nothing until you unmute it."
        elif self.on_speaker():
            said += " Your sound is on the speaker, so I'll start once you're on your headset."
        elif self.where_unknown():
            said += " I can't tell whether your sound is on a headset. On a speaker I may take a film's doorbell for yours, unless you name that speaker in my settings."
        elif "bell" in what and not self.bells:
            said += " To be sure of yours, say “learn my doorbell” and ring it."
        return said + (f" For your name I need to know it. {ask}" if nameless else "")

    def _name(self, name: str, add: bool) -> str:
        name = _tidy(name)
        if not add:
            if name not in self.names:
                return f"I wasn't listening for {name}, {self.user}."
            if name in self._names:
                return f"{name} is your own name in my settings, {self.user}. Say “stop listening for my name” and I leave all of them."
            self.also.remove(name)
            self._save()
            self._begin()
            return f"I've stopped listening for {name}, {self.user}."
        if name and not _latin(name):
            return f"I can only listen for names in Latin letters, {self.user}. Tell me how it is spelt in those."
        if len(re.sub(r"\W", "", name)) < 3:
            return f"That's too short to pick out of a conversation, {self.user}."
        if name not in self.names:
            self.also = [*self.also, name][-5:]
        self.turn_on({"name"})
        return f"I'm listening for {_and(self.names)}, {self.user}."

    def _status(self, what: set[str]) -> str:
        if not self.wants & what:
            return f"No, {self.user}. Say “tell me if {'someone calls my name' if what == {'name'} else 'the doorbell rings'}” and I will."
        why = ("I have no microphone" if not self.can_hear else "the microphone is muted" if self.muted() else "your sound is on the speaker" if self.on_speaker() else "what I need for it didn't load" if self.trouble else "I'm still getting ready" if not self._listener else "")
        if why:
            return f"I should be, {self.user}, but {why}, so right now I'm not."
        return f"Yes, {self.user}. I'm listening for {self._words(self.wants)}.{'' if self.bells or 'bell' not in self.wants else ' I haven’t been taught how yours sounds.'}"

    def _did(self, what: set[str]) -> str:
        key = "bell" if "bell" in what else "name"
        at = self.heard.get(key)
        if at:
            said = time.strftime("%I:%M %p", time.localtime(at)).lstrip("0")
            return f"{'I heard the doorbell' if key == 'bell' else 'I heard your name'} at {said}, {self.user}."
        return f"Not that I heard, {self.user}." if key in self.wants else f"I wasn't listening for that, {self.user}."

    def _wrong(self) -> str | None:
        if not self._last_look or self.clock() - self._last_look[0] > FRESH:
            return None  # they are talking about something else
        from .doorbell import alike

        look, self._last_look = self._last_look[1], None
        self.heard.pop("bell", None)
        if max((alike(look, b) for b in self.bells), default=0.0) >= SAME_BELL:
            return f"It sounds just like the bell you taught me, {self.user}. If that keeps happening, say “learn my doorbell” again."
        self.nots = [*self.nots, look][-MOST_KEPT:]
        self._save()
        return f"Sorry, {self.user}. I'll leave that sound alone from now on."

    # ---------- what is kept, for the page of it (known.py) ----------
    def kept(self) -> list[tuple[str, str]]:
        return [*((f"name {n}", f"The name {n}") for n in self.also), *([("bell", "How your doorbell sounds")] if self.bells else []), *([("not", "Sounds that aren't your doorbell")] if self.nots else [])]

    def drop(self, keys):
        self.also = [n for n in self.also if f"name {n}" not in keys]
        self.bells, self.nots = [] if "bell" in keys else self.bells, [] if "not" in keys else self.nots
        self._save()
        self._begin()

    def forget(self):
        """All of it. He stops listening to the room too."""
        self.bells, self.nots, self.also, self._last_look = [], [], [], None
        self.heard.clear()
        self.turn_off()


def _tidy(name: str) -> str:
    return " ".join(w[:1].upper() + w[1:].lower() for w in re.sub(r"[^\w' -]", " ", str(name or "")).split())


def _latin(name: str) -> bool:
    """Whether the model could spell it."""
    return bool(name) and not re.search(r"[^A-Za-z_' -]", _bare(name))


def _bare(name: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c))


def _doorbell(folder: Path):
    from .doorbell import Doorbell

    return Doorbell(folder)


def _spotter(names, folder: Path):
    from .name_spotter import Spotter

    return Spotter([_bare(s) for n in names for s in next((g for g in SPELT if n in g), (n,))], folder, SURE_NAME, PUSH_NAME)


def make_room_ears(cfg, keep: bool = True) -> RoomEars | None:
    c = cfg.raw.get("room_ears") or {}
    if not c.get("enabled", True):
        return None
    given = c.get("names") or []
    names = [str(cfg.raw.get("user_real_name") or "").split(" ")[0], *([given] if isinstance(given, str) else given)]
    file = cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_room_ears.json" if keep else None
    return RoomEars(user=cfg.raw.get("user_name", "sir"), names=names, file=file, voices=cfg.path((getattr(cfg, "voice", None) or {}).get("voices_dir", "./voices")))
