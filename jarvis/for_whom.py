"""For a while after an answer he listens on without his name. Was what he then heard for him, or for someone else in the room?

Three things settle it, and none takes a model call of its own:
- "Omar, come here", "that's just Jarvis": plainly not for him, so it goes no further (to_someone_else).
- Whatever is a command, an answer to a question of his or something he does by himself is for him, as it always was.
- The rest goes to the model that would have answered it anyway. It is told how this was heard (ASIDE), and says [[not me]]
  instead of answering when it was clearly said to someone else. In doubt it answers: being ignored is worse.
He then stays silent and says so on his screen only. "I was talking to you" has him answer it after all.
"""
from __future__ import annotations

import re

from .own_name import _plain, about_him

NOT_ME = re.compile(r"\[\[\s*not me\s*\]\]", re.I)
ASIDE = ("The microphone was still open from your last answer when this was heard, and the user didn't say your name, so it may have been said to someone else "
         "in the room or on a call. Only if it clearly was (it speaks to somebody by another name, answers somebody you can't hear, or makes no sense as something to "
         "say to an assistant), your whole reply{where} must be exactly [[not me]]. If it could be meant for you, however short or odd, take it as meant for you.")
ADDED = ("The last part of the request, “{more}”, was heard a moment after the rest. It mostly adds to it or corrects it. If it clearly was someone else in the room, "
         "the television, or said to another person, leave that part out and don't mention it.")
ON_SCREEN = "I took that as meant for someone else. If it was for me, say “I was talking to you”."
LEFT_FOR = 120.0   # seconds "I was talking to you" still means it
STRAYS = 2         # this many in a row, and they are talking to each other: back to waiting for his name

_FAMILY = "mum|mom|mama|mommy|mummy|dad|daddy|baba|papa|yaba|grandma|grandpa|teta|jiddo|guys|everyone|everybody|babe"
_LEAD = r"(?:(?:hey|hi|yo|ok|okay|wait|no|yes|yeah|yalla|oh|and|so) )*"
# What is said to someone, and not about them: "Omar, are you coming?" but not "Omar, that's who I meant".
_TO_THEM = re.compile(r"(?:you|your|you're|are|do|did|can|could|will|would|come|go|get|give|pass|bring|look|wait|stop|hold|hurry|listen|leave|take|tell|let's|lets|shut|sit|eat|"
                      r"what|what's|where|where's|when|why|how|who|have|is|i'm|i|we|we're|dinner|the|one|just|please)\b")
_ABOUT_HIM = re.compile(r"(?:(?:no|oh|yeah|nah|wait) )*(?:it's|that's|this is|that is|it is|he's|he is)(?: just| only)?(?: my| an?| the)? (?:jarvis|ai|robot|assistant|voice assistant|computer talking|computer)")
_MEANT_YOU = re.compile(r"(?:(?:no|hey|oh|but|yes|jarvis|sorry|well|hello) )*(?:i (?:was|am) (?:talking|speaking) (?:to|with) you|i'm (?:talking|speaking) (?:to|with) you|"
                        r"(?:that|it) was (?:for|meant for) you|i meant you|that was a question for you|i was asking you|i'm asking you)(?: (?:jarvis|though|not (?:him|her|them)|please|mate|man))*")


# The end of a call. "Bye" alone is still for him, and shuts him down.
_BYE = r"(?:good ?)?bye(?: ?bye)?|see (?:you|ya)(?: \w+){0,3}|talk (?:to you )?(?:later|soon|tomorrow)|good ?night|take care|later"
_WITH_LOVE = re.compile(rf"(?:.* )?(?:love|miss) (?:you|ya|u)(?: (?:too|so much|lots|more))?(?: (?:{_FAMILY}|{_BYE}))*")
# Whisper seldom writes the comma: "Omar come here dinner is ready."
_CALLED = re.compile(r"\W*(?:(?i:hey|yo|ok|okay|yes|yeah|no|wait)\W+)?(?!(?:Jarvis|Friday|Ultron|Please|Can|Now|Just|Then|And|Let|When|If|To)\b)[A-Z][a-z]+,? come (?:here|down|downstairs|upstairs|inside|and eat|eat)\b")


def to_someone_else(text: str, people=(), last: str = "") -> bool:
    """Whether this can't be for him. people: the names he knows. last: his last answer: someone it was about may well come first
    in what the user says to him next ("Omar, can you message him?")."""
    t = _plain(text)
    if about_him(text) or _ABOUT_HIM.fullmatch(t) or _CALLED.match(text):
        return True
    known = {w for p in people for w in _plain(p).split()} - {"mr", "mrs", "ms", "miss", "dr"}
    if not re.search(r"\b(?:jarvis|friday|ultron)\b", t) and (_WITH_LOVE.fullmatch(t) and re.search(rf"\b(?:{_BYE})$", t) or
                                                            (b := re.fullmatch(rf"{_LEAD}(?:{_BYE}) (?P<who>\w+)", t)) and (b["who"] in known or re.fullmatch(_FAMILY, b["who"]))):
        return True
    m = re.match(r"\W*(?P<lead>(?:\w+\W+){0,2}?)(?P<name>[\w'’-]+)\s*,\s*(?P<rest>.+)", text, re.S)
    if not m or (m["lead"].strip() and not re.fullmatch(_LEAD, _plain(m["lead"]) + " ")):
        return False
    name, rest = _plain(m["name"]), _plain(m["rest"])
    if not name or re.search(rf"\b{re.escape(name)}\b", _plain(last)) or not (name in known or re.fullmatch(_FAMILY, name)):
        return False
    return len(rest.split()) > 1 and bool(_TO_THEM.match(rest))


def meant_you(text: str) -> bool:
    return bool(_MEANT_YOU.fullmatch(_plain(text)))
