"""What was dictated lately, to copy or type again: "show me my dictations", "copy the second one", "type my last dictation again".

Typed into a page that then crashed, or into the wrong window, it isn't lost. Kept on this computer only, in
workspace/.jarvis_dictations.json: the last 50, for two weeks. One with a password, a card number or a code in it isn't kept.
"""
from __future__ import annotations

import json
import re
import threading
from datetime import datetime, timedelta
from pathlib import Path

from .actions.pc import ActionError
from .personality import normalize
from .secrets_out import without_secrets

KEEP_DAYS = 14
SHOWN = 10
THESE = timedelta(minutes=3)  # how long "the second one" is about the list

_NTH = {w: i for i, pair in enumerate((("last", "latest", "newest", "most recent", "first", "1"), ("second", "two", "2"), ("third", "three", "3"), ("fourth", "four", "4"), ("fifth", "five", "5"),
                                       ("sixth", "six", "6"), ("seventh", "seven", "7"), ("eighth", "eight", "8"), ("ninth", "nine", "9"), ("tenth", "ten", "10"))) for w in pair}
_N = "|".join(sorted(_NTH, key=len, reverse=True))
_POLITE = r"(?:(?:can you|could you|please|now|and|then|so|ok|okay) )*"
_NAME = r"(?:dictations?|voice typing|dictated texts?)"
_SHOW = re.compile(rf"{_POLITE}(?:(?:show|list|open|bring up|see|read)(?: me)? (?:all )?(?:(?:of )?my |the |our )?(?:(?:last|past|recent|old|previous|latest) )?(?:few )?(?:dictations|dictation (?:history|list))|"
                   r"(?:my )?(?:dictation history|past dictations|recent dictations)|what (?:did i dictate|have i dictated)(?: today| lately| recently| just now| last)?|what are my (?:last |past |recent )?dictations)")
_ONE = rf"(?:(?:my|the|that) (?:(?P<n>{_N}) )?(?P<named>dictation|thing i dictated)|what i (?:just |last )?dictated|(?:the )?(?:(?P<n2>{_N}) one|number (?P<n3>{_N})))"
_COPY = re.compile(rf"{_POLITE}copy {_ONE}(?: again)?(?: to (?:the|my) clipboard)?")
_TYPE = re.compile(rf"{_POLITE}(?:type|paste|put|write) {_ONE}(?: (?:again|here|in here|in|out|back))*")
_CLEAR = re.compile(rf"{_POLITE}(?:forget|clear|delete|erase|wipe) (?:all )?(?:(?:of )?my |the )?(?:past |old )?(?:dictations|dictation (?:history|list))")
_TAIL = re.compile(r"(?: (?:please|sir|jarvis|for me|now))+$")


class Dictations:
    def __init__(self, path: Path | None, keep: int = 50, user: str = "sir", now=datetime.now):
        self.path, self.keep, self.user, self.now = path, max(0, int(keep)), user, now
        self.copy = None      # puts text on the clipboard; set by Brain
        self.type = None      # types it where the cursor is; set by Brain
        self.card: dict | None = None
        self._listed = datetime.min
        self._lock = threading.RLock()
        self.items: list[dict] = []  # oldest first
        try:
            rows = json.loads(path.read_text(encoding="utf-8")) if path and path.exists() else []
            self.items = [{"at": str(r["at"]), "text": str(r["text"])} for r in rows if datetime.fromisoformat(str(r["at"]))]
        except (OSError, ValueError, TypeError, KeyError) as e:
            print(f"(your past dictations couldn't be read: {e})")

    def add(self, text: str):
        text = text.strip()
        if not self.keep or len(text) < 2 or without_secrets(text) != text:
            return
        with self._lock:
            self.items.append({"at": self.now().isoformat(timespec="seconds"), "text": text})
            self._save()

    def drop(self, concerns):
        """The user wants something forgotten."""
        with self._lock:
            kept = [i for i in self.items if not concerns(i["text"])]
            if len(kept) != len(self.items):
                self.items = kept
                self._save()

    def _save(self):
        since = (self.now() - timedelta(days=KEEP_DAYS)).isoformat()
        self.items = [i for i in self.items if i["at"] >= since][-self.keep:] if self.keep else []
        if not self.path:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            new = self.path.with_name(self.path.name + ".new")
            new.write_text(json.dumps(self.items, ensure_ascii=False), encoding="utf-8")
            new.replace(self.path)
        except OSError as e:
            print(f"(your past dictations couldn't be saved: {e})")

    # ---------- asked for ----------
    def handle(self, text: str) -> str | None:
        self.card = None
        t = _TAIL.sub("", normalize(text))
        with self._lock:
            if _CLEAR.fullmatch(t):
                n, self.items = len(self.items), []
                self._save()
                return f"Done, {self.user}. I've kept none of them." if n else f"There were none, {self.user}."
            if _SHOW.fullmatch(t):
                return self._show()
            for pattern, do in ((_COPY, self._copy), (_TYPE, self._type)):
                m = pattern.fullmatch(t)
                if m and (m["n2"] or m["n3"]) and self.now() - self._listed > THESE:
                    return None  # the second what?
                if m:
                    return self._one(_NTH[m["n"] or m["n2"] or m["n3"] or "last"], do)
        return None

    def _show(self) -> str:
        if not self.items:
            return self._none()
        latest, self._listed = self.items[::-1][:SHOWN], self.now()
        self.card = {"title": "Your dictations", "text": "\n\n".join(f"{i}. **{self._when(d['at'])}** {d['text']}" for i, d in enumerate(latest, 1))}
        if len(latest) == 1:
            return f"There's one, {self.user}, and it's on my screen. Say copy my last dictation to have it back."
        return f"Your last {len(latest)} are on my screen, {self.user}, the newest first. Say copy the second one, or type it."

    def _none(self) -> str:
        return f"I'm not keeping any, {self.user}: that's switched off in my settings." if not self.keep else f"I have no dictations of yours, {self.user}."

    def _one(self, n: int, do) -> str:
        if not self.items:
            return self._none()
        if n >= len(self.items):
            return f"I only have {len(self.items)}, {self.user}."
        try:
            return do(self.items[-1 - n]["text"])
        except ActionError as e:
            return str(e)

    def _copy(self, text: str) -> str:
        if not self.copy:
            return f"I can't reach the clipboard here, {self.user}."
        self.copy(text)
        return f"Copied, {self.user}."

    def _type(self, text: str) -> str:
        return (self.type(text) if self.type else f"I can't type here, {self.user}.") or "There you are."

    def _when(self, at: str) -> str:
        then, now = datetime.fromisoformat(at), self.now()
        days = (now.date() - then.date()).days
        clock = then.strftime("%I:%M %p").lstrip("0")
        return clock if not days else f"yesterday, {clock}" if days == 1 else f"{then:%A}, {clock}" if days < 7 else f"{then.day} {then:%B}, {clock}"
