"""What people say before a request, and mean nothing by: "Yo, ...", "All right, ...", "Hang on, can you ...".

Each feature looks for its own words, and each used to look past some of these and not others. So "mute my mic" was
done at once, while "All right, mute my mic" (the same word as "Alright", as speech recognition happens to write it)
went to a model that didn't know how. Now they are taken off once, before anything looks at a request.
The same goes for a request said twice in one breath: "Stop my music. Stop my music."
"""
from __future__ import annotations

import re

_END = r"(?:\s*[,.!?;:\u2026\u2014-]+\s*|\s+)"     # what is after it: a pause, or nothing
_PAUSE = r"\s*[,.!?;:\u2026\u2014-]+\s*"           # only a pause: without one these are part of the request ("right click", "look up")
_A_BIT = r"(?: a| one)?(?: (?:sec|second|minute|moment))?"
_THEN = r"(?=(?:can|could|would|will) you\b)"

# These say nothing, whatever was asked before.
_NOISE = (rf"(?:(?:yo|ayo|hey|oi|oh(?! (?:zero|one|two|three|four|five|six|seven|eight|nine|\d))|ah|uh+|um+|er+m*|hm+)\b{_END}|(?:bro|bruh|man|dude|mate|look|listen|sorry|anyways?|wait|like){_PAUSE}|"
          rf"(?:hang|hold) on{_A_BIT}(?:{_PAUSE}|\s+{_THEN})|then{_PAUSE}|so\b(?! (?:far|long|much|many|what)\b){_END}|well\b(?! (?:done|played|known)\b){_END}|jarvis\b(?:{_PAUSE}|\s+{_THEN}))")
# And these too, unless they answer a question: "Yes, the first one."
_ASSENT = (rf"(?:(?:al+ ?right(?:y)?|ok(?:ay)?|kay|aight)(?: then)?(?: jarvis)?\b(?!-){_END}|(?:right|yeah|yes|yep|yup|yea|cool|nice|great|good|perfect|lovely|awesome|sweet|brilliant|sure|fine|got it|nice one|good job|well done|"
           rf"(?:thank you|thanks|cheers)(?: (?:so much|very much|a lot|man|bro|sir))?){_PAUSE}|(?:thank you|thanks|cheers) jarvis\b{_END})")
_OPEN = re.compile(rf"\W*(?:{_NOISE})+", re.I)
_ANY = re.compile(rf"\W*(?:{_NOISE}|{_ASSENT})+", re.I)
_ASKED_FOR = re.compile(r"(?:(?:i want|i need|i'd like|i would like) you to|(?:please )?go ahead and|just(?= (?:open|close|play|pause|stop|show|tell|turn|set|mute|unmute|put|move|go|read|send|give|take|make|find|check|lock|start|skip|draw|explain|undo|update)\b))\s+", re.I)
# After a question of his, "yeah" before one of these is no answer, as the request says all of it: "Anything else?" "Yeah, open YouTube."
_NEW = re.compile(r"(?:open|play|pause|stop|skip|mute|unmute|show me|go full|turn|set|put on|search|remind me|what|how|who|when|where)\b(?!.*\b(?:it|that|this|them|those|one)\b)", re.I)
_SOMEONE = re.compile(r"\W*(?:hey |yo |oi )?(?:friday|ultron|edith)\b", re.I)  # "Yo, Friday ...": the first word is what calls her

# The same at the end, but not of what is to be written or said to somebody: "Tell Omar I'm late, bro."
_CLOSE = re.compile(rf"(?:\s+(?:real|really) (?:quick|quickly|fast)|[,.!?]*\s+(?:bro|bruh|dude|mate)|{_PAUSE}(?:man|jarvis|(?:thank you|thanks|cheers)(?: (?:so much|very much|a lot|man|bro|jarvis|sir))?))+(?=[\s,.!?]*$)", re.I)
_HIS_WORDS = re.compile(r"\W*(?:tell|text|message|whatsapp|e-?mail|send|write|draft|reply|say|answer|ask|let|note|remember|remind|type|dictate|add|translate|spell|define|call|meet|(?:this|he|she)(?:'s| is)|what does|what's the meaning)\b", re.I)

# All that is left is still about what came before it: "Yes, please."
_REST = re.compile(r"(?:please|sir|jarvis|javis|do|don't|then|no|nope|not now|it|that|this)", re.I)

# A whole reply that asks for nothing: "Alright.", "Okay, cool."
# Not a mere "yes": whoever says that has heard a question.
_ALONE = re.compile(r"(?!(?:(?:yeah|yep|yup|yes|sure|sir|jarvis|please)(?: |$))+$)(?:(?:al+ ?right(?:y)?|ok(?:ay)?|kay|aight|right|cool|nice|great|good|perfect|lovely|awesome|sweet|brilliant|fine|got it|i see|i know|fair enough|makes sense|"
                    r"good to know|understood|noted|yeah|yep|yup|yes|sure|duh|oh|ah|well|then|so|jarvis|sir|man|bro)(?: |$))+", re.I)


def _words(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w' ]+", " ", text.lower().replace("’", "'"))).strip()


def once(text: str) -> str:
    """ "Stop my music. Stop my music." said once. One word said twice is left ("bye, bye", "no, no")."""
    parts = [p for p in re.split(r"(?<=[.!?,;])\s+", text.strip()) if _words(p)]
    said = [_words(p) for p in parts]
    for n in range(1, len(parts) // 2 + 1):
        first = said[:n]
        if len(parts) % n == 0 and len(" ".join(first).split()) > 1 and all(said[i:i + n] == first for i in range(0, len(parts), n)):
            return " ".join(parts[-n:])
    return text


def without(text: str, asked: bool = False) -> str:
    """The request in `text`. asked: he has just asked something, so "yeah" and "okay" may be the answer."""
    m = _ANY.match(text)
    if asked and m and not _NEW.match(text[m.end():]):
        m = _OPEN.match(text)
    left = text[m.end():] if m else text
    if not _words(left) or _REST.fullmatch(_words(left)) or _SOMEONE.match(left):
        left = text
    left = once(left)
    if not asked:
        m = _ASKED_FOR.match(left)
        left = left[m.end():] if m and _words(left[m.end():]) else left
        m = None if _HIS_WORDS.match(left) else _CLOSE.search(left)
        left = left[:m.start()] + left[m.end():] if m and len(_words(left[:m.start()]).split()) > 1 else left
    return left


def only_agrees(text: str) -> bool:
    """Whether that was all of it: "Alright", "Okay, cool"."""
    return bool(_ALONE.fullmatch(_words(text)))
