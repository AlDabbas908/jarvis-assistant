"""Hearing a name at the start or the end of what was said: "Hey Nova, open Spotify", "Edith, are you there?", "thanks, Nova".

For whoever goes by a name that is mostly somebody's (own_character.py, edith.py). Friday is a day and Ultron a film, so those two
have ways of their own (friday.py, ultron.py).
"""
from __future__ import annotations

import re

from . import known_as, ultron

_GREETS = ("hey", "hi", "hello", "yo")
_NO_CALL = ("ok", "okay", "thanks", "thank you", "good night")
# said right after the name, these are for it, comma or not: "Nova stop"
_SHORT = re.compile(r"\W*(?:please )?(?:stop(?: it| that| talking)?|wait|hold on|cancel(?: that| it)?|be quiet|quiet|shut up|shush|hush|never ?mind|forget it|yes|yeah|yep|no|nope|enough|that's enough)(?: please)?\W*", re.I)
_BYES = r"(?:thanks|thank you|good ?night|goodbye|bye|see you|well done|good job|stop|good (?:morning|afternoon|evening)|how are you|shut up|be quiet|never mind)"


class ByName:
    def __init__(self, name: str):
        self.name = name
        self.everyday = name.lower() in known_as.EVERYDAY
        self.people = lambda: ()  # names of people the user knows
        self._name = r"[\s-]+".join(re.escape(w) for w in re.split(r"[\s-]+", name.lower()))
        self._start = re.compile(rf"^\W*(?:(?P<hi>hey|hi|hello|yo|ok|okay|thanks|thank you|good (?:morning|evening|afternoon|night))\b\W*)?{self._name}\b(?!['\u2019]s\b)(?P<stop>[,.!?:;]*)\s*(?P<rest>.*)$", re.I | re.S)
        self._end = re.compile(rf"^(?P<rest>.*\w.*?)(?P<comma>\s*,)?\s*\b{self._name}(?P<stop>\W*)$", re.I | re.S)

    @property
    def pattern(self) -> str:
        """The name in small letters, for switching.Names."""
        return self._name

    def spelt(self, text: str) -> str:
        """With the name as it is written, where speech recognition nearly had it and only a name fits: "Hey Noba", "switch to Knova"."""
        def near(m):
            if any(m["name"].lower() in (p.lower(), *p.lower().split()) for p in self.people()):
                return m[0]  # somebody they know
            return m["before"] + self.name + m["after"] if m["name"].lower() not in known_as.WORDS and m["name"].lower() not in (*known_as.TAKEN, "jarvis") and _similar(m["name"], self.name) >= 0.74 else m[0]
        if re.search(rf"\b{self._name}\b", text, re.I) or not text:
            return text
        n = len(self.name.replace("-", " ").split())
        word = rf"(?P<name>[^\W\d_][\w'-]*(?:\s+[^\W\d_][\w'-]*){{{n - 1}}})"
        text = re.sub(rf"^(?P<before>\W*(?:hey|yo)\W+){word}(?P<after>\b.*)$", near, text, count=1, flags=re.I | re.S)
        return re.sub(rf"(?P<before>\b(?:(?:switch|swap|change)(?: back| over)* to|bring back|wake up|always be|hand (?:it )?over to)\s+){word}(?P<after>\W*)$", near, text, count=1, flags=re.I)

    def opens(self, text: str) -> bool:
        return bool(self._start.match(text))

    def _to_it(self, m) -> bool:
        """Whether what comes after its name is a request. A name that is a word as well needs a "hey", or a stop after it."""
        if m["hi"] and m["hi"].lower() in _GREETS:
            return not re.match(ultron._ABOUT, m["rest"], re.I) or bool(m["stop"])
        if m["stop"]:
            return "," in m["stop"] or not self.everyday
        return not self.everyday and bool(re.match(ultron._ASKS, m["rest"], re.I))

    def calls(self, text: str, here: bool) -> str:
        """As ultron.calls."""
        m = self._start.match(self.spelt(text))
        if not m or (m["hi"] or "").lower() in _NO_CALL:
            return ""
        if not m["rest"].strip():
            if self.everyday and not m["hi"]:
                return ""
            return "greeted" if not here or (m["hi"] or "").lower().startswith("good") else "name"
        if not self._to_it(m):
            return ""
        return "asked" if here else "greeted"

    def called_with(self, text: str) -> str | None:
        """ "Hey Nova, open Spotify" -> "open Spotify"."""
        m = self._start.match(self.spelt(text))
        if not m or (m["hi"] or "").lower() in _NO_CALL or not self._to_it(m) or not re.search(r"\w", m["rest"]) or ultron._LEAVING.match(m["rest"]):
            return None
        return m["rest"]

    def comes(self, t: str) -> bool:
        """Whether `t` (switching.plain) only greets it: "hey Nova", "good morning Nova", "Nova, are you there"."""
        return bool(re.fullmatch(rf"(?:hey|hi|hello|yo|good (?:morning|evening|afternoon)) {self._name}(?: (?:are you (?:there|awake)|how are you))?|{self._name} are you (?:there|awake)", t))

    def clean(self, text: str) -> str:
        """`text` without its name where it only calls it."""
        text = self.spelt(text)
        m = self._start.match(text)
        if m:
            hi = (m["hi"] or "").lower()
            if not m["rest"].strip():
                return text if hi.startswith("ok") else "" if hi in ("", *_GREETS) else m["hi"] + re.sub(r"[^.!?]", "", m["stop"])
            if hi.startswith(("thank", "good")):
                return f"{m['hi']}, {m['rest']}"
            return m["rest"] if self._to_it(m) or hi.startswith("ok") or _SHORT.fullmatch(m["rest"]) else text
        m = self._end.match(text)
        if m and (m["comma"] or not self.everyday and re.fullmatch(rf"\W*(?:(?:ok|okay|no|yes|right)\W+)?{_BYES}\W*", m["rest"], re.I)):
            return m["rest"].rstrip() + re.sub(r"[^.!?]", "", m["stop"])
        return text


def _similar(heard: str, name: str) -> float:
    from .notes import _similar as alike

    return alike(heard, name)
