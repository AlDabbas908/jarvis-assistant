"""Interpreting between two people in the room (between.py), with this computer's microphone and speaker.

The voice loop hands over to run() for as long as it lasts. Whoever speaks is listened to, without "Hey Jarvis" and whoever it is: the
check for the user's own voice (my_voice.py) isn't asked. What is said while he translates or talks isn't lost:
- While he translates, someone may go on, or answer. That is translated too, and then he says it all, in order.
- Talked over, he stops. If it was the one he is speaking for, going on, what he hadn't said yet comes before the rest. If it was the
  other one, they have understood. If it was only a noise, or his own voice coming back, he says the line again.
"""
from __future__ import annotations

import time

from .between import Between, Side, Spoken

LISTEN = 1.5     # seconds listened to at a time, to see in between whether it is over
MOST = 4         # so many things waiting to be said, and he says them, even if they are still talking
WHILE_WAITING = 10.0  # the longest he listens on for while something waits to be said
FALSE_ALARMS = 2


class Room:
    def __init__(self, between: Between, mic, speaker, bus, barge=None, *, ends=None, silence=1.2, longest=20.0, turn=None, leave=lambda: False,
                 say=None, trim=lambda text, said: text):
        """turn: gives what he holds while he speaks, so that nobody else does. leave: whether he was sent away, or is closing. say(text): something
        in his own words, to the user. trim(text, said): `text` without the end of what he was saying himself."""
        self.b, self.mic, self.speaker, self.bus, self.barge = between, mic, speaker, bus, barge
        self.ends, self.silence, self.longest, self.turn, self.leave, self.say, self.trim = ends, silence, longest, turn, leave, say, trim
        self.waiting: list = []                 # translated, and still to be said
        self.unsaid: list[Spoken] = []          # what he was cut off in
        self.speaks_for: Side | None = None     # and whose words that were
        self.rounds = 0                         # how often he has listened on since something is waiting to be said
        self.false_alarms = 0
        self.kept = False                       # nothing was said since the last recording, so the next goes straight on from it

    def run(self):
        self.bus.enough.clear()
        self.talk(self.b.hello())
        while self.b.here():
            if self.leave():
                self.say(self.b.stop("sent away"))
                return
            if not self.b.still_here():
                self.say(self.b.stop("quiet"))
                return
            if self.waiting and (len(self.waiting) >= MOST or self.rounds >= MOST or not self._more()):
                self._pass_on()
            elif self.bus.muted["mic"]:
                self.kept = False
                time.sleep(0.2)
            elif self.listen():
                return

    def _more(self) -> bool:
        cut_in = self.barge is not None and self.barge.triggered.is_set()
        return cut_in or getattr(self.mic, "said_meanwhile", lambda: False)()

    def _pass_on(self):
        turns, self.waiting, self.rounds = self.waiting, [], 0
        lines = self.b.lines(turns)
        for t in turns:
            t.before = []
        self.b.again = [t for t in turns if t.text] or self.b.again
        self.speaks_for = turns[-1].side
        self.talk(lines)

    # ---------- listening ----------
    def listen(self) -> bool:
        """One recording. True once he has been told to stop."""
        from .voice_in import record_utterance

        prefix, cut_in, over_him, barge = None, False, False, self.barge
        if barge and barge.triggered.is_set():
            prefix, cut_in = barge.take(), True
            self._quiet()
            self.speaker.resume()
            if getattr(barge, "shushed", False):  # "shhh": that was all of it
                barge.shushed, self.unsaid = False, []
                return False
        elif not self.kept and hasattr(barge, "began"):
            began = barge.began()  # before he had finished, though not loudly enough to stop him
            prefix = began is not None and self.mic.since(began) or None
            over_him = prefix is not None
        if self.bus.state != "listening" or not self.kept:
            self.bus.publish("state", state="listening", interpreting=True)
            self.bus.publish("mic", mode="open", why="interpreting")
        self.rounds += bool(self.waiting)
        audio = record_utterance(self.mic, self.silence, WHILE_WAITING if self.waiting else self.longest, start_timeout=LISTEN, prefix=prefix, keep=self.kept and prefix is None,
                                 hold=lambda: getattr(self.bus, "voice", False) and not self.bus.muted["voice"],
                                 stop=lambda: self.leave() or not self.b.here(), ends=self.ends, cut_off=self.bus.enough.is_set)
        self.kept = True
        if self.bus.enough.is_set():  # he was clicked while he listened
            self.bus.enough.clear()
            self.say(self.b.stop("click"))
            return True
        if audio is None or not self.b.here():
            return False
        self.bus.publish("state", state="transcribing")
        try:
            turns = self.b.hear(audio)
        except Exception as e:
            print(f"[interpreting] couldn't make that out ({e.__class__.__name__}: {e}).")
            self.b.log(do="not heard", error=e.__class__.__name__)
            return False
        if cut_in or over_him:
            turns = self._not_him(turns)
        return self.deal(turns, cut_in)

    def _not_him(self, turns: list) -> list:
        """Without what the microphone heard of his own voice."""
        from .voice_in import is_echo

        said = list(getattr(self.speaker, "recent", ()))
        for t in turns:
            t.said = "" if is_echo(t.said, said) else self.trim(t.said, said)
        return [t for t in turns if t.said]

    def deal(self, turns: list, cut_in: bool = False) -> bool:
        unsaid, self.unsaid = self.unsaid, []
        if not turns:
            if cut_in and unsaid and self.false_alarms < FALSE_ALARMS:
                self.false_alarms += 1
                self.barge.false_alarm()
                self.talk(unsaid)
            return False
        self.false_alarms = 0
        for_him = next((t for t in turns if t.told), None)
        if for_him and for_him.told == "stop":
            self.say(self.b.stop())
            return True
        self.bus.publish("state", state="thinking")
        self.b.translate(turns)
        if for_him:
            self.speaks_for = None
            self.talk(self.b.answer(for_him.told))
        elif unsaid and turns[0].side is self.speaks_for:
            turns[0].before = unsaid
        self.waiting += [t for t in turns if not t.told and (t.text or t.failed)]
        return False

    # ---------- talking ----------
    def talk(self, lines: list[Spoken]):
        """Say it, in the voice of each. What he is cut off in is kept in `unsaid`."""
        if not lines:
            return
        at = [0]
        starts = iter(range(len(lines)))

        def began(_sentence):
            at[0] = next(starts, len(lines) - 1)
        with self.turn():
            if not self.b.here() or self.leave():
                return
            self.speaker.say(list(lines), began, self.b.pace)
        cut = bool(getattr(self.speaker, "last_interrupted", False))
        self.unsaid = lines[at[0]:] if cut else []
        self.kept = False

    def _quiet(self, wait: float = 3.0):
        end = time.time() + wait
        while self.speaker.speaking.is_set() and time.time() < end:
            time.sleep(0.02)
