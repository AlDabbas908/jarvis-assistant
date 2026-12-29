"""Learning a misheard person's name from one correction.

"Send our Berson an email." "I couldn't find Berson in your contacts." "No, Abbas." From then on
"our Berson" is Abbas. It happens on this PC with no model call. Jarvis learns only when

- the right name is someone in notes.md, contacts.md or Mac Contacts (or the user), and the wrong one isn't;
- something shows it was misheard, not a change of mind: nobody has that name in the contacts, the two
  sound alike, Jarvis had already guessed the right one, or the user says "I said Abbas".

What he learned is kept in the workspace and only ever changes speech, never typing. "No, I said Berson"
takes it back.
"""
from __future__ import annotations

import json
import re
import time
from collections import deque
from functools import cached_property
from pathlib import Path

from .notes import COMMON, PARTICLES, PLACES, TITLES, _letters, _similar

RECENT_SECONDS = 180  # how long after a request "no, Abbas" can be about a name in it
CLOSE = 0.72          # how near the right name has to be when it is a little misheard itself
SOUNDS_ALIKE = 0.55   # Amr and Omar 0.57, Hamad and Mohammed 0.62; Sara and Omar 0.5

_NO = r"no|nope|nah|naw|not that|wrong|sorry|wait|actually|(?:that's|it's) (?:wrong|not right)"
_FILLER = r"oh|uh+|um+|hey|jarvis|sir|well|yes|yeah|but|bro|man|okay|ok|hmm+"
_I_SAID = r"i (?:said|did say|was saying)|you misheard(?: me)?"
_NAMING = (rf"{_I_SAID}|i meant?|it's|it is|that's|(?:the|his|her|their) name(?: is|'s)|it should (?:be|say)|"
           r"the (?:first|second|third|last|other) one")
_IT = r"(?:send|make|address) (?:it|that)(?: to)?"
_SENDING = r"email|tell|message|text|ask|to|for|with"
_CORRECTS = re.compile(rf"^\W*(?P<lead>(?:(?:{_NO}|{_FILLER}|{_NAMING}|{_IT}|{_SENDING})\b[\s,.!:-]*)*)", re.I)
_NO_ONE = re.compile(r"(?:couldn't|can't|could not|cannot) (?:find|look for) (?P<a>[^.?!]+?) (?:in your contacts|in your WhatsApp|on Discord|yet)\b|"
                     r"don't (?:have|know|see) (?:an? |any |anyone (?:called|named) )?(?P<b>[A-Z][\w'-]+)")
_WHO = re.compile(r"\bwho(?:m|'s| is)?\b[^.?!]*\?|e-?mail address (?:for|of)\b[^.?!]*\?", re.I)  # "Who should I send it to?"
_GUESSED = re.compile(r"\b(?:did|do) you mean\b(.+)", re.I | re.S)
_WORD = r"[A-Z][A-Za-z\-]+"
_BEFORE_A_PERSON = re.compile(r"\b(?:send|e-?mail|message|text|tell|ask|call|ring|invite|to|with|did|does|has|from|about|and)\s+(?:our )?$", re.I)
_SOMEONE_ELSE = {"king", "queen", "prince", "princess", "sheikh", "sheik", "president", "saint", "san"}
# "a bus" is only a person where an email or a question would go to one.
_TO = r"\b(?:send|e-?mail|message|text|tell|ask|call|ring|invite|reply to|(?:e-?mail|message|text|note|invite|it|that) to)\s+"
_AFTER = r"(?=\s*(?:[.,;?!]|$)|\s+(?:an?|about|that|saying|and|to|if|for|when|what|i|i'm|we)\b)"


def _somebody_else(text: str, start: int, end: int) -> bool:
    """Whether the name at text[start:end] is part of a longer one: "Hamad Kareem", "King Hamad", "Mona Lisa"."""
    right = re.match(rf" ({_WORD})", text[end:])
    if right and _letters(right[1]) not in COMMON:
        return True
    left = re.search(r"(^|[.?!,] )?([\w'’-]+) $", text[:start])
    if not left:
        return False
    word = _letters(left[2])
    return word in _SOMEONE_ELSE or (left[1] is None and left[2][0].isupper() and word not in COMMON | TITLES)


class HeardNames:
    def __init__(self, path: Path | None, notes, me: str = "", contacts=None):
        """contacts: the people Jarvis can message (messages.py)."""
        self.path, self.notes, self.me, self.contacts = path, notes, me, contacts
        self.clock = time.time
        self.learned: dict[str, str] = {}  # what was heard -> who it was
        self.just_learned: dict[str, str] = {}  # what the request being answered taught
        self._recent: deque = deque(maxlen=3)  # (when, the request as heard, Jarvis's answer, who he wrote to)
        try:
            saved = json.loads(path.read_text(encoding="utf-8")) if path else {}
            self.learned = {str(k): str(v) for k, v in saved.items()} if isinstance(saved, dict) else {}
        except (OSError, ValueError):
            pass

    @cached_property
    def temporary(self) -> dict[str, str]:
        """Corrections learned from Mac Contacts alone, never written out."""
        return {}

    # ---------- using what was learned ----------
    def fix(self, text: str) -> str:
        """Speech recognition's text with the names learned so far put right."""
        if not (self.learned or self.temporary) or self._taken_back(text):
            return text
        for heard, meant in (self.learned | self.temporary).items():
            text = self._swap(text, heard, meant)
        return text

    def _swap(self, text: str, heard: str, meant: str) -> str:
        *lead, name = heard.split(" ", 1)
        if self._known(name if lead else heard):
            return text  # someone by that name is in the notes now
        if not heard.split()[-1][0].isupper():
            return re.sub(rf"({_TO}){re.escape(heard)}{_AFTER}", lambda m: m[1] + meant, text, flags=re.I)
        before = rf"(?:{re.escape(lead[0])} )?" if lead and lead[0][0].islower() else ""
        name = name if before else heard

        def put(m):
            if not m["name"][0].isupper():
                return m[0]
            left = re.search(r"([\w'’-]+) $", text[:m.start()])
            title = bool(left) and _letters(left[1]) in TITLES
            if _somebody_else(text, m.start(), m.end()) or (title and meant == self.me):
                return m[0]
            return meant.split(" ", 1)[1] if title and _letters(meant.split()[0]) in TITLES else meant
        return re.sub(rf"(?<![\w'’-])(?i:{before})(?P<name>(?i:{re.escape(name)}))(?![\w-])", put, text)

    # ---------- learning ----------
    def note(self, heard: str, reply: str, spoken: bool = True, to: str = ""):
        """A request was answered. heard: what speech recognition wrote, before any corrections.
        to: who the email Jarvis wrote for it is addressed to."""
        if spoken:
            self._recent.appendleft((self.clock(), heard.replace("’", "'"), reply.replace("’", "'"), to))
        else:
            self._recent.clear()

    def correct(self, text: str) -> str | None:
        """If `text` puts a name in the last request right, learn it and return what to say."""
        text, self.just_learned = text.replace("’", "'"), {}
        back = self._taken_back(text)
        if back:
            (self.temporary if back in self.temporary else self.learned).pop(back)
            self._save()
            return f"{back} it is. I won't change it again."
        meant, plain, said_so = self._right_name(text)
        if not meant:
            return None
        for at, heard, reply, to in self._recent:
            if self.clock() - at > RECENT_SECONDS:
                break
            wrong = self._wrong_name(heard, reply, meant, said_so or bool(set(meant.lower().split()) & set(re.findall(r"\w+", to.lower())))) if plain else None
            if wrong:
                for key in list(self.temporary):
                    if key.lower() == wrong.lower():
                        del self.temporary[key]
                if meant not in self._people(extra=False):
                    self.temporary[wrong] = meant
                    if len(self.temporary) > len(self.notes.for_speech()):
                        del self.temporary[next(iter(self.temporary))]
                else:
                    self.learned = {k: v for k, v in self.learned.items() if k.lower() != wrong.lower()} | {wrong: meant}
                self.just_learned = {wrong: meant}
                self._save()
                return f"{meant}. I'll know next time."
        return None

    def _people(self, extra=True) -> list[str]:
        """Every way the people Jarvis knows are called, longest first."""
        out = set()
        saved = [p.name for p in self.contacts.all()] if self.contacts else []
        if extra:
            saved.extend(getattr(self.notes, "for_speech", lambda: ())())
        for name in [*self.notes.names(), *saved, *([self.me] if self.me else [])]:
            core = [w for w in name.split() if _letters(w) not in TITLES]
            out |= {name, " ".join(core), *(w for w in core if len(_letters(w)) > 2 and w.lower() not in PARTICLES)}
            if core and _letters(name.split()[0]) in TITLES:
                out |= {f"{name.split()[0]} {w}" for w in (core[0], core[-1])}
        return sorted(filter(None, out), key=lambda n: (-len(n), n))

    def _known(self, name: str) -> bool:
        words = {_letters(w) for p in self._people() for w in p.split()}
        return all(_letters(w) in words for w in name.split())

    def _starts_with(self, text: str, names) -> str | None:
        return next((n for n in names if re.match(rf"{re.escape(n)}(?:'s)?(?![\w-])", text, re.I)), None)

    def _right_name(self, text: str) -> tuple[str | None, bool, bool]:
        """(the name a correction gives, whether it is plainly a correction, whether they say they said it)."""
        people = self._people()
        text = re.sub(rf"^(\W*(?:(?:{_NO}|{_FILLER})\b[\s,.!]*)*)not (?!that\b){_WORD}(?:'s)?[\s,.!-]+(?:but |it's )?", r"no, \1", text, flags=re.I)
        m = _CORRECTS.match(text)
        lead, rest = m["lead"], text[m.end():]
        name = self._starts_with(rest, people)
        if not name and self._recent and _NO_ONE.search(self._recent[0][2]):  # "Abbaaz!", when he asked who it was
            m = re.match(_WORD, rest)
            near = max((p for p in people if m and p[0].lower() == m[0][0].lower() and abs(len(p) - len(m[0])) < 2), key=lambda p: _similar(m[0], p), default=None)
            if near and _similar(m[0], near) >= CLOSE:
                name, rest = near, near + rest[m.end():]
        if not name or re.search(r"\binstead\b", rest, re.I):  # "Sara instead" is a change of mind
            return None, False, False
        left = rest[len(name):]
        if re.match(r"(?:'s)?,? not\b", left):
            plain = True
        else:
            for n in (name, *people):
                left = re.sub(rf"\b{re.escape(n)}(?:'s)?(?![\w-])", "", left, flags=re.I)
            alone = not re.search(r"\w", re.sub(rf"\b(?:{_FILLER}|please)\b", "", left, flags=re.I)) and \
                not re.search(rf"\b(?:{_SENDING})\b", lead, re.I)
            plain = alone or bool(re.search(rf"\b(?:{_NO}|{_NAMING}|{_IT})\b", lead, re.I))
        return name, plain, bool(re.search(rf"\b(?:{_I_SAID})\b", lead, re.I))

    def _wrong_name(self, heard: str, reply: str, meant: str, said_so: bool) -> str | None:
        """The words in `heard` that should have been `meant`, or None if it doesn't look misheard."""
        no_one = _NO_ONE.search(reply)
        if no_one and meant != self.me:  # "No, Mohammed's" is about something of his own
            missing = (no_one["a"] or no_one["b"]).strip()
            m = re.search(rf"\b(?:(our|an?) )?({re.escape(re.sub(r'^(?:an?|our) ', '', missing, flags=re.I))})\b(?!@)", heard, re.I)
            if m and not self._known(m[2]):
                if m[2][0].isupper():
                    lead = m[1] if m[1] and m[1].lower() == "our" else ""
                    return f"{lead.lower()} {m[2]}".strip()
                if m[1] and " " not in m[2]:
                    return f"{m[1].lower()} {m[2]}"  # "a bus", but not "the teacher"
                return None
        found = [m for m in re.finditer(_WORD, heard) if self._could_be_a_name(m[0]) and not _somebody_else(heard, m.start(), m.end())]
        if not found:
            return None
        said = " ".join(w for w in meant.split() if _letters(w) not in TITLES)

        def alike(m):
            return max(_similar(m[0], w) for w in (said, *said.split()))
        best = max(found, key=alike)
        lead = re.search(r"\b(our) $", heard[:best.start()], re.I)
        whole = f"{lead[1].lower()} {best[0]}" if lead else best[0]  # "our Berson" is all of it
        if alike(best) >= SOUNDS_ALIKE:
            return whole
        guess = _GUESSED.search(reply)
        if len(found) == 1 and guess and re.search(rf"\b{re.escape(meant)}\b", guess[1], re.I) and \
                not re.sub(rf"\b(?:{_FILLER})\b|\W", "", heard.replace(best[0], ""), flags=re.I):
            return whole  # only a name was said, and it was the one Jarvis guessed
        if (said_so or _WHO.search(reply)) and len(found) == 1 and (_BEFORE_A_PERSON.search(heard[:best.start()]) or heard[best.end():].startswith("'s")):
            return whole
        return None

    def _could_be_a_name(self, word: str) -> bool:
        w = _letters(word)
        return len(w) > 2 and w not in COMMON | PLACES | TITLES and not self._known(word) \
            and w not in {_letters(k) for k in getattr(self.notes, "_keep", [])}

    def _taken_back(self, text: str) -> str | None:
        """The name to forget, when `text` is "no, I said Hamad" straight after Hamad was changed."""
        if not (self._recent and (self.learned or self.temporary)) or self.clock() - self._recent[0][0] > RECENT_SECONDS:
            return None
        before = self._recent[0][1]
        changed = [k for k, v in (self.learned | self.temporary).items() if self._swap(before, k, v) != before]
        m = _CORRECTS.match(text)
        if not re.search(rf"\b(?:{_NO}|{_I_SAID}|i meant?)\b", m["lead"], re.I):
            return None
        return self._starts_with(text[m.end():], changed)

    def _save(self):
        if not self.path:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.learned, indent=1, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass  # still remembered until he's closed


def make_heard_names(cfg, notes, keep: bool = True, contacts=None) -> HeardNames | None:
    """None without notes, or when `name_correction` is 0. keep: save what is learned."""
    if notes is None or float(cfg.raw.get("name_correction", 0.8) or 0) <= 0:
        return None
    folder = cfg.path(cfg.codex.get("workspace", "./workspace"))
    return HeardNames(folder / ".jarvis_heard_names.json" if keep else None, notes,
                      me=str(cfg.raw.get("user_real_name") or ""), contacts=contacts)
