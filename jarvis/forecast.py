"""The part of the forecast that was asked about: "what's the weather tonight?", "will it rain this afternoon?", "what's the
weather this week?", "when is sunset?". All of it is in what weather.py has fetched already, so no model is asked.

answer() gives None for anything else, or when the forecast doesn't reach that far, and a model takes it.
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import date, datetime, timedelta

from .weather_advice import LIKELY, POSSIBLE, _celsius, local_now, rain_time

HOURS = {"morning": (6, 12), "afternoon": (12, 18), "evening": (17, 23), "night": (20, 24)}
_DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_PART = (rf"(?P<part>tonight|this (?:morning|afternoon|evening)|(?:tomorrow|{'|'.join(f'(?:on )?{d}' for d in _DAYS)}) (?:morning|afternoon|evening|night))")
_LONG = r"(?P<long>(?:for |over |in )?(?:this week|the (?:coming |next )?week|the (?:next|coming) (?:few |couple of )?days|(?:this|the) weekend|(?:the )?(?:rest of the|next (?:three|four|five|3|4|5)) (?:week|days)))"
_WHEN = rf"(?:(?:for |in )?{_PART}|{_LONG})"
_BE = r"(?:is it|will it|is it going to|is it gonna)(?: be)?"
_KINDS = [(kind, re.compile(rf"(?:and |so )?(?:{said}) {_WHEN}")) for kind, said in (
    ("rain", rf"{_BE} (?:rain|raining|rainy|wet)|(?:is there |will there be )?any rain|(?:do|will|should) i (?:need|take|bring) (?:an|my) umbrella|chances? of rain|what(?:'s| is) the chance of rain"),
    ("warmth", rf"{_BE} (?:cold|hot|warm|chilly|freezing)(?: out| outside)?|how (?:cold|hot|warm) (?:is it going to be|will it be|will it get|is it|does it get)|"
               r"(?:do|will|should) i (?:need|take|bring|wear) (?:a |my )?(?:warm )?(?:jacket|coat|jumper|hoodie|sweater)|what(?:'s| is| will)(?: be)? the temperature(?: be)?"),
    ("all", r"(?:(?:what|how)(?:'s| is)|check|show me|tell me|give me) (?:the )?(?:weather|forecast)(?: (?:like|looking|going to be(?: like)?|looking like))?|"
            r"(?:what|how) will (?:the weather|it) be(?: like)?|(?:the )?(?:weather|forecast)|what(?:'s| is) it (?:going to be )?like (?:out|outside)"))]
_SUN = re.compile(r"(?:(?:when|what time)(?:'s| is| will be| does| will)?|tell me) ?(?:the )?(?P<which>sunset|sunrise|sun (?:set|rise|go down|come up)|it get (?:dark|light)|(?:it )?going to get dark)"
                  r"(?P<day> (?:today|tonight|tomorrow))?")

_RISES = ("sunrise", "sun rise", "sun come up", "it get light")
_COUNT = {"couple": 2, "three": 3, "3": 3, "four": 4, "4": 4, "five": 5, "5": 5}


def asked(text: str) -> bool:
    return _read(text) is not None


def _read(text: str):
    from .personality import normalize

    t = normalize(text)
    m = _SUN.fullmatch(t)
    if m:
        return "sun", m
    return next(((kind, m) for kind, rx in _KINDS if (m := rx.fullmatch(t))), None)


def answer(text: str, w: dict | None, user: str = "sir", weekend: int = 4, now: datetime | None = None) -> tuple[str, str] | None:
    """(what to say, the day it is about as YYYY-MM-DD). weekend: the day it starts, 0 being Monday."""
    found = _read(text)
    if not found or not w or not w.get("days"):
        return None
    kind, m = found
    now = now or local_now(w)
    if kind == "sun" and "tonight" in (m["day"] or "") and m["which"] in _RISES:
        return None
    if kind == "sun":
        return _sun(m, w, user, now)
    if m["long"]:
        return _days(kind, m["long"], w, user, now, weekend)
    return _hours(kind, m["part"], w, user, now)


def _that_day(w: dict, day: date) -> dict | None:
    return next((d for d in w["days"] if d["date"] == day.isoformat()), None)


def _sun(m: re.Match, w: dict, user: str, now: datetime):
    rises = m["which"] in _RISES
    ahead = (m["day"] or "").strip() == "tomorrow"
    for later in (1,) if ahead else (0, 1) if rises and not m["day"] else (0,):  # "when is sunrise?" at noon is tomorrow's
        d = _that_day(w, now.date() + timedelta(days=later))
        at = d and d.get("sunrise" if rises else "sunset")
        if not at:
            return None
        past = not later and at <= f"{now:%H:%M}"
        if past and rises and not m["day"]:
            continue
        hour, minute = int(at[:2]), int(at[3:5])
        clock = f"{hour % 12 or 12}:{minute:02d} {'AM' if hour < 12 else 'PM'}"
        verb = ("rose" if rises else "set") if past else "rises" if rises else "sets"
        return f"The sun {verb} at {clock}{' tomorrow' if later else ' today' if past else ''}, {user}.", d["date"]
    return None


def _chance(p: int) -> str:
    return "Very likely" if p >= 70 else "Quite possibly" if p >= POSSIBLE else "Probably not" if p >= 15 else "No"


def _wear(low: float, w: dict) -> str:
    c = _celsius(low, w)
    return "Wear a proper coat." if c <= 10 else "Take a jacket." if c <= 19 else "No jacket needed."


def _hours(kind: str, said: str, w: dict, user: str, now: datetime):
    said = said.removeprefix("on ")
    part = "night" if said == "tonight" else said.split()[-1]
    first = said.split()[0]
    if first in _DAYS:
        day = now.date() + timedelta(days=(_DAYS.index(first) - now.weekday()) % 7 or 7)
    else:
        day = now.date() + timedelta(days=first == "tomorrow")
    start, end = HOURS[part]
    if said == "tonight":
        start, end = (0, 6) if now.hour < 5 else (18, 24)
    d = _that_day(w, day)
    hours = [h for h in (d or {}).get("hours") or [] if start <= h["hour"] < end + (end == 24) and h["temp"] is not None and (day != now.date() or h["hour"] >= now.hour)]
    if not hours:
        return None  # it is over, or further off than the forecast
    place, name = w["place"], said if first not in _DAYS else f"on {said.capitalize()}"
    low, high = (round(f(h["temp"] for h in hours)) for f in (min, max))
    wet = max((h for h in hours if h["rain"] is not None), key=lambda h: h["rain"], default=None)
    rain = wet["rain"] if wet else None
    if kind == "rain":
        if rain is None:
            return None
        around = f" around {rain_time(wet['hour'])}" if rain >= 15 else ""
        return f"{_chance(rain)}, {user}. {rain} percent chance of rain in {place} {name}{around}.{' Take an umbrella.' if rain >= POSSIBLE else ''}", d["date"]
    span = f"{low} degrees" if low == high else f"between {low} and {high} degrees"
    if kind == "warmth":
        return f"{span[0].upper()}{span[1:]} in {place} {name}, {user}. {_wear(low, w)}", d["date"]
    sky = Counter(h["text"].lower() for h in hours).most_common(1)[0][0]
    then = "" if rain is None else f" {rain} percent chance of rain around {rain_time(wet['hour'])}." if rain >= 15 else " No rain."
    return f"{name[0].upper()}{name[1:]} in {place}: {sky}, {span}.{then}", d["date"]


def _days(kind: str, said: str, w: dict, user: str, now: datetime, weekend: int):
    days = [d for d in w["days"] if d["date"] >= now.date().isoformat() and d["max"] is not None and d["min"] is not None]
    if "weekend" in said:
        to_go = (weekend - now.weekday()) % 7
        second = to_go == 6  # it is its last day already
        dates = [now.date()] if second else [now.date() + timedelta(days=to_go + i) for i in (0, 1)]
        days = [d for d in days if d["date"] in {x.isoformat() for x in dates}]
        if len(days) < len(dates):
            return None
        name = "this weekend"
    else:
        count = next((n for word, n in _COUNT.items() if word in said.split()), 0)
        if "rest of the" in said:
            count = (weekend - now.weekday() - 1) % 7 + 1  # to the end of the weekdays
        if len(days) < max(count, 2):
            return None
        days = days[:count] if count else days
        if len(days) == 1:
            return None
        name = f"over the next {['', '', 'two', 'three', 'four', 'five', 'six', 'seven'][min(len(days), 7)]} days"

    def called(d) -> str:
        gap = (date.fromisoformat(d["date"]) - now.date()).days
        return ["today", "tomorrow"][gap] if gap < 2 else f"on {date.fromisoformat(d['date']):%A}"

    def listed(ds) -> str:
        names = [called(d) for d in ds]
        return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"
    place = w["place"]
    likely, maybe = [d for d in days if (d.get("rain") or 0) >= LIKELY], [d for d in days if POSSIBLE <= (d.get("rain") or 0) < LIKELY]
    known = all(d.get("rain") is not None for d in days)
    wet = ", and ".join(x for x in (f"rain is likely {listed(likely)}" if likely else "", f"possible {listed(maybe)}" if likely and maybe else f"rain is possible {listed(maybe)}" if maybe else "") if x)
    dry = "it looks dry" if known else ""
    if kind == "rain":
        if not wet and not known:
            return None
        return (f"Yes, {user}. In {place} {wet}." if likely else f"Possibly, {user}. In {place} {wet}." if wet else f"No, {user}. It looks dry in {place} {name}."), days[0]["date"]
    highs, lows = [round(d["max"]) for d in days], [round(d["min"]) for d in days]
    top = f"highs from {min(highs)} to {max(highs)}" if min(highs) != max(highs) else f"highs of {highs[0]}"
    if kind == "warmth":
        return f"{name[0].upper()}{name[1:]} in {place}, {top} and nights down to {min(lows)}, {user}. {_wear(max(highs), w)}", days[0]["date"]
    tail = f" {(wet or dry)[0].upper()}{(wet or dry)[1:]}." if wet or dry else ""
    return f"{name[0].upper()}{name[1:]} in {place}: {top}, nights down to {min(lows)}.{tail}", days[0]["date"]
