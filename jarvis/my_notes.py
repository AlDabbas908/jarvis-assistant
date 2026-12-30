"""The user's own notes, taken by voice: "note this down: bring the poster board", then "read my notes",
"what did I note down about the poster?", "add two colours to that note", "delete my last note".

They are one plain text file, `My notes.txt` in Documents\\Jarvis notes (or `my_notes: folder:`), which the user can read and
change by hand: it is read again before every use, and only the note meant is ever changed. No model is involved,
and nothing here goes into a prompt.

Two neighbours sound alike. "Remember that ..." is something for Jarvis to know (notes.py, memory.py), and "my notes on
enzymes" are school notes (vault_answers.py), which are shared with classmates: spoken notes are never put in a vault.
"""
from __future__ import annotations

import os
import re
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from .actions.pc import ActionError
from .conversation import unkept
from .actions.runner import confirm_reply
from .mac import IS_MAC
from .memory import _ASKING, _TELLING, _about
from .personality import normalize

FILE = "My notes.txt"
INTRO = ("Your notes, as you told them to Jarvis. You can change them here too: each one starts with its date and time "
         "in square brackets, and the words come after it.")
WAIT_SECONDS = 75     # for the words, after "take a note"
CHOOSE_SECONDS = 60   # for "which one?" and "all of them?"
THAT_SECONDS = 600    # how long "that note" is the one just talked about
SPOKEN = 5            # notes read out in one go

_STAMP = re.compile(r"^\[(\d{4}-\d\d-\d\d \d\d:\d\d(?::\d\d)?)\][ \t]*(.*)$")
_DAYS = "monday tuesday wednesday thursday friday saturday sunday".split()

# ---------- what is said. These look at the words as they were heard, since a note keeps its capitals and commas ----------
_LEAD = re.compile(r"^\W*(?:(?:hey|ok|okay|so|um|uh|well|and|also|now|please|jarvis|sir|quickly|just|can you|could you|would you|will you|"
                   r"i want you to|i'd like you to|i want to|i'd like to|i need to|let me|let's)\b[\s,.]*)+", re.I)
_TAIL = re.compile(r"(?:[\s,.]+(?:please|jarvis|sir|for me|thanks|thank you))+[\s.!?]*$", re.I)
_SAYING = r"(?:\s*[,:;.\-–—]+\s*(?:that\s+)?|\s+(?:saying(?: that)?|that says|which says|that)\s*[,:]?\s+)"  # between "a note" and its words
_ME = r"(?: (?:for me|for myself|to self|to myself|real quick|quickly))?"
_NOTE = r"(?:(?:a|an|another|one more|the following|this) )?(?:(?:new|quick|short|little|voice) )*note"

_ASK = re.compile(rf"(?:(?:note|jot|write|take|get) this down|(?:make|take|add|create|start|write|leave|save|do)(?: me)? {_NOTE}|(?:new|another|quick) note|"
                  rf"(?:note|jot|write) (?:something|a few things) down|add (?:something|a note) to my notes){_ME}", re.I)
_LAST_SAID = re.compile(r"(?:note|jot|write|take|get) (?:that|it) down|(?:make|take) a note of (?:that|this|it)|note (?:that|it)|"
                        r"(?:add|put|save|write|stick) (?:that|this|it) (?:to|in|into|down in) my notes|(?:save|keep|make) (?:that|this|it) (?:as )?a note", re.I)
_TAKE = (
    re.compile(rf"(?:(?:note|jot|write|take|get) (?:this|that|it) down|note this|(?:add|put|save|write) this (?:to|in|into|down in) my notes){_ME}{_SAYING}(?P<body>.+)", re.I | re.S),
    re.compile(rf"(?:note|jot|write|take|get) this down{_ME}\s+(?P<body>.+)", re.I | re.S),  # the comma isn't always heard
    re.compile(rf"(?:note|jot) down{_ME}(?:{_SAYING}|\s+)(?P<body>.+)", re.I | re.S),
    re.compile(r"write down (?:that\s+|[:,]\s*)(?P<body>.+)", re.I | re.S),
    re.compile(r"note(?: that\s+|\s*[:,]\s*(?:that\s+)?)(?P<body>.+)", re.I | re.S),
    re.compile(r"note to (?:self|myself)(?:\s*[:,.\-–—]+\s*|\s+)(?:that\s+)?(?P<body>.+)", re.I | re.S),
    re.compile(rf"(?:(?:make|take|add|create|start|write|leave|save|do)(?: me)? {_NOTE}|(?:new|another|quick) note){_ME}{_SAYING}(?P<body>.+)", re.I | re.S),
    re.compile(rf"(?:make|take|add|create|keep)(?: me)? {_NOTE}{_ME} (?P<how>to|about|of|on|for|called|titled|named) (?P<body>.+)", re.I | re.S),
    re.compile(r"(?:add|put|write|stick) (?P<body>.+?) (?:to|in|into|on|down in) my notes", re.I | re.S),
    re.compile(rf"(?:add|put|write) (?:in|to|into) my notes(?:{_SAYING}|\s+)(?P<body>.+)", re.I | re.S),
)
# "Make a note in my calendar", "add a note to the email": not one of these.
_ELSEWHERE = re.compile(r"(?:(?:the|my|this|that|his|her|their|our|your)\b(?! (?:self|myself))|(?:mr|mrs|ms|miss|dr)\b)", re.I)
_PLACES = re.compile(r"(?:in|on|with|for|under|from|into) (?:(?:the|my|this|that|our|his|her) )?(?:[\w']+ ){0,3}?"
                     r"(?:calendar|e-?mail|event|appointment|word|document|file|pdf|vault|obsidian|onenote|screen|display|whatsapp|discord|chat|draft|spreadsheet)\b", re.I)
_WHO_IS = re.compile(r"(?:(?:mr|mrs|ms|miss|dr|mister)\.? )?[\w'-]+(?: [\w'-]+){0,3} is (?:my|our) \w+(?: \w+){0,3}", re.I)  # for Jarvis to know (notes.py)
_REQUEST = re.compile(r"(?:what|who|how|why|where|which|whatever|when)\b", re.I)  # "note down what Omar said": he has to find that out first
_NEVER_MIND = re.compile(r"(?:no |oh |actually |sorry )*(?:never ?mind|cancel(?: (?:that|it|the note))?|forget (?:it|that|about it)|nothing|stop|don't|leave it|no|nope|no thanks|scrap (?:that|it))(?: (?:then|please|jarvis|sir|now))*")

_THIS_ONE = r"(?:that|this|the) (?:last |latest |new )?note(?: (?:you|i|we) (?:just )?(?:made|took|saved|wrote|added))?"
_NEWEST = r"(?:my|the) (?:very )?(?:last|latest|newest|most recent) (?:note|one)"
_ON = r"(?:the|my|that|a|any) notes? (?:(?:i (?:made|took|have|saved|wrote) )?(?:about|on|for|with|of|mentioning)|(?:that|which) (?:says?|mentions?|is about)|saying)"
_WHICH = rf"(?:(?P<this>{_THIS_ONE})|(?P<newest>{_NEWEST})|{_ON} (?P<what>.+?)|(?:the|my) (?P<named>(?!(?:last|latest|newest|new|sticky|school)\b)(?:[\w'-]+ ){{0,3}}?[\w'-]+) note|(?P<it>it|that))"
_BACK = r"(?: (?:back|out|aloud|out loud|again|to me|back to me|please))*"

_READ_ALL = re.compile(rf"(?:read|show|list|tell|give|go through|go over)(?: me)?(?: out)? (?:all (?:of )?)?(?P<own>my (?:own )?(?:spoken |voice )?notes){_BACK}|(?:what are|what's in|what is in|what's on) (?:all (?:of )?)?my (?:spoken |voice )?notes|"
                       r"(?:what|which) notes (?:do i have|have i got|are there)|how many notes (?:do i have|have i got|are there)|(?:do i have|have i got) any notes")
_READ_ONE = re.compile(rf"(?:(?:read|show|tell|give|find|get|play)(?: me)?(?: out| back)?|what (?:was|is|does)|what's|do i have|have i got|is there|where is|where's) {_WHICH}(?: say)?{_BACK}")
_DID_I = re.compile(r"what (?:(?:did|have) i (?:just )?(?:(?:tell|told|ask|asked) you to )?(?:note|noted|jot|jotted|write|written)(?: down)?|notes (?:did|have) i (?:just )?(?:take|taken|make|made|write|written|save|saved)(?: down)?)(?: (?:in|on) my notes)?(?: (?:about|on|for|regarding) (?P<what>.+?))?(?: (?P<when>today|yesterday|this week|last week|"
                    rf"(?:on )?(?:last )?(?:{'|'.join(_DAYS)})))?|did i (?:note|jot|write)(?: down)? (?:anything|something) (?:down )?(?:about|on|for) (?P<what2>.+)|(?:(?:read|show|find|tell)(?: me)? )?my notes from (?P<when2>today|yesterday|this week|last week|(?:last )?(?:{'|'.join(_DAYS)}))")
_SEARCH = re.compile(r"(?:(?:search|look (?:in|through)|check) my notes for|what do my notes say (?:about|on)|what(?:'s| is| do i have| have i got) in my notes (?:about|on|for)|"
                     r"(?:which|what) (?:of my )?notes (?:do i have |have i got )?(?:mentions?|about|on|are about)|do my notes (?:mention|say anything about)) (?P<what>.+)")
_MORE = re.compile(r"(?:and )?(?:what else|anything else|the rest|go on|more|next|the others|keep going|carry on)")
_OPEN = re.compile(r"(?:open|bring up|pull up) (?:up )?(?:my |the )?(?:(?P<own>notes)|(?:own |spoken |voice )?notes (?:file|document)|(?:spoken|voice|own) notes)")
_DELETE = r"(?:delete|remove|erase|scrap|get rid of|throw away|throw out|bin|forget|cancel)"
_DELETE_ALL = re.compile(rf"(?:{_DELETE}|clear|wipe)(?: out)? (?:all (?:of )?)?my (?:spoken |voice )?notes|(?:{_DELETE}|clear|wipe) (?:all|every) (?:the |of the )?notes?")
_DELETE_ONE = re.compile(rf"{_DELETE} {_WHICH}")
_PICK = re.compile(r"(?:(?:the|number) )?(?:(?P<n>first|second|third|fourth|fifth|one|two|three|four|five|1|2|3|4|5)|(?P<newest>latest|newest|most recent|last)|(?P<oldest>oldest))(?: one| note)?|(?P<all>all(?: of (?:them|those))?|both(?: of them)?|(?:all )?(?:two|three|four|five) of them)")
_NTH = {w: i for i, pair in enumerate((("first", "one", "1"), ("second", "two", "2"), ("third", "three", "3"), ("fourth", "four", "4"), ("fifth", "five", "5"))) for w in pair}

_FLAGS = re.I | re.S
_CHANGE = re.compile(rf"(?:change|edit|update|correct|fix|rewrite) {_WHICH}(?P<to> (?:to say|to|so (?:that )?it says|say)[\s:,]+(?P<body>.+))?", _FLAGS)
_MAKE_SAY = re.compile(rf"(?:make|have) {_WHICH} say[\s:,]+(?P<body>.+)", _FLAGS)
_SWAP = re.compile(rf"(?:in {_WHICH}[\s,]+)?(?:change|replace|swap) (?P<old>.+?) (?:to|with|for|into) (?P<new>.+?)", _FLAGS)
_SWAP_IN = re.compile(rf"(?:change|replace|swap) (?P<old>.+?) (?:to|with|for|into) (?P<new>.+) in {_WHICH}", _FLAGS)
_ADD = re.compile(rf"add (?P<body>.+?) (?:to|onto|on) {_WHICH}", _FLAGS)
_ADD_TO = re.compile(rf"add (?:to|onto) {_WHICH}(?:{_SAYING}|\s+)(?P<body>.+)|add (?:something )?to (?P<bare>{_THIS_ONE}|{_NEWEST})", _FLAGS)


@dataclass
class Note:
    at: str     # "2026-12-23 04:51:07", and what tells it from the others
    text: str
    restored: bool = False

    def spoken(self, words):
        return unkept(words) if self.restored else words

    @property
    def when(self) -> datetime | None:
        try:
            return datetime.fromisoformat(self.at.partition("#")[0])
        except ValueError:
            return None


def read_file(raw: str) -> tuple[str, list[Note]]:
    """(what stands before the first note, the notes in the order they are in)."""
    top, notes, seen = [], [], set()
    for line in raw.splitlines():
        m = _STAMP.match(line)
        if m:
            at, n = m[1], 2
            while at in seen:  # the same time twice, put there by hand
                at, n = f"{m[1]}#{n}", n + 1
            seen.add(at)
            restored = m[2] == "[from backup]"
            notes.append(Note(at, "" if restored else m[2], restored))
        elif notes:
            notes[-1].text += "\n" + line
        else:
            top.append(line)
    for n in notes:
        n.text = n.text.strip()
    return "\n".join(top).strip(), notes


def as_file(top: str, notes: list[Note]) -> str:
    return "\n\n".join([top or INTRO, *(f"[{n.at.partition('#')[0]}]{' [from backup]' if n.restored else ''}\n{n.text}" for n in notes)]) + "\n"


def tidy(said: str) -> str:
    """The words of a note, as they are written down."""
    t = re.sub(r"\s+", " ", said).strip(" ,;:-–—")
    if t.endswith(".") and not re.search(r"[.!?]\s", t) and not re.search(r"\b(?:[a-z]\.[a-z]|etc|[ap]\.m)\.$", t, re.I):
        t = t[:-1].rstrip()  # one sentence, or half of one
    return t[:1].upper() + t[1:]


def _said(text: str) -> str:
    t = _LEAD.sub("", text.replace("’", "'").strip())
    return re.sub(r"[\s.!?]+$", "", _TAIL.sub("", t))


def _short(text: str, most: int = 14) -> str:
    words = text.split()
    return " ".join(words) if len(words) <= most else " ".join(words[:most]).rstrip(",;:.") + "..."


def _own_words(said: str, answered: str) -> bool:
    """After an exchange, whether "note that down" means what the user said, and not the answer."""
    words = normalize(said.replace("’", "'")).split()
    return len(words) > 3 and "?" not in said and words[0] not in _ASKING | _TELLING or not answered


class MyNotes:
    def __init__(self, path: Path, user: str = "sir", start=None, now=datetime.now, clock=time.monotonic):
        """start(target) opens a file in its own program."""
        self.path, self.user, self.start, self.now, self.clock = Path(path), user, start, now, clock
        self.school = None                # whether the school notes cover something, which then go first ("what do my notes say about ...?"). Set by Brain
        self.card: dict | None = None     # for the display, along with what handle() returned
        self._lock = threading.RLock()
        self._waiting: tuple | None = None  # (until when, what the next words are for, which note)
        self._choice: tuple | None = None   # (until when, the notes, what to do with the one picked)
        self._this, self._this_at = "", 0.0  # "that note", and when it was talked about
        self._turn = ""                   # the last thing said here, so "it" can mean the note
        self._rest: list[Note] = []

    # ---------- the file ----------
    def load(self) -> tuple[str, list[Note]]:
        try:
            raw = self.path.read_bytes()
        except FileNotFoundError:
            return "", []
        except OSError as e:
            raise ActionError(f"I couldn't read your notes file: {e.strerror or e}.") from e
        try:
            return read_file(raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"))
        except UnicodeDecodeError as e:  # never written over: it may be all they have
            raise ActionError("Your notes file isn't plain text any more, so I've left it alone. Save it as UTF-8 text and I can use it again.") from e

    def _write(self, top: str, notes: list[Note]):
        new = self.path.with_name(self.path.name + ".new")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            new.write_text(as_file(top, notes), encoding="utf-8")
            os.replace(new, self.path)  # swapped in whole, so a crash half-way loses nothing
        except OSError as e:
            raise ActionError(f"I couldn't write to your notes file, so nothing was changed: {e.strerror or e}.") from e

    def notes(self) -> list[Note]:
        """Newest first."""
        there = self.load()[1]
        return [n for _, n in sorted(enumerate(there), key=lambda x: (x[1].when or datetime.min, x[0]), reverse=True)]

    def snapshot(self) -> dict[str, str]:
        """For deeds.py, which tells from it what a request changed."""
        return {n.at: n.text for n in self.load()[1]}

    def put(self, at: str, text: str | None, *, restored=False):
        """Make one note say this, bring it back, or take it out."""
        with self._lock:
            top, notes = self.load()
            found = next((n for n in notes if n.at == at), None)
            if text is None:
                notes = [n for n in notes if n is not found]
            elif found:
                found.text = text
                found.restored |= restored
            else:
                new = Note(at, text, restored)
                i = next((i for i, n in enumerate(notes) if n.when and new.when and n.when > new.when), len(notes))
                notes.insert(i, new)
            self._write(top, notes)

    def _save(self, text: str) -> Note:
        with self._lock:
            there, at = self.snapshot(), self.now().replace(microsecond=0)
            while f"{at:%Y-%m-%d %H:%M:%S}" in there:
                at += timedelta(seconds=1)
            note = Note(f"{at:%Y-%m-%d %H:%M:%S}", text)
            self.put(note.at, text)
        return self._about(note)

    def _about(self, note: Note) -> Note:
        self._this, self._this_at = note.at, self.clock()
        return note

    # ---------- finding one ----------
    def _find(self, what: str) -> list[Note]:
        """The notes with every word of `what` in them that matters, newest first."""
        words = _about(re.sub(r"^(?:the|my|a|an) ", "", what.strip(" .,?!\"'")))
        return [n for n in self.notes() if words and words <= _about(n.text)]

    def _that(self) -> list[Note]:
        there = self.notes()
        if self._this and self.clock() - self._this_at < THAT_SECONDS:
            return [n for n in there if n.at == self._this]
        return there[:1]

    def _which(self, m: re.Match, history) -> list[Note] | None:
        """The notes a match of _WHICH means. None if "it" isn't about a note."""
        g = m.groupdict()
        if g.get("it"):
            return self._that() if self._straight_after(history) and self._this else None
        if g.get("this"):
            return self._that()
        if g.get("newest"):
            return self.notes()[:1]
        if g.get("named"):  # "the milk note", unless none is about that: it may be some other kind
            return self._find(g["named"]) or None
        return self._find(g["what"]) if g.get("what") else []

    def _straight_after(self, history) -> bool:
        return bool(self._turn) and bool(history) and history[-1][0] == self._turn and self.clock() - self._this_at < THAT_SECONDS

    # ---------- talking about them ----------
    @property
    def waiting(self) -> bool:
        """Whether the next thing said is a note's words, or picks one."""
        return any(w and self.clock() < w[0] for w in (self._waiting, self._choice))

    def decline(self) -> str | None:
        """ "Never mind" to the words or the choice he is waiting for."""
        was, self._waiting, self._choice = self.waiting, None, None
        return f"Very good, {self.user}. I've left your notes as they are." if was else None

    def handle(self, text: str, history=()) -> str | None:
        """What to say if `text` is a note or about them, else None."""
        self.card = None
        with self._lock:
            try:
                said = self._handle(text, history)
            except ActionError as e:
                said = str(e)
            if said is not None:
                self._turn = text
                self._this_at = self.clock() if self._this else 0.0
            return said

    def _handle(self, text: str, history) -> str | None:
        waiting, choice, now = self._waiting, self._choice, self.clock()
        self._waiting = self._choice = None
        rest, self._rest = self._rest, []
        t = normalize(text.replace("’", "'"))
        if waiting and now < waiting[0] and t:
            if _NEVER_MIND.fullmatch(t):
                return f"Very good, {self.user}. No note taken." if waiting[1] in ("new", "topic") else f"Very good, {self.user}. I've left it as it is."
            return self._words(text, *waiting[1:])
        if choice and now < choice[0]:
            said = self._chosen(text, t, *choice[1:])
            if said is not None:
                return said
        raw = _said(text)
        t = normalize(raw)
        if not t:
            return None
        if rest and _MORE.fullmatch(t):
            return self._tell(rest, "")
        return self._about_one(raw, t, history) or self._take(raw, history, _TAIL.sub("", text).rstrip()[-1:])

    # ---------- taking one ----------
    def _take(self, raw: str, history, end: str = "") -> str | None:
        if _LAST_SAID.fullmatch(raw):
            last = history[-1] if history and not self._straight_after(history) else None
            if not last:
                return self._ask("new")
            return self._noted(last[0] if _own_words(*last) else last[1])
        if _ASK.fullmatch(raw):
            return self._ask("new")
        for pattern in _TAKE:
            m = pattern.fullmatch(raw)
            if not m:
                continue
            body, how = m["body"].strip(), (m.groupdict().get("how") or "").lower()
            if _WHO_IS.fullmatch(body) or _REQUEST.match(body) or how in ("", "to", "on", "for") and _PLACES.match(f"{how} {body}".strip()) or \
                    how == "to" and _ELSEWHERE.match(body):
                return None
            if how in ("about", "on", "for", "called", "titled", "named") and len(body.split()) <= 4 and not re.search(r"[:,]", body):  # only what it is about
                return self._ask("topic", tidy(re.sub(r"^(?:the|my) ", "", body, flags=re.I)))
            return self._noted(body + end if raw.endswith(body) and end in ".?!" else body)  # "... at 4 p.m."
        return None

    def _ask(self, what: str, which: str = "") -> str:
        self._waiting = (self.clock() + WAIT_SECONDS, what, which)
        if what == "topic":
            about = which if which.split()[0].isupper() else which[:1].lower() + which[1:]
            return f"What should I put about {about}, {self.user}?"
        return {"new": f"Go ahead, {self.user}. What should it say?", "change": f"What should it say instead, {self.user}?",
                "add": f"What shall I add, {self.user}?"}[what]

    def _words(self, text: str, what: str, which: str) -> str:
        """The words he was waiting for."""
        if what in ("change", "add"):
            note = next((n for n in self.notes() if n.at == which), None)
            if not note:
                return f"That note isn't there any more, {self.user}."
            return self._change(note, text) if what == "change" else self._add(note, text)
        again = next((m for p in _TAKE[:7] if (m := p.fullmatch(_said(text)))), None)  # "Note this down: buy milk", said again
        body = again["body"] if again else text
        return self._noted(f"{which}: {body}" if what == "topic" else body)

    def _noted(self, body: str) -> str:
        body = tidy(body)
        if not re.search(r"\w", body):
            return self._ask("new")
        first = not self.path.exists()
        note = self._save(body)
        where = f" It's in {self.path.name}, in the {self.path.parent.name} folder in your {self.path.parent.parent.name}." if first else ""
        return f"Noted, {self.user}: {_end(_short(note.text))}{where}"

    # ---------- the ones there are ----------
    def _about_one(self, raw: str, t: str, history) -> str | None:
        if _DELETE_ALL.fullmatch(t):
            return self._ask_wipe()
        m = _DELETE_ONE.fullmatch(t)
        if m:
            return self._one(m, history, "delete")
        m = _READ_ALL.fullmatch(t)
        if m:
            return self._read_all(sure=not m["own"])
        m = _DID_I.fullmatch(t)
        if m:
            return self._did_i(m["what"] or m["what2"] or "", re.sub(r"^on ", "", m["when"] or m["when2"] or ""))
        m = _OPEN.fullmatch(t)
        if m:
            return self.open() if not m["own"] or self.notes() else None  # "my notes" may be school ones
        m = _READ_ONE.fullmatch(t)
        if m:
            found = self._which(m, history)
            if not found:
                return None if found is None or m["what"] else self._gone()
            if len(found) == 1:
                return self._read(found[0])
            return self._tell(found, f"You have {len(found)} about that. ")
        m = _SEARCH.fullmatch(t)
        found = self._find(m["what"]) if m else []
        if found and not (self.school and self.school(m["what"])):
            return self._read(found[0]) if len(found) == 1 else self._tell(found, f"You have {len(found)} about that. ")
        return self._edit(raw, history)

    def _edit(self, raw: str, history) -> str | None:
        m = _ADD_TO.fullmatch(raw)
        if m:
            return self._one(m, history, "add", m["body"] or "") if not m["bare"] else \
                self._pick(self._that() if re.fullmatch(_THIS_ONE, m["bare"], re.I) else self.notes()[:1], "", "add", "")
        m = _ADD.fullmatch(raw)
        if m and not re.fullmatch(r"(?:that|this|it)", m["body"], re.I):
            return self._one(m, history, "add", m["body"])
        m = _SWAP_IN.fullmatch(raw)
        if m:
            return self._one(m, history, "swap", (m["old"], m["new"]))
        m = _CHANGE.fullmatch(raw)
        if m:
            what = m["what"]
            if what and m["to"]:  # "the note about the trip to Petra to Aqaba is off": the longest that is a note's
                parts = re.split(r"\s+to\s+(?:say[\s:,]+)?", f"{what}{m['to']}", flags=re.I)
                for i in range(len(parts) - 1, 0, -1):
                    found = self._find(" ".join(parts[:i]))
                    if found:
                        return self._pick(found, what, "change", " to ".join(parts[i:]))
            return self._one(m, history, "change", m["body"] or "")
        m = _MAKE_SAY.fullmatch(raw)
        if m:
            return self._one(m, history, "change", m["body"])
        m = _SWAP.fullmatch(raw)
        if m and (m["this"] or m["newest"] or m["what"] or m["named"] or m["it"]):
            return self._one(m, history, "swap", (m["old"], m["new"]))
        return None

    def _one(self, m: re.Match, history, do: str, words="") -> str | None:
        found = self._which(m, history)
        return None if found is None else self._pick(found, m.groupdict().get("what") or "", do, words)

    def _pick(self, found: list[Note], what: str, do: str, words) -> str:
        if not found:
            return f"I can't find a note about {what.strip(' .?!')}, {self.user}." if what else self._gone()
        if len(found) == 1:
            return self._do(found[0], do, words)
        self.card = self._listed(found, "Which note?")
        some = found[:SPOKEN]
        self._choice = (self.clock() + CHOOSE_SECONDS, [n.at for n in found], do, words)
        more = f" And {len(found) - len(some)} more." if len(found) > len(some) else ""
        return f"There are {len(found)}: " + "; ".join(f"{i}, {_short(n.text, 9).rstrip('.')}" for i, n in enumerate(some, 1)) + f".{more} Which one, {self.user}?"

    def _chosen(self, text: str, t: str, ats: list[str], do: str, words) -> str | None:
        """The answer to "Which one?" or "Shall I delete all of them?", or None if it was something else."""
        there = {n.at: n for n in self.notes()}
        found = [there[at] for at in ats if at in there]
        if do == "wipe":
            answer = confirm_reply(text)
            if answer == "yes":
                return self._delete(found)
            return f"Very good, {self.user}. I'll keep them." if answer == "no" else None
        if _NEVER_MIND.fullmatch(t):
            return f"Very good, {self.user}. I've left them as they are."
        m = _PICK.fullmatch(re.sub(r"^(?:um |uh |just |it's |yes )+| please$", "", t))
        if m and m["all"]:
            return self._delete(found) if do == "delete" else None
        if m:
            i = _NTH[m["n"]] if m["n"] else 0 if m["newest"] else len(found) - 1
            return self._do(found[i], do, words) if i < len(found) else f"There are only {len(found)}, {self.user}."
        said = _about(re.sub(r"^the (?:one|note) (?:about|with|on|that says|saying) |^the | one$", "", t))
        left = [n for n in found if said and said <= _about(n.text)]
        return self._do(left[0], do, words) if len(left) == 1 else None

    def _do(self, note: Note, do: str, words) -> str:
        if do == "delete":
            return self._delete([note])
        if do == "swap":
            return self._swap(note, *words)
        if not words:
            return self._ask(do, self._about(note).at)
        return self._change(note, words) if do == "change" else self._add(note, words)

    # ---------- changing them ----------
    def _change(self, note: Note, body: str) -> str:
        self.put(note.at, tidy(body))
        self._about(note)
        return f"Changed, {self.user}. It now says: {_end(_short(tidy(body)))}"

    def _add(self, note: Note, body: str) -> str:
        body = tidy(re.sub(r"^that\s+", "", body, flags=re.I))
        text = f"{note.text}\n{body}" if "\n" in note.text else f"{_end(note.text)} {body}"
        self.put(note.at, text)
        self._about(note)
        return f"Added, {self.user}. It now says: {_end(_short(text, 30))}"

    def _swap(self, note: Note, old: str, new: str) -> str:
        text, n = re.subn(rf"(?<!\w){re.escape(old.strip())}(?!\w)", lambda m: new.strip(), note.text, flags=re.I)
        self._about(note)
        if not n:
            return f"That note doesn't say {old.strip()}, {self.user}. It says: {_end(_short(note.text))}"
        self.put(note.at, text[:1].upper() + text[1:])
        return f"Changed, {self.user}. It now says: {_end(_short(text[:1].upper() + text[1:]))}"

    def _delete(self, notes: list[Note]) -> str:
        gone = {n.at for n in notes}
        with self._lock:
            top, there = self.load()
            self._write(top, [n for n in there if n.at not in gone])
        self._this, self._this_at = notes[0].at, self.clock()  # so a second "delete that note" doesn't take the next one
        what = _end(_short(notes[0].text)) if len(notes) == 1 else f"{'both' if len(notes) == 2 else f'all {len(notes)}'} notes."
        return f"Deleted, {self.user}: {what} Say undo that if you want {'it' if len(notes) == 1 else 'them'} back."

    def _ask_wipe(self) -> str:
        there = self.notes()
        if not there:
            return self._none()
        self._choice = (self.clock() + CHOOSE_SECONDS, [n.at for n in there], "wipe", "")
        return f"You have {len(there)} note{'s' * (len(there) > 1)}, {self.user}. Shall I delete {'all of them' if len(there) > 1 else 'it'}?"

    # ---------- reading them ----------
    def _none(self) -> str:
        return f"You have no notes yet, {self.user}. Say take a note, and tell me."

    def _gone(self) -> str:
        return f"That note isn't there any more, {self.user}." if self.notes() else self._none()

    def _read_all(self, sure: bool = True) -> str | None:
        there = self.notes()
        if not there:
            return self._none() if sure else None  # "read my notes" may be about school ones
        return self._tell(there, f"You have {len(there)} note{'s' * (len(there) > 1)}. ")

    def _tell(self, found: list[Note], first: str) -> str:
        now, self._rest = found[:SPOKEN], found[SPOKEN:]
        self.card = self._listed(found, "Your notes")
        self._about(now[0])
        said = " ".join(f"{self._when(n)}: {n.spoken(_end(_short(n.text, 40)))}" for n in now)
        n = len(self._rest)
        return f"{first}{said}" + (f" There {'is' if n == 1 else 'are'} {n} more. Say what else to hear {'it' if n == 1 else 'them'}." if n else "")

    def _read(self, note: Note) -> str:
        self._about(note)
        return f"{self._when(note)}: {note.spoken(_end(' '.join(note.text.split())))}"

    def _did_i(self, what: str, when: str) -> str:
        found = self._find(what) if what else self.notes()
        if when:
            a, b = self._days(when)
            found = [n for n in found if n.when and a <= n.when.date() < b]
        if not found:
            about = f" about {what}" if what else ""
            return f"Nothing in your notes{about}{' from ' + when if when else ''}, {self.user}." if self.notes() else self._none()
        return self._read(found[0]) if len(found) == 1 else self._tell(found, f"{len(found)} notes. ")

    def _days(self, when: str):
        today, day = self.now().date(), timedelta(days=1)
        if when == "today":
            return today, today + day
        if when == "yesterday":
            return today - day, today
        if "week" in when:  # from Sunday, as in Jordan
            start = today - day * ((today.weekday() + 1) % 7)
            return (start, today + day) if when.startswith("this") else (start - 7 * day, start)
        at = today - day * ((today.weekday() - _DAYS.index(when.split()[-1])) % 7 or 7)
        return at, at + day

    def _when(self, n: Note) -> str:
        at = n.when
        if not at:
            return "Undated"
        days = (self.now().date() - at.date()).days
        clock = f"{at:%I:%M %p}".lstrip("0").replace(":00 ", " ")
        year = f" {at.year}" if at.year != self.now().year else ""
        return f"Today at {clock}" if days == 0 else f"Yesterday at {clock}" if days == 1 else f"{at:%A}" if 1 < days < 7 else f"{at.day} {at:%B}{year}"

    def _listed(self, found: list[Note], title: str) -> dict:
        return {"title": title, "text": "\n".join(f"- {self._when(n)}: {' '.join(n.text.split())}" for n in found[:40])}

    def open(self) -> str:
        if not self.path.exists():
            return self._none()
        if self.start is None:
            return f"They're in {self.path}."
        try:
            self.start(str(self.path))
        except Exception as e:
            raise ActionError(f"I couldn't open your notes file: {e}") from e
        return "Opening your notes."

    # ---------- for the planner's `my_note` action ----------
    def act(self, target: str, to: str = "", text: str = "") -> str:
        """Raises ValueError if there is nothing to go on."""
        self.card = None
        with self._lock:
            self._waiting = self._choice = None
            self._rest = []
            do, which, words = target.strip().lower(), to.strip(), text.strip()
            if do == "save":
                if not words:
                    raise ValueError("no words")
                return self._noted(words)
            if do == "open":
                return self.open()
            if do == "delete" and which.lower() == "all":
                return self._ask_wipe()
            if do == "read" and which.lower() in ("", "all"):
                return self._read_all()
            if do == "read":
                found = self.notes()[:1] if which.lower() == "last" else self._find(which)
                if not found:
                    return f"I can't find a note about {which}, {self.user}." if self.notes() else self._none()
                return self._read(found[0]) if len(found) == 1 else self._tell(found, f"You have {len(found)} about that. ")
            if do not in ("change", "add", "delete"):
                raise ValueError(do)
            found = self._that() if not which else self.notes()[:1] if which.lower() == "last" else self._find(which)
            return self._pick(found, "" if which.lower() == "last" else which, do, words)


def _end(text: str) -> str:
    return text if text.endswith((".", "!", "?")) else f"{text}."


def documents() -> Path:
    """The Documents folder, wherever Windows or OneDrive keeps it."""
    if os.name == "nt" and not IS_MAC:
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
                return Path(os.path.expandvars(winreg.QueryValueEx(key, "Personal")[0]))
        except OSError:
            pass
    return Path.home() / "Documents"


def shared(folder: Path, vaults=()) -> bool:
    """Whether a folder is in a vault or beside them. Those are shared with classmates, and spoken notes are private."""
    folder = Path(folder).expanduser().resolve()
    around = [folder, *folder.parents]
    return any((f / ".obsidian").is_dir() for f in around) or any(Path(v).expanduser().resolve() in around for v in vaults)


def make_my_notes(cfg, start=None) -> MyNotes | None:
    """From `my_notes:` in config.yaml; None when it's switched off."""
    c = cfg.raw.get("my_notes") or {}
    if not c.get("enabled", True):
        return None
    usual = documents() / "Jarvis notes"
    folder = Path(str(c["folder"])).expanduser() if c.get("folder") else usual
    from .vault_index import note_folders

    if shared(folder, note_folders(cfg)):
        print(f"(your spoken notes go in {usual}, as {folder} is a vault and those are shared)")
        folder = usual
    return MyNotes(folder / FILE, user=str(cfg.raw.get("user_name", "sir")), start=start)
