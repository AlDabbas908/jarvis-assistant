"""“What changed between these two?” Only the current comparison lives in memory."""
from __future__ import annotations

import io
import json
import re
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from . import file_io
from . import document_pair as pair, version_fs
from .actions.pc import ActionError
from .actions.runner import confirm_reply
from .conversation import unkept
from .document_diff import Change
from .files import ANSWER_SECONDS

KEY = "compare_documents"
HERE = "Ask me about these documents on this computer, with your screen private."
_FAILED = "I couldn't compare those files. Check that they're saved and unlocked."
_STOP = re.compile(r"(?:stop|cancel) (?:the |that |this )?(?:document |file )?(?:comparison|comparing(?: (?:them|the files|the documents))?)")
_FOLLOW = {
    "next": re.compile(r"(?:read|tell|show)(?: me)? (?:the )?next (?:one|change|difference)"),
    "numbers": re.compile(r"(?:show me |read me )?(?:only|just) (?:the )?(?:numbers|figures|amounts)(?: please)?"),
    "all": re.compile(r"(?:show (?:me )?|read (?:me )?)?(?:all (?:the )?(?:changes|differences)|the (?:whole |full )?comparison)"),
    "save": re.compile(r"save (?:that|it|this|the (?:comparison|changes|differences)) as (?:a )?word (?:file|document)"),
}


@dataclass
class Result:
    names: list[str]
    summary: str
    rows: list[Change]
    numbers: bool = False
    at: int = 0

    def visible(self):
        return [r for r in self.rows if r.priority == 0] if self.numbers else self.rows

    def description(self):
        if not self.numbers:
            return self.summary
        count = len(self.visible())
        return f"Showing {count} of {len(self.rows)} changes." if count else "No numbers, dates or amounts changed."

    def read(self, count=1):
        rows = self.visible()
        if self.at >= len(rows):
            return "That's the last one." if rows else self.description()
        lines = []
        for r in rows[self.at:self.at + count]:
            old, new = (t[:160] for t in (r.old, r.new))
            if r.kind == "Moved":
                lines.append(f"Moved from {r.old_at} to {r.new_at}, “{old}”.")
            elif r.kind == "Changed":
                lines.append(f"“{old}” became “{new}”.")
            else:
                lines.append(f"{r.kind} “{old or new}”.")
            self.at += 1
        return unkept(" ".join(lines))

    def card(self):
        # One privacy boundary around *all* source text. Stage removes the marks for the local renderer only.
        body = {"names": self.names, "summary": self.description(),
                "rows": [vars(c) for c in self.visible()]}
        return dict(title="Numbers, dates and amounts" if self.numbers else "Document changes", kind=KEY, key=KEY,
                    text=unkept(json.dumps(body)), at=self.at, private=True)


def save(result, folder):
    """Build entirely in memory. Literal runs, with no Markdown links, fields or macros, then exclusive creation."""
    from docx import Document
    from .making.common import clean
    from .making.write import free

    doc = Document()
    doc.add_heading("Numbers, dates and amounts" if result.numbers else "Document changes", 0)
    doc.add_paragraph(result.description())
    table = doc.add_table(rows=1, cols=2)
    table.style = "Table Grid"
    for cell, label, name in zip(table.rows[0].cells, ("Older", "Newer"), result.names):
        cell.paragraphs[0].add_run(label + " · " + clean(name)).bold = True
    for n, change in enumerate(result.visible(), 1):
        for cell, place, quote in zip(table.add_row().cells, (change.old_at, change.new_at), (change.old, change.new)):
            cell.paragraphs[0].add_run(f"{n}. {change.kind}" + (" · " + place if place else "")).bold = True
            cell.add_paragraph(clean(quote) if quote else "—")
    out = io.BytesIO()
    doc.save(out)
    version_fs.local(folder)
    folder.mkdir(parents=True, exist_ok=True)
    version_fs.folder_key(folder)
    to = free(folder, "Document changes", ".docx")
    file_io.write(to, out.getbuffer())
    return to


class CompareDocuments:
    def __init__(self, brain):
        self.brain = brain
        self.enabled = (brain.cfg.raw.get(KEY) or {}).get("enabled", True)
        self.ready = self.result = self.running = self.process = None
        self.turn, self.until, self.saving = -1, 0, False

    def _here(self):
        b = self.brain
        return b.versions._here() and not b.screenshots.covered() and not (b.actions and b.actions._locked())

    def forget(self):
        self.result = None
        if self.running:
            self.running.set()
            self.running = None
        process = self.process
        if process and process.poll() is None:
            process.kill()
        if self.brain.stage:
            self.brain.stage.forget_card(KEY)

    def handle(self, text):
        b = self.brain
        if not (self.result or self.running or re.search(r"\b(?:compare|diff|between)\b", text, re.I)):
            return None
        t = pair.clean(text)
        names = pair.request(text, b.files)
        stop = self.running and not self.saving and _STOP.fullmatch(t)
        recent = self.result and self.turn + 1 >= b.deeds.turn and time.monotonic() < self.until
        follow = next((k for k, pattern in _FOLLOW.items() if pattern.fullmatch(t)), None) if recent else None
        if not (names or stop or follow) or b.pipelines and (b.pipelines.match(text) or b.pipelines.teaching(text)):
            return None
        if not self._here():
            return HERE
        if not self.enabled or not b.files or not b.actions:
            return "Document comparison or file access is switched off."
        b.actions.moved_on()
        b.actions.trace = []
        b.files.moved_on()
        if stop:
            self.forget()
            return "I've stopped comparing the files."
        if self.running:
            if self.saving:
                return "I'm still saving the Word file."
            return "I'm still comparing the documents. Say “stop comparing” to cancel."
        if names:
            self.forget()
            return self._start(names)
        self.turn, self.until = b.deeds.turn, time.monotonic() + ANSWER_SECONDS
        result = self.result
        if follow == "save":
            return self._start(result)
        if follow in ("all", "numbers"):
            result.at, result.numbers = 0, follow == "numbers"
        said = result.read(1 if follow == "next" else 2)
        self._show()
        return said

    def _show(self):
        if self.brain.stage:
            self.brain.stage.put_up(**self.result.card())

    def _ask(self, q):
        b = self.brain
        labels = [f"{i}. {p.label()}" for i, p in enumerate(q.options, 1)]
        if b.stage and labels:
            b.stage.put_up("Choose files", unkept("\n".join(labels)), kind="sources", key=KEY, private=True)

        def choose(text):
            if confirm_reply(text) in ("yes", "no"):
                return None
            answer = q.answer(text)
            if answer:
                return lambda: self._start(answer) if self._here() else HERE

        # Names from disk stay out of the pending question, which also goes in the action trace.
        question = b.actions._ask(q.ask, None, about=KEY, themselves=True)
        b.actions.bind_message()
        p = b.actions.pending
        p.answer, p.needs = choose, True
        p.refused = self.forget
        p.adjust = lambda text: HERE if not self._here() else q.ask if confirm_reply(text) == "yes" else None
        return (unkept(". ".join(labels[:4])) + ". " if labels else "") + question

    def _start(self, request):
        """Resolve names off the voice thread too. Only the voice loop may install a new question."""
        if isinstance(request, pair.Question):
            return self._ask(request)
        b = self.brain
        self.saving = isinstance(request, Result)
        group = b.deeds.group
        done, release = threading.Event(), threading.Event()
        cancelled = self.running = threading.Event()
        answer = _FAILED

        def finish():
            if cancelled.is_set() or self.running is not cancelled:
                return ""
            self.running = None
            if not self._here():
                return ""
            if isinstance(answer, pair.Question):
                if b.actions.awaiting() or group != b.deeds.group:
                    return "I need to check which files you meant. Ask me to compare them again."
                return self._ask(answer)
            if isinstance(answer, str):
                if not self.saving and b.stage:
                    b.stage.forget_card(KEY)
                return answer
            self.turn, self.until = b.deeds.turn, time.monotonic() + ANSWER_SECONDS
            self.result = answer
            if b.actions.awaiting():
                return ""
            said = answer.summary + (" " + answer.read(2) if answer.rows else "")
            self._show()
            return said

        def work():
            nonlocal answer
            try:
                if isinstance(request, Result):
                    from .maker import documents
                    folder = (b.cfg.raw.get("making") or {}).get("folder")
                    to = save(request, b.cfg.path(folder) if folder else documents() / "Made for you")
                    answer = "Saved a new Word document, " + unkept(f"{to.name} in {to.parent.name}") + "."
                else:
                    paths = pair.find(b, request) if isinstance(request[0], str) else request
                    if not cancelled.is_set():
                        answer = paths if isinstance(paths, pair.Question) else self._compare(paths, cancelled)
            except ActionError:
                answer = "I couldn't see both saved files. Save them first or tell me their names."
            except OSError as e:
                answer = file_io.message(e)
            except Exception:
                if isinstance(request, Result):
                    answer = "I couldn't save the comparison. Check the folder and free space."
            finally:
                done.set()
            release.wait()
            if later and not cancelled.is_set():
                self.ready(finish)

        threading.Thread(target=work, daemon=True, name="Compare documents").start()
        later = not done.wait(.15 if self.ready else None)
        release.set()
        if not later:
            return finish()
        return "I'm making the Word file." if isinstance(request, Result) else "I'm comparing the saved files. You can say “stop comparing”."

    def _compare(self, paths, cancelled):
        jobs = self.brain.file_jobs
        if jobs and any(jobs.unsaved(str(p)) for p in paths if p.suffix.lower() in (".docx", ".docm")):
            return "Word has unsaved edits. Save them first so I compare what you see."
        quiet = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
        if cancelled.is_set():
            return ""
        with subprocess.Popen([sys.executable, "-m", "jarvis.document_diff"], cwd=Path(__file__).resolve().parent.parent,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **quiet) as proc:
            self.process = proc
            try:
                if cancelled.is_set():
                    proc.kill()
                    return ""
                raw, _ = proc.communicate(json.dumps(list(map(str, paths))).encode(), timeout=180)
            except subprocess.TimeoutExpired:
                proc.kill()
                return "It took too long to read the files. I stopped the comparison."
            finally:
                if self.process is proc:
                    self.process = None
        data = json.loads(raw)
        if "error" in data:
            return data["error"]
        return Result([p.name for p in paths], data["summary"], [Change(**r) for r in data["rows"]])
