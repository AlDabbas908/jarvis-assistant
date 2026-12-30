"""One private check at a time. Stopping keeps the next entry and the remaining lookup allowance in memory."""
from __future__ import annotations

import re
import tempfile
import threading
from collections import Counter
from pathlib import Path

from .. import cite, online, word_edit
from ..actions.pc import ActionError
from ..actions.yes_no import confirm_reply
from ..background import Background
from ..collect_sources import _EDITORS, _PRIVATE, _PRIVATE_WINDOW
from ..conversation import unkept
from ..given_files import find
from ..making import sources
from ..personality import normalize
from ..phone_files import private
from ..selection import off_limits

_KINDS = {".docx", ".pdf", ".txt", ".md"}
_WHAT = r"(?:references?|citations?|quotes?|quotations?|sources?|bibliography|works cited)"
_START = re.compile(rf"(?:(?:check|verify|review|double[- ]check) (?:all )?(?:(?:my|this|these|the) )?{_WHAT}"
                    rf"|(?:are|is) (?:all )?(?:my|this|these|the) {_WHAT} (?:right|correct|real|accurate))"
                    r"(?: (?:in|for|from|of) (.{1,180}))?", re.I)
_HERE = re.compile(r"(?:(?:my|this|the) )?(?:(?:open|selected|highlighted|current|word|text) )?(?:essay|paper|document|file|pdf|selection|text)(?: in front)?|this", re.I)
_JOB = r"(?:(?:the|my) )?(?:reference|citation|quote|source) check"
_CONTROLS = {
    "stop": rf"(?:stop|pause|cancel) (?:{_JOB}|checking (?:my |the )?{_WHAT})",
    "resume": rf"(?:resume|continue|carry on with) (?:{_JOB}|checking (?:my |the )?{_WHAT})",
    "show": rf"(?:show|open|read) (?:me )?{_JOB}(?: results| report)?|how(?:'s| is) {_JOB} going",
    "save": rf"save {_JOB}(?: results| report)?(?: (?:as|in) (?:a )?word(?: file| document)?)?",
    "fix": r"(?:fix|correct|review fixes for) (?:my |the )?(?:references|citations|quotes)|(?:fix|review) (?:the )?next reference",
}
_NOTICE = "Not found never means made up. I checked references and wording only. I haven't checked whether the claims are true."
_INSTRUCTIONS = "Open or select one Word, PDF or text essay, or name the file. For one source, highlight the reference."


def request(text):
    t = cite._TAIL.sub("", cite._LEAD.sub("", normalize(text.replace("’", "'"))))
    for action, pattern in _CONTROLS.items():
        if re.fullmatch(pattern, t):
            return action, ""
    # Keep case and punctuation in a named file.
    said = re.sub(cite._LEAD.pattern, "", text.strip().rstrip(".?!"), flags=re.I)
    m = _START.fullmatch(re.sub(cite._TAIL.pattern, "", said, flags=re.I))
    if m:
        what = m[1] or ""
        if re.search(r"\b(?:then|and (?:send|submit|delete|email|buy|open|save))\b", what, re.I):
            return
        return "start", "" if _HERE.fullmatch(what) else re.sub(r"^(?:(?:the|my) )?(?:essay|file|document) (?:called|named) ", "", what, flags=re.I)


def _input(b, what):
    """Take a snapshot at the computer, before the user switches windows."""
    if what:
        paths, why = find(what, True, files=b.files, selected=b._picked, user=b.check_references.user, now=b.check_references.now,
                          kinds=_KINDS, again=lambda _: "ask me to check the references")
        if why:
            raise ActionError(unkept(why))
    else:
        desk = b.selection.desk if b.selection else None
        front = desk.front() if desk else None
        if front:
            _, title, exe = front
            if off_limits(exe) or _PRIVATE_WINDOW.search(title) or _PRIVATE.search(title):
                raise ActionError(_INSTRUCTIONS)
            if exe.lower() in _EDITORS | {"acrord32.exe", "acrobat.exe", "preview.exe", "sumatrapdf.exe"}:
                marked = desk.selected()
                if desk.front() != front:
                    raise ActionError(_INSTRUCTIONS)
                if marked and marked.strip():
                    return None, marked
            if exe.lower() == "winword.exe":
                found = b.word_count.front().look()
                if found and found.kind == "document" and desk.front() == front:
                    return None, "\n".join(p[1] for p in found.parts)
        paths = [Path(p) for p in b._picked()]
        if not paths and b.word_count:
            reader = b.word_count.front()
            found = reader.look() if reader else None
            if found and (found.kind in ("document", "pdf", "note", "text") or
                          front and front[2].lower() in _EDITORS and found.kind == "page" and not found.url):
                return None, "\n".join(p[1] for p in found.parts)
    if len(paths) != 1 or paths[0].suffix.lower() not in _KINDS or private(paths[0].name) or not paths[0].is_file():
        raise ActionError(_INSTRUCTIONS)
    return paths[0], ""


def _report(job):
    from .essay import ORDER, RIGHT, WRONG

    essay = job["essay"]
    rows = sorted(essay.findings, key=lambda f: ORDER.index(f.result))
    counts = Counter(f.result for f in rows)
    totals = ", ".join(f"{counts[k]} {('wrong' if k == WRONG else k)}" for k in ORDER)
    style = cite.STYLES.get(essay.style, "unclear style")
    headline = f"{len(essay.entries)} sources, {len(essay.citations)} citations, {len(essay.quotes)} quotes. {style}."
    spoken = f"{headline} Of the checks, {totals}."
    if job.get("offline"):
        spoken += " No internet, so I could only check the essay itself."
    for n, f in enumerate(rows[:2], 1):
        if f.result != RIGHT:
            spoken += f" Number {n}, {f.kind.lower()}. {f.why.split(' (http')[0][:145]}"
    spoken += " " + _NOTICE
    if not job.get("partial") and any(f.change for f in rows):
        spoken += ' Say “fix my references” to review each change in a copy.'
    lines = [f"{n}. {f.kind} · {f.item}\n{f.result} — {f.why}" for n, f in enumerate(rows, 1)]
    report = "\n\n".join([headline, totals, _NOTICE, *lines])
    return rows, spoken, report


def _card(text):
    return {"title": "Reference check", "text": unkept(text), "private": True, "kind": "sources", "key": "reference_check"}


class Check(Background):
    NAME, NOUN = "check_references", "the reference check"

    def __init__(self, brain, options):
        quiet = brain.cfg.raw.get("headsup") or {}
        super().__init__(path=None, user=brain.cfg.raw.get("user_name", "sir"),
                         quiet_from=quiet.get("quiet_from", "23:00"), quiet_until=quiet.get("quiet_until", "07:00"))
        self.b = brain
        self.folder = brain.cfg.path(brain.cfg.codex.get("workspace", "./workspace")) / "Reference checks"
        self.limit = max(0, min(int(options.get("lookups", 120)), 240))
        self.searches = max(0, min(int(options.get("searches", 6)), 12))
        self.pause = threading.Event()

    def _here(self):
        b = self.b
        return not (b._from_elsewhere() or b.actions._locked() or b.perhaps_not_me or b.always_allow.standing_in)

    def close(self):
        self.pause.set()
        super().close()

    def _do(self, job):
        from .essay import UNKNOWN, Finding, local, parse, untangle
        from .lookup import Lookup, Paused, unavailable

        try:
            if "essay" not in job:
                path, text = job.pop("input")
                if path:
                    with tempfile.TemporaryDirectory(prefix="jarvis-essay-") as tmp:
                        doc = sources.read([path], Path(tmp))[0]
                    if doc.why or not doc.parts:
                        self._failed(job, None)
                        return
                    text = "\n".join(t for _, t in doc.parts)
                text = re.sub(r"\r\n?|\x0b|\x0c", "\n", text)
                essay = parse(text[:sources.MOST_LETTERS])
                if len(text) > sources.MOST_LETTERS or path and (doc.pictures or doc.cut):
                    essay.findings.append(Finding("Document", "Reading", UNKNOWN, "Only the readable text within the length limit was checked. Scanned pages may be missing."))
                    job["partial"] = True
                job.update(essay=essay, text=text[:sources.MOST_LETTERS], offline=bool(self.limit and essay.entries and not online.reachable()))
                web = None if job["offline"] or not self.limit else self.b.services.web
                if web and not self.pause.is_set():
                    untangle(essay.entries, web)
                local(essay, job["text"])
                if not essay.entries:
                    essay.findings.append(Finding("Document", "Reference list", UNKNOWN, "I couldn't identify the list. Try a References heading or highlight a single entry."))
                job["lookup"] = Lookup(web, self.limit, self.searches, start=self._stopper(job), pause=self.pause.is_set)
            essay = job["essay"]
            while job["next"] < len(essay.entries):
                if self.pause.is_set():
                    raise Paused
                e = essay.entries[job["next"]]
                if job["offline"] or not self.limit:
                    result = unavailable(e, "No internet connection." if job["offline"] else "Online checks are switched off.")
                else:
                    result = job["lookup"].check(e)
                essay.findings.extend(result)
                job["next"] += 1
            with self._lock:
                job.update(state="done", ended=self.now().isoformat(), told=False)
        except Paused:
            with self._lock:
                job["state"] = "paused"

    def _failed(self, job, exc):
        with self._lock:
            job.update(state="failed", ended=self.now().isoformat(), told=False)

    def _tell(self, job):
        job["told"] = True
        if job["state"] == "failed":
            return "The essay couldn't be checked. Try an unlocked document with selectable text."
        _, spoken, report = _report(job)
        self.card = _card(report)
        return unkept(spoken)

    def _fix(self, job, rows):
        choices = [(i, f) for i, f in enumerate(rows, 1) if f.change and i not in job["reviewed"]]
        if not choices or job.get("partial") or not self.b.stage:
            return "I have no further exact changes I can safely make in a copy."
        job["told"] = True
        i, f = choices[0]
        change = f.change
        self.card = _card(f"Change {i} · {f.item}\n{f.why}\n\nReplace “{change.old}” with “{change.new}” in a text-only copy of the checked draft.")
        question = f"Apply change {i} on your display to a new text-only Word copy, including earlier changes you approved?"
        more = ' Say “fix the next reference” to continue.' if len(choices) > 1 else ""

        def yes():
            if not self._here() or not self.jobs or self.jobs[-1] is not job or i in job["reviewed"]:
                return "I left the essay alone."
            try:
                file = word_edit.word_copy(self.folder, "Checked draft", job["text"], [*job["accepted"], change])
            except (OSError, ValueError, ActionError):
                return "I couldn't make that copy. Your original is unchanged."
            job["accepted"].append(change)
            job["reviewed"].add(i)
            return f"Saved {file.name} in the Reference checks folder in my workspace." + more

        def no():
            job["reviewed"].add(i)
            return "I skipped that change." + more

        def adjust(reply):
            if confirm_reply(reply, asked=question) == "yes" and not re.fullmatch(r"yes(?: please)?|sure|yeah|yep|go ahead|ok(?:ay)?", normalize(reply)):
                return question

        a = self.b.actions
        said = a._ask(question, yes, themselves=True)
        a.pending.adjust, a.pending.refused = adjust, no
        return said

    def handle(self, text):
        want = request(text)
        if not want:
            return
        self.card = None
        action, what = want
        if not self._here():
            return "Ask about your references on this computer."
        a = self.b.actions
        if a.awaiting() and not a.pending.parked:
            return "Please answer my last question first."
        a.trace, a.heard = [], text
        with self._lock:
            job = self.jobs[-1] if self.jobs else None
            if job and job["state"] in ("waiting", "running"):
                if action == "stop":
                    self.pause.set()
                    if stop := self._stops.get(id(job)):
                        self._stops[id(job)] = None
                        threading.Thread(target=stop, daemon=True).start()
                    return 'Stopping after the current lookup. Say “resume the reference check” to carry on.'
                if action == "resume":
                    self.pause.clear()
                return f"I'm checking references in the background. I've checked {job['next']} entries so far."
            if action == "start":
                try:
                    snapshot = _input(self.b, what)
                except ActionError as err:
                    return unkept(str(err))
                except Exception:
                    return _INSTRUCTIONS
                self.pause.clear()
                self.jobs = [dict(state="waiting", asked=self.now().isoformat(), tries=0, told=False,
                                  input=snapshot, next=0, accepted=[], reviewed=set())]
                self._go()
                return 'I’ll check in the background. Say “stop checking references” to pause.'
            if not job:
                return "I have no reference check here yet."
            if job["state"] == "paused":
                if action == "resume":
                    self.pause.clear()
                    job["state"] = "waiting"
                    self._go()
                    return "I'll carry on with the reference check."
                return f"The reference check is paused after {job['next']} entries."
            if job["state"] == "failed":
                return self._tell(job)
            if action == "fix":
                return self._fix(job, _report(job)[0])
            if action == "save":
                try:
                    path = word_edit.word_copy(self.folder, "Reference check", _report(job)[2])
                    return f"Saved {path.name} in the Reference checks folder in my workspace."
                except (ActionError, OSError, ValueError):
                    return "I couldn't save the report. It's still here."
            return self._tell(job)
