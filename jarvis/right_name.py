"""Which Omar, when there are two: he asks once, and then remembers whom you mean.

"Message Omar that I'm late." "Which Omar: Omar Haddad or Omar Khalil?" "Haddad." From then on "Omar" on WhatsApp is Omar Haddad.

- It is kept for that name and that way of sending (WhatsApp, Discord, email), in the workspace on this computer, and is never put in a prompt.
- Nothing is sent on the strength of it: "Shall I send it?" still says the whole name, and is asked even where he may otherwise send without asking.
- He asks again when somebody fits the name who wasn't there the last time, or when the one he remembers doesn't fit it any more.
- "The other Omar" goes to the other one instead, which is asked about afresh, and is whom he remembers from then on.
"""
from __future__ import annotations

import json
import re
import threading
from pathlib import Path

_ANYONE = ("one", "guy", "person", "contact", "man", "girl", "boy", "woman")
MOST = 200  # names kept, the ones chosen last

_FIRST = r"(?:(?:no|nope|nah|sorry|wait|oh|actually|not (?:him|her|them|that one|that (?P<not>[\w'-]+))|i (?:meant?|said)|make (?:it|that)|(?:send|write) (?:it |that )?(?:to|for)|it's|its|it is|to|for|and|but)\b[\s,.!-]*)*"
_OTHER = re.compile(rf"{_FIRST}(?:to )?the other (?P<who>one|guy|person|contact|[\w'-]+(?: (?!(?:please|instead|sir|jarvis)\b)[\w'-]+)?)(?: (?:please|instead|sir|jarvis))*", re.I)
_LEAD = re.compile(rf"(?P<lead>{_FIRST})(?P<who>.+?)(?: (?:please|instead|sir|jarvis))*", re.I)
_MEANS = re.compile(r"(?:(?:from now on|remember(?: that)?)[, ]+)?(?:when(?:ever)? i (?:say|tell you)|by) (?P<who>[\w'-]+)(?: on (?:whats ?app|discord))?,? i(?: always)? mean (?P<name>[\w'-]+(?: [\w'-]+){1,3})(?: from now on)?", re.I)
_FORGET = re.compile(r"forget (?:which|who|whom) (?P<who>[\w'-]+) (?:i mean(?:t)?|is|it is)", re.I)


def _plain(text: str) -> str:
    return " ".join(re.sub(r"[.!?]+$", "", text.replace("’", "'").strip()).split())


def the_other(who: str) -> str:
    """The name in "the other Omar", or ""."""
    m = re.fullmatch(r"(?:the|my) other (?P<who>.+)", who.strip(), re.I)
    return m["who"].strip() if m and m["who"].strip().lower() not in _ANYONE else ""


def other_said(text: str) -> str | None:
    """What follows "no, the other ...": a name, or "" for "the other one". None if that isn't what is said."""
    m = _OTHER.fullmatch(_plain(text))
    return None if not m else "" if m["who"].lower() in _ANYONE else m["who"]


def taught(text: str) -> tuple[str, str] | None:
    """(Omar, Omar Haddad) in "when I say Omar, I mean Omar Haddad", (Omar, "") in "forget which Omar I mean", or None."""
    t = _plain(text)
    if m := _FORGET.fullmatch(t):
        return m["who"], ""
    m = _MEANS.fullmatch(t)
    return (m["who"], m["name"]) if m and _key(m["who"]) in _key(m["name"]).split() else None


def named_instead(text: str, names: list[str], now: int) -> int | None:
    """Which of `names` "no, Omar Khalil" or "I meant Khalil" gives in place of the one at `now`, or None. Nothing else may be said."""
    from .messages import _words

    m = _LEAD.fullmatch(_plain(text))
    said = set(_words(m["who"])) if m else set()
    fits = [i for i, n in enumerate(names) if said and said <= set(_words(n))]
    return fits[0] if len(fits) == 1 and fits[0] != now else None


def _key(name: str) -> str:
    from .messages import _fold

    return _fold(name)


class RightNames:
    """The people a name fits are given as lists of all that tells one of them from the others: names, a number, an address."""

    def __init__(self, path: Path | None = None):
        self.path, self._lock = path, threading.RLock()
        self.kept: dict[str, dict] = {}  # "whatsapp omar" -> {"way", "said", "name", "ids", "among"}
        try:
            saved = json.loads(path.read_text(encoding="utf-8")) if path else {}
            self.kept = {str(k): v for k, v in saved.items() if isinstance(v, dict) and all(isinstance(v.get(x), t) for x, t in
                         (("way", str), ("said", str), ("name", str), ("ids", list), ("among", list)))} if isinstance(saved, dict) else {}
        except (OSError, ValueError):
            pass

    def best(self, way: str, who: str, people: list[list[str]]) -> int | None:
        """Which of these is meant by `who`, if the user has said so when he could choose from all of them."""
        with self._lock:
            k = self.kept.get(f"{way} {_key(who)}")
            if not k:
                return None
            ids = [{_key(x) for x in p if x} for p in people]
            fits = [i for i, p in enumerate(ids) if p & set(k["ids"])]
            return fits[0] if len(fits) == 1 and (k["among"] == ["*"] or all(p & set(k["among"]) for p in ids)) else None

    def learn(self, way: str, who: str, people: list[list[str]], i: int, name: str):
        with self._lock:
            key, old = f"{way} {_key(who)}", self.kept.pop(f"{way} {_key(who)}", None)
            among = {_key(x) for p in people for x in p if x} | set(old["among"] if old else ())
            self.kept[key] = {"way": way, "said": who, "name": name, "ids": sorted({_key(x) for x in people[i] if x}), "among": sorted(among - {"*"})}
            self._save()

    def mean(self, who: str, name: str):
        """ "When I say Omar, I mean Omar Haddad": whoever else there is, and however it is sent."""
        with self._lock:
            for way in ("whatsapp", "discord", "email"):
                self.kept.pop(f"{way} {_key(who)}", None)
                self.kept[f"{way} {_key(who)}"] = {"way": way, "said": who, "name": name, "ids": [_key(name)], "among": ["*"]}
            self._save()

    def forget(self, who: str) -> bool:
        with self._lock:
            gone = [k for k in self.kept if k.split(" ", 1)[1] == _key(who)]
            self.drop(gone)
            return bool(gone)

    def drop(self, keys):
        with self._lock:
            self.kept = {k: v for k, v in self.kept.items() if k not in set(keys)}
            self._save()

    def _save(self):
        self.kept = dict(list(self.kept.items())[-MOST:])
        if not self.path:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            new = self.path.with_suffix(".tmp")
            new.write_text(json.dumps(self.kept, indent=1, ensure_ascii=False), encoding="utf-8")
            new.replace(self.path)
        except OSError:
            pass  # still remembered until he's closed
