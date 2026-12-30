"""Your personal notes: names and facts Jarvis should know.

The notes live in notes.md (next to config.yaml). That file is yours: it is never
committed (it's in .gitignore) and never leaves the PC except as part of the
prompt sent to ChatGPT. Edit it any time; Jarvis re-reads it when it changes.

They are used two ways:
- the names (the start of each "- " line) are given to speech recognition as
  hotwords (each distinct word once, teachers first), so "Dina" isn't heard as "Ruler";
- the whole file is given to the model as background, so it knows who people are.
"""
from __future__ import annotations

import os
import re
import shutil
from difflib import SequenceMatcher
from pathlib import Path

from .conversation import cut

MAX_NOTES_CHARS = 24_000  # about six pages: what is past it he doesn't know, so there is plenty of room
MAX_HOTWORD_CHARS = 600  # Whisper's prompt window is small


SIGNATURE = re.compile(r"^[ \t]*(?:[-*][ \t]+)?(?:I[ \t]+)?(?:always[ \t]+)?sign (?:all )?(?:my )?e-?mails(?: off)?(?: (?:as|with))?:?[ \t]+([^\n]+?)[ \t]*$",
                       re.IGNORECASE | re.MULTILINE)


# Lines from a portable file remain readable in notes.md and on the privacy page.
# Never use them for the planner, a signature or addressing a message.
FROM_BACKUP = "> [Backup] "


class Notes:
    def __init__(self, path: Path, template: Path | None = None):
        self.path = path
        if not path.exists() and template and template.exists():
            shutil.copyfile(template, path)  # start from the empty template
        self._mtime = None
        self._text = ""
        self._names: list[str] = []
        self.for_speech = lambda: ()  # extra names for the ears only, never part of the notes or a prompt
        self._keep: list[str] = []
        self._before: tuple[str, str, str] | None = None  # the file before the last note, that note, and the file after it

    def _refresh(self):
        try:
            mtime = self.path.stat().st_mtime
        except OSError:
            self._text, self._names, self._keep, self._mtime = "", [], [], None
            return
        if mtime != self._mtime:
            self._mtime = mtime
            raw = self.path.read_text(encoding="utf-8", errors="replace")
            text = clean("\n".join(line for line in raw.splitlines() if not line.startswith(FROM_BACKUP)))
            body, self._keep = split_keep(text)
            self._text = body.strip()
            self._names = extract_names(body)

    def text(self) -> str:
        self._refresh()
        return cut(self._text, MAX_NOTES_CHARS, "[the notes go on, but this is all you can see of them]")

    def signature(self) -> str:
        """The name to end emails with, from a line like "I sign my emails as Sam Smith." """
        self._refresh()
        found = SIGNATURE.findall(self._text)  # all of it, however far down that line is
        return found[-1].strip(" .\"'") if found else ""

    def set_signature(self, name: str):
        """Keep that line up to date, for "put my full name, Sam Smith, at the end"."""
        self._refresh()
        line = f"I sign my emails as {name}."
        raw = self.path.read_text(encoding="utf-8") if self.path.exists() else ""
        old = [m for m in SIGNATURE.finditer(raw)]
        if old:
            _write(self.path, raw[:old[-1].start()] + line + raw[old[-1].end():])
        else:
            add_note(self.path, ABOUT_ME, None, line)
        self._mtime = None

    def names(self) -> list[str]:
        self._refresh()
        return self._names

    def fix(self, text: str, threshold: float = 0.8) -> str:
        """Correct misheard names in a transcript using the spellings in the notes."""
        names = [*self.names(), *self.for_speech()]
        return correct_names(text, names, threshold, keep=self._keep)

    def remember(self, text: str) -> tuple[str, str | None, str] | None:
        """Handle "remember that ..." by adding a line to notes.md. Returns what was noted."""
        note = parse_remember(text)
        if not note:
            return None
        self.add(*note)
        return note

    def add(self, section: str, name: str | None, about: str):
        before = self._raw()
        add_note(self.path, section, name, about)
        self._before = (before, f"{name}, {about}" if name else about, self._raw())
        self._mtime = None  # re-read on next use

    def _raw(self) -> str:
        return self.path.read_text(encoding="utf-8") if self.path.exists() else ""

    def undo(self) -> str | None:
        """Take back the last note made by voice (or put it back again). Returns what it said."""
        if not self._before:
            return None
        before, said, left = self._before
        self._before = (self.put_back(before, left), said, self._raw())
        return said

    def put_back(self, before: str, left: str) -> str:
        """Undo a change that made `before` into `left`, and keep what has been written since. Returns the file as it was."""
        lines, old, new = self._raw().splitlines(), left.splitlines(), before.splitlines()
        if lines == old:
            return self.put(before)
        for tag, a, b, c, d in reversed(SequenceMatcher(None, old, new, autojunk=False).get_opcodes()):
            if tag == "equal":
                continue
            if a < b:
                at = next((i for i in range(len(lines)) if lines[i:i + b - a] == old[a:b]), None)
                if at is None:  # changed again since
                    continue
            else:  # after the line it came after
                last = next((i for i in range(a - 1, -1, -1) if old[i].strip() and old[i] in lines), None)
                at = 0 if last is None else lines.index(old[last]) + 1
                for _ in range(0 if last is None else a - 1 - last):  # and the empty lines between
                    at += at < len(lines) and not lines[at].strip()
            lines[at:at + b - a] = new[c:d]
        return self.put("\n".join(lines) + "\n")

    def put(self, raw: str) -> str:
        """Replace the whole file. Returns what it was."""
        was = self._raw()
        _write(self.path, raw)
        self._mtime = None
        return was

    def facts(self) -> list[str]:
        """The lines that aren't about a named person or place: "I hate mornings"."""
        lines = [l.strip() for l in self.text().splitlines() if l.strip() and not l.startswith("#")]
        return [l.lstrip("-* ") for l in lines if not extract_names(l)]

    def drop(self, facts: list[str]) -> str:
        """Take those lines out. Returns the file as it was."""
        lines = self._raw().splitlines()
        return self.put("\n".join(l for l in lines if l.strip().lstrip("-* ") not in facts) + "\n")

    def drop_about(self, name: str, about: str) -> str | None:
        """Take "physics teacher" out of "- Mr Haddad - physics teacher; plays padel", and the whole line if
        nothing else is there. Returns the file as it was, or None if it doesn't say that."""
        lines = self._raw().splitlines()
        for i, line in enumerate(lines):
            m = re.match(r"(\s*[-*]\s+.+?\s+[-–—]\s+)(.+)", line)
            if not m or [n.lower() for n in extract_names(line)] != [name.lower()]:
                continue
            parts = [p.strip() for p in m[2].split(";")]
            left = [p for p in parts if p.rstrip(".").lower() != about.rstrip(".").lower()]
            if len(left) < len(parts):
                lines[i:i + 1] = [m[1] + "; ".join(left)] if left else []
                return self.put("\n".join(lines) + "\n")
        return None

    def hotwords(self) -> str | None:
        """Each distinct word of the names, in the order of the notes (so teachers, near the
        top, come first). Titles and repeats are dropped: "Mrs Salma Yaseen" after
        "Mr Tamer Yaseen" adds only "Salma". That fits about three times more people."""
        out, seen = "", set()
        for n in (*self.names(), *self.for_speech()):
            for w in n.split():
                key = _letters(w) or "".join(c for c in w if c.isalpha())
                if len(key) < 3 or key in TITLES or key in seen:
                    continue
                if len(out) + len(w) + 2 > MAX_HOTWORD_CHARS:
                    return out or None
                seen.add(key)
                out = f"{out}, {w}" if out else w
        return out or None


def clean(raw: str) -> str:
    """Drop HTML comments (the template's instructions) and empty headings."""
    text = re.sub(r"<!--.*?-->", "", raw, flags=re.S)
    lines = [l.rstrip() for l in text.splitlines()]
    kept = []
    for i, line in enumerate(lines):
        if line.startswith("#"):
            nxt = next((l for l in lines[i + 1:] if l.strip()), "")
            if not nxt or nxt.startswith("#"):
                continue  # heading with nothing under it
        kept.append(line)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip()


KEEP_HEADING = re.compile(r"^#+\s*(words to leave alone|not names|leave alone)\b", re.I)


def split_keep(text: str) -> tuple[str, list[str]]:
    """Take out the "# Words to leave alone" section: its words are never treated as names
    or "corrected" into one. Returns the rest of the notes and those words."""
    rest, keep, inside = [], [], False
    for line in text.splitlines():
        if line.startswith("#"):
            inside = bool(KEEP_HEADING.match(line))
        if inside:
            if not line.startswith("#"):
                keep += [w.strip(" -*,") for w in re.split(r"[,\n]", line.lstrip("-* ")) if w.strip(" -*,")]
            continue
        rest.append(line)
    return "\n".join(rest), keep


def extract_names(text: str) -> list[str]:
    """The name at the start of each bullet: '- Ms Dina AbuTaleb (Economics)' gives 'Ms Dina AbuTaleb'."""
    names: list[str] = []
    for line in text.splitlines():
        m = re.match(r"\s*[-*]\s+(.+)", line)
        if not m:
            continue
        name = re.split(r"\s+[-–—]\s+|[:(,;]", m.group(1), maxsplit=1)[0].strip(" *_")
        words = name.split()
        if (0 < len(words) <= 5 and name[0].isupper() and name not in names
                and _letters(words[0]) not in COMMON | PLACES):  # "- July 5 - exam" is a date, not a person
            names.append(name)
    return names


# ---------------------------------------------------------------------------
# Fixing misheard names
# ---------------------------------------------------------------------------

TITLES = {"mr", "mrs", "ms", "miss", "mister", "missus", "dr", "doctor", "sir", "madam",
          "prof", "professor", "mx", "uncle", "aunt", "auntie", "teacher", "coach"}
# Capitalised words that start sentences and look name-ish. Never "corrected".
COMMON = {"what", "when", "where", "which", "while", "with", "will", "would", "could", "should",
          "tell", "text", "send", "call", "email", "remind", "remember", "please", "thanks",
          "there", "their", "these", "those", "this", "that", "they", "then", "than", "today",
          "tomorrow", "yesterday", "hello", "jarvis", "okay", "maybe", "about", "after",
          "before", "every", "have", "here", "just", "like", "make", "many", "more", "much",
          "need", "open", "play", "show", "some", "take", "turn", "want", "write", "also",
          "marvel", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
          "january", "february", "march", "april", "june", "july", "august", "september",
          "october", "november", "december", "google", "youtube", "spotify", "netflix", "outlook",
          "chatgpt", "windows", "english", "arabic", "maths", "physics", "chemistry", "biology",
          "economics", "history", "music", "drama"}
PARTICLES = {"al", "el", "bin", "ibn", "abu", "abd", "bint", "de", "da", "van", "von", "le", "la"}
# Places and holidays that sound like people here. Add your own under "# Words to leave alone".
PLACES = {"amman", "jordan", "dubai", "aqaba", "petra", "irbid", "zarqa", "madaba", "abdoun",
          "riyadh", "jeddah", "cairo", "beirut", "london", "paris", "ramadan", "eid", "adha",
          "allah", "islam", "muslim", "christmas", "easter"}


def _letters(s: str) -> str:
    return re.sub(r"[^a-z]", "", s.lower())


def _sound(s: str) -> str:
    """A rough sound-alike key: Zaynab, Zainab and Xainab come out the same."""
    s = _letters(s)
    for a, b in (("ph", "f"), ("ck", "k"), ("kh", "k"), ("gh", "g"), ("dh", "d"), ("th", "t"),
                 ("ee", "i"), ("ie", "i"), ("ei", "i"), ("ai", "i"), ("ay", "i"), ("ey", "i"),
                 ("oo", "u"), ("ou", "u"), ("x", "z"), ("q", "k"), ("c", "k"), ("y", "i"),
                 ("w", "u"), ("v", "f")):
        s = s.replace(a, b)
    s = s.replace("h", "")
    s = re.sub(r"(er|ar|ah|re)$", "a", s)  # said the British way, Ruler and Dina sound alike
    return re.sub(r"(.)\1+", r"\1", s)


def _similar(heard: str, name: str) -> float:
    a, b = _letters(heard), _letters(name)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    spelt = SequenceMatcher(None, a, b).ratio()
    sa, sb = _sound(heard), _sound(name)
    sounds = SequenceMatcher(None, sa, sb).ratio() if sa and sb else 0.0
    score = max(spelt, sounds * 0.95)  # sounding alike counts a touch less than spelling alike
    # Same consonants, only the vowels differ (Dena / Dina, Zaynab / Zeinab): Whisper's
    # usual slip with names, so count it as close.
    if len(a) == len(b) and re.sub(r"[aeiouy]", "", a) == re.sub(r"[aeiouy]", "", b) and a[0] == b[0]:
        score = max(score, 0.87)
    return score


def name_targets(names: list[str]) -> list[str]:
    """Ways a name gets said: 'Ms Dina AbuTaleb' -> the full name, 'Dina AbuTaleb', 'Dina',
    'AbuTaleb' and 'Ms AbuTaleb'. Longest first, so a full name beats a first name."""
    out: list[str] = []
    for name in names:
        words = name.split()
        core = [w for w in words if _letters(w) not in TITLES]
        forms = [name, " ".join(core), *core]
        if len(core) < len(words) and core:
            forms.append(f"{words[0]} {core[-1]}")
        for f in forms:
            if len(_letters(f)) >= 4 and f not in out:
                out.append(f)
    return sorted(out, key=lambda f: -len(f))


WORD = re.compile(r"[A-Za-z][A-Za-z'’\-]*")


def correct_names(text: str, names: list[str], threshold: float = 0.8, keep=()) -> str:
    """Swap close misspellings of names from the notes for the right spelling.

    Only capitalised words are changed (Whisper capitalises names), so 'a ruler' stays
    a ruler while 'Ruler' in "What did Ruler say" becomes 'Dina'. The first word of a
    sentence needs a closer match, and common words are never changed."""
    if not text or not names or threshold <= 0:
        return text
    targets = name_targets(names)
    protected = COMMON | PLACES | {_letters(w) for w in keep}
    toks = list(WORD.finditer(text))
    out, pos, i = [], 0, 0
    while i < len(toks):
        best = None  # (score, n_words, target)
        for n in (4, 3, 2, 1):
            if i + n > len(toks):
                continue
            span = toks[i:i + n]
            # Words of one name are only separated by spaces or hyphens.
            if any(not re.fullmatch(r"[\s\-]+", text[a.end():b.start()]) for a, b in zip(span, span[1:])):
                continue
            heard = text[span[0].start():span[-1].end()]
            owns = re.search(r"['’]s$", heard)  # "Salm's"
            whole, heard = heard, heard[:owns.start()] if owns else heard
            if len(_letters(heard)) < 4 or any(_letters(t.group()) in protected for t in span):
                continue  # never swallow "Ramadan" or "Amman" into someone's name
            # Later words of a name are capitalised or a particle: "Ramadan in" is not a name.
            if any(not (t.group()[0].isupper() or t.group().lower() in PARTICLES) for t in span[1:]):
                continue
            first = span[0].group()
            starts_sentence = not text[:span[0].start()].strip() or text[:span[0].start()].rstrip()[-1] in ".!?"
            if not first[0].isupper():
                need = 1.0  # lowercase: only fix the spelling of an exact match ("haddad")
            elif starts_sentence:
                need = max(threshold, 0.88)
            elif n == 1:
                need = max(threshold, 0.86)  # one word alone: "Marvel" must not become "Maribel"
            else:
                need = threshold
            for t in targets:
                if abs(len(_letters(t)) - len(_letters(heard))) > max(2, len(_letters(t)) // 3):
                    continue
                s = _similar(heard, t)
                own = owns.group() if owns else ""
                if own and _similar(whole, t) > s:
                    s, own = _similar(whole, t), ""  # "Abba's" is Abbas, not Abbas's
                if len(t.split()) < n and s >= need:  # "Abbas I'm late": the extra word isn't part of the name
                    less = (text[span[0].start():span[-2].end()], text[span[1].start():span[-1].end()])
                    if max(_similar(part, t) for part in less) >= s:
                        continue
                # The longest span that matches wins ("Sami abu Aly" over just "Sami").
                if s >= need and (best is None or (n == best[1] and s > best[0])):
                    best = (s, n, t + own)
        if best:
            span = toks[i:i + best[1]]
            out.append(text[pos:span[0].start()])
            out.append(best[2])
            pos = span[-1].end()
            i += best[1]
        else:
            i += 1
    out.append(text[pos:])
    return "".join(out)


# ---------------------------------------------------------------------------
# "Remember that ..." voice command
# ---------------------------------------------------------------------------

SECTIONS = {
    "Teachers": r"teach|tutor|lecturer|professor|coach|principal|head of|instructor|supervisor",
    "Friends and family": (r"friend|mate|brother|sister|mum|mom|mother|dad|father|cousin|uncle|aunt|"
                           r"grand|wife|husband|girlfriend|boyfriend|partner|son|daughter|niece|nephew|"
                           r"family|neighbour|neighbor|classmate|colleague|boss"),
    "Places": r"\b(school|street|road|city|town|village|restaurant|cafe|café|gym|club|mall|shop|"
              r"place|park|area|neighbourhood|mosque|church|hospital|university|college)\b",
}
OTHER = "Other things Jarvis should know"
ABOUT_ME = "About me"

_REMEMBER = re.compile(
    r"^\W*(?:(?:hey\s+|ok\s+|okay\s+)?jarvis\W+)?(?:please\s+|can you\s+|could you\s+)?"
    r"(?:remember|note(?:\s+down)?|make a note|don['’]t forget)(?P<that>\s+that)?\s+(?P<rest>.+?)[\s.!?]*$", re.I)
_NOT_A_NOTE = re.compile(r"^(to|when|what|how|where|if|who|why|me)\b", re.I)
_LINK = re.compile(r"^(?P<a>.+?)(?:\s+(?:is|are|was)\s+|['’]s\s+)(?P<b>.+)$", re.I)
_NOT_NAMES = {"i", "it", "this", "that", "there", "he", "she", "they", "we", "you", "on", "in", "at",
              "for", "from", "about", "going", "very", "really", "not", "so", "too", "always", "never",
              "usually", "every", "next", "last", "due", "back", "here", "over", "out", "off", "up"}
_DESCRIBES = re.compile(r"^(my|our|the|a|an|his|her|their)\s", re.I)


def parse_remember(text: str) -> tuple[str, str | None, str] | None:
    """'remember that Mr Haddad is my physics teacher' -> ('Teachers', 'Mr Haddad', 'physics teacher').
    'remember that I hate mornings' -> ('About me', None, 'I hate mornings'). None if it isn't one."""
    m = _REMEMBER.match(text.strip())
    if not m:
        return None
    rest = m.group("rest").strip()
    if re.search(r"\band (?:also |then |please )*remind me\b", rest, re.I):
        return None  # two requests in one
    if _NOT_A_NOTE.match(rest):
        return None
    link = _LINK.match(rest)
    if link:
        a, b = link.group("a").strip(" ,"), link.group("b").strip(" ,")
        name, about = (b, a) if _DESCRIBES.match(a) and not _DESCRIBES.match(b) else (a, b)
        first = name.split()[0].lower() if name.split() else ""
        if (not _DESCRIBES.match(name) and 0 < len(name.split()) <= 4 and not re.search(r"\d", name)
                and first not in _NOT_NAMES):
            name = " ".join(w[:1].upper() + w[1:] if w.islower() else w for w in name.split())
            about = re.sub(r"^(my|our)\s+", "", about, flags=re.I)
            section = next((s for s, pat in SECTIONS.items() if re.search(pat, about, re.I)), OTHER)
            return section, name, about
    if not m.group("that") and not (link and _DESCRIBES.match(rest)):
        return None  # "remember my keys" is too vague; "remember my padel is on Sundays" is a fact
    fact = rest[:1].upper() + rest[1:]
    section = ABOUT_ME if re.match(r"^(i|i'm|i’m|my|me)\b", rest, re.I) else OTHER
    return section, None, fact


def _write(path: Path, text: str):
    """Swapped in whole, so a crash or a full disk half-way loses nothing."""
    path = path.resolve()
    new = path.with_name(path.name + ".new.bak")  # git leaves out what ends in .bak
    new.write_text(text, encoding="utf-8")
    try:
        os.replace(new, path)
    except PermissionError:  # Windows, while another program has it open
        path.write_text(text, encoding="utf-8")
        new.unlink(missing_ok=True)


def add_note(path: Path, section: str, name: str | None, about: str) -> str:
    """Write the note under its heading in notes.md and return the line written."""
    raw = path.read_text(encoding="utf-8") if path.exists() else ""
    lines = raw.splitlines()
    if name:
        for i, line in enumerate(lines):
            m = re.match(r"\s*[-*]\s+(.+)", line)
            if m and extract_names(line) == [name]:
                lines[i] = f"{line.rstrip(' .;')}; {about}"
                _write(path, "\n".join(lines) + "\n")
                return lines[i]
        entry = f"- {name} - {about}"
    else:
        entry = about if about.endswith((".", "!", "?")) else about + "."
    head = next((i for i, l in enumerate(lines)
                 if l.startswith("#") and l.lstrip("# ").strip().lower() == section.lower()), None)
    if head is None:
        lines += ["", f"# {section}", "", entry]
    else:
        end = next((i for i in range(head + 1, len(lines)) if lines[i].startswith("#")), len(lines))
        at = end
        while at > head + 1 and not lines[at - 1].strip():
            at -= 1
        lines[at:at] = ([""] if at == head + 1 else []) + [entry] + ([""] if at < len(lines) else [])
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines).strip("\n")) + "\n"
    _write(path, text)
    return entry
