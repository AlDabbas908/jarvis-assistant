"""Finding and opening the user's files by voice: "find the chemistry PDF I downloaded yesterday".

Everything happens on this PC, with no model call: an Index lists the files in the usual folders,
parse() turns the request into a Want (name, type, date, folder), and Files opens the one clear
match or asks which. It only ever finds, opens or shows a file. Nothing here changes, moves or
deletes one (file_jobs.py and file_moves.py do), and a program or script is shown in its folder rather than run.

Apps, sites and Windows folders keep their names: "open Word" is never a file called Word.
"""
from __future__ import annotations

import difflib
import os
import re
import subprocess
import sys
import threading
import time
import unicodedata
from collections import deque
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from functools import cached_property
from pathlib import Path

from . import arabic_names, clock, file_io
from .actions.pc import ActionError
from .actions.runner import plain
from .commands import ANOTHER_STEP
from .conversation import shown, unkept
from .mac import IS_MAC

IS_WINDOWS = sys.platform == "win32"
ANSWER_SECONDS = 120  # how long "the second one" still answers "Which one?"
SPOKEN, SHOWN = 3, 8  # choices read out, and put on the display

# ---------- types ----------
TYPES = {
    "pdf": {"pdf"},
    "word": {"doc", "docx", "docm", "odt", "rtf", "pages"},
    "sheet": {"xls", "xlsx", "xlsm", "csv", "ods", "numbers"},
    "slides": {"ppt", "pptx", "pptm", "ppsx", "odp", "key"},
    "picture": {"png", "jpg", "jpeg", "gif", "webp", "bmp", "heic", "svg", "tif", "tiff"},
    "video": {"mp4", "mov", "mkv", "avi", "webm", "m4v", "wmv"},
    "audio": {"mp3", "wav", "m4a", "flac", "ogg", "aac", "wma"},
    "zip": {"zip", "rar", "7z"},
    "text": {"txt", "md"},
    "other": {"epub", "html", "htm", "ggb", "psd", "excalidraw", "canvas", "one", "vsdx", "pub", "drawio"},
}
TYPES["document"] = TYPES["pdf"] | TYPES["word"] | TYPES["text"]
TYPES["readable"] = TYPES["document"] | TYPES["slides"]  # what can be read aloud (aloud.py)
OPENABLE = set().union(*TYPES.values())  # anything else is shown in its folder, never started
WRITING = TYPES["document"] | TYPES["sheet"] | TYPES["slides"]
CALLED = {"pdf": "a PDF", "word": "a Word document", "sheet": "a spreadsheet", "slides": "a presentation",
          "picture": "a picture", "video": "a video", "audio": "a recording", "zip": "a zip file", "text": "a text file"}
PROGRAMS = {"exe", "msi", "msix", "bat", "cmd", "ps1", "jar"}
# How each is said. Longest first, so "Word document" isn't just a document.
SAID = [(kind, re.compile(rf"\b(?:{words})\b")) for kind, words in (
    ("pdf", r"pdf(?:'?s)?(?: files?| documents?)?|p\.? ?d\.? ?f"),
    ("word", r"(?:word|google) (?:docs?|documents?|files?)|docx?"),
    ("sheet", r"(?:excel|google) (?:sheets?|files?|spreadsheets?|documents?)|spread ?sheets?|workbooks?|csv|xlsx?"),
    ("slides", r"power ?points?(?: presentations?| slides| files?)?|slides|slide ?shows?|presentations?|pptx?|slide deck"),
    ("picture", r"pictures?|photos?|images?|pics?"),
    ("video", r"videos?|movies?"),
    ("audio", r"audio(?: files?| recordings?)?|recordings?|mp3s?"),
    ("zip", r"zip(?: files?| folders?)?"),
    ("text", r"text files?|markdown files?"),
    ("folder", r"folders?"),
    ("document", r"documents?|docs?"),
    ("file", r"files?"))]
ON_THE_WEB = {"picture", "video", "audio"}  # "find the video of..." may well mean online
# Things people write. A file needn't have the word in its name: an essay is often just "Macbeth.docx".
SOFT = set("essay report homework assignment note worksheet summary presentation coursework draft letter cv resume "
           "timetable syllabus booklet revision ia ee io exhibition exploration commentary portfolio".split())
PAPERS = SOFT | {"paper", "scheme", "markscheme"}  # said, these mean a file, but the last ones have to be in its name

# ---------- names ----------
_SHORT = {"chem": "chemistry", "bio": "biology", "econ": "economics", "eco": "economics", "math": "mathematics",
          "maths": "mathematics", "phys": "physics", "geo": "geography", "hist": "history", "eng": "english",
          "psych": "psychology", "version": "v", "ver": "v",
          **{w: str(i) for i, w in enumerate("one two three four five six seven eight nine ten eleven twelve".split(), 1)}}
_STOP = set("a an the my our your this that these those of in on for and about called named titled with to from by at is it its "
            "one ones thing things stuff i me please some any new which into there saved copy".split())
_PARTS = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+|[^\W\d_]+")


def _plainest(word: str) -> str:
    w = _SHORT.get(word.lower(), word.lower())
    if w.isdecimal():  # normalize decimal digits without parsing an unbounded integer
        return "".join(str(unicodedata.decimal(c)) for c in w).lstrip("0") or "0"
    return w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w


def words_in(name: str, *, literal=False) -> list[str]:
    """ "chem_unit4Notes" -> ["chemistry", "unit", "4", "note"]"""
    name = unicodedata.normalize("NFC", name)  # e and an accent on a Mac
    if literal:  # Did the user themselves name this file? A search key cannot establish that.
        return [_plainest(p) for p in _PARTS.findall(name)]
    return [_plainest(arabic_names.key(p)) for p in _PARTS.findall(arabic_names.spelling(name))]


@dataclass
class File:
    path: str
    modified: float
    created: float
    folder: bool = False
    code: bool = False  # inside a coding project

    review: tuple | None = field(default=None, compare=False)

    def listed(self):
        """Snapshot only the handful of choices, without changing an earlier list."""
        if self.review is not None:
            return self
        from .file_moves import _mark
        try:
            return replace(self, review=tuple(_mark(Path(self.path))))
        except OSError:
            return replace(self, review=())

    def unchanged(self):
        from .file_moves import _mark
        try:
            return self.review is None or self.review == tuple(_mark(Path(self.path)))
        except OSError:
            return False

    @cached_property
    def name(self) -> str:
        return os.path.basename(self.path)

    @cached_property
    def ext(self) -> str:
        return "" if self.folder else os.path.splitext(self.name)[1][1:].lower()

    @cached_property
    def stem(self) -> str:
        return self.name if self.folder else os.path.splitext(self.name)[0]

    @cached_property
    def words(self) -> list[str]:
        return words_in(self.stem)

    @cached_property
    def run_together(self) -> str:
        return re.sub(r"[\W_]+", "", arabic_names.key(self.stem))

    @cached_property
    def within(self) -> set[str]:
        """The words of the folders it is in, nearest four."""
        return {w for p in Path(self.path).parent.parts[-4:] for w in words_in(p)}

    @property
    def said(self) -> str:
        """The name as it is read out."""
        name = re.sub(r"\s+", " ", re.sub(r"[_\-.+()\[\]]+", " ", self.stem)).strip() or self.name
        words = name.split()
        return " ".join(words[:9]) + ("..." if len(words) > 9 else "")

    def kind(self) -> str:
        if self.folder or self.ext in PROGRAMS:
            return "a folder" if self.folder else "a program"
        return next((CALLED[k] for k in CALLED if self.ext in TYPES[k]), "a file")


# ---------- the list of files ----------
_JUNK = {"node_modules", "__pycache__", "site-packages", "$recycle.bin", "appdata", "venv", "system volume information"}
_BUILT = {"build", "dist", "target", "bin", "obj", "vendor", "pods", "out", "coverage", "packages", "env"}  # in code only
_CODE = {".git", "package.json", "pubspec.yaml", "cargo.toml", "pyproject.toml"}
_CODE_DEEP = 1  # folders down into a coding project: past that it is all code and test pictures
BACKUP_FOLDER = "Jarvis backup"  # second copies (backup_store.py): finding those too would offer every file twice
_PASSING = re.compile(r"^(~\$|\.)|\.(tmp|crdownload|part|partial|download|lnk|url|ini|db)$", re.I)


def _of_a_mac(path: str, name: str) -> bool:
    """Folders macOS shows as one thing (apps, the photo library), and the one where every app keeps its own files."""
    return name.endswith((".app", ".photoslibrary", ".musiclibrary", ".tvlibrary")) or path == str(Path.home() / "Library")


def usual_folders() -> list[Path]:
    """Downloads, Desktop, Documents and so on, wherever Windows or OneDrive keeps them, then the home folder."""
    home = Path.home()
    found = [home / n for n in ("Downloads", "Desktop", "Documents", "Pictures", "Videos", "Music")]
    if IS_MAC:  # Library is every app's own files, and iCloud's are in there too
        return [*found, home / "Movies", home / "Library/Mobile Documents/com~apple~CloudDocs", home]
    if IS_WINDOWS:
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
                for name in ("{374DE290-123F-4565-9164-39C4925E467B}", "Desktop", "Personal", "My Pictures", "My Video", "My Music"):
                    try:
                        found.append(Path(os.path.expandvars(winreg.QueryValueEx(key, name)[0])))
                    except OSError:
                        pass
        except OSError:
            pass
    found += [Path(os.environ[v]) for v in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial") if os.environ.get(v)]
    return [*found, home]


def _created(st) -> float:
    """When a file was made, or got here: for a download, when it was downloaded."""
    return getattr(st, "st_birthtime", None) or (st.st_ctime if IS_WINDOWS else st.st_mtime)


class Index:
    """What files there are. Listed in the background and again when asked, nearest folders first, so a file
    that has just been downloaded is there even while the rest is still being listed."""

    def __init__(self, folders, fresh_seconds: float = 20, limit: int = 300_000, made: Path | None = None):
        """made: where his own longer jobs leave what they made. A copy there of something that is elsewhere isn't listed."""
        self.folders, self.fresh_seconds, self.limit, self.made = [Path(f) for f in folders] + ([Path(made)] if made else []), fresh_seconds, limit, made
        self._all: dict[str, File] = {}
        self._new: dict[str, File] = {}
        self._listed_at = 0.0
        self._lock = threading.Lock()
        self._done = threading.Event()
        self._done.set()

    def invalidate(self):
        """Refresh on the next search. A tidy-up itself never walks the user's subfolders."""
        with self._lock:
            self._listed_at = 0.0

    def listed(self):
        """The last complete listing, without starting a search or waiting for one."""
        return self._all.values()

    def refresh(self):
        with self._lock:
            if self._done.is_set():
                self._done.clear()
                threading.Thread(target=self._list, daemon=True).start()

    def files(self, fresh: bool = False) -> list[File]:
        """fresh: list them again now, for something that was saved a moment ago."""
        if fresh or not self._listed_at or time.time() - self._listed_at >= self.fresh_seconds:
            self.refresh()
            self._done.wait(2.5 if self._listed_at else 8)
        if self._done.is_set():
            return list(self._all.values())
        return list({**self._all, **self._new.copy()}.values())

    def _list(self):
        self._new = {}
        try:
            seen: set[str] = set()
            queue = deque((str(f), -1) for f in self.folders)  # and how deep in a coding project it is, or -1
            tops = {os.path.normcase(os.path.abspath(f)) for f in self.folders}
            while queue and len(self._new) < self.limit:
                folder, code = queue.popleft()
                key = os.path.normcase(os.path.abspath(folder))
                if key not in seen:
                    seen.add(key)
                    queue.extend(self._list_one(folder, code, key in tops))
            if self.made:
                at = os.path.normcase(os.path.abspath(self.made)) + os.sep
                theirs = {f.name.lower() for f in self._new.values() if not os.path.normcase(os.path.abspath(f.path)).startswith(at)}
                self._new = {k: f for k, f in self._new.items() if f.name.lower() not in theirs or not os.path.normcase(os.path.abspath(f.path)).startswith(at)}
            self._all = self._new
            self._listed_at = time.time()
        finally:
            self._done.set()

    def _list_one(self, folder: str, deep: int, top: bool) -> list[tuple[str, int]]:
        if os.path.basename(folder) == BACKUP_FOLDER:
            return []
        try:
            with os.scandir(folder) as it:
                entries = list(it)
        except OSError:  # not there, or not ours to look in
            return []
        names = {e.name.lower() for e in entries}
        if deep >= 0:
            deep += 1
        elif names & _CODE and ".obsidian" not in names and not top:  # a stray package.json in Downloads is nothing
            deep = 0
        inside = []
        for e in entries:
            low = e.name.lower()
            if _PASSING.search(e.name) or low in _JUNK or (deep >= 0 and low in _BUILT) or IS_MAC and _of_a_mac(e.path, low):
                continue
            try:
                st = e.stat(follow_symlinks=False)
                if getattr(st, "st_file_attributes", 0) & 6:  # hidden or system
                    continue
                is_dir = e.is_dir(follow_symlinks=False) and not (hasattr(e, "is_junction") and e.is_junction())
                if not is_dir and not e.is_file(follow_symlinks=False):
                    continue
            except OSError:
                continue
            if not is_dir and not top and os.path.splitext(low)[1][1:] not in OPENABLE:
                continue  # game data and the like: far too many, and never asked for
            self._new[os.path.normcase(e.path)] = File(e.path, st.st_mtime, _created(st), is_dir, deep >= 0)
            if is_dir and deep < _CODE_DEEP:
                inside.append((e.path, deep))
        return inside


# ---------- what was asked for ----------
@dataclass
class Want:
    how: str = "open"                # open, where (just say where) or list ("what did I download today?")
    words: list[str] = field(default_factory=list)  # must be in its name or its folders'
    order: list[str] = field(default_factory=list)  # all of those, as said
    soft: list[str] = field(default_factory=list)   # what sort of writing it is: nice to have in the name
    kind: str = ""                   # a key of TYPES, "folder", "file" or ""
    ext: str = ""                    # when said outright: "budget.xlsx"
    since: datetime | None = None
    until: datetime | None = None
    when: str = ""                   # as said: "yesterday"
    place: list[str] = field(default_factory=list)
    did: str = ""                    # downloaded, made or worked on
    latest: bool = False
    mine: bool = False               # "my essay"
    sure: bool = True                # plainly about a file, so "I couldn't find it" beats leaving it to a model
    asked: str = ""                  # the request without its verb


_OPEN = re.compile(r"(?P<verb>open|pull|bring|load|get|fetch|grab|find|locate|dig|look for|search for|show)(?: (?:up|out))?(?: me)? (?P<what>.+?)(?: up| open)?")
_WHERE = re.compile(r"(?:where(?:'s| is| are| did i (?:save|put|leave|download))|do i have|have i got) (?P<what>.+?)(?: saved)?")
_LIST = re.compile(r"(?:show me |tell me |list )?(?:what|which files?|everything|the files?)(?: files?| things?)? (?:did i|have i|i(?:'ve| have)?)(?: just)? (?:download|save)(?:ed|d)?(?P<when>.*)")
_ELSEWHERE = re.compile(
    r"\be-?mails?\b|\b(inbox|calendar|tabs?|timers?|reminders?|settings?|pipelines?|playlists?|songs?|albums?|website|web ?page)\b|"
    r"\b(?:on|in|from|off|at) (?:my |the |our )?(?:toddle|google|classroom|drive|web|internet|youtube|online|spotify|netflix|"
    r"amazon|outlook|teams|whatsapp|instagram|github|screen|display|wikipedia)\b|\bonline\b|"
    r"\band (?:print|save|delete|copy|move|rename|convert|share|send|summari[sz]e|translate|zip) (?:it|them|that)\b")  # a second step
_DID = re.compile(r"\b(?:that |which )?i(?:'ve| have| was| had| am|'m)?(?: been)?(?P<just> just| last| recently)? ?"
                  r"(?P<did>downloaded|saved|made|created|wrote|written|edited|changed|worked on|working on|writing|editing|got)\b(?: (?:last|lately|recently))?")
_LATEST = re.compile(r"\b(?:latest|newest|most recent|last|recent)\b")
_PLACES = {"downloads": "download", "download": "download", "documents": "document", "desktop": "desktop", "pictures": "picture",
           "videos": "video", "music": "music", "screenshots": "screenshot", "onedrive": "onedrive"}
_PLACE = re.compile(rf"\b(?:in|on|from|inside|under) (?:my |the )?(?:(?P<known>{'|'.join(_PLACES)})(?: folder)?|(?P<named>[\w ]+?) folder)\b")
_DAYS = "monday tuesday wednesday thursday friday saturday sunday".split()
_MONTHS = "january february march april may june july august september october november december".split()
_COUNT = {"a": 1, "an": 1, "couple": 2, "few": 3,
          **{w: i for i, w in enumerate("one two three four five six seven eight nine ten".split(), 1)}}
_WHEN = re.compile(
    r"\b(?:from |on |in |since )?(?:(?P<day>today|yesterday|tonight|this morning|this afternoon|this evening|last night)(?:'s)?|"
    r"(?P<which>this|last) (?P<span>week|month|year)(?:'s)?|"
    rf"(?P<n>\d+|{'|'.join(_COUNT)})(?: of)? (?P<unit>day|week|month)s? ago|"
    rf"(?<=on )(?P<on>{'|'.join(_DAYS)})|(?<=from )(?P<fr>{'|'.join(_DAYS)})(?:'s)?|last (?P<last>{'|'.join(_DAYS)})(?:'s)?|"
    rf"(?:(?<=in )|(?<=from )|last )(?P<month>{'|'.join(_MONTHS)}))\b")

# "Paper one" is a number, unlike "the chemistry one".
_NUMBER_ONE = re.compile(r"\b(papers?|unit|chapter|part|draft|version|section|topic|week|term|book|volume|task|year|lesson|act|quiz|test|number) one\b")


def _dates(text: str, now: datetime) -> tuple[datetime, datetime, str, str] | None:
    """(from, until, how to say it, the text without it)"""
    m = _WHEN.search(text)
    if not m:
        return None
    today, day = now.replace(hour=0, minute=0, second=0, microsecond=0), timedelta(days=1)
    said = re.sub(r"^(from|on|in|since) |'s$", "", m.group())
    week = today - today.isoweekday() % 7 * day  # from Sunday, as in Amman
    if m["day"]:
        since, until = {"yesterday": (today - day, today), "last night": (today - day / 4, today + day / 4),
                        "this morning": (today, today + day / 2),
                        "this afternoon": (today + day / 2, today + day)}.get(m["day"], (today, today + day))
    elif m["span"]:
        if m["span"] == "week":
            since, until = (week, today + day) if m["which"] == "this" else (week - 7 * day, week)
        else:
            first = today.replace(day=1) if m["span"] == "month" else today.replace(month=1, day=1)
            before = (first - day).replace(day=1) if m["span"] == "month" else first.replace(year=first.year - 1)
            since, until = (first, today + day) if m["which"] == "this" else (before, first)
    elif m["n"]:
        n = int(m["n"]) if m["n"].isdigit() else _COUNT[m["n"]]
        if m["unit"] == "day":
            since = today - n * day
            until = since + day
            if m["n"] in ("few", "couple"):  # roughly
                since, until = since - 2 * day, until + day
        else:
            about = n * (7 if m["unit"] == "week" else 30)
            since, until = today - (about + 4 if about < 30 else about + 16) * day, today - (about - 4 if about < 30 else about - 16) * day
    elif m["month"]:
        month = _MONTHS.index(m["month"]) + 1
        since = today.replace(month=month, day=1, year=now.year - (month > now.month))
        until = (since + 32 * day).replace(day=1)
        said = m["month"].capitalize()
    else:
        name = m["on"] or m["fr"] or m["last"]
        since = today - ((now.weekday() - _DAYS.index(name)) % 7 or 7) * day
        until, said = since + day, name.capitalize()
    return since, until, said, f"{text[:m.start()]} {text[m.end():]}"


def parse(text: str, now: datetime, known=lambda what: None, told: bool = False) -> Want | None:
    """What file this asks for, or None if it isn't about one.
    known: tells whether a name is an app, folder or site, which then wins.
    told: it is a description of a file ("latest English essay"), not something said out of the blue."""
    t = re.sub(r"\s+", " ", plain(text).lower().replace("’", "'"))
    t = re.sub(r"^(?:find|get|locate|look for) and (?:open|show me) ", "open ", t)
    t = re.sub(r"^(?:look|search|dig|go) (?:through|in|around|around in) (?:all )?(?:my |the )?(?:stuff|things|files|computer|pc|laptop|mac) (?:for|and find|to find) ", "find ", t)
    if told:
        want, what, verb = Want(), t, "open"
    else:
        if len(t.split()) > 20 or ANOTHER_STEP.search(t) or _ELSEWHERE.search(t):
            return None
        if re.fullmatch(r"what(?:'s| is) in (?:my |the )?downloads(?: folder)?", t):
            return Want("list", did="downloaded", latest=True)
        m = _LIST.fullmatch(t)
        if m:
            d = _dates(m["when"], now)
            if m["when"].strip() and (not d or words_in(d[3])):
                return None
            return Want("list", did="downloaded", latest=True, **(dict(since=d[0], until=d[1], when=d[2]) if d else {}))
        m = _OPEN.fullmatch(t) or _WHERE.fullmatch(t)
        if not m:
            return None
        what, verb = m["what"], m.groupdict().get("verb") or "where"
        want = Want("where" if verb == "where" else "open")
    want.asked = re.sub(r"^(?:my|the|that|this) ", "", what)
    mine = bool(re.match(r"(?:my|the|that|this|our)\b", what))
    want.mine = what.startswith("my ")

    m = re.search(r"\.([a-z0-9]{2,5})$", what)
    if m and m[1] in OPENABLE:
        want.ext, what = m[1], what[:m.start()]
    elif verb == "open" and not told and known(what):
        return None
    d = _dates(what, now)
    if d:
        want.since, want.until, want.when, what = d
    m = _DID.search(what)
    if m:
        want.did = {"downloaded": "downloaded", "got": "downloaded"}.get(m["did"]) or (
            "worked on" if re.match("work|writing|edit|change", m["did"]) else "made")
        want.latest = bool(m["just"]) or want.did == "worked on" or m.group().endswith(" last")
        what = f"{what[:m.start()]} {what[m.end():]}"
    m = _PLACE.search(what)
    if m:
        want.place = [_PLACES[m["known"]]] if m["known"] else [w for w in words_in(m["named"]) if w not in _STOP]
        what = f"{what[:m.start()]} {what[m.end():]}"
    if _LATEST.search(what):
        want.latest, what = True, _LATEST.sub(" ", what)
    for kind, said in SAID:
        if said.search(what):
            want.kind, what = kind, said.sub(" ", what)
            break
    if re.search(r"\bdownloads?\b", what) and (want.latest or want.since):  # "my latest download"
        want.did, what = "downloaded", re.sub(r"\bdownloads?\b", " ", what)
    if re.search(r"\bscreen ?shots?\b", what):
        want.kind, what = "picture", re.sub(r"\bscreen ?shots?\b", "screenshot", what)
    what = _NUMBER_ONE.sub(r"\1 1", what)
    said = [w for w in re.findall(r"[^\W_]+", re.sub(r"'s?\b", "", arabic_names.spelling(what))) if w not in _STOP]
    found = [w for s in said for w in words_in(s)]
    want.order = found
    want.soft = [w for w in found if w in SOFT]
    want.words = [w for w in found if w not in SOFT] or want.soft
    if want.words is want.soft:
        want.soft = []
    if told:
        return want if want.words or want.latest or want.since or want.did else None

    named = bool(want.words)
    exact = bool(want.kind or want.ext or want.place or want.did)  # only a file is described like this
    writing = bool(want.soft or set(want.words) & PAPERS or re.match(r"where did i (?:save|download)\b", t))
    if not named and not (want.since or want.latest or want.did == "downloaded" or (want.place and want.kind)):
        return None  # "open the document": which?
    if not named and want.did != "downloaded" and not want.kind:
        return None  # "the thing I was working on" may be an app or a site
    if re.match(r"(?:an?|some|any)\b", what.strip() or "-") and not want.did and want.how == "open":
        return None  # "find a PDF about the Cold War" isn't one of theirs; "open a Word document" is a new one
    if re.search(r"\bnew\b", what) and not want.did and (not named or want.kind in ("document", "word", "sheet", "slides")):
        return None
    if arabic_names.arabic(what) and named and verb in ("find", "locate", "where", "search for"):
        want.sure = exact
        return want  # still require a real match, as for "open"
    if verb != "open" and not exact and not writing:
        return None  # "find my phone"
    if verb != "open" and not (mine or want.did or want.latest or want.since) and (want.kind in ON_THE_WEB or not exact):
        return None  # "show me pictures of cats"
    want.sure = (exact or t.startswith("where did i")) and want.kind not in ON_THE_WEB
    return want


# ---------- looking ----------
# Said with a subject, one of these is which piece of work it is: "my economics IA" isn't any economics file.
_WHICH_WORK = {"ia": {"ia", "internal", "commentary", "exploration", "portfolio", "io", "exhibition"}, "ee": {"ee", "extended"},
               "io": {"io", "oral"}, "exhibition": {"exhibition"}, "exploration": {"exploration", "ia"}}


def _that_work(want: Want, f: File) -> bool:
    return all(names & ({*f.words} | f.within) for said, names in _WHICH_WORK.items() if said in want.soft)


def _fits(word: str, f: File, near: bool) -> float:
    """How well a word said fits the file: 1 in its name, less for part of a word or for its folder."""
    if word in f.words:
        return 1.0
    if not word.isdigit():
        if len(word) >= 4 and any(w.startswith(word) or (len(w) >= 4 and len(w) > 0.6 * len(word) and word.startswith(w)) for w in f.words):
            return 0.9
        if len(word) >= 5 and word in f.run_together:
            return 0.9
    return 0.6 if near and word in f.within else 0.0


def score(want: Want, f: File) -> float:
    """0 when it isn't what was asked for."""
    if not want.words:
        return 1.0
    fits = [_fits(w, f, not f.folder) for w in want.words]
    if not all(fits):
        return 0.0
    for before, n in zip(want.order, want.order[1:]):  # "paper 1" isn't in "paper 2 TZ1"
        if n.isdecimal() and len(n) <= 3 and before in f.words and (before, n) not in zip(f.words, f.words[1:]):
            return 0.0
    if want.soft:
        fits += [_fits(w, f, True) for w in want.soft]
    covered = sum(1 for w in f.words if w in want.words or w in want.soft) / (len(f.words) or 1)
    just_that = covered == 1 and (f.folder or len(want.words) > 1 or not want.kind)
    if arabic_names.arabic(" ".join(want.words)) and want.asked.casefold() in (f.stem.casefold(), f.name.casefold()):
        return 2.0  # exact spelling ahead of a namesake, even when the latter is newer
    return sum(fits) / len(fits) + 0.15 * covered + 0.2 * just_that


def _of_kind(want: Want, files: list[File]) -> list[File]:
    if want.kind == "folder":
        return [f for f in files if f.folder]
    files = [f for f in files if not f.folder]
    if want.ext:
        return [f for f in files if f.ext == want.ext]
    if want.did == "worked on" and want.kind in ("", "file", "document"):
        return [f for f in files if f.ext in WRITING - TYPES["pdf"]]
    if want.kind in TYPES:
        found = [f for f in files if f.ext in TYPES[want.kind]]
        if want.kind in ("word", "slides", "sheet") and not any(score(want, f) for f in found):
            found = [f for f in files if f.ext == "pdf"]  # handed out as a PDF
        return found
    if want.did == "downloaded":
        if not want.words:  # not what came out of a zip
            return [f for f in files if "download" in words_in(os.path.basename(os.path.dirname(f.path)))]
        return files
    soft = want.soft or set(want.words) & SOFT
    return [f for f in files if f.ext in (WRITING if soft or not want.words else OPENABLE)]


def _age(want: Want, f: File) -> float:
    return f.created if want.did in ("downloaded", "made") else f.modified


def _in_time(want: Want, f: File) -> bool:
    if want.since is None:
        return True
    times = (f.created,) if want.did in ("downloaded", "made") else (f.modified, f.created)
    return any(want.since.timestamp() <= t < want.until.timestamp() for t in times)


def _spelt(want: Want, files: list[File]) -> Want | None:
    """The request again with words no file has put right: "Mcbeth" -> "Macbeth"."""
    vocabulary = {w for f in files for w in f.words if len(w) >= 4}
    fixed = []
    for w in want.words:
        if len(w) >= 5 and not any(_fits(w, f, True) for f in files):
            near = difflib.get_close_matches(w, [v for v in vocabulary if v[0] == w[0] and abs(len(v) - len(w)) < 3], 1, 0.8)
            if not near:
                return None
            w = near[0]
        fixed.append(w)
    return replace(want, words=fixed) if fixed != want.words else None


def _one_of_each(files: list[File]) -> list[File]:
    """Without the second copy of a download: "syllabus (1).pdf" next to "syllabus.pdf"."""
    kept, seen = [], set()
    for f in files:
        try:
            size = 0 if f.folder else os.path.getsize(f.path)
        except OSError:  # deleted since it was listed
            continue
        key = (re.sub(r"( ?\(\d+\)| - copy)+$", "", f.stem.lower()), f.ext, size)
        if f.folder or key not in seen:
            seen.add(key)
            kept.append(f)
    return kept


# ---------- answers ----------
_NO = re.compile(r"(?:no|nope|nah|neither|none|cancel|never ?mind|forget it|leave it|no thanks?|no thank you)(?: of (?:them|those|these))?|not (?:any|either) of (?:them|those)")
_YES = re.compile(r"(?:(?:yes|yeah|yep|yup|sure|ok|okay|go ahead|go on|do it|please do|please|open (?:it|that)|that one|that's the one|that's it)[ ,.]*)+")
_NTH = {**{w: i for i, w in enumerate("first second third fourth fifth sixth seventh eighth".split())},
        **{w: i for i, w in enumerate("1st 2nd 3rd 4th 5th 6th 7th 8th".split())},
        **{w: i for i, w in enumerate("one two three four five six seven eight".split())}, **{str(i + 1): i for i in range(8)},
        "last": -1, "latest": "new", "newest": "new", "most recent": "new", "newer": "new", "oldest": "old", "older": "old"}
_PICK = re.compile(rf"(?:open |show me |i (?:mean|meant|want) |it's |just |yes |yeah |um )*(?P<the>the )?(?P<number>number |option )?(?P<nth>{'|'.join(_NTH)})(?: one| file| option)?")
_CORRECT = re.compile(r"^(?:(?:no|nope|actually|sorry|wait|i meant|i mean)[ ,]+)+")
_WRONG = re.compile(r"(?:(?:no|nope|sorry|wait)[ ,.]+)*(?:not (?:that|this)(?: one| file)?|(?:that's |it's |that is |that was )?(?:the )?wrong (?:one|file|document|pdf)|"
                    r"that's not (?:it|the one|the right one)|(?:i meant |open )?the other one)")
_ITS_FOLDER = re.compile(r"(?:show me|open|show) (?:where (?:it is|it's saved|that is|is it)|(?:its|the) folder(?: (?:it's|it is) in)?|it in (?:its|the) folder|it in (?:file )?explorer)")
_WHERE_IT_IS = re.compile(r"where(?:'s| is) (?:it|that|that file)(?: saved)?|where did you find (?:it|that)")
_NOT_AN_ANSWER = re.compile(r"(?:what|when|who|how|why|is|are|do|does|did|can|tell|remind|e-?mail|send|write|delete|move|rename|copy|close|play|add|set|make)\b")


class Files:
    """Finds and opens files. `handle` takes what was said and gives the answer, or None if it isn't about a file."""

    def __init__(self, index: Index, opener, reveal, user: str = "sir", now=datetime.now):
        self.index, self.opener, self.reveal, self.user, self.now = index, opener, reveal, user, now
        self.stage = None
        self.log: dict = {}                  # what the last request came to, for the debug log
        self._choices: list[File] = []       # what "the second one" picks from
        self._asked_at = datetime.min
        self._last: File | None = None       # the one just opened or found...
        self._shown: list[File] = []         # keep the order, even after picking one and changing back
        self._last_at = datetime.min
        self._use = None                     # what to do with the file asked about, instead of opening it
        self._verb = "read"                  # and what that is called

    # ---------- talking ----------
    def handle(self, text: str, known=lambda what: None) -> str | None:
        self.log = {}
        if shown(text) != text:
            return None
        said = re.sub(r"[?!.,]+$", "", plain(text).lower().replace("’", "'"))
        answer = self._answer(said, text) if self.waiting() else None
        answer = answer or self._about_the_last(said)
        if answer:
            return answer
        self._use = None
        want = parse(text, self.now(), known)
        return self._find(want) if want else None

    def find(self, what: str) -> str | None:
        """Open the file described ("latest English essay"), for a planned step."""
        self.log, self._use = {}, None
        want = parse(what, self.now(), told=True)
        return self._find(want) if want else None

    def to_read(self, what: str, use) -> str | None:
        """Find the file described, or ask which, and give it to use(file) for what to say. None if there is none like it."""
        self.log, self._use, self._verb = {}, use, "read"
        want = parse(what, self.now(), told=True)
        if want is None or want.kind == "folder" or want.kind in ON_THE_WEB:
            return None
        want.sure = bool(want.kind or want.ext or want.place or want.did)
        if not want.words and not (want.sure and want.kind != "file"):
            return None  # "the last one": of what?
        want.kind = "readable" if want.kind in ("", "file") else want.kind
        return self._find(want)

    def to_send(self, what: str, use, verb: str = "send") -> str | None:
        """The same for a file of any kind that is to go somewhere: use(file) sends it. verb: what that is called."""
        from .given_files import shared_file

        if shared_file.get() and re.fullmatch(r"(?:(?:this|that|the)(?: file| document| photo| pdf)?|it)", what.strip(), re.I):
            return use(self.just_found())
        self.log, self._use, self._verb = {}, use, verb
        want = parse(what, self.now(), told=True)
        if want is None or want.kind == "folder":
            return None
        want.sure = True
        return self._find(want)

    def matching(self, want: Want) -> list[File]:
        """The user's files that fit, newest first, without opening or asking anything."""
        return [f for f in self._fitting(want, self.index.files(fresh=True)) if _in_time(want, f)]

    def found(self, f: File):
        """Something else has just told the user about this file, so "open it" is about it."""
        self._use = None
        self._remember(f, ())
        self._waiting_for([])

    def _recent(self, at):
        return at != datetime.min and 0 <= clock.elapsed(self.now(), at).total_seconds() < ANSWER_SECONDS

    def just_found(self) -> File | None:
        """The file just opened or talked about."""
        from .given_files import shared_file

        if shared := shared_file.get():
            st = shared.stat()
            return File(str(shared), st.st_mtime, _created(st))
        return self._last if self._recent(self._last_at) else None

    def waiting(self) -> bool:
        return bool(self._choices) and self._recent(self._asked_at)

    def candidates(self) -> list[File]:
        """The most recent set, including the one chosen. A new list has no 'it' yet."""
        return self._shown if self._recent(self._last_at) else []

    def snapshot(self):
        """Only the selection and its original deadline. Never bring back an operation."""
        if self.candidates() and not self._use:
            return self._last_at, self._last, self._shown, self._choices

    def revisit(self, snapshot=None):
        self.moved_on()
        self._last, self._shown = None, []
        if snapshot and self._recent(snapshot[0]):
            self._last_at, self._last, self._shown, self._choices = snapshot
            self._asked_at = self._last_at

    def choose_for(self, runner, use, choices=None, lead="") -> str:
        """A file operation must belong to this question alone. Never leave its callback on a list
        where a later 'yes' or 'the second one' could run it after the conversation moved on."""
        choices = choices or self.candidates()
        self.moved_on()
        self._last = None

        def answer(text):
            said = plain(text).lower().strip(" .?!")
            if _OPEN.fullmatch(said):
                self._waiting_for(choices)  # "open the first" starts a fresh request, with no move attached
                return None
            if _NO.fullmatch(said):
                return None
            if _YES.fullmatch(said) or _WRONG.fullmatch(said) or re.search(r"\b(?:or|not|don't|except)\b", said):
                return lambda: self.choose_for(runner, use, choices)
            fits = self._picked(choices, said, text)
            if fits is None:
                return None
            if len(fits) != 1:
                return lambda: self.choose_for(runner, use, choices)
            return lambda: self.chosen(fits[0], use)

        question = runner._ask("Which file?", None)
        runner.pending.needs, runner.pending.answer = True, answer
        runner.bind_message()
        return f"{unkept(lead)} {question}" if lead else question

    def chosen(self, f: File, use):
        try:
            same = f in self.candidates() and f.unchanged() and os.path.isfile(f.path) and os.stat(f.path).st_mtime == f.modified
        except OSError:
            same = False
        if not same:
            return "That file changed or is no longer on the list. Please ask again."
        self._last, self._last_at = f, clock.fixed(self.now())
        return use([Path(f.path)])

    def moved_on(self):
        """The user started something else before saying which, so what comes next isn't about these."""
        self._choices, self._use = [], None

    def decline(self) -> str | None:
        """ "Never mind" to "Which one?". None if nothing was asked."""
        waiting = self.waiting()
        self.moved_on()
        return f"Very well, {self.user}." if waiting else None

    def _answer(self, said: str, text: str) -> str | None:
        choices = self._choices
        if _NO.fullmatch(said):
            return self.decline()
        if _YES.fullmatch(said) or _WRONG.fullmatch(said) and len(choices) > 1:
            return self._open(choices[0]) if len(choices) == 1 else "Which one? You can say the first, or part of its name."
        fits = self._picked(choices, said, text)
        if fits is None:
            return None
        if not fits:
            return f"There are only {len(choices)}. Which one?"
        if len(fits) == 1:
            return self._open(fits[0])
        return self._ask(fits, "That still leaves")

    def _picked(self, choices, said, text):
        """Return matches without doing anything. [] means a number outside the list."""
        m = _PICK.fullmatch(_CORRECT.sub("", said))
        if m and not (m["the"] and m["nth"] == "one"):  # "the one" isn't "number one"
            nth = _NTH[m["nth"]]
            if isinstance(nth, str):
                return [(max if nth == "new" else min)(choices, key=lambda f: f.modified)]
            return [choices[nth]] if nth < len(choices) else []
        if _NOT_AN_ANSWER.match(said) or len(said.split()) > 9 or _ELSEWHERE.search(said):
            return None
        again = _OPEN.fullmatch(said)
        want = parse(again["what"] if again else text, self.now(), told=True)
        if not want:
            want = Want(kind=next((k for k, r in SAID if r.search(said)), ""))
            if want.kind in ("", "file"):
                return None
        want = replace(want, words=want.words + want.soft, soft=[])
        scores = {f.path: score(want, f) for f in _of_kind(want, choices) if _in_time(want, f)}
        top = max(scores.values(), default=0)
        fits = [f for f in choices if scores.get(f.path, 0) > max(0, top - 0.3)]
        if not fits or (again and len(fits) == len(choices)):
            return None  # asking for something else
        return fits

    def _about_the_last(self, said: str) -> str | None:
        f = self._last
        if not f or not self._recent(self._last_at):
            return None
        if _ITS_FOLDER.fullmatch(said):
            return self._do(self.reveal, f, f"Here it is, {self._place(f)}.")
        if _WHERE_IT_IS.fullmatch(said):
            return f"It's {unkept(self._place(f))}."
        if _WRONG.fullmatch(said) and len(self._shown) > 1:
            others = [o for o in self._shown if o != f]
            self._last = None  # the rejected one must never be 'it'
            return self._offer(others[0], "There's also") if len(others) == 1 else self._ask(others, "Sorry. There are")
        if len(self._shown) > 1 and _CORRECT.match(said) and _PICK.fullmatch(_CORRECT.sub("", said, count=1)):
            self._waiting_for(self._shown)
            return self._answer(said, said)
        if said in ("open that file", "open it"):
            return self._open(f)
        return None

    # ---------- finding ----------
    def _find(self, want: Want) -> str | None:
        self._choices = []
        files = self.index.files()
        fits = self._fitting(want, files)
        self.log = {"files": len(files), "fit": len(fits), "want": {k: str(v) for k, v in vars(want).items() if v and k != "asked"}}
        dated = [f for f in fits if _in_time(want, f)]
        if not fits or (want.how == "list" and not dated):
            if want.sure or want.how == "list":
                self._last, self._shown = None, []
            if want.how == "list":
                return f"Nothing that I can see{f', {want.when}' if want.when else ''}, {self.user}."
            return f"I couldn't find {self._described(want)} in your folders, {self.user}." if want.sure else None
        if not dated:
            newest = max(fits, key=lambda f: _age(want, f)).listed()
            self._last, self._shown, self._last_at = None, [newest], clock.fixed(self.now())
            return self._offer(newest, f"I found nothing like that from {want.when}. The nearest is")
        if want.how == "list":
            return self._ask(dated, "", "Say which to open one.")
        if want.latest:
            if want.soft:
                dated = [f for f in dated if all(_fits(w, f, True) for w in want.soft)] or dated
            written = [f for f in dated if f.ext not in TYPES["text"]]
            if want.kind == "picture" and want.words:  # called a screenshot, before one in some folder of them
                top = max(score(want, f) for f in dated)
                dated = [f for f in dated if score(want, f) >= top - 0.3]
            best = written if written and (want.soft or set(want.words) & SOFT) else dated
        else:
            scores = {f.path: score(want, f) for f in dated}
            top = max(scores.values())
            best = [f for f in dated if scores[f.path] >= top - 0.1]
            if not (want.sure or want.soft or set(want.words) & PAPERS) and (
                    len(best) > 3 or max(self._covered(want, f) for f in best) < 0.5):
                return None  # "open chemistry": a word in a file's name isn't enough to go on
        if want.kind == "folder":  # nearest the top first, and of two with just that name, that one
            best.sort(key=lambda f: len(Path(f.path).parts))
            if len(best) > 1 and set(best[0].words) == set(want.words) and len(Path(best[0].path).parts) < len(Path(best[1].path).parts):
                best = best[:1]
        if len(best) > 1 and not want.latest:
            return self._ask(best)
        f, others = best[0], [o for o in dated if o is not best[0]][:SHOWN]
        if want.how == "where":
            self._remember(f, others)
            self._waiting_for([self._last])
            return f"{unkept(f.said)} is {unkept(self._place(f))}, {f.kind()} {self._from(f)}. Shall I {self._verb if self._use else 'open'} it?"
        self._shown = []
        return self._open(f, others)

    def _fitting(self, want: Want, files: list[File]) -> list[File]:
        if want.place:
            files = [f for f in files if all(w in f.within for w in want.place)]
        pool = _of_kind(want, files)
        fits = [f for f in pool if score(want, f) and _that_work(want, f)]
        if not fits and want.words and (want.sure or want.soft or set(want.words) & PAPERS):  # not "open Toddel"
            spelt = _spelt(want, pool)
            if spelt:
                want.words = spelt.words
                fits = [f for f in pool if score(want, f) and _that_work(want, f)]
        if want.did == "downloaded":
            fits = [f for f in fits if "download" in f.within] or fits
        fits = [f for f in fits if not f.code] or fits
        if want.mine and "friend" not in want.words:
            fits = [f for f in fits if "friend" not in f.within] or fits
        fits.sort(key=lambda f: _age(want, f), reverse=True)
        return _one_of_each(fits[:400])

    @staticmethod
    def _covered(want: Want, f: File) -> float:
        words = [w for w in f.words if w not in _STOP]
        return sum(1 for w in words if w in want.words) / (len(words) or 1)

    # ---------- what comes of it ----------
    def _open(self, f: File, others=()) -> str:
        self._choices = []
        try:
            if self._use or not f.folder and f.ext in OPENABLE:
                # Opening a workbook in Excel can simply bring its existing window forward.
                file_io.ready(f.path, check_office=bool(self._use))
            else:
                Path(f.path).stat()
        except FileNotFoundError:
            self._last, self._use = None, None
            return f"{unkept(f.said)} isn't there any more, {self.user}."
        except OSError as e:
            self._last, self._use = None, None
            return file_io.message(e)
        if not f.unchanged():
            self._last, self._use = None, None
            return "That file changed. Please ask again."
        if others or f not in self._shown:
            self._remember(f, others)
        else:
            self._last, self._last_at = f, clock.fixed(self.now())
        if self._use:
            use, self._use = self._use, None
            self.log["file"] = True
            return use(f)
        if not f.folder and f.ext not in OPENABLE:
            return self._do(self.reveal, f, f"I've shown you {f.said} in its folder. I leave starting that kind of file to you.")
        return self._do(self.opener, f, f"Opening {f.said}{' folder' if f.folder and 'folder' not in f.said.lower() else ''}.")

    def _do(self, act, f: File, said: str) -> str:
        self.log["file"] = True
        try:
            act(f.path)
        except (ActionError, OSError) as e:
            why = file_io.message(e, str(e)) if isinstance(e, ActionError) else file_io.message(e)
            self.log["error"] = type(e).__name__
            return unkept(why)
        return unkept(said)

    def _remember(self, f: File, others):
        f = f.listed()
        self._last, self._shown, self._last_at = f, [f, *(o.listed() for o in others)], clock.fixed(self.now())

    def _waiting_for(self, files: list[File]):
        self._choices, self._asked_at = files, clock.fixed(self.now())

    def _offer(self, f: File, lead: str) -> str:
        self._waiting_for([f])
        return f"{lead} {unkept(f.said)}, {f.kind()} {self._from(f)}. Shall I {self._verb if self._use else 'open'} it?"

    def _ask(self, files: list[File], lead: str = "I found", end: str = "Which one?") -> str:
        shown = [f.listed() for f in files[:SHOWN]]
        self._last, self._shown, self._last_at = None, shown, clock.fixed(self.now())
        self._waiting_for(shown)
        alike = len({f.said.lower() for f in shown[:SPOKEN]}) < len(shown[:SPOKEN])
        each = [f"{f.said}, {f.kind()} {self._from(f)}" + (f" {self._place(f)}" if alike else "") for f in shown[:SPOKEN]]
        listed = each[0] if len(each) == 1 else "; ".join(each[:-1]) + f"; {'or' if lead else 'and'} {each[-1]}"
        if self.stage:
            self.stage.put_up("Which file?" if lead else "Your files", unkept("\n".join(
                f"{i}. **{f.name}**, {self._from(f)}, {self._place(f)}" for i, f in enumerate(shown, 1))))
        many = "" if lead else " file" if len(files) == 1 else " files"
        count = f"{len(files)}{many}{'. The newest are' if len(files) > SPOKEN else ':'} "
        return f"{lead} {count}{unkept(listed)}. {end}".strip()

    def _described(self, want: Want) -> str:
        return "the " + re.sub(r"\bpdf", "PDF", want.asked) if len(want.asked) < 60 else "that"

    def _from(self, f: File) -> str:
        now, at = self.now(), datetime.fromtimestamp(f.modified)
        days = (now.date() - at.date()).days
        if days <= 1:
            return "from yesterday" if days == 1 else "from today"
        return f"from {at:%A}" if days < 7 else f"from {at.day} {at:%B}" + (f" {at.year}" if at.year != now.year else "")

    @staticmethod
    def _place(f: File) -> str:
        folders = [p.name for p in Path(f.path).parents if p.name][:2]
        if not folders:
            return f"in {Path(f.path).parent}"
        near = folders[0]
        if near.lower() in _PLACES or len(folders) < 2:
            return f"on your {near}" if near.lower() == "desktop" else f"in your {near}"
        return f"in the {near} folder, in {folders[1]}"


def _show_in_folder(path: str):
    if IS_MAC:
        subprocess.Popen(["open", "-R", path])
        return
    if not IS_WINDOWS:
        raise ActionError("I can only do that on Windows.")
    subprocess.Popen(f'explorer.exe /select,"{os.path.normpath(path)}"')


def make_files(cfg, pc) -> Files | None:
    """Built from config.yaml's `files:` section, with the defaults if there is none."""
    s = cfg.raw.get("files") or {}
    if not s.get("enabled", True):
        return None
    index = Index([*(cfg.path(str(f)) for f in s.get("folders") or []), *usual_folders()], made=cfg.path(cfg.codex.get("workspace", "./workspace")) / "errands")
    index.refresh()
    return Files(index, opener=pc._start, reveal=_show_in_folder, user=cfg.raw.get("user_name", "sir"))
