"""Easier to see and use: captions of what he says, larger text, stronger contrast and less movement on his screen.

For people with no microphone, in a quiet room, or who can't hear him or use a mouse. Nothing changes until it is asked for, or
until the computer itself is set to less movement or more contrast. The page does the work (static/easy.js); here are the
choices, kept in settings.yaml under `hud: easy:`, and the ways of asking for them.
"""
from __future__ import annotations

import re
import threading

from ..request_words import after_preface
from ..config import save_settings

CHOICES = {"captions": (False, True), "text_size": (100, 125, 150, 200), "contrast": ("auto", "normal", "more"),
           "movement": ("auto", "less", "full")}  # the first of each is how he comes. auto: as the computer is set
SIZES = CHOICES["text_size"]

_ON = r"(?: on (?:your|the|my) (?:screen|display|hud|window))"
_WORDS = r"(?:text|words|letters|writing|font)(?: size)?"
_YOURS = rf"(?:(?:all )?(?:of )?your {_WORDS}{_ON}?|(?:all )?(?:of )?(?:the )?{_WORDS}{_ON})"  # "the text" alone may be in any window
_MUCH = r"(?:(?:a (?:bit|little|lot)|much|even|still) )?"
_BIG, _SMALL = r"(?:bigger|larger|easier to read)", r"smaller"


def _sized(how: str, verb: str) -> str:
    return rf"(?:(?:make|have|show|get) )?{_YOURS} {_MUCH}{how}{_ON}?|make (?:the )?{_WORDS} {_MUCH}{how}{_ON}|(?:(?:make|show|give|get)(?: me)? |i (?:want|need) )?{_MUCH}{how} (?:text|words|letters|font){_ON}?|{verb} {_YOURS}"


BIGGER = re.compile(rf"{_sized(_BIG, '(?:increase|enlarge)')}|(?:i can't|i cannot|it's hard to) read {_YOURS}|{_YOURS} (?:is|are) too small")
SMALLER = re.compile(rf"{_sized(_SMALL, '(?:decrease|reduce|shrink)')}|{_YOURS} (?:is|are) too (?:big|large)")
USUAL = re.compile(rf"(?:normal|usual|default) (?:text|font)(?: size)?{_ON}?|(?:(?:make|put|set|turn|change) )?{_YOURS} (?:back )?(?:to )?(?:its |the )?(?:normal|usual|default)(?: size)?(?: again)?")
SIZED = re.compile(rf"(?:(?:make|set|put|change|turn) )?(?:{_YOURS}|text size)(?: (?:to|at))? (\d{{3}})(?: per ?cent)?")
CAPTIONS = re.compile(r"(?:(?:turn|switch) (?:your |the )?captions (?P<a>on|off)|(?:turn|switch) (?P<b>on|off) (?:your |the )?captions|(?:your )?captions (?P<c>on|off)|"
                      rf"(?P<on>show(?: me)?|start|use|give me|i (?:want|need)|bring back|put) (?:your |the )?(?:captions|subtitles for (?:your voice|what you say)){_ON}?|(?P<off>hide|stop|remove|no more|get rid of) (?:your |the )?captions|"
                      r"(?P<say>caption (?:yourself|what you say|your voice)|write (?:down )?what you say(?: on (?:your|the) (?:screen|display))?))")
CONTRAST = re.compile(rf"(?:(?P<more>(?:turn|switch) on (?:your )?(?:high|more|stronger) contrast|(?:(?:use|show|give me|i (?:want|need)) )?(?:high|higher|more|stronger) contrast(?: on)?)|(?P<less>(?:turn|switch) off (?:your )?(?:high|more|stronger) contrast|"
                      rf"(?:high|more|stronger) contrast off|(?:(?:use|back to|go back to) )?(?:the )?(?:normal|usual|less|lower) contrast)){_ON}?")
_MOTION = r"(?:movement|motion|animations?)"
STILLER = re.compile(rf"move (?:about |around )?less|(?:please )?(?:stop|don't) (?:moving|move) (?:about |around )?(?:so|as|that|too) much|less {_MOTION}{_ON}?|(?:reduce|cut down on) (?:your |the )?{_MOTION}{_ON}?|"
                     rf"(?:turn|switch) off your {_MOTION}|(?:turn|switch) your {_MOTION} off|you(?:'re| are) moving too much")
LIVELIER = re.compile(rf"move (?:normally|as (?:usual|normal|before))(?: again)?|(?:normal|usual|full) {_MOTION}{_ON}?|(?:turn|switch) (?:back )?on your {_MOTION}|(?:turn|switch) your {_MOTION} (?:back )?on(?: again)?")
KEYS = re.compile(r"(?:(?:show|tell|give) me|what are|list|open|show) your (?:keyboard )?(?:shortcuts|keys)(?: list)?|how (?:do|can) i use you (?:without (?:a |the |my )?(?:mouse|microphone|mic)|(?:with|by|from) (?:just |only )?(?:the |my |a )?(?:keyboard|typing))")


def checked(given) -> dict:
    """Every choice: as it was given where that is one of those there are, else how he comes."""
    given = given if isinstance(given, dict) else {}
    return {k: given[k] if k in given and any(given[k] is v or given[k] == v and type(given[k]) is type(v) for v in all_) else all_[0]
            for k, all_ in CHOICES.items()}


class Easy:
    def __init__(self, bus, given=None):
        self.bus, self._now = bus, checked(given)
        self._lock = threading.Lock()

    def now(self) -> dict:
        return dict(self._now)

    def set(self, **more) -> bool:
        """Change some of them, on every page that is open and from now on. False: it works, but couldn't be kept.
        Raises ValueError for one there isn't."""
        with self._lock:
            new = checked({**self._now, **more})
            if not more or any(k not in new or new[k] != v or type(new[k]) is not type(v) for k, v in more.items()):
                raise ValueError(f"no such choice: {more}")
            self._now = new
            self.bus.publish("easy", **new)
            try:
                save_settings({"hud": {"easy": more}})
            except (OSError, ValueError) as e:
                print(f"[hud] couldn't keep that in settings.yaml ({e.__class__.__name__}: {e}).")
                return False
        return True

    def _done(self, said: str, **more) -> str:
        return said if self.set(**more) else f"{said} I couldn't save that, so it lasts until I restart."

    def size(self, step: int) -> str:
        at = SIZES.index(self._now["text_size"]) + step
        if not 0 <= at < len(SIZES):
            return "That's as big as my text goes." if step > 0 else "That's my usual size, the smallest I have."
        return self._done("Bigger." if step > 0 else "Smaller.", text_size=SIZES[at])

    def command(self, t: str) -> str | None:
        """What to say, if `t` (normalize()d) is about one of these. None if it isn't."""
        t = re.sub(r"(?: (?:please|now|for me|jarvis|again))+$", "", re.sub(r"^(?:(?:please|can you|could you|would you) )+", "", t))
        t = after_preface(t)
        t = re.sub(rf"^({_YOURS}) make (?:it|them) ", r"\1 ", t)
        if m := SIZED.fullmatch(t):
            size = min(SIZES, key=lambda s: abs(s - int(m[1])))
            return self._done(f"My text is at {size} percent.", text_size=size)
        if BIGGER.fullmatch(t):
            return self.size(1)
        if SMALLER.fullmatch(t):
            return self.size(-1)
        if USUAL.fullmatch(t):
            return self._done("Back to my usual size.", text_size=100)
        if m := CAPTIONS.fullmatch(t):
            on = (m["a"] or m["b"] or m["c"]) == "on" or bool(m["on"] or m["say"])
            return self._done("Captions are on. What I say is written along the bottom of my screen." if on else "Captions are off.", captions=on)
        if m := CONTRAST.fullmatch(t):
            return self._done("My screen has stronger contrast now." if m["more"] else "Back to my usual contrast.", contrast="more" if m["more"] else "normal")
        if STILLER.fullmatch(t):
            return self._done("I'll keep still, as far as I can.", movement="less")
        if LIVELIER.fullmatch(t):
            return self._done("Moving as usual.", movement="full")
        if KEYS.fullmatch(t):
            self.bus.publish("easy", **self._now, keys=True)
            return "Just start typing to ask me something. The other keys are on my screen."
        return None

    def act(self, verb: str, arg: str) -> str | None:
        """For the model's `display` action: "text bigger", "captions on", "contrast more", "movement less"."""
        words = {"text": {"bigger": "bigger text", "smaller": "smaller text", "normal": "normal text size"}, "captions": {"on": "captions on", "off": "captions off"},
                 "contrast": {"more": "more contrast", "normal": "normal contrast"}, "movement": {"less": "less movement", "normal": "normal movement"}}
        said = words.get(verb, {}).get(arg)
        return self.command(said) if said else None
