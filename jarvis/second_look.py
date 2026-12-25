"""A second pair of eyes: before "Shall I send it?" he looks once for the mistakes people make, and says so if there is one.

"To Omar on WhatsApp: "See you on Friday the 7th." The 7th isn't a Friday. Shall I send it?"

- The file: nothing attached though it says so, another subject's work, an older version, an empty one, or one with changes not saved yet.
- The date: a weekday that isn't that day, a day that doesn't exist or has gone by, another day or time than the user said, or than is in the calendar.
- The person: a greeting to someone else, words about the very person it goes to, or the other Omar being the one who has just written.

It adds a sentence to a question he asks anyway, and never a question of its own. Where he may send without asking (always_allow.py, errands.py) it makes
him ask. It has to be quick and quiet: only what is on this computer already is looked at, no model is asked and nothing is kept, and what
could be right is left alone. The user can always say yes all the same, and isn't told of that again until he is started anew.
"""
from __future__ import annotations

import calendar
import functools
import os
import re
import threading
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from difflib import SequenceMatcher
from pathlib import Path

MOST = 2             # things said about one message, the likeliest mistakes first
FILES_WAIT = 1.2     # seconds he waits to hear about files, as they can be on a slow disk or in a busy Word
CALENDAR_OLD = timedelta(hours=24)


def words_in(name: str) -> list[str]:
    from .files import words_in as of  # it needs the actions, which need this module

    return of(name)


@dataclass(frozen=True)
class Going:
    """What is about to go."""
    app: str = ""             # WhatsApp, Discord, email, Jarvis (a friend's), or Toddle for work being handed in
    who: tuple = ()           # every name and address of those it goes to
    words: str = ""           # what it says, without anything quoted under it
    subject: str = ""         # an email's, or what the work handed in is for
    files: tuple = ()         # the paths of what is on it
    names: tuple | None = ()  # the names of all that is on it, also where the path isn't known. None: that can't be told
    asked: str = ""           # the user's own words for it, if they are about this
    at: datetime | None = None  # when it goes, if not now


@dataclass(frozen=True)
class Concern:
    say: str
    key: tuple                # to know it again
    newer: str = ""           # the path of the file to put on in its place: "use the newer one"
    old: str = ""             # and of the one that is on it now


# ---------- people ----------
_HELLO = re.compile(r"\s*(?:hi|hey|hello|hiya|dear|yo|salam|marhaba|good (?:morning|afternoon|evening)|morning|evening)(?: there)?,? +"
                    r"(?P<title>(?:mr|mrs|ms|miss|dr|prof(?:essor)?)\b\.? +)?(?P<who>[^\W\d_][\w'’-]*(?: +(?:and|&) +[^\W\d_][\w'’-]*| +(?-i:[A-Z])[\w'’-]*)?)(?P<end> *[,.!\n:–—]| *$)?", re.I)
_CALLS = re.compile(r"\s*(?P<who>[A-Z][\w'’-]+),(?= )")
# What is said to someone just after their name, so that "Hey Omar said he can't come" isn't a greeting.
_TO_THEM = re.compile(r"\s*(?:(?:are|can|could|do|did|will|would|have|were|don't|if) you|how(?:'s| are| is| was)|what(?:'s| are you| time)|where are|when are|please|thanks|thank you|sorry|let's|call me|come (?:here|at|on|over))\b", re.I)
_NOBODY = set("""all everyone everybody team there guys folks class sir madam maam miss man bro bruh dude mate buddy friend friends habibi habibti love dear dears again just i i'm im it its this
    that the a an my our your you we they he she so and or but can could would will do did are is was were have has how what when where who why which hope sorry thanks thank please quick
    any about mum mom mama dad baba yo yes no ok okay well sure anyway also actually now today tomorrow tonight morning evening jarvis teacher teachers coach doctor professor boss
    admissions hiring recruitment recruiter support customer customers office school editor editors committee parents parent students student colleagues colleague staff members principal manager
    organisers organizers human sales reception neighbours neighbors neighbour neighbor valued secretary head director council examiner examiners judge judges both family cousin uncle aunt auntie bestie king queen boys girls ladies gentlemen
    great good happy long not if as in on at to for from of with friday monday tuesday wednesday thursday saturday sunday welcome congrats congratulations listen look wait let let's""".split())
_SAME = [set(s.split()) for s in ("robert bob rob bobby", "william bill will billy liam", "richard rick dick", "james jim jimmy", "john jack johnny", "margaret maggie peggy meg", "elizabeth liz beth lizzie eliza betty",
                                  "katherine kate katie kathy cathy catherine kat", "michael mike mikey", "edward ed eddie ted", "anthony tony", "charles charlie chuck", "henry harry hank", "alexander alex sasha xander alexandra",
                                  "mohammed mohammad muhammad mohamed mo moe hamoudi hamood hamada mido", "ahmed ahmad hamoudi hamada", "abdullah abdallah abood aboud abed", "abdulrahman abdelrahman abood abed", "yousef youssef yusuf joseph joe joey jo",
                                  "ibrahim abraham ibra bob", "steven stephen steve", "patrick paddy pat", "christopher chris christina", "daniel dan danny", "jennifer jen jenny", "susan sue suzy", "zaid zeid ziad", "khaled khalid khalood")]
_A_WORD_TOO = set("will mark may grace rose hope art faith joy bill frank rich sky summer dawn drew chase grant miles noor dad mum mom baba mama guy max pat sue".split())


def _named(text: str) -> list[str]:
    """The words of a name or an address, small and plain."""
    import unicodedata

    text = unicodedata.normalize("NFKD", text)
    return [w for w in re.findall(r"[^\W\d_]+", "".join(c for c in text if not unicodedata.combining(c)).lower()) if w not in ("mr", "mrs", "ms", "miss", "dr", "prof")]


def _alike(a: str, b: str) -> bool:
    if a == b or min(len(a), len(b)) >= 3 and (a.startswith(b) or b.startswith(a)):
        return True
    return any(a in s and b in s for s in _SAME) or min(len(a), len(b)) >= 4 and a[0] == b[0] and SequenceMatcher(None, a, b).ratio() >= 0.7


def _is_them(name: str, who) -> bool:
    """Whether someone called `name` could be one of these. Generous: a nickname is no mistake."""
    said = _named(name)
    for one in who:
        local = re.sub(r"[^a-z]", "", one.split("@")[0].lower()) if "@" in one else ""
        if any(_alike(a, b) or len(a) >= 3 and a in local for a in said for b in _named(one.split("@")[0] if "@" in one else one)):
            return True
    return False


def _latin(names) -> bool:
    """Whether what they are called can be compared with a name written in our letters."""
    return bool(names) and all(re.search(r"[a-z]", n, re.I) and not re.search(r"[^\W\d_a-zA-Z\u00c0-\u024f]", n) for n in names)


# ---------- dates ----------
_DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december")
_WD = r"(?P<wd>mon(?:day)?|tue(?:s(?:day)?)?|wed(?:nesday)?|thu(?:rs(?:day)?)?|fri(?:day)?|sat(?:urday)?|sun(?:day)?)\b\.?"
_MO = r"(?P<mo>jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b\.?"
_N = r"(?P<n>[0-3]?\d)(?P<th>st|nd|rd|th)?\b(?!:\d|\s*(?:am|pm)\b)"
_Y = r"(?:,? +(?P<y>20\d\d)\b)?"
_GAP = r"(?:,? +(?:on +)?(?:the +)?)"
_DATES = [re.compile(p, re.I) for p in (
    rf"\b{_WD}{_GAP}{_N}(?: of)? +{_MO}{_Y}", rf"\b{_WD}{_GAP}{_MO} +(?:the +)?{_N}{_Y}",
    rf"(?<![\d:/.])\b{_N}(?: of)? +{_MO}{_Y}(?:,? +\(?{_WD}\)?(?! +(?:and|or|to)\b))?", rf"\b{_MO} +(?:the +)?{_N}{_Y}(?:,? +\(?{_WD}\)?(?! +(?:and|or|to|the|\d)\b))?",
    rf"\b{_WD}{_GAP}{_N}(?! *(?:of|people|of us|minutes|hours|days|weeks|times|period|lesson|class|block|half|row|place|paper|time|round|floor|quarter|year|grade|set|one|[/.-]\d))",
)]
_NEXT_TO = re.compile(rf"\b(?P<rel>today|tomorrow)(?:,? +\(?|, on +|\(){_WD}(?=\)| *(?:[,.!?;\n]|$|at\b|\d))(?! *,? *(?:and|or|&|to|then|mon|tue|wed|thu|fri|sat|sun))|\b{_WD.replace('<wd>', '<wd2>')}(?:,| \() *(?P<rel2>today|tomorrow)\b", re.I)
_WEEKDAY = re.compile(r"\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday)s?\b", re.I)
_TO_COME = re.compile(r"\b(?:see you|meet|let's|will|'ll|shall|can (?:you|we|i)|could (?:you|we|i)|are you (?:free|coming|around)|until|going to|please|looking forward|starts?|invited?|by)\b", re.I)
_GONE = re.compile(r"\b(?:was|were|had|did|since|last|ago|sent|dated|went|missed|received|happened|handed|submitted|from|been|attended|already|the one|thanks|thank you|sorry|couldn't|didn't|wasn't|late|overdue)\b", re.I)


def _month(s: str) -> int:
    return next(i for i, m in enumerate(_MONTHS, 1) if m.startswith(s.lower()[:3]))


def _weekday(s: str) -> int:
    return next(i for i, d in enumerate(_DAYS) if d.startswith(s.lower()[:3]))


def _on(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _nth(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _said(d: date) -> str:
    return f"{d.day} {d:%B}"


def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]


_NUMBERS = {w: i for i, w in enumerate("one two three four five six seven eight nine ten eleven twelve".split(), 1)}
_HOUR = rf"(?P<h>1[0-2]|0?[1-9]|{'|'.join(_NUMBERS)})"
_AFTER_A_CLOCK = r"(?!\s*(?:[%/\d]|minutes?|mins?|hours?|days?|weeks?|months?|years?|people|percent|of\b|times?\b|per\b|pages?|marks?|points?|questions?|to\b|past\b|different|other|big|main))"
_CLOCK = [re.compile(p, re.I) for p in (
    rf"(?<!from )(?<!between )\b(?P<part>half|quarter|five|ten|twenty|twenty[- ]five) (?P<way>past|to) {_HOUR}\b{_AFTER_A_CLOCK}",
    rf"\b(?P<part>5|10|15|20|25) (?P<way>past) {_HOUR}\b",
    rf"\b{_HOUR}[:.](?P<m>[0-5]\d)\b(?! *(?:%|percent))",
    rf"\b{_HOUR} ?(?:am|pm|a\.m\.|p\.m\.|o'?clock)(?!\w)",
    rf"\bat {_HOUR}(?: (?P<w>fifteen|thirty|forty[- ]five))?\b{_AFTER_A_CLOCK}",
)]


def clocks(text: str) -> set[tuple[int, int]]:
    """The times of day in it, on a clock face with twelve hours: people leave out which half they mean."""
    out, left = set(), text
    for rx in _CLOCK:
        for m in rx.finditer(left):
            g = m.groupdict()
            h = _NUMBERS.get(g["h"].lower()) or int(g["h"])
            minute = int(g.get("m") or 0) or {"fifteen": 15, "thirty": 30, "forty": 45}.get((g.get("w") or "")[:7].lower().split("-")[0].split(" ")[0], 0)
            if g.get("part"):
                part = g["part"].lower().replace("-", " ")
                minute = {"half": 30, "quarter": 15, "five": 5, "ten": 10, "twenty": 20, "twenty five": 25}.get(part) or int(part)
                if g["way"].lower() == "to":
                    h, minute = h - 1, 60 - minute
            out.add((h % 12, minute))
        left = rx.sub(" ", left)
    return out


# ---------- files ----------
_ATTACHED = re.compile(r"\b(?:(?:i've|i have|we've) (?:also |just )?attached\b(?! (?:\w+ ){0,3}below)|(?:i'm|i am) (?:also )?attaching\b|(?:is|are|it's|they're) (?:also )?attached\b(?! to (?:the|that|its?|my|a) (?!e-?mail|message))|attached (?:is|are|you'll|you will|please|below|here)|"
                       r"(?:please )?(?:find|see|check|open) (?:the )?attach(?:ed|ment)|(?:find|see) (?:\w+ ){1,4}attached|^attached\b|i attach\b|attached to this (?:e-?mail|message))", re.I | re.M)
_NOT_ATTACHED = re.compile(r"\b(?:you(?:'ve| have)? attached|(?:isn't|aren't|wasn't|weren't|not|nothing(?: is| was)?|no longer|forgot to|if|can't|couldn't) (?:\w+ )?attach|attachment (?:you|from)|your attachment)", re.I)
_SUBJECTS = {"physics": "physics", "chemistry": "chemistry chem", "biology": "biology bio", "economics": "economics econ eco", "maths": "mathematics maths math", "history": "history", "geography": "geography geo",
             "psychology": "psychology psych", "English": "english", "Arabic": "arabic", "French": "french", "Spanish": "spanish", "German": "german", "business": "business", "computer science": "computing cs compsci",
             "global politics": "politics", "philosophy": "philosophy", "design technology": "dt"}
_KINDS = {"ia": "IA", "ee": "EE", "tok": "TOK work", "cv": "CV", "io": "IO"}
_ALSO_TOPICS = {"English", "Arabic", "French", "Spanish", "German", "business", "global politics", "history", "philosophy"}  # "French Revolution essay" is no French
_HERE_IS = re.compile(r"\b(?:here(?:'s| is| are)|this is|sending you|enclosed)\b", re.I)
_WORK = set("ia ee tok io essay homework assignment report draft commentary coursework lab paper presentation project slide work exploration worksheet portfolio notes note file document".split())
_VERSION = re.compile(r"(?P<lead>.*?)[\s_.-]*(?<![^\W_])(?P<kind>v|ver|version|draft)[\s_.-]?(?P<n>\d{1,3})(?P<tail>(?!\d).*)", re.I)
_VERSION_SAID = re.compile(r"\b(v|version|draft) ?(\d+|" + "|".join(_NUMBERS) + r")\b", re.I)
_OLD_ON_PURPOSE = re.compile(r"\b(?:old(?:er)?|first|earlier|previous|original|last week's)\b", re.I)
_SOURCES = (".docx", ".doc", ".pptx", ".ppt", ".xlsx", ".xls", ".pages", ".key", ".numbers")

NEWER = re.compile(r"(?:(?:yes|yeah|yep|no|nope|ok|okay|oh|sure|please|actually|then|sorry|jarvis|wait) )*(?:(?:use|attach|send|take|put(?: on)?|swap (?:it|that) for|change it to|switch to|i (?:want|meant)|make it) )?"
                   r"(?:the )?(?:(?:newer|new|newest|latest|right|updated|later|recent) (?:one|version|file|draft)|newest|latest|newer)(?: (?:instead|on|please|then|sir|jarvis))*", re.I)
# "That's right" may be about what he noticed or about the message, so he asks again: "Yes or no?"
EITHER_WAY = re.compile(r"(?:(?:no|nope|nah|oh|ah|actually) )*(?:(?:it's|that's|you're|it is|that is|you are|they're|this is) (?:all )?(?:right|correct|true)|correct|right|true|good (?:point|catch)|well spotted)(?: (?:sir|jarvis|thanks))*"
                        r"|(?:(?:no|nope|nah) )+(?:it's|that's|it is|that is|they're|this is) (?:all )?(?:fine|okay|ok|good)(?: (?:sir|jarvis|thanks|like that))*", re.I)


@functools.cache
def _subjects() -> dict[str, str]:
    """Each word for a subject, as words_in gives it -> the subject."""
    return {words_in(w)[0]: subject for subject, said in _SUBJECTS.items() for w in said.split()}


def subjects_of(text: str, loose: bool = False) -> set[str]:
    """The school subjects whose work it talks about ("my econ IA"), or with `loose` any that it names, as a file does."""
    words = [w for p in re.findall(r"[^\W_]+", text) for w in words_in(p)]
    known = _subjects()
    return {known[w] for i, w in enumerate(words) if w in known and (loose and known[w] not in _ALSO_TOPICS or loose and set(words[i + 1:i + 2]) & _WORK or not loose and set(words[i + 1:i + 3]) & _WORK and not set(words[i + 1:i + 2]) & {"teacher", "clas", "class"})}


def _kinds_of(text: str) -> set[str]:
    return {_KINDS[w] for w in re.findall(r"[a-z]+", re.sub(r"extended essay", "ee", text.lower())) if w in _KINDS}


class SecondLook:
    def __init__(self, on: bool = True, contacts=lambda: None, events=lambda: (None, []), chats=lambda: [], changed=lambda path: None, now=datetime.now):
        """contacts: a Contacts (messages.py), or None. events: when the calendar was last read, and what was in it then (headsup.py). chats: WhatsApp's list
        while it is being watched (alerts.py). changed: whether a file is open with changes that aren't saved (saved.py)."""
        self.on, self.contacts, self.events, self.chats, self.changed, self.now = on, contacts, events, chats, changed, now
        self.fine: set = set()  # what the user has said yes to all the same
        self.took = 0.0         # seconds, the last time

    def look(self, going: Going) -> list[Concern]:
        """What seems wrong with it, at most MOST things. Never raises, and never holds anything up for long."""
        if not self.on:
            return []
        began, found = time.monotonic(), []
        for check in (self._files, self._person, self._dates):
            try:
                found += check(going)
            except Exception as e:  # a slip in here mustn't keep a message from going
                print(f"[second look] {e.__class__.__name__}: {e}")
        self.took = time.monotonic() - began
        return [c for c in dict.fromkeys(found) if c.key not in self.fine][:MOST]

    def agreed(self, concerns):
        """The user has heard these and wants it to go all the same."""
        self.fine.update(c.key for c in concerns)

    # ---------- the file ----------
    def _files(self, g: Going) -> list[Concern]:
        if g.names is None:
            return []
        names = tuple(g.names) or tuple(Path(p).name for p in g.files)
        if not names:
            claims = [s for s in _sentences(g.words) if _ATTACHED.search(s) and not _NOT_ATTACHED.search(s)] if g.app != "Toddle" else []
            if not claims:
                return []
            return [Concern("It says something is attached, but nothing is." if g.app == "email" else "It says something is attached, but only the words go.", ("nothing attached", g.words, *g.who))]
        found = []
        about = self._other_work(g, names)
        if about:
            found.append(about)
        if g.files:
            got: list = []
            t = threading.Thread(target=lambda: got.extend(self._on_disk(g)), daemon=True, name="second-look")
            t.start()
            t.join(FILES_WAIT)  # what isn't known by then isn't said
            found += list(got)
        wants_pdf = re.search(r"\b(?:the|a|my|as a|attached) pdf\b", g.words, re.I) and _ATTACHED.search(g.words)
        if wants_pdf and not found and not any(n.lower().endswith((".pdf", ".zip")) for n in names):
            found.append(Concern(f"It says a PDF is attached, but {names[0]} isn't one.", ("not a pdf", names[0])))
        return found

    @staticmethod
    def _other_work(g: Going, names) -> Concern | None:
        """Economics work in an email about physics."""
        about_it = [s for s in _sentences(g.words) if _ATTACHED.search(s) or _HERE_IS.search(s.replace("’", "'"))]
        said = "\n".join([g.subject, *about_it, g.asked])
        course = lambda t: {known for w in words_in(t) if (known := _subjects().get(w))}  # noqa: E731  a class is called by its subject
        where = "This is for" if g.app == "Toddle" else "It talks about"
        for of, theirs, more in ((course if g.app == "Toddle" else subjects_of, lambda n: subjects_of(n, True), " work"), (_kinds_of, _kinds_of, "")):
            wanted, there = of(said), [theirs(Path(n).stem) for n in names]
            if wanted and all(there) and not any(wanted & t for t in there):
                what = " and ".join(sorted(wanted))
                return Concern(f"{where} {'' if g.app == 'Toddle' else 'your '}{what}{more}, but the file is {names[0]}." if len(names) == 1 else
                               f"{where} {'' if g.app == 'Toddle' else 'your '}{what}{more}, but none of the files is that.", ("other work", *names, what))
        return None

    def _on_disk(self, g: Going) -> list[Concern]:
        found = []
        for path in map(Path, g.files):
            try:
                about = path.stat()
            except OSError:
                continue
            if not about.st_size:
                found.append(Concern(f"{path.name} is empty.", ("empty", str(path), about.st_mtime_ns)))
                continue
            newer = self._newer(path, about, g)
            if newer:
                found.append(newer)
            if (path.parent / f"~${path.name[2:]}").exists() or (path.parent / f"~${path.name}").exists():  # Office's own sign that it is open
                if self.changed(str(path)):
                    found.append(Concern(f"{path.name} is open with changes you haven't saved, so they aren't in it.", ("not saved", str(path), about.st_mtime_ns)))
        return found

    @staticmethod
    def _newer(path: Path, about, g: Going) -> Concern | None:
        said = f"{g.asked}\n{g.words}" + ("" if g.app == "Toddle" else f"\n{g.subject}")  # "IA Draft 1" there is the task
        mine = _VERSION.fullmatch(path.stem)
        found = [(kind.lower() == "draft", _NUMBERS.get(n.lower()) or int(n)) for kind, n in _VERSION_SAID.findall(said)]
        told = {n for draft, n in found if mine and draft == (mine["kind"].lower() == "draft")}
        if told and int(mine["n"]) not in told:
            return Concern(f"It says version {min(told)}, but the file is {path.name}.", ("other version", str(path)))
        if found or _OLD_ON_PURPOSE.search(g.asked):
            return None
        shape = lambda m: (m["lead"].strip().lower(), m["tail"].strip().lower())  # noqa: E731
        best, source = (int(mine["n"]) if mine else 0, None), None
        with os.scandir(path.parent) as there:
            for e in there:
                stem, ext = os.path.splitext(e.name)
                if e.name.startswith(("~$", ".")) or e.name == path.name:
                    continue
                if mine and ext.lower() == path.suffix.lower():
                    m = _VERSION.fullmatch(stem)
                    if m and shape(m) == shape(mine) and int(m["n"]) > best[0] and e.is_file() and e.stat().st_size and e.stat().st_mtime > about.st_mtime:
                        best = int(m["n"]), e.path
                elif path.suffix.lower() == ".pdf" and stem.lower() == path.stem.lower() and ext.lower() in _SOURCES and e.stat().st_mtime > about.st_mtime + 120:
                    source = e.name
        if best[1]:
            new = Path(best[1]).name
            return Concern(f"There's a newer version, {new}. Say “use the newer one” to swap it.", ("newer", str(path), best[1]), newer=best[1], old=str(path))
        if source:
            return Concern(f"{source} has changed since that PDF was made.", ("old pdf", str(path), about.st_mtime_ns))
        return None

    # ---------- the person ----------
    def _known(self, name: str) -> list:
        contacts = self.contacts()
        return contacts.find(name) if contacts is not None else []

    def _person(self, g: Going) -> list[Concern]:
        who = [w for w in g.who if w.strip()]
        if g.app == "Toddle" or not who:
            return []
        return [c for c in (self._greets_another(g, who), self._about_them(g, who), self._other_one(g, who)) if c][:1]

    def _greets_another(self, g: Going, who: list[str]) -> Concern | None:
        m = _HELLO.match(g.words) or _CALLS.match(g.words)
        if not m or not _latin(who):
            return None
        said = [n for n in re.split(r" +(?:and|&) +", m["who"], flags=re.I)]
        said = [n for n in said if n.lower().replace("’", "'").split()[0] not in _NOBODY]
        if not said or any(_is_them(n, who) for n in said):
            return None
        after = g.words[m.end():].replace("’", "'")
        if not _TO_THEM.match(after) and (m.re is _CALLS or not m["end"] or re.match(r"\s*[A-Z][\w']+(?:,| and\b)", after)):
            return None  # "Hey Omar said he can't come", "Omar, Zaid and I are going"
        if all("@" in w for w in who) and any(_is_them(p.name, who) for p in self._known(said[0].split()[0])):
            return None  # "Hi Miss Sara," to s.haddad@…, and they know a Sara Haddad
        if all("@" in w for w in who) and not any(_is_them(p.name, who) for w in _named(who[0].split("@")[0]) if len(w) > 2 for p in self._known(w)):
            return None  # an address alone doesn't say whose it is
        name = said[0].split()[0]
        others = [p for p in self._known(name) if not _is_them(p.name, who)]
        # Someone he doesn't know may be what they call them, so it takes a real greeting in an email: "Dear Ms Haddad,"
        plainly = g.app == "email" and "title" in m.re.groupindex and bool(m["end"]) and name[0].isupper()
        if not others and not plainly:
            return None
        shown = name[0].upper() + name[1:]
        return Concern(f"It greets {(m['title'] or '').strip().title() + ' ' if 'title' in m.re.groupindex and m['title'] else ''}{shown}, but it's going to {_people(who)}.", ("greets", shown.lower(), *who))

    def _about_them(self, g: Going, who: list[str]) -> Concern | None:
        """ "Omar is being so annoying", to Omar."""
        if g.app == "email" or not _latin(who[:1]):
            return None
        first = next(iter(_named(who[0])), "")
        if len(first) < 3 or first in _A_WORD_TOO or len(self._known(first)) > 1:
            return None
        n = re.escape(first)
        rx = re.compile(rf"\b(?:about|tell|told|telling|ask|asked|asking|behind|don't let) {n}\b(?![,'])|(?<![,] )\b{n} (?:is|was|has|said|says|keeps|thinks|doesn't|didn't|won't|never|always)\b(?! (?:you|your|that you)\b)", re.I)
        for s in _sentences(g.words.replace("’", "'")):
            if not s.rstrip().endswith("?") and rx.search(s):
                shown = first.title()
                return Concern(f"It talks about {shown}, and it's {shown} it's going to.", ("about them", s.lower(), *who))
        return None

    def _other_one(self, g: Going, who: list[str]) -> Concern | None:
        """Two called Omar, and it's the other one who has just written."""
        if g.app != "WhatsApp" or not g.asked:
            return None
        mine = _named(who[0])
        if len(mine) < 1 or not re.search(rf"\b{re.escape(mine[0])}\b", g.asked, re.I) or set(mine[1:]) & set(_named(g.asked)):
            return None  # they said which
        rows = [r for r in self.chats() or [] if not r.get("group") and r.get("unread") and not r.get("mine")]
        same = [r["name"] for r in rows if _named(r["name"])[:1] == mine[:1]]
        shown = {" ".join(_named(w)) for w in who}
        if any(" ".join(_named(n)) in shown for n in same):
            return None
        others = [n for n in same if len(_named(n)) > 1 and not set(_named(n)) & set(_named(g.asked)) - set(mine[:1])]
        return Concern(f"{others[0]} is the one who has just written to you, and this goes to {who[0]}.", ("other one", others[0], *who)) if len(others) == 1 else None

    # ---------- the date ----------
    def _dates(self, g: Going) -> list[Concern]:
        if g.app == "Toddle":
            return []
        now, text = self.now(), f"{g.subject}\n{g.words}" if g.subject else g.words
        wrong = self._not_that_day(text, now, g) or self._not_as_asked(g) or self._not_in_calendar(g, now)
        return [wrong] if wrong else []

    def _not_that_day(self, text: str, now: datetime, g: Going) -> Concern | None:
        today, left = now.date(), text
        for rx in _DATES:
            for m in rx.finditer(left):
                d = m.groupdict()
                n, wd = int(d["n"]), d.get("wd")
                if not 1 <= n <= 31:
                    continue
                if d.get("mo"):
                    month, year = _month(d["mo"]), int(d["y"]) if d.get("y") else 0
                    if d["mo"] == "may" or d["mo"].lower() in ("mar", "sat", "sun") and not d.get("th") and not d["mo"][0].isupper():
                        continue  # "5 may be late"
                    if n > calendar.monthrange(year or 2024, month)[1] or month == 2 and n == 29 and wd is None and year and not calendar.isleap(year):
                        return Concern(f"There's no {_nth(n)} of {_MONTHS[month - 1].title()}.", ("no such day", n, month))
                    near = [x for x in (_on(y, month, n) for y in ((year,) if year else (now.year - 1, now.year, now.year + 1, now.year + 2))) if x]
                    if not near:
                        continue
                    at = min(near, key=lambda x: abs((x - today).days))
                    if wd and at.weekday() != _weekday(wd) and not (abs((at - today).days) > 150 and any(x.weekday() == _weekday(wd) for x in near)):
                        return Concern(f"{_said(at)} is a {at:%A}, not a {_DAYS[_weekday(wd)].title()}.", ("wrong weekday", n, month, wd.lower()[:3]))
                    if at < today and (year or (today - at).days <= 60):
                        s = next((s for s in _sentences(text) if m[0] in s), "")
                        if _TO_COME.search(s) and not _GONE.search(s) and not (wd and re.search(r"\blast\b", s, re.I)):
                            return Concern(f"{_said(at)}{f' {year}' if year else ''} has gone by already.", ("gone by", at))
                elif wd in ("sat", "sun", "wed") and not re.search(rf"\bon {wd}\b", text):
                    continue  # "I sat 3rd"
                elif wd and (d.get("th") or re.search(r"\bthe\b", m[0], re.I)):
                    first = today.replace(day=1)
                    months = [first, (first + timedelta(days=32)).replace(day=1), (first - timedelta(days=1)).replace(day=1), (first + timedelta(days=63)).replace(day=1)]
                    if not any(x and x.weekday() == _weekday(wd) for x in (_on(f.year, f.month, n) for f in months)):
                        this = next((x for x in (_on(f.year, f.month, n) for f in months[:2]) if x and x >= today), None)
                        return Concern(f"The {_nth(n)} isn't a {_DAYS[_weekday(wd)].title()}{f': it is a {this:%A}' if this else ''}.", ("wrong weekday", n, wd.lower()[:3]))
            left = rx.sub(" ; ", left)
        for m in _NEXT_TO.finditer(left):
            rel, wd = (m["rel"] or m["rel2"]).lower(), m[0]
            wd = _weekday(re.search(r"\b(?:mon|tue|wed|thu|fri|sat|sun)", wd, re.I)[0])
            ways = [now, *([now - timedelta(days=1)] if now.hour < 5 else []), *([g.at] if g.at else [])]  # just after midnight, "tomorrow" is often today
            days = [(x + timedelta(days=rel == "tomorrow")).weekday() for x in ways]
            if wd not in days:
                return Concern(f"{rel.title()} is {_DAYS[days[0]].title()}, not {_DAYS[wd].title()}.", ("wrong weekday", rel, wd, today))
        return None

    def _not_as_asked(self, g: Going) -> Concern | None:
        """The user said Thursday, and it says Friday."""
        if not g.asked or g.at or not g.words:
            return None
        asked, words = g.asked, g.words
        said, there = {d.lower() for d in _WEEKDAY.findall(asked)}, {d.lower() for d in _WEEKDAY.findall(words)}
        if len(said) == 1 and len(there) == 1 and said != there and not re.search(r"\b(?:today|tomorrow|tonight|yesterday)\b", f"{asked} {words}", re.I):
            return Concern(f"You said {min(said).title()}, but it says {min(there).title()}.", ("not as asked", min(said), min(there)))
        said, there = clocks(asked), clocks(words)
        if len(said) == 1 and len(there) == 1 and said != there:
            clock = lambda c: f"{c[0] or 12}{f':{c[1]:02}' if c[1] else ''}"  # noqa: E731
            return Concern(f"You said {clock(min(said))}, but it says {clock(min(there))}.", ("not as asked", min(said), min(there)))
        return None

    _MAY_CHANGE = re.compile(r"\b(?:move|moved|mov(?:e|ing)|change|changed|instead|earlier|later|reschedul\w+|postpone\w*|cancel\w*|can't|cannot|not|isn't|no longer|now|how about|what about|could|would|maybe|or|if|rather|next|another|extra|used to|was|usually|before|after|leave|leaving|pick|ready)\b", re.I)

    def _not_in_calendar(self, g: Going, now: datetime) -> Concern | None:
        """ "Padel is at seven tomorrow", when the calendar has it at six."""
        read, events = self.events()
        if not read or now - read > CALENDAR_OLD or not events:
            return None
        for s in _sentences(g.words):
            at = clocks(s)
            if len(at) != 1 or s.rstrip().endswith("?") or self._MAY_CHANGE.search(s):
                continue
            words = set(words_in(s))
            days = {d.lower() for d in _WEEKDAY.findall(s)}
            day = now.date() + timedelta(days=1) if re.search(r"\btomorrow\b", s, re.I) else now.date() if re.search(r"\b(?:today|tonight|this (?:morning|afternoon|evening))\b", s, re.I) else None
            for e in events:
                title = [w for w in words_in(e.get("subject") or "") if len(w) > 3]
                if not title or e.get("all_day") or e["start"] < now or not set(title) <= words:
                    continue
                on = e["start"].date()
                if day and on != day or days and f"{on:%A}".lower() not in days or not day and not days:
                    continue
                same = [x for x in events if (x.get("subject") or "") == e.get("subject") and x["start"].date() == on]
                if any((x["start"].hour % 12, x["start"].minute) in at or (x.get("end") and re.search(r"\b(?:end|ends|ending|finish\w*|done|over|until|till?|to)\b", s, re.I) and (x["end"].hour % 12, x["end"].minute) in at) for x in same):
                    continue
                when = e["start"].strftime("%I:%M").lstrip("0").replace(":00", "")
                return Concern(f"Your calendar has {e['subject']} at {when} {e['start']:%p}.", ("calendar", e["subject"], e["start"], min(at)))
        return None


def _people(who: list[str]) -> str:
    return who[0] if len(who) == 1 or "@" not in who[0] else next((w for w in who if "@" not in w), who[0])


_QUOTED = re.compile(r"\n\s*(?:-{2,} ?Original Message|_{10,}|From: .+\n(?:Sent|To|Date): |On .{5,80} wrote:|> )", re.I)


def own_words(body: str) -> str:
    """An email without what it answers, which stands under it."""
    return _QUOTED.split(body.replace("\r\n", "\n"), maxsplit=1)[0].strip()


def say_first(question: str, concerns: list[Concern]) -> str:
    """The question with what seems wrong just before it is asked, so it is the last thing heard before the answer."""
    if not concerns:
        return question
    told = "One thing first: " + " And: ".join(c.say for c in concerns)
    at = max(question.rfind(" Shall I "), question.rfind(" Press Enter "))
    if at < 0:
        return f"{told} {question}"
    return f"{question[:at]} {told}{question[at:]}"


def make_second_look(cfg, brain) -> SecondLook:
    hands = brain.actions
    alerts = lambda: getattr(getattr(getattr(hands, "messages", None), "chats", None), "alerts", None)  # noqa: E731

    def events():
        h = getattr(brain, "headsup", None)
        return (h.events_at, list(h.events)) if h is not None else (None, [])

    def changed(path: str):
        return hands.saved.changed_in_office(path) if hands.saved is not None else None
    return SecondLook((cfg.raw.get("messages") or {}).get("second_look", True) is not False, lambda: getattr(hands.messages, "contacts", None), events,
                      lambda: getattr(alerts(), "rows", None) or [], changed)
