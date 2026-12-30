"""What Jarvis really did, and taking it back: "undo that", "undo the reminder", "what did you do today?"

A deed is written down only once it has happened, never when it was planned or asked for. There are two ways in:
- did(): the part that did it says so, with how to take it back, or why that can't be done.
- request(): what is kept on this PC (reminders, trips, notes, ...) is looked at before and after each request, so a
  change is noticed whichever way it was made. See deeds_kept.py.

Taking something back first checks that it is still the way he left it. If the user has changed it since, it is left alone.
Kept in workspace/.jarvis_deeds.json for two weeks: what was done, never the text of a message or an email.
"""
from __future__ import annotations

import json
import re
import threading
import uuid
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from .actions.pc import ActionError
from .deeds_kept import HOW, KEPT, files_how, flipped
from .personality import normalize

KEEP = timedelta(days=14)
MOST = 600                       # deeds kept
AT_ONCE = timedelta(minutes=15)  # after this, "undo that" asks first
A_MOMENT = timedelta(seconds=60)  # how long "undo", by itself, means what he just did and not Ctrl+Z
NAMED_WITHIN = timedelta(days=2)  # how far back "undo the reminder" looks
DAY_STARTS = 4                   # at 1 AM, "today" is still the day before

_LEAD = r"^(?:(?:no|oh|never ?mind|wait|sorry|actually|hang on|hold on|um|uh|well|ok|okay|yes|yeah|please|jarvis|can you|could you|just|now|then|and) )+"
_TAIL = r"(?: (?:please|sir|jarvis|for me|now|again|will you|would you|thanks|thank you|actually))+$"
_IT = r"(?:that|it|this|them|those|that one|this one)"
_DONE = r"(?:what you(?:'ve| have)? (?:just )?(?:did|done)|(?:the |your )?last (?:thing|change|action|step|one|request|command)(?: you (?:just )?(?:did|made))?|whatever you (?:just )?did|(?:all|everything) you just did)"
_LAST = re.compile(rf"(?:undo|un[- ]?do|reverse|revert)(?: (?:all (?:of )?|both of )?(?:{_IT}|{_DONE}|all|everything|both))?|take (?:{_IT}|{_DONE}) back|take back (?:{_IT}|{_DONE})|"
                   rf"(?:put|change|set) {_IT} back(?: (?:how|the way|like|as|to how|to the way|to what) it was(?: before)?)?|go back to (?:how|what|the way) it was(?: before)?")
_NUMBERS = {"two": 2, "couple of": 2, "three": 3, "few": 3, "four": 4, "five": 5}
_SEVERAL = re.compile(rf"(?:undo|reverse|take back) (?:(?:the |your )?last (?P<n>[2-9]|{'|'.join(_NUMBERS)}) (?:things|changes|actions|steps|ones|requests|commands)(?: you (?:just )?(?:did|made))?|"
                      r"(?:everything|all|all the things|all of the things|whatever)(?: that)? you(?:'ve| have)? (?:did|done|changed)(?: for me)? (?P<when>today|tonight|this morning|this afternoon|this evening))")
_BEFORE = re.compile(rf"(?:undo |reverse |take back )?(?:and )?(?:the|that) (?:one|thing|change) before(?: (?:that|it|this))?(?: too| as well)?|undo (?:the )?(?:previous|earlier) (?:one|thing|change)(?: too| as well)?")
_REDO = re.compile(rf"(?:redo|re-?do) {_IT}|undo the undo|(?:put|bring) {_IT} back(?: again)?|(?:no )?(?:i (?:want|need) (?:to keep )?{_IT}(?: back)?(?: after all)?|keep {_IT}(?: after all)?|do {_IT} after all|leave {_IT} (?:in|as it was|there))")
_NAMED = re.compile(r"(?:undo|reverse|revert) (?P<a>.+)|take back (?P<b>.+)|take (?P<c>.+) back")
_SMALL_WORDS = set("the my your that this a an you just made did set put added changed about for to of on in at one last thing from it with and me i sent".split())

_ABOUT = re.compile(r"(?<=email)((?: (?:to|from) .+?)?) about .+?(?=, which|, though|$)")  # what an email was about: not a model's business once it is dealt with

_DAYS = "monday|tuesday|wednesday|thursday|friday|saturday|sunday"
_WHEN = rf"(?P<when>today|yesterday|this morning|this afternoon|this evening|tonight|last night|so far(?: today)?|today so far|just now|lately|recently|this week|(?:on )?(?:last )?(?:{_DAYS})|while i (?:was|am|'m) .+|since .+)"
_LIST = re.compile(
    rf"(?:what|which things) (?:did|have) you (?:actually |really |all )?(?:do|done|been doing|change|changed|get done|got done)(?: for me| on (?:my|the|this) (?:pc|computer)| to my (?:pc|computer))*(?: {_WHEN})?(?: for me)?|"
    rf"(?:show me|tell me|list|read me|give me)(?: a list of)? (?:what|everything|all) (?:that )?you(?:'ve| have)? (?:did|done|changed)(?: for me)?(?: {_WHEN.replace('?P<when>', '?P<when2>')})?|"
    rf"(?:did|have) you (?:do|done|change|changed) anything(?: for me)?(?: {_WHEN.replace('?P<when>', '?P<when3>')})?")
_JUST = re.compile(r"what (?:did|have) you just (?:do|done|change|changed)|what (?:was|is) the last thing you (?:did|changed)|what have you just done|what (?:can|could) (?:you|i) undo")


@dataclass
class Deed:
    at: str                  # when, as datetime.isoformat() has it
    did: str                 # finishes "I ...": "added Dentist to your calendar, Friday at 4 PM"
    group: str               # the request it was part of
    how: dict | None = None  # how to take it back: {"do": one of HOW, ...}
    back: str = ""           # what to say once it has been
    why: str = ""            # or why it can't be
    small: bool = False      # nothing was changed: an app opened, a song played
    alone: bool = False      # done in the background, not in answer to a request
    tag: str = ""            # a later deed can take this one's place ("wrote an email" becomes "sent an email")
    undone: bool = False
    unasked: bool = False    # done without the question he would have asked, as the user had told him not to (always_allow.py)
    kept: bool = True        # False: `how` holds something not to be written down, so it lasts until he is closed

    @property
    def when(self) -> datetime:
        return datetime.fromisoformat(self.at)


@dataclass
class _Request:
    depth: int = 0
    before: dict = field(default_factory=dict)


class Deeds:
    def __init__(self, brain, path: Path | None = None, user: str = "sir", now=datetime.now):
        self.brain, self.path, self.user, self.now = brain, path, user, now
        self.items: list[Deed] = []
        self.group = ""           # the request being dealt with
        self.card: dict | None = None
        self._turn, self._turns = 0, {}         # which request of this run each group was
        self._in = threading.local()
        self._lock = threading.RLock()
        self.unasked = 0          # the thread where what is being done now, he was not to ask about
        self._busy = False        # taking something back, which isn't itself a deed
        self._last_undone: tuple[list[Deed], datetime] | None = None
        self._question = ""       # his own "Shall I undo it?"
        self._told: set[str] = set()
        self._load()

    # ---------- kept on this PC ----------
    def _load(self):
        try:
            rows = json.loads(self.path.read_text(encoding="utf-8")) if self.path and self.path.exists() else []
            self.items = [d for d in (Deed(**{k: v for k, v in r.items() if k in Deed.__dataclass_fields__}) for r in rows) if d.when and d.did]
        except (OSError, ValueError, TypeError, AttributeError) as e:
            print(f"(the list of what I did couldn't be read: {e})")
            self.items = []
        if self.path:
            from .downloads import tidied
            from .downloads_log import journal, outstanding

            # The power may have gone out after a rename but before this list was saved.
            known = {d.tag for d in self.items}
            recovered = outstanding(journal(self), (self.now() - KEEP).isoformat())
            for ticket, at, called in recovered:
                if ticket not in known:
                    self.items.append(Deed(at, tidied(called), ticket, {"do": "downloads", "ticket": ticket, "called": called}, tag=ticket))
            if any(ticket not in known for ticket, *_ in recovered):
                self.items.sort(key=lambda d: d.at)

    def _save(self):
        with self._lock:
            since = (self.now() - KEEP).isoformat()
            self.items = [d for d in self.items if d.at > since][-MOST:]
            if not self.path:
                return
            rows = []
            for d in self.items:
                r = {k: v for k, v in asdict(d).items() if v not in ("", None, False)}
                if not d.kept and "how" in r:
                    del r["how"]
                    r["why"] = "I've been restarted since, and I don't keep what I'd need for that one"
                rows.append(r)
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                new = self.path.with_name(self.path.name + ".new")
                new.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
                new.replace(self.path)
            except (OSError, TypeError, ValueError) as e:
                print(f"(the list of what I did couldn't be saved: {e})")

    # ---------- writing them down ----------
    def did(self, what: str, how: dict | None = None, *, back: str = "", why: str = "", small: bool = False, alone: bool = False,
            tag: str = "", kept: bool = True, group: str = "", unasked: bool = False):
        """Something has been done. what: finishes "I ...". Never raises: a job that worked mustn't fail over this."""
        if self._busy or not what:
            return
        try:
            with self._lock:
                if getattr(self._in, "job", ""):
                    group, alone = self._in.job, True
                if tag:
                    self.supersede(tag)
                group = group or (uuid.uuid4().hex[:8] if alone or not self.group else self.group)
                self.items.append(Deed(self.now().isoformat(), re.sub(r"\s+", " ", what).strip(), group, how, back, why, small, alone, tag, kept=kept, unasked=unasked or self.unasked == threading.get_ident()))
                if alone or not getattr(self._in, "it", None):
                    self._save()
                return group
        except Exception as e:
            print(f"(couldn't write down what I did: {e.__class__.__name__}: {e})")

    def supersede(self, tag: str):
        """The deed this one takes the place of: a draft that has been written again, or sent."""
        with self._lock:
            self.items = [d for d in self.items if d.tag != tag or d.undone]

    def let_go(self, tag: str, why: str):
        """The deed with this tag stays done, but can't be taken back any more."""
        with self._lock:
            for d in self.items:
                if d.tag == tag and not d.undone:
                    d.how, d.why, d.tag = None, why, ""

    def taken_back(self, tag: str = "", do: str = ""):
        """The user has had it taken back some other way ("put my windows back")."""
        if self._busy:
            return
        with self._lock:
            for d in self.items:
                if d.how and (tag and d.tag == tag or do and d.how["do"] == do):
                    d.undone = True

    @contextmanager
    def request(self, new: bool = False):
        """While this lasts, one request is dealt with. new: it starts here, rather than carrying on from instant()."""
        it = getattr(self._in, "it", None)
        if it:  # a request within a request, as in a quiz
            yield
            return
        self._in.it = it = _Request()
        if new:
            self._turn += 1
            self.group = uuid.uuid4().hex[:8]
            self._turns[self.group] = self._turn
        it.before, count, was = self._look(), len(self.items), [d.undone for d in self.items]
        try:
            yield
        finally:
            self._in.it = None
            self._compare(it.before)
            if len(self.items) != count or [d.undone for d in self.items] != was:
                self._save()

    @property
    def turn(self) -> int:
        """Counts what is asked of him."""
        return self._turn

    def finished(self, what: str, files: list, group: str = ""):
        """A job in the background is done. A direct export can still belong to the request just made."""
        return self.did(what, files_how(self.brain, files) if files else None, back="That file is out of the way.", alone=not group or self.group != group, group=group,
                 why="what it made may have been worked on since, so I leave that to you")

    @contextmanager
    def job(self, group: str, tool: str):
        """A worker can write its own deed while the user is doing something else."""
        name = {"reminder": "reminders", "my_note": "my_note"}.get(tool)
        kind = next((k for k in KEPT if k.name == name), None)
        self._in.job = group
        try:
            try:
                before = kind.read(self.brain) if kind else None
            except Exception as e:
                self._say_once(name, e)
                before = None
            yield
            if before is not None:
                try:
                    after = kind.read(self.brain)
                    if after is not None and len(after) == len(before) + 1 and before.items() <= after.items():
                        for what, how, back in kind.told(before, after, self.now()):
                            self.did(what, {"do": name, **how} if how else None, back=back, kept=kind.kept)
                except Exception as e:
                    self._say_once(name, e)
        finally:
            self._in.job = ""

    def reversible(self, group: str):
        with self._lock:
            return [d for d in self.items if group and d.group == group and d.how and not d.undone and not self._over(d)]

    def ask_undo(self, group: str):
        able = self.reversible(group)
        return self._ask(able, "I") if able else "There's nothing left I can undo for that job."

    def carry_on(self, group: str):
        """The user has said yes to a question asked in an earlier request, so it is all one."""
        if group and any(d.group == group for d in self.items):
            self._turns[group] = self._turn
            self.group = group

    def _look(self) -> dict:
        seen = {}
        for kind in KEPT:
            try:
                now = kind.read(self.brain)
                if now is not None:
                    seen[kind.name] = now
            except Exception as e:
                self._say_once(kind.name, e)
        return seen

    def _compare(self, before: dict):
        if self._busy:
            return
        after = self._look()
        mine = {d.how["do"] for d in self.items if d.group == self.group and d.how}
        for kind in KEPT:
            if kind.name not in before or kind.name not in after or before[kind.name] == after[kind.name] or mine & kind.unless:
                continue
            try:
                for what, how, back in kind.told(before[kind.name], after[kind.name], self.now()):
                    if how and any(d.alone and not d.undone and d.how == {"do": kind.name, **how} for d in self.items):
                        continue  # a job in the background did that meanwhile, and has said so
                    self.did(what, {"do": kind.name, **how} if how else None, back=back, kept=kind.kept, why="" if how else "that part I can't put back")
            except Exception as e:
                self._say_once(kind.name, e)

    def _say_once(self, name: str, e: Exception):
        if name not in self._told:
            self._told.add(name)
            print(f"(couldn't follow changes to {name}: {e.__class__.__name__}: {e})")

    def forget(self, concerns):
        """The user wants something forgotten: that goes for this list too."""
        with self._lock:
            told = lambda d: [d.did, *({*d.how["was"]} ^ {*d.how["now"]} if d.how and d.how["do"] == "note" else ())]
            self.items = [d for d in self.items if not any(concerns(t) for t in told(d))]
            self._save()

    # ---------- what was asked ----------
    def handle(self, text: str) -> str | None:
        """What to say if `text` asks for something to be taken back, or for what he did. Else None."""
        self.card = None
        t = re.sub(_TAIL, "", re.sub(_LEAD, "", normalize(text.replace("’", "'"))))
        if not t or len(t.split()) > 16:
            return None
        if _JUST.fullmatch(t):
            self._turn -= 1  # asking about it isn't something else in between: "undo that" still means the same
            return self._just()
        m = _LIST.fullmatch(t)
        if m:
            when = next((v for v in m.groupdict().values() if v), "")
            if when.startswith(("while", "since")):
                return None  # he doesn't know when that was; a model has the list too (see about)
            self._turn -= 1
            return self.tell(when)
        hands = self.brain.actions
        if _LAST.fullmatch(t) and self._question and hands and hands.awaiting() and hands.pending.question == self._question:
            return None  # "undo it" to "Shall I undo it?" is a yes (see _ask)
        return self._undo_asked(t)

    def _undo_asked(self, t: str) -> str | None:
        redo = self._last_undone and self.now() - self._last_undone[1] < AT_ONCE and self._is_next(self._last_undone[0])
        if redo and _REDO.fullmatch(t):
            return self._redo()
        if match := re.fullmatch(r"put that (sentence|paragraph) back", t):
            # This must never undo a different deed, even one in the same request.
            group = next(iter(self._groups()), [])
            if len(group) == 1 and (how := group[0].how) and how["do"] == "word_edit" and how.get("unit") == match[1]:
                return self.undo_last()
            return f"My last change wasn't to a {match[1]} in Word."
        if _LAST.fullmatch(t):
            versions = getattr(self.brain, "versions", None)
            if versions and versions.busy:
                return "I'm still checking a file version. You can undo it when I'm done."
            tidy = getattr(self.brain, "downloads", None)
            if tidy and tidy.busy:
                return f"I'm still working on {tidy.called}. You can undo it when I'm done."
            inbox = getattr(self.brain, "inbox", None)
            if inbox and inbox.busy:
                return inbox.stop()
            if t in ("undo", "reverse", "revert") and not self._just_did():
                return None  # Ctrl+Z, in whatever is in front
            hands = self.brain.actions
            if hands and hands.awaiting() and not hands.pending.parked and not hands._ours(hands.pending):  # an email is written already
                if tidy and tidy.follow_up(hands.pending):
                    hands.moved_on()  # the moves have happened, only the bin question is outstanding
                else:
                    return self.brain.cancel_pending()  # it hasn't happened yet
            return self.undo_last()
        several = _SEVERAL.fullmatch(t)
        if several:
            return self.undo_several(several["n"], several["when"])
        if redo and _BEFORE.fullmatch(t):
            return self.undo_last(sure=True)
        m = _NAMED.fullmatch(t)
        return self.undo_named(next(g for g in m.groups() if g)) if m else None

    def _is_next(self, undone: list[Deed]) -> bool:
        """Whether nothing has been done since that was taken back."""
        return not any(d.when > self._last_undone[1] for d in self.items if d not in undone)

    # ---------- taking back ----------
    def _groups(self, alone: bool = False) -> list[list[Deed]]:
        """What can still be taken back or explained, request by request, the latest first."""
        groups: dict[str, list[Deed]] = {}
        for d in reversed(self.items):
            if not d.undone and (alone or not d.alone):
                groups.setdefault(d.group, []).insert(0, d)
        return list(groups.values())

    def _just_did(self) -> bool:
        g = next(iter(self._groups()), None)
        return bool(g) and any(d.how for d in g) and self.now() - g[-1].when < A_MOMENT and self._fresh(g)

    def _fresh(self, group: list[Deed]) -> bool:
        """Whether that was the last thing asked for, so "that" can only mean it."""
        return self._turns.get(group[-1].group, -9) >= self._turn - 1 and self.now() - group[-1].when < AT_ONCE

    def undo_last(self, sure: bool = False) -> str:
        groups = self._groups()
        if not groups or self.now() - groups[0][-1].when > KEEP:
            background = self._groups(alone=True)
            if not background:
                return f"I haven't done anything I could take back, {self.user}."
            groups = background
        g = groups[0]
        if not any(d.how for d in g):
            real = [d for d in g if not d.small]
            if real:
                return self._cannot(real[-1])
            before = next((x for x in groups[1:] if any(d.how for d in x) and self.now() - x[-1].when < NAMED_WITHIN), None)
            nothing = f"All I did was {_infinitive(g[-1].did)}, {self.user}, so there's nothing to take back."
            return f"{nothing} {self._ask(before, 'Before that, I')}" if before else nothing
        if not self._fresh(g) or sure and len(g) > 1:
            return self._ask(g, "The last thing I did was" if not sure else "Before that, I")
        return self.undo(g)

    def undo_several(self, n: str | None, when: str | None) -> str:
        """ "The last two things", "everything you did today": says which before it touches any of them."""
        groups = [g for g in self._groups() if any(d.how or not d.small for d in g) and self.now() - g[-1].when < NAMED_WITHIN]
        if n:
            groups = groups[:_NUMBERS.get(n) or int(n)]
        else:
            during, _ = self._during(when)
            groups = [g for g in groups if g[-1] in during]
        able = [d for g in reversed(groups) for d in g if d.how and not self._over(d)]
        if len(able) < 2:
            return self._ask(able, "All I can take back is that I") if able else f"There's nothing there I can take back, {self.user}."
        self.card = {"title": "What I'd undo", "text": "\n".join(f"- {clock(d.when)}: {d.did[:1].upper()}{d.did[1:]}" for d in reversed(able))}
        return self._ask(able, "I", most=4)

    def _over(self, d: Deed) -> bool:
        """A reminder or timer that has gone off by now."""
        return d.how["do"] == "reminders" and bool(d.how["off"]) and all(datetime.fromisoformat(r["due"]) <= self.now() for r in d.how["off"])

    def undo_named(self, what: str, anyway: bool = False) -> str | None:
        """ "The reminder", "the dentist appointment". None if nothing he did lately is called that. anyway: say so instead."""
        words = [w for w in re.findall(r"[a-z0-9]+", what.lower()) if w not in _SMALL_WORDS]
        lately = [g for g in self._groups(alone=True) if self.now() - g[-1].when < NAMED_WITHIN] if words else []
        for loosely in (False, True):  # "the timer" is the timer, though an alarm set since is the same kind of thing
            for g in lately:
                found = [d for d in g if all(_mentions(d, w, loosely) for w in words)]
                if found:
                    if not any(d.how for d in found):
                        return self._cannot(found[-1])
                    return self.undo(found) if self.now() - g[-1].when < AT_ONCE else self._ask(found, "I")
        return f"I can't see that among the things I've done, {self.user}." if anyway else None

    def _cannot(self, d: Deed) -> str:
        return f"That one I can't take back, {self.user}. I {d.did}{self._ago(d)}, and {d.why or 'there is no way to reverse it'}."

    def _ask(self, group: list[Deed], lead: str, most: int = 99) -> str:
        """Ask before taking back something that isn't plainly what was meant."""
        able = [d for d in group if d.how]
        does = _and([_infinitive(d.did) for d in able]) if lead.endswith("was") else _and([d.did for d in able[-most:]] + ([f"did {len(able) - most} more before that"] if len(able) > most else []))
        ago = self._ago(able[-1]) if len({d.group for d in able}) == 1 else ""
        question = f"{lead} {does}{ago}. Shall I undo {'it' if len(able) == 1 else 'that'}?"
        hands = self.brain.actions
        self._question = hands._ask(question, lambda: self.undo(able, confirmed=True))
        hands.pending.answer = lambda said: (lambda: self.undo(able, confirmed=True)) if _LAST.fullmatch(re.sub(_TAIL, "", re.sub(_LEAD, "", normalize(said)))) else None
        return question

    def undo(self, group: list[Deed], confirmed=False) -> str:
        """Take back these, the last first. Says what was, and what couldn't be."""
        if not confirmed and any(d.how and (d.how.get("do") == "pdf_marks" or d.how.get("cleanup")) for d in group):
            return self._ask(group, "I")
        done, said, trouble, ask, own = [], [], [], None, False
        for d in reversed(group):
            if d.undone:
                continue
            if not d.how:
                if not d.small:
                    trouble.append(f"I can't take back that I {d.did}: {d.why or 'there is no way to reverse it'}.")
                continue
            if d.how["do"] == "signed_copy":
                # A signed copy must never be moved into the model's workspace.
                return self.brain.sign_it.undo(d)
            if d.how["do"] == "screen":
                ask = d
                continue
            self._busy = True
            try:
                told = HOW[d.how["do"]](self.brain, d.how)
                own, told = own or bool(told), told or d.back  # own: it says itself that it is back
            except ActionError as e:
                trouble.append(str(e))
                continue
            except Exception as e:
                print(f"(undo: {e.__class__.__name__}: {e})")
                trouble.append(f"I tried to take back that I {d.did}, but it didn't work.")
                continue
            finally:
                self._busy = False
            d.undone = True
            done.append(d)
            said.append(told)
        if done:
            self._last_undone = (done, self.now())
        elif trouble:
            self._turns[group[-1].group] = self._turn  # "click back into Word first, then say it again": that is still what "that" means
        self._settled()
        words = " ".join(x for x in ([f"Undone, {self.user}."] if done and not own else []) + list(dict.fromkeys(filter(None, said + trouble))))
        if ask:
            words = f"{words} {self._by_mouse(ask)}".strip()
        return words or f"That's been taken back already, {self.user}."

    def _settled(self):
        """What taking something back has changed isn't something new that he did."""
        it = getattr(self._in, "it", None)
        if it:
            it.before = self._look()
        self._save()

    def _by_mouse(self, d: Deed) -> str:
        """Only the app itself can take this back, so he would do it with the mouse, once that is agreed to."""
        hands = self.brain.actions
        if getattr(hands, "screen", None) is None:
            return f"I can't take back that I {d.did}, {self.user}. {d.why}"

        def go():
            self._busy = True
            try:
                said = hands._use_screen(d.how["goal"])[1]
            finally:
                self._busy = False
            if not hands.awaiting():
                d.undone = True
                self._save()
            return said
        self._question = hands._ask(f"{d.how['ask']} Shall I?", go)
        return self._question

    def _redo(self) -> str:
        done, _ = self._last_undone
        able = [d for d in done if flipped(d.how)]
        if len(able) < len(done):
            return f"I can't put {'that' if len(done) == 1 else 'all of that'} back by myself, {self.user}. Ask me for it again and I'll do it."
        for d in reversed(done):
            self._busy = True
            try:
                HOW[flipped(d.how)["do"]](self.brain, flipped(d.how))
            except ActionError as e:
                self._settled()
                return str(e)
            finally:
                self._busy = False
            d.undone = False
        self._last_undone = None
        self._turns[done[0].group] = self._turn
        self._settled()
        return f"As you wish, {self.user}. I've done it again: {_and([d.did for d in reversed(done)])}."

    # ---------- telling ----------
    def _ago(self, d: Deed) -> str:
        """ ", at 3 PM", when it isn't from just now."""
        gone = self.now() - d.when
        if gone < AT_ONCE:
            return ""
        days = (self._day(self.now()) - self._day(d.when)).days
        return f", at {clock(d.when)}" + ("" if days == 0 else " yesterday" if days == 1 else f" on {d.when:%A}")

    @staticmethod
    def _day(at: datetime):
        return (at - timedelta(hours=DAY_STARTS)).date()

    def since(self, when: str, now: datetime) -> datetime:
        """Today or this week, also for the list of what went wrong. The week starts on Sunday."""
        day = self._day(now)
        if when == "this week":
            day -= timedelta(days=(day.weekday() + 1) % 7)
        return datetime.combine(day, datetime.min.time()) + timedelta(hours=DAY_STARTS)

    def _during(self, when: str) -> tuple[list[Deed], str]:
        when, now = re.sub(r"^on ", "", when or "today"), self.now()
        today = self._day(now)
        if when in ("lately", "recently"):
            return [d for d in self.items if d.when > now - timedelta(days=2)], "in the last two days"
        if when == "this week":
            start = self.since(when, now)
            return [d for d in self.items if d.when >= start], "this week"
        if when == "just now":
            return [d for d in self.items if d.when > now - timedelta(minutes=10)], "in the last ten minutes"
        day, word, hours = today, "today", (0, 24)
        if when == "yesterday":
            day, word = today - timedelta(days=1), "yesterday"
        elif when == "last night":
            day, word, hours = today - timedelta(days=1), "last night", (14, 24)
        elif when in ("this morning", "this afternoon", "this evening", "tonight"):
            word, hours = when, {"this morning": (0, 8), "this afternoon": (8, 14)}.get(when, (13, 24))  # hours since the day began
        elif when.removeprefix("last ") in _DAYS.split("|"):
            name = when.removeprefix("last ")
            back = (today.weekday() - _DAYS.split("|").index(name)) % 7 or 7
            day, word = today - timedelta(days=back), f"on {name.capitalize()}"
        start = datetime.combine(day, datetime.min.time()) + timedelta(hours=DAY_STARTS)
        return [d for d in self.items if start + timedelta(hours=hours[0]) <= d.when < start + timedelta(hours=hours[1])], word

    def tell(self, when: str = "") -> str:
        """The list, in short for the ear and whole for the display."""
        found, word = self._during(when)
        if not found:
            return f"Nothing {word}, {self.user}, apart from talking." if word != "today" else f"Nothing yet today, {self.user}, apart from talking."
        lines, real = [], [d for d in found if not d.small]
        for d in found:
            lines.append(f"- {clock(d.when)}: {d.did[:1].upper()}{d.did[1:]}{' (taken back)' if d.undone else ''}")
        self.card = {"title": f"What I did {word}", "text": "\n".join(reversed(lines[-40:]))}
        shown = self.brain.stage is not None
        most = 3 if shown else 6
        tell = found if len(found) <= most else (real or found)[-most:]
        said = _and([f"{d.did}{', which I took back' if d.undone else ''}" for d in tell])
        n = len(found)
        if n <= len(tell):
            return f"{word[:1].upper()}{word[1:]}, I {said}."
        count = f"{n} things {word}, {self.user}."
        return f"{count} {'Most recently' if len(real) > len(tell) or not real else 'What matters'}: I {said}." + (" The whole list is on your display." if shown else "")

    def receipt(self, group: str) -> str | None:
        """Only this request, including anything undone since. Never substitute a more recent, unrelated job."""
        with self._lock:
            facts = [d.did + (" (taken back since)" if d.undone else "") for d in self.items if group and d.group == group and not d.alone]
        if facts:
            return f"My record says I {_and(facts)}."

    def _just(self) -> str:
        g = next(iter(self._groups()), None)
        if not g:
            return f"Nothing yet, {self.user}, apart from talking."
        able = any(d.how for d in g)
        why = next((d.why for d in reversed(g) if d.why and not d.small), "")
        return f"I {_and([d.did for d in g])}{self._ago(g[-1])}." + (" Say undo that, and I'll take it back." if able else f" That can't be undone: {why}." if why else "")

    def about(self) -> str:
        """For a model's prompt: the last of what was really done."""
        since = self.now() - timedelta(hours=20)
        lately = [d for d in self.items if d.when > since][-8:]
        if not lately:
            return ""
        told = lambda d: _ABOUT.sub(r"\1", d.did) + (" (taken back since)" if d.undone else "")
        return ("What you have really done on the user's PC lately, written down as it happened. Go by this if they ask what you did or whether "
                "you did something; there may be older things not listed. If they want one of them undone, they can say \"undo that\" or name it:\n" +
                "\n".join(f"- {d.when:%a %H:%M}: {told(d)}" for d in lately))


def clock(at: datetime) -> str:
    return at.strftime("%I:%M %p").lstrip("0").replace(":00 ", " ")


def _and(items: list[str]) -> str:
    if len(items) < 2:
        return "".join(items)
    return f"{', '.join(items[:-1])}{',' if len(items) > 2 or any(' and ' in i or ',' in i for i in items) else ''} and {items[-1]}"


_VERBS = {"tidied": "tidy", "designed": "design", "built": "build", "set": "set", "put": "put", "sent": "send", "wrote": "write", "rewrote": "rewrite", "made": "make", "took": "take", "read": "read", "shut": "shut", "told": "tell", "turned": "turn",
          "stopped": "stop", "planned": "plan", "forgot": "forget", "typed": "type", "noted": "note", "saved": "save", "moved": "move", "liked": "like", "muted": "mute",
          "unmuted": "unmute", "closed": "close", "changed": "change", "locked": "lock", "queued": "queue", "used": "use", "emptied": "empty", "deleted": "delete",
          "arranged": "arrange", "ticked": "tick", "started": "start", "switched": "switch", "finished": "finish", "cancelled": "cancel", "tried": "try", "joined": "join", "renamed": "rename", "restarted": "restart"}


def _infinitive(did: str) -> str:
    """ "opened Spotify" -> "open Spotify"."""
    first, _, rest = did.partition(" ")
    return f"{_VERBS.get(first) or re.sub(r'ed$', '', re.sub(r'ied$', 'y', first))} {rest}".strip()


_CALLED = {"calendar_add": "event appointment calendar meeting", "calendar_delete": "event appointment calendar meeting cancellation", "calendar_change": "event appointment calendar meeting move change",
           "reminders": "reminder timer alarm", "later": "message email text whatsapp discord schedule scheduled later", "repeat": "job reminder alarm schedule repeating", "one_job": "job task schedule scheduled later", "reaction": "job trigger rule waiting when whenever", "windows": "windows layout", "mode_off": "mode", "files": "file document screenshot attachment", "trip": "trip packing list", "leave": "leave leaving traffic alert plan", "place": "place address", "orders": "parcel order subscription", "trackers": "tracker tracking list step date", "group_projects": "group project split job", "run_out": "date expiry passport warranty form visa", "bills": "bill debt money payment split",
           "note": "note", "unlike": "song like", "screen": "song playlist", "volume": "volume sound", "sound": "sound speaker headset", "own_sound": "voice microphone mic", "draft": "email draft mail", "ia": "ia list", "ia_plan": "ia step plan",
           "selection": "text rewrite edit change", "copied": "paste text link", "finish_form": "form boxes filled", "email_restore": "email mail", "inbox": "email mail inbox newsletter", "whatsapp_alerts": "alert heads-up", "mail_alerts": "alert heads-up email", "designs": "design model change", "gadgets": "tool gadget app change", "gadget_apps": "app icon", "character": "character voice look colour change", "page_watch": "page price watch alert", "shown": "lesson task steps"}


def _mentions(d: Deed, word: str, loosely: bool) -> bool:
    """loosely: also by what that kind of thing is called."""
    text = f"{d.did} {_CALLED.get((d.how or {}).get('do', ''), '') if loosely else ''}".lower()
    stem = word if len(word) < 5 else word[:max(4, len(word) - 3)]  # "adding" for "added"
    return bool(re.search(rf"\b{re.escape(stem)}", text)) or len(word) > 5 and word in text.replace(" ", "")


def make_deeds(cfg, brain, keep: bool = True) -> Deeds:
    folder = cfg.path(cfg.codex.get("workspace", "./workspace"))
    return Deeds(brain, folder / ".jarvis_deeds.json" if keep else None, user=cfg.raw.get("user_name", "sir"))
