"""Turn a model's answer, arriving a few words at a time, into sentences to speak.

The model writes; `feed()` gets each new piece of text. Whole sentences come out of the
stream (iterate it, from another thread) as soon as they end, cleaned for speech, so the
voice can start on the first sentence while the model is still writing the rest.
A [[screen: Title]] block is for the display (and [[do]] and [[become: ultron]] for Brain), so nothing from there on is spoken.
Code blocks are never read out: from an opening ``` onwards, text waits for `close()`,
which speaks the remainder the same way a complete answer would be spoken.
"""
from __future__ import annotations

import queue
import re
import threading

# A sentence ends at . ! ? or the Arabic ؟ ؛ (plus any closing quote or bracket) followed by a space or newline.
# A full stop right after a digit ("1. First") is a list number, not a sentence end.
_END = re.compile(r"(?<!\d)[.!?؟؛]+[\"')\]»]*\s+|\n\s*\n")
_CARD = re.compile(r"\[\[\s*(?:screen|do|not me|become|source|aside|verdict|mark|events|label|arrow|view)\b", re.IGNORECASE)  # or [[do]], see brain.HAND_OVER, or vault_answers.py's, debate.py's, photo.py's and vision.py's
_MIN_FIRST = 12   # don't speak a two-word fragment like "Well." on its own... unless it's all there is
_MIN_NEXT = 40    # later sentences are grouped up to about this length: fewer, smoother pauses


class SpeechStream:
    def __init__(self, clean=None, hold=None):
        """hold(sentence): whether to say this one, and all after it, only once the whole answer has been looked at."""
        from .brain import clean_for_speech

        self.clean = clean or clean_for_speech
        self.hold, self._held = hold, False
        self._buf = ""
        self._q: queue.Queue = queue.Queue()
        self._lock = threading.Lock()
        self.started = threading.Event()  # set when the first sentence is ready
        self.closed = False
        self.spoken: list[str] = []

    def feed(self, delta: str):
        with self._lock:
            if self.closed:
                return
            self._buf += delta
            if not self._held:
                self._drain(final=False)

    @property
    def begun(self) -> bool:
        """Whether the first sentence is on its way: some of it is here."""
        with self._lock:
            return bool(self._buf.strip()) and not self.started.is_set()

    def abandon(self):
        """The answer failed: drop the part not yet spoken."""
        with self._lock:
            self._buf = ""

    def close(self):
        """No more text: speak whatever is left."""
        with self._lock:
            if self.closed:
                return
            self._drain(final=True)
            self.closed = True
        self._q.put(None)
        self.started.set()  # wake anyone waiting for a first sentence

    def _drain(self, final: bool):
        while True:
            if final:
                piece, self._buf = _CARD.split(self._buf, maxsplit=1)[0], ""
            else:
                piece = self._take()
                if piece is None:
                    return
                if self.hold and self.hold(piece):
                    self._buf, self._held = piece + self._buf, True
                    return
            said = self.clean(piece)
            if said:
                self.spoken.append(said)
                self._q.put(said)
                self.started.set()
            if final:
                return

    def _take(self) -> str | None:
        text = self._buf
        fence = text.find("```")
        limit = len(text) if fence < 0 else fence  # nothing at or after a code block goes early
        card = text.find("[[", 0, limit)
        limit = limit if card < 0 else card
        want = _MIN_FIRST if not self.spoken else _MIN_NEXT
        cut = None
        for m in _END.finditer(text, 0, limit):
            cut = m.end()
            if cut >= want:
                break
        if cut is None or cut < want:
            return None
        self._buf = text[cut:]
        return text[:cut]

    def __iter__(self):
        while True:
            said = self._q.get()
            if said is None:
                return
            yield said

    def within(self, seconds: float) -> str | None:
        """The next sentence if it is there by then, "" if not yet, None after the last."""
        try:
            return self._q.get(timeout=seconds)
        except queue.Empty:
            return ""

    @property
    def text(self) -> str:
        return " ".join(self.spoken)
