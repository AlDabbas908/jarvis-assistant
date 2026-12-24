"""What is said to turn something in 3D on his display: the models (solids.py) and the globe (globe.py)."""
from __future__ import annotations

import re

from .personality import normalize

_POLITE = re.compile(r"^(?:(?:please|can you|could you|now|ok|okay|and|just|then) )+|(?: (?:please|now|jarvis|for me))+$")
_BIT = r"(?: (?:a (?:bit|little)(?: (?:more|bit))?|some more|more|further|again|slightly))*"
_TURN = r"(?:turn|rotate|spin|move|tilt|swing|roll|tip)"
_WAYS = {"left": "left", "right": "right", "round": "back", "around": "back", "upwards": "up", "downwards": "down", "upside down": "bottom", "clockwise": "left", "anticlockwise": "right", "counterclockwise": "right"}
_SIDES = {"front": "front", "back": "back", "rear": "back", "behind": "back", "top": "top", "above": "top", "bottom": "bottom", "below": "bottom", "underneath": "bottom", "under": "bottom",
          "side": "side", "left": "from left", "left side": "from left", "right": "from right", "right side": "from right", "other side": "back"}
_SIDE = "|".join(sorted(_SIDES, key=len, reverse=True))


def plain(text: str) -> str:
    return _POLITE.sub("", normalize(text))


def turned(t: str, it: str) -> tuple[str, bool]:
    """(what the page is to do, whether it could be about something else). ("", False) if `t` isn't about turning.
    it: a pattern for how the thing that is up may be called, "it" included."""
    if m := re.fullmatch(rf"{_TURN} {it}{_BIT}(?: (?:to the|to your|over to the))? ?(?P<w>{'|'.join(_WAYS)}){_BIT}", t):
        return _WAYS[m["w"]], False
    if m := re.fullmatch(rf"(?:turn|rotate|spin|go|move) (?P<w>left|right|round|around){_BIT}", t):
        return _WAYS[m["w"]], True
    if m := re.fullmatch(rf"(?:tilt|tip|swing|roll) {it} (?P<w>up|down|forwards?|back(?:wards?)?){_BIT}", t):  # not "turn it up", which is the volume
        return {"up": "up", "back": "up", "backward": "up", "backwards": "up"}.get(m["w"], "down"), False
    if m := re.fullmatch(rf"(?:(?:show(?: me)?|look at|see|let me see|view|give me|i want to see) (?:{it} )?|turn {it} (?:to )?)?(?:(?:at |from )?the |from )(?P<s>{_SIDE})(?: view)?(?: of {it})?", t):
        return _SIDES[m["s"]], not re.search(it, t)
    if re.fullmatch(rf"(?:(?:keep|start) (?:it |on )?(?:turning|spinning|rotating)(?: {it})?|{_TURN} {it}|(?:let|make) {it} (?:turn|spin|rotate)|(?:set {it} )?spinning)", t):
        return "spin", False
    if re.fullmatch(rf"(?:(?:stop|quit) (?:it )?(?:turning|spinning|rotating|moving)(?: {it})?|hold (?:{it} )?still|keep {it} still|(?:stop|freeze|hold) {it}(?: there| from (?:turning|spinning))?|hold it there)", t):
        return "stop", False
    if re.fullmatch(rf"(?:make {it} |a bit |a little )?(?:bigger|larger)|zoom in(?: on {it})?{_BIT}|(?:get |go |come )?(?:closer|nearer)|enlarge {it}|bring {it} (?:closer|nearer)", t):
        return "bigger", it not in t and "zoom" not in t
    if re.fullmatch(rf"(?:make {it} |a bit |a little )?smaller|zoom (?:back )?out{_BIT}|(?:move |go )?further away|shrink {it}", t):
        return "smaller", "zoom" not in t
    return "", False


def away(t: str, it: str) -> tuple[bool, bool]:
    """(whether it is to go, whether that could be about something else)."""
    m = re.fullmatch(rf"(?:close|hide|clear|dismiss|remove|put away|take away|get rid of|lose|stop showing(?: me)?) (?P<it>{it})(?: away)?|(?:put|take) (?P<it2>{it}) (?:away|down)|(?:that's|that is) enough of (?P<it3>{it})", t)
    return bool(m), bool(m) and (m["it"] or m["it2"] or m["it3"]) in ("it", "that", "this")
