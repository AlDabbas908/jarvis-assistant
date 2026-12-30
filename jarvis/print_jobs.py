"""A request to put one document on paper. Only the user's words go through asked(), never a plan or a page."""
from __future__ import annotations

import hashlib
import re
import secrets
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

from .request_words import after_preface
from . import file_io, printing
from .conversation import unkept
from .file_work import PICTURES, SHEETS, SLIDES, WORD, CantDo
from .print_pages import KINDS, TEXT, prepare
from .print_queue import MacQueue, Receipt, WindowsQueue, blocked
from .reckon import number

_NUM = r"(?:\d{1,6}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty)"
_OPTIONS = re.compile(
    rf"(?<![\w.-])(?:"
    rf"(?:with )?(?P<copies>{_NUM}) (?:cop(?:y|ies)|times)(?: of)?|(?P<times>twice|once|thrice)|"
    rf"(?:from )?pages? (?P<first>{_NUM})(?: *(?:to|through|[-–—]) *(?:page )?(?P<last>{_NUM}))?(?: of)?|"
    r"(?P<duplex>(?:double|two|2)[ -]sided|duplex|(?:on )?both sides)|(?P<single>(?:single|one|1)[ -]sided)|"
    r"(?:(?:flip|turn|bind)(?:ping|ing)? )?(?:on )?(?:the )?(?P<edge>short|long)[ -]edge|"
    r"(?:in )?(?P<colour>black[ -](?:and|&)[ -]white|b&w|gr[ae]yscale|monochrome|colou?r)|"
    r"(?:in )?(?P<layout>landscape|portrait)(?: mode)?|"
    r"(?P<pair>(?:two|2)(?: pages?)? (?:to|per|on) (?:a |each |one |the )?sheet|(?:two|2)[ -]up)"
    r")(?![\w.])", re.I)
_HERE = re.compile(r"(?:(?:this|that|the|my|the current) )?(?:(?:open|selected|current|highlighted) )?(?:file|document|pdf|picture|photo|image|spreadsheet|workbook|presentation|slides|word document|text file|excel (?:spreadsheet|sheet|file|workbook)|powerpoint(?: presentation)?|one)|this|it|that|what i(?:'ve| have) (?:selected|open|got open)", re.I)
_PAGE = re.compile(r"(?:(?:this|that|the) )?(?:(?:current|open) )?(?:web ?page|page|tab|browser tab)(?: in front(?: of me)?)?", re.I)


@dataclass(frozen=True)
class Request:
    target: str = "this"
    printer: str = ""
    copies: int = 1
    first: int = 1
    last: int | None = None
    edge: str = ""  # "" is one-sided
    colour: str = ""  # "mono", "colour" or printer default
    landscape: bool = False
    pair: bool = False
    error: str = ""

    def sheets(self, pages):
        per = (2 if self.edge else 1) * (2 if self.pair else 1)
        return ((pages + per - 1) // per) * self.copies


def asked(text: str) -> Request | None:
    from .actions.runner import plain
    from .halfway import changed_mind
    from .paper import asked as newspaper

    if not re.search(r"\bprint\b", text, re.I):
        return None
    t = plain(after_preface(text))
    start = re.match(r"print(?: out| off)? +", t, re.I)
    if not start or newspaper(text) or re.search(r"\b(?:3[ -]?d print|on my 3[ -]?d printer)\b", t, re.I):
        return None
    t = t[start.end():]
    # Protect a quoted printer name too, including options like "Colour" in its name.
    named = re.search(r'(?:^| )(?:on|using|to|with) (?:the |my )?["“](.+?)["”](?= |,|$)', t, re.I)
    if named:
        t = t[:named.start()] + " " + t[named.end():]
    # Inside quotes even "twice" and "page 2" are part of the name.
    quoted = re.match(r'["“](.*)["”](?: |,|$)', t)
    if quoted:
        t = "NAME " + t[quoted.end():]
    if changed_mind("print " + t):
        return None
    choices = {}
    # A model name can include "Color" or "Duplex". Treat bare option words in a
    # destination as part of it, up to the next comma or explicit "in colour".
    destination = re.search(r"\b(?:on|using|to) (?!both sides|(?:the )?(?:long|short)[ -]edge|a sheet|\d+\b)[^,]+", t, re.I)

    def take(m):
        key = m.lastgroup
        if (destination and destination.start() < m.start() < destination.end() and
                m[0].lower() in ("color", "colour", "duplex")):
            return m[0]
        if key == "last":
            key = "first"
        if key in choices:
            choices["error"] = True
        choices[key] = m[key].lower()
        if m["last"]:
            choices["last"] = m["last"].lower()
        return " "

    rest = _OPTIONS.sub(take, t)
    rest = re.sub(r"[ ,]+", " ", rest).strip()
    rest = re.sub(r"(?: and)+$|^and ", "", rest, flags=re.I)
    printer = re.search(r"(?:^| )(?:on|to|using|with) (?:the |my )?(.+)$", rest, re.I)
    name = named[1] if named else printer[1].strip('"“” ') if printer else ""
    target = (rest[:printer.start()] if printer else rest).strip()
    target = re.sub(r"^(?:of |and )+|(?: and)+$", "", target, flags=re.I)
    target = re.sub(r"^(?:the |my )?(?:file|document) (?:called|named) ", "", target, flags=re.I)
    if quoted:
        target = target.replace("NAME", quoted[1], 1)
    if not target and not choices and not name:
        return None
    if named and printer or "error" in choices or "times" in choices and "copies" in choices or "single" in choices and ("duplex" in choices or "edge" in choices):
        return Request(error="I heard conflicting print settings. Nothing was printed.")
    if ("first" in choices and re.match(r"to ", rest, re.I) and (name.isalpha() and number(name.lower()) is not None or name.isnumeric()) or
            re.search(r"\b(?:to|per|on) (?:a |each )?sheet$", rest, re.I)):
        return Request(error="I couldn't make out the page range or layout. Nothing was printed.")
    if not quoted and re.search(r"\b(?:pages?|cop(?:y|ies)|sided|sheet|times)\b", target, re.I) and not (_PAGE.fullmatch(target) or _HERE.fullmatch(target)):
        return Request(error="I couldn't make out the print settings. Try 'print pages 2 to 5'.")
    copies = int(number(choices["copies"])) if "copies" in choices else {"twice": 2, "thrice": 3}.get(choices.get("times"), 1)
    first = int(number(choices.get("first", "1")))
    last = int(number(choices.get("last", choices["first"]))) if "first" in choices else None
    if not 1 <= copies <= 999 or not first or last is not None and last < first:
        return Request(error="I need 1 to 999 copies and page numbers starting at 1, in order.")
    colour = choices.get("colour", "")
    return Request(target or "this", name, copies, first, last, choices.get("edge", "long" if "duplex" in choices else ""),
                   ("colour" if colour.startswith("col") else "mono") if colour else "", choices.get("layout") == "landscape", "pair" in choices)


def _named(files, target):
    """Use the file index, including its subject aliases. Keep even equal-size duplicates for the user to choose."""
    from .files import _in_time, _of_kind, parse

    if not files:
        return []
    name = re.sub(r"^(?:my|the) ", "", target, flags=re.I).casefold()
    candidates = [f for f in files.index.files(fresh=True) if not f.folder and Path(f.path).suffix.lower() in KINDS]
    exact = [f for f in candidates if f.name.casefold() in (name, target.casefold())]
    if exact:
        return [Path(f.path) for f in exact]
    want = parse(target, datetime.now(), told=True)
    if not want or not want.order:
        return []
    return [Path(f.path) for f in _of_kind(want, candidates) if _in_time(want, f) and set(want.order) <= set(f.words)
            and all(w in f.within for w in want.place)]


def _called(target, path):
    """Whether they said all of the file's name, whatever its endings, rather than only some words of it."""
    name = path.name
    while (end := Path(name).suffix.lower()) in KINDS:
        name = name[:-len(end)]
    said = set(_key(target).split()) | set(re.findall(r"\w+", target.casefold()))
    return bool(name) and set(re.findall(r"[^\W_]+", name.casefold())) <= said


def _right_kind(target, path):
    for pattern, kinds in (("pdf", {".pdf"}), ("picture|photo|image", PICTURES), ("spreadsheet|workbook|excel", SHEETS),
                           ("word", WORD), ("text file", TEXT), ("powerpoint|presentation|slides", SLIDES)):
        if re.search(rf"\b(?:{pattern})\b", target, re.I):
            return path.suffix.lower() in kinds
    return True


def _key(name):
    return " ".join(name.replace("_", " ").casefold().split())


def _printer_names(names):
    return {_key(name) for name in ([names] if isinstance(names, str) else names or []) if isinstance(name, str) and name.strip()}


_HERE_ONLY = "I can only print or cancel a print job when you ask at the unlocked computer."
_UNSURE = "I couldn't tell whether the queue took it. Check the queue. I won't try again."
_CHANGED = "The file changed. Nothing was printed. Save it and ask again."
_RECENT = 120  # an echo, or recognition finishing a second time
_CANCEL = re.compile(r"(?:cancel|stop) (?:that|it|printing|(?:the |my |that |this |the last )?print job)", re.I)


class PrintJobs:
    def __init__(self, brain, queue, home=(), shared=()):
        self.brain, self.runner, self.queue = brain, brain.actions, queue
        self.home, self.shared = _printer_names(home), _printer_names(shared)
        self.front = self._front
        self.read = self._read
        self.prepare = prepare
        self.announce = None
        self.sleep = time.sleep
        self.lock = threading.Lock()
        self.recent = {}
        self.last = self.last_reply = None

    def _here(self):
        b = self.brain
        return not (b.away_speaker or b.on_schedule or b.perhaps_not_me or b.always_allow.standing_in or self.runner._locked()
                    or self.runner.last_moment.source not in ("", "voice", "typed") or b._dropped())

    def _front(self):
        from .in_front import make_in_front

        it = make_in_front(self.runner.pc, self.brain.files)
        return it.look() if it else ("", None)

    def _read(self):
        from .ask_page import read_front

        return read_front(self.runner.pc)

    def _once(self, do):
        """Also used for each answer. Never run an old confirmation twice, even from concurrent turns."""
        used = False

        def run():
            nonlocal used
            if not self.lock.acquire(blocking=False):
                return "I'm already checking a print job. I haven't started another."
            try:
                if used:
                    return "I've already dealt with that print request."
                used = True
                if not self._here():
                    return _HERE_ONLY
                return do()
            except CantDo as e:
                return unkept(str(e).rstrip(".") + ".")
            except Exception as e:
                return file_io.message(e, "I couldn't check the document or printer. Nothing was submitted.")
            finally:
                self.lock.release()
        return run

    def _ask(self, question, run):
        said = self.runner._ask(question, run, themselves=True)
        self.runner.bind_message()  # a queued choice or yes cannot release this print job
        return said

    def _choose(self, kind, items, names, use):
        """The names can themselves be instructions. The question in Pending (and its trace) contains none of them."""
        from .actions.runner import plain
        from .files import _NTH, _PICK

        def answer(text):
            m = _PICK.fullmatch(plain(text).lower())
            if m and isinstance(n := _NTH[m["nth"]], int) and n < min(8, len(items)):
                if n == -1 and len(items) > 8:
                    return None
                return self._once(lambda: use(items[n]))

        shown = " ".join(f"{i}. {name}." for i, name in enumerate(names[:8], 1))
        question = self._ask(f"Which {kind} do you mean? Say the number.", lambda: "I need a number.")
        self.runner.pending.needs, self.runner.pending.answer = True, answer
        return f"{unkept(shown)} {question}"

    def start(self, req):
        return self._once(lambda: self._find(req))()

    def _find(self, req):
        if req.error:
            return req.error
        by_name = not (_HERE.fullmatch(req.target) or _PAGE.fullmatch(req.target))
        if not by_name:
            from .actions.pc import ActionError
            try:
                kind, source = self.front()
            except ActionError:
                return "I can't see a saved file there. Save it and select it in its folder first."
            if kind == "page" and (_PAGE.fullmatch(req.target) or req.target.lower() in ("this", "it", "that")):
                web = self.read()
                if not web or self.front() != (kind, source):
                    return "I couldn't get a clean copy of the page in front. Save it as a PDF first."
                return self._printer(req, None, web)
            paths = list(map(Path, source)) if kind == "files" and not _PAGE.fullmatch(req.target) else []
            if paths and not all(_right_kind(req.target, p) for p in paths):
                return "That selection doesn't match the type of file you asked for. Select the right file first."
        else:
            paths = _named(self.brain.files, req.target)
        if not paths:
            return self._ask("I can't tell which file you mean. Open or select the right one. Shall I print that one?",
                             self._once(lambda: self._find(replace(req, target="this"))))
        if len(paths) > 1:
            return self._choose("file", paths, [f"{p.name} in {p.parent.name}" for p in paths], lambda p: self._printer(req, p))
        if by_name and not _called(req.target, paths[0]):
            # Like _choose, the name is said but never becomes part of the question.
            return f"The closest I have is {unkept(paths[0].name)}. " + self._ask("Shall I print that one?", self._once(lambda: self._printer(req, paths[0])))
        return self._printer(req, paths[0])

    def _printer(self, req, path, web=None):
        found = self.queue.printers() if self.queue else []
        if req.printer:
            options = [p for p in found if _key(p["name"]) == _key(req.printer)]
            if not options:
                options = [p for p in found if printing.paper(p) and _key(req.printer) in _key(p["name"])]
            if not options:
                return "I can't find that printer on this computer."
        else:
            options = [p for p in found if printing.paper(p)]
            if not options:
                return "I can't find a paper printer on this computer."
        ready = [p for p in options if not blocked(p)]
        if not ready:
            return f"{unkept(options[0]['name'])} is {blocked(options[0])}. Nothing was printed."
        if not req.printer:
            ready = [p for p in ready if p.get("default")] or [p for p in ready if _key(p["name"]) in self.home] or ready
        if len(ready) > 1:
            return self._choose("printer", ready, [p["name"] for p in ready],
                                lambda p: self._printer(replace(req, printer=p["name"]), path, web))
        p = ready[0]
        self.queue.check(p, req)
        if self._unsaved(path):
            return "There are unsaved changes. Save the file first so I print the right version."
        if path:
            file_io.ready(path)
        doc = self.prepare(req, path, web=web)
        name, sheets = p["name"], req.sheets(doc.pages)
        size = f"{sheets} sheet{'s' if sheets != 1 else ''}, {req.copies} {'copies' if req.copies != 1 else 'copy'}"
        label = f"{unkept(name.replace('_', ' '))}, {size}."
        home = _key(name) in self.home
        shared = p.get("shared") or _key(name) in self.shared or not home
        risks = []
        if not printing.paper(p):
            risks.append("That makes a file in Downloads.")
        elif not (home or p.get("default")):
            risks.append("That isn't your home or usual printer.")
        if shared and doc.personal and printing.paper(p):
            risks.append("This looks private and the printer may be shared.")
        if sheets > 10:
            risks.append("That's over ten sheets.")

        def send():
            return self._submit(req, doc, p, label)

        if risks or isinstance(self.queue, (MacQueue, WindowsQueue)):
            question = self._ask("I can't undo printed pages. Shall I print it?", self._once(send))
            return " ".join([label, *risks, question])
        return send()

    def _unsaved(self, path):
        return (path and path.suffix.lower() in WORD | SHEETS | SLIDES and self.runner.saved
                and self.runner.saved.changed_in_office(str(path)))

    def _submit(self, req, doc, printer, label):
        name = printer["name"]
        fresh = next((p for p in self.queue.printers() if p["name"] == name), None)
        if not fresh or blocked(fresh):
            return f"The printer is {blocked(fresh) if fresh else 'no longer there'}. Nothing was printed."
        options = self.queue.check(fresh, req)
        if any(fresh.get(k) != printer.get(k) for k in ("driver", "port", "default", "shared")):
            return "The printer changed. Check it and ask me again."
        if not doc.unchanged() or self._unsaved(doc.original):
            return _CHANGED
        now = time.monotonic()
        self.recent = {k: t for k, t in self.recent.items() if now - t < _RECENT}
        key = (doc.fingerprint, replace(req, printer="", target=""))
        if key in self.recent:
            return "I already tried that print job. Check the queue. I haven't sent a second copy."
        if not self._here():
            return _HERE_ONLY
        title = "Jarvis-" + secrets.token_hex(12)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            pdf = Path(folder, "pages.pdf")
            pdf.write_bytes(doc.pdf)
            if not self._here():
                return _HERE_ONLY
            if not doc.unchanged():
                return _CHANGED
            self.recent[key], self.last = time.monotonic(), None  # even a timeout is an attempt
            try:
                number = self.queue.submit(fresh, req, pdf, title, options)
            except CantDo:
                self.recent.pop(key)  # known to have stopped before StartDoc
                raise
            except Exception:
                return _UNSURE
            finally:
                if key in self.recent:
                    self.recent[key] = time.monotonic()  # a long print may have taken minutes
            if type(number) is not int or number < 1:
                return _UNSURE
        self.last = Receipt(name, number, title)
        self.brain.deeds.did("sent a document to the printer",
                             {"do": "print_queue", "title": title, "number": number,
                              "device": hashlib.sha256(name.encode()).hexdigest()},
                             why="I can't undo printed pages", tag=title)
        self.last_reply = f"The queue accepted it on {label}"
        if not doc.unchanged():
            self.last_reply += " The original changed while I was printing. The queue has the earlier copy."
        if self.announce:
            try:
                threading.Thread(target=self.watch, args=(self.last,), daemon=True).start()
            except RuntimeError:
                self.last_reply += " I can't watch the queue."
        return self.last_reply

    def watch(self, receipt):
        for delay in (2, 4, 8):
            self.sleep(delay)
            if receipt != self.last:
                return
            try:
                reason = self.queue.job(receipt)
            except Exception:
                reason = "no longer reporting its status"
            if reason is None:
                return
            if reason and reason != "printing":
                break
        if reason != "printing" and receipt == self.last:
            self.last_reply = f"Your print job is {reason or 'still waiting in the queue'}. Say 'cancel that' to stop it."
            self.announce(self.last_reply)

    def undo(self, how):
        """A later print or restart must not redirect a cancellation. The OS queue
        checks the random title as well as the job number before cancelling."""
        from .actions.pc import ActionError

        if not self._here() or not self.brain.at_unlocked_computer():
            raise ActionError(_HERE_ONLY)
        if not re.fullmatch("Jarvis-[0-9a-f]{24}", how["title"]) or type(how["number"]) is not int or how["number"] <= 0:
            raise ActionError("That isn't my print receipt.")
        try:
            name = next(p["name"] for p in self.queue.printers() if hashlib.sha256(p["name"].encode()).hexdigest() == how["device"])
            receipt = Receipt(name, how["number"], how["title"])
            cancelled = self._here() and self.queue.job(receipt, cancel=True)
        except Exception:
            raise ActionError("I couldn't verify that print job. Check the queue.") from None
        if cancelled != "cancelled":
            raise ActionError("My job is no longer in the queue. I can't undo printed pages.")
        if self.last == receipt:
            self.last = None
        return "I cancelled my print job. Anything already printed stays on paper."

    def cancel(self, text):
        from .actions.runner import plain

        if not self.last or self.runner.awaiting() or not (m := _CANCEL.fullmatch(plain(text))):
            return None
        if m[0].lower() in ("cancel that", "cancel it", "stop that", "stop it"):
            if not self.brain.history or self.last_reply not in self.brain.history.last():
                return None
        if not self._here():
            return _HERE_ONLY
        receipt = self.last
        try:
            cancelled = self.queue.job(receipt, cancel=True)
        except Exception:
            return "I couldn't confirm cancellation. Check the print queue."
        if self.last == receipt:
            self.last = None
        if cancelled == "cancelled":
            self.brain.deeds.taken_back(tag=receipt.title)
        return "I cancelled my print job." if cancelled == "cancelled" else "My job is no longer in the queue. I left the others alone."


def make_print_jobs(cfg, brain):
    c = cfg.raw.get("printing") or {}
    if not c.get("enabled", True):
        return None
    queue = WindowsQueue() if sys.platform == "win32" else MacQueue() if sys.platform == "darwin" else None
    return PrintJobs(brain, queue, c.get("home"), c.get("shared"))
