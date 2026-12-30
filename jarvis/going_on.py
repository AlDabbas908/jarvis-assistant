"""Hearing what the user adds while he is still thinking: "Drop my needle." ... "On my headset."

He used to be deaf from the end of a request until he began to answer, which is mostly three to five seconds. Now he goes on listening:
- what they add within a few seconds belongs to the request. He starts again with all of it, and nothing of the first try is done or said;
- "never mind" or "stop" ends it there, however long he has been thinking;
- once he has begun to do something, what they say is the next request, and he gets to it when he has answered this one;
- while someone is talking he neither begins to talk nor to do anything.
What isn't for him, isn't their voice, or is only a noise or "please" changes nothing: the first answer comes as it would have.

Only while the microphone is open anyway: not when it is muted, in a lesson, while something is typed by voice, or with music on a speaker.
What he says while he thinks ("one moment, sir") is left to voice_in.BargeIn, and picked up here if they cut in on it.
"""
from __future__ import annotations

import re
import threading
import time
from collections import deque

import numpy as np

from .personality import normalize
from .voice_in import FRAME, NOISE_CAP, rms

BELONGS = 4.0     # seconds after the request ended: what begins later is something new, unless it is "stop"
BRIEF = 40        # frames, 3.2 s with the silence after it: longer than this it isn't "stop", so nobody need listen to it
STARTS = 3        # loud frames of the last five, and someone is talking
LEAD = 6          # frames kept from before that
OVER = 9          # quiet frames that end it: 0.7 s. He is waiting to get on, and they have said the most of it
MOST = 250        # frames: 20 s
PATIENCE = 8.0    # seconds he holds back at most, whoever is talking: it may be the television
HOLDS = 3.0       # and with an answer that is there already
SHORTLY = 1.5     # and to find out whether something brief, said late, was "stop"
LEFT = "Never mind."  # what stands for a click on Stop, as if it had been said
HIS_OWN = 0.25    # seconds after he stopped talking in which the room may still be ringing with it

# Said after a request, these ask for nothing more.
_NOTHING = re.compile(r"(?:(?:please|thanks|thank you|thank|you|ok|okay|yes|yeah|yep|right|all ?right|cool|nice|good|great|sir|jarvis|bro|man|mate|friday|ultron|edith|so|well|very much|cheers|hm+|uh+|um+|oh|ah)\W*)+", re.I)
_CALLED_OFF = re.compile(r"(?:(?:no|oh|ah|wait|actually|okay|ok|sorry|jarvis|you know what|hold on)\W+)*(?:never ?mind(?: (?:that|it))?|forget (?:it|that|about (?:it|that))|cancel(?: (?:it|that))?|scrap (?:it|that)|"
                         r"don't (?:bother|worry about it|do (?:it|that))|leave it)(?:\W+(?:jarvis|please|thanks|thank you|sir))*\W*", re.I)
# What begins like this carries on the same sentence.
_CARRIES_ON = re.compile(r"(?:on|in|into|at|to|with|without|for|from|by|about|after|before|under|over|until|till|as|of|and|or|but|because|so that|that|which|who|when|where|if|unless|except|instead|then|not|than|called|named|saying|using)\b", re.I)

# What leaves a request he has been at for a while. Fewer words than at the start, as a minute's work is lost if the room said them ("wait", "that's enough").
_LEAVES = re.compile(r"(?:stop|cancel)(?: (?:it|that|this|now|thinking(?: about (?:it|that))?))?", re.I)
_CALLING = re.compile(r"^(?:(?:hey|okay|ok|please|no|actually|jarvis|friday|ultron|edith)\W+)+|(?:\W+(?:please|now|jarvis|friday|ultron|edith|sir|thanks|thank you))*\W*$", re.I)

_A_QUESTION = re.compile(r"(?:who|which|when|where|if)\b.*\?\s*$", re.I | re.S)  # but not "who are you talking to?"


def joined(first: str, more: str) -> str:
    """Both as one request, the way it would have been written without the pause."""
    first, more = first.strip(), more.strip()
    if _A_QUESTION.match(more):
        return f"{first if re.search(r'[.?!…]$', first) else first + '.'} {more}"
    if _CARRIES_ON.match(more) or re.search(r"(?:\w|,|-|–|—|…|\.\.\.)$", first):
        return f"{re.sub(r'[\s.,!?…–—-]+$', '', first)} {more[:1].lower() + more[1:] if _CARRIES_ON.match(more) else more}"
    return f"{first} {more}"


def called_off(text: str) -> bool:
    return bool(_CALLED_OFF.fullmatch(text.strip()))


def leaves(text: str) -> bool:
    """Whether it says, and says only, that no answer is wanted any more."""
    text = _CALLING.sub("", text.strip())
    return bool(_LEAVES.fullmatch(text)) or called_off(text)


def adds_nothing(text: str) -> bool:
    return not normalize(text) or bool(_NOTHING.fullmatch(text.strip()))


class WentOn(Exception):
    """The user added to the request before anything came of it. `more` is what they said."""

    def __init__(self, more: str):
        super().__init__("the user went on")
        self.more = more


class Round:
    """One request, from its end until its answer begins."""

    thinks = False  # a model is at work on it

    def __init__(self, own: GoingOn):
        self._own, self._lock = own, threading.Condition()
        self._last: deque = deque(maxlen=LEAD)
        self._votes: deque = deque(maxlen=5)
        self._said: list | None = None  # what is being said now
        self._over_him = False  # and it began over his own voice
        self._quiet, self._judging, self._late, self._since, self._his = 0, 0, 0, 0.0, -1e9  # _late: how many of those being judged can only be "stop"
        self._began = own.clock()
        self.jobs: list = []  # the answers being written for it (main._Answer)
        self._doing = False   # he has begun to do or to answer it
        self._over = False
        self.dropped = False  # it began again with more: whatever still works on this one is to leave it
        self.more = ""        # what they added
        self._added: list = []  # and the sound of it
        self._next: list = [] # sound that is the next request
        self.loud = False     # music is playing aloud, which sounds like someone talking
        threading.Thread(target=self._look_around, name="is there music", daemon=True).start()  # it can take a tenth of a second

    def _look_around(self):
        try:
            self.loud = bool(self._own.noisy())
        except Exception:
            self.loud = False  # then it is as if nothing were playing

    def talking(self) -> bool:
        """Whether someone is saying something just now, or has a moment ago and it isn't clear yet what."""
        return not (self.loud or self._over) and (self._said is not None or self._judging > 0)

    # ---------- the sound, on the audio thread ----------
    def heard(self, frame: np.ndarray):
        with self._lock:
            if self._over or self._own.paused or self.loud:
                return
            b = self._own.barge
            if self._doing and b is not None and b.triggered.is_set():
                return  # they cut in on his answer: that is BargeIn's, and is dealt with once
            now = self._own.clock()
            if self._own.speaker.speaking.is_set():
                self._his = now
                if self._said is None:  # BargeIn's
                    self._votes.clear()
                    self._last.clear()
                    return
                if self._doing:  # he couldn't wait any longer. What they say from here on is BargeIn's too
                    self._next.append(np.concatenate(self._said))
                    self._said = None
                    return
            loud = rms(frame) > max(300.0, min(NOISE_CAP, self._own.mic.noise_floor) * 3)
            if self._said is None:
                self._last.append(frame)
                self._votes.append(loud and now - self._his > HIS_OWN)
                if sum(self._votes) >= STARTS:
                    self._said, self._quiet, self._since = list(self._last), 0, now
                return
            self._said.append(frame)
            self._quiet = 0 if loud else self._quiet + 1
            if self._quiet >= OVER or len(self._said) >= MOST:
                self._stopped()

    @property
    def queued(self) -> bool:
        """A whole new request has already been heard while waiting for this answer."""
        with self._lock:
            return bool(self._next and not self._judging)

    def _stopped(self):
        said, self._said = np.concatenate(self._said), None
        over_him, self._over_him = self._over_him, False
        self._votes.clear()
        self._last.clear()
        late = self._since - self._began > BELONGS
        if self._doing or late and not (self.thinks and len(said) <= BRIEF * FRAME):
            self._next.append(said)
            self._lock.notify_all()
            return
        if late:
            self._next.append(said)  # the next request, unless it is "stop"
            self._late += 1
        self._judging += 1
        threading.Thread(target=self._judge, args=(said, over_him, late), name="did they go on", daemon=True).start()

    def _judge(self, said: np.ndarray, over_him: bool, late: bool = False):
        try:
            audio = said.astype(np.float32) / 32768.0
            text = self._own.judge(audio, over_him)
            stops = late and bool(text) and leaves(text) and self._own.theirs(audio)
        except Exception as e:
            print(f"[voice] couldn't make out what was added ({e.__class__.__name__}: {e}).")
            text, stops = "", False
        with self._lock:
            self._judging -= 1
            if late:
                self._late -= 1
                if stops and self.open and not self.dropped:
                    self.more = LEFT
            elif text and self._doing:
                self._next.append(said)  # it came too late for that
            elif text:
                self.more = joined(self.more, text) if self.more else text
                self._added.append(said)
            self._lock.notify_all()

    def _cut_in(self):
        """They talked over "one moment, sir": what BargeIn has is theirs, and it goes on from there."""
        b, speaker = self._own.barge, self._own.speaker
        if b is None or not b.triggered.is_set() or getattr(b, "shushed", False) or self._over or self._doing:
            return
        frames = b.take()
        deadline = time.monotonic() + 3
        while speaker.speaking.is_set() and time.monotonic() < deadline:
            time.sleep(0.02)
        speaker.resume()
        with self._lock:
            if self._said is None:
                self._over_him = True
                self._said, self._quiet, self._since = list(frames) or [np.zeros(FRAME, np.int16)], 0, self._own.clock()

    # ---------- he asks ----------
    def check(self):
        """Raises WentOn once there is more: no point in going on with this."""
        if self.dropped:
            raise WentOn(self.more)
        self._cut_in()
        with self._lock:
            if self.more and not self._doing and self._said is None and not self._judging:
                self.dropped = True
                raise WentOn(self.more)

    def settle(self):
        """Before the first thing is done or said: waits until nobody is talking. Then it is settled, or WentOn is raised."""
        if self.dropped:
            raise WentOn(self.more)
        self._cut_in()
        until, soon = time.monotonic() + (HOLDS if self._doing else PATIENCE), time.monotonic() + SHORTLY
        with self._lock:
            while not self._over and (self._said is not None or self._judging > (self._late if time.monotonic() > soon else 0)) and time.monotonic() < until and not self.loud:
                self._lock.wait(0.05)
            if self.more and not self._doing:
                self.dropped = True
            if self.dropped:
                raise WentOn(self.more)
            self._doing = True

    @property
    def open(self) -> bool:
        """Whether leave() would still end it."""
        return self.thinks and not (self._doing or self._over)

    def leave(self) -> bool:
        """The user wants no answer any more, by a click or by typing it. False if he has begun to do it, or to say it."""
        with self._lock:
            if not self.open:
                return False
            self.dropped, self.more = True, LEFT
            self._lock.notify_all()
            return True

    def doing(self):
        """It has been done already, as what needs no model is. What they say from here on is the next request."""
        with self._lock:
            if not self._doing and not self.dropped:
                self._doing = True
                self._next[:0], self._added = self._added, []
        self.settle()

    def end(self) -> np.ndarray | None:
        """The answer is over. Returns what was said meanwhile and is still to be dealt with, for the next recording to carry on from."""
        with self._lock:
            self._over = True
            left = [*self._next, *([np.concatenate(self._said)] if self._said is not None else [])]
            self._said, self._next = None, []
            if left:
                self._own.mic.flush()  # the same sound is waiting there, and his answer after it
            return np.concatenate(left).astype(np.float32) / 32768.0 if left and not self.dropped else None


class Alone:
    """The round of a request that nobody can add to, as one that was typed. It can still be left."""

    loud = thinks = False

    def __init__(self, source: str = "typed"):
        self.source, self.jobs = source, []
        self._lock, self._doing, self.dropped, self.more = threading.Lock(), False, False, ""

    @property
    def open(self) -> bool:
        return self.thinks and not self._doing

    def talking(self) -> bool:
        return False

    def leave(self) -> bool:
        with self._lock:
            if not self.open:
                return False
            self.dropped, self.more = True, LEFT
            return True

    def check(self):
        if self.dropped:
            raise WentOn(self.more)

    def settle(self):
        with self._lock:
            if not self.dropped:
                self._doing = True
        self.check()

    doing = settle


class GoingOn:
    """The microphone between a request and its answer. One of these for the voice loop, which begins a Round for each request."""

    def __init__(self, mic, speaker, judge, barge=None, noisy=lambda: False, clock=time.monotonic, theirs=lambda audio: True):
        """judge: given the audio, and whether it began over his own voice, what was said that counts, or "" (a noise, someone else, himself).
        theirs: given the audio of a "stop", whether it can be the user's voice.
        noisy: whether music is playing aloud, which sounds like someone talking."""
        self.mic, self.speaker, self.judge, self.barge, self.noisy, self.clock = mic, speaker, judge, barge, noisy, clock
        self.theirs = theirs
        self.paused = False  # someone else is listening just now (last_moment.py)
        self._now: Round | None = None
        mic.add_tap(self._tap)

    def begin(self) -> Round:
        self._now = Round(self)
        return self._now

    def _tap(self, frame: np.ndarray):
        if self._now is not None:
            self._now.heard(frame)

    def aside(self, listen):
        """`listen`, with this one deaf meanwhile."""
        def run(*a, **k):
            self.paused = True
            try:
                return listen(*a, **k)
            finally:
                self.paused = False
        return run
