"""Messages and emails to go at a later time: "message Abbas on WhatsApp tomorrow at 9 that ...", or "send it at 6" once one is read back.

- Everything is settled beforehand. The user hears who it goes to, when, and every word, and says yes. What is kept is the very
  person found then (the number, the name just as WhatsApp shows it, or the finished email itself), so nobody is looked up again.
- It goes once at the most. Before anything is sent a mark for it is put on the disk (Marks), which nothing takes away but the
  certainty that it did not go. Whatever was cut off half-way is told, never sent again.
- With two computers sharing his memory (shared.py), both list it and can move or cancel it, but only the one it was set on sends it.
- Jarvis has to be running at that time. If he wasn't (computer off or asleep), it isn't sent late: he reads it out and asks. The same goes
  for one that couldn't be sent for LATE_OK, and one whose words were being changed.
- Discord lets nobody but the user press send (actions/discord.py), so at the time he offers to put it in the chat.
- Kept in workspace/.jarvis_later.json. No model is needed, except for wordings that take one, which come back as the `send_later` action.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from . import failures
from . import unreadable
from .actions.pc import ActionError, NotSent
from .last_moment import Leaving
from .personality import normalize
from . import clock
from .reminders import _CLOCK, _DAY, _SPAN, _WHEN, _was, span, tidy, when
from .schedule import RECURS, digits
from .second_look import Going, own_words
from .secrets_out import without_secrets

LATE_OK = timedelta(minutes=15)      # how late one may still go by itself, when he was running but busy, or the internet was down
TRY_AGAIN = timedelta(seconds=60)
SLEPT = timedelta(seconds=60)        # a gap this long between ticks means the computer was asleep
SETTLE = timedelta(seconds=45)       # after starting: time for a cancellation on the other computer to arrive
ASK_AGAIN = timedelta(hours=1)
ASKS = 2                             # after this many questions with no answer it only stays in the list
KEEP = timedelta(days=14)            # how long one that didn't go stays there
KEEP_MARKS = 400 * 86400.0
TALKING = timedelta(minutes=3)       # how long "make it 8" is about the one just talked about
REWRITING = timedelta(minutes=10)
CLOSE = timedelta(minutes=2)         # so near its time, a change on the other computer may come too late
FURTHEST = timedelta(days=366)
MOST = 50
APPS = {"imessage": "Messages", "whatsapp": "WhatsApp", "discord": "Discord", "email": "email"}


# ---------- times ----------
class Timed(str):
    """The words of a message, with when they are to go."""
    at: datetime

    def __new__(cls, text: str, at: datetime):
        made = super().__new__(cls, text)
        made.at = at
        return made


def timed(text: str, at: datetime | None) -> str:
    return Timed(text, at) if at else text


def time_of(text: str) -> datetime | None:
    return getattr(text, "at", None)


def read_when(said: str, now: datetime) -> datetime | None:
    """The moment meant by "tomorrow at 9", "6 pm", "for 8 tonight", "in an hour" or 2026-12-24T09:00. None if it isn't one, or is past."""
    due = _delivery(said, now)
    return clock.local(due) if due else None


def _delivery(said: str, now: datetime) -> datetime | None:
    """Carry an offset through the draft and the user's yes only for a wait or an explicit instant."""
    said = said.strip().strip(",.!?")
    if re.match(r"\d{4}-\d\d-\d\d[T ]\d", said):
        try:
            due = datetime.fromisoformat(said)
        except ValueError:
            return None
        return due if clock.local(due).timestamp() > now.timestamp() else None
    bare = re.sub(r"^(?:(?:for|until|till?|to|by|around|about|at|on(?= (?:mon|tues|wednes|thurs|fri|satur|sun)day)) )+", "", said.lower())
    bare = re.sub(r"\ban hour from now\b", "in an hour", re.sub(rf"^({_SPAN}) from now$", r"in \1", bare))
    if re.fullmatch(r"(?:first thing )?in the morning|first thing tomorrow", bare):
        bare = "this morning" if now.hour < 5 else "tomorrow morning"
    for t in (digits(tidy(bare)), digits(tidy(f"at {bare}")), digits(tidy(re.sub(rf"^({_DAY}) (?=\w)", r"\1 at ", bare)))):
        t = re.sub(r"\bat at\b", "at", t)
        if not re.fullmatch(_WHEN, t):
            continue
        due = when(t, now)
        if due and clock.local(due).timestamp() > now.timestamp():
            return clock.fixed(due) if t.startswith("in ") or due.fold else due
    return None


def say(due: datetime, now: datetime) -> str:
    """ "at 6 PM", "tomorrow at 9 AM", "at midnight tonight": always with the half of the day, as it is what the user says yes to."""
    due = clock.local(due)
    days = (due.date() - now.date()).days
    hour = "noon" if (due.hour, due.minute) == (12, 0) else "midnight" if (due.hour, due.minute) == (0, 0) else due.strftime("%I:%M %p").lstrip("0").replace(":00 ", " ")
    # One-off jobs pass the same time twice to get just the hour, even after midnight.
    if due != now and now.hour < clock.SMALL_HOURS and days in (0, 1):
        return f"on {clock.named(due.date())} at {hour}"
    if hour == "midnight" and days == 1:
        return "at midnight tonight"
    day = "" if days == 0 else "tomorrow " if days == 1 else f"on {due:%A} " if 1 < days < 7 else f"on {due:%A} {due.day} {due:%B} "
    return f"{day}at {hour}"


# ---------- understanding ----------
_IT = r"(?:it|that|this|them both|them|both|(?:the|that|this|my) (?:message|text|e ?mail|mail|reply|draft|whatsapp|one))"
_BEFORE = (r"(?:yes|yeah|yep|yup|sure|ok|okay|alright|right|fine|good|great|perfect|no|nope|nah|not (?:now|yet)|actually|wait|well|but|and|then|please|just|sorry|um|uh|oh|sir|"
           r"can you|could you|would you|will you|let's|i want you to|i'd like you to|you can|jarvis|instead|"
           rf"(?:don't|do not) (?:send|do) {_IT}(?: (?:now|yet|right now|just yet))?)")
_SEND_AT = re.compile(rf"(?:{_BEFORE} )*(?:(?:send|schedule|deliver|post) {_IT}|(?:hold|keep|save) {_IT}(?: back)?(?= (?:until|till?|for) )|(?:have|get) {_IT} (?:sent|go(?: out)?))"
                      r"(?: (?:off|out|over|later|instead|to (?:him|her|them)))*(?P<when> .+)?")
_VERB = r"(?:message|text|dm|msg|ping|send|write|drop|tell|whatsapp|discord|e-?mail|schedule)"
_THAT = re.compile(r"[,:](?!\d)|\b(?:that|saying|to say|and say|with the message)\b", re.I)
_STARTS_TIME = re.compile(r"(?:for |on )?(?:at|in|tomorrow|tonight|today|this|midnight|noon|(?:mon|tues|wednes|thurs|fri|satur|sun)day)\b", re.I)


def sending_at(text: str, now: datetime) -> datetime | str | None:
    """When "send it at 6", said about something just read back, wants it sent; "when?" for "send it later"; None if it says nothing of the kind.
    "Yes, but at 6" isn't one: that may well be a change to the words."""
    t = digits(tidy(re.sub(r"^\s*((?:yes|yeah|yep|no|ok|okay|sure)\b)[,.!]?", r"\1", text, flags=re.I)))
    if RECURS.search(t):
        return None
    m = _SEND_AT.fullmatch(t)
    if not m:
        return None
    if m["when"]:
        return _delivery(m["when"], now)
    return "when?" if re.search(r"\blater\b", t) else None


def split_when(said: str, now: datetime) -> tuple[str, datetime] | None:
    """A request to write to someone, without the time it is to go at, and that time. Only where the time can't belong to the message
    itself: before the request ("tomorrow at 9, message ..."), or before what introduces the words ("message Abbas on WhatsApp at 6 that ...")."""
    if RECURS.search(tidy(said)):
        return None
    first = re.match(rf"(?P<when>{_STARTS_TIME.pattern}[^,]{{0,40}}?),? (?P<rest>{_VERB} .+)", said, re.I | re.S)
    if first:
        at = _delivery(first["when"], now)
        if at:
            return re.sub(r"^schedule\b", "send", first["rest"], flags=re.I), at
    if not re.match(rf"{_VERB}\b", said, re.I):
        return None
    m = _THAT.search(said)
    if not m:
        return None
    words = said[:m.start()].split()
    for n in range(min(8, len(words) - 2), 0, -1):
        tail = " ".join(words[-n:])
        if _STARTS_TIME.match(tail):
            at = _delivery(tail, now)
            if at:
                rest = said[m.start():]
                return re.sub(r"^schedule\b", "send", " ".join(words[:-n]) + ("" if rest[0] in ",:" else " ") + rest, flags=re.I), at
    return None


_THING = r"(?:(?:whatsapp|discord) (?:messages?|texts?)|messages?|texts?|dms?|whatsapps?|e ?mails?|mails?)"
_SET = r"(?:scheduled|queued|delayed|timed|waiting|later)"
_NAMED = (rf"(?:(?:(?:my|the|that|this|your|all|of|all of) )*(?:(?P<sort>{_SET}) )?(?P<thing>{_THING})(?: (?:i|you) (?:scheduled|set|queued))?(?: (?:to|for) (?P<who>.+?))?"
          rf"|(?P<whose>[\w' -]+?)'s (?P<thing2>{_THING}))")
_ONE = r"(?P<it>it|that|this|that one|this one)"
_LEAD = re.compile(r"^(?:(?:so|also|well|um|uh|hey|jarvis|sir|please|just|actually|never ?mind|ok|okay|and|then|can you|could you|will you|would you|i want you to|i'd like you to|go ahead and) )+")
_TAIL = re.compile(r"(?: (?:please|jarvis|sir|for me|thanks|thank you|any ?more|after all))+$")
_GO = r"(?:go(?:ing)?(?: out)?|be sent|send|sent|be delivered)"
_LIST = re.compile(
    rf"(?:(?:what|which|list|show(?: me)?|read(?: me)?|tell me(?: about)?|do i have any|do you have any|are there any|have i got any|any|what are|what's|how many)(?: of)?(?: (?:my|the|your|all))* )"
    rf"(?:(?:{_SET}|pending) {_THING}(?: (?:do i have|do you have|are there|have i (?:got|set)|are set|now))*"
    rf"|{_THING} (?:(?:do i have|have i(?: got)?|do you have|are|are there|that are|i have|i've|you have|did i|will you)(?: still)? )?(?:(?:waiting|set|scheduled|queued|due|still|going|yet) ?)+(?:up )?(?:to {_GO}|for later|later|out)?"
    rf"|{_THING} (?:will|are you going to) {_GO}(?: (?:out|later))*)|"
    rf"what (?:have i|did i|do i have|have you got|is|'s)(?: got)?(?: set| scheduled| queued| waiting)+ (?:to {_GO}|to send)(?: later)?|what's (?:scheduled|waiting|queued|set) to {_GO}(?: later)?")
_WHEN_GO = re.compile(rf"when (?:does|is|will|do|are) {_NAMED} (?:{_GO}|going to {_GO}|set for|due|scheduled(?: for)?)")
_SAYS = re.compile(rf"(?:what does {_NAMED} say|read(?: me)?(?: out)? {_NAMED.replace('?P<', '?P<b_')})")
_CANCEL = re.compile(rf"(?:cancel|delete|remove|drop|scrap|unschedule|call off|bin|stop|forget(?: about)?|(?:don't|do not|no need to) send(?= )) (?:(?P<all>all|both) (?:of )?)?(?:{_ONE}|{_NAMED})")
_NOW = re.compile(rf"send (?:{_ONE}|{_NAMED}) (?:(?:right )?now|straight away|already|immediately)")
_BY = re.compile(rf"(?:move|push|delay|postpone|bring|make)(?: back| forward)? (?:{_ONE}|{_NAMED})(?: back| forward)?(?: by)? (?P<by>{_SPAN})(?P<how> later| earlier| back| forward)?")
_MOVE = re.compile(rf"(?:move|change|push|reschedule|delay|postpone|bring|set|make|schedule|send)(?: back| forward| up)? (?:{_ONE}|{_NAMED})(?: back| forward| up)?(?: time| later| instead)?(?P<new> .+?)(?: instead)?")
_NO_MAKE = re.compile(r"(?:(?:no|sorry|actually|i meant|i mean|wait) )+(?:make it |at |for )?(?P<new>.+?)(?: instead)?")
_WORDS = re.compile(rf"(?:(?:change|edit|rewrite|reword|fix) (?:what )?(?:the words (?:of|in) )?(?:{_ONE}|{_NAMED})(?: says?)?|(?:make|have) {_NAMED.replace('?P<', '?P<b_')}(?= say))(?: (?:to say|so (?:it|that it) says|say)(?: that)? (?P<text>.+))?")


# ---------- one of them ----------
@dataclass
class Item:
    id: str
    app: str                 # whatsapp, discord or email
    who: str                 # as he says it back: "Abbas Hourani"
    text: str                # every word of it
    due: str                 # ISO local time, with an offset for an elapsed wait
    made: str
    subject: str = ""        # of an email
    person: dict = field(default_factory=dict)  # a messages.Person, as it was found and said yes to
    mail: dict = field(default_factory=dict)    # the finished email, as outlook.py or web_mail.py kept it
    home: str = ""           # the computer it was set on, once two share these
    mine: bool = True        # that is this one, so it is sent from here
    ask: bool = False        # it isn't to go by itself any more: ask first
    why: str = ""            # what to say about that
    asked: int = 0
    asked_at: str = ""
    tried: str = ""          # when sending it last failed

    @property
    def at(self) -> datetime:
        return clock.read(self.due)

    def left(self, now: datetime) -> float:
        return self.at.timestamp() - now.timestamp()

    @property
    def called(self) -> str:
        return f"email to {self.who}" if self.app == "email" else f"{APPS[self.app]} message to {self.who}"


@dataclass(frozen=True)
class Receipt:
    """Keep the outcome apart from the words used to announce it."""
    at: datetime
    who: str
    result: str
    words: str
    key: object = field(default_factory=object, repr=False, compare=False)


class Marks:
    """One small file for each that has been sent, or was about to be, or was cancelled. It is made only if it isn't there, and is on the disk
    before anything is sent: neither a crash, a second Jarvis nor the other computer's news can make one go twice."""

    def __init__(self, folder: Path | None):
        self.folder, self._here = folder, {}

    def read(self, id: str) -> str:
        """ "sending", "sent", "cancelled" or ""."""
        if self.folder is None:
            return self._here.get(id, "")
        try:
            return (self.folder / id).read_text(encoding="utf-8") or "sending"
        except FileNotFoundError:
            return ""
        except OSError:
            return "sending"  # it is there, and that is what counts

    def take(self, id: str) -> bool:
        """Whether this one is ours to send, now and never again."""
        if self.folder is None:
            return self._here.setdefault(id, "") == "" and not self._here.update({id: "sending"})
        self.folder.mkdir(parents=True, exist_ok=True)
        try:
            f = os.open(self.folder / id, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            return False
        try:
            os.write(f, b"sending")
            os.fsync(f)
        finally:
            os.close(f)
        return True

    def put(self, id: str, what: str):
        if self.folder is None:
            self._here[id] = what
            return
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            (self.folder / id).write_text(what, encoding="utf-8")
        except OSError as e:
            print(f"(messages for later: the mark for one couldn't be changed: {e})")

    def let_go(self, id: str):
        """It is certain that nothing went."""
        self._here.pop(id, None)
        if self.folder is not None:
            (self.folder / id).unlink(missing_ok=True)

    def tidy(self, keep=KEEP_MARKS):
        for f in self.folder.iterdir() if self.folder and self.folder.is_dir() else []:
            try:
                if time.time() - f.stat().st_mtime > keep:
                    f.unlink()
            except OSError:
                pass


class Later:
    def __init__(self, runner, path: Path | None = None, user: str = "sir", now=clock.now):
        """runner: the ActionRunner, which holds the questions and has the mail and the messages."""
        self.runner, self.path, self.user, self.now = runner, path, user, now
        self.items: list[Item] = []
        self.marks = Marks(path.with_name(f"{path.stem}_sent") if path else None)
        self.card: dict | None = None
        # What main fills in, once there is a voice:
        self.tell = None                    # tell(text): say it, or show it on the phone when they are out
        self.listen = lambda: None          # he has just asked something: listen for the answer
        self.free = lambda: True            # nothing else is going on
        self.away = lambda: False
        self.reached = lambda: False        # though away, what he says goes to their phone
        self.reserved = lambda: False       # a short pause in telling, never in sending
        self._reporting = set()
        # And shared.py, with a second computer:
        self.linked = lambda: False
        self.where = lambda home: ""        # "your Mac", if that is where it is sent from
        self.hears = lambda home: True      # whether that computer is running and heard from
        self.changed = lambda: None         # pass a change on straight away
        self._news: list[Receipt] = []      # what he did while they were away
        self._told: set[str] = set()        # the other computer's, said to be overdue
        self._dropped: dict[str, Item] = {}
        self._gone: dict[str, Item] = {}    # what he has sent since he started
        self._recent: tuple[str, datetime] | None = None
        self._rewriting: tuple[str, datetime] | None = None
        self._since = self._ticked = clock.fixed(now())  # since when he has been running without a break
        self._lock = threading.RLock()
        self._wake, self._stop = threading.Event(), threading.Event()
        self._load()

    # ---------- what is kept ----------
    def _load(self):
        try:
            receipts = set()
            for d in json.loads(self.path.read_text(encoding="utf-8")) if self.path and self.path.exists() else []:
                item = self._from(d)
                if item.app not in APPS or not re.fullmatch(r"[0-9a-f]{1,32}", item.id) or item.id in receipts:
                    raise ValueError
                receipts.add(item.id)
                if item.at.tzinfo is not None or type(d["ask"]) is not bool or type(d["mine"]) is not bool:
                    raise ValueError
                if item.app == "imessage":
                    item.ask = True  # a restarted process can't vouch for a draft read from disk
                self.items.append(item)
        except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError, OverflowError):
            self.items.clear()  # never send a prefix of a damaged queue
            unreadable.keep(self.path, move=True, ending=".unreadable")
            self._news.append(Receipt(self.now(), "", "", f"I couldn't read my list of messages to send later, {self.user}, so any you had set won't go. Tell me again and I'll set them."))
        self.marks.tidy()

    @staticmethod
    def _from(d: dict) -> Item:
        return Item(**{k: v for k, v in d.items() if k in Item.__dataclass_fields__})

    def _save(self) -> bool:
        if not self.path:
            return True
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            new = self.path.with_suffix(".tmp")
            with open(new, "w", encoding="utf-8") as f:
                json.dump([asdict(i) for i in self.items], f, ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())
            new.replace(self.path)
            return True
        except OSError as e:
            print(f"(messages for later couldn't be saved: {e})")
            return False

    def _touch(self, item: Item | None = None):
        if item:
            self._recent = (item.id, clock.fixed(self.now()))
        self._save()
        self.changed()
        self._wake.set()

    def time(self, said: str) -> datetime | None:
        """A time as a model gives it, or as it was said."""
        return _delivery(said, self.now())

    def get(self, id: str) -> Item | None:
        return next((i for i in self.items if i.id == id), None)

    def to(self, name: str) -> list[Item]:
        """Those that are set to go to someone of this name."""
        return self._find(name, self.items)

    def snapshot(self) -> dict[str, dict]:
        """For telling what a request changed (deeds_kept.py). What was sent isn't a change: that is a deed of its own."""
        with self._lock:
            return {i.id: {k: getattr(i, k) for k in ("app", "who", "text", "subject", "due")} for i in (*self._gone.values(), *self.items)}

    def put(self, id: str, d: dict | None):
        """Put one back as it was, or take it away with None (deeds_kept.py)."""
        with self._lock:
            if self.marks.read(id) in ("sending", "sent"):
                raise ActionError("That one has gone already.")
            old = self.get(id)
            if d is None:
                if old:
                    self._take_off(old)
            else:
                item = self._from({**asdict(old or self._dropped.get(id) or self._from({**d, "id": id})), **d, "id": id})
                item.ask = item.ask or item.left(self.now()) <= 0  # its time went by meanwhile
                self.marks.let_go(id)
                self.items = [*(i for i in self.items if i.id != id), item]
            self._touch()

    def _take_off(self, item: Item, mark: bool = True):
        """It is not to go. mark: so that nothing brings it back but the user."""
        self.items = [i for i in self.items if i.id != item.id]
        self._dropped[item.id] = item
        if mark:
            self.marks.put(item.id, "cancelled")

    # ---------- on two computers (shared.py) ----------
    SHARED = ("app", "who", "text", "subject", "due", "made", "home")

    def shareable(self, me: str) -> dict[str, dict]:
        """Not the number, the address or the email it answers: only the computer that sends it needs those."""
        with self._lock:
            for i in self.items:
                if i.mine:
                    i.home = me
            return {i.id: {k: getattr(i, k) for k in self.SHARED} for i in self.items if i.app != "imessage"}

    def take_in(self, changes: dict[str, dict | None], me: str):
        """Changes made on the other computer: {id: the message, or None}."""
        with self._lock:
            for id, d in changes.items():
                if not isinstance(id, str) or not re.fullmatch(r"[0-9a-f]{1,32}", id):
                    continue  # receipt names obey the same rule as the local queue
                if d is not None and (not isinstance(d, dict) or not d or any(not isinstance(d[k], str) for k in self.SHARED if k in d)
                                      or "app" in d and d["app"] not in APPS):
                    continue
                if d and "due" in d:
                    try:
                        clock.read(d["due"])
                    except (TypeError, ValueError, OSError, OverflowError):
                        continue  # a bad time would make the whole queue unreadable on restart
                old, mark = self.get(id), self.marks.read(id)
                if (old and old.app == "imessage" or d and d.get("app") == "imessage"
                        or id in self._dropped and self._dropped[id].app == "imessage"):
                    continue  # a synced file is never approval to edit or send an Apple text
                if d and not old and not self._dropped.get(id) and not all(k in d for k in ("app", "who", "text", "due", "made", "home")):
                    continue
                if mark in ("sending", "sent"):  # nothing said there can bring it back. Its going from the list here tells the other one
                    if d and not old:
                        item = self._from({**d, "id": id})
                        self._news.append(Receipt(self.now(), item.who, "sent", f"Your {item.called} had gone already, {self.user}, before you changed it on your other computer."))
                    continue
                if d is None:
                    if old:
                        self._take_off(old, mark=False)
                    continue
                if mark:  # cancelled here, and what comes is older than that
                    continue
                known = old or self._dropped.get(id)
                if not known and d.get("home") == me:
                    continue  # a shared record alone cannot authorise a send here
                # Only a schedule change may come back to the sending computer.
                # New words or a different recipient need a new local review.
                if known and known.mine and any(k in d and d[k] != getattr(known, k) for k in self.SHARED if k != "due"):
                    continue
                item = self._from({**(asdict(known) if known else {"mine": False}), **{k: d[k] for k in self.SHARED if k in d}, "id": id})
                if old and old.due != item.due:
                    # Moving the time cannot approve a paused rewrite or a failed delivery.
                    item.asked, item.asked_at, item.tried = 0, "", ""
                if not old and item.left(self.now()) <= 0:
                    item.ask = True
                self.items = [*(i for i in self.items if i.id != id), item]
            self._save()
        self._wake.set()

    def only_mine(self):
        """The computers no longer share: the other one's are left to it."""
        with self._lock:
            self.items = [i for i in self.items if i.mine]
            self._save()

    # ---------- setting one ----------
    def add_message(self, app: str, person, text: str, at: datetime) -> str:
        """After the user's yes. person: a messages.Person."""
        return self._add(self.message(app, person, text), at)

    @staticmethod
    def message(app: str, person, text: str) -> Item:
        return Item(uuid.uuid4().hex[:12], app, person.name if person.phone or app == "discord" else person.whatsapp or person.name, str(text), "", "", person=dict(vars(person)))

    def add_email(self, at: datetime) -> str:
        """The email that is waiting for "send it", after a yes."""
        self._check(at)
        return self._add(self.email(), at)

    def email(self, offline=False) -> Item:
        outlook = self.runner.outlook
        mail = outlook.keep_offline() if offline and hasattr(outlook, "keep_offline") else outlook.keep_for_later()
        self.runner.left_by_hand()
        return Item(uuid.uuid4().hex[:12], "email", mail["to"], mail["body"], "", "", subject=mail["subject"], mail=mail)

    def _check(self, at: datetime):
        now = self.now()
        if clock.local(at).timestamp() <= now.timestamp():
            raise ActionError(f"That time has gone by already, {self.user}, so nothing is set. When should it go?")
        if clock.elapsed(clock.local(at), now) > FURTHEST:
            raise ActionError("A year ahead is as far as I can set a message.")

    def _add(self, item: Item, at: datetime) -> str:
        now = self.now()
        self._check(at)
        with self._lock:
            old = self._replaced(item)
            same = next((i for i in self.items if i is not old and (i.app, i.who, i.text) == (item.app, item.who, item.text) and i.left(clock.local(at)) == 0), None)
            if same and item.app != "email":
                return f"I have that one already, {self.user}: it goes to {same.who} {say(at, now)}."
            if len(self.items) >= MOST:
                raise ActionError(f"There are {MOST} waiting to go already. Cancel one first.")
            item.due, item.made = at.isoformat(), now.isoformat()
            alone, before = not self.items, list(self.items)
            self.items = [*(i for i in self.items if i is not old), item]
            if not self._save():
                self.items = before
                raise ActionError("I couldn't write that down, so it isn't set and won't go.")
            if old:
                self._take_off(old)
            self._rewriting = None
            self._touch(item)
        if item.app == "discord":
            return f"Very well, {self.user}. {_cap(say(at, now))} I'll offer to put it in your chat with {item.who}. Discord doesn't let me press send, so that Enter is yours."
        return f"Very well, {self.user}. It goes to {item.who} {say(at, now)}." + (
            " This computer has to be on then. If it isn't, I'll ask you before sending it late." if alone else "")

    def _replaced(self, new: Item | None, app: str = "") -> Item | None:
        """The one whose words were being changed, if `new` is what came of that."""
        if new and new.app == "email":
            same = next((i for i in self.items if i.mail.get("kept") and i.mail["kept"] == new.mail.get("kept")), None)
            if same:
                return same
        old = self.get(self._rewriting[0]) if self._rewriting and clock.elapsed(self.now(), self._rewriting[1]) < REWRITING else None
        return old if old and old.app == (new.app if new else app) and (not new or old.who == new.who) else None

    def went(self, app: str, who: str = ""):
        """Something was sent straight away: if it is what one set for later became, that one is done with."""
        with self._lock:
            old = self._replaced(None, app)
            if old and (not who or old.who == who):
                self._take_off(old)
                self._rewriting = None
                self._touch()

    # ---------- sending ----------
    def _interrupted(self, now: datetime) -> bool:
        # A flight can jump past an approved local send time in just one tick.
        # Keep the usual fresh yes for missed times, even across a clock change.
        wall = now.replace(tzinfo=None) - self._ticked.replace(tzinfo=None)
        return abs(wall) > SLEPT or abs(clock.elapsed(now, self._ticked)) > SLEPT

    def tick(self):
        """Called often, also while something is being sent, to know since when he has been running without a break."""
        now = clock.fixed(self.now())
        if self._interrupted(now):
            self._since = now
        self._ticked = now

    def _claim(self, item: Item, by_itself: bool) -> Item | None:
        """The item, marked as being sent, if it is still to go. by_itself: nobody has just said yes, so it has to be its time."""
        with self._lock:
            current = self.get(item.id)
            if not current or not current.mine:
                return None
            if current != item:
                return None
            item = current
            if by_itself and (item.ask or item.left(self.now()) > 0 or item.left(self._since) < 0):
                return None
            try:
                return item if self.marks.take(item.id) else None
            except OSError as e:
                raise NotSent(f"I can't write to my own folder. {failures.caught(e)}") from e

    def _go(self, item: Item) -> str:
        """Send it, whose mark is set. Returns how far it got: "read", "delivered", "sent", "waiting", "failed", or "" for not known. Raises NotSent."""
        if item.app == "email":
            mail = self.runner.outlook
            if mail is None or not hasattr(mail, "send_kept"):
                raise NotSent("Email is switched off in my settings.", again=False)
            return mail.send_kept(item.mail)
        through = self.runner.messages
        if item.app == "imessage":
            if not through or not through.imessage:
                raise NotSent("I need Messages on your Mac.", again=False)
            if self.runner._locked():
                raise NotSent("The Mac is locked.", again=False)
            try:
                person = through.as_person(item.person)
                found = through.contacts.apple(person.name)
                through._same_apple_contact(person)
                return through.imessage.send(person.phone, item.text, ready=lambda: (
                    not self.runner._locked() and through.contacts.apple(person.name) == found))
            except ActionError as exc:
                raise NotSent(str(exc), again=False) from exc
        if through is None or through.whatsapp is None:
            raise NotSent("WhatsApp messages are switched off in my settings.", again=False)
        return through.send_kept(item.person, item.text)

    def _send(self, item: Item, by_itself: bool = True) -> str | None:
        """Send one, once. What to say about it, or None if it wasn't to go after all. Raises NotSent."""
        item = self._claim(item, by_itself)
        if item is None:
            return None
        try:
            got = self._go(item)
        except NotSent:
            self.marks.let_go(item.id)
            raise
        except Exception as e:  # it may have gone
            print(f"[later] {e.__class__.__name__}: {e}")
            got = ""
        self.marks.put(item.id, "sent")
        with self._lock:
            self.items = [i for i in self.items if i.id != item.id]
            self._gone[item.id] = item
            self._touch()
        return self.report(item, got, by_itself)

    def report(self, item: Item, got: str, by_itself: bool) -> str:
        """Note the result and hold the receipt while nobody is here to hear it."""
        if got in ("read", "delivered", "sent", "waiting"):
            self.runner.deeds.did(f"sent {item.who} {'an email' if item.app == 'email' else f'a message on {APPS[item.app]}'} you had set for later",
                                  why="it has gone, though I can write another to put it right", alone=by_itself)
        said = self._came(item, got)
        if by_itself:
            with self._lock:
                self._news.append(Receipt(self.now(), item.who, got, said))
        return said

    def _came(self, item: Item, got: str) -> str:
        what = f"Your {item.called}"
        if got == "waiting":
            return f"{what} is on its way, {self.user}, but hasn't left yet. It goes by itself once there's a connection, so don't send it again."
        if got == "failed":
            return f"{APPS[item.app]} says it couldn't send your message to {item.who}, {self.user}. It's in your chat with them, marked as not sent."
        if not got:
            return f"I tried to send your {item.called}, {self.user}, but I can't tell whether it went. I won't try again, so please check {'Sent Items' if item.app == 'email' else APPS[item.app]}."
        return f"{what} has gone, {self.user}."

    def step(self) -> bool:
        """Whatever is due now. Returns whether something is waiting for a better moment."""
        self.tick()
        held = False
        now = self.now()
        settled = not self.linked() or clock.elapsed(now, self._since) >= SETTLE
        for item in sorted(self.items, key=lambda i: i.at.timestamp()):
            now = self.now()
            if item.mine and self.marks.read(item.id):  # cut off half-way, by a crash or a power cut
                with self._lock:
                    self.items = [i for i in self.items if i.id != item.id]
                    self._touch()
                    self._news.append(Receipt(now, item.who, "", self._came(item, "")))
                continue
            if item.left(now) > 0:
                continue
            if clock.elapsed(now, item.at) > KEEP:
                with self._lock:
                    self._take_off(item)
                    self._touch()
                continue
            if not settled:
                held = True
                continue
            if not item.mine:
                self._overdue_there(item, now)
                continue
            if item.app == "discord" or item.ask or item.left(self._since) < 0 or clock.elapsed(now, item.at) > LATE_OK:
                held |= self._ask_about(item, now)
                continue
            if item.tried and clock.elapsed(now, datetime.fromisoformat(item.tried)) < TRY_AGAIN:
                held = True
                continue
            try:
                self._send(item)
            except NotSent as e:
                held = True
                with self._lock:
                    item.tried, item.why, item.ask = clock.fixed(self.now()).isoformat(), str(e), item.ask or not e.again
                    self._save()
                print(f"[later] not sent: {e}")
                continue
        self._tell_news()
        return held or bool(self._news)

    def pending_results(self, since: float):
        """Only names and outcomes. A missed time still needs a separate, explicit yes."""
        with self._lock:
            now = self.now()
            slept = self._interrupted(now)  # a return can beat the first tick after waking
            found = [(r.key, r.result, r.who) for r in self._news if r.who and r.at.timestamp() >= since]
            for item in self.items:
                if not item.mine or item.left(now) > 0 or item.at.timestamp() < since or item.asked or item.asked_at:
                    continue
                if item.ask or item.app == "discord" or item.left(self._since) < 0 or clock.elapsed(now, item.at) > LATE_OK or (slept and item.left(now) < 0):
                    if item.id not in self._told:
                        found.append((item.id, "missed", item.who))
                elif item.tried:
                    found.append((item.id, "waiting", item.who))
            return found

    def welcomed(self, keys):
        """Only a receipt can be finished here. Leave every unsent item and its ask time alone."""
        with self._lock:
            self._news = [r for r in self._news if r.key not in keys]

    def _tell_news(self):
        """How it went: aloud, on their phone when they are out, or else once they are back."""
        if not self._news or self.tell is None or self.reserved() or (self.away() and not self.reached()):
            return
        with self._lock:
            news = [r for r in self._news if r.key not in self._reporting]
            self._news = [r for r in self._news if r.key in self._reporting]
        if news:
            self.tell(" ".join(r.words for r in news))

    def _overdue_there(self, item: Item, now: datetime):
        """One the other computer was to send. It alone does so, or asks, but the user should know when it seems to be off."""
        if item.id in self._told or clock.elapsed(now, item.at) < LATE_OK / 3 or self.hears(item.home) or self.tell is None or self.reserved() or (self.away() and not self.reached()):
            return
        self._told.add(item.id)
        self.tell(f"Your {item.called} was to go {_was(item.at, now)} from {self.where(item.home) or 'your other computer'}, {self.user}, and I can't reach that one, "
                  "so I can't tell whether it went. If it wasn't running, I'll ask you there once it is.")

    def _ask_about(self, item: Item, now: datetime) -> bool:
        """It didn't go at its time: read it out and ask. Returns whether that is still to be done."""
        if item.asked >= ASKS or item.asked_at and clock.elapsed(now, datetime.fromisoformat(item.asked_at)) < ASK_AGAIN:
            return False
        if item.app == "imessage" and (self.runner._locked() or not self.runner.messages):
            return True
        if self.reserved() or item.id in self._reporting:
            return True
        if self.tell and self.away() and self.reached() and item.id not in self._told:
            self._told.add(item.id)
            self.tell(f"{self._why(item, now)} I'll ask you about it when you're back.")
        if self.tell is None or self.away() or not self.free() or self.runner.awaiting():
            return True
        with self._lock:
            if self.get(item.id) is not item:
                return False
            item.asked, item.asked_at = item.asked + 1, clock.fixed(now).isoformat()
            self._save()
            reviewed = Item(**asdict(item))
        lead = self._why(reviewed, now)
        question = f"{lead} {self._read_out(reviewed)} " + ("Shall I put it in the chat?" if item.app == "discord" else "Shall I send it now?")
        question = self.runner._ask(question, lambda: self.send_now(item.id, reviewed),
                                    going=Going(APPS[item.app], (item.who,), own_words(item.text), item.subject, names=None if item.app == "email" else ()),
                                    about=self.about_one(item, now=True), sending=True,
                         leaving=None if item.app == "discord" else lambda: Leaving(item.who, item.subject or item.text, APPS[item.app]))
        p = self.runner.pending
        p.keep, p.refused, p.later = (lambda at: self._move(item, at)), (lambda: self._refused(item.id, reviewed)), item.id
        if item.app == "imessage":
            p.keep = lambda at: self._on("move", [item], at)
            p.refused = lambda: "It hasn't gone. I'll leave it waiting."
            self._protect([item])
        else:
            self.runner.bind_message()
        self.tell(question)
        if self.runner.pending is p:
            p.expires = time.time() + self.runner.confirm_seconds  # from when he has finished saying it
            self.listen()
        return False

    def _why(self, item: Item, now: datetime) -> str:
        what, was = f"Your {item.called}", _was(item.at, now)
        if item.app == "discord":
            return f"{what} was for {was.removeprefix('at ')}, {self.user}."
        if item.left(self._since) < 0 and not item.why:
            return f"I wasn't running {was}, {self.user}, so your {item.called} hasn't gone."
        if item.why:
            return f"{what} was to go {was}, {self.user}, but it hasn't. {item.why}"
        return f"{what} was to go {was}, {self.user}, and it hasn't."

    @staticmethod
    def _read_out(item: Item) -> str:
        words = " ".join(item.text.split())
        if item.app == "imessage":
            from .messages import spell_phone
            number = spell_phone(item.person.get("phone", ""))
            if without_secrets(words) != words:
                return "I left out a private text."
            return f'To {item.who} at {number} on Messages: "{words}".'
        if item.app == "email" and len(words.split()) > 60:
            words = " ".join(words.split()[:40]) + "..."
        return f"It's about {item.subject}. It says: \"{words}\"" if item.subject else f"It says: \"{words}\""

    def _refused(self, id: str, reviewed=None) -> str:
        with self._lock:
            item = self.get(id)
            if reviewed and item != reviewed:
                return "That message changed, so I've left it alone."
            if item:
                self._take_off(item)
                self._touch()
        return f"Very well, {self.user}. It won't go."

    def send_now(self, id: str, reviewed=None) -> str:
        """The user has just said yes to it."""
        item = self.get(id)
        if not item:
            return f"That one isn't waiting any more, {self.user}."
        if reviewed and item != reviewed:
            return "That message changed, so I haven't sent it. Ask me again."
        if item.app == "discord":
            through = self.runner.messages
            if not through or not through.discord:
                raise ActionError("Discord messages are switched off in my settings.")
            said = through._discord(through.as_person(item.person), item.text)[1]
            p = self.runner.pending
            if p and p.question == said:  # it is in the box, or he asked which one: from here on it is an ordinary message
                self._refused(id)
            return said
        try:
            return self._send(reviewed or item, by_itself=False) or "That message changed or is no longer waiting."
        except NotSent as e:
            with self._lock:
                item.ask, item.why = True, str(e)
                self._save()
            raise ActionError(f"{e} It hasn't gone, and it's still in my list: say “send the message to {item.who} now” to try again.") from e

    # ---------- told about elsewhere ----------
    def about_one(self, item: Item, now: bool = False) -> str:
        """For the planner, when the user changes it."""
        kind = f"An email to {item.who}, subject \"{item.subject}\"" if item.app == "email" else f"A {APPS[item.app]} message to {item.who}"
        how = "email_draft's target" if item.app == "email" else "the message action's subject"
        return f"{kind}, not sent yet, " + ("which was set for a time that has gone by" if now else
                                            f"set to go at {item.at:%Y-%m-%dT%H:%M} (keep that time in {how}, unless they change it)") + f", saying: {item.text}"

    def about(self) -> str:
        """For the prompts."""
        if not self.items:
            return ""
        return "Messages set to go later by themselves (send_later sees to these): " + "; ".join(
            f"{i.called}, {i.at:%Y-%m-%dT%H:%M}" for i in sorted(self.items, key=lambda i: i.at.timestamp())[:15]) + "."

    # ---------- by voice ----------
    def handle(self, text: str) -> str | None:
        """What to say if `text` is about messages that are set to go later, else None. A name nobody set one for is left to others."""
        self.card = self.redo = None
        t = _TAIL.sub("", _LEAD.sub("", digits(tidy(text.replace("e-mail", "email")))))
        p = self.runner.pending if self.runner.awaiting() and not self.runner.pending.parked else None
        recent = self.get(self._recent[0]) if self._recent and clock.elapsed(self.now(), self._recent[1]) < TALKING and not p else None
        said = self._manage(t, text, p, recent)
        if said is None and not p:
            self._recent = None
        return said

    redo: str | None = None  # what a model is to change, when `handle` came upon that (brain.py)

    def _manage(self, t: str, text: str, p, recent: Item | None) -> str | None:
        if RECURS.search(t):
            return None
        if _LIST.fullmatch(t):
            return self._listed(self._sorted(re.search(_THING, t)))
        for verb, rx in (("when", _WHEN_GO), ("says", _SAYS), ("now", _NOW), ("cancel", _CANCEL), ("by", _BY), ("move", _MOVE), ("words", _WORDS)):
            m = rx.fullmatch(t)
            if not m or m.groupdict().get("it") and t.startswith("stop"):
                continue
            who, new = self._who(m), None
            if verb == "move":  # "to Abbas Hourani to 8": the longest end of it that is a time
                rest = f"{who}{m['new']}".split() if m["who"] else m["new"].split()
                k = next((k for k in range(1 if m["who"] else 0, len(rest)) if (new := _delivery(" ".join(rest[k:]), self.now()))), None)
                if k is None:
                    continue
                who = " ".join(rest[:k]) if m["who"] else who
            named = who or m.groupdict().get("sort") or m.groupdict().get("b_sort") or m.groupdict().get("it")
            if not named and not recent and (verb in ("says", "now") or verb == "cancel" and not re.match("cancel|unschedule|call off", t)):
                continue  # "read my messages" and "delete the email" are about others
            found, plain = self._meant(m, recent, who)
            if not found and not plain:
                continue
            if p and found and any(i.who.split()[0].lower() in f"{p.question} {p.about}".lower() for i in found):
                return None  # it is about the one he is asking about
            if verb == "by":
                new = (span(m["by"]), bool(re.search(r"earlier|forward", f"{m['how'] or ''} {t.split(' by ')[0]}")) and not t.startswith("push"))
            elif verb == "words":
                new = _as_said(m["text"] or "", text)
            if not found:
                return f"There's nothing like that waiting to go, {self.user}." if self.items else f"There's nothing waiting to go, {self.user}."
            return self._on(verb, found, new, every=bool(m.groupdict().get("all")) or bool(re.search(r"(?:messages|texts|whatsapps|emails|e mails|mails|dms)\b", t)) and not self._who(m))
        m = _NO_MAKE.fullmatch(t) if recent else None
        at = _delivery(m["new"], self.now()) if m else None
        return self._on("move", [recent], at) if at else None

    @staticmethod
    def _who(m: re.Match) -> str:
        g = m.groupdict()
        return next((g[k] for k in ("who", "whose", "b_who", "b_whose") if g.get(k)), "") or ""

    def _sorted(self, thing) -> list[Item]:
        kind = thing[0] if thing else ""
        return [i for i in self.items if ("mail" not in kind or i.app == "email") and ("whatsapp" not in kind or i.app == "whatsapp") and ("discord" not in kind or i.app == "discord")]

    def _meant(self, m: re.Match, recent: Item | None, who: str) -> tuple[list[Item], bool]:
        """Those a command names, and whether it is plainly about messages for later, even if there are none like it."""
        g = m.groupdict()
        if g.get("it"):
            return ([recent] if recent else []), False
        thing = g.get("thing") or g.get("thing2") or g.get("b_thing") or g.get("b_thing2") or ""
        sort = g.get("sort") or g.get("b_sort")
        among = self._sorted(re.match(".+", thing))
        if who:
            who = re.sub(r"^(?:the|my) ", "", who)
            found = self._find(who, among)
            if not found:  # "the message for tomorrow morning"
                found = [i for i in among if (at := _delivery(who, self.now())) and at.date() == i.at.date()] if re.search(r"day\b|tomorrow|tonight|\d", who) else []
            return found, bool(sort)
        if recent and not sort and not re.search(r"s$", thing):
            return [recent], False
        return (among, True) if sort or len(among) == 1 or thing.endswith("s") and among else ([], bool(sort))

    @staticmethod
    def _find(name: str, among: list[Item]) -> list[Item]:
        from .arabic_names import arabic
        from .messages import _fold, _words, same_contact

        # A scheduled message can go immediately. A search spelling alone must not select it.
        if arabic(name):
            return [i for i in among if same_contact(i.who, name) or same_contact(str(i.person.get("name", "")), name)]
        want = _words(name)
        if not want:
            return [i for i in among if _fold(name) and _fold(name) in _fold(i.who)]
        return [i for i in among if set(want) <= set(_words(i.who)) | set(_words(str(i.person.get("name", ""))))]

    def _protect(self, found):
        snapshots = [asdict(i) for i in found]
        self.runner.messages.protect_apple(lambda: all(
            self.get(i.id) is i and asdict(i) == before and not self.marks.read(i.id)
            for i, before in zip(found, snapshots)))

    def _on(self, verb: str, found: list[Item], new=None, every: bool = False, *, approved=False) -> str | None:
        self.runner.moved_on()
        if verb == "when":
            return self._listed(found)
        if len(found) > 1 and not (every and verb == "cancel"):
            return self._which(verb, found, new)
        if not approved and verb in ("cancel", "now", "move", "by") and any(i.app == "imessage" for i in found):
            if not self.runner.messages or not self.runner.messages.apple_source():
                return "Please ask again with the computer unlocked."
            item = found[0]
            if verb == "by":
                length, earlier = new
                new, verb = clock.fixed(item.at, -length if earlier else length), "move"
            what = "cancel" if verb == "cancel" else "send now" if verb == "now" else f"reschedule for {say(new, self.now())}"
            question = " ".join(self._read_out(i) for i in found) + f" Shall I {what}?"
            leaving = (lambda: Leaving(item.who, item.text, "Messages")) if verb == "now" else None
            self.runner._ask(question, lambda: self._on(verb, found, new, every, approved=True), leaving=leaving)
            self._protect(found)
            return question
        if verb == "cancel":
            return self._cancel(found)
        item = found[0]
        if verb == "says":
            self._recent = (item.id, clock.fixed(self.now()))
            return f"To {item.who}, {self._time(item)}. {self._read_out(item)}"
        if self.marks.read(item.id):
            return f"That one is going right now, {self.user}, so it's too late to change."
        if verb == "by":
            length, earlier = new
            at = clock.fixed(item.at, -length if earlier else length)
            return self._move(item, at)
        if verb == "move":
            return self._move(item, new)
        if verb == "now":
            return self._now(item)
        return self._reword(item, new or "")

    def _which(self, verb: str, found: list[Item], new) -> str:
        from .messages import pick_person

        now = self.now()
        names = [f"{i.who} {say(i.at, now) if i.left(now) > 0 else _was(i.at, now)}" for i in found]
        if len({i.who for i in found}) == 1:
            names = [n.removeprefix(f"{found[0].who} ") for n in names]

        reviewed = [asdict(i) for i in found]

        def choose(selected):
            if any(self.get(i.id) is not i or asdict(i) != before for i, before in zip(found, reviewed)):
                return "The list changed. Please ask again."
            if selected is None:
                return self._on("cancel", found, every=True)
            item = found[selected]
            return self._on(verb, [item], new) or f"Say that once more with the name, {self.user}: change the email to {item.who} to say, and so on."

        def answer(said: str):
            n = pick_person(said, names)
            if n is None:
                at = _delivery(normalize(said), now)
                matches = [k for k, i in enumerate(found) if at and i.left(clock.local(at)) == 0]
                n = matches[0] if len(matches) == 1 else None
            both = verb == "cancel" and re.fullmatch(r"(?:both|all|all of them|both of them|every one)", normalize(said))
            if both or n is not None:
                return lambda: choose(None if both else n)

        question = f"Which one, {self.user}: {', '.join(names[:-1][:4])} or {names[-1]}?"
        self.runner._ask(question, None)
        self.runner.bind_message()
        self.runner.pending.answer, self.runner.pending.needs = answer, True
        return question

    def _time(self, item: Item) -> str:
        now = self.now()
        return say(item.at, now) if item.left(now) > 0 else f"which was to go {_was(item.at, now)}"

    def _there(self, item: Item) -> str:
        """What to add when it is the other computer that sends it, and may not hear of this in time."""
        if item.mine:
            return ""
        where = self.where(item.home) or "your other computer"
        if not self.hears(item.home):
            return f" It's set on {where}, though, which I can't reach just now. If that one is on, it may still go by itself, so tell me there too."
        return f" {_cap(where)} sends it, and may only hear of this in a few seconds, so check that it hasn't gone." if clock.elapsed(item.at, self.now()) < CLOSE else ""

    def _cancel(self, found: list[Item]) -> str:
        with self._lock:
            going = [i for i in found if self.marks.read(i.id)]
            found = [i for i in found if i not in going and self.get(i.id)]
            for i in found:
                self._take_off(i)
            self._touch()
        if not found:
            return f"It's too late for that, {self.user}: it's going right now."
        warn = next((w for w in map(self._there, found) if w), "")
        kept = " The email itself is still in your Drafts." if any(i.mail.get("kept") for i in found) else ""
        said = f"Cancelled, {self.user}. Your {found[0].called} won't go." if len(found) == 1 else f"All {len(found)} are cancelled, {self.user}. None of them will go."
        return said + (warn or kept) + (" One was going already, though." if going else "")

    def _move(self, item: Item, at: datetime) -> str:
        self._check(at)
        with self._lock:
            if self.get(item.id) is not item or self.marks.read(item.id):
                return f"That one isn't waiting any more, {self.user}."
            warn = self._there(item)
            item.due, item.ask, item.why, item.asked, item.asked_at, item.tried = at.isoformat(), False, "", 0, "", ""
            self._touch(item)
        return f"Changed, {self.user}. It goes to {item.who} {say(at, self.now())} now.{warn}" if item.app != "discord" else \
            f"Changed, {self.user}. I'll offer to put it in your chat with {item.who} {say(at, self.now())}.{warn}"

    def _now(self, item: Item) -> str:
        if item.mine:
            return self.send_now(item.id, Item(**asdict(item)))
        where = self.where(item.home) or "your other computer"
        if not self.hears(item.home):
            return f"That one is set on {where}, {self.user}, and I can't reach it just now, so I've left it."
        with self._lock:
            item.due = self.now().replace(microsecond=0).isoformat()
            self._touch(item)
        return f"I've told {where} to send it now, {self.user}."

    def _reword(self, item: Item, new: str) -> str | None:
        """New words need a new yes. Until then the old ones don't go by themselves."""
        if not item.mine:
            return f"That one is set on {self.where(item.home) or 'your other computer'}, {self.user}, so change what it says there. I can move it or cancel it from here."
        if not new and item.app == "email":
            return f"Tell me what it should say, {self.user}, like: change the email to {item.who} to say that Thursday works."
        if not new:
            question = f"What should it say instead, {self.user}?"
            self.runner._ask(question, None)
            self.runner.bind_message()
            self.runner.pending.answer, self.runner.pending.needs = (lambda said: lambda: self._reword(item, said.strip())), True
            return question
        words = new[:1].upper() + new[1:]
        self.rewording(item.id)
        if item.app == "email":
            self.redo = self.about_one(item, now=item.left(self.now()) <= 0)  # for a model
            return None
        through = self.runner.messages
        if through is None:
            raise ActionError("Sending messages is switched off in my settings.")
        person = through.as_person(item.person)
        return through._to(item.app, person, timed(words, datetime.fromisoformat(item.due) if item.left(self.now()) > 0 else None))[1]

    def rewording(self, id: str):
        """Its words are being changed: whatever comes of that takes its place."""
        item = self.get(id)
        if not item:
            return
        if item.app == "email":
            self.runner.outlook.take_back(item.mail)
        with self._lock:
            item.ask, item.why = True, "You were changing what it says."
            self._rewriting = (id, clock.fixed(self.now()))
            self._save()

    def _listed(self, found: list[Item]) -> str:
        if not found:
            return f"Nothing is waiting to go, {self.user}."
        found, now = sorted(found, key=lambda i: i.at.timestamp()), self.now()
        there = lambda i: f", from {self.where(i.home)}" if not i.mine and self.where(i.home) else ""
        if len(found) == 1:
            self._recent = (found[0].id, now)
            i = found[0]
            state = f"is set to go {say(i.at, now)}{there(i)}" if i.left(now) > 0 else f"was to go {_was(i.at, now)}{there(i)}, and hasn't as far as I know"
            return f"Your {i.called} {state}, {self.user}. {self._read_out(i)}"
        when_ = lambda i: say(i.at, now) if i.left(now) > 0 else f"was for {_was(i.at, now).removeprefix('at ')} and hasn't gone"
        self.card = {"title": "Waiting to go", "text": "\n".join(f"- **{i.who}** ({APPS[i.app]}), {when_(i)}{there(i)}: {i.subject + ': ' if i.subject else ''}{' '.join(i.text.split())[:160]}" for i in found)}
        listed = "; ".join(f"{i.who} {'by email' if i.app == 'email' else f'on {APPS[i.app]}'}, {when_(i)}" for i in found[:4])
        return f"{len(found)} are waiting, {self.user}: {listed}{f'; and {len(found) - 4} more' if len(found) > 4 else ''}."

    def act(self, do: str, who: str = "", when_: str = "", text: str = "") -> str:
        """The `send_later` action. Raises ActionError."""
        self.card, do = None, do.strip().lower() or "list"
        found = self._find(who, self.items) if who.strip() else list(self.items)
        if do == "list":
            return self._listed(found)
        if not found:
            raise ActionError(f"There's nothing waiting to go{f' to {who}' if who.strip() else ''}.")
        if do in ("cancel", "now"):
            return self._on(do, found, every=who.strip().lower() in ("all", "everyone", "everything")) or ""
        if do != "change":
            raise ActionError("I didn't catch what to do about that message.")
        at = _delivery(when_, self.now()) if when_.strip() else None
        if when_.strip() and not at:
            raise ActionError("I didn't catch when it should go instead, or that time has gone by.")
        if text.strip():
            if at and len(found) == 1 and found[0].app == "imessage":
                raise ActionError("Change the words and time of a Messages draft one at a time.")
            if len(found) == 1 and found[0].app == "email":
                raise ActionError(f"To change what that email says, tell me: change the email to {found[0].who} to say, and then the words.")
            if at and len(found) == 1 and found[0].mine:
                self._move(found[0], at)
            return self._on("words", found, text.strip()) or ""
        if not at:
            raise ActionError("I didn't catch what to change about it.")
        return self._on("move", found, at) or ""

    # ---------- running ----------
    def run(self, settle: float = 20):
        """Look after them for ever, on a thread of its own. settle: seconds after he starts, for his greeting to be over."""
        threading.Thread(target=self._keep_ticking, name="later ticks", daemon=True).start()
        if self._stop.wait(settle):
            return
        while not self._stop.is_set():
            self._wake.clear()
            held = False
            try:
                held = self.step()
            except Exception as e:
                print(f"[later] {e.__class__.__name__}: {e}")
            now = self.now()
            nxt = min((i.at for i in list(self.items) if i.left(now) > 0), key=datetime.timestamp, default=None)
            wait = 20.0 if nxt is None else min(20.0, max(0.05, clock.elapsed(nxt, now).total_seconds()))
            self._wake.wait(min(wait, 3.0) if held else wait)

    def _keep_ticking(self):
        while not self._stop.wait(10):
            self.tick()

    def close(self):
        self._stop.set()
        self._wake.set()


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def _as_said(words: str, text: str) -> str:
    """The tidied `words` as they were in `text`, with its capitals and punctuation, and with "seven" not made 7."""
    m = re.search(r"\b(?:to say|says|say)(?:,? that)?[:,]? +(.+)", text.replace("’", "'"), re.I | re.S) if words else None
    return re.sub(r"(?:[, ]+(?:please|jarvis|sir|for me|thanks|thank you))+[.!]*$", "", m[1], flags=re.I).strip().rstrip(".") if m else words


def make_later(cfg, runner, keep: bool = True) -> Later | None:
    """From config.yaml's `send_later:` section; on when it's missing. None when switched off."""
    if not (cfg.raw.get("send_later") or {}).get("enabled", True):
        return None
    folder = cfg.path(cfg.codex.get("workspace", "./workspace"))
    return Later(runner, folder / ".jarvis_later.json" if keep else None, user=cfg.raw.get("user_name", "sir"))
