"""The calendar, asked about the way people do, with no model call: "cancel padel", "move padel to 8", "when am I free
tomorrow?", "when is padel?", "what do I have this week?".

asked() turns what was said into an Action. An event is only ever meant if the calendar has one of that name: the
runner looks first, and leaves "cancel my order" to a model. Moving and cancelling wait for a yes (runner.py).
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from .. import clock as timing
from ..reminders import _CLOCK, _ONES, _SPAN, _UNIT, read_clock, say_length, span, tidy

_WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_PART = r"(?: morning| afternoon| evening| night)?"
_DAY = (rf"(?:(?:for |on )?(?:today|tonight|tomorrow{_PART})|(?:for )?this (?:morning|afternoon|evening)|"
        rf"(?:for |on |this )*(?:{'|'.join(_WEEKDAYS)}){_PART})")
_WHEN = rf"(?:(?:at )?{_CLOCK}(?: {_DAY})?|{_DAY}(?: at {_CLOCK})?)"
_THE = r"(?:(?:my|the|our) )?"
# Things that are cancelled, moved or waited for, but aren't events, even if one has the word in its title.
_NOT_AN_EVENT = re.compile(r"(?:it|that|this|them|those|these|one|everything|anything|all|all of (?:it|them|that)|what|nothing|mine|me|you|he|she|they)\b.*|"
                           r".*\b(?:timers?|alarms?|reminders?|e-?mails?|messages?|orders?|subscriptions?|downloads?|uploads?|updates?|installs?|"
                           r"shut ?down|restart|trips?|quiz|quizzes|files?|folders?|windows?|tabs?|songs?|music|playlists?|volume|mouse|cursor|"
                           r"screens?|monitors?|calendar|plans?|sessions? timer|and|then|or)\b.*")
FIRST, LAST = 8, 22             # the hours of a day that count as free time
PARTS = {"morning": (FIRST, 12), "afternoon": (12, 17), "evening": (17, LAST)}
SHORTEST = timedelta(minutes=30)  # a gap worth mentioning

_CANCEL = re.compile(rf"(?:cancel|call off|scrap|(?P<off>delete|remove|take)) {_THE}(?P<x>.+?)(?: (?P<day>{_DAY}))?(?: at {_CLOCK})?"
                     r"(?P<cal> (?:from|off|on|in) (?:my |the )?calendar)?")
_MOVE = re.compile(rf"(?:move|reschedule|shift|change|push|postpone|bring|delay) {_THE}(?P<x>.+?)(?: (?:back|forward|up))?(?: (?:from )?(?P<day>{_DAY}))?(?: (?:at|from) {_CLOCK})? to (?P<to>{_WHEN})")
_NUDGE = re.compile(rf"(?P<verb>move|push|shift|bring|delay|postpone) {_THE}(?P<x>.+?)(?: (?P<day>{_DAY}))?(?: (?P<way>back|forward|forwards|up|earlier|later))?"
                    rf"(?: by)? (?P<span>{_SPAN})(?: (?P<way2>back|forward|forwards|earlier|later))?")
_LONG = re.compile(rf"make {_THE}(?P<x>.+?)(?: (?P<day>{_DAY}))? (?:last )?(?P<span>{_SPAN})(?: long)?")
_FIND = re.compile(rf"(?:(?P<long>how long|how much time)(?: is it| do i have| have i got| is there| left)*(?: until| till| before| to)|"
                   rf"(?:when|what time|what day|where)(?:'s| is| are)|(?:when|what time) (?:do i have|have i got)) {_THE}(?:next )?(?P<x>.+?)(?: (?P<day>{_DAY}))?(?: (?:on|at))?")
_NEXT = re.compile(r"(?:what|when)(?:'s| is) (?:my|the) next (?:event|appointment|meeting|thing)(?: (?:on|in) my calendar)?|"
                   r"what(?:'s| is) (?:next|coming up)(?: next)? (?:on|in) my (?:calendar|schedule|diary)")
_FREE = re.compile(rf"(?:and )?(?:(?:when|what times?) (?:am i (?:free|available)|do i have (?:free |spare )?time)|am i (?:free|busy|available)|"
                   rf"(?:do i have|have i got) (?:any |some )?(?:free time|spare time|time|time free))(?: for (?!{_DAY}).+?)?"
                   rf"(?: (?P<day>{_DAY}))?(?: at (?P<clock>{_CLOCK}))?(?: (?P<day2>{_DAY}))?")
_WEEK = re.compile(r"(?:and )?(?:what(?:'s| is)(?: on| planned| happening)?(?: (?:on |in )?my (?:calendar|schedule))?|what (?:do i have|have i got|am i doing)(?: on| planned)?|"
                   r"(?:do i have|have i got) (?:anything|something)(?: on| planned)?|(?:read|check|show)(?: me)? my (?:calendar|schedule)|"
                   r"what(?:'s| does| is) my (?:calendar|schedule) look(?:ing)? like) (?:for |on )?(?P<span>this week|next week|(?:this|the|next) weekend)|"
                   r"(?:what|how)(?:'s| is| does) my (?P<own>week|weekend)(?: (?:look|looking)(?: like)?)?")
_DOING = re.compile(rf"(?:and )?(?:what am i doing|what(?:'s| is) happening|what have i got(?: on| planned)?|what do i have(?: on| planned)?|"
                    rf"(?:do i have|have i got) (?:anything|something)(?: on| planned)?) (?P<day>{_DAY})|what have i got on|what(?:'s| is) on my (?:calendar|schedule) (?P<day2>{_DAY})")


def _digits(t: str) -> str:
    """ "to eight" -> "to 8", but not "to eight minutes"."""
    return re.sub(rf"\b(to|at) ({'|'.join(list(_ONES)[1:13])})\b(?! {_UNIT})", lambda m: f"{m[1]} {_ONES[m[2]]}", t)


def day_of(said: str, now: datetime) -> date | None:
    """ "tomorrow evening", "on thursday" -> the date. A weekday is the next one, never today."""
    if "tomorrow" in said:
        return timing.tomorrow(now)
    named = next((i for i, d in enumerate(_WEEKDAYS) if d in said), None)
    if named is not None:
        return now.date() + timedelta(days=(named - now.weekday()) % 7 or 7)
    return now.date() if re.search(r"today|tonight|this (?:morning|afternoon|evening)", said) else None


def part_of(said: str) -> str:
    m = re.search(r"morning|afternoon|evening|night", said)
    return "" if not m else "evening" if m[0] == "night" else m[0]


def asked(text: str, now: datetime | None = None):
    """The Action for a plain request about the calendar, or None. Its `to` is a day, as YYYY-MM-DD."""
    from .runner import Action

    now = now or timing.now()
    t = _digits(tidy(text))
    if not t or len(t.split()) > 14:
        return None
    iso = lambda said: str(day_of(said, now) or "") if said else ""
    m = _WEEK.fullmatch(t)
    if m:
        return Action("calendar", f"this {m['own']}" if m["own"] else m["span"].replace("the ", "this "))
    if _NEXT.fullmatch(t):
        return Action("calendar_find")
    m = _FREE.fullmatch(t)
    if m:
        said = f"{m['day'] or ''} {m['day2'] or ''}".strip()
        if not said and not m["clock"] and "time" in t.split():
            return None  # "do I have time?": for what?
        part = part_of(said)
        return Action("calendar_free", iso(said) or str(now.date()), text=_likely(m["clock"], part) if m["clock"] else part)
    m = _DOING.fullmatch(t)
    if m:
        said = m["day"] or m["day2"] or "today"
        return Action("calendar", "tonight" if day_of(said, now) == now.date() and part_of(said) == "evening" else iso(said))
    m = _NUDGE.fullmatch(t)
    if m and _event(m["x"]):
        way = m["way"] or m["way2"] or ("later" if m["verb"] in ("delay", "postpone") else "")
        minutes = round(span(m["span"]).total_seconds() / 60)
        if way in ("", "forwards") or not minutes or (way == "forward" and m["verb"] != "bring"):
            return None  # "move it forward an hour" is said both ways
        return Action("calendar_change", m["x"], text=f"{'+' if way in ('back', 'later') else '-'}{minutes}", to=iso(m["day"]))
    m = _MOVE.fullmatch(t)
    if m and _event(m["x"]):
        return Action("calendar_change", m["x"], text=m["to"], to=iso(m["day"]))
    m = _LONG.fullmatch(t)
    if m and _event(m["x"]):
        return Action("calendar_change", m["x"], count=round(span(m["span"]).total_seconds() / 60), to=iso(m["day"]))
    m = _CANCEL.fullmatch(t)
    if m and _event(m["x"]) and (m["cal"] or not m["off"]):  # "delete padel" may be a file
        return Action("calendar_delete", m["x"], to=iso(m["day"]))
    m = _FIND.fullmatch(t)
    if m and _event(m["x"]):
        return Action("calendar_find", m["x"], text="how long" if m["long"] else "", to=iso(m["day"]))
    return None


def _event(x: str) -> bool:
    return len(x) > 2 and len(x.split()) <= 6 and not _NOT_AN_EVENT.fullmatch(x)


def _likely(clock: str, part: str = "") -> str:
    """ "7" -> "19:00": the hour most likely meant when asking whether one is free."""
    hour, minute, exact = read_clock(clock)
    if not exact and hour < 12 and (part in ("afternoon", "evening") or (part != "morning" and hour < 10)):
        hour += 12
    return f"{hour % 24:02d}:{minute:02d}"


def new_start(said: str, start: datetime, now: datetime, all_day: bool = False) -> datetime | None:
    """When an event that is at `start` moves to: an ISO time, "+60" (minutes), "8", "thursday at 5 pm", "tomorrow"."""
    said = said.strip().lower()
    if re.fullmatch(r"[+-]\d+", said):
        return timing.local(timing.fixed(start, timedelta(minutes=int(said))))
    if re.match(r"\d{4}-\d\d-\d\d", said):
        return timing.read(said.upper())
    m = re.fullmatch(_WHEN, said)
    if not m:
        return None
    day = day_of(said, now) or start.date()
    clock = re.search(rf"(?:^|at ){_CLOCK}(?= |$)", said)
    if not clock:
        return datetime.combine(day, start.time())
    hour, minute, exact = read_clock(clock[0].removeprefix("at "))
    part = part_of(said)
    if hour > 23 or minute > 59:
        return None
    if exact or part:
        return datetime.combine(day, datetime.min.time()).replace(hour=hour + 12 if not exact and part != "morning" and hour < 12 else hour, minute=minute)
    usual = 14 * 60 if all_day else start.hour * 60 + start.minute
    either = [datetime.combine(day, datetime.min.time()).replace(hour=h, minute=minute) for h in (hour % 12, hour % 12 + 12)]
    # Whichever is nearest to when it is now, and neither in the night nor over already.
    return min(either, key=lambda d: (d <= now, not 7 <= d.hour <= 23, abs(d.hour * 60 + d.minute - usual)))


# ---------- saying it ----------
def clock(t: datetime) -> str:
    return t.strftime("%I:%M %p").lstrip("0").replace(":00 ", " ")


def day_said(d: date, now: datetime) -> str:
    days = (d - now.date()).days
    if days == 0 and now.hour < timing.SMALL_HOURS:
        return "on " + timing.named(d)
    return {0: "today", 1: "tomorrow", -1: "yesterday"}.get(days) or (f"on {d:%A}" if 0 < days < 7 else f"on {d:%A} {d.day} {d:%B}")


def when_said(e: dict, now: datetime) -> str:
    return f"{day_said(e['start'].date(), now)}{', all day' if e['all_day'] else ' at ' + clock(e['start'])}"


def moved(name: str, start: datetime, now: datetime, new: datetime | None = None, minutes: int = 0, subject: str = "", all_day: bool = False) -> str:
    """The question before an event is changed. `name` says which it is and when it is now: "Padel, at 7 PM,". all_day: it still is."""
    if new:
        where = day_said(new.date(), now).removeprefix("on ") if all_day else clock(new) if new.date() == start.date() else f"{day_said(new.date(), now).removeprefix('on ')} at {clock(new)}"
        asks = f"Move {name} to {where}"
        extra = [f"make it {say_length(timedelta(minutes=minutes))} long"] if minutes else []
        extra += [f"call it {subject}"] if subject else []
        return f"{asks}{''.join(', and ' + x for x in extra)}?"
    if minutes:
        return f"Make {name} {say_length(timedelta(minutes=minutes))} long{f', and call it {subject}' if subject else ''}?"
    return f"Rename {name} to {subject}?"


def found_said(found: list[dict], now: datetime, how_long: bool = False, lasting: bool = False) -> str:
    """ "Padel is tomorrow at 7 PM, in Abdoun." """
    found = [timing.event_times(e, timing.local) for e in found]
    e = found[0]
    said = f"{e['subject']} is {when_said(e, now)}{', in ' + e['location'] if e['location'] else ''}"
    if how_long and e["start"].timestamp() > now.timestamp():
        left = timing.elapsed(e["start"], now)
        days = (e["start"].date() - now.date()).days
        said += f", {say_length(left)} from now" if left < timedelta(hours=20) else f", {days} day{'' if days == 1 else 's'} from now"
    if lasting and not e.get("all_day"):
        said += f", for {say_length(timing.elapsed(e['end'], e['start']))}"
    later = [when_said(x, now) for x in found[1:3]]
    return f"{said}{', and again ' + ' and '.join(later) if later else ''}."


def pick(text: str, starts: list[datetime], names: list[str], now: datetime) -> int | None:
    """Which of them "the second one", "tomorrow's" or "the 7 pm one" is. None if that isn't clear."""
    from ..files import _NTH, _PICK

    t = re.sub(r"'s\b", "", _digits(tidy(text)))
    m = _PICK.fullmatch(t)
    if m and isinstance(_NTH[m["nth"]], int) and not (m["the"] and m["nth"] == "one"):
        n = _NTH[m["nth"]]
        return n % len(starts) if n < len(starts) else None
    if len(t.split()) > 8 or re.match(r"(?:what|when|who|how|why|is|are|do|does|open|play|move|cancel|no|nope)\b", t):
        return None
    left = list(range(len(starts)))
    day = day_of(t, now)
    if day:
        left = [i for i in left if starts[i].date() == day or (starts[i].weekday() == day.weekday() and re.search(rf"\b{day:%A}\b", t, re.I))]
        left = left[:1] if len(left) > 1 and len({starts[i].time() for i in left}) == 1 else left
    c = re.search(rf"\b{_CLOCK}\b", t)
    if c:
        hour, minute, exact = read_clock(c[0])
        left = [i for i in left if starts[i].minute == minute and (starts[i].hour == hour if exact else starts[i].hour % 12 == hour % 12)]
    if not day and not c:
        words = [w for w in re.findall(r"\w+", t) if w not in ("the", "one", "with", "my", "it", "s", "yes", "yeah")]
        left = [i for i in left if words and all(re.search(rf"\b{re.escape(w)}", names[i].lower()) for w in words)]
    return left[0] if len(left) == 1 else None


def free(events: list[dict], lessons: list[dict] | None, day: date, wanted: str, now: datetime) -> str:
    """When there is nothing on that day. wanted: "", a part of the day, or a time as HH:MM.
    lessons: the day's, or None if they aren't known, in which case a school day is said to be a guess."""
    midnight = datetime.combine(day, datetime.min.time())
    busy = [(e["start"], e["end"], f"{e['subject']} at {clock(e['start'])}") for e in events if not e["all_day"]]
    if lessons:
        first, last = min(x["start"] for x in lessons), max(x["end"] or x["start"] for x in lessons)
        busy.append((first, last, f"school from {clock(first)} to {clock(last)}"))
    busy.sort()
    whole = [e["subject"] for e in events if e["all_day"]]
    label = day_said(day, now)
    tail = f" It's marked {_and(whole)} all day." if whole else ""
    if lessons is None and day.weekday() not in (4, 5):  # school is Sunday to Thursday
        tail += " That's without your lessons, which I haven't got to hand."
    if ":" in wanted:
        at = midnight.replace(hour=int(wanted[:2]), minute=int(wanted[3:5]))
        on = [b for b in busy if b[0] <= at < b[1]]
        if on:
            return f"No, you have {_and([b[2] for b in on])} {label}, until {clock(max(b[1] for b in on))}.{tail}"
        soon = next((b for b in busy if at < b[0] <= at + timedelta(hours=2)), None)
        return f"Yes, you're free at {clock(at)} {label}{', but you have ' + soon[2] if soon else ''}.{tail}"
    opens, closes = PARTS.get(wanted, (FIRST, LAST))
    start, end = midnight.replace(hour=opens), midnight.replace(hour=closes)
    late = start < now
    if late:
        start = now.replace(second=0, microsecond=0)
    span_said = f"{label} {wanted}" if wanted and label != "today" else f"this {wanted}" if wanted else label
    if start >= end:
        return f"There's not much left of {'today' if day == now.date() else label}, {'but nothing more is on' if not [b for b in busy if b[1] > now] else 'and you still have ' + _and([b[2] for b in busy if b[1] > now])}.{tail}"
    there = [b for b in busy if b[0] < end and b[1] > start]
    if not there:
        return f"You're free {'the rest of today' if late and not wanted else 'all day ' + label if not wanted else span_said}.{tail}"
    gaps, at = [], start
    for b in there:
        if b[0] - at >= SHORTEST:
            gaps.append((at, b[0]))
        at = max(at, b[1])
    if end - at >= SHORTEST:
        gaps.append((at, end))
    said = [f"until {clock(b)}" if a == start else f"after {clock(a)}" if b == end else f"from {clock(a)} to {clock(b)}" for a, b in gaps]
    have = f"You have {_and([b[2] for b in there])} {span_said}."
    return f"{have} {f'You are free {_and(said)}' if said else 'That leaves no time free'}.{tail}"


def _and(items: list[str]) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"
