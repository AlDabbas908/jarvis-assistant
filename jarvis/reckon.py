"""Sums, dates and clocks, answered on this PC: "what's 15 percent of 240?", "how many days until Christmas?",
"what day is the 25th?", "what time is it in London?". Only what is plainly one of these; the rest is for a model."""
from __future__ import annotations

import math
import random
import re
from datetime import date, datetime, timedelta

from .request_words import after_preface
from .reminders import _CLOCK, _ONES, _TENS, _WEEKDAYS, read_clock, say_length

_MONTHS = "january february march april may june july august september october november december".split()
_WORD = "|".join([*_ONES, *_TENS, "hundred", "thousand", "million", "and"])
_N = rf"(?:minus )?(?:\d[\d,]*(?:\.\d+)?|(?:an? )?(?:{_WORD})(?:[ -](?:{_WORD}))*)"
_ASK = r"(?:(?:and )?(?:what(?:'s| is| are)|how much is|calculate|work out|tell me) )?"
_SUM = re.compile(rf"{_ASK}(?P<a>{_N}) (?P<op>plus|add|minus|take away|times|multiplied by|x|divided by|over|to the power of) (?P<b>{_N})")
_PERCENT = re.compile(rf"{_ASK}(?P<a>{_N}) ?(?:%|percent|per cent) (?:of|off) (?P<b>{_N})")
_ROOT = re.compile(rf"{_ASK}(?:the )?square root of (?P<a>{_N})")
_SQUARE = re.compile(rf"{_ASK}(?P<a>{_N}) (?P<p>squared|cubed)")

_OF = re.compile(rf"{_ASK}(?P<how>double|twice|triple|(?:half|a (?:quarter|third)|three quarters|two thirds) of) (?P<a>{_N})")
_ADD = re.compile(rf"add (?P<a>{_N}?) (?:and|to|plus) (?P<b>{_N})")
_TIMES = {"half": 0.5, "double": 2, "twice": 2, "triple": 3, "a quarter": 0.25, "a third": 1 / 3, "three quarters": 0.75, "two thirds": 2 / 3}
# What each is in the first of its kind.
_UNITS = {unit: (kind, size) for kind, sizes in {
    "length": {"metre meter m": 1, "kilometre kilometer km kilo": 1000, "centimetre centimeter cm": 0.01, "millimetre millimeter mm": 0.001,
               "mile": 1609.344, "yard": 0.9144, "foot feet ft": 0.3048, "inch inches": 0.0254},
    "weight": {"kilogram kg kilo": 1000, "gram g": 1, "milligram mg": 0.001, "pound lb": 453.59237, "ounce oz": 28.349523125, "stone": 6350.29318, "tonne": 1_000_000},
    "volume": {"litre liter l": 1, "millilitre milliliter ml": 0.001},
    "time": {"second sec": 1, "minute min": 60, "hour": 3600, "day": 86400, "week": 604800},
    "size": {"megabyte mb": 1, "gigabyte gb": 1000, "terabyte tb": 1_000_000},
    "heat": {"celsius centigrade": 0, "fahrenheit": 0},
}.items() for names, size in sizes.items() for name in names.split() if name != "kilo" or kind == "weight" for unit in (name, f"{name}s")}
_U = "|".join(sorted(_UNITS, key=len, reverse=True))
_CONVERT = re.compile(rf"(?:{_ASK}|convert )(?P<n>{_N}) ?(?:degrees? )?(?P<a>{_U}) (?:in|to|into|as) (?:degrees? )?(?P<b>{_U})")
_HOW_MANY = re.compile(rf"how many (?P<b>{_U}) (?:are |is )?(?:there )?(?:are )?(?:in|is|are) (?P<n>{_N}|an?|one) (?P<a>{_U})")
_ORD = r"(?:the )?(?P<d>\d{1,2})(?:st|nd|rd|th)?"
_MONTH = "|".join(_MONTHS)
_ON = rf"(?:{_ORD}(?: (?:of )?(?P<m>{_MONTH}))?|(?P<m2>{_MONTH}) {_ORD.replace('?P<d>', '?P<d2>')})"
_WHAT_DAY = re.compile(rf"what day(?: of the week)?(?:'s| is| will be| falls on)? (?:it )?(?:on )?(?:{_ON}|(?P<named>christmas(?: day| eve)?|new year(?:'s)?(?: day| eve)?))(?: on)?")
_WHAT_DATE = re.compile(rf"(?:what(?:'s| is)(?: the)? date|what date is(?: it)?|what day is(?: it)?|what(?:'s| is) the day)(?: on)? (?:(?P<next>next |this )?(?P<w>{'|'.join(_WEEKDAYS)})|(?P<tom>tomorrow)|(?P<yes>yesterday))|"
                        rf"what (?:day|date) (?:was it |was )(?P<yes2>yesterday)|(?:what(?:'s| is) )?(?P<tom2>tomorrow)'s date")
_DAYS_TO = re.compile(rf"how (?P<unit>many days|long|many weeks)(?: is it| are there| is there)?(?: left)?(?: until| till| to| before) (?:(?P<named>christmas(?: day| eve)?|(?:the )?new year(?:'s)?(?: day| eve)?|the weekend)|"
                      rf"(?P<w>{'|'.join(_WEEKDAYS)})|{_ON})")
_LONG_TO = re.compile(rf"how (?:long|much time|many (?:hours|minutes))(?: is it| is there| do i have| have i got)?(?: left)?(?: until| till| to| before) (?P<c>{_CLOCK})")
_YEAR = re.compile(r"what(?:'s| is)? (?:the )?(?P<u>year|month)(?: is it| are we in)?(?: now)?")
_THERE = re.compile(r"(?:what(?:'s| is) the time|what time is it|(?:the )?time)(?: (?:right )?now)? in (?P<p>[a-z .]+?)(?: (?:right )?now)?")
_COIN = re.compile(r"(?:flip|toss) a coin|heads or tails")
_DICE = re.compile(r"(?:roll|throw) (?:a|the|some|two) (?:dice|die)")
_PICK = re.compile(rf"(?:pick|choose|give me|think of) a (?:random )?number (?:between|from) (?P<a>{_N}) (?:and|to) (?P<b>{_N})")

ZONES = {"london": "Europe/London", "the uk": "Europe/London", "england": "Europe/London", "paris": "Europe/Paris", "france": "Europe/Paris",
         "berlin": "Europe/Berlin", "germany": "Europe/Berlin", "madrid": "Europe/Madrid", "spain": "Europe/Madrid", "rome": "Europe/Rome", "italy": "Europe/Rome",
         "amsterdam": "Europe/Amsterdam", "istanbul": "Europe/Istanbul", "turkey": "Europe/Istanbul", "moscow": "Europe/Moscow", "cairo": "Africa/Cairo",
         "egypt": "Africa/Cairo", "amman": "Asia/Amman", "jordan": "Asia/Amman", "beirut": "Asia/Beirut", "lebanon": "Asia/Beirut", "jerusalem": "Asia/Jerusalem",
         "palestine": "Asia/Hebron", "damascus": "Asia/Damascus", "syria": "Asia/Damascus", "baghdad": "Asia/Baghdad", "iraq": "Asia/Baghdad",
         "riyadh": "Asia/Riyadh", "jeddah": "Asia/Riyadh", "saudi": "Asia/Riyadh", "saudi arabia": "Asia/Riyadh", "kuwait": "Asia/Kuwait", "doha": "Asia/Qatar",
         "qatar": "Asia/Qatar", "dubai": "Asia/Dubai", "abu dhabi": "Asia/Dubai", "the uae": "Asia/Dubai", "india": "Asia/Kolkata", "mumbai": "Asia/Kolkata",
         "delhi": "Asia/Kolkata", "singapore": "Asia/Singapore", "beijing": "Asia/Shanghai", "shanghai": "Asia/Shanghai", "china": "Asia/Shanghai",
         "hong kong": "Asia/Hong_Kong", "tokyo": "Asia/Tokyo", "japan": "Asia/Tokyo", "seoul": "Asia/Seoul", "korea": "Asia/Seoul", "sydney": "Australia/Sydney",
         "melbourne": "Australia/Melbourne", "new york": "America/New_York", "boston": "America/New_York", "washington": "America/New_York",
         "miami": "America/New_York", "toronto": "America/Toronto", "chicago": "America/Chicago", "houston": "America/Chicago", "denver": "America/Denver",
         "los angeles": "America/Los_Angeles", "la": "America/Los_Angeles", "san francisco": "America/Los_Angeles", "california": "America/Los_Angeles",
         "vancouver": "America/Vancouver"}


def _tidy(text: str) -> str:
    from .actions.runner import plain

    t = plain(after_preface(text)).lower().replace("×", " x ").replace("*", " x ").replace("÷", " divided by ").replace("+", " plus ").replace("/", " over ")
    t = re.sub(r"(?<=\d) ?- ?(?=\d)", " minus ", t)
    t = re.sub(r"(?<=\d)x(?=\d)", " x ", t)
    t = re.sub(r"\b([ap])\.m\b\.?", r"\1m", t)
    t = re.sub(r"[?!]|,(?!\d)|\.(?!\d)", " ", t)
    t = re.sub(rf"\b(until|till|to|before) ({'|'.join(list(_ONES)[1:13])})\b(?= ?(?:am|pm|o'clock|$))", lambda m: f"{m[1]} {_ONES[m[2]]}", t)
    return re.sub(r"\s+", " ", t).strip()


def number(said: str) -> float | None:
    """ "a hundred and five" -> 105."""
    said = said.strip()
    sign = -1 if said.startswith("minus ") else 1
    said = said.removeprefix("minus ")
    if said[:1].isdigit():
        if "," in said and not re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?", said):
            return None  # "1,5" is one and a half where he may be from, never 15
        return sign * float(said.replace(",", ""))
    total = part = 0
    words = re.split(r"[ -]", said)
    if words[0] == "and" or words[-1] == "and":
        return None
    for w in words:
        if w in _ONES or w in _TENS:
            n = _ONES.get(w, _TENS.get(w, 0))
            if part % 10 or (part % 100 and n > 9) or (part and not n):
                return None  # "nineteen ninety": a year, or two numbers
            part += n
        elif w == "hundred":
            part = (part or 1) * 100
        elif w in ("thousand", "million"):
            total, part = total + (part or 1) * (1000 if w == "thousand" else 1_000_000), 0
        elif w not in ("a", "an", "and"):
            return None
    return sign * (total + part)


def _say(n: float) -> str:
    if n == round(n) and abs(n) < 1e15:
        return f"{round(n):,}"
    s = f"{n:,.4f}".rstrip("0").rstrip(".") if abs(n) < 1 else f"{n:,.2f}".rstrip("0").rstrip(".")
    return s if math.isclose(float(s.replace(",", "")), n, rel_tol=1e-9) else f"about {s}"


def _convert(n: float | None, a: str, b: str) -> str | None:
    (kind, size), (other, into) = _UNITS[a], _UNITS[b]
    if n is None or kind != other or size == into and kind != "heat" or a[:1] == b[:1] and kind == "heat":
        return None
    if kind == "heat":
        got = (n - 32) / 1.8 if a.startswith("f") else n * 1.8 + 32
        return f"{_say(round(got, 1))} degrees {b.capitalize()}."
    got = n * size / into
    if 0 < abs(got) < 0.001:
        return None
    near = float(f"{got:.3g}") if abs(got) < 100 else round(got)
    exact = math.isclose(near, got, rel_tol=1e-9)
    whole = f"{round(got):,}" if abs(got - round(got)) < 1e-9 * max(1, abs(got)) else f"{near:,.10g}"
    return f"{'' if exact or whole == f'{round(got):,}' and abs(got - round(got)) < 1e-9 * max(1, abs(got)) else 'About '}{whole} {_unit(b, whole)}."


_FULL = {"m": "metres", "km": "kilometres", "cm": "centimetres", "mm": "millimetres", "ft": "feet", "foot": "feet", "kg": "kilograms", "g": "grams", "mg": "milligrams",
         "lb": "pounds", "oz": "ounces", "l": "litres", "ml": "millilitres", "sec": "seconds", "min": "minutes", "mb": "megabytes", "gb": "gigabytes",
         "tb": "terabytes", "inch": "inches"}


def _unit(b: str, count: str) -> str:
    b = b if b in ("feet", "inches") else b.removesuffix("s")
    many = _FULL.get(b) or (b if b in ("feet", "inches", "stone") else f"{b}s")
    return {"feet": "foot", "inches": "inch"}.get(many, many.removesuffix("s")) if count == "1" else many


def _sum(t: str) -> str | None:
    # Strip a conversational lead-in or tail only for a complete calculation. Leave requests
    # for hints, quizzes, explanations and other tasks to the normal conversation.
    t = re.sub(r"^(?:(?:quick(?: one| question)?|hang on|wait|sorry|just tell me|what does|what do you get for) )+", "", t)
    t = re.sub(r" (?:is (?:what|how much)|comes? to what|equal(?:s)?|please|just the answer|give me the answer)$", "", t)
    m = _PERCENT.fullmatch(t)
    if m:
        a, b = number(m["a"]), number(m["b"])
        if a is None or b is None:
            return None
        return f"{_say(b - a * b / 100)}." if " off " in t else f"{_say(a * b / 100)}."
    m = _ROOT.fullmatch(t)
    if m:
        a = number(m["a"])
        return None if a is None or a < 0 else f"{_say(math.sqrt(a))}."
    m = _SQUARE.fullmatch(t)
    if m:
        a = number(m["a"])
        return None if a is None or abs(a) > 1e4 else f"{_say(a ** (2 if m['p'] == 'squared' else 3))}."
    m = _CONVERT.fullmatch(t) or _HOW_MANY.fullmatch(t)
    if m:
        return _convert(1 if m["n"] in ("a", "an") else number(m["n"]), m["a"], m["b"])
    m = _OF.fullmatch(t)
    if m:
        a = number(m["a"])
        return None if a is None or abs(a) > 1e9 else f"{_say(a * _TIMES[m['how'].removesuffix(' of')])}."
    m = _ADD.fullmatch(t)
    if m:
        a, b = number(m["a"]), number(m["b"])
        return None if a is None or b is None else f"{_say(a + b)}."
    m = _SUM.fullmatch(t)
    if not m:
        return None
    a, b, op = number(m["a"]), number(m["b"]), m["op"]
    if a is None or b is None or max(abs(a), abs(b)) > 1e9 or (a, b, op) in ((24, 7, "over"), (9, 11, "over")):
        return None
    if op in ("divided by", "over"):
        return f"{_say(a / b)}." if b else "You can't divide by zero."
    if op == "to the power of":
        return f"{_say(a ** b)}." if a > 0 and abs(b) <= 12 and a <= 100 and a ** b < 1e15 else None
    return f"{_say(a + b if op in ('plus', 'add') else a - b if op in ('minus', 'take away') else a * b)}."


def _next(today: date, day: int, month: int | None) -> date | None:
    """The next time that date comes round, today included."""
    for i in range(14 if month is None else 9):
        y, mo = (today.year + (today.month - 1 + i) // 12, (today.month - 1 + i) % 12 + 1) if month is None else (today.year + i, month)
        try:
            d = date(y, mo, day)
        except ValueError:
            continue
        if d >= today:
            return d
    return None


def _named(said: str, today: date, weekend: int) -> date | None:
    said = said.removeprefix("the ")
    if said == "weekend":
        return today + timedelta(days=(weekend - today.weekday()) % 7)
    month, day = (12, 24 if "eve" in said else 25) if "christmas" in said else (12, 31) if said.endswith("eve") else (1, 1)
    return _next(today, day, month)


def _date_in(m: re.Match, today: date, weekend: int = 4) -> date | None:
    g = m.groupdict()
    if g.get("named"):
        return _named(g["named"], today, weekend)
    if g.get("w"):
        return today + timedelta(days=(_WEEKDAYS.index(g["w"]) - today.weekday()) % 7 or 7)
    day, month = g.get("d") or g.get("d2"), g.get("m") or g.get("m2")
    return _next(today, int(day), _MONTHS.index(month) + 1 if month else None) if day else None


def _full(d: date) -> str:
    th = "th" if 11 <= d.day <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(d.day % 10, "th")
    return f"{d:%A} the {d.day}{th} of {d:%B}"


def by_chance(text: str) -> bool:
    """Another roll wouldn't tell us anything about the last one."""
    t = _tidy(text)
    return any(pattern.fullmatch(t) for pattern in (_COIN, _DICE, _PICK))


def answer(text: str, user: str = "sir", now: datetime | None = None, weekend: int = 4) -> str | None:
    """weekend: the day it starts, 0 being Monday."""
    now = now or datetime.now()
    today, t = now.date(), _tidy(text)
    if not t or len(t.split()) > 14:
        return None
    said = _sum(t)
    if said:
        return said
    m = _WHAT_DAY.fullmatch(t)
    if m:
        d = _date_in(m, today)
        return f"{_full(d)}{f' {d.year}' if d.year != today.year else ''}." if d else None
    m = _WHAT_DATE.fullmatch(t)
    if m:
        if m["next"] == "next ":
            return None  # which one is "next Friday"?
        d = today + timedelta(days=1) if m["tom"] or m["tom2"] else today - timedelta(days=1) if m["yes"] or m["yes2"] else _date_in(m, today)
        return f"{_full(d)}."
    m = _LONG_TO.fullmatch(t)
    if m and (not m["c"].isdigit() or "days" not in t):
        hour, minute, exact = read_clock(m["c"])
        if hour > 23 or minute > 59:
            return None
        at = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        while at <= now:
            at += timedelta(days=1) if exact else timedelta(hours=12)
        return f"{say_length(at - now).capitalize()}, {user}."
    m = _DAYS_TO.fullmatch(t)
    if m:
        d = _date_in(m, today, weekend)
        if not d or (m["unit"] == "long" and m["d"] and not m["m"] and not re.search(r"\d(?:st|nd|rd|th)", t)):
            return None
        days = (d - today).days
        if not days:
            return f"That's today, {user}."
        weeks = days // 7
        if m["unit"] == "many weeks" and weeks:
            over = days % 7
            return f"{weeks} week{'' if weeks == 1 else 's'}{f' and {over} day' + ('' if over == 1 else 's') if over else ''}, {user}."
        return f"{'One day' if days == 1 else f'{days} days'}, {user}."
    m = _YEAR.fullmatch(t)
    if m:
        return f"It's {now.year if m['u'] == 'year' else format(now, '%B')}."
    m = _THERE.fullmatch(t)
    if m and m["p"] in ZONES:
        try:
            from zoneinfo import ZoneInfo

            there = now.astimezone(ZoneInfo(ZONES[m["p"]]))
        except (ImportError, LookupError, OSError):  # Windows without the tzdata package
            return None
        off = (there.date() - today).days
        place = m["p"].title().replace("The Uk", "the UK").replace("The Uae", "the UAE")
        return f"It's {there.strftime('%I:%M %p').lstrip('0')}{' tomorrow' if off > 0 else ' yesterday' if off < 0 else ''} in {'LA' if place == 'La' else place}, {user}."
    if _COIN.fullmatch(t):
        return random.choice(["Heads.", "Tails."])
    if _DICE.fullmatch(t):
        n = [random.randint(1, 6) for _ in range(2 if "two" in t or "some" in t else 1)]
        return " and ".join(map(str, n)) + "."
    m = _PICK.fullmatch(t)
    if m:
        a, b = number(m["a"]), number(m["b"])
        return f"{random.randint(int(min(a, b)), int(max(a, b)))}." if a is not None and b is not None else None
    return None
