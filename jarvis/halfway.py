"""Changing your mind in the middle of a request: "remind me at five, no wait, make it eight", "play Drake, I mean Fairuz".

What is recognised on this PC takes the words as they come, so it would set the reminder for five and call it "no wait make it
eight". A request like that is left to a model, which works out what was meant in the end. Taking an ordinary request for
one of these costs a second or two and nothing else, so when in doubt it counts.
"""
from __future__ import annotations

import re

_STOP = r"(?:wait|hang on|hold on|sorry|scratch that|scrap that|actually|not that)"
_TURN = re.compile("|".join((
    rf"\b(?:no|nah|nope|oh|uh|um|and|but)?,? ?{_STOP},? (?:no|nah|not|i mean|i meant|make (?:it|that)|let's|rather|instead|don't|do not|never ?mind|forget (?:it|that))\b",
    rf"\b(?:no|nah|nope),? {_STOP}\b",
    r"[,.;…-] ?(?:(?:ah|oh|er|uh|um|hmm),? )?(?:no|nah|nope|sorry|or rather|wait|hang on|hold on|scratch that|scrap that)[,.;…-] ?\w",  # set off by pauses: "in London, no, Paris"
    r"\b(?:or rather|on second thoughts?|scratch that|scrap that|(?<!the )(?<!that )(?<!this )(?<!my )(?<!your )(?<!last )(?<!a )(?<!one )correction)\b",
    r"(?<!what )(?<!know what )(?<!see what )(?<!that's what )(?<!not what )\bi mean(?:t)?\b(?! (?:it|that)\b)",
    r"[,.;…-] ?actually,? (?:no|nah|make|don't|do not|not|play|open|close|set|send|text|tell|put|just|never|forget|at|for|in|on|to|the|it's|it is|\d)",
    r"\b(?:no|nah|nope),? (?:make (?:it|that)|don't|do not|i meant?)\b",
    r"[,.;…-] ?(?:never ?mind|forget (?:it|that|about it)|leave it|don't bother|you know what)\b",
    r"\bwait,? (?:(?:at|for|to) )?(?:\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|half past|quarter)\b(?! (?:more )?(?:sec|min|hour|day|week))",  # "at five wait six"
    r"[,.;…-] ?cancel (?:it|that)\W*$",
    r"\bactually,? (?:never ?mind|forget (?:it|that)|don't bother|leave it)\b",
)), re.I)
_OPENING = re.compile(r"^\W*(?:(?:hey|ok|okay|oh|um+|uh+|no|nah|nope|yes|yeah|well|so|right|and|but|sorry|wait|hang on|hold on|actually|jarvis|i meant?|please|now|then|just|like|you know what)\b\W*)+", re.I)


# Only correct a single number before a shared unit. Leave restarts
# inside file names, messages, approvals and reminder content alone.
_AMOUNT = r"(?:\d{1,3}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|thirty)"
_REVISED = re.compile(rf"\b{_AMOUNT}, (?:no|sorry|i mean),? (?={_AMOUNT} (?:minutes?|seconds?|percent)\b)", re.I)


def corrected_measure(text: str) -> str | None:
    if "," not in text or len(text) > 300 or not (m := _REVISED.search(text)):
        return None
    from .conversation import shown
    from .hud.easy import SIZED
    from .making.speaker_notes import asked
    from .media_words import understand

    revised = text[:m.start()] + text[m.end():]
    if changed_mind(revised) or shown(text) != text or _REVISED.search(revised):
        return None
    if text[:m.start()].lower() == "remind me in ":
        if re.fullmatch(rf"{_AMOUNT} (?:minutes?|seconds?) to [\w' -]+[.!?]?", text[m.end():], re.I):
            return revised
    elif SIZED.fullmatch(revised.lower().rstrip(".!?")) or asked(revised):
        return revised
    elif "gif" in revised.lower() and (edit := understand(revised)) and '"gif"' in edit[0].text:
        return revised


def changed_mind(text: str) -> bool:
    """Whether something is asked for and then put differently, or taken back, in the same breath. "No, make it six", a correction
    of what was said before, isn't: that is one request."""
    said = text.replace("’", "'")
    said = said[len(m[0]):] if (m := _OPENING.match(said)) else said
    m = _TURN.search(said)
    return bool(m and len(re.findall(r"[\w']+", said[:m.start()])) >= 2)
