"""Reuse the cleaned forms of one spoken sentence while its local handlers run. Nothing survives the request."""
import re
from contextlib import contextmanager
from functools import lru_cache, wraps
from threading import local

_current = local()


@lru_cache(maxsize=256)
def pattern(source: str, flags=0) -> re.Pattern:
    """Compile fixed grammars on first use. Only pass constants, never the user's words.

    A turn now tries more expressions than re keeps between turns. Keep the large,
    often repeated ones here so a simple question doesn't compile them all again.
    """
    return re.compile(source, flags)


@contextmanager
def sentence(text):
    previous = getattr(_current, "words", None)
    _current.words = (text, {})
    try:
        yield
    finally:
        _current.words = previous


def cleaned(clean):
    """For a pure function of the words alone. A handler's other strings are cleaned as usual."""
    @wraps(clean)
    def apply(text):
        current = getattr(_current, "words", None)
        if current is None or text is not current[0]:
            return clean(text)
        forms = current[1]
        if clean not in forms:
            forms[clean] = clean(text)
        return forms[clean]
    return apply


# A dictation can spell the extension out. Use only where a file type is expected.
PDF = r"(?:pdf|p(?:ee)?[ -]d(?:ee)?[ -](?:eff|f))"


# Opt in at the start of a request. Never apply this to a confirmation, the
# contents of a message, or the name of a person or file inside the request.
_PREFACE = re.compile(r"^(?:(?:uh+m*|um+|erm+|لو سمحت|من فضلك|بليز|ممكن|طيب|يلا|yalla)[ ,،.]+)+(?=[a-z0-9])", re.I)

_RESTART = re.compile(r"^((?:can|could|will|would) you|please)(?:[,،.]+ +\1)+\b", re.I)


@cleaned
def after_preface(text: str) -> str:
    """A hesitation or Arabic courtesy before English. Keep the rest verbatim."""
    return _RESTART.sub(r"\1", _PREFACE.sub("", text, count=1), count=1)


# An explanation of why they need to sign in is not a request by itself.
_SIGN_IN = re.compile(
    r"(?:(?:i (?:got|was)|i(?:'ve| have) been) (?:logged|signed) out[, .]+)?"
    r"(?:(?:please|can you|could you|would you) )*(?:sign|log) in ?to (?:claude|chat ?gpt)"
    r"(?: again)?(?: please)?[.?!]*", re.I)


def sign_in_request(text: str) -> bool:
    return bool(_SIGN_IN.fullmatch(after_preface(text).replace("’", "'").strip()))
