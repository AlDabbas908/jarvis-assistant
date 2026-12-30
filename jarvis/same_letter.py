"""One local Word letter per row. Nothing from either file goes in a question or an action trace."""
from __future__ import annotations

import re
import threading
import time
from pathlib import Path

from .request_words import after_preface
from . import quick_ask
from .actions.pc import ActionError
from .actions.runner import confirm_reply, plain, says_send
from .conversation import shown, unkept
from .given_files import shared_file
from .personality import normalize

KEY = "same_letter"
_HERE = "Ask me at this computer with the display on, unlocked and private."
_SELECT = "Select one saved Word letter (.docx) and one Excel (.xlsx) or CSV list together, then ask me again."
_LETTER = r"(?:this|the|my|that) (?:word )?(?:letter|template|letter template|document)"
_LIST = r"(?:(?:this|the|my|that|an?) )?(?:(?:excel|csv) )?(?:list|sheet|spreadsheet|file|table|workbook)"
_EACH = r"(?:everyone|everybody|(?:each|every) (?:person|name|row|recipient))"
_REQUEST = re.compile(
    rf"(?:(?:make|create|prepare|fill in|fill out|fill) (?:a copy of )?{_LETTER} for {_EACH} (?:in|on|from) {_LIST}"
    rf"|(?:do |run |start )?(?:a )?ma(?:il|le) merge(?: (?:(?:with )?these(?: two)?(?: files)?|{_LETTER}(?: (?:with|using|from) {_LIST})?))?"
    rf"|(?:make|create) (?:a |one )?letter for {_EACH} (?:in|on|from) {_LIST})"
    r"(?P<pdf> (?:as |in |and |with |and as |and make |and save (?:them )?as )?(?:word and )?(?:a )?pdfs?(?: copies| files)?(?: too| as well| also)?)?")


def request(text):
    if not re.search(r"\b(?:letter|template|document|merge)\b", text, re.I) or shown(text) != text:
        return None
    if m := _REQUEST.fullmatch(normalize(plain(after_preface(text)))):
        return bool(m["pdf"])


def _choice(text, headings):
    """An exact heading or its position. Never pick one of two columns with the same heading."""
    from .letter_list import _key
    from .file_jobs import _NUMBERS

    t = re.sub(r"^(?:use )?(?:the )?(?:column |number )?", "", text.strip().casefold())
    if t in ("skip", "leave blank", "leave it blank", "none"):
        return -1
    order = "first second third fourth fifth sixth seventh eighth ninth tenth".split()
    word = t.removesuffix(" one")
    n = order.index(word) + 1 if word in order else _NUMBERS.get(t)
    if re.fullmatch(r"\d{1,3}", t):
        n = int(t)
    if n is not None:
        return n - 1 if 1 <= n <= len(headings) else None
    hits = [i for i, h in enumerate(headings) if h and _key(h) == _key(t)]
    return hits[0] if len(hits) == 1 else None


class SameLetter:
    def __init__(self, brain):
        self.brain, self.ready, self.busy = brain, None, False
        self.enabled = (brain.cfg.raw.get(KEY) or {}).get("enabled", True)

    def _here(self):
        b = self.brain
        return b.stage and b.at_unlocked_computer() and not (shared_file.get() or b.screenshots.covered())

    def forget(self):
        b = self.brain
        if b.stage:
            b.stage.forget_card(KEY)
        if b.actions and getattr(b.actions.pending, "about", "") == KEY:
            b.actions.moved_on()
        if b.actions and b.actions.late and b.actions.late[0].about == KEY:
            b.actions.late = None

    def handle(self, text):
        b, pdf = self.brain, request(text)
        if pdf is None or b.pipelines and (b.pipelines.match(text) or b.pipelines.teaching(text)):
            return None
        if not self.enabled or not b.file_jobs or not b.actions:
            return "Making letters or working with files is switched off."
        if not self._here():
            return _HERE
        if self.busy:
            return "I'm still making the letters."
        b.actions.moved_on()
        if b.files:
            b.files.moved_on()
        b.actions.trace, b.actions.heard = [], text
        self.forget()
        try:
            from .letter_list import Batch

            kind, paths = b.file_jobs.in_front.look(sending=True)
            if kind != "files" or len(paths) != 2:
                return _SELECT
            letter, table = sorted(map(Path, paths), key=lambda p: p.suffix.lower() != ".docx")
            if letter.suffix.lower() != ".docx" or table.suffix.lower() not in (".xlsx", ".csv"):
                return _SELECT
            if any(b.file_jobs.unsaved(str(p)) for p in (letter, table)):
                return "Save both files first so the copies match what you see."
            batch = Batch(letter, table, pdf)
            return self._choose(batch) if batch.unsure else self._preview(batch)
        except ActionError as e:
            return str(e)
        except Exception:
            return "I couldn't read the letter or list. Check that both are saved locally and unlocked."

    def _show(self, title, text):
        self.brain.stage.put_up(title, unkept(quick_ask.label(text)), kind="sources", key=KEY, private=True)

    def _ask(self, question, run=None, choose=None):
        def check(text):
            if not self._here():
                return _HERE
            if hands.received_at is not None and hands.received_at < asked_at:
                return question
            if says_send(text):
                return "I only make local copies. " + question
            if choose and confirm_reply(text) == "yes":
                return question  # a yes can never stand in for a column number

        hands = self.brain.actions
        said = hands._ask(question, run, about=KEY, themselves=True)
        asked_at = time.monotonic()
        p = hands.pending
        p.adjust, p.answer, p.needs = check, choose, choose is not None
        p.refused = lambda: self.brain.stage.forget_card(KEY)
        return said

    def _choose(self, batch):
        if not self._here():
            return _HERE
        fields = list(batch.unsure.values())
        labels = [f"{n}. {name}" for n, name in enumerate(batch.head, 1)]
        self._show("Match the blanks", "Blanks in order\n" + "\n".join(group[0] for group in fields)
                   + "\n\nColumns\n" + "\n".join(labels))

        def choose(text):
            if confirm_reply(text) in ("yes", "no"):
                return None
            t = plain(text).casefold()
            answers = [t] if len(fields) == 1 else re.split(r"\s*(?:,|\band\b|\bthen\b)\s*", t)
            if t in ("skip", "skip all"):
                answers = ["skip"] * len(fields)
            indexes = [_choice(a, batch.head) for a in answers]
            if len(indexes) != len(fields) or None in indexes:
                return None

            def review():
                for group, i in zip(fields, indexes):
                    if i >= 0:
                        batch.columns.update(dict.fromkeys(group, i))
                return self._preview(batch)
            return review

        question = ("Which column fills the blank? Say its number or “skip”." if len(fields) == 1 else
                    "Which columns fill these blanks? Say the numbers in order, separated by “then”, or “skip”.")
        return self._ask(question, choose=choose)

    def _preview(self, batch):
        if not self._here():
            return _HERE
        issues, n = batch.issues(), len(batch.rows)
        if not batch.columns:
            self._show("No matching columns", "\n".join(issues))
            return "None of the blanks have a column. I've listed them. Check the headings and try again."
        text = batch.preview()
        if issues:
            text += "\n\nCheck before saving\n" + "\n".join(issues)
        self._show(f"First letter · 1 of {n}", text)
        kind = "Word and PDF" if batch.pdf else "Word"
        check = " Check the list below the letter for missing values or repeated rows." if issues else ""
        copies = f"all {n} letters" if n > 1 else "the letter"
        return self._ask(f"Here's the first of {n}.{check} Shall I save {copies} as {kind} beside the original?", lambda: self._save(batch))

    def _save(self, batch):
        if not self._here():
            return _HERE
        if any(self.brain.file_jobs.unsaved(str(p)) for p in batch.stamps):
            return "There are unsaved changes. Save both files and ask again."
        self.busy = True

        group = self.brain.deeds.group

        def save():
            try:
                folder, made, pdfs = batch.save()
                if batch.outputs:
                    from .deeds_kept import made_how
                    how = made_how(self.brain, batch.outputs, made=[str(folder)])
                    self.brain.deeds.did("saved copies of a letter", how, group=group,
                                         alone=self.brain.deeds.group != group, kept=False)
                said = f"Saved {made} of {len(batch.rows)} Word copies in " + unkept(folder.name) + " beside the letter."
                if made != len(batch.rows):
                    said += " I stopped before finishing. Check the folder and free space."
                if batch.pdf:
                    said += f" I made {pdfs} PDFs." if pdfs == made else f" PDF export stopped after {pdfs}. Check Word or Pages."
                return said
            except ActionError as e:
                return str(e)
            except Exception:
                return "I couldn't save the letters. Check both files and the folder, then ask again."
            finally:
                self.busy = False

        if not self.ready:
            return save()

        def work():
            result = save()
            self.ready(lambda: result if self._here() else "")

        threading.Thread(target=work, name="Make letters", daemon=True).start()
        return "I'm saving the letters beside the original."
