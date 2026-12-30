"""Local Word layout requests. Only rules spoken by the user can become preferences."""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from .request_words import after_preface
from . import file_io
from .actions.pc import ActionError
from .actions.runner import tidy
from .conversation import unkept
from .making.common import BODY

_FONTS = {"times": "Times New Roman", "times new roman": "Times New Roman",
          **{f.lower(): f for f in (BODY, "Arial", "Aptos", "Georgia", "Cambria", "Garamond", "Verdana", "Tahoma")}}
_FONT = "|".join(sorted(_FONTS, key=len, reverse=True))
_SPACING = {"single": 1, "double": 2, "one and a half": 1.5, "1.5": 1.5, "1": 1, "2": 2}
_RULES = (
    (rf"({_FONT})(?: font)?", "font", _FONTS.get),
    (r"(?:size |font size )?(8|9|1\d|20)(?:[ -]?(?:pt|points?))?", "size", int),
    (rf"({'|'.join(map(re.escape, _SPACING))})[ -](?:spaced|(?:line )?spacing)", "spacing", _SPACING.get),
    (r"(?:put )?(?:my )?name in (?:the )?header", "header", lambda _: True),
    (r"(?:no|without) (?:my )?(?:name in (?:the )?)?header", "header", lambda _: False),
    (r"(one|[1-3](?:\.\d{1,2})?)[ -]?(cm|centimetres?|centimeters?|inches|inch) margins?", "margin", None),
)
_RULE_START = re.compile(rf"\b(?:{_FONT}|(?:single|double|1\.5|one and a half)[ -](?:spac|line)|(?:my )?name in (?:the )?header|"
                         r"(?:put |without |no )(?:my )?(?:name in (?:the )?)?header|(?:font )?size \d|(?:one|\d+(?:\.\d+)?)[ -]?(?:pt|points?|cm|centimetres?|centimeters?|inch|inches)\b)")
_IN_PLACE = re.compile(r"(?:in place|(?:in|on) (?:the |this )?(?:open (?:one|document|file|copy)|original(?: document| file)?|same (?:one|file|document))|without a copy)")
_DOC = r"(?:essay|ia|paper|draft|(?:word )?(?:doc|document|file))"
_HERE = rf"(?:this|that|it|(?:this|that|the|my) (?:open )?{_DOC}|the open one)"
_NAMED = rf"(?:(?:my|the) [\w' -]{{1,70}} {_DOC}|(?:my |the )?[\w' -]{{1,70}}\.docx|(?:the |my )?{_DOC} (?:called|named) [\w' -]{{1,70}})"
_TARGET = rf"(?P<target>{_HERE}|{_NAMED})"
_FEATURE = r"(?P<feature>(?:(?:a|the) )?(?:contents page|table of contents|page numbers))"
_REQUESTS = [re.compile(x) for x in (
    rf"set out {_TARGET}(?: properly)?", rf"set {_TARGET} out(?: properly)?",
    rf"format (?!this$|it$|that$){_TARGET}(?: properly)?",
    rf"(?:put in|add|insert|put) {_FEATURE}(?: (?:in|into|to|on|for) {_TARGET})?",
    rf"give {_TARGET} {_FEATURE}",
    rf"number the pages(?: (?:of|in|on) {_TARGET})?",
)]
_OTHER = re.compile(r"\b(?:send|e-?mail|buy|order|delete|remove|submit|hand in|share|upload|post|print|write|rewrite|grade|mark|cite|then)\b")


@dataclass(frozen=True)
class Rules:
    font: str = BODY
    size: int = 12
    spacing: float = 1.5
    margin: float = 1  # inches
    header: bool = False

    def describe(self):
        gap = {1: "single", 1.5: "one and a half", 2: "double"}[self.spacing]
        return f"{self.font} {self.size}, {gap} spacing and {self.margin:g}-inch margins" + (", with your name in the header" if self.header else "")


@dataclass(frozen=True)
class Request:
    kind: str
    target: str
    original: bool
    changes: dict


def _rules(t):
    changes = {}
    while t:
        t = re.sub(r"^(?:(?:and|with|use|using|in|at)\b|[, :;-])+", "", t)
        if not t:
            break
        for pattern, key, convert in _RULES:
            if m := re.match(pattern + r"(?=$|[ ,;])", t):
                if key == "margin":
                    n = 1 if m[1] == "one" else float(m[1])
                    value = round(n / 2.54, 4) if m[2].startswith("c") else n
                else:
                    value = convert(m[1] if m.groups() else "")
                if key in changes:
                    return None
                changes[key], t = value, t[m.end():]
                break
        else:
            return None
    return changes


def parse(text):
    t = tidy(after_preface(text)).lower().replace("’", "'")
    if match := re.fullmatch(r"(?:my |the )?(?:school(?:'s)? (?:essay )?|essay )(?:formatting |layout )?rules (?:are|should be) (.+)", t):
        changes = _rules(match[1])
        return Request("rules", "", False, changes) if changes else None
    t = re.sub(r"(?<!\d)\.(?= )", ",", t)
    if not t.startswith(("set ", "format ", "give ", "add ", "insert ", "put ", "number ")) or _OTHER.search(t):
        return None
    original = bool(re.search(rf"\b{_IN_PLACE.pattern}(?=$|[, ])", t))
    if original:
        t = re.sub(rf"[, ]+{_IN_PLACE.pattern}(?=$|[, ])", " ", t).strip(" ,")
    t = re.sub(r"[, ]+in a copy$", "", t)
    changes = {}
    if start := _RULE_START.search(t):
        changes = _rules(t[start.start():])
        if not changes:
            return None
        t = re.sub(r"(?:[ ,:;-]|\b(?:using|use|with|in|at|(?:my )?school(?:'s)? rules(?: are)?))+$", "", t[:start.start()])
    for rx in _REQUESTS:
        if m := rx.fullmatch(t):
            target = m["target"] or ""
            if re.fullmatch(_HERE, target):
                target = ""
            target = re.sub(rf"^(?:the |my )?{_DOC} (?:called|named) ", "", target)
            item = m.groupdict().get("feature", "")
            kind = "numbers" if "page numbers" in item or t.startswith("number ") else "contents" if item else "all"
            return Request(kind, target, original, changes)


class Essay:
    def __init__(self, brain, keep=True):
        self.b = brain
        self.path = brain.cfg.path(brain.cfg.codex.get("workspace", "./workspace")) / ".jarvis_essay.json" if keep else None
        self.rules = None
        if self.path and self.path.exists():
            try:
                values = json.loads(self.path.read_text(encoding="utf-8"))
                r = Rules(**values)
                if (re.fullmatch(r"[\w -]{1,45}", r.font) and type(r.size) is int and 8 <= r.size <= 20 and r.spacing in _SPACING.values()
                        and .39 <= r.margin <= 4 and type(r.header) is bool):
                    self.rules = r
            except (ValueError, TypeError, OSError):
                pass

    def remember(self, rules):
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(asdict(rules)), encoding="utf-8")
            tmp.replace(self.path)
        self.rules = rules

    def forget(self):
        if self.path:
            self.path.unlink(missing_ok=True)
        self.rules = None

    def undo(self, how):
        from .essay_word import undo
        return undo(self.b, how)

    def _here(self):
        return not (self.b._from_elsewhere() or self.b.perhaps_not_me or self.b.always_allow.standing_in or self.b.actions._locked())

    def _path(self, request):
        from .files import parse as find, score

        b, target = self.b, request.target
        saved = b.actions.saved
        opened = [d for d in saved.office.open_now() if d.program == "Word"] if saved else []
        if saved and "Word" in saved.office.silent:
            raise ActionError("Word isn't answering, so I've left the document alone.")
        if not target:
            doc = next((d for d in opened if d.front), None)
            if not doc or not doc.path:
                raise ActionError("Open a saved Word document first, or name the file.")
            path = Path(doc.path)
        else:
            draft = b.ias.draft_of(target) if b.ias else None
            if draft:
                if not draft[1]:
                    raise ActionError("I'm not sure that's your draft. Open it in Word first.")
                path = Path(draft[0].path)
            else:
                want = find(target, b.files.now(), told=True) if b.files else None
                if not want or not want.words:
                    raise ActionError("I couldn't find a Word file by that name.")
                want.ext = "docx"
                matches = sorted(b.files.matching(want), key=lambda f: score(want, f), reverse=True)
                if not matches:
                    raise ActionError("I couldn't find a Word file by that name.")
                if len(matches) > 1 and score(want, matches[0]) == score(want, matches[1]):
                    raise ActionError("I found several Word files with that name. Open the one you want first.")
                path = Path(matches[0].path)
        if any(d.path and Path(d.path) == path and d.changed for d in opened):
            raise ActionError("Save the latest changes in Word first.")
        if not path.is_absolute() or path.suffix.lower() != ".docx":
            raise ActionError("I need a local Word file ending in .docx.")
        return path

    def handle(self, text):
        self.card = None
        request = parse(text)
        b = self.b
        if not request or b._mid_answer() or b.noting() or b.pipelines and (b.pipelines.match(text) or b.pipelines.teaching(text)):
            return None
        # “Number the pages” can also refer to the one PDF selected in front.
        if request.kind == "numbers" and not request.target and b.file_jobs:
            job = b.file_jobs.understand(text)
            if job and job.text.startswith("pages stamp "):
                return None
        if not self._here():
            return "Ask me at the unlocked computer to set out a document."
        if request.kind == "rules":
            rules = replace(self.rules or Rules(), **request.changes)
            b.settle()
            try:
                self.remember(rules)
            except OSError:
                return "I couldn't save the school rules."
            return f"I'll set out essays with {rules.describe()}."
        try:
            return self._prepare(request)
        except ActionError as e:
            return str(e)
        except OSError as e:
            return file_io.message(e)
        except Exception:
            return "I couldn't safely read that Word file, so I've left it alone."

    def _prepare(self, request):
        from .essay_layout import Layout
        from .making.translate import source_stamp

        b = self.b
        path = self._path(request)
        mark = source_stamp(file_io.ready(path, check_office=not request.original))
        if not mark:
            return "I need an ordinary Word file saved on this computer."
        rules = replace(self.rules or Rules(), **request.changes)
        name = str(b.cfg.raw.get("user_real_name") or "").strip()
        job = Layout(path, request.kind, rules, name)
        live = None
        if request.original:
            from .essay_word import current
            live = current(b, path)[2]

        def unchanged():
            return self._here() and mark == source_stamp(path) and self._path(request) == path

        def finish(header=""):
            b.settle()
            if header:
                job.name = header
            try:
                if not unchanged():
                    return "The document or window changed, so I've left it alone."
                if not job.apply():
                    if request.kind == "contents" and not job.contents:
                        return "I couldn't find any headings for a contents page, so I left it alone."
                    said = "It's already set out that way, so I changed nothing."
                else:
                    if live:
                        from .essay_word import change
                        change(b, job, live)
                        where = "in Word, in one undo step"
                    else:
                        out = job.save(unchanged)
                        where = f"in a copy beside the original called {unkept(out.name)}"
                    said = _summary(job, where)
            except ActionError as e:
                return str(e)
            except OSError as e:
                return file_io.message(e)
            except Exception:
                return "I couldn't verify that every word and note stayed the same, so I didn't keep the changes."
            if request.changes:
                try:
                    self.remember(rules)
                except OSError:
                    return said.rstrip(".") + ", but I couldn't save the rules for next time."
            return said

        needs_name = job.kind == "all" and rules.header and not name
        if not job.uncertain and not needs_name:
            return finish()
        # Only the private display lists the actual lines. A pending question can go to the planner.
        place = "the open document" if live else "a copy"
        question = ""
        if job.uncertain:
            lines = [f"Paragraph {n} — {line}" for n, line in job.uncertain]
            self.card = {"title": "Possible headings", "text": unkept("\n".join(lines)), "private": True}
            numbers = ", ".join(str(n) for n, _ in job.uncertain)
            which = "paragraph" if len(lines) == 1 else "paragraphs"
            question = f"I'm unsure about {which} {numbers}. Treat {'it as a heading' if len(lines) == 1 else 'them all as headings'} and format {place}?"
        if not needs_name:
            said = b.actions._ask(question, finish, themselves=True)
            b.actions.bind_message()
            return said
        question = (question + " " if question else "") + 'What name goes in the header? Say “use” followed by your name to go ahead.'

        def answer(heard):
            match = re.fullmatch(r"(?:yes[, ]+)?use ([^\W\d_][^\W_]*(?:[ ’'-][^\W\d_]+){0,5})", tidy(heard), re.I)
            if match and not _OTHER.search(heard.lower()) and not b.actions.pending.parked:
                return lambda: finish(match[1])

        said = b.actions._ask(question, None, themselves=True)
        b.actions.bind_message()
        b.actions.pending.answer, b.actions.pending.needs = answer, True
        return said


def _summary(job, where):
    if job.kind == "numbers":
        return f"I added page numbers {where}."
    if job.kind == "contents":
        return f"I added a contents page from {job.headings} heading{'s' if job.headings != 1 else ''} {where}."
    changes = []
    if job.headings:
        changes.append("heading styles")
    if job.toc:
        changes.append("a contents page")
    if any(not name for _, _, name in job.stories):
        changes.append("page numbers")
    if any(hanging for _, _, hanging in job.changed):
        changes.append("hanging references")
    if job.captions:
        changes.append("numbered captions")
    if not job.headings and not job.contents:
        changes.append("no contents page because I found no headings")
    return f"I used {job.rules.describe()} {where}" + (", with " + ", ".join(changes) if changes else "") + "."
