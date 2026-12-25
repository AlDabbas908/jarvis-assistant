"""Keep the open microphone separate from normal requests. Unrecognised room talk never even reaches name correction."""
from __future__ import annotations

import re
import threading

from . import welcome_back
from .shush import only_a_shush
from .voice_in import is_echo


def attach(brain, bus, announce, shutdown):
    walk = brain.walk
    if not walk:
        return
    call = False

    def blocked():
        return bool(call or bus.muted["mic"] or bus.muted["voice"] or (brain.gaming and brain.gaming.playing) or
                    (brain.lessons and brain.lessons.on) or brain._mid_something() or brain.at_chess() or
                    (brain.aloud and brain.aloud.on) or (brain.showing and brain.showing.on) or
                    getattr(getattr(brain.stage, "lock", None), "up", False) or getattr(brain.show_off, "covered", False))

    def watch():
        nonlocal call
        while not shutdown.is_set():
            if not call and not walk.listening.wait(1):
                continue
            try:
                call = welcome_back.on_call()  # asking the OS can be slow
            except Exception:
                call = True  # don't keep an unattended microphone open
            walk.check()
            shutdown.wait(.5)

    walk.blocked = blocked
    walk.tell = lambda text, check: announce(text, why="walkthrough", sound=False, here=True, check=check)
    threading.Thread(target=watch, name="walkthrough interruptions", daemon=True).start()


class Ear:
    def __init__(self, brain):
        self.brain, self.walk = brain, brain.walk
        self.first = None  # only for this walkthrough, never put on disk
        self.walk.needs_name = lambda: self.first is None and not (brain.my_voice and brain.my_voice.checking)

    def heard(self, text, audio, told_apart, over=False, recent=()):
        """Only a name at the start lets anything reach the ordinary voice loop."""
        if not text or not self.walk.on or self.walk.blocked():
            return ""
        cast = self.brain.cast
        name = cast.who if cast.on else cast.name
        if re.match(rf"^(?:hey[, ]+)?{re.escape(name)}(?:[, .!?]+|$)", text.strip(), re.I):
            return "named"
        if not self.walk.accepts(text) or not told_apart or only_a_shush(audio, 300):
            return ""
        if over and (is_echo(text, recent) or any(re.search(rf"\b{re.escape(text.strip(' .!?'))}\b", s, re.I) for s in recent)):
            return ""
        whose = self.brain.my_voice
        if whose and whose.same_speaker(told_apart(), self.first):
            return "step"
        return ""
