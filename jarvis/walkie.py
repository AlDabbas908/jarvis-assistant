"""Talking to a friend as on a walkie-talkie: "talk to Omar", and what the user then says comes out of Omar's speakers at once, through Omar's own Jarvis.

Both allow it first, once: the one who asks, by asking, and the friend by a yes at their own computer. From then on either can talk to the other, one at a time,
over their direct line (friend_line.py), until one of the two turns it off.

The user's microphone goes to a friend only like this, and there is no other way in:
- They asked for it at this computer, just now. A friend's Jarvis can't ask for it, and nor can a phone, a model, a job or a friend's voice from the speakers.
- The friend's Jarvis has said that it is ready to play it. Until then nothing is recorded, so nobody talks to an empty room.
- It is seen for as long as it lasts, on his screen (and in the strip over other windows on Windows), and heard: a tone before, and one after. Without a screen to show it on, it doesn't open.
- It closes after "over", a few seconds of silence, a click on the sign, "stop", when the line goes, and after two minutes in any case.

What a friend says is played and nothing else. It isn't kept, written down, or given to a model (the end of what the user says is listened to on this computer, for "over"), and Jarvis's own ears are shut meanwhile (holds()), or a friend could give
him orders through the speakers. Only "Hey Jarvis" is still listened for: it cuts the friend off, and only then are his ears open again. The sound comes as plain
samples, so there is no format of a stranger's to take apart.

A friend's Jarvis is told no more than "not now" when it isn't a good moment, and never why.
"""
from __future__ import annotations

import json
import queue
import re
import secrets
import threading
import time
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path

import numpy as np

from .actions.pc import ActionError
from .actions.runner import plain
from .friend_line import LineLost, possible
from .friend_talk import _NOT_WHO, people
from .friends import NotSent
from .own_sound import LONGEST as LONGEST_OFF
from .reminders import _SPAN, say_length, span
from .voice_in import FRAME, NOISE_CAP, SAMPLE_RATE, rms

KIND = "walkie"
MOST_FRIENDS = 20          # the direct lines take 50 agreements in all, and files and videos need some
MOST_TOLD = 3              # times a day that he brings up the same friend's asking
RING = 15.0                # seconds for their computer to answer
READY = 25.0               # and for their Jarvis to finish what it is doing
LONGEST = 120.0            # of talking in one go
QUIET = 4.0                # this long without a word, and it was all
NOTHING = 8.0              # the same, when there was none at all
PAUSE = 0.7                # after a pause this long he listens whether it ended in "over"
TAIL = 2.5                 # to the last so many seconds
LINGERS = 180.0            # the line stays open for an answer
BEAT, SILENT = 5.0, 20.0
STALL = 6.0                # nothing comes, and it is taken for over
BEHIND = 5.0               # seconds of talking that haven't gone yet: the line is too slow
HOLD = 0.7                 # the room still sounds for a moment after a friend
REST = 30.0                # after a friend was cut off, before they are heard again. Each time in a row, twice as long
EMPTY = 5.0                # the same, after they said nothing at all twice in a row: his ears would be shut for nothing
GAP = 1.5                  # between any two turns of theirs, so that the user can always get a word in
HUSH = 10.0                # a friend is silent this long, and it is over, whatever their Jarvis thinks
RECENT = 120.0             # "answer her"
NAMED = 300.0              # he says who it is, unless they talked less than this ago
FRAME_SECONDS = FRAME / SAMPLE_RATE
PIECE = FRAME * 2 * 8      # the most bytes in one piece
_ID = re.compile(r"[0-9a-f]{16}")

# ---------- understanding ----------
_POLITE = r"(?:(?:please|can you|could you|will you|can i|could i|may i|let me|i want to|i'd like to|i would like to|i wanna|and|then|now|so|ok|okay|quickly|just) )*"
_WHO = r"(?P<who>[\w][\w .,'&-]{0,60}?)"
_J = r"(?:(?:'s|s'|') (?:jarvis|computer|pc))?"
_RADIO = r"(?:walkie(?:[ -]?talkies?)?|two[ -]way radio)"
_ON = rf"(?: (?:on|over|with|through|by|using) (?:the |a |my |our )?{_RADIO})"
_THE = rf"(?:the |a |my |our )?{_RADIO}"
_TALK = [re.compile(p, re.I) for p in (
    rf"{_POLITE}(?:talk|speak) (?:to|with) {_WHO}{_J}(?P<radio>{_ON})?(?: (?:now|right now))?",
    rf"{_POLITE}(?:put|patch) me through to {_WHO}{_J}(?P<radio>{_ON})?",
    rf"{_POLITE}(?P<radio>(?:use |open |start )?{_THE}) (?:to|with) {_WHO}{_J}", rf"{_POLITE}(?P<radio>walkie[ -]?talkie) (?!(?:is |was |has |just |got )*(?:back|on|off|turned|switched)\b){_WHO}")]
_BACK = re.compile(rf"{_POLITE}(?:talk|speak|answer|reply) back(?: (?:to|with) {_WHO})?", re.I)
_SET = re.compile(rf"{_POLITE}(?:(?:set up|connect|turn on|switch on|allow) {_THE} (?:with|to|for|from) {_WHO}{_J}|(?:let|allow) (?P<who2>[\w][\w .'-]{{0,40}}?) (?:to )?(?:talk|speak) to me(?P<radio>{_ON})?(?: again)?|"
                  rf"ask (?P<who3>[\w][\w .'-]{{0,40}}?) (?:for|about|to (?:use|turn on|set up|allow)) {_THE})", re.I)
_DROP = re.compile(rf"{_POLITE}(?:(?:don't|do not|never|stop) (?:let|letting|allow|allowing) {_WHO} (?:to )?(?:talk|speak|talking|speaking) to me(?:{_ON})?(?: (?:any ?more|again))?|"
                   rf"(?:turn off|switch off|stop|end|cancel|disconnect) {_THE} (?:with|to|for|from) (?P<who2>[\w][\w .'-]{{0,40}}?){_J}|(?:block|remove) (?P<who3>[\w][\w .'-]{{0,40}}?) (?:on|from) {_THE})", re.I)
_OFF = re.compile(rf"{_POLITE}(?:(?:turn|switch) off|mute|pause|disable|silence) {_THE}(?: for (?:the next )?(?P<span>{_SPAN}))?|{_POLITE}(?:turn|switch) {_THE} off(?: for (?:the next )?(?P<span2>{_SPAN}))?|no {_RADIO} for (?:the next )?(?P<span3>{_SPAN})", re.I)
_BACK_ON = re.compile(rf"{_POLITE}(?:(?:turn|switch) (?:back )?on|unmute|resume|enable) {_THE}(?: again)?|{_POLITE}(?:turn|switch) {_THE} (?:back )?on(?: again)?", re.I)
_LIST = re.compile(rf"who(?:'s| is) on {_THE}|who can (?:talk|speak) to me(?: (?:straight away|directly|{_ON[4:-1]}))?|(?:is|who's using) {_THE}(?: on| off)?|who can i (?:talk|speak) to(?: directly|{_ON})", re.I)
_ENOUGH = re.compile(rf"(?:over(?: and out)?|hang up|enough|that's enough|(?:stop|quit|finish|end)(?: (?:it|that|talking|speaking|{_THE}))?|(?:stop|quit|finish) (?:talking|speaking) (?:to|with) {_WHO}|cancel(?: (?:it|that))?|never ?mind|be quiet|quiet)", re.I)
_OVER = re.compile(r"(?:^|[.!?,;…-]\s*)(?:over(?: and out)?|(?:hey )?jarvis,? (?:stop|that's (?:all|it)|over|enough)|stop talking to \w+)\W*$", re.I)
_LATER = re.compile(r"\b(?:to(?:night|morrow|day)|later|after|before|about|tonight|when|if|and then|weekend|\w+day)\b", re.I)
_NOT_THEM = re.compile(r"(?:jarvis|friday|ultron|someone|somebody|anyone|everyone|a (?:human|person))\b", re.I)


@dataclass
class Asked:
    kind: str           # talk, back, set, drop, off, on, list, enough
    who: list = field(default_factory=list)
    sure: bool = False  # the walkie-talkie was named
    span: str = ""

    def __repr__(self):
        return " ".join(filter(None, (self.kind, " + ".join(self.who), self.span)))


def understand(text: str) -> Asked | None:
    raw = " ".join(text.replace("’", "'").split()).strip(" .!?")
    said = " ".join(plain(raw).split())
    if not said or len(said.split()) > 16:
        return None

    def who(m) -> list[str] | None:
        name = next((v for k, v in m.groupdict().items() if k.startswith("who") and v), "")
        if not name:
            return []
        them = people(name)
        bad = not them or not all(them) or any(_NOT_THEM.match(n) or _NOT_WHO.fullmatch(n) or _LATER.search(n) or len(n.split()) > 3 for n in them)
        return None if bad else them
    for kind, rx in (("off", _OFF), ("on", _BACK_ON), ("list", _LIST)):
        if m := rx.fullmatch(said):
            return Asked(kind, sure=True, span=next((v for v in m.groupdict().values() if v), ""))
    if m := _BACK.fullmatch(said):
        return Asked("back", [] if re.fullmatch("him|her|them", m["who"] or "", re.I) else who(m) or [])
    for kind, patterns in (("drop", [_DROP]), ("set", [_SET]), ("talk", _TALK)):
        for rx in patterns:
            if (m := rx.fullmatch(said)) and (them := who(m)):
                return Asked(kind, them, kind != "talk" or bool(m["radio"]))
    if m := _ENOUGH.fullmatch(raw) or _ENOUGH.fullmatch(said):
        return Asked("enough", who(m) or [])
    return None


def says_over(text: str) -> bool:
    """Whether what was heard ends in the word that hands over, and not in "can you come over"."""
    return bool(_OVER.search(text.strip()))


# ---------- sound ----------
class Busy(Exception):
    """He is saying something himself."""


class Speakers:
    """The user's speakers, for as long as one friend talks. Nothing else of his plays meanwhile."""

    def __init__(self, heard=lambda piece, rate, at: None, wait: float = 3.0):
        """heard: told of all that is played, for the echo canceller (echo.py)."""
        import sounddevice as sd

        from .voice_out import PLAYING, output_device

        if not PLAYING.acquire(timeout=wait):
            raise Busy
        self._lock, self._heard, self.latency = PLAYING, heard, 0.0
        try:
            self._out = sd.OutputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32", latency="low", device=output_device(sd))
            self._out.start()
            self.latency = float(self._out.latency)
        except BaseException:
            PLAYING.release()
            raise

    def play(self, piece: np.ndarray):
        """float, -1 to 1. Waits until there is room for it."""
        with suppress(Exception):
            self._heard(piece, SAMPLE_RATE, time.monotonic() + float(self._out.latency))
        self._out.write(np.ascontiguousarray(piece, np.float32).reshape(-1, 1))

    def close(self, now: bool = False):
        lock, self._lock = self._lock, None
        if lock is None:
            return
        try:
            with suppress(Exception):
                self._out.abort() if now else self._out.stop()
            with suppress(Exception):
                self._out.close()
        finally:
            lock.release()


def tone(*pitches: float, each: float = 0.09, loud: float = 0.12) -> np.ndarray:
    t = np.arange(int(SAMPLE_RATE * each)) / SAMPLE_RATE
    edge = np.minimum(1, np.minimum(t, t[::-1]) / 0.012)
    return np.concatenate([np.sin(2 * np.pi * p * t) * edge * loud for p in pitches]).astype(np.float32)


GO, DONE = tone(660, 990), tone(740, 494)


class Even:
    """Brings a friend's voice to about the loudness of his own, whatever their microphone, and never lets it get very loud."""

    LIKE, MOST = 0.08, 0.6

    def __init__(self):
        self._level = 0.0

    def __call__(self, frame: np.ndarray) -> np.ndarray:
        x = frame.astype(np.float32) / 32768.0
        level = float(np.sqrt(np.mean(x ** 2)))
        if level > 0.006:
            self._level += (level - self._level) * (0.5 if level > self._level else 0.05)
        gain = min(4.0, max(0.25, self.LIKE / self._level)) if self._level else 1.0
        return self.MOST * np.tanh(x * gain / self.MOST)


class Turn:
    """The user talking to one friend: from asking until the microphone is shut again."""

    def __init__(self, id: str, n: int):
        self.id, self.n = id, n
        self.answer = ""             # their Jarvis: "go", "busy", "not now", or "lost"
        self.answered = threading.Event()
        self.over = threading.Event()
        self.why = ""                # why it is over: "" when the user has finished
        self.live = False            # the microphone is open to them

    def end(self, why: str = ""):
        if not self.over.is_set():
            self.why = why
            self.over.set()
            self.answered.set()

    def told(self, answer: str):
        if not self.answered.is_set():
            self.answer = answer
            self.answered.set()


class Heard:
    """A friend talking to the user."""

    def __init__(self, id: str, n: int, clock):
        self.id, self.n, self.clock = id, n, clock
        self.frames: queue.Queue = queue.Queue()
        self.live = False
        self.over = threading.Event()   # they have finished. What has come is still played
        self.cut = threading.Event()    # not a sound more
        self.done = threading.Event()   # the speakers are shut again
        self._since, self._got = 0.0, 0

    def go(self):
        self._since, self.live = self.clock(), True

    def take(self, piece: bytes):
        """Raises LineLost when more comes than anybody can have said by now."""
        self._got += len(piece) // 2
        if len(piece) % 2 or len(piece) > PIECE or self._got / SAMPLE_RATE > min(LONGEST + 10, self.clock() - self._since + 4):
            raise LineLost("not what was agreed")
        if self.cut.is_set():
            return
        sound = np.frombuffer(piece, "<i2")
        for i in range(0, len(sound), FRAME):
            self.frames.put(sound[i:i + FRAME])


class Walkie:
    def __init__(self, talk, lines, file: Path | None = None, here=lambda: True, clock=time.monotonic, wall=time.time):
        """talk: the FriendTalk. lines: friend_line.Lines. here(): it is the user, at this computer, and not someone or something for them."""
        self.talk, self.lines, self.file, self.here, self.clock, self.wall = talk, lines, file, here, clock, wall
        # Set by main, which has the microphone and the speakers
        self.mic = None                          # voice_in.Microphone
        self.speakers = Speakers                 # opens them. Raises Busy, or whatever is wrong with them
        self.why_not = lambda: ""                # why the user can't talk to a friend just now, as the end of "Not while ..."
        self.may_hear = lambda: "no"             # whether a friend may be heard now: "" for yes, "wait" or "no"
        self.quiet = lambda: True                # he is neither saying nor doing anything, so his answer to "talk to Omar" is over
        self.talking = lambda: False             # he is saying something
        self.can_show = lambda: False            # there is somewhere to show that the microphone is open, and it is
        self.say = lambda text: None             # says it out loud, now
        self.write_down = None                   # audio -> text, on this computer, to hear "over"
        self.changed = lambda **what: None       # what the sign says
        self.listen_for_name = lambda on: None   # "Hey Jarvis", while a friend is talking
        self.used = lambda: None                 # the user has just been here
        self.log = lambda **what: None
        self.kept: dict[str, dict] = {}          # friend's id -> {"id": what both call it, "state": "asked", "came" or "on"}
        self.off_until: float | None = 0.0       # by the wall clock. None: until they say so
        self.turn: Turn | None = None
        self.heard: Heard | None = None
        self.last: tuple[str, float] = ("", -1e9)  # who was heard last, and when it was over
        self._named: dict[str, float] = {}
        self._rest: dict[str, float] = {}        # not heard until then
        self._soon: dict[str, float] = {}
        self._bad: dict[str, int] = {}           # turns in a row that were cut off, or empty
        self._told: dict[str, list[float]] = {}
        self._open: dict[str, object] = {}       # friend's id -> the line
        self._used: dict[str, float] = {}
        self._held_until = -1e9
        self._up: set[str] = set()               # the friends whose lines are agreed
        self._lock, self._stop = threading.RLock(), threading.Event()
        self._load()
        talk.friends.on(KIND, self._came)
        talk.more.append(self.due)
        talk.forgotten.append(self.forget)

    # ---------- what is kept ----------
    def _load(self):
        try:
            d = json.loads(self.file.read_text(encoding="utf-8")) if self.file and self.file.exists() else {}
            off = d.get("off_until", 0.0)
            self.off_until = None if off is None else float(off)
            friends = d.get("friends")
            if isinstance(friends, dict):
                for k, v in friends.items():
                    if isinstance(v, dict) and isinstance(v.get("id"), str) and _ID.fullmatch(v["id"]) and v.get("state") in ("asked", "came", "on", "blocked"):
                        self.kept[k] = {"id": v["id"], "state": v["state"], **({"told": True} if v.get("told") else {})}
        except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError, OverflowError) as e:
            print(f"(walkie-talkie: starting afresh, who may talk to whom couldn't be read: {e.__class__.__name__})")
            self.kept, self.off_until = {}, 0.0

    def _save(self):
        if self.file:
            with self._lock:
                self.file.parent.mkdir(parents=True, exist_ok=True)
                new = self.file.with_suffix(".new")
                new.write_text(json.dumps({"friends": self.kept, "off_until": self.off_until}), encoding="utf-8")
                new.replace(self.file)

    def _keep(self) -> bool:
        try:
            self._save()
            return True
        except OSError as e:
            print(f"(walkie-talkie: who may talk to whom couldn't be saved: {e})")
            return False

    def _state(self, id: str) -> str:
        return (self.kept.get(id) or {}).get("state", "")

    @property
    def off(self) -> bool:
        return self.off_until is None or self.off_until > self.wall()

    @property
    def on(self) -> bool:
        """Somebody is talking, or about to."""
        return bool(self._mine() or self.heard)

    def _mine(self) -> Turn | None:
        """The user's turn. One that they called off while it was still ringing is none any more."""
        t = self.turn
        return t if t and (t.live or not t.over.is_set()) else None

    def holds(self) -> bool:
        """Whether what the microphone hears is to be kept from him: a friend's voice comes out of the speakers."""
        h = self.heard
        return bool(h and h.live) or self.clock() < self._held_until

    # ---------- words ----------
    @property
    def user(self) -> str:
        return self.talk.user

    def _name(self, id: str) -> str:
        return (self.talk.friends.get(id) or {"name": "your friend"})["name"]

    ADDRESSES = "The two computers connect directly for that, so each learns the other's internet address. "
    CANNOT = "This computer can't open a direct line to another, {user}. That needs a Windows PC, or a Mac with Apple's own chip."
    UNSAVED = " But I couldn't save that, so say it again after I've been restarted."
    AT_HERE = "Ask me that at the computer you'd talk from, {user}."

    # ---------- what the user says ----------
    def handle(self, text: str) -> str | None:
        """What to say to it, or None if it isn't about this."""
        w = understand(text)
        if w is None or w.kind == "enough":
            return self.hush(w.who) if w and self.on else None
        them = [self.talk.friends.find(n) for n in w.who]
        if w.kind == "back":
            if not them:
                id, when = self.last
                them = [self.talk.friends.get(id)] if self.clock() - when < RECENT else [None]
            if them[0] is None:
                return None
        if None in them:
            if not w.sure or w.kind == "drop" or re.search(r"to me\W*$", text, re.I):
                return None  # "talk to Omar": they may mean somebody else, or only be saying what they'll do
            self.talk.runner.moved_on()
            name = next(n for n, f in zip(w.who, them) if f is None)
            return f"I'm not connected with {name}'s Jarvis, {self.user}. Say, connect me with {name}'s Jarvis, and I'll make an invitation."
        self.talk.runner.moved_on()
        if len(them) > 1:
            return f"It's for one friend at a time, {self.user}. Who shall it be?"
        try:
            if w.kind == "list":
                return self._list()
            if w.kind == "drop":
                if self.on and re.search(r"\b(?:stop|end|cancel) (?:the |a |my |our )?(?:walkie|two)", text, re.I) and (said := self.hush(w.who)):
                    return said  # only what is going on now
                return self._drop(them[0])
            if w.kind == "off":
                return self._turn_off(span(w.span.lower()) if w.span else timedelta())
            if not self.here():
                return self.AT_HERE.format(user=self.user)
            if w.kind == "on":
                self.off_until = 0.0
                self._keep()
                self._agree()
                return f"The walkie-talkie is on, {self.user}. {self._list()}"
            if not possible():
                return self.CANNOT.format(user=self.user)
            f = them[0]
            state = self._state(f["id"])
            if state == "came":
                text = self._asks(f["id"])
                self._ask(f["id"], text)
                return text
            if state != "on" or w.kind == "set" and re.search(r"\bask\b", text, re.I):
                return self._offer(f, text)
            return self._talk(f) if w.kind != "set" or self.off else f"It's on already, {self.user}. Say, talk to {f['name']}."
        except (ActionError, NotSent) as e:
            return str(e) if isinstance(e, ActionError) else f"{str(e).rstrip('.')}, {self.user}."

    def _list(self) -> str:
        names = [self._name(k) for k, v in self.kept.items() if v["state"] == "on" and self.talk.friends.get(k)]
        if not names:
            return f"Nobody can talk to you on it yet, {self.user}. Say, set up a walkie-talkie with, and a friend's name."
        who = names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"
        return f"You and {who} can talk to each other{', but the walkie-talkie is off now' if self.off else ''}, {self.user}."

    def _drop(self, f: dict) -> str:
        was = self._state(f["id"])
        self._close(f["id"])
        self.kept[f["id"]] = {"id": secrets.token_hex(8), "state": "blocked"}
        saved = self._keep()
        self._agree()
        return f"{f['name']} can't talk to you here {'any more' if was == 'on' else 'now'}, {self.user}, and isn't told. Say, set up a walkie-talkie with {f['name']}, if you change your mind.{'' if saved else self.UNSAVED}"

    def _turn_off(self, length: timedelta) -> str:
        length = min(length, LONGEST_OFF)
        until = self.wall() + length.total_seconds() if length else None
        if length and not self.here() and (self.off_until is None or self.off_until > until):
            return f"It's off for longer than that already, {self.user}. To shorten it, tell me at the computer itself."
        self.off_until = until
        saved = self._keep()
        self._agree()
        return f"The walkie-talkie is off{f' for {say_length(length)}' if length else ''}, {self.user}. Nobody can talk to you here{'' if length else ' until you turn it on again'}.{'' if saved else self.UNSAVED}"

    # ---------- allowing it ----------
    def _offer(self, friend: dict, text: str) -> str:
        if self._state(friend["id"]) == "asked" and not re.search(r"\bask\b", text, re.I) and (msg := self.kept[friend["id"]].get("msg")):
            waiting = self.talk.friends.on_its_way(msg)
            return (f"{friend['name']}'s Jarvis hasn't heard of it yet, {self.user}. Their computer is probably off." if waiting else
                    f"I've asked, {self.user}, and {friend['name']} hasn't said yes yet. To ask once more, say, ask {friend['name']} for a walkie-talkie.")
        if sum(v["state"] in ("asked", "on") for v in self.kept.values()) >= MOST_FRIENDS:
            return f"That would be more than {MOST_FRIENDS} friends on it, {self.user}. Turn it off with one first."
        wait = "" if friend["sure"] else f"{friend['name']} hasn't used your invitation yet, so it waits until then. "
        return self.talk._question(f"{friend['name']} has to allow that first. I'd ask whether the two of you can talk as on a walkie-talkie: once it's a yes, either of you says, talk to, and the other's name, and what you say comes out of the other's "
                                   f"speakers at once. Your microphone only opens when you ask for it, and you can turn it off at any time. {wait}{self.ADDRESSES}Shall I ask?",
                                   lambda: self._go(friend), f"Asking {friend['name']}'s Jarvis for a walkie-talkie.", to=f"{friend['name']}'s Jarvis", words="talking as on a walkie-talkie", asked=text)

    def _go(self, friend: dict) -> str:
        """After the yes."""
        if not self.here():
            raise ActionError(self.AT_HERE.format(user=self.user))
        if self._state(friend["id"]) == "came":  # they asked meanwhile, and both want it
            return self._allow(friend["id"])
        about = secrets.token_hex(8)
        try:
            msg = self.talk.friends.send(friend, KIND, {"do": "ask", "id": about})
        except (NotSent, OSError) as e:
            raise ActionError(f"{str(e).rstrip('.') if isinstance(e, NotSent) else 'That did not work'}, {self.user}, so nobody was asked.") from e
        self._close(friend["id"])
        self.kept[friend["id"]] = {"id": about, "state": "asked", "msg": msg}
        if self.off:
            self.off_until = 0.0
        self._keep()
        self._agree()
        self.talk._did(f"asked {friend['name']} for a walkie-talkie")
        return f"Asked, {self.user}. I'll tell you when {friend['name']} says yes."

    def _came(self, friend: dict, body: dict):
        """From the letterbox."""
        id, do, about = friend["id"], body.get("do"), body.get("id")
        if not isinstance(about, str) or not _ID.fullmatch(about):
            return
        with self._lock:
            ours = self.kept.get(id) or {}
            state = ours.get("state", "")
            before = dict(self.kept)
            if do == "ask":
                if state == "blocked" or state == "came" and ours["id"] == about:
                    return
                if state == "on" or state == "asked" and about < ours["id"]:  # the user has said yes to this friend already. When both asked, the smaller number is the one that counts
                    self.kept[id] = {"id": about, "state": "on"}
                elif state == "asked":
                    if ours.get("again") != about:  # ours counts, but it may have come while they had turned the user down, and gone nowhere
                        ours["again"] = about
                        with suppress(NotSent, OSError):
                            self.talk.friends.send(friend, KIND, {"do": "ask", "id": ours["id"]})
                    return
                else:
                    self.kept[id] = {"id": about, "state": "came"}
            elif do == "yes" and state == "asked" and ours["id"] == about:
                self.kept[id] = {"id": about, "state": "on"}
            else:
                return
            try:
                self._save()
            except OSError:
                self.kept = before
                raise  # it comes again
            now = self.kept[id]["state"]
        if now != "on":
            return
        if do == "ask":
            with suppress(NotSent, OSError):
                self.talk.friends.send(friend, KIND, {"do": "yes", "id": about})
        if state == "asked":
            self.talk._note(f"{friend['name']} is on the walkie-talkie with you now, {self.user}. Say, talk to {friend['name']}, whenever you like.")
        self._agree()

    def _asks(self, id: str) -> str:
        name = self._name(id)
        said = f"{name} asks if the two of you can talk as on a walkie-talkie. "
        if not possible():
            c = self.CANNOT.format(user=self.user)
            return said + "But " + c[0].lower() + c[1:]
        return (said + f"What {name} says to you would then come out of your speakers here at once, and you can talk back the same way. Your microphone only opens when you ask for it, and you can turn it off at any time. "
                       f"{self.ADDRESSES}Shall I allow it?")

    def _ask(self, id: str, text: str):
        def no() -> str:
            self._forget_asking(id)
            return f"Then not, {self.user}. I've told {self._name(id)} nothing."
        self.talk._question(text, lambda: self._allow(id), f"{self._name(id)} asks for a walkie-talkie with the user, through their Jarvis. Allowing it.", refused=no)

    def _forget_asking(self, id: str):
        with self._lock:
            if self._state(id) == "came":
                self.kept.pop(id)
                self._keep()

    def _allow(self, id: str) -> str:
        if not self.here():
            (self.kept.get(id) or {}).pop("told", None)
            raise ActionError(f"Say that at the computer they'd be heard on, {self.user}. I'll ask you again there.")
        name, about = self._name(id), (self.kept.get(id) or {}).get("id")
        if self._state(id) != "came":
            raise ActionError(f"That's gone, {self.user}. Say, set up a walkie-talkie with {name}.")
        try:
            self.talk.friends.send(id, KIND, {"do": "yes", "id": about})
        except (NotSent, OSError) as e:
            raise ActionError(f"I couldn't tell {name}'s Jarvis, {self.user}, so it isn't on. Try again in a moment.") from e
        self.kept[id], self.off_until = {"id": about, "state": "on"}, 0.0
        self._keep()
        self._agree()
        self.talk._did(f"let {name} talk to the user on the walkie-talkie")
        return f"Done, {self.user}. Say, talk to {name}, to be heard there, and, don't let {name} talk to me, to end it."

    def due(self) -> tuple | None:
        """As FriendTalk.due: a friend who asks."""
        now = self.wall()
        for id, v in list(self.kept.items()):
            told = [t for t in self._told.get(id, []) if now - t < 86400]
            if v["state"] != "came" or v.get("told") or len(told) >= MOST_TOLD or not self.talk.friends.get(id):
                continue
            text = self._asks(id)

            def heard(id=id, v=v, told=told, asks=text.endswith("?")):
                v["told"] = True
                self._told[id] = [*told, now]
                if not asks:
                    self._forget_asking(id)
            return text, (lambda id=id, text=text: self._ask(id, text)) if text.endswith("?") else None, heard
        return None

    # ---------- the lines ----------
    def _agree(self):
        """Have a line ready to be opened with each friend it is on with, and with nobody else."""
        with self._lock:
            want = {} if self.off or not possible() or self._stop.is_set() else {k: v["id"] for k, v in self.kept.items() if v["state"] == "on"}
            now = {f"{k} {about}" for k, about in want.items()}
            gone, self._up = self._up - now, self._up & now
        for key in gone:
            id, about = key.split()
            self._hang_up(id)
            self.lines.over(KIND, about)
        for key in now - self._up:
            id, about = key.split()
            try:
                self.lines.agree(id, KIND, about, lambda line, id=id: self._on_the_line(id, line))
                self._up.add(key)
            except NotSent as e:  # tried again by run()
                print(f"[walkie-talkie] {e}")

    def _hang_up(self, id: str):
        """Whoever is talking on that line isn't any more."""
        t, h = self.turn, self.heard
        if t and t.id == id:
            t.end("stopped")
        if h and h.id == id:
            h.cut.set()

    def _close(self, id: str):
        about = (self.kept.get(id) or {}).get("id")
        self._hang_up(id)
        if about:
            self._up.discard(f"{id} {about}")
            self.lines.over(KIND, about)

    def _tell(self, id: str, **words) -> bool:
        line = self._open.get(id)
        if line is None:
            return False
        try:
            line.say(words, timeout=5)
            return True
        except (LineLost, ValueError):
            return False

    def _on_the_line(self, id: str, line):
        """On the line's own thread, for as long as it is open."""
        with self._lock:
            self._open[id], self._used[id] = line, self.clock()
        threading.Thread(target=self._beat, args=(id, line), name="walkie-talkie", daemon=True).start()
        words, since = 0, self.clock()
        try:
            while True:
                m = line.hear(SILENT)
                if isinstance(m, bytes):
                    h = self.heard
                    if h and h.id == id and h.live and not h.over.is_set():
                        h.take(m)
                    continue  # what comes after they were cut off is on its way still, and goes nowhere
                now = self.clock()
                words, since = (words + 1, since) if now - since < 10 else (1, now)
                if words > 100:
                    raise LineLost("too much talk")
                self._words(id, m)
        finally:
            with self._lock:
                mine = self._open.get(id) is line
                if mine:
                    self._open.pop(id)
            t, h = self.turn, self.heard
            if mine and t and t.id == id:
                t.told("lost")
                t.end("lost")
            if mine and h and h.id == id:
                h.over.set()

    def _words(self, id: str, m: dict):
        do, n = m.get("do"), m.get("n")
        if do == "ping" or type(n) is not int or not 0 < n < 1 << 31:
            return
        t, h = self.turn, self.heard
        if do == "may":
            self._used[id] = self.clock()
            if t and t.id == id and not t.live and n > t.n:  # both at the same moment: the larger number goes first
                t.told("crossed")
            threading.Thread(target=self._receive, args=(id, n), name="walkie-talkie, a friend", daemon=True).start()
        elif do == "go" and not (t and t.id == id and t.n == n and not t.over.is_set()):
            self._tell(id, do="over", n=n)  # the user has called it off meanwhile
        elif t and t.id == id and t.n == n:
            if do == "go":
                t.told("go")
            elif do == "no":
                t.told("busy" if m.get("why") == "busy" else "not now")
            elif do == "enough":
                t.end("enough")
        elif h and h.id == id and h.n == n and do == "over":
            h.over.set()

    def _beat(self, id: str, line):
        while not line.closed and not self._stop.wait(BEAT):
            t, h = self.turn, self.heard
            if t and t.id == id or h and h.id == id:
                self._used[id] = self.clock()
            if self.clock() - self._used.get(id, 0) > LINGERS:
                return line.close()
            try:
                line.say({"do": "ping"}, timeout=5)
            except (LineLost, ValueError):
                return line.close()

    # ---------- the user talks ----------
    def _talk(self, f: dict) -> str:
        if self.off:
            return f"The walkie-talkie is off, {self.user}. Say, turn on the walkie-talkie, first."
        if t := self._mine():
            return f"You're on with {self._name(t.id)} already, {self.user}."
        if (h := self.heard) and not h.done.is_set():
            return f"{self._name(h.id)} is still talking, {self.user}. Say it again after the tone."
        if self.mic is None or not getattr(self.mic, "there", True):
            return f"I have no microphone here, {self.user}, so there's nothing for {f['name']} to hear."
        if why := self.why_not():
            return f"Not while {why}, {self.user}."
        self.turn = turn = Turn(f["id"], secrets.randbelow((1 << 31) - 2) + 1)
        threading.Thread(target=self._run_turn, args=(turn,), name="walkie-talkie, talking", daemon=True).start()
        return f"{'Go ahead' if f['id'] in self._open else 'Getting ' + f['name'] + '. Go ahead'} after the tone, {self.user}."

    def _run_turn(self, t: Turn):
        name, said, seconds = self._name(t.id), "", 0.0
        self._sign()
        try:
            said = self._get_through(t, name)
            if not said and not t.over.is_set():
                seconds = self._live(t)
                said = self._afterwards(t, name)
        except Exception as e:
            print(f"[walkie-talkie] {e.__class__.__name__}: {e}")
            said = f"That didn't work, {self.user}. {name} heard {'some of it' if seconds else 'nothing'}."
        finally:
            t.end()
            if self.turn is t:
                self.turn = None
            self._sign()
            self.log(talked=round(seconds, 1), why=t.why)
        if said:
            self.say(said)

    def _get_through(self, t: Turn, name: str) -> str:
        """Until their Jarvis is ready to play it. "" once it is, or what to tell the user."""
        lost = f"I can't get through to {name}, {self.user}. Either the computer there is off, or the walkie-talkie is."
        if t.id not in self._open:
            about = self.kept[t.id]["id"]
            try:
                if not self.lines.ring(t.id, KIND, about, wait=RING):
                    return "" if t.over.is_set() else lost
            except NotSent as e:
                return f"{str(e).rstrip('.')}, {self.user}."
            until = self.clock() + 2
            while t.id not in self._open and self.clock() < until:
                time.sleep(0.02)  # the line is there, and its thread is just taking it
        until = self.clock() + 20
        while not self.quiet() and self.clock() < until and not t.over.is_set():
            time.sleep(0.05)
        if t.over.is_set():
            return lost if t.why == "lost" else ""
        if not self._tell(t.id, do="may", n=t.n):
            return lost
        t.answered.wait(READY + 5)
        if t.over.is_set() and t.why != "lost":
            return ""
        if t.answer == "go":
            return ""
        t.end("no")
        if t.answer == "crossed":
            return ""  # the user hears them instead, and that says it all
        return {"busy": f"{name}'s Jarvis is in the middle of something, {self.user}. Try again in a minute.", "not now": f"{name} can't be reached by voice just now, {self.user}."}.get(t.answer, lost)

    def _live(self, t: Turn) -> float:
        """The microphone is open to the friend. How many seconds of it went there."""
        mic, frames, until = self.mic, queue.Queue(), self.clock() + 3
        while not self.can_show() and self.clock() < until and not t.over.is_set():
            time.sleep(0.05)  # his window was closed, and is on its way
        why = self.why_not() or ("something else is using my microphone" if mic is None or mic.aside else "")
        if t.over.is_set() or why or not self.can_show():
            called_off = t.over.is_set()
            t.end("stopped" if why else "not shown")
            self._tell(t.id, do="over", n=t.n)
            if not called_off:
                self.say(f"Not while {why}, {self.user}." if why else f"I have nowhere to show you that your microphone is open, {self.user}, so I've left it shut.")
            return 0.0
        self._tone(GO)
        if mic.aside:  # they began to type by voice during the tone
            t.end("stopped")
            self._tell(t.id, do="over", n=t.n)
            return 0.0
        sent, spoke, silence, looked, tail = 0, False, 0.0, True, []
        room = max(300.0, min(NOISE_CAP, getattr(mic, "noise_floor", 100.0)) * 3)
        take = frames.put
        t.live = True
        self._sign()
        began = self.clock()
        mic.aside = take
        try:
            while not t.over.is_set():
                if self.clock() - began > LONGEST:
                    t.end("long")
                    break
                if frames.qsize() * FRAME_SECONDS > BEHIND:
                    t.end("slow")
                    break
                if not mic.there or mic.aside is not take or self.why_not():
                    t.end("stopped")
                    break
                if not self.can_show():
                    t.end("not shown")
                    break
                try:
                    batch = [frames.get(timeout=0.3)]
                except queue.Empty:
                    continue
                while len(batch) < 8 and not frames.empty():
                    batch.append(frames.get_nowait())
                if spoken := self.talking():  # a timer of the user's, say, which is none of the friend's business. They get silence, or they'd think the line was gone
                    batch = [np.zeros_like(f) for f in batch]
                line = self._open.get(t.id)
                if line is None:
                    t.end("lost")
                    break
                line.send(np.concatenate(batch).astype("<i2").tobytes(), timeout=BEHIND)
                sent += len(batch)
                if spoken:
                    continue  # nor does the user have to talk over it
                for f in batch:
                    loud = rms(f) > room
                    spoke, silence = spoke or loud, 0.0 if loud else silence + FRAME_SECONDS
                    looked = looked and not loud
                tail = (tail + batch)[-int(TAIL / FRAME_SECONDS):]
                if spoke and silence >= PAUSE and not looked:
                    looked = True
                    threading.Thread(target=self._listen_for_over, args=(t, tail), name="walkie-talkie, over", daemon=True).start()
                if silence >= (QUIET if spoke else NOTHING):
                    t.end("" if spoke else "nothing")
        except LineLost:
            t.end("lost")
        finally:
            if mic.aside is take:
                mic.aside = None
            t.live = False
            self._sign()
            self._tell(t.id, do="over", n=t.n)
            self.used()
        self._tone(DONE)
        return sent * FRAME_SECONDS

    def _listen_for_over(self, t: Turn, frames: list):
        try:
            if self.write_down and says_over(self.write_down(np.concatenate(frames).astype(np.float32) / 32768.0) or ""):
                t.end()
        except Exception as e:  # the silence will do
            print(f"[walkie-talkie] couldn't listen for “over” ({e.__class__.__name__}: {e}).")

    def _afterwards(self, t: Turn, name: str) -> str:
        return {"lost": f"I lost the line to {name}, {self.user}, so the end of that may not have got there.",
                "slow": f"The line to {name} is too slow just now, {self.user}, so the end of that didn't get there.",
                "enough": f"{name} has stopped listening, {self.user}.",
                "long": f"That was two minutes, {self.user}, so I've shut your microphone. Say, talk to {name}, to go on.",
                "nothing": f"I didn't hear you say anything, {self.user}, so I've shut your microphone again."}.get(t.why, "")

    def _tone(self, sound: np.ndarray):
        try:
            out = self.speakers()
        except Exception as e:  # the sign is there still
            print(f"[walkie-talkie] no tone: {e.__class__.__name__}")
            return
        try:
            out.play(sound)
        except Exception as e:  # the headphones were pulled out, say
            print(f"[walkie-talkie] no tone: {e.__class__.__name__}")
        finally:
            out.close()  # or he could never speak again

    # ---------- a friend talks ----------
    def _receive(self, id: str, n: int):
        until = self.clock() + READY
        h, crossed = None, False
        try:
            while True:
                t = self._mine()
                crossed = crossed or bool(t and t.id == id and t.answer == "crossed")
                may = "no" if self.off or self._state(id) != "on" or self._rest.get(id, -1e9) > self.clock() else self.may_hear()
                if may == "no":
                    return self._tell(id, do="no", n=n, why="not now")
                if not may and self._soon.get(id, -1e9) < self.clock() and not (t and not (t.id == id and t.answer == "crossed")):
                    with self._lock:
                        if self.heard is None:
                            h = self.heard = Heard(id, n, self.clock)
                            break
                if self.clock() > until or id not in self._open or t and t.live:
                    return self._tell(id, do="no", n=n, why="busy")
                time.sleep(0.05)
            self._sign()
            self._play(h, until + 3)
        except Exception as e:
            print(f"[walkie-talkie] {e.__class__.__name__}: {e}")
            self._tell(id, do="no" if not h or not h.live else "enough", n=n, why="not now")
        finally:
            if h:
                self.heard = None
                self._sign()
            if crossed and not (h and h._since):  # the user stepped back for them, and then heard nobody
                self.say(f"{self._name(id)} was about to talk to you at the same moment, {self.user}, and it came to nothing. Say it again if you like.")

    def _play(self, h: Heard, until: float):
        """until: by then their Jarvis has given up waiting."""
        name = self._name(h.id)
        if self.clock() - self._named.get(h.id, -1e9) > NAMED:
            self.say(f"{name}, {self.user}.")
        wait = self.clock() + 3
        while (may := self.may_hear()) == "wait" and self.clock() < wait:
            time.sleep(0.05)
        if may or h.cut.is_set():
            return self._tell(h.id, do="no", n=h.n, why="busy" if may == "wait" else "not now")
        try:
            out = self.speakers()
        except Busy:
            return self._tell(h.id, do="no", n=h.n, why="busy")
        if self.clock() > until:
            out.close()
            return self._tell(h.id, do="no", n=h.n, why="busy")
        cut, spoke, hushed = True, 0, 0.0
        even, begun, waited, frames = Even(), False, self.clock(), h.frames
        try:
            h.go()  # from here on his ears are shut
            self.listen_for_name(True)
            self._sign()
            out.play(GO)
            if not self._tell(h.id, do="go", n=h.n):
                return
            while not h.cut.is_set():
                if self.may_hear() == "no":  # they have just begun to share their screen, say
                    h.cut.set()
                    break
                if not begun and not h.over.is_set() and frames.qsize() < 2 and self.clock() - waited < 0.4:
                    time.sleep(0.01)  # a little in hand, for the bumps on the way
                    continue
                try:
                    f = frames.get(timeout=0.02 if h.over.is_set() else 0.1)
                except queue.Empty:
                    if h.over.is_set():
                        cut = False
                        break
                    if self.clock() - waited > STALL:
                        break
                    begun = False
                    continue
                begun, waited = True, self.clock()
                spoke, hushed = (spoke + 1, 0.0) if rms(f) > 200 else (spoke, hushed + FRAME_SECONDS)
                if hushed > HUSH:
                    break
                left = frames.qsize() * FRAME_SECONDS
                if left > 3 or left > 0.6 and rms(f) < 200:  # it got behind: a pause less, and it has caught up
                    continue
                out.play(even(f))
            if not cut:
                out.play(DONE)
        finally:
            self.listen_for_name(False)
            out.close(now=h.cut.is_set())
            # His ears are open again before the friend is told anything, which can take a while on a bad line
            now = self.clock()
            self._held_until = now + (0.2 if h.cut.is_set() else HOLD) + min(1.0, max(0.0, getattr(out, "latency", 0.0)))
            self.last, self._named[h.id], self._soon[h.id] = (h.id, now), now, now + GAP
            h.live = False
            h.over.set()
            h.done.set()
            self._sign()
            bad = self._bad[h.id] = self._bad.get(h.id, 0) + 1 if h.cut.is_set() or spoke < 3 else 0
            if h.cut.is_set() or bad > 1:
                self._rest[h.id] = now + (REST if h.cut.is_set() else EMPTY) * 2 ** min(bad - 1, 6)
            if cut:
                self._tell(h.id, do="enough", n=h.n)
            self.log(heard=round(self.clock() - h._since, 1), cut=cut)

    # ---------- stopping it ----------
    def hush(self, who: list = ()) -> str | None:
        """Whoever talks stops now: the user, whose microphone is shut, or the friend, who isn't heard any further. None if nobody does."""
        t, h = self._mine(), self.heard
        if who and not any(self.talk.friends.find(n) == self.talk.friends.get(x.id) for n in who for x in (t, h) if x):
            return None
        if t:
            was = t.live
            t.end("stopped")
            self._sign()
            return f"Your microphone is shut, {self.user}." if was else f"As you like, {self.user}. Nothing you said went to {self._name(t.id)}."
        if h:
            h.cut.set()
            return f"{self._name(h.id)} isn't heard any more, {self.user}."
        return None

    def called(self):
        """ "Hey Jarvis", while a friend is talking."""
        if h := self.heard:
            h.cut.set()
            h.done.wait(1.5)

    # ---------- the sign ----------
    def state(self) -> dict:
        t, h = self._mine(), self.heard
        if t:
            return {"on": True, "live": t.live, "mine": True, "text": f"{self._name(t.id)} hears you" if t.live else f"Getting {self._name(t.id)}"}
        if h and not h.done.is_set():
            return {"on": True, "live": h.live, "mine": False, "text": f"{self._name(h.id)} is talking"}
        return {"on": False, "live": False, "mine": False, "text": ""}

    def _sign(self):
        try:
            self.changed(**self.state())
        except Exception as e:
            print(f"[walkie-talkie] {e.__class__.__name__}: {e}")

    # ---------- all the while ----------
    def forget(self, id: str = ""):
        """That friend is gone, or everyone."""
        for k in [id] if id else list(self.kept):
            self._close(k)
            self.kept.pop(k, None)
        self._keep()

    def run(self):
        while not self._stop.wait(2):
            try:
                if self._due_up():
                    self._agree()
            except Exception as e:
                print(f"[walkie-talkie] {e.__class__.__name__}: {e}")

    def _due_up(self) -> bool:
        """Whether the lines that are agreed aren't those that should be: it was off for an hour, and that is over."""
        want = set() if self.off or not possible() else {f"{k} {v['id']}" for k, v in self.kept.items() if v["state"] == "on"}
        return want != self._up

    def start(self):
        self._agree()
        threading.Thread(target=self.run, name="walkie-talkie", daemon=True).start()

    def close(self):
        self._stop.set()
        for x in (self.turn, self.heard):
            if x:
                x.end("stopped") if isinstance(x, Turn) else x.cut.set()
        if self.mic is not None and self.turn and self.turn.live:
            self.mic.aside = None


def make_walkie(brain, here) -> Walkie | None:
    """With `friends:` in config.yaml, on the line that files go over too (friend_beam.py)."""
    if not brain.friend_talk or not brain.friend_beam:
        return None
    beams = getattr(brain.friend_beam, "path", None)
    return Walkie(brain.friend_talk, brain.friend_beam.lines, Path(beams).with_name(".jarvis_friend_walkie.json") if beams else None, here=here)
