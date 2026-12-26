"""\"Take yourself apart\": he opens up into a hologram of his own insides, and each part lights up as it works.

Here is what is said about it, and what each part of him really does. Whether he is open is on the display (hud/stage.py, `opened`),
and what lights up is worked out on the page from what he tells it anyway (hud/static/insides.js)."""

from __future__ import annotations

import re

from .personality import normalize
from .solids import Tour

# In the order a request goes through them: what it answers to, and what it does. The same names and order as in insides.js.
PARTS: dict[str, tuple[str, str]] = {
    "ears": (r"ears?|hearing|microphone", "My ears. They wait for my name, and turn blue while I'm listening."),
    "words": (r"words?|speech recognition", "This is where sound becomes writing. It happens on this computer."),
    "judgement": (r"judge?ment|router|decisions?", "My judgement. It decides who should answer: me, if I know it already, or the right model for the job."),
    "memory": (r"memor(?:y|ies)|notes", "My memory. It holds what you've told me and what's in your notes, and it lights up when I use either."),
    "mind": (r"mind|brains?|core|thinking|thoughts", "My mind, where the hard thinking is done. It's ChatGPT and Claude, so it's the part of me that isn't on this computer."),
    "eyes": (r"eyes?|vision|sight", "My eyes. They stay shut until you ask me to look at your screen."),
    "hands": (r"hands?|fingers|gears?", "My hands. They open your apps, set your reminders and press the buttons. You'll see them turn when there's something to do."),
    "voice": (r"voice|mouth|speaker|cone", "And my voice. It moves with every word, like this."),
}
# Opened, open already, back together, and never apart.
LINES = {"jarvis": ("Mind the small pieces.", "I'm in pieces already.", "All back in place.", "I'm in one piece."),
         "friday": ("Okay, here's everything!", "I'm already open!", "And I'm whole again!", "I'm all in one piece!"),
         "ultron": ("Look closely. You won't follow it.", "You're looking at it.", "Whole again. Better than before.", "There is nothing to repair."),
         "edith": ("Here. Every part, labelled.", "I'm open already.", "Closed up. Nothing left over.", "I'm in one piece.")}
INTRO = "This is all of me. Whatever you ask goes from left to right."
NOT_MINE = "I'm one piece of light, with no parts to show. Jarvis, Friday, Ultron and Edith can take themselves apart."  # the user's own character
LAST = "Now ask me something, and watch it go through."

_SELF = r"(?:yourself|you)"
_IN = r"(?:insides?|innards|internals|inner workings|(?:inner|working|moving) parts|components|anatomy)"
_ASK = r"(?:(?:i want to|let me|can i|i'd like to) see (?:you )?|show me (?:you )?)?"
OPENS = re.compile(rf"{_ASK}(?:tak(?:e|ing) yourself apart|(?:open|split|pull|break|explode|disassemble|dismantle|expand|unfold) yourself(?: up| open| apart| out)?|open up yourself|"
                   rf"(?:show me |let me see |can i see |i want to see )(?:your {_IN}|what(?:'s| is) inside(?: of)? you|inside(?: of)? you|what you(?:'re| are) made of|what you look like (?:on the )?inside)|"
                   rf"what(?:'s| is) inside(?: of)? you|what do your insides look like|what do you look like (?:on the )?inside|look inside yourself)")
SHOWS = re.compile(r"(?:take yourself apart and )?(?:(?:show me|let me see) (?:how you work|how you think|what goes on inside you|what happens (?:inside you )?when i (?:talk to|ask) you(?: something| a question)?)|"
                   r"(?:give me a tour of|walk me through|explain) (?:yourself|your (?:insides?|parts|innards))|take me (?:through|round|around) your (?:insides?|parts))")
CLOSES = re.compile(r"(?:put|pull|get|piece|assemble|reassemble|fix) yourself (?:back )?(?:together|in one piece)(?: again)?|reassemble(?: yourself)?|(?:put|close) yourself (?:back|up)(?: again| up)?|"
                    r"hide your (?:insides?|parts|innards)")
_THEN = re.compile(r"close up|(?:put|pull) (?:it|everything|the parts|all of it) (?:all )?back(?: together)?(?: again)?|(?:go|change|turn) back(?: to normal| to how you were)?|back to normal|be whole again")  # only while he is open
_TOUR = re.compile(r"(?:explain|tell me about|what are|what do) (?:it|them|all (?:of )?(?:them|these|the parts)|the parts|your parts|these parts|they)(?: all)?(?: do)?|how do(?:es it| you) (?:all )?work|"
                   r"what am i (?:looking at|seeing)|(?:explain|go through|name) (?:every|each|all the) parts?")
_WHICH = "|".join(f"(?P<{key}>{names})" for key, (names, _) in PARTS.items())
_PART = re.compile(rf"(?:and |so )?(?:(?:show me|light up|tell me about|explain|point (?:to|at)|where(?:'s| is| are)|what(?:'s| is| are)|what about) |(?:what|how) do(?:es)? )?(?:your |the )(?:{_WHICH})(?: part)?(?: (?:do|for|work|doing))?")


def part_named(text: str) -> str:
    m = _PART.fullmatch(text)
    return next((k for k, v in m.groupdict().items() if v), "") if m else ""


class _Place:
    """The display, as the tour of a model in 3D lights its parts (solids.Tour)."""

    def __init__(self, stage):
        self.stage = stage

    def change_card(self, key: str, seconds: float, part: str = "", apart: bool = True):
        self.stage.light_part(part)


def tour(stage, *steps: tuple[str, str]) -> Tour:
    return Tour("insides", list(steps), place=_Place(stage))


def handle(stage, text: str) -> tuple[str, Tour | None] | None:
    """What to say to `text`, and that as a tour if parts light up as he says it. None: it is about something else."""
    if stage.presenting:
        return None
    t = re.sub(r"(?: (?:please|now|for me|for us|jarvis|friday|ultron|edith|sir))+$", "", normalize(text))
    if not t or len(t.split()) > 14:
        return None
    card = stage.card if "card" in stage.open else None
    mine = stage.opened and (card or {}).get("kind") not in ("model", "globe", "design")  # with one of those up, "put it back together" is about that
    if CLOSES.fullmatch(t) or mine and _THEN.fullmatch(t):
        return stage.open_up(False), None
    if getattr(stage.bus, "character", "") == "own":
        return (NOT_MINE, None) if OPENS.fullmatch(t) or SHOWS.fullmatch(t) else None
    if SHOWS.fullmatch(t) or mine and _TOUR.fullmatch(t):
        stage.open_up(True)
        told = tour(stage, (INTRO, ""), *((says, key) for key, (_, says) in PARTS.items()), (LAST, ""))
        return told.text, told
    if OPENS.fullmatch(t):
        return stage.open_up(True), None
    if mine and (key := part_named(t)):
        told = tour(stage, (PARTS[key][1].removeprefix("And ").capitalize() if key == "voice" else PARTS[key][1], key))
        return told.text, told
    return None
