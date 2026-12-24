"""Whether a document is saved, and where: "did you save it?", "is my TOK essay saved?"

Two places know. The disk has what was last saved, and Word (or Excel or PowerPoint) knows whether what is open has
changed since. Both are looked at each time, so the answer never comes from what was said earlier. It only looks:
nothing is saved, closed or changed.
"""
from __future__ import annotations

import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor, TimeoutError as Late
from dataclasses import dataclass
from datetime import datetime

from .files import WRITING, File, Files, parse, score

IS_WINDOWS = sys.platform == "win32"
WAIT_SECONDS = 4      # Word showing a question of its own doesn't answer at all
LATELY_SECONDS = 900  # how long "it" may mean what he saved with the mouse, or opened
PROGRAMS = {"Word": "Documents", "Excel": "Workbooks", "PowerPoint": "Presentations"}
_EXE = {"Word": "winword.exe", "Excel": "excel.exe", "PowerPoint": "powerpnt.exe"}


@dataclass
class Open:
    """A document open in an Office program."""
    program: str
    name: str      # "TOK essay.docx", or "Document1" for one never saved
    path: str      # "" when it has never been saved
    changed: bool  # since it was last saved
    front: bool = False


class Office:
    """Asks the Office programs that are already running what is open in them. Never starts one."""

    def __init__(self, wait: float = WAIT_SECONDS):
        self.wait = wait
        self.silent: list[str] = []  # the ones running that didn't answer, last time

    def open_now(self) -> list[Open]:
        self.silent = []
        running = self._running()
        # A thread each time: one stuck on a busy Word mustn't hold up the next question.
        pool = ThreadPoolExecutor(max_workers=len(PROGRAMS) + 1, thread_name_prefix="office")
        asked = {program: pool.submit(self._ask, program) for program in running}
        pool.shutdown(wait=False)
        found = []
        for program, answer in asked.items():
            try:
                found += answer.result(timeout=self.wait)
            except (Exception, Late):
                self.silent.append(program)
        return found

    def _running(self) -> list[str]:
        """The Office programs that are open."""
        running = _running() if IS_WINDOWS else ()
        return [program for program in PROGRAMS if _EXE[program] in running]

    @staticmethod
    def _ask(program: str) -> list[Open]:
        import pythoncom
        import win32com.client

        pythoncom.CoInitialize()
        try:
            # An error here means it can't be asked: it only lists itself once it has been in the background.
            app = win32com.client.GetActiveObject(f"{program}.Application")
            docs = getattr(app, PROGRAMS[program])
            try:
                front = str({"Word": lambda: app.ActiveDocument, "Excel": lambda: app.ActiveWorkbook,
                             "PowerPoint": lambda: app.ActivePresentation}[program]().FullName)
            except Exception:  # nothing open, or only something in Protected View
                front = ""
            found = []
            for i in range(1, docs.Count + 1):
                d = docs.Item(i)
                full = str(d.FullName)
                found.append(Open(program, str(d.Name), full if d.Path else "", not d.Saved, full == front))
            return found
        finally:
            pythoncom.CoUninitialize()


def _running() -> set[str]:
    import psutil

    return {(p.info["name"] or "").lower() for p in psutil.process_iter(["name"])}


# ---------- what was asked ----------
_THING = r"(?P<what>(?:it|that|this)(?: (?:document|file|draft|essay|one|version))?|(?:the|my|our|that|this) .+?)"
_TAIL = r"(?: (?:properly|already|yet|now|right|or not|for me|in word|on (?:my|the) (?:pc|computer)|(?:in|to) (?:my|the) (?:documents|downloads|desktop)(?: folder)?))*"
_ASKED = [re.compile(p) for p in (
    rf"(?:did|have) (?:you|i|we|word|jarvis)(?: actually| really| just| already)? saved? {_THING}{_TAIL}",
    rf"(?:did|has|have) {_THING}(?: actually| really| just| already)? (?:been )?saved?{_TAIL}",
    rf"(?:is|are|was|were) {_THING}(?: actually| really| already| definitely)? saved{_TAIL}",
    rf"where (?:did|have) (?:you|i|we|word)(?: just)? saved? {_THING}",
    rf"where(?:'s| is| was) {_THING} saved",
    rf"(?:check|make sure|tell me|see)(?: if| whether| that)? {_THING}(?: is| was| has been| got|'s)(?: actually| really)? saved{_TAIL}",
)]
_IT = re.compile(r"(?:it|(?:the|my|that|this)(?: (?:document|file|draft|version|one|word document|word file))?)")
# Kept somewhere other than in a file: not for here.
_NOT_FILES = re.compile(r"\b(?:songs?|playlists?|liked|contacts?|numbers?|layouts?|settings?|passwords?|routines?|windows|game|progress|money|email|e-mail|messages?|notes?|memory|vault)\b")
_LEAD = re.compile(r"^(?:(?:well|so|and|but|ok|okay|yes|yeah|no|hey|wait|sorry|alright|jarvis|can you|could you|please)[ ,]+)+")


def asked(text: str) -> str | None:
    """What the question is about ("my tok essay", or "" for whatever was just worked on). None if it isn't this question."""
    t = re.sub(r"\s+", " ", re.sub(r"[?!.,]+(?= |$)", "", text.lower().replace("’", "'"))).strip()
    t = _LEAD.sub("", t)
    for r in _ASKED:
        m = r.fullmatch(t)
        if m:
            what = m["what"]
            if _NOT_FILES.search(what):
                return None
            return "" if _IT.fullmatch(what) else what
    return None


# ---------- the answer ----------
class Saved:
    def __init__(self, files: Files | None, office=None, now=datetime.now):
        self.files, self.office, self.now = files, office or Office(), now
        self.ias = None  # an IAs (ia.py), set by Brain: it knows which drafts are the user's and which are friends'
        self.log: dict = {}
        self._job: float | None = None  # when the last job with the mouse and keyboard began...
        self.job_said = ""              # ...and what came of it, set by the runner

    def job_began(self):
        self._job, self.job_said = self.now().timestamp(), ""

    def changed_in_office(self, path: str) -> bool | None:
        """Whether this file is open with changes that aren't saved yet. None if it isn't open, or can't be told."""
        same = os.path.normcase(os.path.abspath(path))
        return next((d.changed for d in self.office.open_now() if d.path and os.path.normcase(os.path.abspath(d.path)) == same), None)

    def handle(self, text: str) -> str | None:
        """The answer to a plain question. None if it isn't one, or if there is nothing "it" could be."""
        self.log = {}
        what = asked(text)
        if what is None:
            return None
        if what and self.files is not None:
            want = parse(what, self.now(), told=True)
            if want is None or not (want.words or want.soft):
                return None
        return self._find(what)

    def check(self, what: str) -> str:
        """The same for a planned step, which always gets an answer."""
        self.log = {}
        t = re.sub(r"\s+", " ", what.lower()).strip()
        return self._find("" if _IT.fullmatch(t) else t) or "I don't see a document open or one I've just saved. Which one do you mean?"

    def _find(self, what: str) -> str | None:
        docs = self.office.open_now()
        doc, f = self._named(what, docs) if what else self._latest(docs)
        self.log = {"open": len(docs), **({"silent": list(self.office.silent)} if self.office.silent else {}),
                    **({"file": f.path if f else doc.path or doc.name} if f or doc else {})}
        if doc:
            return self._open(doc)
        if f:
            self._remember(f)
            draft = self.ias.draft_of(what) if what and self.ias else None
            doubt = " I'm not certain that one is yours, though." if draft and draft[0].path == f.path and not draft[1] else ""
            return f"Yes. {self._where(f)}{doubt}{self._unsure()}"
        if not what:
            return None
        them = re.sub(r"^my\b", "your", what)
        return f"I can't find {them} saved in your folders, and it isn't open{self._unsure() or '.'}"

    def _named(self, what: str, docs: list[Open]) -> tuple[Open | None, File | None]:
        want = parse(what, self.now(), told=True)
        if want is None:
            return None, None
        want.mine = want.mine or bool(re.search(r"\bmy\b", what))  # "the newest draft of my essay" isn't a friend's
        on_disk = [f for f in self.files.matching(want) if f.ext in WRITING] if self.files is not None else []
        fits = [(score(want, _file(d)), d.front, d) for d in docs]
        fits = [x for x in fits if x[0]]
        if fits:
            return max(fits, key=lambda x: x[:2])[2], None
        draft = self.ias.draft_of(what) if self.ias else None
        if draft:
            return None, draft[0]
        return None, max(on_disk, key=lambda f: f.modified, default=None)

    def _latest(self, docs: list[Open]) -> tuple[Open | None, File | None]:
        """What "it" is: the file made in the last job with the mouse, the one just opened, else what is in front in Word."""
        f = None
        if self.files is not None:
            if self._job and self.now().timestamp() - self._job < LATELY_SECONDS:
                # Files gives the time to the second or two on some disks.
                made = [x for x in self.files.index.files(fresh=True) if x.ext in WRITING and not x.code and x.modified >= self._job - 2]
                named = [x for x in made if x.stem.lower() in self.job_said.lower()]  # other programs save things too
                f = max(named or made, key=lambda x: x.modified, default=None)
            f = f or self.files.just_found()
            f = f if f and f.ext in WRITING else None
        if f:
            same = os.path.normcase(f.path)
            return next((d for d in docs if os.path.normcase(d.path) == same), None), f
        return next((d for d in docs if d.front and d.program == "Word"), None) or next((d for d in docs if d.front), None), None

    # ---------- in words ----------
    def _open(self, d: Open) -> str:
        if not d.path:
            return f"No. {_said(d.name)} is open in {d.program}, but it has never been saved."
        f = _file(d)
        try:
            f.modified = os.path.getmtime(d.path)
        except OSError:  # on OneDrive or a site, by its address, or gone since
            f.modified = 0.0
        if d.changed:
            last = f" The saved copy is from {self._at(f.modified)}." if f.modified else ""
            return f"Not all of it. {_said(d.name)} is open in {d.program} with changes that aren't saved yet.{last}"
        if not f.modified:
            if re.match(r"https?://", d.path):
                return f"Yes. {_said(d.name)} is saved online, and it's open in {d.program} with nothing unsaved."
            return f"I'm not sure. {_said(d.name)} is open in {d.program}, but its file isn't on the disk any more."
        self._remember(f)
        return f"Yes. {self._where(f)} It's open in {d.program} with nothing unsaved."

    def _where(self, f: File) -> str:
        return f"{f.said} is saved {Files._place(f)}, last changed {self._at(f.modified)}."

    def _at(self, stamp: float) -> str:
        at, now = datetime.fromtimestamp(stamp), self.now()
        clock = at.strftime("%I:%M %p").lstrip("0")
        days = (now.date() - at.date()).days
        if days <= 0:
            return f"today at {clock}"
        return f"yesterday at {clock}" if days == 1 else f"on {at.day} {at:%B}" + (f" {at.year}" if at.year != now.year else "")

    def _unsure(self) -> str:
        if not self.office.silent:
            return ""
        return f" {self.office.silent[0]} isn't answering me, though, so there may be newer changes open there."

    def _remember(self, f: File):
        """So that "open it" and "show me the folder" work next."""
        if self.files is not None:
            self.files.found(f)


def _file(d: Open) -> File:
    return File(d.path or d.name, 0.0, 0.0)


def _said(name: str) -> str:
    return File(name, 0.0, 0.0).said


def make_saved(files) -> Saved:
    from .mac import IS_MAC

    if IS_MAC:
        from .mac.office import MacOffice

        return Saved(files, MacOffice())
    return Saved(files)
