"""Requests the user explicitly saved during an outage. Only Recovery releases them, in order.

Keep the user's words, never a plan, an answer or a pending yes. The exception is a finished message:
that keeps Later's exact destination and contents, never a request to compose or resolve them again.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from .request_words import after_preface
from . import cut_off, later, phone_outbox
from .actions.pc import ActionError, NotSent
from .actions.yes_no import confirm_reply
from .conversation import shown, unkept
from .last_moment import Leaving
from .personality import normalize
from .reminders import _WHEN, tidy
from .schedule import digits
from .secrets_out import without_secrets

HOUR = 3600
_BACK = r"(?:(?:when|once|as soon as) (?:the )?(?:internet|connection|wi ?fi)(?: is|'s| comes) back|when (?:we're|you're|we are|you are) (?:back )?online)"
_KEEP = re.compile(rf"(?:please )?(?:do|keep|save|try|ask|send) (?:it|that|that one)(?: again)? (?:for )?{_BACK}(?: please)?")
_LIST = re.compile(r"(?:what (?:are you (?:keeping|saving)|have you (?:kept|saved)) for (?:when the internet is back|later)|what(?:'s| is) waiting for (?:the )?internet|list (?:my )?offline requests)")
_WORKS = re.compile(r"what (?:still works|works (?:offline|without (?:the )?internet)|can you (?:still do|do offline|do without (?:the )?internet))(?: on this computer| here| offline)?")
_FORGET = re.compile(r"forget (?:that one|that|the (first|second|third|last) one|(?:number )?(\d+))")
_LIVE = re.compile(r"\b(?:right now|now|currently|live|traffic|score|weather|forecast|raining|rain|sunset|sunrise|latest news|open yet|still open|exchange rate|stock price)\b", re.I)
_QUESTION = re.compile(r"^(?:what|when|where|which|why|who|how|is|are|has|have|will|can|could|do|does|did|would)\b", re.I)
_WHEN = re.compile(rf"\b(?:{_WHEN})\b")
_CHANGED_DAY = re.compile(r"\b(?:today|tonight|tomorrow|yesterday|this (?:morning|afternoon|evening|weekend))\b")


def stale(text: str, at: float, now: float) -> bool:
    """Resolve relative dates against the original request, never against the day we came back."""
    start, end = datetime.fromtimestamp(at), datetime.fromtimestamp(now)
    words = digits(tidy(text))
    if start.date() != end.date() and _CHANGED_DAY.search(words):
        return True
    for match in _WHEN.finditer(words):
        when = match[0]
        if when in ("today", "tonight", "tomorrow"):
            continue
        due = later.read_when(when, start)
        if due is not None and due <= end:
            return True
    return False


@dataclass(frozen=True)
class Request:
    id: str
    text: str
    at: float
    message: later.Item | None = None

    def stamp(self) -> str:
        """Tie the receipt to every field, including the precise approved words and destination."""
        raw = json.dumps(asdict(self), sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(raw.encode()).hexdigest()

    def check(self, now: float) -> str:
        age = now - self.at
        expired = stale(self.text, self.at, now)
        if self.message:
            return "ask" if expired or not 0 <= age <= HOUR else "send"
        if cut_off.may_send(self.text) or phone_outbox.action(self.text) and not re.match(r"explain (how|why) ", self.text, re.I):
            return "ask"  # even fresh, this is only a request, never permission
        if expired or age >= HOUR and _LIVE.search(self.text) and not _WHEN.search(digits(tidy(self.text))):
            if _QUESTION.match(self.text) or self.text.endswith("?") or _LIVE.match(self.text):
                return "drop"
            return "ask"
        return "ask" if age < 0 else "do"


class OfflineLater:
    def __init__(self, brain, path: Path | None, now=time.time):
        self.brain, self.path, self.now = brain, path, now
        self.runner = brain.actions
        self.marks = later.Marks(path.with_name(".jarvis_offline_sent") if path else None)
        self._lock = threading.RLock()
        self.items: list[Request] = []
        self.offer: Request | None = None
        self._recent = ()
        self._approved = None
        self._asked = {}
        self._running = ""
        self.free = lambda: True
        self.can_send = lambda: False  # may send a finished message even if it isn't time to speak
        self.tell = self.do = self.listen = self.present = None
        self.unreadable = False
        if path and path.exists():
            try:
                for row in json.loads(path.read_text(encoding="utf-8")):
                    stamp = row.pop("stamp")
                    if row.get("message"):
                        row["message"] = later.Item(**row["message"])
                    item = Request(**row)
                    if not re.fullmatch("[a-f0-9]{32}", item.id) or stamp != item.stamp():
                        raise ValueError
                    self.items.append(item)
                self.marks.tidy()
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                self.items.clear()
                self.unreadable = True  # never replace an unreadable list with an empty one

    @property
    def waiting(self):
        return bool(self.items)

    def _save(self, items):
        if self.unreadable:
            raise OSError("unreadable list")
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            new = self.path.with_suffix(".tmp")
            with new.open("w", encoding="utf-8") as f:
                json.dump([{**asdict(i), "stamp": i.stamp()} for i in items], f, ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())
            new.replace(self.path)
        self.items = items

    def rows(self):
        if self.unreadable:
            return [("damaged", "Unreadable offline list", "")]
        return [(i.id, i.text, datetime.fromtimestamp(i.at).isoformat()) for i in self.items]

    def forget(self, ids):
        with self._lock:
            if self.unreadable and "damaged" in ids:
                self.path.unlink(missing_ok=True)
                self.unreadable = False
                return
            if self._running in ids:
                raise ActionError("Already started.")
            for i in self.items:
                if i.id in ids:
                    self.marks.take(i.id)
            self._save([i for i in self.items if i.id not in ids])
            for key in ids:
                self._asked.pop(key, None)

    def works(self):
        b = self.brain
        things = ["opening things", "files"]
        if b.reminders:
            things.extend(["timers", "reminders"])
        if b.notes or b.my_notes:
            things.append("notes")
        if self.runner:
            things.append("music files")
        if b.dictation and b.dictation.can_hear and not b.recovery.mic_lost:
            things.append("dictation")
        return "I can still help with " + ", ".join(things[:-1]) + " and " + things[-1] + " on this computer."

    @staticmethod
    def online_only(text):
        from .actions.runner import quick_actions

        return any(a.tool in ("search_web", "search_youtube") for a in quick_actions(text) or ())

    def failed(self, words: str, at: float, local: bool) -> str:
        """Only a live request at this computer. No recalled answers or text taken from someone else."""
        self.offer = None
        line = self.brain.recovery.notice() + "That needs the internet. " + self.works()
        if not local or not words.strip() or shown(words) != words or without_secrets(words) != words or self.unreadable:
            return line
        reply = confirm_reply(words, sending=True) or confirm_reply(words)
        if reply and (reply != "change" or not phone_outbox.action(words)):
            return line
        self.offer = Request(uuid.uuid4().hex, words, at)
        return line + " Say “do it when the internet is back” and I'll keep it here."

    def keep(self, item):
        with self._lock:
            for old in self.items:
                if old.text == item.text and (not old.message and not item.message or old.message and item.message
                        and old.message.person == item.message.person and old.message.mail == item.message.mail):
                    self._recent = (old.id,)
                    return "I'm already keeping that one. It won't run twice."
            try:
                self._save([*self.items, item])
            except OSError:
                return "I couldn't save that here. It isn't set."
            self._recent = (item.id,)
            self.brain.recovery.lost()
        return "I'll do that once when the internet is back." + (" I'll ask again after an hour or if it's out of date." if item.message else "")

    def accepts(self, p):
        """Only the original send after its readback. Never transfer a yes from an edit, errand or timed send."""
        if not (p.sending and self.brain.services.offline_since and self.runner.later and p.leaving and p.keep):
            return False
        if p.parked or p.needs or p.later or p.themselves or p.rest or p.refused:
            return False
        if p.offline:
            # WhatsApp also listens for edits. Only the unchanged send and its own edit
            # handler belong to this readback. An edit replaces run and asks afresh.
            send, edit, _ = p.offline
            return p.run is send and p.answer is edit
        return not p.answer and p.run == self.runner._send_draft

    def agreed(self, p):
        """Called by the runner only *after* an explicit yes and the usual chance to stop it."""
        if not self.brain.at_unlocked_computer():
            return "I can't send that offline. Please ask again when you're here."
        if p.offline:
            _, _, message = p.offline
        else:
            a = self.runner
            address = a.outlook.addressed() or {}
            body = a.last_draft.partition("\n\n")[2]
            if (not p.detail or p.detail != a._email_whole(address) or address.get("cc") or getattr(a.outlook, "attached", list)()
                    or not body or " ".join(body.split()) not in " ".join(p.question.split())):
                return "Please check the draft when you're online. I haven't set it to go."
            message = a.later.email(offline=True)
            if (message.who != address.get("to") or message.subject != address.get("subject")
                    or message.text.strip() != body.strip()):
                return "That draft changed. I haven't set it to go."
        words = f'{message.called}. ' + (f'Subject {message.subject}. ' if message.subject else "") + f'“{message.text}”'
        return self.keep(Request(uuid.uuid4().hex, words, self.now(), message))

    def handle(self, text):
        t = normalize(after_preface(text))
        if _WORKS.fullmatch(t):
            return self.works()
        if (_KEEP.fullmatch(t) or _LIST.fullmatch(t) or self._recent and _FORGET.fullmatch(t)) and not self.brain.at_unlocked_computer():
            return "Ask me at this computer with it unlocked."
        if _KEEP.fullmatch(t):
            if self.runner.awaiting() and self.accepts(self.runner.pending):
                return "I'll need your yes to keep that exact message. " + self.runner.pending.question
            item, self.offer = self.offer, None
            if not item:
                return "I have no failed request waiting to be kept."
            self.brain.failed = None  # 'try again' mustn't also start it
            return self.keep(item)
        if _LIST.fullmatch(t):
            if self.unreadable:
                return "I couldn't read my offline list. I won't run anything from it."
            items = self.items
            self._recent = tuple(i.id for i in items)
            return unkept(" ".join(f"{n}. {i.text}" for n, i in enumerate(items, 1))) if items else "I'm keeping nothing for when the internet is back."
        if self._recent and (m := _FORGET.fullmatch(t)):
            n = {"first": 1, "second": 2, "third": 3, "last": len(self._recent)}.get(m[1], int(m[2] or 0))
            if not n and not m[2]:
                n = len(self._recent)
            key = self._recent[n-1] if 0 < n <= len(self._recent) else ""
            item = next((i for i in self.items if i.id == key), None)
            if not item:
                return "That one isn't waiting any more."
            question = self.runner._ask(unkept(f'Forget “{item.text}” from the offline list?'), lambda: self._cancel(item), themselves=True)
            self.runner.bind_message()
            return question
        self._recent, self.offer = (), None
        return None

    def _cancel(self, item):
        self.forget({item.id})
        return "I've taken it off the offline list."

    def _ask(self, item):
        """Install the question as it is spoken, under main's normal conversation lock."""
        m, stamp = item.message, item.stamp()
        leaving = (lambda: Leaving(m.who, m.subject or m.text, "email" if m.app == "email" else "WhatsApp")) if m else None
        question = unkept(f'You asked earlier, “{item.text}”. ' + ("Shall I send it now?" if m else "Shall I still do that now?"))
        pending = None

        def agreed():
            with self._lock:
                if not self.items or self.items[0].stamp() != stamp:
                    return "That request isn't waiting any more."
                self._approved = stamp, self.now()
                self._asked.pop(item.id, None)
            return "Very well. I'll take that one next."

        def install():
            nonlocal pending
            with self._lock:
                if self.runner.awaiting() or not self.items or self.items[0] is not item or self.brain.services.offline_since:
                    return False
                self.runner._ask(question, agreed, sending=bool(m), leaving=leaving, themselves=not m)
                pending = self.runner.pending
                pending.message_source = "local", float("inf")  # an answer already in the queue can't approve this
                pending.refused = lambda: self._cancel(item)
                if m:
                    pending.reworded = lambda: self.forget({item.id})  # it is written again and asked about as a new one
                self._asked[item.id] = self.now()
                self._recent = (item.id,)
                return True

        heard = False
        try:
            if self.present:
                heard = self.present(question, install)
            elif install():
                self.tell(question)
                heard = True
        finally:
            if pending and self.runner.pending is pending:
                if heard:
                    pending.expires = time.time() + self.runner.confirm_seconds
                    pending.message_source = "local", time.monotonic()
                    if self.listen:
                        self.listen()
                else:
                    self.runner._drop_pending()

    def step(self):
        """Called only on a stable check. Never let a later item overtake a question or settle another one."""
        if not self.waiting or self.runner.awaiting() or self.brain.services.offline_since:
            return
        here = self.free()
        if not here and not self.can_send():
            return
        with self._lock:
            if self._running or not self.items:
                return
            item, now = self.items[0], self.now()
            mode = item.check(now)
            if self.marks.read(item.id):
                mode = "interrupted"
            elif mode == "ask" and self._approved:
                stamp, at = self._approved
                if stamp == item.stamp() and 0 <= now - at < 60:
                    mode = "run"
            if not here and (not item.message or mode not in ("send", "run")):
                return
            if mode == "ask":
                if item.id in self._asked and 0 <= now - self._asked[item.id] < HOUR:
                    return  # don't ask over and over when the user didn't answer
            else:
                if mode != "interrupted" and not self.marks.take(item.id):
                    return
                self._running = item.id
                self._approved = None
                self._asked.pop(item.id, None)
        if mode == "ask":
            return self._ask(item)
        try:
            if mode == "interrupted":
                self.tell("I was cut off on an offline request. It may already have gone through. Please check it. I won't try again.")
            elif mode == "drop":
                self.tell(unkept(f'I left out “{item.text}”. The time for that answer has passed.'))
            elif item.message:
                self._send(item.message, here)
            else:
                self.do(item.text)
        finally:
            with self._lock:
                self._running = ""
                self._save([i for i in self.items if i is not item])

    def _send(self, message, here):
        delivery = self.runner.later
        if delivery is None:
            self.tell("Sending later is switched off. I haven't sent anything.")
            return
        try:
            got = delivery._go(message)
        except NotSent:
            self.tell("That message hasn't gone. Please check it before asking again.")
            return
        except Exception:
            got = ""  # it may have gone
        said = delivery.report(message, got, by_itself=not here)
        if here:
            self.tell(unkept(said))


def make_offline_later(cfg, brain, keep=True):
    if not brain.actions or not (cfg.raw.get("offline_later") or {}).get("enabled", True):
        return None
    folder = cfg.path(cfg.codex.get("workspace", "./workspace"))
    return OfflineLater(brain, folder / ".jarvis_offline.json" if keep else None)
