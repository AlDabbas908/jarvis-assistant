"""Reuse the cleaned forms of one spoken sentence while its local handlers run. Nothing survives the request."""
from contextlib import contextmanager
from functools import wraps
from threading import local

_current = local()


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
