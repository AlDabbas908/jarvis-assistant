"""Jobs on the user's own files, by voice: "turn these into one PDF", "make this small enough to email", "rename these to Petra trip".

"These" are the files selected in the folder window in front, or the document that is open. A file can be described too.
- Joining, making a PDF and shrinking always make a new file beside the first one. The user's own are only read (file_work.py).
- Renaming changes nothing but the name, never the ending (.jpg), and never goes over another file. Every old name is
  written down in deeds.py, so "undo that" puts them all back.
No model is asked, unless the request is in words this file doesn't know: then the planner uses the same `act`.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import subprocess
import sys
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from . import clock, file_io, pdf_page_jobs
from .actions.pc import ActionError
from .actions.runner import Action, plain, tidy
from .commands import ANOTHER_STEP
from .conversation import unkept
from .files import CALLED, OPENABLE, PAPERS, PROGRAMS, SAID, TYPES, File, Want, parse, words_in
from .file_work import NO_WINDOW, SMALLER, TO_PDF, VIDEOS
from .in_front import FOLDERS
from .mac import IS_MAC
from .request_words import PDF, after_preface, pattern
from .media_jobs import MediaJobs
from .other_computer import _free, safe_name

EMAIL = 10               # megabytes that get through anywhere: a file grows by a third inside an email
PLACES = {"email": EMAIL, "discord": 10, "whatsapp": 16}
MOST = 300               # files in one job
MOST_TO_JOIN = 100
WAIT = 420.0             # seconds for one job of file_work
VIDEO_WAIT = 3600.0
OPEN_IT = 300.0          # how long "open it" means what was just made

# ---------- what was said ----------
_KIND = (r"(?:pdfs?|p\.d\.f\.s?|photos?|pictures?|images?|pics?|screen ?shots?|scans?|word (?:files?|documents?|docs?)|power ?points?|presentations?|slides|spreadsheets?|"
         r"documents?|docs?|videos?|clips?|recordings?|files?|pages|items|things|ones?)")
_N = r"(?:\d+|two|three|four|five|six|seven|eight|nine|ten)"
_PICKED = r"(?: (?:i(?:'ve| have)? (?:just )?(?:selected|highlighted|picked|chosen)|(?:that are |that's )?(?:selected|highlighted)|here|that i have open))?"
_THESE = (rf"(?:(?:all|both|each|every one)(?: of)? )?(?:(?:these|this|those|that|them|it|the (?:selected|highlighted|open))\b(?: (?:all|both|{_N}))?(?: {_KIND})?(?: (?:and|or) {_KIND})?(?: files?)?|(?:the|my) (?:{_N} )?{_KIND}(?= (?:i |that |here)))(?: all)?{_PICKED}")
_HERE = rf"(?:(?:all|everything|every)(?: of)?(?: the)?(?: {_KIND})?|the {_KIND}) (?:in|inside|from) (?:this|that|the(?: open)?) folder"
_SRC = rf"(?P<src>{_THESE}|{_HERE})"
_ANY = rf"(?P<src>{_THESE}|{_HERE}|(?:my |the |all |everything |every )?.+?)"
_CALLED = r"(?:,? (?:and )?(?:call(?:ed)?|name(?:d)?|save(?:d)? as|titled)(?: (?:it|that|them|the (?:file|pdf|result)))? (?P<name>.+))?"
_ORDER = r"(?:,? (?:in (?:date order|order of (?:date|when they were (?:made|taken|saved)))|(?:sorted |ordered )?by date|(?:with the )?oldest first|in the order (?:i took them|they were taken)))?"
_ONE = r"(?:one|a single|1|one single|one big|a big)"

# The expanded file grammars are large. Only compile them on a possible file request.
_FILE_VERB = re.compile(r"(?:join|merge|combine|put|stick|stitch|glue|turn|make|convert|change|get|save|create|build|give|export|shrink|compress|squash|squeeze|bring|cut|keep|reduce|lower|"
                        r"rename|re-name|re name|call|name|number|add|remove|take|drop|delete|replace|swap) ", re.I)
_JOIN = (
    rf"(?:join|merge|combine|put|stick|stitch|glue|turn|make|convert|change|get|save) {_ANY}(?: together| up| all)? (?:in|into|to|as|in to) {_ONE} (?:pdf|file|document|p\.d\.f)(?: file| document)?(?P<order>{_ORDER}){_CALLED}",
    rf"(?:join|merge|combine|stitch) {_ANY}(?: together| up)?(?: (?:in|into|to|as) an? (?:pdf|file|document)(?: file| document)?)?(?P<order>{_ORDER}){_CALLED}",
    rf"(?:make|create|build|give me) {_ONE} pdf (?:out of|from|of|with) {_ANY}(?P<order>{_ORDER}){_CALLED}")
_PDF = (
    rf"(?:turn|convert|change|make|save|export|put) {_ANY} (?:(?:in|into|to|as|in to) )?(?P<many>an? |separate |their own |individual )?(?:{PDF}s?|p\.d\.f\.?)(?: files?| documents?)?(?P<each> each)?(?P<order>{_ORDER}){_CALLED}",
    rf"(?:make|create|give me) (?P<many>an? )pdf (?:out of|from|of|with|version of) {_ANY}(?P<order>{_ORDER}){_CALLED}")
_WORD = r"(?:an? )?(?:editable )?(?:(?:microsoft )?word(?: (?:doc(?:ument)?|file|copy|version))?|\.?docx)"
_TO_WORD = (
    rf"(?:turn|convert|change|make|save|export|put) (?P<src>.+?) (?:into|in to|as|to) {_WORD}",
    rf"make (?P<src>.+?) (?=an? ){_WORD}",
    rf"(?:make|create|give me) {_WORD} (?:of|from|out of) (?P<src>.+)")
_SIZE = r"(?P<size>\d+(?:\.\d+)?|one|two|three|four|five|ten|twenty) ?(?P<unit>k|kb|kilobytes?|m|mb|mbs|meg|megs|megabytes?|g|gb|gigabytes?)"
_FOR = r"(?: (?:so (?:that )?)?(?:to|enough to|enough for|for|(?:so )?i can|it can|that i can|it fits in|to fit in|to go in)(?: be)?(?: (?:e-?mail(?:ed)?(?: (?:it|them))?|send(?: (?:it|them))?(?: (?:by|on|over|in) )?|sent(?: (?:by|on|over|in))?|share(?: (?:it|them))? on|an?|on))*(?: (?P<where>e-?mail|discord|whatsapp|whats ?app))?)"
_TO = rf"(?: (?:down )?(?:to |under |below |less than |smaller than |at most |no more than |to under |to less than |to below )+(?:about |around )?{_SIZE})"
_SHRINK = (
    rf"(?P<verb>shrink|compress|squash|squeeze) {_ANY}(?: down)?(?:{_TO}|{_FOR})?",
    rf"(?:make|get) {_ANY} (?:(?:a (?:lot|bit|little) |much )?(?P<small>smaller|lighter)|(?P<fit>small enough|light enough))(?:{_TO}|{_FOR})?",
    rf"(?:make|get|bring|cut|keep) {_ANY}{_TO}",
    rf"(?:reduce|cut|bring down|lower) (?:the )?(?:file )?size of {_ANY}(?:{_TO}|{_FOR})?")
_NAMES = rf"(?:the (?:file ?)?names? of {_SRC}|(?P<src2>{_THESE})(?:'s|s')? (?:file ?)?names?|(?:the |all the |every )(?:file ?)names?|{_SRC.replace('?P<src>', '?P<src3>')})"
_RENAME = rf"(?:rename|re-name|re name) {_ANY} (?:to|as|into) (?P<name>.+)"
_CALL = rf"(?:call|name) (?P<src>(?:all )?(?:of )?(?:these|this|those|that) (?:{_N} )?{_KIND}{_PICKED}) (?P<name>.+)"
_BY_DATE = rf"(?:rename|name) {_ANY} (?:by|after|with|to) (?:the |their |its )?(?:dates?|days?|when (?:they were|it was) (?:taken|made))(?: (?:they were |it was )?(?:taken|made))?"
_NUMBER = rf"(?:number {_SRC}(?: in order)?|(?:rename|name) {_SRC.replace('?P<src>', '?P<src4>')} (?:with|by) numbers?)"
_ADD = rf"(?:add|put|stick) (?P<words>.+?) (?:to|at|on|in) (?:the )?(?P<end>start|front|beginning|end|back) of {_NAMES}"
_DROP = rf"(?:remove|take|drop|cut|delete|get rid of) (?:the (?:word|words|part) )?(?P<words>.+?) (?:from|out of|off) {_NAMES}"
_SWAP = rf"(?:replace|swap|change) (?P<words>.+?) (?:with|for|to) (?P<new>.+?) in {_NAMES}"
_OPEN = r",? and (?:then )?(?:open|show(?: me)?|pull up) (?:it|them|that|the (?:pdf|file|result))(?: up)?(?: (?:for|to) me)?$"
_OPEN_MADE = re.compile(r"(?:open|show(?: me)?|pull up|let me see|let's see)(?: up)? (?:it|that|them|the (?:new )?(?:pdf|file|document|photo|picture|video|copy))(?: up)?", re.I)
_NOT_FILES = re.compile(r"\b(?:text|paragraphs?|sentences?|words?|volume|brightness|font|e-?mails?|messages?|timers?|alarms?|reminders?|playlists?|songs?|calendar|events?|meetings?|windows?|tabs?|screens?|"
                        r"display|hologram|orb|contacts?|groups?|chats?|projects?|pipelines?|vaults?|layouts?|thread|essay plan|yourself|you|me|him|her|computers?|everyone|accounts?|lists?|bill|time)\b", re.I)
_BARE = re.compile(r"(?:this|that|it|these|those|them|(?:all|both) of (?:these|those|them)|them all|these all)", re.I)
_IT = re.compile(r"(?:it|that|that (?:one|pdf|file|document|photo|video))", re.I)
_FILE_WORD = re.compile(rf"\b{_KIND}\b", re.I)
_COUNTED = re.compile(rf"(?:(?:the|my) )?(?:(?:last|latest|newest|most recent) (?P<n>{_N})|(?P<m>{_N}) (?:latest|newest|most recent|last)) (?P<what>.+)", re.I)
_IN_FOLDER = re.compile(r"(?:all|everything|every(?: single)?(?: one)?)?(?: ?of)?(?: ?(?:the|my))?(?: ?(?P<kind>.+?))? ?(?:in|inside|from) (?:my |the )?(?P<folder>.+?)(?: folder)?", re.I)
_NUMBERS = {w: i for i, w in enumerate("one two three four five six seven eight nine ten".split(), 1)} | {"twenty": 20}


def understand(text: str) -> tuple[Action, bool] | None:
    """(what to do, whether it is plainly about files) for a request like the ones above, else None."""
    said = re.sub(r"^(?:(?:can|could|would) you |i want to |i need to |let's )+", "", tidy(plain(after_preface(text))), flags=re.I)
    said, opens = re.subn(_OPEN, "", said, flags=re.I)
    if len(said.split()) > 40 or ANOTHER_STEP.search(said) and not re.match(r"(?:put|add) ", said, re.I):
        return None
    if not opens and (pages := pdf_page_jobs.understand(said)):
        return pages
    got = _parse(said)
    if not got:
        return None
    what, how, to = got
    what = re.sub(r"\s+", " ", what).strip(" ,")
    pointed = re.fullmatch(rf"{_THESE}|{_HERE}", what, re.I)
    if not pointed and _NOT_FILES.search(re.sub(_KIND, "", what, flags=re.I)):
        return None
    if not pointed and not (_FILE_WORD.search(what) or set(words_in(what)) & (PAPERS | {"essay", "draft"}) or re.search(r"\.\w{2,4}$", what)):
        return None  # "combine Omar and Sara"
    sure = "pdf" in f"{how} {said}".lower() or not _BARE.fullmatch(what)
    return Action("file_job", target=what, text=how, to=to, subject="open" if opens else ""), sure


def _parse(said: str) -> tuple[str, str, str] | None:
    """(which files, what to do in the words `act` takes, the name or words for it)"""
    if not _FILE_VERB.match(said):
        return None
    for p in _TO_WORD:
        if m := pattern(p, re.I).fullmatch(said):
            src = re.sub(rf"\b(?:{PDF}|p\.d\.f\.?)\b\.?", "PDF", m["src"], flags=re.I)
            if re.search(r"\bPDF\b", src) or re.fullmatch(r"(?:turn|convert) (?:it|this|that) .+", said, re.I):
                if re.fullmatch(rf"(?:(?:the|this|that|my) )?(?:(?:open|selected|current) )?PDF(?: file| document)?{_PICKED}", src, re.I):
                    src = "this PDF"
                return src, "word", ""
    for p in _JOIN:
        m = pattern(p, re.I).fullmatch(said)
        if m:
            return m["src"], f"join{' by date' if m['order'] else ''}", _name(m["name"])
    for p in _PDF:
        m = pattern(p, re.I).fullmatch(said)
        if m:
            many = re.fullmatch(r"an? ", m["many"] or "", re.I) and not m.groupdict().get("each") and not re.match(r"each|every one", m["src"], re.I)
            one = many and re.search(r"\b(?:these|those|them|all|both|photos|pictures|images|files|documents|scans|screenshots|pages)\b", m["src"], re.I)
            return m["src"], f"{'join' if one else 'pdf'}{' by date' if one and m['order'] else ''}", _name(m["name"])
    for p in _SHRINK:
        m = pattern(p, re.I).fullmatch(said)
        if m:
            g = m.groupdict()
            if g.get("size"):
                n = float(_NUMBERS.get(g["size"].lower()) or g["size"])
                n *= {"k": 0.001, "g": 1000}.get(g["unit"][0].lower(), 1)
                return m["src"], f"shrink to {n:g} MB", ""
            where = (g.get("where") or "").lower().replace(" ", "").replace("-", "")
            if where or g.get("fit") or re.search(r"\b(?:e-?mail|send)\b", said[m.end("src"):], re.I):
                return m["src"], f"shrink to {PLACES[where or 'email']} MB", ""
            return m["src"], "shrink", ""
    m = pattern(_BY_DATE, re.I).fullmatch(said)
    if m:
        return m["src"], "by date", ""
    m = pattern(_NUMBER, re.I).fullmatch(said)
    if m:
        return m["src"] or m["src4"], "number", ""
    for p, how in ((_ADD, ""), (_DROP, "drop"), (_SWAP, "swap")):
        m = pattern(p, re.I).fullmatch(said)
        if m:
            what = re.sub(" file$", "", m["src"] or m["src2"] or m["src3"] or "these", flags=re.I)
            if m["src3"] and not re.search(r"\bnames?\b", said, re.I):
                return None  # "remove the red eye from this photo"
            words = _bare(m["words"])
            return what, how or ("end" if m["end"].lower() in ("end", "back") else "start"), f"{words} -> {_bare(m['new'])}" if how == "swap" else words
    m = pattern(_RENAME, re.I).fullmatch(said) or pattern(_CALL, re.I).fullmatch(said)
    return (m["src"], "name", _name(m["name"])) if m else None


def _bare(words: str) -> str:
    return re.sub(r"^(?:the (?:word|words|date|name) (?=\S))|^[\"“”']+|[\"“”']+$", "", words.strip()).strip()


def _name(name: str | None) -> str:
    """A name as it was said, for a file."""
    name = _bare(name or "")
    name = re.sub(r" ?\bunderscore\b ?", "_", re.sub(r" (?:dash|hyphen) ", " - ", name, flags=re.I), flags=re.I)
    m = re.search(r"(?:\.| dot )([a-z0-9]{2,5})$", name, re.I)
    if m and m[1].lower() in OPENABLE:
        name = name[:m.start()]
    return name[:1].upper() + name[1:]


# ---------- telling ----------
def _and(items: list[str]) -> str:
    return f"{', '.join(items[:-1])} and {items[-1]}" if len(items) > 1 else "".join(items)


def _big(n: int) -> str:
    if n < 950_000:
        k = max(1, round(n / 1000))
        return f"{k} kilobyte{'s' * (k != 1)}"
    m = n / 1e6
    return f"{m:.1f}".removesuffix(".0") + " megabytes" if m < 10 else f"{round(m)} megabytes" if m < 1000 else f"{m / 1000:.1f} gigabytes"


def _file(path) -> File:
    st = os.stat(path)
    return File(str(path), st.st_mtime, getattr(st, "st_birthtime", st.st_mtime))


def _of_photos(paths: list[Path]) -> list[Path]:
    return [p for p in paths if p.suffix[1:].lower() in TYPES["picture"] - {"svg"}]


def _in_order(paths: list[Path]) -> list[Path]:
    """As a folder shows them by name: page 2 before page 10."""
    return sorted(paths, key=lambda p: [(0, int(x), "") if x.isdecimal() else (1, 0, x) for x in re.findall(r"\d+|\D+", p.name.lower())])


def taken(path: Path) -> datetime:
    """When a photo was taken, or else when a file was last saved."""
    if path.suffix.lower() in (".jpg", ".jpeg", ".tif", ".tiff", ".webp"):
        from PIL import Image

        try:
            with Image.open(path) as im:
                exif = im.getexif()
                return datetime.strptime(str(exif.get_ifd(0x8769).get(0x9003) or exif.get(0x0132))[:19], "%Y:%m:%d %H:%M:%S")
        except (OSError, ValueError, SyntaxError, AttributeError, Image.DecompressionBombError):  # the last is a phone's 200 megapixels
            pass
    return datetime.fromtimestamp(path.stat().st_mtime)


def _in_common(paths: list[Path]) -> str:
    """What several names start with: "Petra" of "Petra 1" and "Petra 2"."""
    start = os.path.commonprefix([p.stem for p in paths])
    if any(p.stem[len(start):len(start) + 1].isalpha() and start[-1:].isalpha() for p in paths):
        start = start.rpartition(" ")[0]  # not half a word
    start = re.sub(r"[\s_\-(\[.,]*\d*[\s_\-(\[.,]*$", "", start)
    return start if len(re.sub(r"[\W\d_]", "", start)) > 3 else ""


# ---------- names ----------
def move(moves: list[tuple[Path, Path]]):
    """Give every file its new name, or none of them. Two may swap names. Raises ActionError, speakable."""
    keys = lambda paths: {os.path.normcase(os.path.abspath(p)) for p in paths}
    own = keys(a for a, _ in moves)
    if len(keys(b for _, b in moves)) < len(moves):
        raise ActionError("Two of them would end up with the same name, so I've left them all as they are.")
    for a, b in moves:
        if not os.path.lexists(a):
            raise ActionError(f"{a.name} isn't there any more, so I've left the names as they are.")
        if os.path.lexists(b) and not keys([b]) & own and not os.path.samestat(os.lstat(a), os.lstat(b)):  # the same one: on a Mac, "petra" to "Petra"
            raise ActionError(f"There's already another file called {b.name} there, so I've left the names as they are.")
    done: list[tuple[Path, Path]] = []
    try:
        between = []
        token = secrets.token_hex(6)
        for i, (a, b) in enumerate(moves):  # two files can swap names
            t = a.with_name(f".jarvis {token} {i}{a.suffix}")
            file_io.claim(a, t)
            done.append((a, t))
            between.append((t, b))
        for t, b in between:
            if os.path.lexists(b):  # it has appeared since
                raise FileExistsError(b)
            file_io.claim(t, b)
            done.append((t, b))
    except OSError as e:
        restored = True
        for a, b in reversed(done):
            try:
                if os.path.lexists(a):
                    raise FileExistsError
                file_io.claim(b, a)
            except OSError:
                restored = False
        if not restored:
            raise ActionError("I couldn't put every name back. Check the folder for hidden files starting with .jarvis.") from None
        name = Path(e.filename or moves[0][0]).name
        name = next((a.name for a, t in done if t.name == name), name)
        if file_io.reason(e) == "locked":
            raise ActionError(f"I couldn't rename {name} because it's locked, so close it and ask me again.") from e
        raise ActionError(file_io.message(e)) from e


@dataclass
class _Job:
    how: str
    to: str = ""
    opens: bool = False


class FileJobs:
    NOUN = "a file"

    def __init__(self, files=None, in_front=None, opener=None, user: str = "sir", now=clock.now, work=None):
        """files: files.Files. in_front: in_front.InFront, or a function that makes it. opener: opens a file."""
        self.files, self._front, self.opener, self.user, self.now = files, in_front, opener, user, now
        self.cloud_wait = file_io.CLOUD_WAIT
        self.work = work or run_work
        self.deeds = None                        # deeds.Deeds, set by Brain
        self.unsaved = lambda path: None         # saved.Saved.changed_in_office
        self.announce = lambda text: None        # for a video, which takes its time. Set by main
        self.made: list[Path] = []               # what "open it" opens
        self._made_at = datetime.min
        self._made_file = None
        self._videos = threading.Lock()
        self.edits = MediaJobs(self)
        self.gifs = True
        self.pdf_pages = True
        self.pdf_to_word = True
        self.pdf_stamps = True
        self.pdf_group = ""  # a PDF made after a question still answers to “open it”

    # ---------- asked ----------
    def understand(self, text: str) -> Action | None:
        from .halfway import corrected_measure

        edit = self.edits.understand(corrected_measure(text) or text)
        if edit:
            return edit
        got = understand(text)
        if not got:
            return None
        a, sure = got
        if a.text.startswith("pages ") or a.text == "word":
            if not (self.pdf_to_word if a.text == "word" else self.pdf_pages) or (a.text.startswith("pages stamp ") and not self.pdf_stamps):
                return None
            if sure:
                return a
            try:
                pdf_page_jobs.source(self, a.target)
                return a
            except ActionError:
                return None
        if sure or self._selected():
            return a
        return None  # "make this smaller", with no files selected, may be about anything

    def just_made(self):
        """A wait for a follow-up must not restart when the local clock goes back."""
        return self._made_at != datetime.min and 0 <= clock.elapsed(self.now(), self._made_at).total_seconds() < OPEN_IT

    def handle(self, text: str) -> str | None:
        """ "Open it", just after something was made."""
        sent = self.edits.send(text)
        if sent:
            return sent
        if not self.made or not self.just_made() or not _OPEN_MADE.fullmatch(tidy(plain(text))):
            return None
        made, self.made = self.made, []
        try:
            said = self._show(made)
        except OSError as e:
            said = file_io.message(e)
        return unkept(said) if self.pdf_group or made[0].suffix == ".gif" else said

    def _show(self, made: list[Path]) -> str:
        path = made[0]
        file_io.ready(path, check_office=False)
        if self._made_file and self._made_file.path == str(path) and not self._made_file.unchanged():
            return file_io.MESSAGES["changed"]
        if self.opener is None:
            return f"It's {self.files._place(_file(path)) if self.files else path.parent}, {self.user}."
        if len(made) > 1:
            self.opener(str(path.parent))
            return "Here's their folder."
        self.opener(str(path))
        return f"Opening {_file(path).said}."

    def act(self, target: str, text: str, to: str = "", opens: bool = False) -> str:
        """target: which files. text: join, pdf, word, shrink (to 10 MB), name, number, by date, start, end, drop or swap. to: the name or words for it."""
        how = re.sub(r"\s+", " ", text).strip().lower()
        if how == "word":
            from .pdf_jobs import source
            from .pdf_to_word import summary
            from .pdf_work import identity

            if not self.pdf_to_word:
                raise ActionError("Turning PDFs into Word documents is switched off in my settings.")
            try:
                src = source(self, "this" if tidy(target).lower() == "these" else tidy(target))
                if src.is_symlink():
                    raise ActionError("Select the PDF itself in its folder.")
                dst = _free(src.parent, safe_name(f"{src.stem}.docx"))
                expected = identity(file_io.ready(src, wait=self.cloud_wait))
                report = self._run("word", [src], dst, expected=expected)
                return self._made([dst], "converted a PDF to Word", _Job(how, opens=opens), summary(dst, report))
            except OSError as e:
                raise ActionError(file_io.message(e)) from e
        if not re.fullmatch(r"join(?: by date)?|pdf|shrink(?: to [\d.]+ ?mb)?|name|number|by date|start|end|drop|swap", how):
            raise ActionError("I can join files, turn them into a PDF, make them smaller or rename them.")
        job = _Job(how, _name(to) if how in ("name", "pdf") or how.startswith("join") else to.strip(), opens)
        if how in ("name", "start", "end", "drop", "swap") and not job.to:
            raise ActionError("I didn't catch the new name." if how == "name" else "I didn't catch what to change in the names.")
        try:
            return self._find(tidy(target) or "these", lambda paths: self._do(paths, job))
        except OSError as e:
            raise ActionError(file_io.message(e)) from e

    # ---------- which files ----------
    @property
    def in_front(self):
        if callable(self._front):
            self._front = self._front()
        return self._front

    def in_front_now(self) -> list[str]:
        """The files selected in the folder in front, or the document that is open there."""
        try:
            return [str(p) for p in self._these("this")]
        except ActionError:
            return []

    def _selected(self) -> list[str]:
        """What is selected in the folder in front."""
        from .given_files import shared_file

        if shared := shared_file.get():
            return [str(shared)]
        try:
            w = self.in_front._window() if self.in_front else None
            return self.in_front._selected(w) if w is not None and w.exe.lower() in FOLDERS else []
        except ActionError:
            return []

    def _find(self, what: str, use) -> str:
        if re.fullmatch(_HERE, what, re.I):
            folder = self.in_front.folder() if self.in_front else ""
            if not folder:
                raise ActionError("I can't see which folder you mean. Click on it, then ask me again.")
            return use(self._of_kind(self._listed(Path(folder)), what))
        if re.fullmatch(_THESE, what, re.I):
            return use(self._these(what))
        if self.files is None:
            raise ActionError("Select the files in their folder first, then ask me again.")
        m = _COUNTED.fullmatch(what)
        if m:
            n = m["n"] or m["m"]
            n = _NUMBERS.get(n.lower()) or int(n)
            want = parse(f"latest {m['what']}", self.now(), told=True)
            found = self.files.matching(want)[:n] if want else []
            if len(found) < n:
                raise ActionError(f"I only found {len(found)} like that, so I've left it. Select them in their folder and ask me again." if found else f"I couldn't find {what}.")
            return use([Path(f.path) for f in found])
        if re.match(r"(?:all|every|the \w+s\b|my \w+s\b)", what, re.I):
            m = _IN_FOLDER.fullmatch(what)
            folder = self._folder(m["folder"]) if m else None
            if folder:
                return use(self._of_kind(self._listed(folder), m["kind"] or ""))
            if re.match(r"(?:all|every)", what, re.I):  # anywhere on the computer is too much to go by a guess
                raise ActionError("Select the files in their folder first, then ask me again, so that I get the right ones.")
        parts = [p for p in re.split(r",? and |, | \+ ", what) if p.strip()]
        if len(parts) > 1:
            return use([self._the_one(p) for p in parts])
        said = self.files.to_send(what, lambda f: self._chosen(f, use), verb="use")
        if said is None:
            raise ActionError(f"I couldn't find {what} in your folders. Select it in its folder and ask me again.")
        return said

    def _chosen(self, f: File, use) -> str:
        """It was found, perhaps only once the user had said which."""
        try:
            return use([Path(f.path)])
        except ActionError as e:
            return str(e)

    def _these(self, what: str, *, fallback: Path | None = None) -> list[Path]:
        from .given_files import shared_file
        from .quick_ask import current

        if shared := shared_file.get():
            return self._of_kind([shared], what)
        just = self.files.just_found() if self.files and not current.get() else None
        if just and not just.folder and _IT.fullmatch(what):
            return [Path(just.path)]
        kind, paths = self.in_front.look() if self.in_front else ("", None)
        if kind != "files":
            if fallback and not current.get():
                return [fallback]
            paths = [just.path] if just and not just.folder and re.match(r"(?:this|that|it)\b", what, re.I) else []
        if not paths:
            raise ActionError("I can't tell which files you mean. Select them in their folder, then ask me again.")
        return self._of_kind([Path(p) for p in paths], what)

    @staticmethod
    def _of_kind(paths: list[Path], what: str) -> list[Path]:
        """Those of the kind that was said, if one was: "these photos"."""
        kinds = [k for k, r in SAID if r.search(re.sub(r"\bscans?\b", "", what.lower())) and k in TYPES and k not in ("document",)]
        if not kinds:
            return paths
        fits = [p for p in paths if any(p.suffix[1:].lower() in TYPES[k] for k in kinds)]
        if not fits:
            raise ActionError(f"I can't see {CALLED[kinds[0]]} there.")
        return fits

    @staticmethod
    def _listed(folder: Path) -> list[Path]:
        return [p for p in folder.iterdir() if p.is_file() and not p.name.startswith((".", "~$")) and p.suffix.lower() not in (".ini", ".db", ".tmp", ".lnk")]

    def _folder(self, name: str) -> Path | None:
        words = [w for w in words_in(name) if w not in ("folder", "my", "the")]
        found = [f for f in self.files.matching(Want(words=words, order=words, kind="folder")) if set(f.words) == set(words)] if words else []
        found.sort(key=lambda f: len(Path(f.path).parts))
        if len(found) > 1 and len(Path(found[0].path).parts) == len(Path(found[1].path).parts):
            raise ActionError(f"There are several folders called {found[0].said}. Open the one you mean, select the files and ask me again.")
        return Path(found[0].path) if found else None

    def _the_one(self, what: str) -> Path:
        want = parse(what, self.now(), told=True)
        found = self.files.matching(want) if want else []
        if want and found and not want.latest:
            from .files import score

            top = max(score(want, f) for f in found)
            found = [f for f in found if score(want, f) >= top - 0.05]
        if not found:
            raise ActionError(f"I couldn't find {what}. Select the files in their folder and ask me again.")
        if len(found) > 1 and not want.latest:
            raise ActionError(f"Several files fit {what}, and I'd rather not guess. Select the ones you mean in their folder and ask me again.")
        return Path(found[0].path)

    # ---------- doing it ----------
    def _do(self, paths: list[Path], job: _Job) -> str:
        paths = [Path(os.path.abspath(p)) for p in dict.fromkeys(map(str, paths))]
        naming = job.how in ("name", "number", "by date", "start", "end", "drop", "swap")
        if any(p.is_dir() for p in paths) and not (job.how == "name" and len(paths) == 1):
            raise ActionError("There's a folder among those. I only do this with files.")
        most = MOST_TO_JOIN if job.how.startswith("join") else MOST
        if len(paths) > most:
            raise ActionError(f"That's {len(paths)} files. I do up to {most} at a time.")
        if not paths:
            raise ActionError("There are no files there.")
        try:
            for path in paths:
                file_io.ready(path, wait=self.cloud_wait if not naming else 0)
        except OSError as e:
            raise ActionError(file_io.message(e)) from e
        paths = _in_order(paths)
        if naming:
            return self._rename(paths, job)
        if job.how.startswith("shrink"):
            return self._shrink(paths, job)
        if job.how.endswith("by date"):
            paths.sort(key=taken)
        return self._join(paths, job) if job.how.startswith("join") else self._pdfs(paths, job)

    def _run(self, job: str, files: list[Path], to: Path, wait: float = WAIT, watch=None, **more) -> dict:
        request = {"job": job, "files": [str(p) for p in files], "to": str(to), **more}
        done = self.work(request, wait, watch=watch) if watch and self.work is run_work else self.work(request, wait)
        if done.get("error"):
            raise ActionError(f"{done['error'].rstrip('.')}.")
        return done

    def _made(self, paths: list[Path], what: str, job: _Job, said: str, alone: bool = False, edit=None, group="") -> str:
        """Write it down, and say so."""
        self.made, self._made_at = paths, clock.fixed(self.now())
        self._made_file = _file(paths[0]).listed()
        self.pdf_group = self.deeds.group if self.deeds and (job.how.startswith("pages ") or job.how == "word") else ""
        if self.files:
            self.files.index.refresh()
            self.files.found(self._made_file)
        if self.deeds:
            if edit:
                self.deeds.did(what, edit, group=group, kept=job.how != "sign")
            elif alone:
                self.deeds.finished(what, paths)
            else:
                from .deeds_kept import files_how

                how = files_how(self.deeds.brain, paths)
                if how and job.how.startswith("pages stamp "):
                    how["pdf_stamp"] = True
                self.deeds.did(what, how, back=f"{'That file is' if len(paths) == 1 else 'Those files are'} out of the way, and yours are as they were.",
                               why="what I made isn't there any more")
        if job.opens and not alone and job.how in ("sign", "word"):
            from .conversation import unkept

            return f"{said} {unkept(self._show(paths))}"
        return f"{said} {self._show(paths)}" if job.opens and not alone else said

    def _where(self, path: Path) -> str:
        return self.files._place(_file(path)) if self.files else f"in {path.parent.name}"

    def _not_saved(self, paths: list[Path]) -> str:
        """Word may have changes that aren't on the disk yet."""
        late = []
        for p in paths:
            try:
                if p.suffix[1:].lower() in TYPES["word"] | TYPES["slides"] and self.unsaved(str(p)):
                    late.append(_file(p).said)
            except Exception as e:
                print(f"(couldn't see whether {p.name} is saved: {e})")
        return f" You have changes in {_and(late)} that aren't saved, so they're not in it." if late else ""

    def _join(self, paths: list[Path], job: _Job) -> str:
        if len(paths) == 1:
            if paths[0].suffix.lower() == ".pdf":
                raise ActionError("That's only one PDF. Select all the ones you want joined, then ask me again.")
            return self._pdfs(paths, job)
        self._can(paths, TO_PDF, "I can only put PDFs, pictures, Word documents and presentations in a PDF")
        common = _in_common(paths)
        to = _free(paths[0].parent, safe_name(f"{job.to or common or f'{paths[0].stem} (joined)'}.pdf"))
        done = self._run("join", paths, to)
        return self._made([to], f"joined {len(paths)} files into {to.name}", job,
                          f"Done, {self.user}. All {len(paths)} are in one PDF of {done['pages']} pages, called {_file(to).said}, {self._where(to)}.{self._not_saved(paths)}")

    def _pdfs(self, paths: list[Path], job: _Job) -> str:
        todo = [p for p in paths if p.suffix.lower() != ".pdf"]
        if not todo:
            raise ActionError(f"{'That is' if len(paths) == 1 else 'Those are'} already {'a PDF' if len(paths) == 1 else 'PDFs'}.".replace("That is", "That's"))
        self._can(todo, TO_PDF, "I can only turn pictures, Word documents and presentations into PDFs")
        made, pages = [], 0
        try:
            for i, p in enumerate(todo, 1):
                to = _free(p.parent, safe_name(f"{job.to + (f' {i}' if len(todo) > 1 else '') if job.to else p.stem}.pdf"))
                pages += self._run("join", [p], to)["pages"]
                made.append(to)
        except ActionError as e:
            if not made:
                raise
            said = str(e) if str(e) in file_io.MESSAGES.values() else f"I made {len(made)} of the {len(todo)} PDFs. {e}"
            return self._made(made, f"made {len(made)} PDFs", job, said)
        late = self._not_saved(todo)
        if len(made) == 1:
            return self._made(made, f"made a PDF called {made[0].name}", job, f"Done, {self.user}. The PDF is called {_file(made[0]).said}, {self._where(made[0])}, {pages} page{'s' * (pages != 1)}.{late}")
        return self._made(made, f"made {len(made)} PDFs", job, f"Done, {self.user}. {len(made)} PDFs, each beside its original, {self._where(made[0])}.{late}")

    @staticmethod
    def _can(paths: list[Path], types: set, only: str):
        out = [p.name for p in paths if p.suffix.lower() not in types]
        if out:
            raise ActionError(f"{only}, and {_and(out[:2]) if len(out) < 3 else f'{len(out)} of those'} {'is' if len(out) == 1 else 'are'} something else.")

    # ---------- smaller ----------
    def _shrink(self, paths: list[Path], job: _Job) -> str:
        self._can(paths, SMALLER, "I can only shrink PDFs, photos, videos, and Word, PowerPoint and Excel files")
        m = re.search(r"[\d.]+", job.how)
        limit = int(float(m[0]) * 1e6) if m else None
        if limit is not None and limit < 10_000:
            raise ActionError("That's too small for anything to be left of it.")
        total = sum(p.stat().st_size for p in paths)
        if limit and total <= limit:
            return f"{'It is' if len(paths) == 1 else 'Together they are'} only {_big(total)} already, {self.user}, so I've left {'it' if len(paths) == 1 else 'them'} alone.".replace("It is", "It's").replace("they are", "they're")
        if any(p.suffix.lower() in VIDEOS for p in paths):
            if not self._videos.acquire(blocking=False):
                raise ActionError("I'm still working on another video. Ask me again once that's done.")
            threading.Thread(target=self._in_background, args=(paths, limit, total, job), name="video", daemon=True).start()
            return f"I'm on it, {self.user}. A video takes a while, so I'll tell you when it's done."
        return self._smaller(paths, limit, total, job)

    def _in_background(self, paths, limit, total, job):
        try:
            said = self._smaller(paths, limit, total, job, alone=True)
        except ActionError as e:
            said = str(e)
        except Exception as e:
            print(f"(file job: {e.__class__.__name__}: {e})")
            said = f"I couldn't make {paths[0].name} smaller, {self.user}."
        finally:
            self._videos.release()
        self.announce(said)

    def _smaller(self, paths: list[Path], limit: int | None, total: int, job: _Job, alone: bool = False) -> str:
        made, size, same, trouble = [], 0, [], ""
        for p in paths:
            was = p.stat().st_size
            share = int(limit * was / total) if limit else None
            still = p.suffix.lower() not in {".png", ".bmp", ".webp", ".tif", ".tiff", ".heic", ".jpeg"}
            to = _free(p.parent, safe_name(f"{p.stem} (smaller){p.suffix if still and p.suffix.lower() not in VIDEOS else '.mp4' if p.suffix.lower() in VIDEOS else '.jpg'}"))
            try:
                done = self._run("shrink", [p], to, VIDEO_WAIT if p.suffix.lower() in VIDEOS else WAIT, **({"limit": share} if share else {}))
            except ActionError as e:
                if not made:
                    raise
                if str(e) in file_io.MESSAGES.values():
                    return self._made(made, f"made {len(made)} smaller copies", job, str(e), alone)
                trouble = f" {e}"
                size += was
                continue
            if done.get("same"):
                same.append(p)
                size += was
            else:
                made.append(to)
                size += done["size"]
        one = len(paths) == 1
        if not made:
            return f"I can't get {'it' if one else 'them'} any smaller than the {_big(total)} {'it is' if one else 'they are'} without spoiling {'it' if one else 'them'}, {self.user}."
        most = f" That's as small as I can get {'it' if one else 'them'} without spoiling {'it' if one else 'them'}, not the {_big(limit)} you wanted." if limit and size > limit else ""
        left = f" {len(same)} couldn't get any smaller." if same and not most else ""
        called = f"a copy called {_file(made[0]).said}" if one else f"{len(made)} smaller copies"
        return self._made(made, f"made a smaller copy of {paths[0].name}" if one else f"made smaller copies of {len(made)} files", job,
                          f"{'Done' if not most else 'I did what I could'}, {self.user}. {'It went' if one else 'Together they went'} from {_big(total)} to {_big(size)}, as {called}.{most}{left}{trouble}", alone)

    # ---------- names ----------
    def _rename(self, paths: list[Path], job: _Job) -> str:
        for p in paths:
            self._may_rename(p)
        if job.how in ("by date", "name") and len(paths) > 1 and all(p.suffix[1:].lower() in TYPES["picture"] | TYPES["video"] for p in paths):
            paths = sorted(paths, key=taken)  # a trip in the order it happened
        width, words = len(str(len(paths))), job.to
        seen: dict[str, int] = {}
        moves = []
        for i, p in enumerate(paths, 1):
            stem, ext = (p.stem, p.suffix) if not p.is_dir() else (p.name, "")
            if job.how == "name":
                new = words if len(paths) == 1 else f"{words} {i:0{width}}"
            elif job.how == "number":
                new = f"{i:0{width}} {stem}"
            elif job.how == "by date":
                new = f"{taken(p):%Y-%m-%d %H.%M}"
                seen[new] = seen.get(new, 0) + 1
                new += f" ({seen[new]})" if seen[new] > 1 else ""
            elif job.how in ("start", "end"):
                new = f"{words} {stem}" if job.how == "start" else f"{stem} {words}"
            else:
                old, _, other = words.partition(" -> ") if job.how == "swap" else (words, "", "")
                new = re.sub(re.escape(old), lambda m: other, stem, flags=re.I)
                new = re.sub(r"\s{2,}", " ", new).strip(" _-") if new != stem else stem
                if not new:
                    raise ActionError(f"Nothing would be left of the name {p.name}, so I've left the names as they are.")
            new = safe_name(f"{new}{ext}")
            if new != p.name:
                moves.append((p, p.with_name(new)))
        if not moves:
            raise ActionError(f"{'None of those names have that in them' if job.how in ('drop', 'swap') else 'They are called that already'}.".replace("They are", "It's" if len(paths) == 1 else "They're"))
        move(moves)
        if self.files:
            self.files.index.refresh()
            if len(moves) == 1 and not moves[0][1].is_dir():
                self.files.found(_file(moves[0][1]))
        first, last = moves[0], moves[-1]
        what = f"renamed {unkept(first[0].name)} to {unkept(first[1].name)}" if len(moves) == 1 else f"renamed {len(moves)} files, {unkept(first[1].name)} to {unkept(last[1].name)}"
        if self.deeds:
            self.deeds.did(what, {"do": "renamed", "moves": [[str(b), str(a)] for a, b in moves]}, back="It has its old name back." if len(moves) == 1 else "They have their old names back.")
        if len(moves) == 1:
            return f"Done, {self.user}. It's called {first[1].stem if first[1].is_file() else first[1].name} now."
        left = f" The other {len(paths) - len(moves)} didn't need it." if len(moves) < len(paths) else ""
        return f"Done, {self.user}. {len(moves)} files renamed, from {first[1].stem} to {last[1].stem}.{left} Say undo that if you want the old names back."

    @staticmethod
    def _may_rename(p: Path):
        if any((up / ".obsidian").is_dir() for up in p.parents):
            raise ActionError(f"{p.name} is in one of your vaults, where a new name from outside would break the links to it. Rename it in Obsidian and it fixes them.")
        system = [os.environ.get(v) for v in ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramData")] + (["/System", "/Library", "/Applications"] if IS_MAC else [])
        if p.suffix[1:].lower() in PROGRAMS | {"dll", "sys", "app", "lnk"} or any(s and p.is_relative_to(s) for s in system):
            raise ActionError(f"{p.name} belongs to a program, so I've left the names as they are.")


def run_work(job: dict, wait: float, *, watch=None) -> dict:
    """file_work.py, as a program of its own."""
    command = [sys.executable, "-m", "jarvis.file_work"]
    cwd = Path(__file__).resolve().parent.parent
    if watch:
        flags = NO_WINDOW | getattr(subprocess, "IDLE_PRIORITY_CLASS", 0)
        scratch = str(Path(job["to"]).parent)
        env = {**os.environ, "TEMP": scratch, "TMP": scratch, "TMPDIR": scratch}
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=flags, cwd=cwd, env=env) as p:
            return watch.follow(p, json.dumps({**job, "watch": True}).encode(), wait)
    try:
        p = subprocess.run(command, input=json.dumps(job).encode("utf-8"), capture_output=True, timeout=wait, creationflags=NO_WINDOW, cwd=cwd)
    except subprocess.TimeoutExpired:
        return {"error": "It took too long"}
    try:
        return json.loads(p.stdout.decode("utf-8").splitlines()[-1])
    except (ValueError, IndexError):
        if job["job"] in ("pdf", "word"):
            return {"error": "I couldn't read that PDF. It may be damaged"}
        if job["job"] != "pages":  # PDF diagnostics may include private contents
            print(f"(file job failed: {p.stderr.decode('utf-8', 'replace')[-600:]})")
        return {"error": "Something in that file stopped me"}


def make_file_jobs(cfg, pc, files, saved=None) -> FileJobs | None:
    s = cfg.raw.get("file_jobs") or {}
    if not s.get("enabled", True) or files is None:
        return None
    from .in_front import make_in_front

    jobs = FileJobs(files, lambda: make_in_front(pc, files), getattr(pc, "_start", None), cfg.raw.get("user_name", "sir"))
    jobs.cloud_wait = max(0, min(5, float(s.get("cloud_wait_seconds", file_io.CLOUD_WAIT))))
    jobs.pdf_pages = s.get("pdf_pages", True)
    jobs.pdf_to_word = s.get("pdf_to_word", True)
    jobs.pdf_stamps = s.get("pdf_stamps", True)
    jobs.gifs = s.get("gifs", True)
    jobs.edits.model = Path(cfg.path(cfg.voice.get("voices_dir", "./voices"))) / "u2net.onnx"
    if saved:
        jobs.unsaved = saved.changed_in_office
    return jobs
