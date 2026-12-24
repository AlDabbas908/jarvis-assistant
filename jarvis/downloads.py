"""A local conversation about tidying Downloads, or another folder (file_moves.py). Only a live question can act on its own snapshot."""
from __future__ import annotations

import re
import threading
import uuid

from . import downloads_card as show
from . import downloads_moves as moves
from . import downloads_plan as dp
from .actions.pc import ActionError
from .actions.runner import plain
from .actions.yes_no import confirm_reply
from .deeds import KEEP
from .downloads_log import Journal, journal
from .mac import IS_MAC

_TIDY = re.compile(r"(?:(?:clean|tidy)(?: up)?|organi[sz]e|sort(?: out)?|straighten (?:up|out)) (?:my |the )?downloads?(?: folder)?(?: up)?")
_EDIT = re.compile(r"(?:(?:yes|yeah|okay|ok|no|but|actually|please|and) )*"
                   r"(only|just|leave|leave out|skip|except|without|not|don't move|do not move|keep) (?:the |my |all the )?(.+?)(?: alone| out| please)?")
_WHAT = {"doubles": "doubles", "duplicates": "doubles", "extra copies": "doubles", "big old files": "old", "large old files": "old",
         "zip files": "zip", "zips": "zip", "pdf files": "pdf", "pdfs": "pdf"}
for kind, aliases in dp.ALIASES.items():
    _WHAT.update({n.lower(): kind for n in (kind, *aliases) if n.lower() not in _WHAT})
_FOLLOW = "the files just moved in Downloads"
QUICK = .18


def wanted(text):
    return bool(_TIDY.fullmatch(plain(text).casefold()))


def change(text):
    t = re.sub(r"[,!.?]+", "", text.casefold().replace("’", "'")).strip()
    m = _EDIT.fullmatch(" ".join(t.split()))
    if m:
        what = _WHAT.get(m[2])
        if what is None:
            ext = m[2].removesuffix(" files")
            if ext in set().union(*dp.KINDS.values()):
                what = ext
        if what:
            return m[1] in ("only", "just"), what
    return None


def tidied(called: str) -> str:
    return "tidied your Downloads" if called == "Downloads" else f"tidied {called}"


class Downloads:
    wanted = staticmethod(wanted)

    @staticmethod
    def follow_up(pending):
        return pending.about == _FOLLOW

    def __init__(self, brain):
        self.brain, self.hands = brain, brain.actions
        self.ready = None  # the voice loop says the result later, once free
        self.busy = False
        self.called = "Downloads"  # what was tidied last, or is being
        self.bin = "Trash" if IS_MAC else "Recycle Bin"

    def _work(self, job, finish, progress, failure, *, undo=False):
        """For a small folder one reply suffices. A slow scan, move or undo gives the voice loop back."""
        if self.busy:
            raise ActionError(f"I'm still working on {self.called}.")
        self.busy = True
        group = self.brain.deeds.group
        complete, released = threading.Event(), threading.Event()
        result = None

        def answer(later=False):
            self.busy = False
            if result is None:
                if undo and not later:
                    raise ActionError(failure)
                return failure
            current = group == self.brain.deeds.group and (not self.hands.awaiting() or self.hands.pending.parked)
            return finish(result, current, later)

        def work():
            nonlocal result
            try:
                result = job()
            except Exception:
                pass  # OS errors may include a private name
            finally:
                complete.set()
            released.wait()
            if deferred:
                self.ready(lambda: answer(True))

        threading.Thread(target=work, name="Downloads", daemon=True).start()
        deferred = not complete.wait(QUICK if self.ready else None)
        released.set()
        if deferred:
            if undo:
                raise ActionError(progress)  # Deeds mustn't mark it undone until it really is
            return progress
        return answer()

    def _show(self, card):
        if self.brain.stage:
            self.brain.stage.put_up(**card)

    def start(self, where: str = "", called: str = "Downloads"):
        """where: another folder than Downloads, which is then called this."""
        if self.busy:
            return f"I'm still working on {self.called}."
        self.called = called
        self.hands.moved_on()
        if not self.brain.files:
            return "File access is switched off."
        self.brain.files.moved_on()
        return self._work((lambda: dp.plan(where, called)) if where else dp.plan, lambda p, current, _: self._review(p) if current else "",
                          f"I'm checking {called} for doubles. I'll show you the plan when I'm done.",
                          f"I couldn't look through {called}.")

    def _ask(self, question, run, *, edit=None, skip=None):
        hands = self.hands
        hands._ask(question, run, about=f"the plan for {edit.called}" if edit else _FOLLOW)

        def adjust(text):
            # The ordinary recognizer also accepts "send it" and "shut it down" for other kinds of question.
            said = plain(text).casefold()
            kind = confirm_reply(text)
            cut = change(text)
            if cut and edit:
                hands._drop_pending()
                return self._review(edit.narrow(*cut))
            if kind == "no":
                hands.deeds.carry_on(hands.pending.group)
                if skip and re.fullmatch(r"(?:no|nope|nah|no thanks|no thank you|leave (?:them|those)(?: alone)?)", said):
                    hands._drop_pending()
                    return skip()
                return None
            if kind == "yes" and not re.search(r"\b(?:send|ship|shut|close)\b", said) and all(c.isascii() or not c.isalpha() for c in text):
                return None
            if kind or cut or confirm_reply(text, asked=question) == "yes" or _EDIT.match(said):
                return "I haven't done that. " + question
            return None

        hands.pending.adjust = adjust
        if not edit:
            hands.pending.refused = lambda: "I've left them in their folders."
        return question

    def _review(self, plan):
        self._show(show.card(plan))
        said = show.summary(plan)
        if not plan.moves:
            return said
        return said + " " + self._ask(f"Move those files into folders {dp.within(plan.called)}?", lambda: self._move(plan), edit=plan)

    def _refresh(self):
        if self.brain.files:
            self.brain.files.index.invalidate()

    def _move(self, plan):
        deeds, ticket = self.brain.deeds, uuid.uuid4().hex
        at, group = deeds.now(), deeds.group
        log = Journal(journal(deeds), ticket)

        def finished(result, current, later):
            if result.done:
                deeds.did(tidied(plan.called), {"do": "downloads", "ticket": ticket, **({} if plan.called == "Downloads" else {"called": plan.called})}, tag=ticket, group=group)
                self._refresh()
            said = self._report(result, f"I moved {show.number(len(result.done), 'file')}.", "I couldn't move")
            if not current:
                return said
            done = set(result.done)
            pairs = {n: k for n, k in plan.extras().items() if n in done and k in done}
            old = [n for n in plan.old if n in done]
            return self._next(plan, log, pairs, old, said, result.left)

        return self._work(lambda: moves.arrange(plan, log, at.isoformat(), (at - KEEP).isoformat()), finished,
                          "I'm moving the files now.", "I couldn't safely record the moves, so I stopped.")

    @staticmethod
    def _report(result, said, verb):
        if result.left:
            said = (said if result.done else "") + f" {verb} {show.say_names(result.left)}."
        return (said + " " + result.trouble).strip()

    def _next(self, plan, log, pairs, old, said, left):
        self._show(show.outcome(said, left, plan, pairs, old))
        if pairs:
            keepers = list(dict.fromkeys(plan.moves[k].to for k in pairs.values()))
            question = f"Put {show.number(len(pairs), 'extra copy', 'extra copies')} in the {self.bin}?"
            skip = (lambda: self._next(plan, log, {}, old, "I've kept the copies.", left)) if old else None
            return f"{said} I'll keep {show.say_names(keepers)}. " + self._ask(
                question, lambda: self._recycle(plan, log, list(pairs), True, old), skip=skip)
        if old:
            question = f"Put {show.number(len(old), 'large old file')} in the {self.bin}?"
            names = show.say_names([plan.moves[n].to for n in old])
            return f"{said} {names} {'is' if len(old) == 1 else 'are'} at least a gigabyte and {dp.OLD} days old. " + self._ask(
                question, lambda: self._recycle(plan, log, old, False, []))
        return said

    def _recycle(self, plan, log, names, doubles, old):
        def finished(result, current, later):
            if result.done:
                self._refresh()
            said = self._report(result, f"I put {show.number(len(result.done), 'file')} in the {self.bin}.", "I couldn't recycle")
            return self._next(plan, log, {}, old, said, result.left) if current else said

        return self._work(lambda: moves.recycle(plan, log, names, doubles=doubles), finished,
                          "I'm checking those files again.", f"I couldn't use the {self.bin}, so I stopped.")

    def undo(self, how):
        deeds = self.brain.deeds
        log = Journal(journal(deeds), how["ticket"])
        called = how.get("called", "Downloads")
        self.called = called

        def finished(result, current, later):
            if result.done:
                self._refresh()
            said = self._report(result, f"I put {show.number(len(result.done), 'file')} back {dp.within(called)}.", "I couldn't put back")
            if current and result.left:
                self._show(show.outcome(said, result.left, called=called))
            if result.left:
                if not later:
                    raise ActionError(said)  # the rest can be tried again
            elif later:
                deeds.taken_back(how["ticket"])
                deeds._save()
            return said

        return self._work(lambda: moves.undo(log), finished, "I'm putting the files back.",
                          f"I couldn't safely undo the changes to {called}.", undo=True)
