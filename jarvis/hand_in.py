"""Handing work in on Toddle: "hand in my economics IA". Jarvis finds the file and the piece of work, says which they are, and
hands it in after a yes. Then he looks at Toddle again and only says that it is in if Toddle does.

- It is always asked first, whatever else he may do by himself: a teacher sees it. See Pending.themselves (actions/runner.py).
- He hands in, and nothing else: he never takes work back, never replaces what is in already, and never accepts an agreement.
  Quizzes and timed work are left to the user.
- What goes is the file that was named in the question. If it has changed since, he asks again.
- When it goes wrong he looks at how things stand and says so. He never tries the handing in a second time by himself.

toddle_hand_in.js does it, inside Toddle's own page, with the calls the site makes when you press "Upload files" and "Mark as done".
"""
from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from . import file_io
from .actions.pc import ActionError
from .actions.runner import Action
from .last_moment import Leaving
from .own_chrome import ChromeError, PageError
from .second_look import Going
from .toddle import _DAY as A_DAY
from .toddle import NotSignedIn, _clean, _day, _time, _when, subject, subject_in

READS = ("getUserCourses", "getStudentTasks", "getAssignmentDetails", "getIsTurnitinEulaRequired")
WRITES = ("signS3URL", "createAttachmentGroups", "deleteAttachmentGroups", "editStudentAssignmentSubmission")
KEEP = "toddle"            # the page stays open between the question and the yes, so that it needn't load twice
FAR_AHEAD = 400            # days: an IA can be due next spring
UPLOAD_SECONDS = 300
MOST_BYTES = 250_000_000
MOST_NAMED = 4             # pieces of work offered when several fit
LOOKS = 5                  # times he looks whether it is in, as Toddle may take a moment to show it
NOT_WORK = {"lnk", "url", "webloc", "gdoc", "gsheet", "gslides", "tmp", "crdownload", "download", "exe", "msi", "app", "dmg", "bat", "cmd", "ps1", "sh", "js", "vbs"}
MIMES = {"pdf": "application/pdf", "doc": "application/msword", "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
         "ppt": "application/vnd.ms-powerpoint", "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
         "xls": "application/vnd.ms-excel", "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
         "jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "heic": "image/heic", "mp4": "video/mp4", "mov": "video/quicktime", "mp3": "audio/mpeg", "m4a": "audio/x-m4a",
         "txt": "text/plain", "csv": "text/csv", "zip": "application/zip", "py": "text/x-python"}

# ---------- understanding ----------
_ON_IT = r"(?: (?:on|in|to|onto|through|via) toddle)?"
_ASKED = [re.compile(p, re.I) for p in (
    rf"(?:hand|turn) in (?P<x>.+?){_ON_IT}", rf"(?:hand|turn) (?P<x>.+?) in{_ON_IT}", rf"(?:hand|turn) (?P<x>.+?) in (?P<rest>(?:for|as|to) .+?){_ON_IT}",
    rf"submit (?P<x>.+?){_ON_IT}", r"(?:upload|put) (?P<x>.+?) (?:on|to|onto) toddle(?P<rest> for .+)?")]
_FOR = re.compile(r"(?P<x>.+) (?:for|as|under) (?:(?:the|my) )?(?P<w>.+)", re.I)
_TO = re.compile(r".+? (?:in)?to (?P<whom>.+)", re.I)
_NOT_SCHOOL = re.compile(r"^(?:for|to|at|after|before)\b|\b(?:club|competition|contest|magazine|newspaper|journal|website|applications?)\b", re.I)
_SCHOOL = re.compile(r"\b(?:ia|ee|io|tok|essay|homework|coursework|assignment|worksheet|lab(?: (?:report|write ?up))?|commentary|exploration|portfolio|internal assessment|(?:first|final|second) draft)s?\b", re.I)
_LATER = re.compile(rf"\b(?:{A_DAY}|later|(?:at|before|by|in|after) (?:\d|an? |one|two|three|noon|midnight|lunch).*)$", re.I)
_NOT_ITS_NAME = set("the a an my our for of on in to and please toddle assignment task work homework file files document doc docx pdf word version one it this that".split())
_WHICH_ONE = {"draft", "drafts", "final", "first", "second", "third", "full", "complete", "finished", "outline"}  # they tell two apart, but the title may not have them
_ALSO = {"ia": {"ia", "internal", "commentary", "exploration", "investigation"}, "ee": {"ee", "extended"}, "io": {"io", "oral"}, "lab": {"lab", "practical"}}
_THIS = re.compile(r"(?:it|this|that|these|(?:this|that|the) (?:file|document|one|draft|pdf)|what(?:'s| is) (?:open|selected)|the (?:open|selected) (?:file|document))", re.I)


def asked(text: str) -> Action | None:
    """ "Hand in my economics IA", "submit the lab report PDF for the momentum lab on Toddle". None for anything that may not be school work."""
    t = re.sub(r"\s+", " ", re.sub(r"[?!,]+|\.(?!\w)", " ", text.replace("’", "'"))).strip()
    for rx in _ASKED:
        m = rx.fullmatch(t)
        if not m:
            continue
        said = f"{m['x']} {(m.groupdict().get('rest') or '').strip()}".strip()
        if _LATER.search(said) or not (re.search(r"\btoddle\b", t, re.I) or _SCHOOL.search(said) or subject_in(said)):
            return None
        to = _TO.fullmatch(said)  # "to the writing competition", "to a PDF"
        if _NOT_SCHOOL.search(said) or to and not (_SCHOOL.search(to["whom"]) or subject_in(to["whom"])):
            return None
        both = _FOR.fullmatch(said)
        return Action("hand_in", both["w"], text=both["x"]) if both else Action("hand_in", "" if _THIS.fullmatch(said) else said, text=said)
    return None


def _words(said: str) -> list[str]:
    return re.findall(r"[^\W_]+", re.sub(r"\binternal assessment\b", "ia", said.lower()))


def fits(said: str, rows: list[dict]) -> list[dict]:
    """The pieces of work a name fits: every word that says something is in the title, or is the subject."""
    about = subject_in(said)
    want = [w for w in _words(said) if w not in _NOT_ITS_NAME]
    hard = [w for w in want if w not in _WHICH_ONE and not (about and _of_subject(w, about))]
    found = []
    for r in rows:
        here, its = set(_words(r["title"])), subject(r["course"]) if r["course"] else subject_in(r["title"])
        if about and not (its.startswith(about) or subject_in(r["title"]) == about):
            continue
        if (hard or about) and all(_ALSO.get(w, {w}) & here for w in hard):
            found.append(r)
    if not want:
        return []
    for narrower in ([w for w in want if w in _WHICH_ONE], hard):  # "the final one", then a title with "IA" in it over one with "commentary"
        close = [r for r in found if all(w in _words(r["title"]) for w in narrower)] if narrower else []
        found = close or found
    same = [r for r in found if set(_words(r["title"])) - _NOT_ITS_NAME == set(want)]
    return same or found


def _of_subject(word: str, about: str) -> bool:
    return subject_in(word) == about or word in about.lower().split() or word in ("hl", "sl", "science", "computer", "knowledge", "theory", "comp", "sci")


def _size(n: int) -> str:
    return f"{n / 1_000_000:.1f} MB" if n >= 1_000_000 else f"{max(1, n // 1000)} KB"


@dataclass
class Ready:
    """What a yes would hand in."""
    work: dict                 # as T.one in toddle.js gives it
    title: str                 # "Economics IA final draft", with its subject if that isn't in it
    path: str = ""             # "" when what is on it already is all that goes
    name: str = ""
    size: int = 0
    changed: int = 0           # the file's time, to tell whether it is still the same
    card: dict = field(default_factory=dict)


class HandIn:
    def __init__(self, toddle, files=None, ias=None, now=datetime.now, sleep=time.sleep):
        self.toddle, self.files, self.ias, self.now, self.sleep = toddle, files, ias, now, sleep
        self.unsaved = lambda path: None  # whether it is open with changes that aren't saved (saved.py)
        self.these = lambda: []           # the files selected or open in front
        self._left = None                 # (submission, (size, time), group ids) of a file that was put on it but not handed in
        self.last = None                  # (title, file's name) of what was handed in last

    asked = staticmethod(asked)

    # ---------- the file ----------
    def _file(self, said: str) -> str:
        """Its path, or "" if there is no such file."""
        from . import which_file

        if _THIS.fullmatch(said):
            here = [p for p in self.these() if os.path.isfile(p)]
            if len(here) > 1:
                raise ActionError("There's more than one file selected. Select just the one to hand in, or tell me its name.")
            if here:
                return here[0]
        f = which_file.one(said, self.files, self.ias)
        return f.path if f else ""

    def _checked(self, path: str) -> os.stat_result:
        name = os.path.basename(path)
        try:
            about = os.stat(path)
        except OSError as e:
            raise ActionError(file_io.message(e)) from None
        ext = os.path.splitext(name)[1][1:].lower()
        if not os.path.isfile(path) or ext in NOT_WORK or name.startswith("~$"):
            raise ActionError(f"{name} is only a link or a program, not your work itself. Save it as a PDF or a Word file, then ask me again.")
        if not about.st_size:
            raise ActionError(f"{name} is empty, so I haven't handed it in.")
        if about.st_size > MOST_BYTES:
            raise ActionError(f"{name} is too big for me to hand in, at {_size(about.st_size)}.")
        if self.unsaved(path):
            raise ActionError(f"{name} is open with changes that aren't saved. Save it, then ask me again, so that the right version goes in.")
        try:
            now = file_io.ready(path).stat()
            if not os.path.samestat(now, about) or (now.st_size, now.st_mtime_ns) != (about.st_size, about.st_mtime_ns):
                raise file_io.Problem("changed")
            return about
        except OSError as e:
            raise ActionError(file_io.message(e)) from None

    # ---------- the piece of work ----------
    def _lists(self) -> list[dict]:
        now = self.now().astimezone()
        return [{"completionStatus": "TODO", "status": "UPCOMING", "startDate": now.isoformat(), "endDate": (now + timedelta(days=FAR_AHEAD)).isoformat()},
                *({"completionStatus": "TODO", "status": s} for s in ("OVERDUE", "NODUE", "NOT_SUBMITTED")), {"completionStatus": "COMPLETED"}]

    def _find(self, page, said: str) -> list[dict]:
        rows = [r for r in page.eval(f"window.__jarvis.work({json.dumps({'lists': self._lists(), 'endpoint': _endpoint(self.toddle)})})")["rows"] if r["kind"] == "work"]
        found = fits(said, rows)
        found = [r for r in found if not r["done"]] or found
        if found:
            return found
        about = subject_in(said)
        open_ = [r for r in rows if about and not r["done"] and r["takes"] and subject(r["course"]).startswith(about) and (_when(r["due"]) or datetime.max) >= self.now()]
        near = f" For {about} I see {_and([_clean(r['title']) for r in open_[:3]])}." if open_ else ""
        raise ActionError(f"I see nothing called {said} to hand in on Toddle.{near} What is it called there?")

    def _look(self, page, row: dict) -> dict:
        one = page.eval(f"window.__jarvis.one({json.dumps(row['assignment'])})")
        why = self._why_not(one)
        if why:
            raise ActionError(why)
        if one["similarity"]:
            page.eval(_js("toddle_hand_in.js"))
            if page.eval(f"window.__jarvisHandIn.agreement({json.dumps(one['program'])})"):
                raise ActionError(f"Toddle wants you to read and accept an agreement about its similarity check before {_named(one)} can go in, and that's yours to do. Hand this one in on Toddle yourself, "
                                  "and I can do it from then on.")
        return one

    def _why_not(self, one: dict) -> str:
        """Why this can't be handed in by him, or ""."""
        name, closes = _named(one), _when(one["closes"])
        if one["gone"] or not one["mine"]:
            return f"{name} isn't on Toddle for you any more."
        if one["in"]:
            at = _when(one["at"])
            return f"{name} is handed in already{f', {self._at(at)}' if at else ''}. To put a newer version in, take it back on Toddle yourself first, then ask me again."
        if one["locked"]:
            return f"Toddle has locked {name}, so nothing can be handed in. Your teacher can open it again."
        if closes and closes < self.now():
            return f"{name} closed {self._at(closes)}, so Toddle takes nothing more for it. Ask your teacher to open it again."
        if one["special"]:
            return f"{name} is a quiz or timed work that is done on Toddle itself, so I leave that one to you."
        if not one["takes"] or not one["submission"]:
            return f"{name} doesn't take files on Toddle. Your teacher may want it another way."
        return ""

    def _at(self, t: datetime) -> str:
        return f"{_day(t.date(), self.now().date())} at {_time(t)}"

    # ---------- asking ----------
    def start(self, a: Action, runner) -> tuple[str, str]:
        """Find both, show them, and ask. (kind, words) as the runner gives them."""
        work, said = a.target.strip(), a.text.strip() or a.target.strip() or "this"
        path = self._file(said)
        work = work or (os.path.splitext(os.path.basename(path))[0] if path else "")
        if not [w for w in _words(work) if w not in _NOT_ITS_NAME]:
            raise ActionError("Which piece of work is it for, as it's called on Toddle?")
        if path:
            self._checked(path)

        def find(page):
            found = self._find(page, work)
            return found if len(found) > 1 else self._look(page, found[0])
        got = self._on_page(find)
        if isinstance(got, dict):
            return "ask", self._ask(a, runner, got, path, said)
        return "ask", self._which(a, runner, got, path, said)

    def _which(self, a: Action, runner, rows: list[dict], path: str, said: str) -> str:
        from .messages import pick

        many = len(rows) > MOST_NAMED
        rows = sorted(rows, key=lambda r: abs(((_when(r["due"]) or datetime.max.replace(year=9000)) - self.now()).total_seconds()))[:MOST_NAMED]
        names = [f"{_named(r)}{f', due {_day(due.date(), self.now().date())}' if (due := _when(r['due'])) else ''}" for r in rows]
        question = runner._ask(f"Which one is it for: {_or(names)}?{' There are more: for one of those, tell me its full name.' if many else ''}", lambda: "", themselves=True)

        def answer(text: str):
            i = pick(text, names)
            return None if i is None else lambda: self._ask(a, runner, self._on_page(lambda page: self._look(page, rows[i])), path, said)
        runner.pending.answer, runner.pending.needs = answer, True
        return question

    def _ask(self, a: Action, runner, one: dict, path: str, said: str) -> str:
        about = self._checked(path) if path else None
        waiting = self._is_there(one, about) if about else set()  # this very file, from a try that went wrong: it isn't named twice, nor put on twice
        there = [f["name"] for f in one["files"] if f["name"] and f["group"] not in waiting]
        if not path and not there:
            raise ActionError(f"I couldn't find {'the file you mean' if _THIS.fullmatch(said) else said} among your files, so there's nothing to hand in for {_named(one)}. What is the file called?")
        r = Ready(one, _named(one))
        due = _when(one["due"])
        when = f", which {'was' if due < self.now() else 'is'} due {self._at(due)}" if due else ""
        late = " It will show as late." if due and due < self.now() else ""
        if path:
            r.path, r.name, r.size, r.changed = path, os.path.basename(path), about.st_size, about.st_mtime_ns
            says = f"For {r.title}{when}, I have {r.name}, last changed {self._at(datetime.fromtimestamp(about.st_mtime))}.{late}"
            if there:
                says += f" {_and(there[:3])} {'is' if len(there) == 1 else 'are'} on it already and would go in too."
        else:
            says = f"I found no file of that name here, but {_and(there[:3])} {'is' if len(there) == 1 else 'are'} already on {r.title}{when}, not handed in yet.{late}"
        r.card = {"title": "Hand in on Toddle", "text": "\n".join([
            f"**{r.title}**", "", *([f"- Class: {one['course']}"] if one["course"] else []), *([f"- Due: {due:%A} {due.day} {due:%B}, {_time(due)}"] if due else []),
            *([f"- File: {r.name}", f"- From: {Path(path).parent.name}", f"- Size: {_size(r.size)}"] if path else []), *(f"- On it already: {n}" for n in there)])}
        if runner.display is not None:
            runner.display.put_up(**r.card)
        question = runner._ask(f"{says} Shall I hand it in?", runner._noting(a, lambda: self.go(r)), sending=True, themselves=True,
                           about=f"You are about to hand in {r.name or 'what is on it already'} for {r.title} on Toddle, where a teacher sees it. It has not been handed in yet. "
                                 "To change it, use hand_in again, with the other file or piece of work.",
                           leaving=lambda: Leaving(r.title, r.name, "Toddle"),
                           going=Going("Toddle", (), f"{r.title}\n{one['course'] or ''}", files=(path,), asked=said) if path else None)
        newer = next((c.newer for c in runner.pending.concerns if c.newer), None)
        runner.pending.swap = (lambda run: self._ask(a, runner, one, newer, said)) if newer else None
        return question

    def _is_there(self, one: dict, about) -> set:
        """The group this file, as it is now, was put on this piece of work in, by a try that didn't get as far as handing it in."""
        if not self._left or self._left[:2] != (one["submission"], (about.st_size, about.st_mtime_ns)):
            return set()
        return self._left[2] & {f["group"] for f in one["files"]}

    def _leave(self, r: Ready, one: dict | None):
        """Note whether the file is on it now without being handed in."""
        new = {f["group"] for f in (one or {"files": []})["files"]} - {f["group"] for f in r.work["files"]}
        if r.path and one and not one["in"] and new:
            self._left = (one["submission"], (r.size, r.changed), new)

    # ---------- handing it in ----------
    def go(self, r: Ready) -> str:
        """After the yes. What to say once Toddle has been looked at again."""
        if r.path:
            about = self._checked(r.path)
            if (about.st_size, about.st_mtime_ns) != (r.size, r.changed):
                raise ActionError(f"{r.name} has changed since I asked, so I haven't handed it in. Ask me again and I'll take it as it is now.")
        began = []  # once anything may have reached Toddle
        try:
            step, one, refused = self._on_page(lambda page: self._do(page, r, began))
        except Exception as e:
            if not began:
                raise
            print(f"[hand in] {e.__class__.__name__}: {e}")
            return self._after_trouble(r)
        if one and one["in"]:
            return self._went(r, one)
        self._leave(r, one)
        if step == "done":
            raise ActionError(f"Toddle took {r.title}, but doesn't show it as handed in yet. Have a look there before you count on it.")
        raise ActionError(self._how_it_stands(r, step, one, refused))

    def _do(self, page, r: Ready, began: list) -> tuple[str, dict | None, bool]:
        """(how far it got, how the work stands now, whether Toddle itself said no)."""
        page.eval(_js("toddle_hand_in.js"))
        one = page.eval(f"window.__jarvis.one({json.dumps(r.work['id'])})")  # it may have closed, or gone in, since he asked
        why = self._why_not(one) or ("" if one["submission"] == r.work["submission"] else f"{r.title} has changed on Toddle since I asked.")
        if why:
            raise ActionError(f"{why} I haven't handed anything in.")
        want = {"submission": one["submission"], "response": one["response"], "similarity": one["similarity"]}
        if r.path and not self._is_there(one, os.stat(r.path)):
            box = page.call("Runtime.evaluate", expression="window.__jarvisHandIn.box()")["result"]["objectId"]
            page.call("DOM.setFileInputFiles", files=[os.path.abspath(r.path)], objectId=box)
            ext = os.path.splitext(r.name)[1][1:].lower()
            want.update(name=r.name, size=r.size, mime=MIMES.get(ext, ""))
        began.append(True)
        page.eval(f"window.__jarvisHandIn.go({json.dumps(want)})")
        until, at = time.monotonic() + UPLOAD_SECONDS, {}
        while time.monotonic() < until:
            at = page.eval("window.__jarvisHandIn.at")
            if at["step"] == "done" or at["failed"]:
                break
            self.sleep(0.4)
        else:
            at = page.eval("window.__jarvisHandIn.stop()")
        step = at.get("step", "")
        if at.get("failed"):
            print(f"[hand in] stopped at {step}: {at['failed']}")
        for look in range(LOOKS if step in ("done", "submitting") else 1):
            if look:
                self.sleep(1)
            one = page.eval(f"window.__jarvis.one({json.dumps(r.work['id'])})")
            if one["in"]:
                return step, one, False
        if at.get("failed") and (step != "submitting" or at.get("refused")):  # surely not in: leave nothing half done behind
            try:
                page.eval("window.__jarvisHandIn.clean()")
                one = page.eval(f"window.__jarvis.one({json.dumps(r.work['id'])})")
            except PageError as e:
                print(f"[hand in] its file couldn't be taken off again: {e}")
        return step, one, bool(at.get("refused"))

    def _went(self, r: Ready, one: dict) -> str:
        at = _when(one["at"]) or self.now()
        self.last, self._left = (r.title, r.name), None
        self.toddle.handed_in(one["mine"])
        if r.path and not _on_it(r.name, one):
            return f"{r.title} is handed in, but I don't see {r.name} on it. Have a look at it on Toddle."
        return f"{r.title} is in. I looked, and Toddle has it{f' with {r.name}' if r.path else ''}, handed in {self._at(at)}{', marked as late' if one['late'] else ''}."

    def _how_it_stands(self, r: Ready, step: str, one: dict | None, refused: bool = False) -> str:
        left = bool(one and r.path and _on_it(r.name, one) and not _on_it(r.name, r.work))
        if step == "submitting" and not refused:  # the answer was lost, or is still to come
            return (f"Toddle doesn't show {r.title} as handed in, but I lost touch with it at the last step, so it may still go in."
                    f"{f' {r.name} is on it.' if left else ''} Look on Toddle in a minute, before you hand it in again.")
        why = {"signing": "Toddle wouldn't take the file", "uploading": "the file didn't upload", "submitting": "Toddle refused it at the last step"}.get(step, "Toddle wouldn't put the file on it")
        return f"{r.title} is not handed in: {why}.{f' {r.name} is on it now, though, waiting there.' if left else ''} You can ask me again, or do it on Toddle yourself."

    def _after_trouble(self, r: Ready) -> str:
        """The page went away in the middle. It may be in or not, so look afresh."""
        try:
            one = self._on_page(lambda page: page.eval(f"window.__jarvis.one({json.dumps(r.work['id'])})"))
        except ActionError:
            raise ActionError(f"I lost Toddle while handing in {r.title}, and I can't tell whether it went. Look on Toddle before you do it again.") from None
        if one["in"]:
            return self._went(r, one)
        self._leave(r, one)
        raise ActionError(self._how_it_stands(r, "submitting", one))

    def _on_page(self, do):
        try:
            return self.toddle.on_page(do, (*READS, *WRITES), whole=True, keep=KEEP)
        except NotSignedIn as e:
            self.toddle.chrome.open(self.toddle.site, sign_in=True)
            raise ActionError(f"{e} I've opened it in my own Chrome: sign in there, then ask me again.") from e
        except ChromeError as e:
            raise ActionError(str(e)) from e


def _js(name: str) -> str:
    return Path(__file__).with_name(name).read_text(encoding="utf-8")


def _endpoint(toddle) -> str | None:
    from .toddle import SITE

    return toddle.site + "/graphql" if toddle.site != SITE else None


def _on_it(name: str, one: dict) -> bool:
    """Whether a file is on this piece of work. Toddle writes its name without the ending, or with it."""
    same = {" ".join(_words(name)), " ".join(_words(os.path.splitext(name)[0]))}
    return any(" ".join(_words(f["name"])) in same for f in one["files"])


def _named(x: dict) -> str:
    """ "Economics IA commentary": its title, with the subject in front unless the title says it."""
    title, its = _clean(x["title"]), subject(x["course"]) if x["course"] else ""
    return title if not its or its.lower() in title.lower() or subject_in(title) == its else f"{its} {title}"


def _and(items: list[str]) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


def _or(items: list[str]) -> str:
    return f"{'; '.join(items[:-1])}; or {items[-1]}"


def make_hand_in(cfg, toddle, files, ias) -> HandIn | None:
    if toddle is None or not (cfg.raw.get("toddle") or {}).get("hand_in", True):
        return None
    return HandIn(toddle, files, ias)
