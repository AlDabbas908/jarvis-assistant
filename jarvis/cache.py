"""Remember answers to questions that come up again, so repeats are instant and free."""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from . import file_io, unreadable
from .personality import normalize

# Requests that depend on the moment or on the conversation so far are never cached.
NEVER = {"today", "tonight", "now", "current", "currently", "latest", "news", "recent", "weather",
         "tomorrow", "yesterday", "week", "time", "date", "it", "that", "this", "those", "these",
         "them", "he", "she", "they", "again", "more", "else", "also", "my", "me", "i", "random",
         "joke", "remind", "file", "files", "folder", "workspace",
         # Words that point back at the conversation: "is he still alive", "the same again".
         "him", "her", "his", "hers", "their", "theirs", "same", "previous", "earlier", "said", "meant",
         "instead",
         # What changes within the day.
         "score", "scores", "winning", "losing", "price", "prices", "worth", "rate", "rates", "open", "closed", "traffic"}
# Short follow-ups only make sense after what came before: "why?", "what about France?", "and the
# second one?". Their answer belongs to that conversation, so a short request with one of these
# words, or one that opens with a follow-up word, is never cached.
FOLLOW_UP = {"why", "about", "and", "so", "really", "one", "ones", "first", "second", "third", "last",
             "other", "there", "then", "before", "mean", "you", "your", "we", "us", "our", "still", "but"}
OPENERS = {"and", "so", "but", "then", "why", "also", "what about", "how about"}
SHORT = 6
MIN_WORDS = 3  # "why not", "how so", "go on": too short to stand on their own


def cacheable(text: str) -> bool:
    t = normalize(text)
    words = t.split()
    if not MIN_WORDS <= len(words) <= 25 or set(words) & NEVER:
        return False
    if len(words) <= SHORT and set(words) & FOLLOW_UP:
        return False
    return not any(t == o or t.startswith(o + " ") for o in OPENERS)
    return MIN_WORDS <= len(words) <= 25 and not (set(words) & NEVER)


class ResponseCache:
    def __init__(self, path: Path | None = None, ttl_hours: float = 24, max_items: int = 300):
        self.path, self.ttl, self.max = path, ttl_hours * 3600, max_items
        self._items: dict[str, dict] = {}
        self._lock = threading.Lock()
        if path and path.exists():
            try:
                items = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(items, dict) or not all(isinstance(v, dict) and isinstance(v.get("at"), (float, int))
                                                         and isinstance(v.get("answer"), str) for v in items.values()):
                    raise ValueError
                self._items = items
            except (OSError, ValueError, RecursionError):
                unreadable.keep(path, move=True)

    def get(self, text: str) -> dict | None:
        if not cacheable(text):  # also skips answers saved before a rule was added
            return None
        key = normalize(text)
        with self._lock:
            item = self._items.get(key)
            if item and time.time() - item["at"] < self.ttl:
                return item
            self._items.pop(key, None)
        return None

    def forget(self, matches):
        with self._lock:
            left = {k: v for k, v in self._items.items() if not (matches(k) or matches(v["answer"]))}
            if len(left) != len(self._items):
                self._items = left
                if self.path:
                    file_io.write(self.path, json.dumps(left), replace=True)

    def clear(self):
        with self._lock:
            self._items = {}
            if self.path:
                self.path.unlink(missing_ok=True)

    def expire(self, text: str):
        """A check disproved this answer. Don't give it again or cache the material used to correct it."""
        with self._lock:
            if self._items.pop(normalize(text), None):
                self._save()

    def put(self, text: str, answer: str, route: str, model: str):
        if not cacheable(text):
            return
        with self._lock:
            # A question never repeated won't go through get() to expire.
            now = time.time()
            self._items = {k: v for k, v in self._items.items() if now - v["at"] < self.ttl}
            self._items[normalize(text)] = {"answer": answer, "route": route, "model": model, "at": now}
            if len(self._items) > self.max:  # drop the oldest
                for k in sorted(self._items, key=lambda k: self._items[k]["at"])[: len(self._items) - self.max]:
                    del self._items[k]
            self._save()

    def _save(self):
        if self.path:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                file_io.write(self.path, json.dumps(self._items), replace=True)
            except OSError:
                pass
