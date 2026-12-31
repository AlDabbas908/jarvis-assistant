"""A question in separate private chats. Only a live, one-use confirmation can enter the send loop.

There is one current question. Commit the whole batch as uncertain before the first Enter. Recovery
is read-only: a missing receipt is never a reason to send. The WhatsApp watcher takes previews
only, like get_answer.py. There is no model, planner or outbound action on the answer path.
"""
from __future__ import annotations

import json
import re
import threading
import uuid
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from . import study_store
from .actions.pc import ActionError
from .actions.runner import confirm_reply, plain, revises
from .alerts import _NO_MESSAGE, _and
from .busy_replies import _TYPING
from .conversation import shown, unkept
from .get_answer import VOICE, _known, _mark
from .group_question import Contact, Request, _UNSAFE, asked, changed, choices, members
from .last_moment import Leaving
from .messages import _or, pick
from .own_chrome import ChromeError
from .second_look import Going

DAY = timedelta(days=1)
_STOP = re.compile(r"stop asking(?: them| the group)?|stop waiting for (?:their|the group'?s) answers", re.I)
_NEWS = re.compile(r"what (?:did|have) they (?:say|said)|who (?:has |hasn'?t )?(?:answered|replied)|(?:show me )?(?:the )?group answers", re.I)
_REMIND = re.compile(r"(?:remind|nudge) (?:them|the others|those who haven'?t (?:answered|replied)|the ones who haven'?t (?:answered|replied))", re.I)
_CARD = "group_answers"


@dataclass
class Member:
    person: Contact
    sent: str = ""       # time of sending only after a tick. Empty means uncertain, even after restart
    before: str = ""     # fingerprint of the chat preview immediately before sending
    answer: str = ""     # fingerprint only. Their words are never serialised
    at: str = ""
    reminder: str = ""   # "", "not sure" or "sent"


@dataclass
class Question:
    request: Request
    people: list[Member]
    start: str
    key: str = field(default_factory=lambda: uuid.uuid4().hex)
    closed: str = ""
    tell: str = ""

    def open(self, now: datetime) -> bool:
        return not self.closed and now < datetime.fromisoformat(self.start) + DAY

    def silent(self) -> tuple[Contact, ...]:
        return tuple(m.person for m in self.people if m.sent and not m.answer and not m.reminder)


def _votes(question: str, answers: list[str]) -> str:
    """Only count exact choices or literal yes/no. No guess from a sentence or an emoji."""
    parts = re.split(r"\s+or\s+", question.strip(" ?.!"), flags=re.I)
    options = parts if len(parts) == 2 else ["yes", "no"]
    counts = Counter(t.strip(" .!?").casefold() for t in answers)
    return ", ".join(f"{option} {counts[option.casefold()]}" for option in options if counts[option.casefold()])


class GroupQuestions:
    def __init__(self, runner, path: Path, now=datetime.now, allowed=lambda: True):
        self.runner, self.path, self.now, self.allowed = runner, path, now, allowed
        self.messages = runner.messages
        self.alerts = self.messages.chats.alerts
        self.items: list[Question] = []
        self._lock = threading.RLock()
        self._sending = self._cancelled = False
        self._pending = self._telling = None
        self._words: dict[str, str] = {}  # only the current question, by chat ID, in memory
        self._original, self._broken = None, False
        try:
            self._original = path.read_bytes()
            for data in json.loads(self._original):
                people = [Member(person=Contact(**m.pop("person")), **m) for m in data.pop("people")]
                q = Question(request=Request(**data.pop("request")), people=people, **data)
                datetime.fromisoformat(q.start)
                self.items.append(q)
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            self._broken = True
            self.items.clear()  # never start over and overwrite an unreadable send record

    @property
    def current(self):
        return self.items[-1] if self.items else None

    def _save(self):
        if self._broken:
            raise OSError("Unreadable group questions")
        self._original = study_store.save(self.path, self._original, [asdict(q) for q in self.items])

    def _keep(self):
        try:
            self._save()
        except OSError:
            print("(couldn't save the group answers)")

    def forget(self, ids):
        with self._lock:
            old, current = self.items, self.current
            self.items = [q for q in old if q.key not in ids]
            try:
                self._save()
            except OSError:
                self.items = old
                raise
            if current is not self.current:
                self._words.clear()
                self._pending = None
                if self.runner.display:
                    self.runner.display.forget_card(_CARD)

    def handle(self, text: str) -> str | None:
        t, request = plain(text), asked(text)
        q = self.current
        waiting = self.runner.awaiting() and self.runner.pending is self._pending
        stop = _STOP.fullmatch(t) and (q or waiting or self._sending)
        if not (request or stop or q and (_NEWS.fullmatch(t) or _REMIND.fullmatch(t))):
            return None
        if not self.allowed():
            return "I need you to ask me yourself."
        if waiting:
            self.runner._drop_pending()
            self._pending = None
        self.runner.moved_on()
        if stop:
            with self._lock:
                self._cancelled = True
                if q:
                    q.closed, q.tell = "stopped", ""
                    self._keep()
                    if self.runner.display:
                        self.runner.display.forget_card(_CARD)
            return "I've stopped asking and watching for answers."
        if self._sending:
            return "I'm still checking the sends."
        if request:
            if self._broken:
                return "I can't read my record of group questions, so I haven't sent anything."
            if q and q.open(self.now()):
                return "I'm still waiting on a group question. Say “what did they say?” or “stop asking” first."
            return self._prepare(request)
        if _REMIND.fullmatch(t):
            if not q.open(self.now()) or not q.silent():
                return "There's nobody still waiting for a reminder."
            return self._prepare(q.request, reminder=q)
        self._recover(q)
        with self._lock:
            if q is not self.current:
                return "That question is gone."
            self._board(q)
            if q.tell == "all":
                q.tell = ""
                self._keep()
            return self._news(q)

    def _prepare(self, request: Request, picks=(), reminder=None, lead="") -> str:
        """Resolve all names afresh, including on a yes. Never select a near miss or silently omit anyone."""
        try:
            if not request.words.strip() or len(request.words) > 500 or _UNSAFE.search(request.words):
                return "Give me a question I can read back in one line, up to 500 characters."
            names = members(request.who, self.messages.contacts.notes)
            selected, candidates = [], []
            for name in names:
                options = choices(self.messages, name)
                i = self.messages.right.settled("whatsapp", name, [p.whatsapp for p in options]) if len(options) > 1 else None
                options = options if i is None else (options[i],)
                candidates.append(options)
                agreed = next((p for p in picks if p.said == name), None)
                if len(options) > 1 and agreed not in options:
                    labels = [p.label for p in options]
                    if len(set(labels)) < len(labels):
                        return "I can't tell those contacts apart. Give them distinct names in WhatsApp first."

                    def answer(said):
                        i = pick(said, labels)
                        if i is not None and not confirm_reply(said) and self.allowed():
                            return lambda: self._prepare(request, (*selected, options[i]), reminder)

                    line = f"Which {name}, {_or(labels)}?"
                    question = self.runner._ask(unkept(line), None, about="Choosing a person for a group question.")
                    self.runner.bind_message()
                    self._pending = self.runner.pending
                    self._pending.answer, self._pending.needs = answer, True
                    return question
                selected.append(agreed if agreed in options else options[0])
            people = tuple(selected)
            phones = [p.phone for p in people if p.phone]
            if len(set(phones)) != len(phones) or len({p.id for p in people}) != len(people) or len({p.label for p in people}) != len(people):
                return "Two names lead to the same chat or sound the same. Give me different contacts. Nothing went."
            if reminder:
                if people != tuple(m.person for m in reminder.people):
                    return "The contacts changed. I haven't sent a reminder."
                people = reminder.silent()
                if not people or not reminder.open(self.now()):
                    return "Nobody needs a reminder now."
            return lead + self._offer(request, people, reminder, tuple(candidates))
        except ActionError as e:
            return str(e)
        except (ChromeError, OSError):
            return "I couldn't check every WhatsApp contact. Nothing was sent."

    def _offer(self, request, people, reminder, candidates):
        words = ("Just a reminder: " if reminder else "") + request.words
        names = _and([p.label for p in people])
        line = f'On WhatsApp, separately to {names}: “{words}” Shall I send {"the reminder" if reminder else "that to each of them"}?'
        approved = False

        def adjust(text):
            nonlocal approved
            if not self.allowed() or self._pending is not pending or pending.question != question:
                self.runner._drop_pending()
                return "That confirmation no longer applies. I haven't sent anything."
            kind = confirm_reply(text, sending=True)
            if pending.parked:
                if kind == "yes":
                    return self._prepare(request, people, reminder, "Let me check again. ")
                return None
            edit = changed(request, text, people) if not reminder else None
            if edit or kind == "change" or revises(text):
                self.runner._drop_pending()
                self._pending = None
                return self._prepare(edit) if edit else "Nothing sent. Say the names and the new question together."
            approved = kind == "yes"
            return None

        def send():
            nonlocal approved
            with self._lock:
                if not approved or self._pending is not pending or pending.parked or self._sending or not self.allowed():
                    return "That confirmation no longer applies."
                approved, self._pending = False, None
                self._sending, self._cancelled = True, False
            try:
                return self._confirmed(request, people, words, reminder, candidates)
            finally:
                self._sending = False

        self.messages.whatsapp.get_ready()
        question = self.runner._ask(unkept(line), send, sending=True, about="Separate WhatsApp questions, awaiting your yes.",
                                    leaving=lambda: Leaving(names, words, "WhatsApp"),
                                    going=[Going("WhatsApp", (p.name, p.whatsapp), words) for p in people])
        self.runner.bind_message()
        pending = self._pending = self.runner.pending
        pending.adjust = adjust
        return question

    def _confirmed(self, request, people, words, reminder, candidates):
        everyone = tuple(m.person for m in reminder.people) if reminder else people
        try:
            names = members(request.who, self.messages.contacts.notes)
            if names != tuple(p.said for p in everyone) or tuple(choices(self.messages, n) for n in names) != candidates:
                return self._prepare(request, reminder=reminder, lead="The contacts changed. Nothing went. ")
        except (ActionError, ChromeError, OSError):
            return "I couldn't verify the same contacts again. Nothing was sent."

        with self._lock:
            if self._cancelled or not self.allowed():
                return "Stopped. Nothing went."
            now = self.now()
            if reminder:
                q = reminder
                if q is not self.current or not q.open(now) or people != q.silent():
                    return "The list changed. Ask me again if you still want a reminder."
                for m in q.people:
                    if m.person in people:
                        m.reminder = "not sure"
            else:
                if self.current and self.current.open(now):
                    return "I'm already waiting on a group question."
                q = Question(request, [Member(p) for p in people], now.isoformat())
                self.items.append(q)
            q.tell = "interrupted"
            try:
                self._save()  # reserve every attempt before the first one. There is no resume queue
            except OSError:
                if not reminder:
                    self.items.pop()
                else:
                    q.tell = ""
                    for m in q.people:
                        if m.person in people:
                            m.reminder = ""
                return "I couldn't save who I was about to ask. Nothing went."
            if not reminder:
                self._words.clear()
        for m in q.people:
            if m.person not in people:
                continue
            with self._lock:
                if q is not self.current or not q.open(self.now()):
                    break
            self._one(q, m, words, bool(reminder))
            with self._lock:
                try:
                    self._save()
                except OSError:
                    break  # no more sends until a fresh request
        with self._lock:
            if q is not self.current or q.closed == "stopped":
                return "Stopped. Please check WhatsApp for any that had already gone."
            q.tell = ""
            if not any(m.sent for m in q.people):
                q.closed = "unconfirmed"
            self._keep()
            self.alerts._wake.set()
            self._board(q)
            return self._receipt(q, bool(reminder))

    def _one(self, q: Question, m: Member, words: str, reminder: bool):
        p = m.person

        def still(row):
            nonlocal sent
            with self._lock:
                if self._cancelled or q is not self.current or not q.open(self.now()) or not p.matches(row):
                    return False
                if reminder:
                    return not m.answer and row["mine"] and row["last"] == q.request.words and not row["unread"]
                sent, m.before = self.now().isoformat(), _mark(row)
                return True

        sent = ""
        try:
            got = self.messages.whatsapp.send_to(p.whatsapp, words, still=still, direct=p.id)
            if got in ("sent", "delivered", "read"):
                if reminder:
                    m.reminder = "sent"
                else:
                    m.sent = sent
        except Exception as e:  # before or after Enter: no retry, no exception text from the page in the log
            print(f"[group question] {e.__class__.__name__}")

    @staticmethod
    def _receipt(q, reminder):
        sent, unsure = [], []
        for m in q.people:
            if reminder and not m.reminder:
                continue
            ok = m.reminder == "sent" if reminder else m.sent
            (sent if ok else unsure).append(m.person.label)
        out = [f"{'Reminder sent' if reminder else 'Sent'} to {_and(sent)}."] if sent else []
        if unsure:
            out.append(f"I'm not sure it went to {_and(unsure)}. Check WhatsApp. I won't send it again.")
        return unkept(" ".join(out))

    # ---------- WhatsApp's existing heads-up watcher, never an outgoing action ----------
    def waiting(self):
        q = self.current
        return bool(q and q.open(self.now()))

    def expects(self, row):
        """Busy replies must leave these chats alone, including the answer that closed the question."""
        with self._lock:
            q = self.current
            return bool(q and any(m.person.id == row["id"] and (q.open(self.now()) or m.answer and _known(row, m.answer))
                                  for m in q.people))

    holds = expects

    def saw(self, rows):
        with self._lock:
            q = self.current
            if not q or self._sending or q.closed == "stopped":
                return
            heard = []
            for m in q.people:
                matches = [r for r in rows if m.person.matches(r)]
                if not m.sent or len(matches) != 1:
                    continue
                row = matches[0]
                last = row["last"].strip()
                if row["mine"] or not last or _NO_MESSAGE.match(last) or _TYPING.fullmatch(last):
                    continue
                if _known(row, m.before):
                    continue
                if m.answer and _known(row, m.answer):
                    # Recover the words of a previously counted reply after restart, if still visible.
                    if m.person.id in self._words:
                        continue
                elif q.open(self.now()):
                    when = self._after(row, m)
                    if not when:
                        continue
                    m.at, m.answer = when.isoformat(), _mark(row)
                else:
                    continue
                self._words[m.person.id] = VOICE if row.get("voice") else last
                heard.append(row)
            if heard:
                if not q.closed and all(m.answer for m in q.people):
                    q.closed = q.tell = "all"
                self._keep()
                self._board(q, refresh=True)
        if heard:
            self.alerts.heard(heard)  # outside the lock: heads-ups can ask holds()

    def _after(self, row, m):
        """A dated or ambiguous preview is not evidence of a new answer. Never count an older snapshot."""
        now = self.now()
        for fmt in ("%I:%M %p", "%H:%M"):
            try:
                at = datetime.combine(now.date(), datetime.strptime(row["at"].strip().replace("\u202f", " "), fmt).time())
            except ValueError:
                continue
            first = datetime.fromisoformat(m.sent).replace(second=0, microsecond=0)
            if first <= at <= now and (not m.at or at >= datetime.fromisoformat(m.at)):
                return at
            break
        return None

    def _recover(self, q):
        """After a restart a completed question no longer keeps the watcher awake. No read ticks."""
        if q.closed != "stopped" and any(m.answer and m.person.id not in self._words for m in q.people):
            try:
                rows = self.messages.whatsapp.recent(lambda r: any(m.person.matches(r) for m in q.people), opens=0)
                self.saw([r for r, _ in rows])
            except ChromeError:
                pass

    def due(self, quiet=lambda: False):
        q = self.current
        if not q or not q.tell or self._sending or quiet():
            return None
        if q.tell == "all":
            self._recover(q)
        with self._lock:
            if self._sending or q is not self.current or not q.tell:
                return None
            self._telling = q
            if q.tell == "interrupted":
                return "I was interrupted. " + self._receipt(q, any(m.reminder for m in q.people))
            self._board(q)
            return self._news(q)

    def told(self):
        with self._lock:
            if self._telling and self._telling is self.current:
                self._telling.tell = ""
                self._telling = None
                self._keep()

    def _summary(self, q):
        replies, lines, silent, unsure = [], [], [], []
        for m in q.people:
            name = m.person.label
            if not m.sent:
                unsure.append(name)
                answer = "not sure it went"
            elif not m.answer:
                silent.append(name)
                answer = "no answer"
            else:
                answer = self._words.get(m.person.id, "answered, check WhatsApp for the words")
                replies.append(answer)
            if m.reminder:
                answer += f" (reminder {m.reminder})"
            lines.append(f"{name} — {answer[:800]}{'…' if len(answer) > 800 else ''}")
        count = f"{len(replies)} of {len(q.people)} answered."
        if tally := _votes(q.request.words, replies):
            count += f" {tally}."
        if q.closed == "stopped":
            count += " Stopped."
        elif not q.closed and not q.open(self.now()):
            count += " The day is up."
        return count, lines, silent, unsure

    def _news(self, q):
        count, lines, silent, unsure = self._summary(q)
        parts = [count, *(line for line, m in zip(lines, q.people) if m.answer)]
        if silent:
            parts.append(f"No answer from {_and(silent)}.")
        if unsure:
            parts.append(f"I'm not sure it went to {_and(unsure)}.")
        return unkept("\n".join(parts))

    def _board(self, q, refresh=False):
        stage = self.runner.display
        if not stage or getattr(stage, "presenting", False):
            return
        count, lines, _, _ = self._summary(q)
        content = "\n".join([q.request.words, count, "", *lines])
        if refresh:
            stage.change_card(_CARD, 300, text=shown(content))
        else:
            stage.put_up("Group answers", unkept(content), key=_CARD, private=True)


def make_group_questions(cfg, runner, allowed=lambda: True):
    if not runner or not (cfg.raw.get("ask_group") or {}).get("enabled", True):
        return None
    messages = runner.messages
    if not (messages and messages.whatsapp and messages.chats and messages.chats.alerts):
        return None
    folder = cfg.path(cfg.codex.get("workspace", "./workspace"))
    group = GroupQuestions(runner, folder / ".jarvis_group_questions.json", allowed=allowed)
    group.alerts.also.append(group)
    return group
