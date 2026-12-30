"""Spoken jobs on one open or selected PDF. No paths or passwords in the action."""
from __future__ import annotations

import re
import time
import unicodedata
from pathlib import Path

from . import file_io
from .actions.pc import ActionError
from .actions.runner import Action, confirm_reply, plain
from .conversation import unkept
from .pdf_work import identity
from .reckon import number
from .reminders import _ONES, _TENS

_SOURCE = r"(?:this|that|the|my) (?:open |selected )?pdf|this|that|it"
_N = rf"(?:\d{{1,9}}|{'|'.join(_ONES)}|(?:{'|'.join(_TENS)})(?:[ -](?:{'|'.join(list(_ONES)[1:10])}))?)"
_PAGE = rf"(?:pages? (?P<n>{_N}|last)|(?:the )?(?P<end>first|last) page)"
_WHICH = rf"(?:{_PAGE}(?:(?: to | through | *[-–] *)(?:page )?(?P<to>{_N}|last))?|(?:the )?(?P<parity>odd|even)(?: numbered)? pages)"
_FROM = rf"(?: (?:of|from|in) (?:{_SOURCE}))?"
_SPLIT = re.compile(rf"split (?:{_SOURCE}) (?:up )?every (?P<step>{_N}) pages?")
_FIRST = re.compile(rf"(?:put|move) {_PAGE} (?:first|(?:at|to) the (?:front|start|beginning)){_FROM}")
_TURN = re.compile(rf"(?:turn|rotate) {_PAGE}(?: (?P<way>left|right|clockwise|anti-?clockwise|counter-?clockwise|upside down|180 degrees|90 degrees(?: clockwise)?))?{_FROM}")
_SELECT = re.compile(rf"(?:(?P<verb>give me|keep|extract|save|copy|leave out|leave|remove|omit|drop|take out|take) )?(?:just |only )?{_WHICH}(?P<out> out)?{_FROM}(?: only)?")
_LOCK = re.compile(rf"(?:(?:put|set|add) (?:a )?password (?:on|to)|password[ -]protect|lock) (?:{_SOURCE})")
_UNLOCK = re.compile(rf"(?:take (?:the |its )?password off|remove (?:the |its )?password(?: from)?|unlock)(?: (?:{_SOURCE}))?")
_COUNT = "I counted from the front of the PDF, starting at 1, regardless of printed numbers."


WITHHELD = "(PDF password left out)"
_PRIVATE = "opening the private PDF password box"
_INLINE = re.compile(r"\b(?:(?:un)?lock|(?:en|de)crypt|protect) (?:(?:this|that|my|the|a) )?(?:[\w'-]+ ){0,3}pdf\b.+|"
                     r"\b(?:locked|encrypted|protected) pdf\b.*\b(?:with|using)\b|"
                     r"\b(?:(?:un)?lock|(?:en|de)crypt|protect)\b.*\bpass ?word (?:is|to|as)\b|"
                     r"\b(?:put|set|add|take|remove|use|change) (?:a |the |its |my )?pass ?word\b.*\b(?:it|this|that|off)\b|"
                     r"\bpass ?word[ -]protect (?:it|this|that)\b", re.I)


# While that box is open, or was a moment ago.
_SAID_ALOUD = re.compile(r"\bpass ?word\b.*\b(?:is|to|as|it's)\b|\b(?:as|for) (?:the |its |my |a )?pass ?word\b|\b(?:(?:un)?lock|open|protect|encrypt) (?:it|this|that) (?:with|using)\b", re.I)
BOX_SECONDS = 300


def safe_request(brain, text: str) -> str:
    """Before transcription is printed, translated, logged or handed to another feature.
    The question only takes yes or no. A stray reply could itself be the password.
    """
    if not text:
        return text
    pending = getattr(getattr(brain, "actions", None), "pending", None)
    if getattr(pending, "about", "") == _PRIVATE and brain.actions.awaiting():
        if confirm_reply(text) not in ("yes", "no") and plain(text).lower() not in ("quit", "goodbye"):
            return WITHHELD
    if time.monotonic() < getattr(getattr(brain, "actions", None), "pdf_box_until", 0.0) and _SAID_ALOUD.search(text):
        return WITHHELD
    lower = text.lower()
    if "password" not in lower and "pass word" not in lower and "pdf" not in lower:
        return text
    if ("pdf" in lower and re.search(r"\bpass ?word\b", lower)) or _INLINE.search(text):
        if _change(plain(text).lower()) not in ("lock", "unlock"):
            return WITHHELD
    return text


def _n(word):
    return "last" if word == "last" else "1" if word == "first" else str(int(number(word)))


def _change(said: str) -> str:
    if _LOCK.fullmatch(said) and (not said.startswith("lock ") or "pdf" in said):
        return "lock"
    if _UNLOCK.fullmatch(said) and (not said.startswith("unlock") or "pdf" in said):
        return "unlock"
    if m := _SPLIT.fullmatch(said):
        return f"split {_n(m['step'])}"
    if m := _TURN.fullmatch(said):
        way = m["way"] or ""
        degrees = -90 if way == "left" or way.startswith(("anti", "counter")) else 180 if way in ("upside down", "180 degrees") else 90
        return f"turn {_n(m['n'] or m['end'])} {degrees}"
    if m := _FIRST.fullmatch(said):
        return f"first {_n(m['n'] or m['end'])}"
    if m := _SELECT.fullmatch(said):
        verb = m["verb"]
        if (m["out"] and verb not in ("take", "leave")) or (verb == "leave" and not m["out"]):
            return ""
        omit = verb in ("leave out", "leave", "remove", "omit", "drop")
        if m["parity"]:
            if verb in ("take", "take out"):
                return ""
            return ("even" if m["parity"] == "odd" else "odd") if omit else m["parity"]
        action = "omit" if omit else "take" if verb == "take out" or verb == "take" and m["out"] else "keep"
        pages = _n(m["n"] or m["end"])
        return f"{action} {pages}" + (f" {_n(m['to'])}" if m["to"] else "")
    return ""


# A stamp keeps every page. These are the positions to draw on, counted from the front.
_RANGE = re.compile(rf"({_N}|last)(?:(?: to | through | *[-–] *)(?:page )?({_N}|last))?")
_EVERY = r"(?:(?:each|every) page|all (?:the )?pages|the pages)"
_DATE = r"(?:\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}|\d{1,2} [a-z]+ \d{4}|[a-z]+ \d{1,2},? \d{4})"
_NAME = re.compile(r"[^\W\d_]+(?:[. '-][^\W\d_]+){0,7}\.?")


def _scope(where):
    where = where.lower().removesuffix(" only")
    where = re.sub(rf" (?:of|in|on) (?:{_SOURCE})(?=,? (?:from|starting|only)|$)", "", where)
    where = re.sub(rf"^(?:{_EVERY}|{_SOURCE})(?:,? |$)", "", where)
    where = re.sub(r"^(?:only |just )?(?:on |to |across )?(?:only |just )?", "", where)
    if not where or re.fullmatch(_EVERY, where):
        return "1-last"
    if m := re.fullmatch(rf"(?:starting (?:at |on |from )?|from )(?:page )?({_N})(?: on| onwards?| to (?:the )?end)?", where):
        return _n(m[1]) + "-last"
    if m := re.fullmatch(r"(?:the )?(odd|even)(?: numbered)? pages", where):
        return m[1]
    if m := re.fullmatch(r"(?:the )?(first|last) page", where):
        return _n(m[1])
    if not (m := re.fullmatch(r"(?:from )?pages? (.+)", where)):
        return ""
    groups = []
    for part in re.split(r" *, *(?:and )?| and ", m[1]):
        group = _RANGE.fullmatch(part.removeprefix("page "))
        if not group:
            return ""
        groups.append(_n(group[1]) + ("-" + _n(group[2]) if group[2] else ""))
    return ",".join(groups)


def _stamp_change(said):
    arabic = bool(re.search(r" in arabic$", said, re.I))
    said = re.sub(r" in arabic$", "", said, flags=re.I)
    if m := re.fullmatch(r"number ((?:the |all |these )?pages?\b.*)", said, re.I):
        what, where = "page numbers", m[1]
    elif m := re.fullmatch(r"(?:stamp|watermark|mark) (.+?) (?:with|as) (.+)", said, re.I):
        where, what = m.groups()
        if tail := re.search(r",? (?:from |starting |(?:only )?on ).+$", what, re.I):
            where, what = where + tail[0], what[:tail.start()]
    elif m := re.fullmatch(r"(?:put|add|stamp|place|insert) (.+?) (?:only |just )?(?:on |to |across |(?=from page |starting ))(.+)", said, re.I):
        what, where = m.groups()
    elif re.fullmatch(r"(?:add|put|insert) (?:arabic )?page numbers", said, re.I):
        what, where = said.split(" ", 1)[1], "every page"
    else:
        return ""
    which = _scope(where)
    if not which:
        return ""
    quoted = what.startswith(('"', "“")) and what.endswith(('"', "”"))
    if quoted:
        what = what[1:-1]
    label = what.lower()
    value = ""
    if label in ("draft", "a draft watermark", "مسودة", "arabic draft"):
        kind = "draft-ar" if arabic or label in ("مسودة", "arabic draft") else "draft"
    elif label in ("page numbers", "the page numbers", "arabic page numbers") or re.fullmatch(r"page \d+ of \d+", label):
        kind = "numbers-ar" if arabic or label.startswith("arabic") else "numbers"
    elif label in ("my name", "my full name"):
        kind = "name"
    elif label in ("the date", "a date", "today's date", "todays date", "today"):
        kind = "today-ar" if arabic else "today"
    elif re.fullmatch(_DATE, label):
        kind, value = "footer", " " + what
    elif _name(what) and (quoted or re.search("[ء-ي]", what) or " " in what and what.istitle()):
        kind, value = "footer", " " + what
    else:
        return ""
    return f"stamp {kind} {which}{value}"


def _name(text):
    letters = "".join(c for c in text if not unicodedata.combining(c))
    return (len(text) <= 100 and _NAME.fullmatch(letters) and not confirm_reply(text)
            and not re.search(r"\b(?:my|the|a|your|this|that|signature|password|note|send|delete|submit|buy|print|and|then)\b", text, re.I))


def understand(said: str) -> tuple[Action, bool] | None:
    lower = said.lower()
    if not any(word in lower for word in ("page", "password", "lock", "pdf")):
        return None
    change = _change(lower) or _stamp_change(said)
    said = lower
    if not change:
        return None
    target = "it" if re.search(r"\bit\b", said) or said in ("take the password off", "remove the password") else "this"
    return Action("file_job", target=target, text=f"pages {change}"), "pdf" in said


def source(jobs, target: str) -> Path:
    paths = jobs._these(target)
    if len(paths) != 1 or paths[0].suffix.lower() != ".pdf":
        raise ActionError("Select or open just one PDF first.")
    return paths[0].absolute()


def act(runner, action):
    """Bind the choice and any later confirmation to this file, even if the selection changes."""
    if not runner.file_jobs.pdf_pages or not runner._plain or not runner._alone or action.to or action.subject or action.target not in ("this", "it"):
        raise ActionError("Ask me directly for just the PDF change. Type any password only in the private box.")
    jobs = runner.file_jobs
    src = source(jobs, action.target)
    try:
        file_io.ready(src, wait=jobs.cloud_wait)
    except OSError as e:
        raise ActionError(file_io.message(e)) from e
    if not src.is_file() or src.is_symlink():
        raise ActionError("Select the PDF itself in its folder.")
    try:
        expected = identity(src)
    except OSError as e:
        raise ActionError("Select the PDF itself in its folder.") from e
    change = action.text.removeprefix("pages ")

    if change.startswith("stamp "):
        if not jobs.pdf_stamps:
            raise ActionError("Stamping PDFs is switched off in my settings.")
        _, kind, which, *_ = change.split()
        if kind == "name":
            name = str(runner.brain.cfg.raw.get("user_real_name") or "").strip()
            change = f"stamp footer {which} {name}".rstrip()
        elif kind in ("today", "today-ar"):
            today = jobs.now()
            date = f"{today.day} {today:%B %Y}" if kind == "today" else today.strftime("%d/%m/%Y").translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩"))
            change = f"stamp footer {which} {date}"

    def run(how, agreed=False):
        try:
            unchanged = identity(src) == expected
        except OSError:
            unchanged = False
        if not unchanged:
            raise ActionError("That PDF has changed since you asked. Select it and ask me again.")
        if how in ("lock", "unlock") and not runner.brain.at_unlocked_computer():
            raise ActionError("Open the computer and ask me there, so you can type the password privately.")
        if how in ("lock", "unlock"):
            runner.pdf_box_until = time.monotonic() + BOX_SECONDS
        done = jobs._run("pages", [src], src.parent, change=how, agreed=agreed, expected=expected)
        if done.get("need_name"):
            def ask():
                question = runner._ask("Which name should I put on this copy? Say “use” followed by your name.", ask, themselves=True)
                runner.bind_message()
                runner.pending.answer = answer
                return question

            def answer(text):
                match = re.fullmatch(r"use (.+)", plain(text), re.I)
                if match and _name(match[1]) and not runner.pending.parked:
                    return lambda: run(f"{how} {match[1]}")

            return ask()
        if done.get("confirm_signature"):
            question = runner._ask("That PDF is signed. The new copy will lose the signature. Shall I make it?", lambda: run(how, True), themselves=True)
            runner.bind_message()
            return question
        return _tell(jobs, src, how, done)

    if change.startswith("take "):
        pages = change.split()[1:]
        which = "the last page" if pages == ["last"] else f"page {pages[0]}" if len(pages) == 1 else f"pages {pages[0]} to {pages[1]}"

        def ask():
            question = runner._ask(f"Do you want just {which} in a new PDF, or a copy with {'it' if len(pages) == 1 else 'them'} left out? Say “keep” or “leave out”.", ask, themselves=True)
            runner.bind_message()
            runner.pending.answer = answer  # a plain yes runs ask again
            return question

        def answer(text):
            said = plain(text).lower()
            keep, omit = change.replace("take", "keep"), change.replace("take", "omit")
            item = rf"(?:it|them|that|those|that page|those pages|{which})"
            choice = _change(said)
            if choice == keep or re.fullmatch(rf"(?:keep|give me|extract|save|copy)(?: (?:only )?{item})?(?: only)?|the first one|first", said):
                return lambda: run(keep)
            if choice == omit or re.fullmatch(rf"leave(?: {item})? out|(?:remove|omit|drop)(?: {item})?|without {item}|the (?:rest|second one)|second", said):
                return lambda: run(omit)
            return None

        return "ask", ask()
    if change in ("lock", "unlock"):
        if not runner.brain.at_unlocked_computer():
            raise ActionError("Ask me on the unlocked computer, so you can type the password privately.")
        runner.pdf_box_until = time.monotonic() + BOX_SECONDS  # what is said meanwhile may be the password
        step = "protect a new copy with AES-256" if change == "lock" else "make a copy without a password"
        question = (f"I'll {step}. If it's signed, the copy will lose the signature. I can't recover a lost password. "
                    "Don't say the password. Shall I open the private box for you to type it?")
        asked_at = time.monotonic()

        def open_box():
            if runner.received_at is not None and runner.received_at < asked_at:
                raise ActionError("Ask me again on the unlocked computer to type the password privately.")
            return run(change, True)  # checks the unlocked computer again, including for a phone answer

        return "ask", runner._ask(question, open_box, about=_PRIVATE, themselves=True)
    said = run(change)
    return ("ask" if runner.awaiting() else "data"), said


def _tell(jobs, src, change, done):
    from .file_jobs import _Job, _and, _big

    copies = done["copies"]
    made = [src.with_name(c["name"]) for c in copies]
    pages, size = sum(c["pages"] for c in copies), sum(c["size"] for c in copies)
    count = len(copies)
    if count == 1:
        what = unkept(made[0].name)
    elif count <= 4:
        what = _and([f"{unkept(c['name'])} ({c['pages']} page{'s' * (c['pages'] != 1)}, {_big(c['size'])})" for c in copies])
    else:
        what = f"{count} PDFs, from {unkept(made[0].name)} to {unkept(made[-1].name)}"
    said = f"{done['did']}. I saved {what} beside the original, {pages} page{'s' * (pages != 1)}, {_big(size)} in all."
    if count != done["total"]:
        said = f"I could only save {count} of the {done['total']} parts. {done['trouble']} " + said
    if change not in ("lock", "unlock"):
        said += " " + _COUNT
    if done["signed"]:
        said += " Only the original keeps its signature."
    return jobs._made(made, f"made {count} PDF cop{'y' if count == 1 else 'ies'}", _Job(f"pages {change}"), said)
