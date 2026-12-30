"""Moving, copying, deleting and zipping the user's files, making folders and sorting them, with no window and no mouse:
"move these to my Physics folder", "make a folder called Petra on my desktop", "delete this file", "organise my desktop".

- Nothing ever goes over another file: a second "Notes.pdf" becomes "Notes (2).pdf". What is on another disk is copied, compared
  byte for byte, and only then taken from its old place.
- Deleting asks first, and only ever means the Recycle Bin (the Trash on a Mac). Where there is none, the file stays.
- Every old place is written down in deeds.py, so "undo that" puts all of it back, out of the bin too.
- Notes in an Obsidian vault, and what belongs to a program or to Windows or macOS, are left alone.
Which files are meant is worked out as in file_jobs.py. Tidying a folder by kind shows a plan first, as for Downloads (downloads.py).
No model is asked, unless the request is in words this file doesn't know: then the planner uses the same `act`.
"""
from __future__ import annotations

import errno
import filecmp
import os
import re
import shutil
import stat
import subprocess
import tempfile
import threading
import time
import uuid
import zipfile
from datetime import datetime, timedelta
from pathlib import Path, PurePosixPath

from . import failures
from . import downloads, downloads_bin, file_io
from . import downloads_fs as fs
from .actions.pc import ActionError
from .actions.runner import Action, plain, tidy
from .actions.yes_no import unrelated_yes
from .commands import ANOTHER_STEP
from .conversation import unkept
from .downloads_card import say_names
from .downloads_plan import KINDS
from .file_jobs import _HERE, _IT, _KIND, _N, _NOT_FILES, _THESE, MOST, FileJobs, _and, _bare, _big, _file, _in_common, _in_order, _Job, _name, taken
from .files import PAPERS, SAID, TYPES, _dates, _fits, usual_folders, words_in
from .mac import IS_MAC
from .other_computer import _free, safe_name

IS_WINDOWS = os.name == "nt"
ROOT = Path(__file__).resolve().parent.parent
SLOW = 300 * 10**6            # bytes to copy or pack that he doesn't make the user wait for
UNZIPPED, IN_A_ZIP = 50 * 10**9, 50_000  # more than this in a zip is a mistake or a trap
THERE = 300.0                 # how long "it" and "there" mean the folder just made
BIN = "Trash" if IS_MAC else "Recycle Bin"
_PART = ".jarvis part "       # what isn't finished yet is called this
HOWS = r"move|copy|new folder|delete|zip|unzip|tidy|by (?:kind|day|month|year)|name|look|size"

# ---------- what was said ----------
_USUAL = {"desktop": ("desktop",), "downloads": ("downloads",), "download": ("downloads",), "documents": ("documents",), "pictures": ("pictures",), "photos": ("pictures",),
          "videos": ("videos", "movies"), "movies": ("movies", "videos"), "music": ("music",)}
_SHORTCUTS = {".lnk", ".url", ".webloc", ".alias"}
_USB = r"(?:usb|flash|thumb|pen|memory|external)(?: (?:stick|drive|disk|key|hard drive))?"
_DRIVE = r"(?:the |my )?(?:(?P<letter>[a-z]) drive|drive (?P<letter2>[a-z]))"
_HERE_NOW = r"(?:here|in here|(?:in(?:to)? )?(?:this|the open|the current) (?:folder|one))"
_THERE = r"(?:it|there|in there|that folder|that one|the (?:new )?folder|the folder you (?:just )?made)"
_FOLDERISH = re.compile(rf"\bfolders?\b|^(?:my |the )?(?:{'|'.join(_USUAL)})$|^(?:my |the |a )?{_USB}$|^{_DRIVE}$|^{_HERE_NOW}$", re.I)
_BIN_SAID = r"(?:the |my )?(?:recycl(?:e|ing) bin|trash(?: can| bin)?|bin|rubbish(?: bin)?)"
_NEVER = re.compile(r"\b(?:phone|iphone|android|ipad|google drive|icloud|one ?drive|dropbox|outlook|gmail|inbox|spotify|notion|obsidian|chrome|edge|bookmarks?|favou?rites|apps?|"
                    r"mac|macbook|pc|laptop|toddle|classroom|whatsapp|discord|link|address|code|numbers?|table|cell|column|row|notes? app|clipboard|cart|basket|queue|notes?|"
                    r"other computer|scr?een|tv|monitor|pdf|zip|card|board|recording mode|word document|calculator|room|fridge|speakers?|headsets?|headphones|ear ?(?:buds|phones)|airpods)\b", re.I)
_NOT_THERE = re.compile(r"^(?:at )?\d{1,2}(?:[:.]\d\d)?(?: ?[ap]\.?m\.?)?$|\b(?:telly|television|settings)\b", re.I)  # with only "this" to go by, it isn't about files
_LOST = re.compile(r"\b(?:notes?|recordings?|clips?|things?|ones?|items|pages|slides?)\b", re.I)  # too loose a word to delete by
_LEAD = re.compile(r"^(?:(?:can|could|would) you |i want (?:you )?to |i need (?:you )?to |let's |please |now |then |also )+", re.I)
_NO_PLACE = re.compile(r"\b(?:\w+day|today|tonight|tomorrow|morning|afternoon|evening|night|week|month|mode|notes?|essay|documents?|presentation|report|left|right|top|bottom|middle|front|back|side|corner|order|mind|words?)\b", re.I)
_SAYS = re.compile(r"\b(?:files?|folders?)\b", re.I)

_NAMED = r"(?: (?:called|named|titled|for|with the name)(?: the)? (?P<name>.+?))"
_IN = r"(?: (?P<where>here|(?:on|in|inside|under|into) .+?))"
_NEW = [re.compile(p, re.I) for p in (
    rf"(?:make|create|add|start|set up|give me)(?: me)? (?:an? |another |(?P<many>some |{_N} ))?(?:(?:new|empty) )*(?:sub ?)?folders?{_IN}?{_NAMED}",
    rf"(?:make|create|add|start|set up|give me)(?: me)? (?:an? |another )?(?:(?:new|empty) )*(?:sub ?)?folders?{_NAMED}{_IN}",
    rf"(?:make|create|add|start|set up|give me)(?: me)? (?:an? |another )?(?:(?:new|empty) )*folder{_IN}?",
    rf"(?:make|create|add|start|set up|give me)(?: me)? (?:an? |another )(?:(?:new|empty) )*(?P<name>[\w' -]+?) folder{_IN}?")]
_NEW_AND = re.compile(r"(?P<make>.+? folder\b.*?),? and (?:then )?(?P<verb>put|move|drop|copy|stick) (?P<src>.+?) (?:in|into|to|inside)(?: to)? (?:it|there|that|that folder)", re.I)
_BIN = re.compile(rf"(?:put|move|throw|send|drop|chuck|drag) (?P<src>.+?) (?:in|into|to|in to) {_BIN_SAID}", re.I)
_DELETE = re.compile(r"(?P<verb>delete|bin|trash|erase|recycle|remove|get rid of|throw (?:away|out)) (?P<src>.+?)(?: away| out)?", re.I)
_MOVE = re.compile(r"(?P<verb>move|put|drop|stick|file|transfer|shift|drag|chuck|stuff|copy|duplicate) (?P<src>.+) (?:in|into|to|onto|on|on to|in to|over to|inside|under) (?P<to>.+?)", re.I)
_COPY = re.compile(r"(?:make|create|give me) (?:a |another )(?:copy|duplicate) of (?P<src>.+?)(?: (?:in|on|into|onto|to) (?P<to>.+?))?|duplicate (?P<src2>.+?)", re.I)
_ZIP = [re.compile(p, re.I) for p in (
    r"zip(?: up)? (?P<src>.+?)(?: up)?(?: together)?(?: (?:in|into|to|as) (?:an?|one) zip(?: file| folder)?)?(?:,? (?:and )?(?:call(?:ed)?|name(?:d)?|as)(?: it| them| the zip)? (?P<name>.+))?",
    r"(?:put|turn|make|pack|compress) (?P<src>.+?) (?:in|into|to) (?:an?|one) zip(?: file| folder| archive)?(?:,? (?:and )?(?:call(?:ed)?|named?)(?: it)? (?P<name>.+))?",
    r"(?:make|create) (?:an?|one) zip(?: file| folder| archive)? (?:of|from|with|out of) (?P<src>.+?)(?:,? (?:and )?(?:call(?:ed)?|named?)(?: it)? (?P<name>.+))?")]
_UNZIP = re.compile(r"(?:(?P<sure>unzip|un-zip)|extract|unpack|decompress|open up)(?: up)? (?P<src>.+?)(?: (?:in|into|to|onto) (?P<to>.+?))?", re.I)
_BY = r"(?P<by>type|kind|sort|date|day|month|year|when (?:they were|it was) (?:taken|made))"
_SORT = re.compile(rf"(?:tidy|clean|organi[sz]e|sort|straighten|declutter|group|arrange)(?: (?:up|out))? (?P<src>.+?)(?: (?:up|out))?(?P<folders> into (?:their own |separate |different |sub ?)?folders?)?(?: (?:by|for each) (?:the |their )?{_BY})?(?P<folders2> into (?:separate |sub ?)?folders?)?", re.I)
_FOLDER_NAME = [re.compile(p, re.I) for p in (
    r"(?:rename|call|name) (?P<src>(?:the |my )?folder (?:called |named )?.+?) (?:to|as|into) (?P<name>.+)",
    r"(?:rename|call|name) (?P<src>(?:the|my|this|that) (?:.+? )?folder) (?:(?:to|as|into) )?(?P<name>.+)")]
_LOOK = re.compile(r"(?:(?:what(?:'s| is| do i have| have i got| files are| files do i have)|show me what(?:'s| is)|list (?:what(?:'s| is)|the files|everything))(?: there)?(?: saved)?|"
                   r"how many (?:files|things|items|folders)(?: are)?(?: there)?(?: do i have)?(?: are)?) (?:on|in|inside) (?P<src>.+?)(?: right now| now)?", re.I)
_SIZE = re.compile(r"(?:how (?:big|large) (?:is|are)|what(?:'s| is) the size of|how much space (?:does|do|is|are)) (?P<src>.+?)(?: (?:taking up|take up|take|taking|using|use))?", re.I)
_ITS_NAME = re.compile(r"(?:(?:call|name|rename) (?:it|that|the folder|that folder)(?: (?:to|as))? )(?P<name>.+)", re.I)
_OPEN_FOLDER = re.compile(r"(?:open|show(?: me)?|go to)(?: up)? (?:it|that|the (?:new )?folder|that folder)(?: up)?", re.I)

_THE_FOLDER = re.compile(r"(?:(?:the|my|that|a) )?(?:folder (?:called |named )(?P<a>.+)|(?P<b>.+?) folder)", re.I)
_NEW_ONE = re.compile(rf"(?:an?|another|the)? ?(?:(?P<new>new) )?(?:sub ?)?folder{_NAMED}{_IN}?|(?:an?|another) (?:(?P<new2>new) )?(?P<name2>.+?) folder{_IN.replace('?P<where>', '?P<where2>')}?", re.I)
_WITHIN = re.compile(r"(?P<what>.+?) (?:on|in|inside|from|under) (?P<place>(?!it$|there$|here$).+)", re.I)
_EVERY = re.compile(r"^(?:(?:all|every(?: single)?|each|both)(?: (?:of|one of))?(?: |$))?(?:(?:the|my|these|those) )?", re.I)
_ALL_OF_IT = re.compile(r"(?:everything|all|all of it|(?:all )?(?:the |my )?(?:stuff|things|contents|files and folders))", re.I)
_OLDER = re.compile(r"\b(?:(?:that are|that i haven't (?:touched|opened|used) (?:in|for)|which are) )?(?:older than|over|more than|not (?:touched|used) (?:in|for)) (?P<n>\d+|an?|one|two|three|four|five|six|seven|eight|nine|ten) (?P<unit>day|week|month|year)s?(?: old| ago)?\b|", re.I)
_WHEN_LAST = re.compile(r"(?P<place>.+?) (?P<when>(?:that are |which are )?(?:older than|over|more than|not (?:touched|used|opened)|that i haven't|from (?:last|this|yesterday|today|before)) ?.*)", re.I)
_NUMBER = {w: i for i, w in enumerate("one two three four five six seven eight nine ten".split(), 1)} | {"a": 1, "an": 1}
_STOP = {"file", "folder", "the", "my", "a", "an", "of", "that", "are", "is", "called", "named", "with", "about", "for", "all", "other", "one", "thing", "stuff", "in", "on", "and"}
_SHOTS = re.compile(r"screen ?-?shot|screen ?-?recording|^snip|^capture d", re.I)


def _said(text: str) -> tuple[str, bool]:
    from .file_jobs import _OPEN

    said = _LEAD.sub("", tidy(plain(text)))
    said, opens = re.subn(_OPEN, "", said, flags=re.I)
    return re.sub(r"\s+", " ", said).strip(" ,"), bool(opens)


def _a_file(what: str) -> bool:
    """Whether these words can only mean files or folders."""
    if _NOT_FILES.search(re.sub(_KIND, "", what, flags=re.I)):
        return False
    return bool(re.search(rf"\b(?:{_KIND}|folders?|installers?|downloads)\b", what, re.I) or set(words_in(what)) & (PAPERS | {"essay", "draft"}) or
                re.search(r"\.\w{2,4}$", what) or re.fullmatch(r"(?:everything|all) (?:on|in|from|inside) .+", what, re.I) and _FOLDERISH.search(what.split(" ", 2)[2]))


def _when_first(what: str) -> str:
    """ "the installers in my downloads older than a month" -> "the installers older than a month in my downloads"."""
    for cut in re.finditer(r" (?:on|in|inside|from|under) ", what):
        m = _WHEN_LAST.fullmatch(what[cut.end():])
        if m and _a_folder(m["place"]):
            return f"{what[:cut.start()]} {m['when']}{cut.group()}{m['place']}"
    return what


def _a_folder(where: str) -> bool:
    """Whether these words can only mean a folder on this computer."""
    last = _WITHIN.fullmatch(where)
    named = _FOLDERISH.search(where) or last and _FOLDERISH.search(last["place"])
    return bool(named) and not _NEVER.search(re.sub(r"\b(?:called|named|for) .+|\b[Nn]otes(?= folder\b)| folder$", "", where))


def understand(text: str) -> tuple[Action, bool] | None:
    """(what to do, whether it is plainly about files) for a request like the ones above, else None."""
    said, opens = _said(text)
    if not said or len(said.split()) > 40:
        return None
    got = _parse(said)
    if not got:
        return None
    how, what, to, sure = got
    clean = lambda s: re.sub(r"\s+", " ", s or "").strip(" ,")
    return Action("file_move", target=clean(what), text=how, to=clean(to), subject="open" if opens else ""), sure


def _parse(said: str) -> tuple[str, str, str, bool] | None:
    """(what to do, which files, where to or the name, sure)"""
    m = _NEW_AND.fullmatch(said)
    if m:
        new = _parse_new(m["make"])
        if new and new[1] and (_a_file(m["src"]) or re.fullmatch(_THESE, m["src"], re.I)):
            where = f" {_on(new[0])}" if new[0] else ""
            return "copy" if m["verb"].lower() == "copy" else "move", m["src"], f"a new folder called {new[1]}{where}", _a_file(m["src"])
        return None
    if ANOTHER_STEP.search(said) and not re.match(r"(?:put|add) ", said, re.I) or re.search(r"\band (?:then )?(?:delete|move|copy|rename|zip|make|create|email|message|text)\b", said, re.I):
        return None
    new = _parse_new(said)
    if new:
        return "new folder", new[0], new[1], True
    for p in _FOLDER_NAME:
        m = p.fullmatch(said)
        if m:
            return "name", m["src"], _name(m["name"]), True
    for p in _ZIP:
        m = p.fullmatch(said)
        if m:
            return ("zip", m["src"], _name(m["name"]), True) if _a_file(m["src"]) or re.fullmatch(_THESE, m["src"], re.I) else None
    m = _UNZIP.fullmatch(said)
    if m and (m["sure"] or re.search(r"\bzip\b", m["src"], re.I)) and (not m["to"] or _a_folder(m["to"])):
        return "unzip", m["src"], m["to"] or "", True
    m = _BIN.fullmatch(said)
    if m:
        return ("delete", m["src"], "", _a_file(m["src"])) if not _NOT_FILES.search(re.sub(_KIND, "", m["src"], flags=re.I)) else None
    m = _DELETE.fullmatch(said)
    if m:
        return _parse_delete(m)
    m = _COPY.fullmatch(said)
    if m:
        src = m["src"] or m["src2"]
        return ("copy", src, m["to"] or "", True) if _a_file(src) and (not m["to"] or _a_folder(m["to"])) else None
    m = _MOVE.fullmatch(said)
    if m:
        return _parse_move(said, m)
    m = _SORT.fullmatch(said)
    if m:
        return _parse_sort(m)
    m = _LOOK.fullmatch(said)
    if m and _a_folder(m["src"]) and not re.fullmatch(r"(?:my |the )?downloads?(?: folder)?", m["src"], re.I):
        return "look", m["src"], "", True
    m = _SIZE.fullmatch(said)
    if m and not _NEVER.search(m["src"]) and (_SAYS.search(m["src"]) or _a_folder(m["src"]) or re.fullmatch(rf"{_THESE}", m["src"], re.I) and _a_file(m["src"])):
        return "size", m["src"], "", True
    return None


def _on(where: str) -> str:
    return where if re.match(r"(?:on|in|inside|under|into|here)\b", where, re.I) else f"in {where}"


def _parse_new(said: str) -> tuple[str, str] | None:
    """(where, the name) for a new folder."""
    for i, p in enumerate(_NEW):
        m = p.fullmatch(said)
        if not m:
            continue
        g = m.groupdict()
        where, name = g.get("where") or "", g.get("name") or ""
        if i == 0 and name and not where:  # "called Petra on my desktop": the longest name isn't the right one
            continue_with = _WITHIN.fullmatch(name)
            if continue_with and _a_folder(continue_with["place"]) or re.search(r" here$", name, re.I):
                continue
        if where and not _a_folder(re.sub(r"^(?:on|in|inside|under|into) ", "", where)) or not name and _NEVER.search(said):
            return None
        if name and re.fullmatch(rf"(?:{_THESE}|{_HERE}|my .*|e-?mails?.*|the .*(?:mails?|messages?|songs?))", name, re.I) or i == 3 and _NOT_FILES.search(name):
            return None
        names = [_name(n) for n in (re.split(r",? and |, ", name) if re.search(r"\bfolders\b", said, re.I) else [name]) if n.strip()]
        return re.sub(r"^(?:on|in|inside|under|into) ", "", where), " + ".join(names)
    return None


def _parse_delete(m) -> tuple[str, str, str, bool] | None:
    src = m["src"]
    src = _when_first(src)
    where = next((w for w in re.finditer(r" (?:from|off|in|on) (?=(?P<place>.+)$)", src) if _a_folder(w["place"])), None) or re.search(r" (?:from|off|in|on) (?P<place>.+)$", src)
    if where and not _a_folder(where["place"]) or _NOT_FILES.search(re.sub(_KIND, "", src, flags=re.I)):
        return None  # "remove this photo from the document"
    said = src[:where.start()] if where else src
    pointed = re.fullmatch(_THESE, said, re.I)
    if pointed and not _a_file(said):
        # "Delete that" may be about anything he has just done. Those are for the files selected in the folder window in front.
        return ("delete", src, "", False) if re.match(r"(?:all (?:of )?|both (?:of )?)?(?:these|those|them|this|the (?:selected|highlighted))\b", said, re.I) else None
    if _LOST.search(said) and not _SAYS.search(said) and not where:
        return None
    return ("delete", src, "", True) if _a_file(src) and not _NEVER.search(re.sub(r"\b(?:pdfs?|word documents?|zips?(?: files?)?|notes?)\b", "", src, flags=re.I)) else None


def _parse_move(said: str, m) -> tuple[str, str, str, bool] | None:
    src, to = m["src"], m["to"]
    # "Put the photos on my desktop in a folder called Petra": the first place that leaves a whole folder after it.
    for cut in re.finditer(r" (?:in|into|to|onto|on|on to|in to|over to|inside|under) ", said, re.I):
        a, b = said[len(m["verb"]) + 1:cut.start()], said[cut.end():]
        if re.search(r" (?:to|into|onto) ", re.sub(r"\b(?:called|named) .+", "", b)):
            continue  # "the PDFs in my Downloads to ..."
        if a and _a_folder(b) and (_a_file(a) or re.fullmatch(_THESE, a, re.I)):
            whole = _WITHIN.fullmatch(b)
            if whole and cut.group().strip().lower() in ("in", "on", "inside", "under") and re.match(r"(?:my |the )?(?:" + "|".join(_USUAL) + r")(?: folder)?$", whole["what"], re.I) and re.search(r"\bfolder\b", whole["place"], re.I):
                continue  # what is on the desktop, to a folder
            src, to = a, b
            break
    how = "copy" if m["verb"].lower() in ("copy", "duplicate") else "move"
    if re.match(r"(?:an?|some|any) ", src, re.I) or not _a_folder(to) and _NO_PLACE.search(to):
        return None  # "put a file on my desktop" is about a new one
    if _NOT_FILES.search(re.sub(_KIND, "", src, flags=re.I)) or _NEVER.search(re.sub(r"\b(?:called|named|for) .+| folder$|\bnotes\b", "", to)):
        return None
    if _a_file(src) and (_a_folder(to) or re.fullmatch(_THERE, to, re.I) and re.search("folder", to)):
        return how, src, to, True
    if re.fullmatch(_THESE, src, re.I) and (_a_folder(to) or re.fullmatch(_THERE, to, re.I) or not _NOT_FILES.search(to) and len(to.split()) < 6):
        return how, src, to, _a_file(src) and _a_folder(to)
    return None


def _parse_sort(m) -> tuple[str, str, str, bool] | None:
    src, by = m["src"], (m["by"] or "").lower()
    folders = bool(m["folders"] or m["folders2"])
    pointed = re.fullmatch(_THESE, src, re.I)
    if pointed and not re.search(r"\bfolder\b", src):
        return ("by month" if not by else _by(by), src, "", True) if folders and _a_file(src) else None
    if not _a_folder(src) or _NOT_FILES.search(re.sub(r"\bnotes(?= folder$)", "", src, flags=re.I)) or re.fullmatch(r"(?:my |the )?folders?", src, re.I):
        return None
    if downloads.wanted(f"tidy {src}") and (not by or _by(by) == "by kind"):
        return None  # downloads.py has its own words for those
    if not by or _by(by) == "by kind":
        return "tidy", src, "", True
    return _by(by), src, "" if folders else "ask", True


def _by(word: str) -> str:
    return {"day": "by day", "month": "by month", "date": "by month", "year": "by year"}.get(word, "by month" if word.startswith("when") else "by kind")


# ---------- on the disk ----------
class Across(Exception):
    """A folder can't be moved to another disk in one go."""


def _same_place(e: OSError) -> bool:
    return e.errno == errno.EXDEV or getattr(e, "winerror", 0) == 17


def _copy_file(a: Path, b: Path):
    """b is only there once it is whole."""
    file_io.ready(a)
    source = _mark(a)
    with file_io.staged(b) as part:
        shutil.copy2(a, part)
        filecmp.clear_cache()
        if not filecmp.cmp(a, part, shallow=False) or _mark(a) != source:
            raise file_io.Problem("changed")
        expected = part.lstat()
    actual = b.lstat()
    if not os.path.samestat(expected, actual) or (expected.st_size, expected.st_mtime_ns) != (actual.st_size, actual.st_mtime_ns):
        raise file_io.Problem("changed")
    return source, _mark(b)


def _remove(p: Path):
    """Windows won't let go of a file that is read-only."""
    try:
        os.unlink(p)
    except PermissionError:
        mode = os.stat(p).st_mode
        if mode & stat.S_IWRITE:
            raise
        os.chmod(p, mode | stat.S_IWRITE)
        try:
            os.unlink(p)
        except OSError:
            os.chmod(p, mode)
            raise


def carry(a: Path, b: Path):
    """Move one file or folder to a name nothing has."""
    if os.path.lexists(b):
        raise FileExistsError(errno.EEXIST, "already there", str(b))
    try:
        if not a.is_dir() and not a.is_symlink():
            file_io.check_lock(a)
        file_io.claim(a, b)
    except OSError as e:
        if not _same_place(e):
            raise
        if a.is_dir():
            raise Across() from e
        source, copied = _copy_file(a, b)
        if _mark(a) != source or _mark(b) != copied:
            raise file_io.Problem("changed")
        try:
            _remove(a)
        except OSError:
            if _mark(a) == source and _mark(b) == copied:
                _remove(b)  # it is in use, so it stays where it was
            raise


def copy(a: Path, b: Path):
    if not a.is_dir():
        return _copy_file(a, b)
    part = Path(tempfile.mkdtemp(dir=b.parent, prefix=_PART))
    created = part.lstat()
    try:
        shutil.copytree(a, part, symlinks=True, dirs_exist_ok=True, copy_function=lambda src, dst: _copy_file(Path(src), Path(dst)))
        if not os.path.samestat(created, part.lstat()):
            raise file_io.Problem("changed")
        file_io.claim(part, b)
    finally:
        if part.is_dir() and os.path.samestat(created, part.lstat()):
            shutil.rmtree(part, ignore_errors=True)


def weight(p: Path) -> tuple[int, int]:
    """(bytes, files) of a file, or of everything in a folder. Links aren't followed."""
    if not p.is_dir() or p.is_symlink():
        return p.lstat().st_size, 1
    size = n = 0
    for at, dirs, files in os.walk(p):
        for f in files:
            try:
                size += os.lstat(os.path.join(at, f)).st_size
                n += 1
            except OSError:
                pass
    return size, n


def _mark(p: Path) -> list:
    """What a file or folder is, to see that it is still the same one."""
    st = p.lstat()
    if stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and not fs.protected(p.name, st):
        return list(fs.stamp(p, st))  # includes change time even on Windows
    return [st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns]


def _bin_mark(p: Path):
    # Editing a child leaves the directory's own timestamp untouched.
    if p.is_dir():
        from . import deed_files

        tree = deed_files.marks([(p, None)])
        if not tree:
            raise OSError("unverified folder")
        return tree
    return _mark(p)


def _to_bin(p: Path, mark=None) -> Path | None:
    """Into the bin, or OSError with the file where it was. Gives where it is now, if that can be told."""
    mark = mark or _bin_mark(p)
    try:
        before = fs.stamp(p) if not p.is_dir() else None
    except OSError:
        before = None
    now = downloads_bin.recycle(p, lambda: _bin_mark(p) == mark)
    if now is None and before:
        try:
            now, _ = _bin_look()(p.parent, {"mark": before, "trash": None}, {})
        except (OSError, KeyError):
            now = None
    return now


def _bin_look():
    from .downloads_moves import _in_bin

    return _in_bin


def _from_the_web(p: Path) -> bytes:
    """The mark Windows and macOS put on what was downloaded, which makes them ask before starting it."""
    try:
        if IS_WINDOWS:
            with open(f"{p}:Zone.Identifier", "rb") as f:
                return f.read(4000)
        if IS_MAC:
            return subprocess.run(["/usr/bin/xattr", "-p", "com.apple.quarantine", str(p)], capture_output=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return b""


def _mark_it(folder: Path, web: bytes):
    """What came out of a downloaded zip is as much downloaded as the zip."""
    if not web:
        return
    if IS_MAC:
        subprocess.run(["/usr/bin/xattr", "-r", "-w", "com.apple.quarantine", web.decode("utf-8", "replace"), str(folder)], capture_output=True, timeout=120, check=True)
        return
    for at, _, files in os.walk(folder):
        for f in files:
            with open(f"{os.path.join(at, f)}:Zone.Identifier", "wb") as out:
                out.write(web)


def unpack(p: Path, to: Path) -> tuple[Path, int]:
    """Everything in a zip, in one new folder in `to`. Nothing in it can land anywhere else. (that folder, how many files)"""
    part = Path(tempfile.mkdtemp(dir=to, prefix=_PART))
    created = part.lstat()
    try:
        with zipfile.ZipFile(file_io.ready(p)) as z:
            items = []
            for i in z.infolist():
                parts = [safe_name(x) for x in PurePosixPath(i.filename.replace("\\", "/")).parts if x not in ("/", ".", "..")]
                if not parts or parts[0] == "__MACOSX" or parts[-1] == ".DS_Store" or stat.S_ISLNK(i.external_attr >> 16):
                    continue
                items.append((i, parts))
            files = [(i, parts) for i, parts in items if not i.is_dir()]
            if any(i.flag_bits & 1 for i, _ in files):
                raise ActionError(f"{p.name} has a password on it, so you'll have to open that one yourself.")
            size = sum(i.file_size for i, _ in files)
            if size > UNZIPPED or len(files) > IN_A_ZIP:
                raise ActionError(f"There's far too much in {p.name} for an ordinary zip, so I've left it alone.")
            if size > shutil.disk_usage(to).free - 500 * 10**6:
                raise ActionError(f"There isn't enough room on the disk for what's in {p.name}. It needs {_big(size)}.")
            if not items:
                raise ActionError(f"{p.name} is empty.")
            for i, parts in items:
                at = part.joinpath(*parts)
                if i.is_dir():
                    at.mkdir(parents=True, exist_ok=True)
                    continue
                at.parent.mkdir(parents=True, exist_ok=True)
                at = _free(at.parent, at.name)  # two names that only differ in capitals
                with z.open(i) as src, open(at, "xb") as out:
                    shutil.copyfileobj(src, out, 1 << 20)
                try:
                    when = time.mktime((*i.date_time, 0, 0, -1))
                    os.utime(at, (when, when))
                except (ValueError, OverflowError, OSError):
                    pass
        _mark_it(part, _from_the_web(p))
        inside = list(part.iterdir())
        one = inside[0] if len(inside) == 1 and inside[0].is_dir() else None  # it holds just the one folder already
        home = _free(to, one.name if one else safe_name(p.stem))
        if not os.path.samestat(created, part.lstat()):
            raise file_io.Problem("changed")
        file_io.claim(one or part, home)
        return home, len(files)
    except ActionError:  # which is a RuntimeError, as a locked zip's is
        raise
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError, EOFError) as e:
        raise ActionError(f"I can't open {p.name}. It isn't a zip file I know, or it's damaged.") from e
    except subprocess.SubprocessError as e:
        raise ActionError(f"I couldn't mark what's in {p.name} as downloaded, so I've left it zipped.") from e
    finally:
        if part.is_dir() and os.path.samestat(created, part.lstat()):
            shutil.rmtree(part, ignore_errors=True)


def pack(paths: list[Path], to: Path) -> int:
    def failed(error):
        raise error  # os.walk would silently omit an unreadable or disconnected folder

    n = 0
    with file_io.staged(to) as part:
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as z:
            for p in paths:
                if not p.is_dir():
                    z.write(file_io.ready(p), p.name)
                    n += 1
                    continue
                for at, dirs, files in os.walk(p, onerror=failed):
                    here = Path(at)
                    dirs[:] = sorted(d for d in dirs if not (here / d).is_symlink())
                    if not files and not dirs:
                        z.write(here, here.relative_to(p.parent).as_posix())
                    for f in sorted(files):
                        if f != ".DS_Store" and not (here / f).is_symlink():
                            z.write(file_io.ready(here / f), (here / f).relative_to(p.parent).as_posix())
                            n += 1
    return n


def usual(name: str) -> Path | None:
    """The Desktop, Documents and so on that Windows or macOS really uses, which may be OneDrive's."""
    names = _USUAL.get(name.lower())
    if not names:
        return None
    known = [f for f in usual_folders() if f.name.lower() in names and f.is_dir()]
    return known[-1] if known else None


def removable() -> list[Path]:
    """USB sticks and the like that are in."""
    if IS_MAC:
        try:
            return [p for p in Path("/Volumes").iterdir() if p.is_mount() and not p.is_symlink() and os.access(p, os.W_OK)]
        except OSError:
            return []
    if not IS_WINDOWS:
        return []
    import ctypes

    kernel = ctypes.windll.kernel32
    drives = kernel.GetLogicalDrives()
    return [Path(f"{chr(65 + i)}:\\") for i in range(26) if drives >> i & 1 and kernel.GetDriveTypeW(f"{chr(65 + i)}:\\") == 2 and os.path.isdir(f"{chr(65 + i)}:\\")]


def _guarded() -> tuple[list[Path], list[Path]]:
    """(folders nothing is taken from or put in, folders that stay where they are themselves)"""
    env = [os.environ.get(v) for v in ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramData", "APPDATA", "LOCALAPPDATA")] if IS_WINDOWS else []
    fixed = [Path(p) for p in env if p]
    if IS_MAC:
        fixed += [Path(p) for p in ("/System", "/Library", "/Applications", "/usr", "/bin", "/sbin", "/private/etc", "/opt")]
    return fixed, [Path.home(), *usual_folders()]


def _a_programs(p: Path) -> bool:
    return any(_inside(p, f) for f in _guarded()[0]) and not _inside(p, Path(tempfile.gettempdir()))


def _inside(p: Path, folder: Path) -> bool:
    key = lambda x: Path(os.path.normcase(os.path.abspath(x)))
    return key(p).is_relative_to(key(folder))


def may(p: Path, doing: str = "move"):
    """Raises ActionError, speakable, for what he leaves alone. doing: move, delete, rename or copy."""
    fixed, own = _guarded()
    if p.parent == p or any(_inside(f, p) for f in [*own, *fixed]):
        raise ActionError(f"{p.name or 'That'} is one of the folders your computer needs where it is, so I've left it.")
    if p.name.startswith((".jarvis", _PART)) or _inside(ROOT, p) or _inside(p, ROOT) and not _inside(p, ROOT / "workspace"):
        raise ActionError("That's part of me, so I've left it alone.")
    if doing == "copy":
        return
    if _a_programs(p) or IS_MAC and _inside(p, Path.home() / "Library") and not _inside(p, Path.home() / "Library/Mobile Documents"):
        raise ActionError(f"{p.name} belongs to a program, so I've left it alone.")
    if any((d / ".obsidian").is_dir() for d in (p, *p.parents)):
        raise ActionError(f"{p.name} is in one of your vaults, where I could break the links to it. {'Rename' if doing == 'rename' else 'Delete' if doing == 'delete' else 'Move'} it in Obsidian, which mends them.")


class FileMoves:
    def __init__(self, jobs: FileJobs, hands=None, tidy=None, stage=None):
        """jobs: which files are meant, and what "undo that" is told, come from it. hands: actions.ActionRunner. tidy: downloads.Downloads."""
        self.jobs, self.hands, self.tidy, self.stage = jobs, hands, tidy, stage
        self.last: Path | None = None     # the folder just made or filled: "it", "there"
        self._last_at = datetime.min
        self._busy = threading.Lock()

    user = property(lambda self: self.jobs.user)
    files = property(lambda self: self.jobs.files)
    deeds = property(lambda self: self.jobs.deeds)

    # ---------- asked ----------
    def understand(self, text: str) -> Action | None:
        got = understand(text)
        if not got:
            return None
        a, sure = got
        if not sure and a.text in ("move", "copy") and (_NOT_THERE.search(a.to) or self._makes_sound(a.to)):
            return None  # "move it to 8", "put this on the JBL", though files are selected
        if a.text in ("move", "copy") and _IT.fullmatch(a.target) and _a_folder(a.to) and self.files and self.files.candidates():
            return a
        if sure or self.jobs._selected() or a.text in ("move", "copy") and self._there() and re.fullmatch(_THERE, a.to, re.I):
            return a
        return None  # "put this in the bag"

    def _makes_sound(self, where: str) -> bool:
        sound = getattr(self.hands, "sound", None)
        return bool(sound and sound.knows(where))

    def _there(self) -> Path | None:
        return self.last if self.last and (self.jobs.now() - self._last_at).total_seconds() < THERE and self.last.is_dir() else None

    def handle(self, text: str) -> str | None:
        """ "Open it" and "call it Petra", straight after he made or filled a folder."""
        said, folder = _said(text)[0], self._there()
        if not folder:
            return None
        if _OPEN_FOLDER.fullmatch(said) and self.jobs.opener:
            self.jobs.opener(str(folder))
            return f"Opening {folder.name}."
        m = _ITS_NAME.fullmatch(said)
        if m:
            try:
                return self._rename([folder], _name(m["name"]))
            except ActionError as e:
                return str(e)
        return None

    def act(self, target: str, text: str, to: str = "", opens: bool = False) -> str:
        """target: which files, or for new folder, tidy and look, which folder. text: one of HOWS. to: the folder it goes to, or the name."""
        how = re.sub(r"\s+", " ", text).strip().lower()
        how = {"make folder": "new folder", "folder": "new folder", "rename": "name", "sort": "tidy", "organise": "tidy", "organize": "tidy", "by type": "by kind", "by date": "by month"}.get(how, how)
        if not re.fullmatch(HOWS, how):
            raise ActionError("I can move, copy, zip, unzip and delete files, make folders and sort what's in them.")
        what, to = tidy(target), tidy(to)
        if how == "new folder":
            return self._new(what, to, opens)
        if how in ("tidy", "look"):
            if not what:
                raise ActionError("Which folder?")
            folder = self._place(what)
            return self._tidy(folder) if how == "tidy" else self._look(folder)
        if how == "unzip":
            what = re.sub(r"\bfiles?\b", "zip file", what) if what and "zip" not in what.lower() and not re.fullmatch(_THESE, what, re.I) else what
        what = what or "these"
        if how.startswith("by ") and _a_folder(what):
            folder = self._place(what)
            paths = self.jobs._listed(folder)
            if to == "ask":
                self._may_sort(folder)
                if not paths:
                    raise ActionError(f"There are no loose files {self._in(folder)}.")
                return self._ask(f"Shall I put the {self._many(paths)} {self._in(folder)} into a folder for each {how[3:]}?", lambda: self._sort(paths, how, folder), "sorting files into folders")
            return self._sort(paths, how, folder)
        if how == "name":
            if not to:
                raise ActionError("I didn't catch the new name.")
            return self._which(what, lambda p: self._rename(p, to))
        if how in ("move", "copy") and to and re.fullmatch(_BIN_SAID, to, re.I):
            how = "delete"
        if how == "move" and not to:
            raise ActionError("Where shall I put it?")
        return self._which(what, lambda p: self._do(how, p, to, opens))

    def _do(self, how: str, paths: list[Path], to: str, opens: bool) -> str:
        paths = _in_order([Path(os.path.abspath(p)) for p in dict.fromkeys(map(str, paths))])
        if not paths:
            raise ActionError("There are no files there.")
        try:
            for path in paths:
                path.lstat()
        except OSError as e:
            raise ActionError(file_io.message(e)) from e
        if len(paths) > MOST * 10:
            raise ActionError(f"That's {len(paths)} files. I do up to {MOST * 10} at a time.")
        if how == "size":
            return self._size(paths)
        if how == "delete":
            return self._delete(paths)
        if how == "zip":
            return self._zip(paths, to)
        if how == "unzip":
            return self._unzip(paths, to, opens)
        if how.startswith("by "):
            return self._sort(paths, how, paths[0].parent)
        return self._move(paths, to, how == "copy", opens)

    # ---------- which ----------
    def _place(self, name: str, near: Path | None = None) -> Path:
        path, missing = self._find_place(name, near)
        if missing:
            raise ActionError(f"I couldn't find a folder called {missing}{f' {self._in(path)}' if path else ''}.")
        return path

    def _find_place(self, name: str, near: Path | None = None) -> tuple[Path | None, str]:
        """(the folder meant, "") or (the one it would be in, if that was said, and the name nothing has)."""
        name = re.sub(r"^(?:in|into|on|inside|to) ", "", tidy(name), flags=re.I)
        if os.path.isabs(name) and os.path.isdir(name):
            return Path(name), ""
        if re.fullmatch(_HERE_NOW, name, re.I) or re.fullmatch(r"(?:this|the) folder(?: i'm in| i have open)?", name, re.I) and not self._there():
            folder = self.jobs.in_front.folder() if self.jobs.in_front else ""
            if not folder:
                raise ActionError("I can't see which folder you mean. Click on it, then ask me again.")
            return Path(folder), ""
        if re.fullmatch(_THERE, name, re.I):
            if not self._there():
                raise ActionError("Which folder?")
            return self._there(), ""
        m = re.fullmatch(_DRIVE, name, re.I)
        if m:
            drive = Path(f"{(m['letter'] or m['letter2']).upper()}:\\")
            if not IS_WINDOWS or not drive.is_dir():
                raise ActionError(f"I can't find a {(m['letter'] or m['letter2']).upper()} drive.")
            return drive, ""
        if re.fullmatch(rf"(?:my |the |a )?{_USB}", name, re.I):
            sticks = removable()
            if len(sticks) != 1:
                raise ActionError("I can't see a USB stick in this computer." if not sticks else f"There are {len(sticks)} of those in. Tell me which drive, by its letter or name.")
            return sticks[0], ""
        bare = re.sub(r"^(?:my|the) | folder$", "", re.sub(r"^(?:my|the) ", "", name, flags=re.I), flags=re.I)
        path = usual(bare)
        if path:
            return path, ""
        m = _WITHIN.fullmatch(name)
        inner = self._find_place(m["place"], near) if m and (_a_folder(m["place"]) or re.search(r"\bfolder\b", m["what"], re.I)) else None
        if inner and not inner[1]:
            m = _THE_FOLDER.fullmatch(m["what"]) or m
            called = next((v for k, v in m.groupdict().items() if v and k in ("a", "b", "what")), "")
            return self._child(inner[0], re.sub(r"^(?:my|the|a) ", "", called, flags=re.I))
        m = _THE_FOLDER.fullmatch(name)
        called = re.sub(r"^(?:my|the) ", "", (m["a"] or m["b"]) if m else name, flags=re.I)
        for at in (near, usual("desktop")):  # beside what is being moved, before anywhere else
            child = self._child(at, called) if at else (None, called)
            if not child[1]:
                return child
        found = self.jobs._folder(called) if self.files else None
        return (found, "") if found else (None, _name(called))

    @staticmethod
    def _child(folder: Path, called: str) -> tuple[Path, str]:
        try:
            inside = [p for p in folder.iterdir() if p.is_dir()]
        except OSError:
            inside = []
        same = [p for p in inside if p.name.casefold() == called.casefold()] or [p for p in inside if words_in(p.name) == words_in(called) and words_in(called)]
        return (same[0], "") if len(same) == 1 else (folder, _name(called))

    def _which(self, what: str, use) -> str:
        """use(paths), once it is clear which are meant. That can take a "Which one?"."""
        if self.files and _IT.fullmatch(what) and self.files.candidates():
            from .quick_ask import current
            if not current.get():
                def checked(paths):
                    return use(self.jobs._of_kind(paths, what))
                just = self.files.just_found()
                if not just:
                    return self.files.choose_for(self.hands, checked)
                if not just.folder and just in self.files.candidates():
                    return self.files.chosen(just, checked)
        if re.fullmatch(r"(?:this|the open|the current) folder|the folder i(?:'m| am) in", what, re.I):
            chosen = [Path(p) for p in self.jobs._selected() if os.path.isdir(p)]
            return use(chosen or [self._place("this folder")])
        if re.fullmatch(r"(?:that|the new) folder|the folder you (?:just )?made", what, re.I) and self._there():
            return use([self._there()])
        if re.fullmatch(_THESE, what, re.I) or re.fullmatch(r"(?:these|those|the selected) (?:.+ and )?folders?", what, re.I):
            chosen = self.jobs._selected()
            if chosen and all(os.path.isdir(p) for p in chosen):
                return use([Path(p) for p in chosen])
            return use(self.jobs._these(what))
        what = _when_first(re.sub(r"^(?:the )?(?:whole|entire) ", "the ", what, flags=re.I))
        for cut in reversed(list(re.finditer(r" (?:on|in|inside|from|under) ", what))):  # "the photos from Petra in my downloads"
            of, place = what[:cut.start()], what[cut.end():]
            if re.fullmatch(_HERE_NOW, place, re.I) or _a_folder(place):
                folder = self._place(place)
                got = self._of(folder, of)
                if got:
                    return use(got)
                break
        folder = _THE_FOLDER.fullmatch(what)
        if folder or re.fullmatch(rf"(?:my|the) (?:{'|'.join(_USUAL)})", what, re.I):
            return use([self._place(what)])
        said = self.jobs._find(what, use)
        if self.files and self.files.waiting():
            return self.files.choose_for(self.hands, use, lead=said.removesuffix("Which one?").strip())
        return said

    def _of(self, folder: Path, of: str) -> list[Path]:
        """What is loose in a folder and fits: "everything", "all the screenshots", "the physics PDFs older than a month", "the Petra folder"."""
        m = _THE_FOLDER.fullmatch(of)
        if m and not re.match(r"(?:all|every)", of, re.I):
            path, missing = self._child(folder, re.sub(r"^(?:my|the) ", "", m["a"] or m["b"], flags=re.I))
            if missing:
                raise ActionError(f"I couldn't find a folder called {missing} {self._in(folder)}.")
            return [path]
        if _ALL_OF_IT.fullmatch(of):
            return [p for p in folder.iterdir() if not p.name.startswith((".", "~$", _PART)) and p.suffix.lower() not in _SHORTCUTS | {".ini", ".db", ".tmp"} and not p.is_symlink()]
        many = bool(re.match(r"(?:all|every|each|both)\b", of, re.I) or re.search(r"\b(?:files|folders|pdfs|photos|pictures|images|pics|screen ?shots|documents|docs|videos|zips|installers|spreadsheets|presentations|slides|recordings|notes|essays|songs|ones)\b", of, re.I))
        if re.search(r"\b(?:last|latest|newest|most recent)\b", of, re.I):
            return []  # file_jobs counts those
        folders = bool(re.search(r"\bfolders\b", of, re.I))
        paths = [p for p in folder.iterdir() if p.is_dir() and not p.name.startswith(".") and not p.is_symlink()] if folders else self.jobs._listed(folder)
        left = _EVERY.sub("", of.lower().replace("’", "'"))
        old = next((m for m in _OLDER.finditer(left) if m.group()), None)
        now = self.jobs.now()
        if old:
            n = _NUMBER.get(old["n"]) or int(old["n"])
            before = (now - timedelta(days=n * {"day": 1, "week": 7, "month": 30, "year": 365}[old["unit"]])).timestamp()
            paths, left = [p for p in paths if p.stat().st_mtime < before], left[:old.start()] + left[old.end():]
        dated = _dates(left, now)
        if dated:
            since, until, _, left = dated
            paths = [p for p in paths if any(since.timestamp() <= t < until.timestamp() for t in (p.stat().st_mtime, _file(p).created))]
        if re.search(r"\bscreen ?shots?\b", left):
            paths, left = [p for p in paths if _SHOTS.search(p.name)], re.sub(r"\bscreen ?shots?\b", "", left)
        if re.search(r"\binstallers?\b", left):
            paths, left = [p for p in paths if p.suffix[1:].lower() in KINDS["Installers"]], re.sub(r"\binstallers?\b", "", left)
        for kind, said in SAID:
            if said.search(left):
                left = said.sub(" ", left)
                if kind in TYPES:
                    paths = [p for p in paths if p.suffix[1:].lower() in TYPES[kind]]
                break
        words = [w for w in words_in(re.sub(r"'s?\b", "", left)) if w not in _STOP]
        if words:
            paths = [p for p in paths if all(_fits(w, _file(p), False) >= 0.9 for w in words)]
        if not paths:
            raise ActionError(f"I can't see {'any' if many else 'a file'} like that {self._in(folder)}.")
        if len(paths) > 1 and not many:
            exact = [p for p in paths if set(_file(p).words) == set(words)]
            if len(exact) == 1:
                return exact
            raise ActionError(f"There are {len(paths)} like that {self._in(folder)}: {say_names([p.name for p in _in_order(paths)])}. Say the whole name, or select the one you mean.")
        return paths

    # ---------- telling ----------
    def _in(self, folder: Path) -> str:
        """ "on your desktop", "in Petra, on your desktop"."""
        for name, on in (("desktop", "on your desktop"), ("downloads", "in your Downloads"), ("documents", "in your Documents"), ("pictures", "in your Pictures"), ("videos", "in your Videos"), ("music", "in your Music")):
            at = usual(name)
            if at and os.path.normcase(folder) == os.path.normcase(at):
                return on
        name = folder.name or f"the {str(folder)[:1]} drive"
        near = self._in(folder.parent) if any(os.path.normcase(folder.parent) == os.path.normcase(f) for f in map(usual, ("desktop", "downloads", "documents", "pictures", "videos", "music")) if f) else ""
        return f"in {name}{', ' + near if near else ''}"

    @staticmethod
    def _many(paths: list[Path]) -> str:
        folders = sum(p.is_dir() for p in paths)
        files = len(paths) - folders
        parts = [f"{n} {w}{'s' * (n != 1)}" for n, w in ((files, "file"), (folders, "folder")) if n]
        return " and ".join(parts)

    @staticmethod
    def _called(p: Path) -> str:
        return f"the {p.name} folder" if p.is_dir() else _file(p).said

    def _ask(self, question: str, run, about: str) -> str:
        if self.hands is None:
            raise ActionError("I can only do that when I can ask you first.")

        def go():
            try:
                return run()
            except ActionError as e:
                return str(e)
        return self.hands._ask(question, go, about=about)

    def _done(self, what: str, how: dict | None, back: str = "", why: str = "", alone: bool = False):
        if self.files:
            self.files.index.refresh()
        if self.deeds:
            self.deeds.did(what, how, back=back, why=why, alone=alone)

    def _remember(self, folder: Path):
        self.last, self._last_at = folder, self.jobs.now()

    def _soon(self, bytes_: int, run, lead: str) -> str:
        """run(alone) now, or in the background if it takes a while. It says what came of it."""
        if bytes_ < SLOW:
            return unkept(run(False))
        if not self._busy.acquire(blocking=False):
            raise ActionError("I'm still busy with the last big one. Ask me again once that's done.")

        def work():
            try:
                said = run(True)
            except ActionError as e:
                said = str(e)
            except Exception as e:
                print(f"(file move: {e.__class__.__name__}: {e})")
                said = failures.caught(e)
            finally:
                self._busy.release()
            self.jobs.announce(said)
        threading.Thread(target=work, name="files", daemon=True).start()
        return f"{lead}, {self.user}. That's {_big(bytes_)}, so I'll tell you when it's done."

    # ---------- folders ----------
    def _new(self, where: str, name: str, opens: bool) -> str:
        if not where:
            front = self.jobs.in_front.folder() if self.jobs.in_front else ""
            at = Path(front) if front else usual("desktop")
            if at is None:
                raise ActionError("Where shall I make it?")
        else:
            at = self._place(where)
        self._may_fill(at)
        names = [safe_name(n) for n in re.split(r" \+ ", name) if n.strip()] or [_free(at, "New folder").name]
        there = [n for n in names if (at / n).exists()]
        if there:
            if len(names) == 1 and (at / names[0]).is_dir():
                self._remember(at / names[0])
            raise ActionError(f"There's already {'one' if len(names) == 1 else 'a ' + there[0]} {self._in(at)}, {self.user}.")
        made = [self._mkdir(at / n) for n in names]
        self._remember(made[0])
        self._done(f"made {'a folder' if len(made) == 1 else 'folders'} called {_and(names)}", {"do": "moved", "moves": [], "made": [str(p) for p in made]},
                   back="That folder is gone again." if len(made) == 1 else "Those folders are gone again.")
        said = f"Done, {self.user}. {names[0]} is {self._in(at)}." if len(made) == 1 else f"Done, {self.user}. {_and(names)} are {self._in(at)}."
        if not name:
            said = f"Done, {self.user}. It's {self._in(at)}, called {names[0]}. Tell me what to call it."
        if opens and self.jobs.opener:
            self.jobs.opener(str(made[0]))
        return said

    @staticmethod
    def _mkdir(p: Path) -> Path:
        try:
            p.mkdir()
        except OSError as e:
            raise ActionError(f"I'm not allowed to make a folder in {p.parent.name}." if isinstance(e, PermissionError) else f"I couldn't make a folder called {p.name}.") from e
        return p

    @staticmethod
    def _may_fill(folder: Path):
        if _a_programs(folder) or _inside(folder, ROOT) and not _inside(folder, ROOT / "workspace"):
            raise ActionError(f"{folder.name} belongs to a program, so I don't put anything in there.")

    def _rename(self, paths: list[Path], name: str) -> str:
        for p in paths:
            may(p, "rename")
        was = self._there()  # before it has another name
        said = self.jobs._do(paths, _Job("name", _name(name)))
        new = paths[0].with_name(safe_name(_name(name)))
        if len(paths) == 1 and new.is_dir() and was in (paths[0], None):
            self._remember(new)
        return said

    # ---------- moving ----------
    def _move(self, paths: list[Path], to: str, copying: bool, opens: bool) -> str:
        for p in paths:
            may(p, "copy" if copying else "move")
        near = paths[0].parent
        if not to:  # "make a copy of this"
            return self._put(paths, near, copying, opens)
        m = _NEW_ONE.fullmatch(re.sub(r"^(?:in|into|to) ", "", to, flags=re.I))
        if m and not re.match(r"the ", to, re.I):
            name, where = m["name"] or m["name2"], m["where"] or m["where2"]
            inner = None if where else _WITHIN.fullmatch(name)
            if inner and _a_folder(inner["place"]):  # "called Petra on my desktop"
                name, where = inner["what"], inner["place"]
            at = self._place(where) if where else near
            path, missing = self._child(at, _name(_bare(name)))
            return self._put(paths, at / safe_name(missing) if missing else path, copying, opens)
        path, missing = self._find_place(to, near)
        if missing:
            at = path or near
            self._may_fill(at)
            return self._ask(f"There's no folder called {missing}{f' {self._in(path)}' if path else ''}. Shall I make one {self._in(at)} and put {'it' if len(paths) == 1 else f'the {self._many(paths)}'} there?",
                             lambda: self._put(paths, at / safe_name(missing), copying, opens), "a new folder")
        return self._put(paths, path, copying, opens)

    def _put(self, paths: list[Path], to: Path, copying: bool, opens: bool) -> str:
        """All of them into one folder, made if it isn't there."""
        self._may_fill(to)
        todo = [p for p in paths if copying or os.path.normcase(p.parent) != os.path.normcase(to)]
        todo = [p for p in todo if not (os.path.normcase(p) == os.path.normcase(to) and len(todo) > 1)]  # "everything on my desktop", into a folder on it
        if not todo:
            return f"{'It is' if len(paths) == 1 else 'They are'} {self._in(to)} already, {self.user}.".replace("It is", "It's").replace("They are", "They're")
        if any(_inside(to, p) for p in todo):
            raise ActionError("I can't put a folder inside itself.")
        new = not to.exists()
        home = to.parent if new else to
        size = 0
        if copying or any(p.lstat().st_dev != home.stat().st_dev for p in todo):
            size = sum(weight(p)[0] for p in todo)
            if size > shutil.disk_usage(home).free - 50 * 10**6:
                raise ActionError(f"There isn't enough room there for {_big(size)}.")
        made = [str(self._mkdir(to))] if new else []
        return self._soon(size, lambda alone: self._put_now(todo, to, copying, opens, made, alone), "I'm copying it now" if copying else "I'm moving it now")

    def copy_compared(self, source, target, plan, group, tick):
        """Copy a confirmed set of individual files, preserving their subfolders and never replacing a name."""
        from . import folder_diff, version_fs
        from .deeds_kept import made_how

        done, made = {}, {}
        folders = dict(target.dirs.values())
        try:
            source.check(source.root)
            target.check(target.root)
            if sum(f.mark.size for f, _, _ in plan) > shutil.disk_usage(target.root).free - 50 * 10**6:
                return "There isn't enough room for those copies."
            for file, dest, previous in plan:
                tick()
                may(file.path, "copy")
                self._may_fill(dest.parent)
                may(dest)
                source.check(file.path.parent)
                if version_fs.mark(file.path, inside=True) != file.mark or os.path.lexists(dest):
                    raise OSError("file changed")
                if previous and version_fs.mark(previous.path, inside=True) != previous.mark:
                    raise OSError("older file changed")
                folder = target.root
                for part in dest.parent.relative_to(target.root).parts:
                    if folder_diff.folder_key(folder) != folders[folder]:
                        raise OSError("folder changed")
                    child = fs.child(folder, part)
                    if child not in folders:
                        with fs.guard(folder, folders[folder], trash=folder_diff.drive_root(folder)):
                            child.mkdir()
                            folders[child] = made[str(child)] = folder_diff.folder_key(child)
                    folder = child
                key = folders[folder]
                with fs.guard(folder, key, trash=folder_diff.drive_root(folder)), tempfile.TemporaryDirectory(dir=folder) as tmp:
                    with version_fs.staged_copy(Path(tmp), file.path, file.mark, tick) as (part, digest, mark):
                        if file.digest and digest != file.digest:
                            raise OSError("file changed")
                        _mark_it(Path(tmp), _from_the_web(file.path))
                        os.utime(part, ns=(file.mark.modified,) * 2)
                        file_io.sync(part)  # include quarantine and times before the guarded rename
                        ready = fs.stamp(part)
                        if ready[:3] != mark[:3] or folder_diff.folder_key(folder) != key:
                            raise OSError("copy changed")
                        tick()
                        fs.rename(part, dest, ready, fs.directory(Path(tmp)), key, drive_root=folder_diff.drive_root(folder))
                        done[dest] = (key, ready[:-1], digest)
                        # On FAT a rename across directories can change the file number.
                        actual = version_fs.mark(dest, inside=True)
                        if not actual.same_file(ready):
                            if version_fs.digest(dest, actual, check=tick) != digest:
                                raise OSError("output changed")
                            done[dest] = (key, actual[:-1], digest)
                tick("copied")
            said = "Done."
        except version_fs.Paused:
            said = "Stopped copying."
        except (ActionError, OSError, ValueError, version_fs.Unsafe, subprocess.SubprocessError):
            said = "I stopped because a file or folder changed or couldn't be used."
        if not done:
            self._unmake(list(made))
            return said + " Nothing was copied."
        how = made_how(self.deeds.brain, done, made, compared=list(done.values()))
        self.deeds.did(f"copied {len(done):,} file{'s' if len(done) != 1 else ''} after comparing folders", how, group=group,
                       back="The copies are out of the way. Your originals are untouched.")
        if self.files:
            self.files.index.invalidate()
        return f"{said} I copied {len(done):,} of {len(plan):,} without replacing anything. Say “undo that” to take the copies back."

    def for_rule(self, path, mark, root_key, target, target_key, action, name, made):
        """Publish one result under a free name. No cross-drive move, viewer or selected files."""
        from .deeds_kept import made_how

        if action not in ("rename", "move", "month", "copy", "pdf") or not self.deeds:
            raise ActionError("I can't undo that job here.")
        may(path)
        self._may_fill(target)
        dest = _free(target, name)
        if action in ("move", "month", "rename"):
            fs.rename(path, dest, mark, root_key, target_key)
            how = {"do": "moved", "moves": [[str(dest), str(path)]], "made": made, "rule_file": list(mark[:-1]),
                   "rule_folders": [list(target_key), list(root_key)]}
            what = f"moved {unkept(path.name)} to {unkept(target.name)}" if action != "rename" else f"renamed {unkept(path.name)} to {unkept(dest.name)}"
            back = "It's back where it was."
        else:
            # Keep partial output out of the watched folder. Even a name claimed during conversion wins.
            with fs.guard(path.parent, root_key), fs.guard(target, target_key), tempfile.TemporaryDirectory(dir=target) as tmp:
                staged = Path(tmp) / dest.name
                if action == "pdf":
                    self.jobs._run("join", [path], staged)
                else:
                    copy(path, staged)
                if fs.stamp(path) != mark:
                    raise OSError("file changed")
                output = fs.stamp(staged)
                fs.rename(staged, dest, output, fs.directory(Path(tmp)), target_key)
            how = made_how(self.deeds.brain, [dest], made)
            how["rule_output"] = list(output[:-1])
            what = f"made {unkept(dest.name)} in {unkept(target.name)}"
            back = "The new file is out of the way. Your original is untouched."
        # A rule is a separate undo step even when someone is speaking at the same time.
        self.deeds.did(what, how, back=back, group=uuid.uuid4().hex[:8])
        if self.files:
            self.files.index.invalidate()
        return dest

    def _put_now(self, paths, to, copying, opens, made, alone=False) -> str:
        done, left, across = [], [], False
        failure = None
        for p in paths:
            try:
                new = _free(to, p.name)
                (copy if copying else carry)(p, new)
                done.append((p, new))
            except Across:
                across = True
                left.append(p)
            except (OSError, shutil.Error) as e:
                print(f"(couldn't {'copy' if copying else 'move'} a file: {e.__class__.__name__})")
                failure = failure or e
                left.append(p)
        if across and not done:
            self._unmake(made)
            raise ActionError(f"That's on another drive, and I don't move a whole folder across in case something goes wrong halfway. Ask me to copy {self._called(left[0])} there instead.")
        if not done:
            self._unmake(made)
            raise ActionError(file_io.message(failure))
        self._remember(to)
        news = [new for _, new in done]
        if len(news) == 1 and self.files and not news[0].is_dir():
            self.files.found(_file(news[0]))
        one = len(done) == 1
        what = f"{'copied' if copying else 'moved'} {unkept(done[0][0].name) if one else self._many(news)} to {unkept(to.name or str(to))}"
        if copying:
            from .deeds_kept import made_how

            self._done(what, made_how(self.deeds.brain, news, made) if self.deeds else None, back=f"The cop{'y is' if one else 'ies are'} out of the way, and yours {'is' if one else 'are'} as {'it was' if one else 'they were'}.",
                       why="the copies aren't there any more", alone=alone)
        else:
            self._done(what, {"do": "moved", "moves": [[str(b), str(a)] for a, b in done], "made": made}, back="It's back where it was." if one else "They're back where they were.", alone=alone)
        if opens and self.jobs.opener and not alone:
            self.jobs.opener(str(to))
        again = f" There was one with that name already, so it's {news[0].name}." if one and news[0].name != done[0][0].name and to != done[0][0].parent else ""
        trouble = f" I couldn't {'copy' if copying else 'move'} {say_names([p.name for p in left])}. {'It may' if len(left) == 1 else 'They may'} be open somewhere." if left else ""
        whose = self._called(news[0]) if one else self._many(news)
        return f"Done, {self.user}. {whose[:1].upper()}{whose[1:]} {'is' if one else 'are'} {self._in(to)} now.{again}{trouble}"

    @staticmethod
    def _unmake(made: list[str]):
        for folder in reversed(made):
            try:
                os.rmdir(folder)  # only ever an empty one
            except OSError:
                pass

    # ---------- sorting ----------
    def _may_sort(self, folder: Path):
        self._may_fill(folder)
        if any((d / ".obsidian").is_dir() for d in (folder, *folder.parents)):
            raise ActionError("That's one of your vaults, where moving notes about could break the links between them. I've left it.")
        if folder.parent == folder or os.path.normcase(folder) == os.path.normcase(Path.home()):
            raise ActionError("Programs keep their own things there, so I leave it as it is. Name a folder in it, and I'll sort that.")
        names = {p.name.lower() for p in folder.iterdir()}
        if names & {".git", "package.json", "pyproject.toml", "cargo.toml"} or any(n.endswith((".sln", ".xcodeproj")) for n in names):
            raise ActionError(f"{folder.name} is a coding project, which wouldn't work with its files moved about. I've left it.")

    def _tidy(self, folder: Path) -> str:
        if self.tidy is None:
            raise ActionError("Sorting folders is switched off in my settings.")
        downloads = usual("downloads")
        if downloads and os.path.normcase(folder) == os.path.normcase(downloads):
            return self.tidy.start()
        self._may_sort(folder)
        desktop = usual("desktop")
        return self.tidy.start(str(folder), "your desktop" if desktop and os.path.normcase(folder) == os.path.normcase(desktop) else folder.name)

    def _sort(self, paths: list[Path], how: str, home: Path) -> str:
        self._may_sort(home)
        paths = [p for p in paths if not p.is_dir()]
        if not paths:
            raise ActionError(f"There are no loose files {self._in(home)}.")
        for p in paths:
            may(p)

        def folder(p: Path) -> str:
            if how == "by kind":
                ext = p.suffix[1:].lower()
                return next((k for k, exts in KINDS.items() if ext in exts), "Other")
            return f"{taken(p):{ {'by day': '%Y-%m-%d', 'by month': '%Y-%m %B', 'by year': '%Y'}[how] }}"

        made, done, left = [], [], []
        for p in paths:
            to = home / folder(p)
            try:
                if not to.exists():
                    made.append(str(self._mkdir(to)))
                new = _free(to, p.name)
                carry(p, new)
                done.append((p, new))
            except (OSError, ActionError, Across):
                left.append(p)
        if not done:
            self._unmake(made)
            raise ActionError("I couldn't move any of them.")
        self._remember(home)
        into = len({b.parent for _, b in done})
        self._done(f"sorted {self._many([b for _, b in done])} into folders {how}", {"do": "moved", "moves": [[str(b), str(a)] for a, b in done], "made": made}, back="They're back where they were.")
        trouble = f" I couldn't move {say_names([p.name for p in left])}." if left else ""
        return f"Done, {self.user}. {len(done)} file{'s' * (len(done) != 1)}, in {into} folder{'s' * (into != 1)} {how} {self._in(home)}.{trouble} Say undo that if you want them back as they were."

    # ---------- the bin ----------
    def _delete(self, paths: list[Path]) -> str:
        for p in paths:
            may(p, "delete")
        try:
            marks = {p: _bin_mark(p) for p in paths}
        except OSError:
            raise ActionError("I couldn't verify everything in that selection. Select the local files you want to delete and ask me again.") from None
        one = len(paths) == 1
        inside = weight(paths[0])[1] if one and paths[0].is_dir() else 0
        if not one and self.stage:
            listed = "\n".join(f"- `{re.sub('`', ' ', p.name)}`{' (a folder)' if p.is_dir() else ''}" for p in paths[:60])
            self.stage.put_up(f"To the {BIN}", unkept(listed) + (f"\n- *and {len(paths) - 60} more*" if len(paths) > 60 else ""), private=True)
        what = f"{self._called(paths[0])}{f', with {inside} files in it,' if inside > 1 else ''}" if one else f"{'these' if len(paths) < 100 else 'all'} {self._many(paths)}, {say_names([p.name for p in paths])},"
        question = f"Put {unkept(what)} in the {BIN}?"
        asked = self._ask(question, lambda: self._bin(paths, marks), f"what goes in the {BIN}")
        just = self.files.just_found() if one and self.files else None
        if just and Path(just.path) == paths[0] and len(choices := self.files.candidates()) > 1:
            from .messages import position
            from .right_name import other_said

            def change(text):
                if other_said(text) == "":
                    left = [f for f in choices if f != just]
                    if len(left) == 1:
                        return lambda: self.files.chosen(left[0], self._delete)
                    return lambda: self.files.choose_for(self.hands, self._delete, choices)
                if (i := position(text)) is not None:
                    if i < len(choices):
                        return lambda: self.files.chosen(choices[i], self._delete)
                    return lambda: self.files.choose_for(self.hands, self._delete, choices)
            self.hands.pending.answer = change
        self.hands.bind_message()
        self.hands.pending.themselves = True
        self.hands.pending.adjust = lambda text: self.hands.yes_or_no() if unrelated_yes(text) else None
        return asked

    def _bin(self, paths: list[Path], marks: dict) -> str:
        done, lost, left = [], 0, []
        for p in paths:
            try:
                if _bin_mark(p) != marks[p]:
                    raise OSError("it has changed since the question")
                now = _to_bin(p, marks[p])
            except OSError as e:
                print(f"(couldn't put a file in the bin: {e.__class__.__name__})")
                left.append(p)
                continue
            done.append(p)
            if now is None:
                lost += 1
            else:
                marks[p] = [str(now), str(p)]
        if not done:
            raise ActionError(f"I couldn't put {say_names([p.name for p in left])} in the {BIN}, so {'it is' if len(left) == 1 else 'they are'} still there. {'It' if len(left) == 1 else 'They'} may be open, or on a drive with no {BIN}.")
        moves = [marks[p] for p in done if isinstance(marks[p][0], str)]
        one = len(done) == 1
        self._done(f"put {unkept(done[0].name) if one else f'{len(done)} things'} in the {BIN}", {"do": "moved", "moves": moves, "made": [], "bin": True} if moves and not lost else None,
                   back="It's back where it was." if one else "They're back where they were.", why=f"I can't tell where the {BIN} keeps {'it' if one else 'all of them'}. Open it and choose Restore")
        trouble = f" I couldn't delete {say_names([p.name for p in left])}." if left else ""
        return f"Done, {self.user}. {'It is' if one else f'All {len(done)} are' if not left else f'{len(done)} are'} in the {BIN}.{trouble}".replace("It is", "It's")

    # ---------- zips ----------
    def _zip(self, paths: list[Path], name: str) -> str:
        for p in paths:
            may(p, "copy")
        self._may_fill(paths[0].parent)
        stem = name or (paths[0].stem if len(paths) == 1 and not paths[0].is_dir() else paths[0].name if len(paths) == 1 else _in_common(paths) or paths[0].parent.name or "Files")
        to = _free(paths[0].parent, safe_name(f"{stem}.zip"))
        size = sum(weight(p)[0] for p in paths)
        if size > shutil.disk_usage(to.parent).free - 50 * 10**6:
            raise ActionError(f"There isn't enough room on the disk to zip {_big(size)}.")

        def run(alone):
            try:
                n = pack(paths, to)
            except OSError as e:
                raise ActionError(file_io.message(e)) from e
            from .deeds_kept import files_how

            self._done(f"zipped {n} files into {unkept(to.name)}", files_how(self.deeds.brain, [to]) if self.deeds else None, back="The zip is out of the way, and your files are as they were.", alone=alone)
            if self.files:
                self.files.found(_file(to))
            return f"Done, {self.user}. {n} file{'s' * (n != 1)} in one zip called {_file(to).said}, {self._in(to.parent)}, {_big(to.stat().st_size)}."
        return self._soon(size, run, "I'm zipping it now")

    def _unzip(self, paths: list[Path], to: str, opens: bool) -> str:
        zips = [p for p in paths if p.suffix.lower() == ".zip"]
        if not zips:
            raise ActionError("That isn't a zip file. I can open .zip ones, not .rar or .7z." if any(p.suffix.lower() in (".rar", ".7z") for p in paths) else "That isn't a zip file.")
        home = self._place(to, zips[0].parent) if to else None

        def run(alone):
            out, n = [], 0
            for p in zips:
                at = home or p.parent
                self._may_fill(at)
                try:
                    folder, some = unpack(p, at)
                except OSError as e:
                    raise ActionError(file_io.message(e)) from e
                out.append(folder)
                n += some
            from .deeds_kept import made_how

            self._remember(out[0])
            self._done(f"unzipped {unkept(_and([p.name for p in zips]))}", made_how(self.deeds.brain, out) if self.deeds else None, back="What came out of it is out of the way, and the zip is as it was.", alone=alone)
            if opens and self.jobs.opener and not alone:
                self.jobs.opener(str(out[0]))
            return f"Done, {self.user}. {n} file{'s' * (n != 1)}, in {'a folder' if len(out) == 1 else 'folders'} called {_and([o.name for o in out])}, {self._in(out[0].parent)}."
        return self._soon(sum(p.stat().st_size for p in zips), run, "I'm unzipping it now")

    # ---------- only looking ----------
    def _look(self, folder: Path) -> str:
        inside = [p for p in folder.iterdir() if not p.name.startswith((".", "~$")) and p.suffix.lower() not in (".ini", ".db")]
        if not inside:
            return f"There's nothing {self._in(folder)}, {self.user}."
        files = [p for p in inside if not p.is_dir()]
        links = [p for p in files if p.suffix.lower() in _SHORTCUTS]
        counts: dict[str, int] = {}
        for p in files:
            if p not in links:
                kind = next((k for k, exts in KINDS.items() if p.suffix[1:].lower() in exts), "Other")
                counts[kind] = counts.get(kind, 0) + 1
        one = {"Documents": "document", "Pictures": "picture", "Videos": "video", "Music": "music file", "Installers": "installer", "Archives": "zip file", "Other": "other file"}
        said = [f"{n} {one[k]}{'s' * (n != 1)}" for k, n in sorted(counts.items(), key=lambda c: (c[0] == "Other", -c[1]))]
        said += [f"{n} {w}{'s' * (n != 1)}" for n, w in ((len(inside) - len(files), "folder"), (len(links), "shortcut")) if n]
        if self.stage:
            listed = sorted(inside, key=lambda p: (not p.is_dir(), p.name.lower()))
            self.stage.put_up(folder.name, "\n".join(f"- {'**' + p.name + '**' if p.is_dir() else p.name}" for p in listed[:80]) + (f"\n- *and {len(listed) - 80} more*" if len(listed) > 80 else ""), private=True)
        loose = [p for p in files if p not in links]
        newest = max(loose, key=lambda p: p.stat().st_mtime, default=None)
        return f"{self._in(folder)[:1].upper()}{self._in(folder)[1:]}: {_and(said)}.{f' The newest is {_file(newest).said}.' if newest and len(loose) > 1 else ''}"

    def _size(self, paths: list[Path]) -> str:
        size = n = 0
        for p in paths:
            s, f = weight(p)
            size, n = size + s, n + f
        what = self._called(paths[0]) if len(paths) == 1 else self._many(paths)
        what = f"{what[:1].upper()}{what[1:]}"
        return f"{what} {'is' if len(paths) == 1 else 'are'} {_big(size)}{f', with {n} file{'s' * (n != 1)} in it' if len(paths) == 1 and paths[0].is_dir() else ' together' if len(paths) > 1 else ''}, {self.user}."


def make_file_moves(cfg, jobs, hands=None, stage=None) -> FileMoves | None:
    s = cfg.raw.get("file_moves") or {}
    return FileMoves(jobs, hands, stage=stage) if jobs and s.get("enabled", True) else None
