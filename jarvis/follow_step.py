"""“Do the first bit for me” after Jarvis explained how to do something."""
import re

from .request_words import after_preface
from .actions.runner import plain
from .personality import normalize

_NUMBER = {"1": 1, "one": 1, "first": 1, "2": 2, "two": 2, "second": 2, "3": 3, "three": 3, "third": 3}
_STEP = re.compile(r"(?:(?:wait|right|then|yeah|okay|ok|so|can you|could you|please|just|go ahead and|no skip the first one) )*"
                   r"(?:do|handle|take care of|get) (?:the )?(?:step (one|two|three|[123])|(first|second|third) (?:step|part|bit))"
                   r"(?: (?:for me|on here|out of the way|done|please))*")
_MARK = re.compile(r"(?:^|(?<=[.!?]) +)(?:step (one|two|three|[123])|([123])[.)]|(first|second|third))[:,. -]+")
# Never replay arbitrary text, commands, links, keystrokes or an entire list from an earlier answer.
_OPEN = re.compile(r"(?:open|launch|start|bring up) (?:the )?(?:windows )?"
                   r"(settings|file explorer|control panel|calculator|paint|notepad|task manager)(?: app)?")
GUIDANCE = ("They want only the step they named from your last instructions. Keep its original target. "
            "If it is unclear, ask which instructions they mean. A step number is never consent to a pending action.")


def number(text):
    if not re.search(r"\b(?:step|part|bit)\b", text, re.I):
        return None
    t = normalize(plain(after_preface(text)))
    t = re.sub(r"^(?:the|that) ((?:first|second|third) (?:step|part|bit)) (?:do|handle) it$", r"do the \1", t)
    m = _STEP.fullmatch(t)
    return _NUMBER[m[1] or m[2]] if m else None


def from_material(question):
    return bool(re.search(r"\b(?:emails?|mail|messages?|chats?|attachments?|inbox|files?|notes?|documents?|pdf|pages?|sites?|websites?|articles?|screenshots?|clipboard|links?|https?)\b", question, re.I))


def opening(n, before):
    """Only a simple, reversible opening from the immediately preceding directions. The planner handles the rest."""
    if not before:
        return None
    question, answer = before[-1]
    if from_material(question) or not re.search(r"\b(?:how|steps?|instructions|which|walk me through)\b", question, re.I):
        return None
    t = answer.lower().strip()
    marks = list(_MARK.finditer(t))
    if marks:
        if [_NUMBER[m[1] or m[2] or m[3]] for m in marks] != list(range(1, len(marks) + 1)) or len(marks) < n:
            return None
        t = t[marks[n - 1].end():]
    elif n != 1:
        return None
    first = re.split(r"[.!?](?= |$)|,? then ", t, 1)[0].strip(" ,")
    m = _OPEN.fullmatch(first)
    return f"open {m[1]}" if m else None
