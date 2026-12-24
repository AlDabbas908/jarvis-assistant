"""Jarvis's own name, when speech recognition writes something else for it: "Al-Saleh, morning briefing".

Two things did that. Cut in on by "Hey Jarvis", he began listening in the middle of his name, and "...arvis" was then
matched to a name from the notes that begins with "Al-". voice_in.py now keeps the whole name, and this puts
right what is still heard wrong. People's names are only touched where he knows he was the one being spoken to.
"""
from __future__ import annotations

import re

from .notes import TITLES, _letters, _similar

NAME = "Jarvis"
# Not words, so always him: Al-Harvis, Al-Kharivis, Sarvis, Marvis, Javis, Arjavas.
_NEVER_A_WORD = re.compile(r"\b(?:Al[- ]?|Ar)?(?:(?:H?J|Dj|Ch|Sh|S|H|Kh|G|Z|K|M)?ari?[vf]i[sz]|J[ae]r?v[aeiou]s)\b", re.I)
# Real words and names, so only when it was him.
_SOUNDS_LIKE_IT = {"davis", "darvish", "dervish", "alvis", "elvis", "javas", "travis", "jervis", "harvest", "service", "nervous", "jarves"}
_FIRST = re.compile(r"^\W*(?:(?:hey|hi|ok|okay)\W+)?(?P<name>[A-Z][\w'’]*(?:-[\w'’]+)*)(?P<after>[,.!?]+(?=\s|$)|$)", re.I)
_EARLY = 7  # words: what is kept from before he was called is about a second and a half


def _words(people) -> set[str]:
    return {_letters(w) for p in people for w in p.split()} - TITLES


def fix_own_name(text: str, people=(), called: bool = False) -> str:
    """people: the names in the notes. called: the recording is known to begin with "Hey Jarvis"."""
    from . import known_as

    if known_as.renamed():  # he is called something else, and Whisper's ways of writing "Jarvis" say nothing about that
        text = known_as.heard(text, called)
        own = re.search(rf"\b{NAME}\b", text) if called else None
        return text[own.start():] if own and len(text[:own.start()].split()) < _EARLY else text
    known = _words(people)
    text = _NEVER_A_WORD.sub(lambda m: m[0] if m[0] == NAME or _letters(m[0]) in known else NAME, text)
    text = re.sub(rf"^\W*(?:Java['’]?s(?=\W*$)|K {NAME}\b)", NAME, text)  # on its own, it isn't about Java
    if not called:
        return text
    own = re.search(rf"\b{NAME}\b", text)
    if own and len(text[:own.start()].split()) < _EARLY:
        return text[own.start():]  # before it is "hey", or the end of what he was saying himself
    m = _FIRST.match(text)
    if m and (_letters(m["name"]) in known | _SOUNDS_LIKE_IT):
        return NAME + text[m.end("name"):]
    return text


def doubtful(text: str, people) -> bool:
    """Whether it opens with someone's name the way requests open with his: "Al-Saleh, morning briefing"."""
    m = _FIRST.match(text)
    return bool(m and m["after"].startswith(",") and text[m.end():].strip() and _letters(m["name"]) in _words(people))


def settle(text: str, plain: str, people) -> str:
    """`text` was doubtful. plain: the same audio heard without the names from the notes to lean on."""
    first = re.match(r"\W*(?:hey\W+)?([\w'’-]+)", fix_own_name(plain, people), re.I)
    if not first or _similar(first[1], NAME) < 0.6:
        return text
    return NAME + text[_FIRST.match(text).end("name"):]


def after_name(text: str) -> tuple[str, str]:
    """("Jarvis, ", "open Word"), so what looks at how a request begins isn't put off by his name."""
    m = re.match(rf"{NAME}\b[,.!?]*\s+", text)
    return (m[0], text[m.end():]) if m else ("", text)


# What people put in front of a name to call someone. The first kind is only that; the second says something itself.
_HEY = (r"(?:hey|hi|hello|yo|ayo|oi|ok|okay|alright|right|ah|oh|um+|uh+|hmm+|please|listen|excuse me|come on|wake up|sup|bro|bruh|man|my man|dude|boss|sir|"
        r"ya|yalla|habibi|you there|are you there)")
_GREETING = (r"(?:good (?:morning|afternoon|evening|night)|morning|what's up|whats up|what up|wassup|whatsup|how are you|how's it going|"
             r"thanks|thank you|salam|marhaba|goodbye|bye)")
_CALL = re.compile(rf"(?P<front>(?:(?:{_HEY}|{_GREETING}) )*)(?P<name>(?:jarvis )+)?(?P<rest>.*)")
# "Jarvis can open anything" is about him, "Jarvis can you open Word" is to him.
_ABOUT = r"(?:is|was|isn't|wasn't|has|had|hasn't|does|doesn't|can|can't|cannot|could|couldn't|will|won't|would|wouldn't|did|didn't|should)"
_THEN = r"(?:you|i|we|it|there|he|she|they|anyone|anybody|someone|somebody)\b"
_MAYBE = r"(?:the|a|an|my|your|our|his|her|any|this|that|these|those|all)\b"  # "is the door locked", "is the best"
_TELLS = r"(?:and i|keeps|kept|says|said|told|thinks|knew|knows|needs|wants|works|worked|sounds|looks|gets|got|makes|made|went|uses|used|hears|heard)\b"


def _plain(text: str) -> str:
    return " ".join(re.sub(r"[^\w' ]+", " ", text.lower().replace("’", "'")).split())


def about_him(text: str, whole: bool = True) -> bool:
    """Whether this opens with his name but is said to someone else: "Jarvis is really cool". whole: all of it was heard,
    so what could still have become a question ("Jarvis is the...") hasn't."""
    m = re.search(rf"\b{NAME}(?P<of>['’]s?\b|['’](?=\s))?(?P<after>[^\w'’]*)(?P<rest>.*)", text, re.I | re.S)
    if not m or not re.fullmatch(rf"(?:(?:{_HEY}|{_GREETING}) ?)*", _plain(text[:m.start()])):
        return False
    if m["of"]:
        return True
    if re.search(r"[,.!?:;]", m["after"]) or text.rstrip().endswith("?"):
        return False
    rest = _plain(m["rest"])
    aux = re.match(rf"{_ABOUT}(?: |$)", rest)
    if not aux:
        return bool(re.match(_TELLS, rest))
    then = rest[aux.end():]
    if not then or re.match(_THEN, then):
        return False
    return whole or not re.match(_MAYBE, then)


def calls(text: str) -> str:
    """How the start of what someone said calls him, with nothing but a greeting before his name: "name" (that was all),
    "asked" (they went on, "Jarvis, what's the"), "greeted" ("good morning, Jarvis", which has an answer of its own),
    "hello" (a greeting, and no name yet), or "" (it isn't to him)."""
    text = fix_own_name(text)
    m = _CALL.fullmatch(_plain(text) + " ")
    if not m or about_him(text, whole=False):
        return ""
    if not m["name"]:
        return "hello" if m["front"] and not m["rest"] else ""
    if re.search(rf"\b{_GREETING} ", m["front"]):
        return "greeted"
    return "asked" if m["rest"] else "name"


# At the end his name calls him after a comma ("what do you think, Jarvis?"). Speech recognition doesn't always write one, and then
# it does after a question or a request, unless he is what that is about ("have you tried Jarvis?", "tell Omar about Jarvis").
_LAST = re.compile(rf"(?P<before>.*\w)(?P<comma>[^\w]*?)\s*\b{NAME}(?:\W+(?:please|then|now|sir|mate|bro))?[\s.!?]*", re.S)
_ASKS = re.compile(r"(?:(?:so|and|ok|okay|well|but|then|um|uh|please|now|right|hey|yo) )*(?:what|what's|whats|who|who's|when|when's|where|where's|why|how|how's|which|"
                   r"can you|could you|will you|would you|do you|are you|did you|have you|should i|do i|am i|can i|is|is it|is there|are there|was|does|will it|"
                   r"open|play|pause|skip|stop|start|close|turn|set|remind|tell|show|read|write|send|find|search|look|check|add|make|call|message|email|give|help|explain|"
                   r"mute|unmute|note|remember|quiz|update|switch|put|take|move|delete|cancel|undo|shut)\b")
_NOT_TO_HIM = re.compile(r"\b(?:about|with|of|to|for|from|by|like|than|on|in|at|and|or|the|a|my|your|his|her|our|their|this|that|called|named|is|was|it's|that's|"
                         r"see|seen|try|tried|use|used|using|hear|heard|know|knew|met|meet|love|like|liked|hate|ask|asked|tell|told|call|called|open|opened|start|"
                         r"started|stop|stopped|close|closed|restart|fix|fixed|update|updated|install|installed|build|built|make|made|get|got|have|want|need|"
                         r"mute|unmute|turn off|turn on|shut down|show|give|help|build|test|say|said|poor|good|old|new)$")
_TO_SOMEONE = re.compile(r"\b(?:friend|assistant|robot|computer|ai|name|and|or|with|like|than|friday|ultron|alfred|siri|alexa|cortana)$")


def calls_last(text: str) -> bool:
    """Whether what was said ends by calling him: "What do you think, Jarvis?" All of it was heard."""
    text = fix_own_name(text).strip()
    m = _LAST.fullmatch(text)
    if not m or re.search(rf"\b{NAME}\b", m["before"]):
        return False
    before = _plain(m["before"])
    if len(before.split()) < 2 or _TO_SOMEONE.search(before):
        return False
    if "," in m["comma"]:
        return not re.fullmatch(r"\w+(?: \w+)?", before) or bool(_ASKS.match(before))  # "Omar, Jarvis"
    if re.search(r"[.!?]", m["comma"]):  # "How hot is it? Jarvis."
        return bool(_ASKS.match(_plain(re.split(r"[.!?]\s+", m["before"])[-1])))
    return bool(_ASKS.match(before)) and not _NOT_TO_HIM.search(before)


def without_last(text: str) -> str:
    """Without his name at the end: "What do you think?" """
    m = _LAST.fullmatch(text.strip())
    if not m:
        return text
    end = re.search(r"[.!?]*$", text.strip())[0]
    return m["before"] + (re.search(r"[.!?]", m["comma"]) or [end])[0]
