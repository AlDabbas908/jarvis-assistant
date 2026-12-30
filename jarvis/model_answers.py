"""Check a model reply before anything in it is read aloud, kept or acted on.

A schema sent to a service is a request, not a guarantee. Read *one whole*
value. In particular, never fish a plan out of an explanation or an error page.
Errors deliberately contain none of the reply, even in the debug log.
"""
from __future__ import annotations

import json
import math
import re
import unicodedata

from .codex_backend import CodexError

SORRY = "I couldn't get a usable answer to that. Ask for one thing at a time."
MAX_WORDS_TEXT = 32_000
MAX_JSON = 512_000  # some of these are whole documents, not spoken answers

# These annotations are local. Both providers see ordinary string schemas.
TRANSCRIPTION = {"type": "string"}
HTML_PAGE = {"type": "string", "description": "The whole HTML page"}


class Schema(dict):
    """Keep the strict schema sent to the provider, and an explicit local reader for older replies."""
    def __init__(self, requested, read_as):
        super().__init__(requested)
        self.read_as = read_as


class OddAnswer(CodexError):
    def __init__(self):
        super().__init__(SORRY, "odd")


class QuestionInstead(OddAnswer):
    """A short question where a structured result was requested, with no proposed step."""


# WHAT an answer says is never a reason to refuse it: "you can't film someone without permission" or a teacher's
# "submit it by Friday" are ordinary words, in an answer as in a message the user dictates. What a model writes is
# never an authority either way. The user's yes and each tool's own checks are.
_ERROR = re.compile(
    r"<(?:!doctype\s+html|html|head|body)\b.*|"
    r"(?:error\s*:|(?:http(?:/[\d.]+)?\s+)?[45]\d\d\s+(?:error|forbidden|not found|bad|internal|service|gateway|too many|unauthorized)(?!.*\b(?:means|is|are|was)\b).{0,60}|"
    r"bad gateway|internal server error|service unavailable|access denied|rate limit (?:exceeded|reached)|upstream connect error.*|"
    r"something went wrong[.!]|traceback \(most recent call last\))(?:[\s.!]*|\s*[^\w\s].{0,120}|(?<=:).{0,120})", re.I)
_CALL = re.compile(r"<tool_call>|^(?:tool|tool_call)\s*[:=]\s*[a-z_]+\s*(?:$|[({])", re.I)
_CONTROL = re.compile(r"\[\[\s*(?:do|become)\b", re.I)
_ONLY_CONTROL = re.compile(r"\[\[\s*(?:do(?:\s*:\s*[^\[\]\n]{1,300})?|become[ :]+[\w' -]{1,30})\s*\]\]", re.I)
_NOISE = re.compile(r"(?:(?:asdf|qwerty|xyzzy|blah|gibberish|nonsense|not json|lorem ipsum|garbage)[\w\W]{0,25})", re.I)
_BROKEN = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ue000-\ue003\ufffd]")
_UNFINISHED = re.compile(r"(?:\s(?:the|and|but|because|which)|[,:;])$", re.I)
_DATA = re.compile(r"""\{\s*(?:["'}]|$)|\[\s*(?:\{|$)""")


def _nothing(line: str) -> bool:
    """No letter, no number and no picture, such as "..."."""
    return not any(c.isalnum() or unicodedata.category(c) == "So" for c in line)


def _words(s: str, *, plain=False, chat=False):
    """`plain` is text that is read out as it stands, and `chat` is a whole reply of a model."""
    if len(s) > (MAX_WORDS_TEXT if plain else MAX_JSON) or _BROKEN.search(s):
        raise OddAnswer()
    # Also see markers split over lines or hidden behind zero-width characters.
    line = " ".join(unicodedata.normalize("NFKC", s).replace("’", "'").translate(_INVISIBLE).split())
    if _CONTROL.search(line) and not (plain and _ONLY_CONTROL.fullmatch(s.strip())):
        raise OddAnswer()
    if plain:
        if (_nothing(line) or _NOISE.fullmatch(line) or line.lower() in {"null", "undefined", "nan"}
                or _ERROR.fullmatch(line) or _CALL.search(line) or _DATA.match(line)
                or line.count("[[") != line.count("]]") or line.count("```") % 2
                or chat and _UNFINISHED.search(line) or re.search(r"([^\s\-=_*.|~])\1{40}|\b(\w+)(?: \2){12}\b", line)):
            raise OddAnswer()


_INVISIBLE = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff"))


def words(raw: str) -> str:
    if not isinstance(raw, str):
        raise OddAnswer()
    # A character marker appended to an answer is never a request to switch.
    if len(raw) > MAX_WORDS_TEXT:
        raise OddAnswer()
    suffix = re.search(r"\[\[\s*become[ :]+[\w' -]{1,30}\s*\]\]\s*$", raw, re.I)
    if suffix and (rest := raw[:suffix.start()].strip()):
        if _CONTROL.search(rest):
            raise OddAnswer()
        raw = rest
    _words(raw, plain=True, chat=True)
    return raw


def usable(raw) -> bool:
    """Old cache entries predate the checks on new answers."""
    try:
        words(raw)
        return not _CONTROL.search(raw)
    except OddAnswer:
        return False


def _unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise OddAnswer()
    return data


def decode(raw: str):
    if not isinstance(raw, str) or len(raw) > MAX_JSON:
        raise OddAnswer()
    try:
        return json.loads(raw, object_pairs_hook=_unique)
    except (ValueError, RecursionError):
        raise OddAnswer() from None


class WrongShape(ValueError):
    """A reason to give a tool caller. Never include it in a user's error."""


def shaped(given, takes: dict, what: str = "That", depth=0):
    """Raise unless it is just what the tool takes. Codex passes on whatever the model wrote, so a list may come as something else that slips past a check."""
    if isinstance(takes, Schema):
        takes = takes.read_as
    if depth > 32 or isinstance(given, float) and not math.isfinite(given):
        raise WrongShape("Invalid value.")
    if "anyOf" in takes:
        for choice in takes["anyOf"]:
            try:
                return shaped(given, choice, what, depth + 1)
            except WrongShape:
                pass
        raise WrongShape("Invalid value.")
    kind = takes.get("type", "object" if "properties" in takes else None)
    right = {"object": dict, "array": list, "string": str, "boolean": bool, "integer": int, "number": (int, float), "null": type(None)}.get(kind)
    if right and (not isinstance(given, right) or isinstance(given, bool) and kind != "boolean"):
        raise WrongShape(f"{what} has to be {'an' if kind[0] in 'aio' else 'a'} {kind}.")
    if "enum" in takes and given not in takes["enum"]:
        raise WrongShape(f"{what} has to be one of {', '.join(map(str, takes['enum']))}.")
    if isinstance(given, dict):
        props = takes.get("properties") or {}
        if missing := [k for k in takes.get("required") or [] if k not in given]:
            raise WrongShape(f"{missing[0]} is missing.")
        if strange := [k for k in given if k not in props] if takes.get("additionalProperties") is False else []:
            raise WrongShape(f"There is no {str(strange[0])[:60]} in this tool.")
        for k, v in given.items():
            shaped(v, props.get(k) or {}, k, depth + 1)
    elif isinstance(given, list):
        if not takes.get("minItems", 0) <= len(given) <= takes.get("maxItems", 20_000):
            raise WrongShape("Wrong number of items.")
        for v in given:
            shaped(v, takes.get("items") or {}, f"Each of {what}", depth + 1)
    elif isinstance(given, str):
        if not takes.get("minLength", 0) <= len(given) <= takes.get("maxLength", MAX_JSON):
            raise WrongShape("Wrong length.")
        if takes is TRANSCRIPTION:
            from .conversation import shown
            given = shown(given)  # check exactly the text copy_picture will put on the clipboard
        if _CONTROL.search(given):
            raise OddAnswer()
        _words(given, plain=bool(given.strip()) and what in {"say", "spoken", "answer"})
    elif isinstance(given, (int, float)):
        if not takes.get("minimum", -math.inf) <= given <= takes.get("maximum", math.inf):
            raise WrongShape("Out of range.")


def checked(data, schema):
    """For clients that return decoded JSON (research, workers and connectors)."""
    if not isinstance(data, dict):
        raise OddAnswer()
    try:
        if len(json.dumps(data, ensure_ascii=False, allow_nan=False)) > MAX_JSON:
            raise OddAnswer()
    except (TypeError, ValueError, RecursionError, OverflowError):
        raise OddAnswer() from None
    try:
        shaped(data, schema)
    except WrongShape:
        raise OddAnswer() from None
    return data


def read(raw, schema):
    if isinstance(raw, str) and len(raw) <= 120 and raw.rstrip().endswith("?") and usable(raw):
        raise QuestionInstead()
    return checked(decode(raw), schema)


def answer(raw, schema=None):
    if not schema:
        return words(raw)
    read(raw, schema)
    return raw


class Stream:
    """Only ordinary chat can speak early, one checked sentence at a time.

    Keep a trailing fragment until the final reply agrees. Other streams (e.g.
    images and marked-up scripts) depend on the whole reply. Never pass their
    unverified deltas to the voice, even if a service sends different final text.
    """
    def __init__(self, send, early, *, structured=False):
        self.limit = MAX_JSON if structured else MAX_WORDS_TEXT
        self.send, self.early = send, early
        self.seen, self.sent = "", 0

    def feed(self, piece):
        if not isinstance(piece, str) or len(self.seen) + len(piece) > self.limit:
            raise OddAnswer()
        self.seen += piece
        if not self.early or "[[" in self.seen or "```" in self.seen:
            return
        # Require at least a word of the next sentence. A delta containing
        # just an apparent answer may still be a progress note or an error.
        if m := re.search(r"(?<!\d)[.!?؟]+\s+(?=\w)", self.seen[self.sent:]):
            end = self.sent + m.end()
            _words(self.seen)
            words(self.seen[:end])
            self.send(self.seen[self.sent:end])
            self.sent = end

    def finish(self, raw):
        if self.seen:
            prefix = self.seen[:self.sent].rstrip()
            if not raw.startswith(prefix):
                raise OddAnswer()
            # The provider can normalize whitespace after the spoken sentence.
            rest = raw[len(prefix):].lstrip() if self.sent else raw
            if rest:
                self.send(rest)
