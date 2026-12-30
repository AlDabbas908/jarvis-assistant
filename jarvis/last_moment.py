"""The few seconds after "yes, send it" in which a message or an email can still be stopped.

Nothing has left yet: the send itself only starts when `hold` says so. Meanwhile a strip over the other windows says who it
is going to (hud/floating.py; on the HUD itself where that can't be drawn), and "undo", "wait", "no", Esc or its button stops
it. What was written is kept, so "send it" sends it after all, and "no wait, make it six" changes it.

There is no wait where nobody could use it: for something asked from the phone, or with no screen and no microphone.
"""
from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass
from datetime import datetime

WAIT_FOR_DISPLAY = 1.5  # then give the full warning aloud instead
MOST_OVER = 9.0             # however long someone goes on talking, it isn't held up longer than this


@dataclass(frozen=True)
class Leaving:
    who: str = ""    # "Omar"; "" when that can't be told
    words: str = ""  # what it says, or an email's subject
    app: str = ""    # WhatsApp, or email; Toddle for work being handed in, and `who` is then what it is for

    @property
    def line(self) -> str:
        if self.app == "Toddle":
            return "Handing it in."
        return f"Sending it to {self.who}." if self.who else "Sending it."


# "Wait, ..." and "no, ..." stop it whatever comes next; "stop" and "cancel" only if it is this that they are about ("stop the music" isn't).
_THIS = r"(?:it|that|this|sending|submitting|uploading|handing (?:it |this |that )?in|(?:(?:the|my|that|this) )?(?:submission|upload|hand ?in)|(?:the|my|that|this) (?:message|e ?mail|whats ?app|text|reply|send))"
_FIRST = re.compile(r"(?:(?:oh|ah|uh+|um+|sorry|actually|well|yes|yeah|jarvis|hey|please|okay|ok) )*(?:no|nope|nah|wait|hold on|hold up|hang on|not yet|never ?mind|undo)\b")
_THAT = re.compile(rf"\b(?:(?:undo|un ?send|stop|cancel|abort|hold|scrap|forget|delete|discard|bin) {_THIS}|(?:take|pull|call) {_THIS} (?:back|off)|"
                   r"(?:don't|do not|didn't|did not|shouldn't|should not)(?: \w+){0,2} (?:send|sent|hand|submit)|(?:don't|do not) (?:do|want) (?:it|that|to))\b")
_ALONE = re.compile(r"(?:(?:stop|cancel|abort|don't|undo|unsend|un send|jarvis|please|now|sir|sorry|oh|just|quick|quickly) ?)+")
_WRONG = re.compile(r"\b(?:wrong|not the right|isn't the right|not that|not this)\b", re.I)  # "that's the wrong file", of work being handed in
_STOPS = re.compile(r"\b(?:stop|cancel|abort|don't|undo|unsend|un send)\b")


def takes_back(text: str) -> bool:
    """Whether this stops something that is about to go. Not sending is the safe way to be wrong, so this is generous."""
    from .what_heard import misheard

    if misheard(text):  # "that's not what I said"
        return True
    t = re.sub(r"[^a-z' ]+", " ", text.lower().replace("’", "'"))
    t = re.sub(r"\s+", " ", t).strip()
    return bool(_FIRST.match(t) or _THAT.search(t) or (_ALONE.fullmatch(t) and _STOPS.search(t)))


class LastMoment:
    def __init__(self, seconds: float = 0.0):
        self.seconds = seconds
        self.bus = None        # the HUD's, for showing it. None: there is no HUD
        self.strip = None      # a Floating (hud/floating.py), which shows it over other windows
        self.say = None        # says a line aloud; None while nobody here would hear it
        self.listen = None     # the voice loop's: listens for `left()` seconds and tells `heard` what was said
        self.source = ""       # where what is being dealt with came from: voice, typed...
        self._lock = threading.Lock()
        self._over: threading.Event | None = None
        self._undone = False
        self._leaving = Leaving()  # what is going now

    def get_ready(self):
        """He has just asked "Shall I send it?": what is needed should be up by the time of the answer."""
        if self.seconds > 0 and self.strip:
            self.strip.get_ready()

    def _ways(self) -> bool:
        """Whether there is any way for the user to stop it."""
        if self.source == "voice":
            return bool(self.listen or self.bus)
        return self.source in ("typed", "quick") and bool(self.bus)

    def hold(self, leaving: Leaving) -> bool:
        """Wait, and whether to send. False: it was stopped, and nothing may go."""
        if self.seconds <= 0 or not self._ways():
            return True
        from .off_record import private

        if private():
            leaving = Leaving(app=leaving.app)  # keep the stop window without replaying the message
        drawn = threading.Event()
        pages = self.bus and self.bus.pages
        if not pages:
            drawn.set()
        with self._lock:
            if self._over is not None:
                return False
            self._drawn = drawn
            self._over, self._undone, self._leaving = threading.Event(), False, leaving
        over = self._over
        try:
            if self.bus:
                notice = self.bus.expect_warning(drawn) if pages else None
                there = self.strip and self.strip.leaving(leaving, self.seconds, notice)
                if there and pages:
                    there = drawn.wait(.35)  # a pipe write alone says nothing about the strip
                self.bus.publish("leaving", on=True, who=leaving.who, words=leaving.words, app=leaving.app, seconds=self.seconds, page=not there)
            visible = not pages or drawn.wait(WAIT_FOR_DISPLAY)
            if not over.is_set():
                spoken = False
                if self.say:
                    line = leaving.line
                    if not visible:
                        line += f" You have {self.seconds:g} seconds to say undo."
                    spoken = self.say(line) is not False
                if not drawn.is_set():
                    # With the microphone open they can still say "undo", and they said yes a moment ago.
                    if spoken or self.source == "voice" and self.listen:
                        self.bus.shown(notice)  # stop offering it to late pages
                        drawn.set()
                    else:
                        self.undo()
            until = time.monotonic() + self.seconds
            left = lambda: until - time.monotonic()
            if self.source == "voice" and self.listen and not over.is_set():
                self.listen(left, until + MOST_OVER, self)
            over.wait(max(0.0, left()))
        finally:
            with self._lock:
                self._over, undone = None, self._undone  # from here on it can't be stopped, and nobody is told it was
            if self.bus:
                if self.strip:
                    self.strip.left()
                self.bus.publish("leaving", on=False, undone=undone)
        return not undone

    @property
    def on(self) -> bool:
        return self._over is not None

    def over(self) -> bool:
        """Whether the wait has been settled, or there is none."""
        with self._lock:
            return self._over is None or self._over.is_set()

    def undo(self) -> bool:
        """Stop it. False if there was nothing to stop, or it has already gone."""
        with self._lock:
            if self._over is None or (self._over.is_set() and not self._undone):
                return False
            self._undone = True
            self._over.set()
            self._drawn.set()
            return True

    def go(self) -> bool:
        """ "Yes, send it", again: no need to wait any longer."""
        with self._lock:
            if self.source == "quick" or self._over is None or self._undone or not self._drawn.is_set():
                return False
            self._over.set()
            self._drawn.set()
            return True

    def heard(self, text: str) -> str:
        """Something said or typed meanwhile. "undo" or "go" if that settled it, "change" if it stopped it and has to be done as
        well ("no, make it six"), and "" if it is about something else."""
        from .actions.runner import confirm_reply, revises, says_hand_in, says_send
        from .actions.yes_no import HANDING_IN
        from .later import sending_at

        if not self.on:
            return ""
        handing = self._leaving.app == "Toddle"
        answer = confirm_reply(text, sending=True, asked=HANDING_IN if handing else "")
        if handing and answer != "yes" and _WRONG.search(text.replace("’", "'")) and self.undo():
            return "undo"
        # "Actually, send it at six" and "send it to Sarah" are about this one too, and are done once it has been stopped.
        changes = revises(text) or sending_at(text, datetime.now()) or answer == "change" and re.search(r"\b(?:send|hand|submit|upload)\b" if handing else r"\bsend\b", text, re.I) and not (handing and _THAT.search(text.lower()))
        if changes or answer == "no" or takes_back(text):
            if not self.undo():
                return ""
            return "change" if changes else "undo"
        # The microphone is open to everyone during Undo. A bare yes needn't be for us.
        explicit = says_hand_in if handing else says_send
        return "go" if answer == "yes" and explicit(text) and self.go() else ""


def make_last_moment(cfg) -> LastMoment:
    try:
        seconds = float((cfg.raw.get("messages") or {}).get("undo_seconds", 5) or 0)
    except (TypeError, ValueError):
        seconds = 5.0
    return LastMoment(max(0.0, min(seconds, 30.0)))
