"""A request for practical help, and the much smaller vocabulary allowed with an open microphone."""
from __future__ import annotations

import re

from .actions.runner import plain
from .halfway import changed_mind
from .personality import normalize
from .walk_plan import TO, refusal

_ASK = re.compile(r"(?:(?:walk|talk|guide|take) me through (?:how to )?(?P<topic>.+?)|help me (?P<help>.+?) step by step)(?: step by step)?")
_HERE = re.compile(r"(?:(?:cook(?:ing)?|mak(?:e|ing)|bak(?:e|ing)|follow(?:ing)?|prepar(?:e|ing)) )?"
                   r"(?:it|(?:this|that|the open|the current)(?: recipe| dish| meal| page)?|the recipe on (?:this|the) (?:page|screen))")
_PRACTICAL = re.compile(r"(?:mak(?:e|ing)|bak(?:e|ing)|cook(?:ing)?|prepar(?:e|ing)|roast(?:ing)?|fry(?:ing)?|grill(?:ing)?|boil(?:ing)?|"
                        r"fix(?:ing)?|repair(?:ing)?|chang(?:e|ing)|replac(?:e|ing)|assembl(?:e|ing)|build(?:ing)?|fit(?:ting)?|install(?:ing)?|"
                        r"clean(?:ing)?|wash(?:ing)?|mend(?:ing)?|paint(?:ing)?|sew(?:ing)?|knit(?:ting)?|plant(?:ing)?|patch(?:ing)?|"
                        r"unclog(?:ging)?|hang(?:ing)?|adjust(?:ing)?|fold(?:ing)?|tying|tie|chop(?:ping)?|mount(?:ing)?)\b")
_PHYSICAL = re.compile(r"\b(?:recipes?|pancakes?|pasta|soups?|dough|omelettes?|bread|cakes?|cookies|bike|bicycle|tyres?|tires?|puncture|"
                       r"wheels?|chains?|taps?|faucets?|drains?|sinks?|toilets?|shelves|shelf|furniture|jack|engine|oil|wood|fence|hinges?|door)\b")
_OTHER = re.compile(r"\b(?:dark mode|settings?|wallpaper|windows|macos|apps?|websites?|browser|phone|pc|click|export|files?|folders?|password|"
                    r"email|spreadsheet|powerpoint|excel|word|software|drivers?|program|code|scripts?|python|equation|maths?|essay|quiz|homework|"
                    r"problem|question|example|algorithm|proof|theorem|integral|presentation|slides?|diagram|chart|playlist|account|shortcut|backup)\b")
RESUME = {"where were we", "where was i", "resume the walkthrough", "carry on with the walkthrough", "where were we in the recipe"}
END = {"stop", "i'm done", "i am done", "stop the walkthrough", "end the walkthrough"}
SIMPLE = {"back", "repeat", "next", "what's next", "what is next", "how long", "start the timer", "stop the timer", "pause", "carry on"}
_AMOUNT = re.compile(r"how much (?:of the |the )?([\w '-]{1,48})")
_COUNT = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split()
_SERVES = re.compile(rf"(?:make (?:that|it) )?for (\d{{1,3}}|{'|'.join(_COUNT)})(?: people| servings?| portions?)?")
_ADVICE = re.compile(r"(?:what (?:can|could|should) i (?:use|put) instead of [\w '-]{1,48}|(?:i've|i have|i) (?:burnt|burned|ruined|dropped|spilt|spilled|broken) (?:it|the [\w '-]{1,48}))")


def request(text: str) -> tuple[str, bool] | None:
    if changed_mind(text):
        return None
    m = _ASK.fullmatch(normalize(plain(text)))
    if not m:
        return None
    topic = m["topic"] or m["help"]
    if _HERE.fullmatch(topic):
        return topic, True
    if refusal(topic):
        return topic, False
    if _OTHER.search(topic) or len(topic) > 180:
        return None
    if _PHYSICAL.search(topic) or _PRACTICAL.match(topic):
        from .show_how import starts

        if _PHYSICAL.search(topic) or not starts(text):
            return topic, False


def ingredient(what: str, needed) -> list[int]:
    """An ambiguous 'butter' shouldn't pick peanut butter. Prefer the whole name."""
    names = [item["name"].lower().rstrip("s") for item in needed]
    asked = what.lower().rstrip("s")
    return [i for i, name in enumerate(names) if name == asked] or [
        i for i, name in enumerate(names) if re.search(rf"\b{re.escape(asked)}\b", name)]


def short(text, needed, waiting, paused) -> bool:
    """Only exact, complete utterances. No run-up, corrections, extra sentences, punctuation inside, or guesses."""
    t = re.sub(r"[!?.]$", "", text.strip().lower().replace("’", "'"))
    if t in ("stop", "i'm done", "i am done"):
        return True
    if paused:
        return t == "carry on"
    if not needed:
        return False
    if t == "ready":
        return waiting
    if t in SIMPLE:
        return not waiting or t in ("pause", "repeat", "how long")
    match = _AMOUNT.fullmatch(t)
    return bool(match and len(ingredient(match[1], needed)) == 1)


def change(t):
    if m := _SERVES.fullmatch(t):
        return "serves", int(m[1]) if m[1].isdigit() else _COUNT.index(m[1])
    if t.startswith("in ") and t[3:] in TO:
        return "units", TO[t[3:]]
    if m := _AMOUNT.fullmatch(t):
        return "amount", m[1]
    if _ADVICE.fullmatch(t):
        return "advice", t
    return "", ""
