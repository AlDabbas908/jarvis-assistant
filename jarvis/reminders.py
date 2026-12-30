"""Timers, alarms and reminders, kept on this PC (and the user's other one, see shared.py): "set a timer for ten minutes", "remind me to
call mum at six", "wake me up at 7". Set and answered with no model call, spoken when due.

They are saved to a file, so one that comes due while Jarvis is closed is mentioned the next
time he starts. Anything phrased in a way this doesn't follow ("the second Tuesday in March")
is left to the model, which has a `reminder` action of its own (see actions/runner.py).
"""
from __future__ import annotations

import json
import re
import threading
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from . import arabic_names, clock as times, unreadable
from .request_words import after_preface, pattern
from .commands import ONE_MORE
from .conversation import hidden
from .personality import normalize
from .places import PLACE, WORDS, place_of
from .conversation import unkept
from .wake_up import described, film, is_film

_ONES = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
    "sixteen seventeen eighteen nineteen".split())}
_TENS = {w: 10 * i for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
_NUM = r"(?:\d+(?:\.\d+)?|" + "|".join([*_ONES, *_TENS]) + r"|a couple of|an|a)(?: (?:" + "|".join(list(_ONES)[1:10]) + r"))?"
_UNIT = r"(?:seconds?|secs?|minutes?|mins?|hours?|hrs?)"
_SPAN = rf"(?:half an hour|{_NUM} {_UNIT}(?: and a half)?(?:(?: and)? {_NUM} {_UNIT})?)"
_CLOCK = (r"(?:(?:half past|quarter past|quarter to) \d{1,2}|\d{1,2}(?:[: ]\d{2})?|noon|midday|midnight)"
          r"(?: ?(?:am|pm|o'clock))?")
_WEEKDAYS = "monday tuesday wednesday thursday friday saturday sunday".split()
_DAY = (r"(?:today|tonight|tomorrow(?: morning| afternoon| evening| night)?|this (?:morning|afternoon|evening)|"
        rf"(?:on |this )?(?:{'|'.join(_WEEKDAYS)})(?: morning| afternoon| evening| night)?)")
_MONTHS = "january february march april may june july august september october november december".split()
_NTH = r"\d{1,2}(?:st|nd|rd|th)"
_DATE = (rf"(?:on )?(?:the )?(?:{_NTH}(?: of)?(?: (?:{'|'.join(_MONTHS)}))?|\d{{1,2}} (?:of )?(?:{'|'.join(_MONTHS)})|"
         rf"(?:{'|'.join(_MONTHS)}) (?:the )?\d{{1,2}}(?:st|nd|rd|th)?)\b(?: (?:morning|afternoon|evening|night)\b)?")
_WHEN = rf"(?:in {_SPAN}|(?:{_DAY} )?at {_CLOCK}(?: {_DAY})?|{_DAY}|{_DATE}(?: at {_CLOCK})?|at {_CLOCK} {_DATE})"
# Where a reminder is wanted. It is given on whichever of these the user is at (shared.py, phone_alerts.py), so there is nothing to choose.
_WHERE = r" on (?:my |the )?(?:other )?(?:i?phone|mac(?: ?book)?(?: air| pro)?|(?:windows )?pc|computer|laptop)"
# Dates this file doesn't work out. If one is left in what to remind about, the model decides.
_OTHER_DATES = re.compile(r"\b((on|next|this|every|each) \w*(day|week|month|weekend|year)s?|(mon|tues|wednes|thurs|fri|satur|sun)day|(?:on|by|until|till|from|before|after) (?:the )?\d{1,2}(?:st|nd|rd|th)|"
                          r"january|february|march|april|june|july|august|september|october|november|december|"
                          r"daily|weekly|every(?! page\b)|(?:next|last|each)$|at \d.*|in \d+ .*|weekend|days?|weeks?|months?|years?)\b")


@dataclass
class Reminder:
    due: str          # ISO local time, or the fixed label for a place reminder
    kind: str         # timer, alarm or reminder, or one another part of Jarvis looks after (see speak)
    what: str = ""    # "call your mum", or a timer's name ("pasta")

    instant: str = field(default="", kw_only=True, compare=False)  # with offset for a wait or a specified moment
    # Coming adds its recurrence as the fourth positional argument.
    private: bool = field(default=False, kw_only=True)  # stays here, even across a restart
    restored: bool = field(default=False, kw_only=True)

    def spoken(self, text):
        return unkept(text) if self.restored else text

    @classmethod
    def timed(cls, at: datetime, kind: str, what: str = "", *, restored: bool = False, private: bool = False) -> Reminder:
        if not at.tzinfo and at.fold:
            at = times.fixed(at)  # ISO without an offset loses the second occurrence
        return cls(at.replace(tzinfo=None).isoformat(), kind, what, restored=restored, private=private, instant=at.isoformat() if at.tzinfo else "")

    @property
    def place(self) -> str:
        return self.due if self.kind == "place" else ""

    @property
    def at(self) -> datetime | None:
        return None if self.place else times.read(self.instant or self.due)

    def order(self) -> float:
        return self.at.timestamp() if not self.place else float("inf")

    def queued(self) -> Reminder:
        return self


@dataclass
class _Wait(Reminder):
    """The parser's forward-looking clock label can be ambiguous when an hour repeats.
    Queue the instant instead, even when its local clock reading looks earlier."""
    @property
    def at(self) -> datetime:
        return datetime.fromisoformat(self.due)

    def queued(self) -> Reminder:
        return Reminder.timed(datetime.fromisoformat(self.instant), self.kind, self.what, private=self.private, restored=self.restored)


def _wait(now: datetime, length: timedelta, kind: str, what: str = "") -> Reminder | None:
    if not length:
        return None
    end = times.fixed(now, length)
    label = times.local(end)
    if label <= now:
        return _Wait((now + length).isoformat(), kind, what, instant=end.isoformat())
    return Reminder.timed(end, kind, what)


# "To do that", "to call him": what it is about was said before, so these words alone would remind nobody of anything.
_WHICH = re.compile(r"(?:do|finish|start|answer|reply to|call|ring|text|email|message|ask|tell|send|buy|get|bring|take|pay|check|read|sort|fix|about) (?:that|it|this|those|these|them|him|her|that one|this one|the same)")


def tidy(text: str) -> str:
    """Lower case, digits for clock times, no "Jarvis" or politeness around it."""
    t = text.strip().lower().replace("’", "'")
    t = re.sub(r"\b([ap])\.\s?m\b\.?", r"\1m", t)
    t = re.sub(r"(\d)[.:](\d\d)\b(?! ?(?:%|percent|minutes?|hours?|seconds?))", r"\1:\2", t)
    t = re.sub(r"(\d)-(minute|hour|second)", r"\1 \2", t).replace("-", " ")
    t = re.sub(rf"[^\w\s':.{arabic_names.MARKS}]|\.(?!\d)|:(?!\d)", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"^((hey|ok|okay|jarvis|please|and|can you|could you|will you|would you) )+", "", t)
    t = re.sub(r"( (please|jarvis|thanks|thank you|sir))+$", "", t)
    # "at six" -> "at 6", "half past seven" -> "half past 7", "at six thirty" -> "at 6:30"
    hours = "|".join(list(_ONES)[1:13])
    # "at like four ish", "around half three": near enough is that time, and "half three" is half past
    t = pattern(rf"\b((?:half|quarter)(?: past| to)? |at )?({hours}|\d{{1,2}}(?::\d\d)?) ?ish\b").sub(r"\1\2", t)
    near = rf"(?:(?:half|quarter)(?: past| to)? )?(?:{hours}|\d{{1,2}})\b(?! {_UNIT})"
    t = pattern(rf"\bat (?:(?:like|about|around|roughly|say|maybe|or something) )+(?={near})").sub("at ", t)
    t = pattern(rf"\b(?:at )?around (?={near})|\babout (?={near}(?: ?[ap]m| o'clock|$))").sub("at ", t)
    t = pattern(rf"\b(at|for) half ({hours}|\d{{1,2}})\b").sub(r"\1 half past \2", t)
    minutes = {"fifteen": 15, "thirty": 30, "forty five": 45, "twenty": 20, "ten": 10, "forty": 40, "fifty": 50}
    t = pattern(rf"\b(at|past|to|for|up at) ({hours}) ({'|'.join(minutes)})\b(?! {_UNIT})").sub(lambda m: f"{m[1]} {_ONES[m[2]]}:{minutes[m[3]]:02d}", t)
    t = pattern(rf"\b(at|past|quarter to|alarm for) ({hours})\b(?! {_UNIT})").sub(lambda m: f"{m[1]} {_ONES[m[2]]}", t)
    t = pattern(rf"^((?:remind me|set (?:me )?a reminder)(?: (?!(?:to|that|about|for)\b)\S+)*?){_WHERE}(?= )").sub(r"\1", t)
    t = pattern(rf"^((?:remind me|set (?:me )?a reminder)\b.* {_WHEN}){_WHERE}$").sub(r"\1", t)
    # "at 7 in the morning" -> "at 7 am"
    t = re.sub(r"\b(at|for) 12 at night\b", r"\1 midnight", t)
    t = re.sub(r"\bto 12 at night\b", "to 12 pm", t)
    return pattern(r"\b((?:at|for|to|past) (\d{1,2})(?::\d\d)?) (?:in the (morning|afternoon|evening)|at (night))\b").sub(lambda m: f"{m[1]} {'am' if m[3] == 'morning' or m[4] and int(m[2]) in (12, 1, 2, 3, 4) else 'pm'}", t)


def _number(said: str) -> float:
    if said in ("a", "an"):
        return 1
    if said == "a couple of":
        return 2
    total = 0.0
    for w in said.split():
        total += _ONES.get(w, _TENS.get(w, 0)) if not w[0].isdigit() else float(w)
    return total


def span(said: str) -> timedelta:
    """ "an hour and 20 minutes" -> 1:20:00."""
    if said == "half an hour":
        return timedelta(minutes=30)
    total = 0.0
    for n, unit, half in re.findall(rf"({_NUM}) ({_UNIT})( and a half)?", said):
        each = 1 if unit.startswith("s") else 60 if unit.startswith("m") else 3600
        total += (_number(n) + (0.5 if half else 0)) * each
    return timedelta(seconds=total)


def read_clock(said: str) -> tuple[int, int, bool]:
    """ "half past 7", "6:30 pm" -> hour, minute, and whether that is one time of day rather than either of two."""
    m = re.search(r"(\d{1,2})(?:[: ](\d{2}))?", said)
    if m:
        hour, minute = int(m[1]), int(m[2] or 0)
        if "half past" in said:
            minute = 30
        elif "quarter past" in said:
            minute = 15
        elif "quarter to" in said:
            hour, minute = hour - 1, 45
        if hour == 0 and "quarter to" in said:
            hour = 12
    else:
        hour, minute = (0 if "midnight" in said else 12), 0
    exact = not m or hour > 12 or hour == 0 or bool(re.search(r"[ap]m", said))
    if "pm" in said and hour < 12:
        hour += 12
    elif "am" in said and hour == 12:
        hour = 0
    return hour, minute, exact


def when(said: str, now: datetime, waking: bool = False) -> datetime | None:
    """The moment meant by "in ten minutes", "at 6:30 pm", "tomorrow at 9", "tomorrow".
    waking: it's an alarm, so "at 7" is 7 in the morning."""
    if said.startswith("in "):
        s = span(said[3:])
        return times.local(times.fixed(now, s)) if s else None
    day = re.search(_DAY, said)
    day = day.group(0) if day else ""
    named = next((i for i, d in enumerate(_WEEKDAYS) if d in day), None)
    later = "tomorrow" in day or named is not None
    base = now + timedelta(days=(named - now.weekday()) % 7) if named is not None else now
    if "tomorrow" in day:
        base = datetime.combine(times.tomorrow(now), now.time())
    date = None if day else re.search(_DATE, re.sub(rf"\bat {_CLOCK}", "", said))
    if date:
        day, later, base = date[0], True, _on_date(date[0], now)
        if base is None:
            return None

    def next_reading(due):
        # A new request can still catch the second 1:30 after the first has passed.
        if due.timestamp() <= now.timestamp() < due.replace(fold=1).timestamp():
            return due.replace(fold=1)
        return due

    def upcoming(due):
        due = next_reading(due)
        if times.local(due).timestamp() > now.timestamp():
            return due
        if named is not None:
            return due + timedelta(days=7)
        if "tomorrow" in day:
            return due + timedelta(days=1)
        if date:
            return _on_date(day, due + timedelta(days=1))
        return None

    clock = re.search(rf"at ({_CLOCK})", said)
    base = base.replace(fold=0)
    if not clock:  # just a day
        hour = 19 if re.search("evening|tonight|night", day) else 15 if "afternoon" in day else 9
        due = base.replace(hour=hour, minute=0, second=0, microsecond=0)
        return upcoming(due)
    c = clock.group(1)
    hour, minute, exact = read_clock(c)
    if hour > 23 or minute > 59:
        return None
    if "night" in day and "midnight" not in c and (hour == 12 or hour < 5 and "pm" not in c):  # "friday night at 1" is after midnight
        due = base.replace(hour=hour % 12, minute=minute, second=0, microsecond=0)
        return due if day == "tonight" and now.hour < 5 and due > now else due + timedelta(days=1)
    if not exact and re.search("afternoon|evening|night", day) and hour < 12:
        hour, exact = hour + 12, True
    elif "morning" in day or (waking and 4 <= hour < 12):
        exact = True
    due = base.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if later:
        if not exact and hour < 7:  # "tomorrow at 3" is the afternoon
            due += timedelta(hours=12)
        due += timedelta(days=1 if "midnight" in c else 0)
        return upcoming(due)
    step = timedelta(days=1) if exact else timedelta(hours=12)
    due = next_reading(due)
    while times.local(due).timestamp() <= now.timestamp():  # "at 7" is the next 7 o'clock, morning or evening
        due += step
    if not exact and not day and 1 <= due.hour < 6 and 6 <= now.hour < 20:  # "at four", said at six in the evening, is tomorrow afternoon. Later on, "at one" may well be tonight
        due += timedelta(hours=12)
    return due if not day or due.date() == now.date() or "midnight" in c else None


def _on_date(said: str, now: datetime) -> datetime | None:
    """The next day that is "the 28th", "28 december" or "december the 28th"."""
    day = int(re.search(r"\d{1,2}", said)[0])
    month = next((i for i, m in enumerate(_MONTHS, 1) if m in said), None)
    on = times.next_date(now.date(), day, month)
    return datetime.combine(on, now.time()) if on else None


def minutes_past(t: str) -> str:
    """ "at five to 6" in tidied words as "at 5:55"."""
    def clock(m) -> str:
        minute, hour = round(_number(m[2])), round(_number(m[4]))
        return f"{m[1]} {hour}:{minute:02d}" if m[3] == "past" else f"{m[1]} {hour - 1 or 12}:{60 - minute}"
    hours = "|".join(list(_ONES)[1:13])
    said = pattern(rf"\b(at|for) (5|10|20|25|five|ten|twenty(?: five)?)(?: minutes?)? (past|to) (1[0-2]|[1-9]|{hours})\b(?!:| {_UNIT})").sub(clock, t)
    return tidy(said) if said != t else t


def _yours(what: str) -> str:
    """What the user said, turned round for Jarvis to say: "call my mum" -> "call your mum"."""
    swap = {"my": "your", "me": "you", "i": "you", "i'm": "you're", "i've": "you've", "mine": "yours",
            "myself": "yourself", "am": "are"}
    return " ".join(swap.get(w.lower(), w) for w in what.split())


def _as_said(what: str, text: str) -> str:
    """`what` with the capitals it had in `text` ("email Ms Dina")."""
    at = text.lower().find(what)
    if at >= 0:
        return text[at:at + len(what)]
    if arabic_names.arabic(what):  # tidy dropped punctuation from a mixed name, e.g. "تقرير (Lab ٢)"
        match = re.search(r"[\s()\[\],-]+".join(map(re.escape, what.split())) + r"[)\]]*", text, re.I)
        if match:
            return match[0]
    # tidy made spaces of what joins a name: "IA-2", "Al-Skylark", "shop.example", "omar@school.example"
    match = re.search(r"(?<!\w)" + r"[\s.@_/-]+".join(map(re.escape, what.split())) + r"(?!\w)", text, re.I)
    return match[0] if match else what


def at_place(t: str) -> Reminder | None:
    """Only an explicit reminder with no clock time. Leave mixed requests to the usual parser."""
    if "when i " not in t and "soon as i " not in t:
        return None
    where, task = rf"(?:when|(?:as )?soon as) (?P<where>{PLACE})", r"(?:to|about|that) (?P<what>.+)"
    m = (re.fullmatch(rf"remind me {task} {where}", t)
         or re.fullmatch(rf"{where} remind me {task}", t)
         or re.fullmatch(rf"remind me {where} {task}", t))
    if not m:
        return None
    what = m["what"]
    if re.search(rf"\b(?:{_WHEN}|when|at \d+)\b", what) or _OTHER_DATES.search(what) or ONE_MORE.search(what):
        return None
    return Reminder(place_of(m["where"]), "place", _yours(what))


def parse(text: str, now: datetime) -> Reminder | str | None:
    """A Reminder; "when?" if it lacks a time, "what?" if it has only that; None if it isn't one, or is one for the model."""
    plain, style = film(text)  # "wake me up like Tony Stark at 7" (wake_up.py)
    if style:
        r = "when?" if re.fullmatch(r"wake me(?: up)?|(?:set |put on |make )?(?:an |my |a )?alarm", tidy(plain)) else parse(re.sub(r"\ba alarm", "an alarm", plain), now)
        if isinstance(r, Reminder) and r.kind == "alarm":
            r.what = style
            return r
        return r if r == "when?" else None
    t = minutes_past(tidy(after_preface(text)))
    if found := at_place(after_preface(t)):
        return found
    if not any(word in t for word in ("timer", "alarm", "wake me", "remind")):
        return None
    m = (re.fullmatch(rf"(?:set|start|put on|give me|make|create|i need)?(?: me)?(?: an?| another)? ?(?:(?P<name>[\w ]+?) )?timer (?:for |of )?(?P<span>{_SPAN})", t)
         or re.fullmatch(rf"(?:set|start|put on|give me|make|create|i need)?(?: me)?(?: an?| another)? ?(?P<span>{_SPAN}) (?:(?P<name>[\w ]+?) )?timer", t)
         or re.fullmatch(rf"(?:set|start) (?:an? )?timer (?:for )?(?P<span>{_SPAN}) (?:for )(?:the |my )?(?P<name>[\w ]+)", t))
    if m:
        if re.search(rf"\b(?:timer|set|start|make|create|give|put|open|remind|close|play)\b|{_SPAN}", m["name"] or ""):
            return None  # "open my notes and set a timer for ten minutes", or two timers at once
        length = span(m["span"])
        return _wait(now, length, "timer", (m["name"] or "").strip())
    if re.fullmatch(r"(?:set|start|put on|make|create)(?: me)? (?:a |another )?timer", t):
        return "when?"
    m = re.fullmatch(rf"(?:set |put on |make )?(?:me )?(?:an |my )?alarm (?:for|at) (?P<clock>{_CLOCK})(?: (?P<day>{_DAY}))?|"
                     rf"(?:set |put on )?(?:an |my )?alarm (?:for )?(?P<rel>{_WHEN})|"
                     rf"wake me(?: up)? (?P<wake>{_WHEN})", t)
    if m:
        said = m["rel"] or m["wake"] or f"{m['day'] or ''} at {m['clock']}".strip()
        if said.startswith("in "):
            return _wait(now, span(said[3:]), "alarm")
        due = when(said, now, waking=True)
        return Reminder.timed(due, "alarm") if due else None
    t = re.sub(rf"^((?:set (?:me )?a )?reminder) for (?=(?:{_DAY}|{_CLOCK})\b(?! {_UNIT}))", lambda m: f"{m[1]} " if re.match(_DAY, t[m.end():]) else f"{m[1]} at ", t)
    # A wait can precede the verb too. Leave the message and any second
    # request to the same ownership and ambiguity checks below.
    t = re.sub(rf"^(in {_SPAN}) remind me ", r"remind me \1 ", t)
    if re.match(r"(?:remind|set|reminder)\b", t):
        t = re.sub(r"\bin the morning\b", "this morning" if now.hour < 5 else "tomorrow morning", t)
    m = (re.fullmatch(rf"(?:remind me|set (?:me )?a reminder|reminder) (?P<w>{_WHEN}) (?P<how>to |that |about |for )?(?P<what>.+)", t)
         or re.fullmatch(rf"(?:remind me|set (?:me )?a reminder|reminder) (?P<how>to |that |about |for )?(?P<what>.+?) (?P<w>{_WHEN})", t))
    if m:
        if _OTHER_DATES.search(m["what"]) or ONE_MORE.search(m["what"]) or _WHICH.fullmatch(m["what"]):
            return None  # "... to call mum, and also what's the weather?" is two requests, and which words are the reminder's takes a model. So does what "do that" means
        # "Remind me about the test on Thursday", "... to do the essay due Thursday": the day may be the test's.
        if m.end("w") == len(t) and re.search(rf"{'|'.join(_WEEKDAYS)}|{_DATE}$", m["w"]) and " at " not in f" {m['w']}" and (
                (m["how"] or "").strip() != "to" or not m["w"].startswith("on ") or re.search(r"\b(?:due|is|are|for|by)\b", m["what"])):
            return None
        about = "about " if (m["how"] or "").strip() in ("about", "for") else ""
        what = about + _yours(_as_said(m["what"], text))
        if m["w"].startswith("in "):
            return _wait(now, span(m["w"][3:]), "reminder", what)
        due = when(m["w"], now)
        return Reminder.timed(due, "reminder", what) if due else None
    if re.fullmatch(rf"(?:remind me|set (?:me )?a reminder) {_WHEN}", t):
        return "what?"
    m = re.fullmatch(r"(?:remind me|set (?:me )?a reminder)(?: (?:to|that|about|for) (?P<what>.+))?", t)
    if m and not _OTHER_DATES.search(m["what"] or ""):
        if re.search(rf"\b(?:{_DAY}|at {_CLOCK})\b", m["what"] or ""):
            return None  # "to email Sara tomorrow morning about the trip": the time is there, but in the middle
        return "when?" if m["what"] else None
    return None


def say_length(d: timedelta) -> str:
    s = max(0, round(d.total_seconds()))
    if s >= 90 * 60 or (s >= 3600 and s % 3600 < 60):
        parts = [(s // 3600, "hour"), (s % 3600 // 60, "minute")]
    elif s >= 60:
        parts = [(s // 60, "minute"), (s % 60 if s < 600 else 0, "second")]
    else:
        parts = [(s, "second")]
    return " and ".join(f"{n} {u}{'' if n == 1 else 's'}" for n, u in parts if n) or "a moment"


def say_when(due: datetime, now: datetime) -> str:
    clock = due.strftime("%I:%M %p").lstrip("0").replace(":00 ", " ")
    days = (due.date() - now.date()).days
    if now.hour < times.SMALL_HOURS and days in (0, 1):
        return f"at {clock} on {times.named(due.date())}"
    return f"at {clock}" + ("" if days == 0 else " tomorrow" if days == 1 else
                            f" on {due.strftime('%A')}" if 1 < days < 7 else f" on {due.day} {due.strftime('%B')}")


def _was(due: datetime, now: datetime) -> str:
    clock = due.strftime("%I:%M %p").lstrip("0").replace(":00 ", " ")
    days = (now.date() - due.date()).days
    return f"at {clock}" if days == 0 else f"yesterday at {clock}" if days == 1 else f"on {due.day} {due.strftime('%B')} at {clock}"


class Reminders:
    def __init__(self, path: Path | None = None, user: str = "sir", now=times.now):
        self.path, self.user, self.now = path, user, now
        self._lock = threading.Lock()
        self._changed = threading.Event()
        self.items: list[Reminder] = []
        self.others = lambda: []  # the next time of each one that repeats (repeats.py), to be listed with these
        self.speak: dict = {}  # kind -> what to say when one comes due (focus.py); "" says nothing
        self.turn = lambda r: "now"  # "wait" while it may be for the user's other computer to say (shared.py)
        self.film = lambda what, due: False  # starts the alarm that is like in the films (wake_up.py), if it is one
        self.put_off = lambda r: None  # told which one was snoozed (mac/banners.py)
        self.rang = lambda: None     # called once something has been taken to be said
        self._rang: tuple[Reminder, datetime] | None = None  # the one last announced, for "snooze"
        self._just: tuple[Reminder, datetime] | None = None  # the one just set or read out, for "make it two hours" and "cancel that", until something else is said
        self._newest: Reminder | None = None  # the same, for the planner, which may hear "make it nine" some time later
        self.places = None  # the connected iPhone, if any
        self.runner = None
        self._waiting = ""  # "remind me to call mum": the time is still to come
        self._for: tuple[str, datetime] | None = None  # "remind me at 5": what it is about is, and when that was said
        self.items, self.unreadable = unreadable.read_list(path, self._read, recover=lambda r: r.kind != "power")
        if self.unreadable and self.items:
            self._save()

    @staticmethod
    def _read(row):
        r = Reminder(**row)
        if not all(isinstance(s, str) for s in (r.due, r.kind, r.what, r.instant)) or not r.kind or type(r.restored) is not bool or type(r.private) is not bool:
            raise ValueError
        if r.kind == "place":
            if r.due not in WORDS or r.instant:
                raise ValueError
        else:
            if datetime.fromisoformat(r.due).tzinfo or (r.instant and not datetime.fromisoformat(r.instant).tzinfo):
                raise ValueError
            r.order()  # require a representable local time before adding it to the queue
        return r

    def _save(self):
        if self.path:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                new = self.path.with_suffix(".tmp")  # swapped in whole, so a crash half-way loses nothing
                new.write_text(json.dumps([asdict(r) for r in self.items]), encoding="utf-8")
                new.replace(self.path)
            except OSError as e:
                print(f"(reminders couldn't be saved: {e})")

    def add(self, r: Reminder):
        with self._lock:
            self.items = sorted([*self.items, r.queued()], key=Reminder.order)
            self._save()
        self._changed.set()

    def replace(self, kind: str, new: list[Reminder]):
        """Swap all of one kind for these."""
        with self._lock:
            self.items = sorted([*(r for r in self.items if r.kind != kind), *new], key=Reminder.order)
            self._save()
        self._changed.set()

    def take_in(self, new: list[Reminder], out):
        """Changes made on the user's other computer: these are added, once the ones out(r) is true of are gone."""
        with self._lock:
            self.items = sorted([*(r for r in self.items if not out(r)), *new], key=Reminder.order)
            self._save()
        self._changed.set()

    def add_at(self, due: str, what: str, kind: str = "", seconds: int = 0) -> str:
        """For the model's `reminder` action. kind: timer (for so many seconds) or alarm, else a reminder. Raises ValueError if the time is no good."""
        kind = kind.strip().lower()
        at = times.fixed(self.now(), timedelta(seconds=seconds)) if kind == "timer" and seconds > 0 else datetime.fromisoformat(due.strip())
        if times.local(at).timestamp() <= self.now().timestamp():
            raise ValueError("in the past")
        if kind in ("timer", "alarm"):
            name = re.sub(r"\s*\b(?:timer|alarm)\b\s*", " ", what, flags=re.I).strip(" .").lower()
            return self._set(Reminder.timed(at, kind, name if kind == "timer" else ""), self.now())
        self._newest = Reminder.timed(at, "reminder", what.strip().rstrip("."))
        self.add(self._newest)
        return f"I'll remind you {say_when(self._newest.at, self.now())}."

    def coming(self) -> list[Reminder]:
        """These and the next time of each that repeats, soonest first."""
        return sorted([*(r for r in self.items if not r.private and not r.place), *self.others()], key=Reminder.order)

    # ---------- talking about them ----------
    def handle(self, text: str) -> str | None:
        """What to say if `text` sets, cancels or asks about timers and reminders, else None."""
        now, waiting, self._waiting = self.now(), self._waiting, ""
        timed, self._for = self._for, None
        just, self._just = self._just, None
        if just and times.elapsed(now, just[1]) < timedelta(minutes=2) and any(x is just[0] for x in self.items):
            if re.fullmatch(r"(?:(?:actually|no|sorry|wait) )*(?:cancel|delete|remove|scrap) (?:it|that|this)(?: one| reminder| timer| alarm)?", tidy(text)):
                if just[0].place and getattr(self.places, "brain", None):
                    return self._confirm_cancel([just[0]], now)
                with self._lock:
                    self.items = [x for x in self.items if x is not just[0]]
                    self._save()
                self._changed.set()
                return "Reminder cancelled." if just[0].place else f"{just[0].kind.capitalize()} cancelled."
            r = None if just[0].place else self._instead(just, text, now)
            if r:
                with self._lock:
                    self.items = [x for x in self.items if x is not just[0]]
                return self._set(r, now)
        if timed and times.elapsed(now, timed[1]) < timedelta(minutes=2):
            r = self._about(timed[0], text, now)
            if r:
                return self._set(r, now)
        if waiting:
            t = tidy(text)  # "at six", or just "ten minutes" / "six"
            for joined in (f"{waiting} {t}", f"{waiting} in {t}", f"{waiting} at {t}", f"{waiting} for {t}"):
                r = parse(joined, now)
                if isinstance(r, Reminder):
                    return self._set(r, now)
        r = parse(text, now)
        if r == "what?":
            self._for = (re.sub(r"[\s.!?]+$", "", text), now)
            return f"What should I remind you about, {self.user}?"
        if r == "when?":
            self._waiting = re.sub(r"[\s.!?]+$", "", text)
            return f"For how long, {self.user}?" if re.search(r"timer$", self._waiting, re.I) else f"At what time, {self.user}?" if film(self._waiting)[1] else f"When should I remind you, {self.user}?"
        if isinstance(r, Reminder):
            return self._set(r, now)
        return self._more_time(tidy(text), now) or self.private_ones(text) or self._cancel(text, now) or self._status(text, now)

    @staticmethod
    def _instead(just: tuple[Reminder, datetime], text: str, now: datetime) -> Reminder | None:
        """The one just set, at another time: "actually make it two hours", "no, at 6"."""
        r, at = just
        t = re.sub(r"^(?:(?:actually|no|sorry|wait|oh) )+", "", tidy(text))
        m = re.fullmatch(rf"(?:(?:make|change|move) (?:it|that) )(?:to |for )?(?:(?P<span>{_SPAN})|(?P<when>{_WHEN})|(?P<clock>{_CLOCK}))(?: instead)?|(?P<when2>{_WHEN})(?: instead)?|(?P<clock2>{_CLOCK})(?: instead)?", t)
        if not m or ((m["when2"] or m["clock2"]) and t == tidy(text)):
            return None
        clock = m["clock"] or m["clock2"] or (said[3:] if (said := m["when"] or m["when2"] or "") and re.fullmatch(rf"at {_CLOCK}", said) else "")
        if clock and r.kind != "timer" and r.at.date() > now.date():  # "make it 6" for one tomorrow is still tomorrow, at the 6 nearest to what it was
            hour, minute, exact = read_clock(clock)
            if not exact and hour <= 12:
                hour = min((hour % 12, hour % 12 + 12), key=lambda h: (h < 5, abs(h - r.at.hour), (h >= 12) != (r.at.hour >= 12)))
            return Reminder(r.at.replace(hour=hour, minute=minute).isoformat(), r.kind, r.what, restored=r.restored, private=r.private) if hour < 24 and minute < 60 else None
        said = m["when"] or m["when2"] or f"at {clock}"
        if m["span"] or said.startswith("in "):
            due = times.fixed(at if m["span"] else now, span(m["span"] or said[3:]))
        else:
            due = when(said, now, waking=r.kind == "alarm")
        return Reminder.timed(due, r.kind, r.what, restored=r.restored, private=r.private) if due and due.timestamp() > now.timestamp() else None

    @staticmethod
    def _about(asked: str, text: str, now: datetime) -> Reminder | None:
        """The answer to "What should I remind you about?": "to take my kit", or just "my kit"."""
        t = tidy(text)
        if len(t.split()) > 25 or parse(text, now) or re.match(
                r"(?:what|when|where|who|why|how|which|is|are|do|does|did|can|could|will|would|am|have|has|never mind|nevermind|nothing|no|cancel|forget|stop|open|play|close|set|turn|show)\b", t):
            return None  # it was let go
        how = re.match(r"(?:to|that|about|for) ", t)
        doing = how or not re.match(r"(?:my|the|a|an|our|his|her|their)\b", t)
        said = re.sub(r"^\W*(?:(?:hey |ok |okay )?jarvis\W+)?", "", text, flags=re.I)
        if doing and not how:  # "Take my kit." is the start of no sentence here
            said = said[:1].lower() + said[1:]
        r = parse(f"{asked} {'' if how else 'to ' if doing else 'about '}{said}", now)
        return r if isinstance(r, Reminder) else None

    def _more_time(self, t: str, now: datetime) -> str | None:
        """ "Add five minutes to the timer", and "snooze" for one that has just gone off."""
        m = re.fullmatch(rf"(?:add|put) (?:another )?(?P<span>{_SPAN})(?: more)? (?:to|on) (?:the |my )?(?:(?P<name>[\w ]+?) )?timer|"
                         rf"extend (?:the |my )?(?:(?P<name2>[\w ]+?) )?timer by (?P<span2>{_SPAN})", t)
        rang = self._rang and times.elapsed(now, self._rang[1]) <= timedelta(minutes=10)  # then it is a snooze
        if not m and not rang and len(self._of("timer")) == 1:  # with one going, it can only be that one
            m = re.fullmatch(rf"(?:add|put on|give me|give it)(?: another)? (?P<span>{_SPAN})(?: more| longer| extra)?(?P<name>)(?P<name2>)(?P<span2>)", re.sub(r"\b(?:more|extra) (?=min|sec|hour)", "", t))
        if m:
            name, more = m["name"] or m["name2"] or "", span(m["span"] or m["span2"])
            found = [r for r in self._of("timer") if arabic_names.key(name) in arabic_names.key(r.what)]
            if len(found) != 1:
                return f"There's no {name + ' ' if name else ''}timer running, {self.user}." if not found else \
                    f"Which timer: {self._list(found, now)}?"
            r = found[0]
            with self._lock:
                longer = Reminder.timed(times.fixed(r.at, more), r.kind, r.what, restored=r.restored, private=r.private)
                self.items = sorted([*(x for x in self.items if x is not r), longer], key=Reminder.order)
                self._save()
            self._changed.set()
            self._newest = longer
            return f"Done. {say_length(times.elapsed(longer.at, now)).capitalize()} left."
        if not self._rang:
            return None
        m = re.fullmatch(rf"snooze(?: (?:it|that|the alarm|the reminder))?(?: for)?(?: (?P<span>{_SPAN}))?|(?:give me |just |let me (?:sleep |lie in |have )?(?:for )?|i need )*(?:(?P<n>{_NUM}) more (?P<u>{_UNIT})|another (?P<span3>{_SPAN}))|"
                         rf"(?:remind|wake) me(?: up)? again in (?P<span2>{_SPAN})", t)
        if not m or not self._rang or times.elapsed(now, self._rang[1]) > timedelta(minutes=10):
            return None
        r, self._rang = self._rang[0], None
        length = span(m["span"] or m["span2"] or m["span3"] or (f"{m['n']} {m['u']}" if m["n"] else "10 minutes"))
        self.snooze(r, length)
        return f"Very well. {say_length(length).capitalize()} more, {self.user}."

    def snooze(self, r: Reminder, length: timedelta = timedelta(minutes=10)) -> bool:
        """The one that has just rung, once more in a while."""
        self.add(Reminder.timed(times.fixed(self.now(), length), "alarm" if r.kind == "alarm" else "reminder" if r.what else "timer", r.what, restored=r.restored, private=r.private))
        if self._rang and self._rang[0] is r:
            self._rang = None
        self.put_off(r)
        return True

    def rang_now(self, kind: str, due: datetime, what: str):
        """This has just been said, by another part of Jarvis: "five more minutes" is about it."""
        self._rang = (Reminder(due.isoformat(), kind, what), times.fixed(self.now()))

    def _set(self, r: Reminder, now: datetime) -> str:
        r = r.queued()
        if r.place:
            missing = self.places.missing(r.place) if self.places else "Connect your iPhone and set up places first."
            if missing:
                return missing
            self.add(r)
            self._just = (r, times.fixed(now))
            return f"I'll remind you when {WORDS[r.place]}: {r.what}."
        if r.kind == "alarm" and is_film(r.what):  # one alarm for that time is enough
            with self._lock:
                self.items = [x for x in self.items if x.kind != "alarm" or x.order() != r.order()]
        self.add(r)
        self._just, self._newest = (r, times.fixed(now)), r
        if r.kind == "timer":
            return f"{say_length(times.elapsed(r.at, now)).capitalize()}, starting now." if not r.what else \
                f"{r.spoken(r.what.capitalize())} timer set for {say_length(times.elapsed(r.at, now))}."
        if r.kind == "alarm":
            return f"I'll wake you {say_when(r.at, now)}{described(r.what)}, {self.user}.{' Leave me running for it.' if is_film(r.what) else ''}"
        if r.what.startswith("about "):
            return f"I'll remind you {r.spoken(r.what)} {say_when(r.at, now)}."
        return f"I'll remind you to {r.spoken(r.what)} {say_when(r.at, now)}." if not re.match(r"(you|the|that|your)\b", r.what) else \
            f"I'll remind you {say_when(r.at, now)}: {r.spoken(r.what)}."

    def once(self, kind: str) -> list[Reminder]:
        """The ones of this kind that come once, soonest first, which is all of those kept here."""
        return sorted(self._of(kind), key=Reminder.order)

    def cancel_private_request(self, group):
        """Only the live item can match. Restart, replacement or expiry breaks the link."""
        with self._lock:
            matches = [x for x in self.items if x.private and getattr(x, "_request", None) == group]
            if not group or len(matches) != 1 or matches[0].order() <= self.now().timestamp():
                return False
            self.items = [x for x in self.items if x is not matches[0]]
            self._save()
        self._changed.set()
        return True

    def private_ones(self, text: str) -> str | None:
        """Those set off the record: they can be counted and cancelled, and never named. None if it is about the others."""
        t = tidy(text)
        m = re.fullmatch(r"(?:please )?(?P<do>cancel|stop|delete|remove|turn off|what|which|how many|do i have|are there)(?: (?:the|my|all|all my|all the|any))?(?P<own> private)? "
                         r"(?P<kind>timer|alarm|reminder)s?(?: (?:do i have|are (?:set|running|there)|have i set))?(?: please)?", t)
        if not m:
            return None
        with self._lock:
            found = [r for r in self.items if r.private and r.kind == m["kind"]]
            if not found or not m["own"] and self._of(m["kind"]):
                return "There's no private one set." if m["own"] else None
            name = f"private {m['kind']}{'s' if len(found) > 1 else ''}"
            if m["do"] not in ("cancel", "stop", "delete", "remove", "turn off"):
                return f"You have {len(found)} {name}. I don't say what {'they are' if len(found) > 1 else 'it is'} for. Say cancel my {name} to drop {'them' if len(found) > 1 else 'it'}."
            self.items = [r for r in self.items if not any(r is f for f in found)]
            self._save()
        self._changed.set()
        return f"Your {name} {'are' if len(found) > 1 else 'is'} cancelled."

    def _of(self, kind: str) -> list[Reminder]:
        return [r for r in self.items if not r.private and r.kind in ((kind,) if kind else ("timer", "alarm", "reminder"))]

    def about(self) -> str:
        """What is set, for the planner's prompt, or ""."""
        now = self.now()
        return "\n".join(f"- {r.kind}: {('film alarm' if r.kind == 'alarm' and is_film(r.what) else hidden(r.what)) or '(no name)'}, " + (f"{say_length(times.elapsed(r.at, now))} left" if r.kind == "timer" else f"{r.at:%A %Y-%m-%dT%H:%M}")
                         + (", the one just set or talked about" if self._newest is r else "") for r in sorted(self._of(""), key=Reminder.order)[:20] if not r.restored and not r.private)

    def change(self, do: str, which: str, due: str = "", seconds: int = 0, words: str = "") -> str:
        """For the model's `reminder_change` action. do: cancel, change or list. which: last, all, timers, alarms, reminders, or words that are in it.
        seconds: how much longer a timer runs, less than none for shorter. Raises ValueError with what to say if that can't be done."""
        now, which = self.now(), tidy(which)
        found = self._of("")
        kind = re.fullmatch(r"(?:all )?(?:the |my )?(timer|alarm|reminder)s?", which)
        if do == "list":
            found = [r for r in self.coming() if not kind or r.kind == kind[1]]
            return f"You have {len(found)}: {self._list(found, now)}." if found else f"Nothing is set, {self.user}."
        if kind:
            found = [r for r in found if r.kind == kind[1]]
        elif which == "last":
            found = [r for r in found if r is self._newest] or found
        elif which != "all":
            wanted = set(re.findall(r"\w+", arabic_names.key(which))) - {"the", "my", "a", "an", "to", "about", "one", "timer", "alarm", "reminder", "your"}
            score = lambda r: len(wanted & set(re.findall(r"\w+", arabic_names.key(f"{r.what} {r.kind}"))))
            best = max(map(score, found), default=0)
            found = [r for r in found if best and score(r) == best]
        if not found:
            raise ValueError(f"There's no such timer, alarm or reminder set, {self.user}.")
        many = which == "all" or bool(kind and which.endswith("s"))
        if len(found) > 1 and not (many and do == "cancel"):
            raise ValueError(f"Which one: {self._list(found, now)}?")
        if do == "cancel":
            if arabic_names.arabic(arabic_names.key(which)) or any(arabic_names.arabic(r.what) for r in found):
                return self._confirm_cancel(found, now)
            with self._lock:
                self.items = [r for r in self.items if not any(r is f for f in found)]
                self._save()
            self._changed.set()
            if len(found) > 1:
                return f"All {len(found)} cancelled."
            return found[0].spoken(f"The {found[0].kind} {'to ' + found[0].what if found[0].kind == 'reminder' and not found[0].what.startswith('about ') else found[0].what} is cancelled.".replace("  ", " "))
        r = found[0]
        try:
            at = times.fixed(r.at, timedelta(seconds=seconds)) if seconds else datetime.fromisoformat(due.strip() or r.instant or r.due)
        except ValueError:
            raise ValueError(f"I didn't catch the new time, {self.user}.") from None
        if times.local(at).timestamp() <= now.timestamp():
            raise ValueError(f"That time has gone by already, {self.user}.")
        new = Reminder.timed(at, r.kind, words.strip().rstrip(".") or r.what, restored=r.restored, private=r.private)
        with self._lock:
            self.items = [x for x in self.items if x is not r]
        self.add(new)
        self._newest = new
        at = new.at
        return f"{say_length(times.elapsed(at, now)).capitalize()} left." if r.kind == "timer" else f"I'll wake you {say_when(at, now)}." if r.kind == "alarm" else f"Changed. I'll remind you {say_when(at, now)}: {new.spoken(new.what)}."

    def _cancel(self, text: str, now: datetime) -> str | None:
        m = re.fullmatch(r"(?:cancel|stop|delete|clear|remove|turn off|forget)(?P<all> all)?(?: of)?(?: the| my| that| those)?"
                         r"(?: (?P<name>[\w ]+?))? (?P<kind>timer|alarm|reminder|one)(?P<many>s)?", re.sub(
                             r"^(.*?)(?: the| my| that)? reminder (?:about|to) (.+)$", lambda m: f"{m[1]} {re.sub(r'^(?:my|the) ', '', m[2])} reminder", arabic_names.spelling(tidy(text))))
        if not m:
            return None
        if re.search(r"\b(?:timer|alarm|reminder)s?\b", m["name"] or ""):
            return None  # "all my timers and alarms"
        one = m["kind"] == "one"  # "cancel the study one"
        if one and not m["name"]:
            return None
        found = self._of("" if one else m["kind"])
        if m["kind"] == "reminder" or one:
            found += self._of("place")
        if m["name"]:
            plain = lambda words: re.sub(r"[\s.@_/-]+", " ", arabic_names.key(words))  # tidy did that to the name, so "IA-2" is asked for as "ia 2"
            found = [r for r in found if plain(m["name"]) in plain(f"{r.what} {r.kind} {r.place}")]
        if one:
            if len(found) != 1:
                return None  # some other "one", or it takes more understanding
            m = {"kind": found[0].kind, "name": m["name"], "all": None, "many": None}
        if not found:
            return f"There's no {(m['name'] + ' ') if m['name'] else ''}{m['kind']} set, {self.user}."
        if len(found) > 1 and not (m["all"] or m["many"]):
            return f"You have {len(found)} {m['kind']}s: {self._list(found, now)}. Say cancel all {m['kind']}s, or name one."
        if (any(r.place for r in found) and getattr(self.places, "brain", None)
                or arabic_names.arabic(arabic_names.key(m["name"] or "")) or any(arabic_names.arabic(r.what) for r in found)):
            return self._confirm_cancel(found, now)
        with self._lock:
            self.items = [r for r in self.items if all(r is not f for f in found)]
            self._save()
        self._changed.set()
        return f"{m['kind'].capitalize()} cancelled." if len(found) == 1 else f"All {len(found)} {m['kind']}s cancelled."

    def _confirm_cancel(self, found, now):
        def remove():
            with self._lock:
                if not all(any(x is r for x in self.items) for r in found):
                    return "The reminders changed. Nothing cancelled."
                self.items = [x for x in self.items if all(x is not r for r in found)]
                self._save()
            self._changed.set()
            return "Cancelled."

        which = "this reminder" if len(found) == 1 else f"these {len(found)} reminders"
        question = f"Cancel {which}? {self._list(found, now)}."
        if getattr(self.places, "brain", None):
            return self.places.confirm_cancel(question, remove)
        if not self.runner:
            return "I can't check that with you here. Nothing cancelled."
        question = self.runner._ask(question, remove, themselves=True)
        self.runner.bind_message()
        return question

    def _status(self, text: str, now: datetime) -> str | None:
        t = normalize(text)
        timers = self._of("timer")
        if timers and re.fullmatch(r"(?:how long|how much time|how much longer)(?: is| have i got| do i have)?(?: there)?(?: left| to go| remaining)?(?: now)?", t):
            t = "how long left on the timer"
        m = (re.fullmatch(r"(?:how long|how much time|how many minutes)(?: is| are|'s)?(?: left| remaining)?"
                          r"(?: is left| do i have left| left)?(?: on| for| until)? (?:the |my )?(?:[\w ]+ )?(timer|alarm)s?", t)
             or re.fullmatch(r"(?:what|which|do i have any|are there any|list|show me|read me|tell me)(?: (?:my|the|of my))?"
                             r" (timer|alarm|reminder)s?(?: do i have| are set| have i set| are there| set)?", t)
             or re.fullmatch(r"what(?:'s| are) my (timer|alarm|reminder)s?", t))
        if not m:
            return None
        found = [r for r in self.coming() if r.kind == m.group(1)]
        if m.group(1) == "reminder":
            found += self._of("place")
        if not found:
            return f"No {m.group(1)}s set, {self.user}."
        if len(found) == 1 and any(r is found[0] for r in self.items):
            self._just = (found[0], times.fixed(now))
        if len(found) == 1 and found[0].kind == "timer":
            return f"{say_length(times.elapsed(found[0].at, now)).capitalize()} left, {self.user}."
        return f"You have {len(found)}: {self._list(found, now)}."

    @staticmethod
    def _list(found: list[Reminder], now: datetime) -> str:
        def timing(r):
            if r.kind == "place":
                return f"when {WORDS[r.place]}"
            if r.kind == "timer":
                return f"{say_length(times.elapsed(r.at, now))} left"
            return getattr(r, "every", "") or say_when(r.at, now)
        return "; ".join(f"{('film alarm' if r.kind == 'alarm' and is_film(r.what) else r.spoken(r.what) if r.what else r.kind)}, {timing(r)}" for r in found[:6])

    # ---------- when they come due ----------
    def arrived(self, word: str) -> list[str]:
        """Hand these straight to the reporting phone once, even if the PC is in use."""
        with self._lock:
            found = [r for r in self.items if r.place == word]
            if found:
                self.items = [r for r in self.items if r.place != word]
                self._save()
        return [f"A reminder: {r.spoken(r.what)}." for r in found]

    def take_due(self) -> list[Reminder]:
        now = self.now()
        mine = [r for r in list(self.items) if not r.place and r.at.timestamp() <= now.timestamp() and self.turn(r) == "now"]  # outside the lock: turn has one of its own
        with self._lock:
            due = [r for r in self.items if any(r is m for m in mine)]
            if due:
                self.items = [r for r in self.items if not any(r is m for m in mine)]
                self._save()
        if due:
            self.rang()
        return due

    def announcement(self, r: Reminder) -> str:
        if r.kind not in ("timer", "alarm", "reminder"):
            return self.speak[r.kind](r) if r.kind in self.speak else ""
        self._rang = (r, times.fixed(self.now()))
        what = r.spoken(r.what.removeprefix("about "))
        late = times.elapsed(self.now(), r.at) > timedelta(minutes=2)  # it came due while Jarvis was closed
        if late:
            missed = {"timer": f"your {r.spoken(r.what) + ' ' if r.what else ''}timer ran out", "alarm": "your alarm was due"}.get(
                r.kind, f"I was to remind you: {what}")
            return f"While I was away, {self.user}, {missed}, {_was(r.at, self.now())}."
        if r.kind == "timer":
            return f"Time's up, {self.user}. " + (f"Your {r.spoken(r.what)} timer is done." if r.what else "Your timer is done.")
        if r.kind == "alarm":
            return f"It's {r.at.strftime('%I:%M %p').lstrip('0')}, {self.user}. This is your alarm."
        return f"A reminder, {self.user}: {what}."

    def run(self, announce):
        """Identify the user's bells so a visitor can hear them without their labels."""
        while True:
            for r in self.take_due():
                try:
                    if not r.private and r.kind == "alarm" and times.elapsed(self.now(), r.at) < timedelta(minutes=2) and self.film(r.what, r.at):
                        continue
                    said = self.announcement(r)
                    if said:
                        announce(said, r.kind == "alarm" and times.elapsed(self.now(), r.at) < timedelta(minutes=2),
                                 timer=r.kind == "timer", reminder=r.kind == "reminder", **({"private": True} if r.private else {}))
                except Exception as e:
                    print(f"[reminder] {e.__class__.__name__}: {e}")
            self._changed.clear()
            nxt = min((r.at for r in list(self.items) if not r.place), key=datetime.timestamp, default=None)
            # Wake at least every 30 s: the PC may have slept, or its clock been changed.
            left = 30.0 if nxt is None else times.elapsed(nxt, self.now()).total_seconds()
            wait = min(30.0, max(0.05, left)) if left > -1 else 1.0  # still there though it was due: the other computer may say it
            self._changed.wait(wait)
