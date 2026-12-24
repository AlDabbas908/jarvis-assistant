""" "How many words is this?": what is highlighted, else the document in front, and "how many words is my physics IA?".

The words are counted as Word does, by the spaces between them. Next to that is roughly what is left without headings, tables, captions and
the reference list, as most IB limits leave those out, and how far that is from the limit where it is known which one applies.
It only reads, all of it happens on this computer, and no model sees the text.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from .actions.pc import ActionError
from .personality import normalize
from .wordfile import _END_MATTER, NotEditable, WordFile

# The IB's limits, checked 2026-12-24. Only ones that are certain: a wrong limit is worse than none.
LIMITS = (
    (r"\btok\b.*\bexhibition\b|\bexhibition\b.*\btok\b", 950, "the TOK exhibition"),
    (r"\btok\b.*\bessay\b|\btheory of knowledge\b.*\bessay\b", 1600, "a TOK essay"),
    (r"\bextended essay\b|(?-i:\bEE\b)", 4000, "an extended essay"),
    (r"\b(?:physics|chem\w*|bio\w*)\b.*\b(?:ia|internal assessment|investigation)\b", 3000, "a science IA"),
    (r"\bbusiness\b.*\b(?:ia|internal assessment)\b", 1800, "a business IA"),
    (r"\bhistory\b.*\b(?:ia|internal assessment)\b", 2200, "a history IA"),
)
_ECONOMICS = re.compile(r"\becon\w*\b.*\b(?:ia|internal assessment|commentar\w+)\b", re.I)  # 800 for each of its three
_ONLINE = re.compile(r"^(?:docs\.google\.com|[\w.-]*(?:sharepoint\.com|officeapps\.live\.com|onedrive\.live\.com|cloud\.microsoft|icloud\.com))/")  # drawn as a picture: what a browser tells of them isn't the text

# ---------- what is asked ----------
_LEAD = re.compile(r"^(?:(?:please|ok|okay|so|and|now|can you|could you|would you|jarvis|quickly|tell me|show me|check|see) )+")
_TAIL = re.compile(r"(?: (?:please|for me|now|jarvis|sir|thanks|thank you|exactly|roughly|so far|at the moment|right now|in total|altogether|here|yet))+$")
_NOUN = r"(?:page|document|doc|file|essay|text|draft|paragraph|selection|section|bit|part|passage|commentary|article|ia|one|paper|email|answer|note)"
_THIS = rf"(?:this|that|these|(?:this|that|the|my) {_NOUN}(?: (?:i've |i have )?(?:highlighted|selected|in front(?: of me)?))?|what i(?:'ve| have)? (?:highlighted|selected|written)|the (?:highlighted|selected) {_NOUN})"
_WHAT = rf"(?:(?P<this>{_THIS})|(?P<what>(?:my|the) .+?))"
_ASKED = [re.compile(p) for p in (
    rf"how many words (?:is|are|does|do|has|have)(?: there)?(?: in)? {_WHAT}(?: (?:have|has|got|be|contain))?(?: in it)?",
    rf"how many words (?:do i have|have i (?:got|written|done|typed)|did i write|am i (?:at|on|up to))(?: (?:in|on|for) {_WHAT})?",
    rf"(?:what(?:'s| is) )?(?:the |my )?word ?count(?: (?:of|for|on|in) {_WHAT})?",
    rf"count (?:the |my )?words(?: (?:in|of|on) {_WHAT})?",
    rf"count the words",
    rf"how many (?:more )?words (?:do i have |have i got |are |can i (?:still )?write )?(?:left|to go|remaining|over|under)(?: (?:in|on|for) {_WHAT})?",
    rf"how many words over(?: the limit)? (?:am i|is {_WHAT})",
    rf"(?:am i|is {_WHAT}) (?:over|under|within|above|below|past|near|close to) the (?:word )?limit(?: (?:in|on|for|with) {_WHAT.replace('<this>', '<this2>').replace('<what>', '<what2>')})?",
)]


def asked(text: str) -> str | None:
    """What is to be counted: "" for what is highlighted or in front, else "my physics ia". None if this isn't that question."""
    t = _TAIL.sub("", _LEAD.sub("", normalize(text.replace("’", "'"))))
    for rx in _ASKED:
        m = rx.fullmatch(t)
        if m:
            g = m.groupdict()
            return "" if g.get("this") or g.get("this2") else _TAIL.sub("", g.get("what") or g.get("what2") or "")
    return None


# ---------- counting ----------
@dataclass
class Count:
    words: int
    prose: int | None = None   # without the parts below, where that can be told
    without: str = "the reference list"


def in_text(text: str) -> Count:
    """All of it, and without what comes after a "References" heading."""
    lines = re.sub(r"\r\n?|\x0b|\x0c", "\n", text).split("\n")
    end = next((i for i, x in enumerate(lines) if i and len(x.split()) < 9 and _END_MATTER.fullmatch(x.strip())), None)
    whole = len(text.split())
    return Count(whole, sum(len(x.split()) for x in lines[:end]) if end is not None else None)


def in_word(path) -> Count:
    f = WordFile(Path(path))
    shown = re.sub(r"^\[table\]$|^\[end of table\]$|\[(?:picture|chart)\]|(?<= )\|(?= )", " ", f.whole(), flags=re.M)
    return Count(len(shown.split()), f.count(), "headings, tables, captions and references")


def limit(*names: str) -> tuple[int, str] | None:
    """The limit that applies to something with these names, and what it is for."""
    said = re.sub(r"[_-]", " ", " ".join(names))
    return next(((n, what) for rx, n, what in LIMITS if re.search(rx, said, re.I)), None)


class WordCount:
    def __init__(self, selection=lambda: None, front=lambda: None, files=None, ias=lambda: None, unsaved=lambda path: None, user: str = "sir"):
        """selection() gives a selection.Selection, front() a FrontText, ias() an IAs, each of them or None. files: a files.Files. unsaved(path): whether it is open
        with changes that aren't saved."""
        self.selection, self.front, self.files, self.ias, self.unsaved, self.user = selection, front, files, ias, unsaved, user

    def handle(self, text: str) -> str | None:
        """The answer, if `text` asks for a count of words, else None."""
        what = asked(text)
        if what is None:
            return None
        try:
            return self._named(what) if what else self._here()
        except ActionError as e:
            return str(e)

    # ---------- what is on the screen ----------
    def _here(self) -> str:
        marked = self._highlighted()
        if marked:
            return self._say(in_text(marked), "What you've highlighted")
        front = self.front()
        try:
            found = front.look() if front else None
        except ActionError:
            raise
        except Exception as e:  # the window closed under it, say
            print(f"(couldn't read the window in front: {e.__class__.__name__}: {e})")
            found = None
        if found is None or _ONLINE.match(found.key):
            return f"I can't get at the whole text there, {self.user}. Select it all with {'Command' if _mac() else 'Control'} A, and ask me again."
        text = "\n".join(p[1] for p in found.parts)
        count = in_text(text)
        if found.kind == "document" and os.path.isfile(found.key):
            try:
                saved = in_word(found.key)
                if abs(saved.words - count.words) <= max(5, count.words * 0.01):  # nothing much has changed since it was saved
                    count.prose, count.without = saved.prose, saved.without
            except (NotEditable, OSError):
                pass
        called = {"page": "This page", "slides": "These slides"}.get(found.kind, "")
        return self._say(count, called or found.title, found.title if not called else "")

    def _highlighted(self) -> str:
        from .selection import off_limits

        s = self.selection()
        try:
            return "" if s is None or off_limits(s.desk.front()[2]) else s.desk.selected().strip()
        except (ActionError, OSError) as e:
            print(f"(couldn't read the highlighted text: {e})")
            return ""

    # ---------- a file by its name ----------
    def _named(self, what: str) -> str | None:
        ias = self.ias()
        draft = ias.draft_of(what) if ias else None
        if draft:
            doubt = "" if draft[1] else " I'm not certain that one is yours, though."
            if self.files:
                self.files.found(draft[0])
            return self._file(draft[0], what) + doubt
        if self.files is None:
            return None
        used = []
        said = self.files.to_read(re.sub(r"^the (?=my )", "", what), lambda f: used.append(f) or self._file(f, what))
        return said if used or self.files.waiting() or what.startswith("my ") else None  # "how many words are in the Quran?" is for a model

    def _file(self, f, what: str) -> str:
        from .actions.front_text import file_text

        try:
            count = in_word(f.path) if f.path.lower().endswith(".docx") else None
        except (NotEditable, OSError):
            count = None
        count = count or in_text("\n".join(p[1] for p in file_text(f.path).parts))
        said = self._say(count, f.said, what, f.said)
        return said + (" That's the saved copy, and it's open with changes that aren't saved yet." if self.unsaved(f.path) else "")

    # ---------- in words ----------
    def _say(self, c: Count, called: str, *names: str) -> str:
        n = lambda x: f"{x:,} word{'' if x == 1 else 's'}"
        less = bool(c.prose) and c.words - c.prose > max(3, c.words * 0.01)
        said = f"{called} {'are' if called == 'These slides' else 'is'} {n(c.words)}, {self.user}"
        said += f", or about {c.prose:,} without {c.without}." if less else "."
        most = limit(called, *names) if names else None
        if most:
            left = most[0] - (c.prose if less else c.words)
            said += f" The limit for {most[1]} is {most[0]:,}, so " + (f"you have {'about ' * less}{left:,} left." if left > 0 else f"you're {'about ' * less}{-left:,} over." if left < 0 else "you're right on it.")
        elif names and _ECONOMICS.search(re.sub(r"[_-]", " ", " ".join([called, *names]))):
            said += " The limit is 800 for each commentary. Highlight one to count it by itself."
        return said


def _mac() -> bool:
    from .mac import IS_MAC

    return IS_MAC


def make_word_count(cfg, brain) -> WordCount:
    made: list = []

    def front():
        reading = getattr(brain, "aloud", None)
        if reading and reading.front:
            return reading.front
        if not made and brain.actions:
            from .actions.front_text import make_front_text

            made.append(make_front_text(brain.actions.pc, brain.files))
        return made[0] if made else None

    def unsaved(path):
        saved = getattr(brain.actions, "saved", None)
        return bool(saved and saved.changed_in_office(path))
    return WordCount(lambda: getattr(brain, "selection", None), front, brain.files, lambda: brain.ias, unsaved, cfg.raw.get("user_name", "sir"))
