"""When something is to happen again and again: "every Sunday at 6", "every weekday morning", "on the 1st of every month".

A Rule is plain data, so it can be kept in a file. read() makes one from what was said, following() gives the next time, and
in_words() says it back in a way that can't be taken for another day or half of the day. No model calls.
"""
from __future__ import annotations

import calendar
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from . import clock as times
from .reminders import _CLOCK, _ONES, _SPAN, _TENS, _WEEKDAYS, _number, read_clock, say_length, span

AWAKE = (7, 23)          # something that goes on all day ("every hour") keeps to these hours
SHORTEST = 5             # minutes between two times
FRIDAY = 4               # the weekend starts then in Amman

_WD = r"(?:mon|tues|wednes|thurs|fri|satur|sun)day"
_PART = r"(?:morning|afternoon|evening|night)"
_LIST = rf"{_WD}s?(?:(?:(?: and| or)? (?:on )?){_WD}s?)*"
_SET = rf"(?:{_WD}s? (?:to|through|until|till) {_WD}s?|{_LIST}|(?:single )?day|(?:week|school|work) ?days?|school nights?|weekends?)(?: {_PART}s?)?|{_PART}"
_COUNT = r"(?:other|second|\d+|two|three|four|five|six)"
_NTH = {w: i for i, w in enumerate("first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth fifteenth".split(), 1)}
_NTH |= {"twentieth": 20, "last": -1}
_ORD = rf"(?:\d{{1,2}}(?:st|nd|rd|th)?|{'|'.join(_NTH)})"
_MONTH = (rf"(?:(?:on )?(?:every |each |the )*{_ORD}(?: {_WD}| day)? (?:of|in) (?:every|each|the) month|(?:every|each) month on the {_ORD}(?: {_WD}| day)?|"
          rf"monthly on the {_ORD}(?: {_WD}| day)?)")
_EVERY = (rf"(?:{_MONTH}|(?:every|each) (?:{_SPAN}|half hour|hour|minute)|hourly|(?:every|each) {_COUNT} (?:days|weeks)(?: on {_LIST}(?: {_PART}s?)?)?|"
          rf"(?:(?:every|each) week\b|weekly|once a week)(?: on {_LIST}(?: {_PART}s?)?)?|(?:every|each) (?:{_COUNT} )?(?:{_SET})|daily|once a day|nightly|"
          rf"(?:on )?(?:{_WD}s(?:(?: and)? {_WD}s)*(?: {_PART}s?)?|weekdays|weekends|school ?days|school nights))")
_TIME = rf"(?:(?:at|by) {_CLOCK}|\d{{1,2}}(?::\d\d)? ?(?:am|pm)\b|noon|midnight)"
_TIMES = rf"{_TIME}(?: and (?:at )?{_CLOCK})*"
_DATE = r"\d{4}-\d\d-\d\d"
WHEN = rf"(?:{_TIMES} )?{_EVERY}(?: {_TIMES})?"
RECURS = re.compile(rf"\b{_EVERY}\b")
_ONLY_TIME = re.compile(rf"(?:(?:at|for|to) )?(?P<t>{_CLOCK}(?: and (?:at )?{_CLOCK})*)(?: (?P<part>{_PART}))?")


@dataclass
class Rule:
    at: list = field(default_factory=list)      # "18:00", in order
    days: list = field(default_factory=list)    # 0 is Monday
    weeks: int = 1                              # every so many weeks, counted from the week of `start`
    every: int = 0                              # every so many days, counted from `start`
    month: str = ""                             # "15" or "-1" (the last day), or "1 4" (the first Friday)
    minutes: int = 0                            # or every so many minutes, through the day
    start: str = ""                             # not before this date
    until: str = ""                             # nor after this one
    midnight: bool = False                      # "Friday at midnight" belongs to Friday, rings at Saturday 00:00


def digits(t: str) -> str:
    """The times in tidied words that tidy() leaves as words: "at 8 am and six pm"."""
    hours = "|".join(list(_ONES)[1:13])
    t = re.sub(rf"\b(and(?: at)?) ({hours})\b(?! (?:minutes?|hours?|days?|weeks?))", lambda m: f"{m[1]} {_ONES[m[2]]}", t)
    return re.sub(rf"\b({hours}) (am|pm|o'clock)\b", lambda m: f"{_ONES[m[1]]} {m[2]}", t)


def _clocks(said: str, part: str, waking: bool) -> list[str] | None:
    found = []
    for c in re.findall(_CLOCK, said):
        hour, minute, exact = read_clock(c)
        if not exact:
            if part == "morning" or waking and 4 <= hour < 12:
                pass
            elif part == "night":
                hour = 0 if hour == 12 else hour if hour < 5 else hour + 12
            elif part or hour < 7:
                hour += 12 if hour < 12 else 0
        if hour > 23 or minute > 59:
            return None
        found.append(f"{hour:02d}:{minute:02d}")
    return sorted(set(found))


def _days(said: str, weekend: int) -> list[int]:
    ends = [weekend, (weekend + 1) % 7]
    if "weekend" in said:
        return sorted(ends)
    if re.search(r"(?:week|school|work) ?days?\b", said):
        return [d for d in range(7) if d not in ends]
    if "school night" in said:  # the nights before one
        return sorted((d - 1) % 7 for d in range(7) if d not in ends)
    named = [_WEEKDAYS.index(d) for d in re.findall(_WD, said)]
    if len(named) == 2 and re.search(rf"{_WD}s? (?:to|through|until|till) ", said):
        return sorted((named[0] + i) % 7 for i in range((named[1] - named[0]) % 7 + 1))
    return sorted(set(named)) or list(range(7))


def read(said: str, now: datetime, weekend: int = FRIDAY, waking: bool = False) -> Rule | None:
    """The Rule in tidied words such as "every sunday at 6 pm" (and " until 2027-01-31", as a model says it). waking: it's an alarm, so 7 is in the morning."""
    said = re.sub(r"\b(\d{4}) (\d\d) (\d\d)\b", r"\1-\2-\3", digits(said.strip()))
    dates = dict(re.findall(rf" (from|until) ({_DATE})", said))
    said = re.sub(rf" (?:from|until) {_DATE}", "", said)
    if not re.fullmatch(WHEN, said):
        return None
    every = re.search(rf"{_EVERY}(?!\w)", said)[0]
    rest = said.replace(every, " ", 1)
    rule = Rule(start=dates.get("from", ""), until=dates.get("until", ""))
    try:
        [date.fromisoformat(d) for d in dates.values()]
    except ValueError:
        return None
    each = re.fullmatch(rf"(?:every|each) ({_SPAN}|half hour|hour|minute)|hourly", every)
    if each:
        length = span({"half hour": "half an hour", "hour": "1 hour", "minute": "1 minute", None: "1 hour"}.get(each[1], each[1]))
        rule.minutes = round(length.total_seconds() / 60)
        return rule if rule.minutes and not re.search(_CLOCK, rest) and rule.minutes < 24 * 60 else None
    part = re.search(_PART, every)
    part = "night" if every == "nightly" else part[0] if part else ""
    rule.at = _clocks(rest, part, waking)
    if rule.at is None:
        return None
    rule.at = rule.at or [{"morning": "08:00", "afternoon": "15:00", "evening": "19:00", "night": "21:00"}.get(part, "09:00")]
    if "month" in every:
        nth = re.search(rf"\b({_ORD})(?: ({_WD})| day)?\b", re.sub(r"^monthly|month on", "", every))
        n = _NTH.get(nth[1]) or int(re.match(r"\d+", nth[1])[0])
        if not (n == -1 or 1 <= n <= (5 if nth[2] else 31)):
            return None
        rule.month = f"{n} {_WEEKDAYS.index(nth[2])}" if nth[2] else str(n)
        return rule
    count = re.search(rf"(?:every|each) ({_COUNT}) ", every)
    n = 1 if not count else 2 if count[1] in ("other", "second") else round(_number(count[1]))
    if n < 1:
        return None
    if re.search(rf"{_COUNT} days", every) or (n > 1 and re.search(rf"{_COUNT} (?:day|{_PART})\b", every)):
        rule.every = n
    elif n > 1 or "week " in f"{every} " or every.startswith(("weekly", "once a week")):
        rule.weeks = n
        rule.days = _days(every, weekend) if re.search(rf"{_WD}|weekend|(?:week|school|work) ?days?\b", re.sub(r"\bweeks?\b", "", every)) else [now.weekday()]
    else:
        rule.days = _days(every, weekend)
    if len(rule.days) < 7 and not rule.every and part == "night" and "00:00" < rule.at[0] and rule.at[-1] < "05:00":
        rule.days = sorted((d + 1) % 7 for d in rule.days)  # "Friday night at 1" is after midnight
    elif ("midnight" in rest or part == "night") and len(rule.days) < 7 and not rule.every:
        rule.midnight = "00:00" in rule.at
        rule.at = sorted(("23:59" if a == "00:00" else a) for a in rule.at)  # "Friday at midnight" is the end of Friday
    if rule.every or rule.weeks > 1:
        rule.start = rule.start or now.date().isoformat()
        first = following(Rule(at=rule.at, days=rule.days or list(range(7)), start=rule.start), now)
        rule.start = first.date().isoformat()
    return rule


def adjust(rule: Rule, said: str, now: datetime, weekend: int = FRIDAY, waking: bool = False) -> Rule | None:
    """The rule changed by "7", "8 in the evening", "mondays" or a whole new time. What isn't said stays."""
    said = digits(re.sub(r"^(?:to|at|for) (?=every|each|on |weekdays|weekends|daily|hourly|\w+days\b)", "", said.strip()))
    m = _ONLY_TIME.fullmatch(said)
    if m and not rule.minutes:
        part = m["part"] or ""
        old = int(rule.at[0][:2])
        at = _clocks(m["t"], part, waking)
        if not at:
            return None
        if not part and len(at) == 1 and not read_clock(m["t"])[2]:  # "make it 7" for one at 8 PM is 7 PM
            hour = int(at[0][:2]) % 12
            at = [f"{hour + (12 if old >= 12 else 0):02d}{at[0][2:]}"]
        midnight = "midnight" in m["t"] and len(rule.days) < 7 and not rule.every and not rule.month
        if midnight:
            at = sorted("23:59" if a == "00:00" else a for a in at)
        return Rule(**{**vars(rule), "at": at, "midnight": midnight})
    said = re.sub(rf"^(?={_WD}s?\b)", "every ", said)
    new = read(said, now, weekend, waking)
    if new and rule.at and not new.minutes and not re.search(rf"{_TIME}|{_PART}|nightly", said):
        new.at, new.midnight = list(rule.at), rule.midnight
        if new.weeks > 1 or new.every:
            new = _restarted(new, now)
    return new


def _restarted(rule: Rule, now: datetime) -> Rule:
    first = following(Rule(at=rule.at, days=rule.days or list(range(7))), now)
    return Rule(**{**vars(rule), "start": first.date().isoformat()})


def _on(rule: Rule, day: date) -> bool:
    if rule.month:
        n, _, weekday = rule.month.partition(" ")
        n, last = int(n), calendar.monthrange(day.year, day.month)[1]
        if weekday:
            return day.weekday() == int(weekday) and (day.day + 7 > last if n == -1 else (day.day - 1) // 7 + 1 == n)
        return day.day == (last if n == -1 else min(n, last))
    if rule.every:
        return (day - date.fromisoformat(rule.start)).days % rule.every == 0
    if rule.weeks > 1:
        week = lambda d: (d.toordinal() - (d.weekday() + 1) % 7) // 7  # starting on Sunday
        if (week(day) - week(date.fromisoformat(rule.start))) % rule.weeks:
            return False
    return day.weekday() in rule.days


def following(rule: Rule, after: datetime, *, ringing: bool = False) -> datetime | None:
    """The first time after `after`, or None if it is over. Keep the end-of-day
    label on the day it belongs to, but ring at the end of that last minute."""
    if rule.minutes:
        due = times.local(times.fixed(after, timedelta(minutes=rule.minutes)))
        if not AWAKE[0] <= due.hour < AWAKE[1]:
            due = due.replace(hour=AWAKE[0], minute=0, second=0, microsecond=0) + timedelta(days=due.hour >= AWAKE[1])
        if rule.start and due.date().isoformat() < rule.start:
            due = datetime.fromisoformat(rule.start).replace(hour=AWAKE[0])
        return None if rule.until and due.date().isoformat() > rule.until else due
    day = max(after.date(), date.fromisoformat(rule.start)) if rule.start else after.date()
    for _ in range(800):
        if rule.until and day.isoformat() > rule.until:
            return None
        if _on(rule, day):
            for at in rule.at:
                due = datetime.combine(day, datetime.strptime(at, "%H:%M").time())
                if ringing and rule.midnight and at == "23:59":
                    due += timedelta(minutes=1)
                # A missing minute belongs to the first valid time after the gap.
                # An ambiguous minute belongs to the first occurrence only.
                if times.local(due).timestamp() > after.timestamp():
                    return due
        day += timedelta(days=1)
    return None


def once(at: datetime) -> Rule:
    """The rule of a job that is done one time only."""
    at += timedelta(minutes=bool(at.second or at.microsecond))  # "in ten minutes" is never early
    return Rule(at=[f"{at:%H:%M}"], days=list(range(7)), start=at.date().isoformat(), until=at.date().isoformat())


def is_once(rule: Rule) -> bool:
    return bool(rule.start and rule.start == rule.until and len(rule.at) == 1 and not rule.minutes)


# ---------- words ----------
def clock(at: str) -> str:
    if at in ("00:00", "23:59"):
        return "midnight"
    if at == "12:00":
        return "noon"
    return datetime.strptime(at, "%H:%M").strftime("%I:%M %p").lstrip("0").replace(":00 ", " ")


def _and(items: list[str]) -> str:
    return f"{', '.join(items[:-1])} and {items[-1]}" if len(items) > 1 else "".join(items)


def _th(n: int) -> str:
    return f"{n}{'th' if 10 < n < 14 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def in_words(rule: Rule) -> str:
    """ "every Sunday at 6 PM"."""
    if is_once(rule):
        day = date.fromisoformat(rule.start)
        return f"once, on {_WEEKDAYS[day.weekday()].capitalize()} {day.day} {day:%B} at {clock(rule.at[0])}"
    if rule.minutes:
        said = f"every {re.sub(r'^1 ', '', say_length(timedelta(minutes=rule.minutes)))}, between 7 AM and 11 PM"
    else:
        name = lambda d: _WEEKDAYS[d].capitalize()
        days = tuple(rule.days)
        if rule.month:
            n, _, weekday = rule.month.partition(" ")
            which = "last" if n == "-1" else _th(int(n))
            which = f"{ {'1st': 'first', '2nd': 'second', '3rd': 'third', '4th': 'fourth', '5th': 'fifth'}.get(which, which)} {name(int(weekday))}" if weekday else \
                "last day" if n == "-1" else which
            said = f"on the {which} of every month"
        elif rule.every:
            said = "every other day" if rule.every == 2 else f"every {rule.every} days"
        elif rule.weeks > 1:
            said = f"every other {_and([name(d) for d in days])}" if rule.weeks == 2 else f"every {rule.weeks} weeks on {_and([name(d) for d in days])}"
        else:
            in_order = [name(d) for d in sorted(days, key=lambda d: (d + 1) % 7)]
            said = {tuple(range(7)): "every day", (0, 1, 2, 3, 6): "every day from Sunday to Thursday", (0, 1, 2, 3, 4): "every day from Monday to Friday"}.get(
                days, f"every {_and(in_order)}")
        said += f" at {_and([clock(a) for a in rule.at])}"
    if rule.until:
        end = date.fromisoformat(rule.until)
        said += f", until {end.day} {end:%B}"
    return said
