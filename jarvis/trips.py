"""Trips: "I'm going to Petra from Friday to Sunday", "packing list for Petra", "what's the weather for my trip?".

He keeps the place and the dates, gives the forecast for those days rather than for today, keeps a packing list
that can be ticked off by voice or on the display, and speaks up the evening before with what is still to pack.
No model call. Anything put in a way this doesn't follow goes to the model, which has a `trip` action of its own
(see actions/runner.py). Nothing is ever booked or paid for.

"I'm going to ..." is said about the gym and a friend's house too, so on its own it only counts as a trip with a
day in it and a town on the map that is a drive away. "My trip to ...", "I'm flying to ..." are taken at their word.
"""
from __future__ import annotations

import json
import math
import re
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path

from .actions.runner import plain
from .commands import ANOTHER_STEP
from .headsup import _clock
from .personality import _suffix, _weather_line
from .reminders import _ONES, Reminder, tidy

REMIND_AT = "19:00"
REACH = 14                  # days ahead the forecast covers
FORECAST_KEPT = 30 * 60     # seconds
TALKING = 10 * 60           # how long "there" means the trip last talked about
ANSWERING = 3 * 60          # and "Friday to Sunday" answers "When are you going?"
A_DRIVE = 60                # km from home: nearer than this, "I'm going to ..." is an errand
FAR_AHEAD, LONGEST = 366, 90  # days
UNDATED_KEPT = timedelta(days=30)
MOST_SPOKEN = 4
WEEKEND_FRI_SAT = {"JO", "EG", "SA", "KW", "QA", "BH", "OM", "IQ", "SY", "YE", "PS", "DZ", "LY", "SD"}

# ---------- when ----------
_WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
_COUNT = r"(?:\d{1,2}|a couple of|a|an|" + "|".join(list(_ONES)[1:15]) + ")"
_WD, _MO = "|".join(_WEEKDAYS), "|".join(_MONTHS)
_NTH = r"\d{1,2}(?:st|nd|rd|th)"
_DAY = (rf"(?:today|tonight|(?:the )?day after tomorrow|tomorrow|(?:this coming |this |next |coming )?(?:{_WD})(?: the {_NTH})?(?! \d)|"
        rf"(?:the )?\d{{1,2}}(?:st|nd|rd|th)?(?: of)? (?:{_MO})|(?:{_MO})(?: the)? \d{{1,2}}(?:st|nd|rd|th)?|the {_NTH}|"
        rf"in {_COUNT} (?:days?|weeks?))")
_CLOCK = r"(?: (?:early )?(?:morning|afternoon|evening|night))?(?: at \d{1,2}(?::\d\d)?(?: ?[ap]m)?)?"
_LENGTH = rf"(?:{_COUNT} (?:days?|nights?|weeks?)|a fortnight|(?:the|a|a long) weekend)"
_RANGE = re.compile(
    rf"\b(?:(?:on|from|between|leaving|starting|leaving on|starting on|going on) )?(?:"
    rf"(?P<a>{_DAY}|(?:the )?\d{{1,2}}(?:st|nd|rd|th)?){_CLOCK} (?:to|till|until|through|and|and back(?: on)?|coming back(?: on)?|back on) (?P<b>{_DAY}|(?:the )?\d{{1,2}}(?:st|nd|rd|th)?)|"
    rf"(?P<one>{_DAY})|(?P<w>(?:over |for )?(?:this |the |next )(?:coming )?weekend)){_CLOCK}\b")
_FOR = re.compile(rf"\bfor (?P<n>{_LENGTH})\b")
_UNTIL = re.compile(rf"\b(?:until|till|coming back|back|returning)(?: on)? (?P<b>{_DAY}){_CLOCK}\b")


def _count(said: str) -> int:
    return 1 if said in ("a", "an") else 2 if said == "a couple of" else int(said) if said.isdigit() else _ONES[said]


def _month_day(year: int, month: int, day: int, floor: date) -> date | None:
    """That day in the first year (or, with no month said, month) that isn't before `floor`."""
    try:
        at = date(year, month, day)
        return at if at >= floor else date(year + 1, month, day)
    except ValueError:
        return None


def _day(said: str, today: date, after: date | None = None) -> date | None:
    """The day meant by "next friday", "the 5th of january". after: it ends something that starts then."""
    floor = after or today
    if "after tomorrow" in said:
        return today + timedelta(days=2)
    if said in ("today", "tonight"):
        return today
    if said == "tomorrow":
        return today + timedelta(days=1)
    m = re.fullmatch(rf"in ({_COUNT}) (day|week)s?", said)
    if m:
        return today + timedelta(days=_count(m[1]) * (7 if m[2] == "week" else 1))
    month = re.search(_MO, said)
    number = re.search(r"\d{1,2}", said)
    if month and number:
        return _month_day(floor.year, _MONTHS.index(month[0]) + 1, int(number[0]), floor)
    if number:  # "the 5th", or "friday the 5th"
        for ahead in range(13):
            y, mo = divmod(floor.month - 1 + ahead, 12)
            try:
                at = date(floor.year + y, mo + 1, int(number[0]))
            except ValueError:
                continue
            if at >= floor:
                return at
        return None
    weekday = re.search(_WD, said)
    if not weekday:
        return None
    wanted = _WEEKDAYS.index(weekday[0])
    if after:
        return after + timedelta(days=(wanted - after.weekday() - 1) % 7 + 1)
    if said.startswith("next "):  # the one in next week, which begins on Monday
        return today + timedelta(days=7 - today.weekday() + wanted)
    ahead = (wanted - today.weekday()) % 7
    return today + timedelta(days=ahead or (0 if said.startswith("this ") else 7))


def _length(said: str) -> int:
    """Days from the first to the last: "two nights" -> 2, "three days" -> 2."""
    if "weekend" in said:
        return 2 if "long" in said else 1
    if "fortnight" in said:
        return 14
    count, unit = said.rsplit(" ", 1)
    return _count(count) * 7 if unit.startswith("week") else _count(count) - unit.startswith("day")


def find_dates(t: str, today: date, weekend: int = 5) -> tuple[date | None, date | None, str]:
    """(first day, last day, the rest of the words) of a tidied request. A last day alone ("until Sunday",
    "for two days") comes back as (None, that day or None, rest). weekend: the weekday it starts on."""
    start = end = None
    length = None
    n = _FOR.search(t)
    if n:
        length = _length(n["n"])
        if n["n"] == "the weekend" and not _RANGE.search(t[:n.start()] + " " + t[n.end():]):
            length = None
        else:
            t = f"{t[:n.start()]} {t[n.end():]}"
    for m in _RANGE.finditer(t):
        a, b = m["a"], m["b"]
        if m["w"]:
            ending = today.weekday() == (weekend + 1) % 7  # this one is half over
            start = today + timedelta(days=(weekend - today.weekday()) % 7 + (7 if "next" in m["w"] and not ending else 0))
            if ending and "next" not in m["w"]:
                start = today
            end = start + timedelta(days=(weekend + 1 - start.weekday()) % 7)
        elif a:
            if not re.search(rf"{_WD}|{_MO}|\dth|\dst|\dnd|\drd|to|in ", f"{a} {b}") or (a.isdigit() and b.isdigit()):
                continue  # "from 5 to 8" is a time
            month = re.search(_MO, b)
            if re.fullmatch(r"(?:the )?\d{1,2}(?:st|nd|rd|th)?", a) and month:  # "the 5th to the 8th of January"
                day_a, day_b = int(re.search(r"\d+", a)[0]), int(re.search(r"\d+", b)[0])
                which = _MONTHS.index(month[0]) + 1
                a = f"{day_a} {_MONTHS[which - 1 if day_a <= day_b else which - 2]}"
            start = _day(a, today)
            end = _day(b, today, start) if start else None
            if start and not end:
                start = None
        elif re.search(r"\b(?:until|till|back|returning) $", t[:m.start()]):
            continue  # it says when the trip ends
        else:
            start = _day(m["one"], today)
        if start:
            t = f"{t[:m.start()]} {t[m.end():]}"
            break
    m = _UNTIL.search(t)
    if m:
        end = _day(m["b"], today, start or today)
        t = f"{t[:m.start()]} {t[m.end():]}"
    if start and length is not None and not m:
        end = start + timedelta(days=length)
    if start:
        end = end or start
        if not (0 <= (start - today).days <= FAR_AHEAD and 0 <= (end - start).days <= LONGEST):
            start = end = None
    elif length is not None and end is None:
        end = timedelta(days=length)  # from whenever the trip starts
    return start, end, re.sub(r"\s+", " ", t).strip()


def say_day(d: date, month: bool = True) -> str:
    return f"{d.strftime('%A')} the {d.day}{_suffix(d.day)}" + (f" of {d.strftime('%B')}" if month else "")


def say_days(a: date, b: date) -> str:
    return say_day(a) if a == b else f"{say_day(a, a.month != b.month)} to {say_day(b)}"


# ---------- where ----------
_P = r"(?P<{}>[^\W\d][\w' ]{{1,40}}?)"
_TAIL = r"(?: (?:with|for|to (?:see|visit|go)|by|because|so|where) .+)?"
_NOT_A_PLACE = re.compile(
    r"(?:a|an|my|our|his|her|their|your|this|that|some|it|there|here|him|them|me|us|you)\b.*|.*'s?|.*\b(?:exam|test|lesson|class|meeting|party|match|game|"
    r"trip|session|interview|appointment|day|night|week|weekend|time)|(?:the )?(?:bed|sleep|school|work|class|home|house|town|uni|university|college|gym|mall|shops?|"
    r"store|beach|pool|park|doctor|dentist|hospital|airport|cinema|mosque|church|library|office|barber|bathroom|toilet|lunch|dinner|breakfast|practice|"
    r"training|holiday|vacation|camp|camping|hiking|skiing|swimming|sea|hotel|city|desert|mountains?|padel|football|gaming|work out)|(?:be|have|do|get|make|go|try|take|see|say|ask)\b.*")
_SORT = r"(?:(?:little|quick|short|long|big|family|school|class|weekend|day|business|work|road|hiking|camping|ski|skiing|diving|surf|upcoming|next|summer|winter|two|three) )*"
_TRIP = rf"(?:my|our|the|this|that|a) {_SORT}(?:trip|holiday|vacation)(?: (?:to|in) {_P.format('p')})?"
_PLAN = re.compile(
    rf"(?:(?:i|we)(?:'ve| have|'ve got| have got| got)|there's|there is|i'm planning|we're planning|i am planning|(?:help me )?plan|plan me|let's plan|add|save|keep track of|remember|"
    rf"i'm going on|we're going on|i am going on|we are going on|i'm taking|we're taking) {_TRIP.replace('?P<p>', '?P<p1>')}(?: (?:planned|coming up|booked))?{_TAIL}|"
    rf"(?:i'm|we're|i am|we are|i'll be|we'll be|i will be) (?:flying|travelling|traveling|on a trip|off on a trip) (?:out )?to {_P.format('p2')}{_TAIL}|"
    rf"(?:my|our|the) (?:trip|flight|holiday) to {_P.format('p3')} ?(?:is|starts|leaves|will be)?(?: (?:on|from))?{_TAIL}")
_GOING = re.compile(rf"(?:(?:i'm|we're|i am|we are|i'll be|we'll be|i|we) )?(?:(?:going|heading|driving|off|away)(?: away| down| up| over| out)? (?:to(?: be in)?|in)|"
                    rf"leav(?:e|ing)(?: home)? for|visiting|staying in) {_P.format('p')}{_TAIL}")
_LEFT_OVER = re.compile(r"(?: (?:on|from|to|for|leaving|starting|in|is|be|and))+$")

# ---------- the rest of what was said ----------
_ANY_TRIP = rf"(?:(?:my|our|the|this|that) (?:next |upcoming |{_SORT})?(?:trip|holiday)(?: to {_P.format('p')})?|{_P.format('q')})"
_LISTED = r"(?:packing (?:list|checklist|check list)|list (?:of things )?to pack|list of what to pack)"
_LIST = re.compile(rf"(?:(?:make|give|write|create|build|get|show|put(?: up)?|read|open|pull up|bring up|do|start|prepare|plan|generate|i need|i want|what's on|what is on)(?: me| us| out)? )?"
                   rf"(?:a |an |my |our |the )?(?:quick |good |full )?(?:(?P<own>[^\W\d][\w ]{{1,30}}?) )?{_LISTED}(?: up)?(?: (?:for|to|in) {_ANY_TRIP})?(?: (?:up )?on (?:the |my |your )?(?:screen|display|hud))?|"
                   rf"help (?:me|us) (?:to )?pack(?: for {_ANY_TRIP.replace('?P<p>', '?P<p2>').replace('?P<q>', '?P<q2>')})?")
_WHAT_TO = re.compile(rf"what (?:should|do|must|shall|will) (?:i|we) (?:need to |have to )?(?P<verb>pack|bring|take)(?: with (?:me|us))?(?: (?:for|to|on) {_ANY_TRIP})?")
_LEFT = re.compile(r"what(?:'s| is)(?: still)? (?:left|missing)(?: to pack| (?:on|from) (?:my |the )?packing list)|what(?: else)? (?:do|should|have) i (?:still )?(?:have|need|got)? ?(?:left )?to pack|"
                   rf"what (?:else )?(?:do|should) (?:i|we) (?:still |also )?(?:have|need)(?: left)? to (?:pack|bring)(?: (?:for|to|on) {_ANY_TRIP})?|"
                   r"what (?:haven't i|have i not|didn't i) pack(?:ed)?(?: yet)?|(?:have i|did i) pack(?:ed)? everything|am i (?:all )?packed(?: yet)?|"
                   r"(?:how's|how is|where am i with) (?:my |the )?packing(?: going| coming along)?")
_ADD = re.compile(rf"(?:add|put|include|stick) (?P<i>.+?) (?:to|on|onto|in) (?:(?:my|the|our) )?(?:packing list|(?P<own>[^\W\d][\w ]{{1,30}}?) (?:packing )?list|list for {_ANY_TRIP})(?: for {_ANY_TRIP.replace('?P<p>', '?P<p2>').replace('?P<q>', '?P<q2>')})?")
_OFF = re.compile(r"(?:(?:take|remove|delete|drop|get) (?P<i>.+?) (?:off|from|out of|off of) (?:my |the |our )?packing list|i (?:don't|do not|won't) need (?P<i2>to (?:pack|bring|take) .+|.+))")
_PACKED = re.compile(r"(?:i(?:'ve| have)?(?: already| just)? (?P<sure>packed)|i(?:'ve| have)?(?: already| just)? (?:got|put in)|(?:tick|cross|check)(?: off)?|mark) (?P<i>.+?)(?: (?:as packed|as done|off|already|too|as well|off (?:my |the )?packing list))*|"
                     r"(?P<i2>.+?) (?:is|are) (?:all )?packed(?: already)?")
_NOT_PACKED = re.compile(r"i (?:haven't|have not|didn't)(?: actually)? pack(?:ed)? (?P<i>.+?)(?: yet)?|(?:untick|uncheck) (?P<i2>.+)")
_ALL_OF_IT = re.compile(r"(?:everything|it all|all of it|all of that|the rest|(?:my |the |our |all my )?(?:bags?|suitcases?|things|stuff|luggage))")
_ALL_DONE = re.compile(r"(?:i'm|i am|we're)(?: all)? (?:packed|done packing|finished packing)|(?:i've|i have)? ?(?:finished|done) (?:the |my )?packing|(?:the |my )?packing(?:'s| is) (?:all )?(?:done|finished)")
_WHEN = re.compile(rf"when(?:'s| is| (?:do|are|am|will) (?:i|we)(?: be)?(?: (?:leave|leaving|go|going|travel|travelling|off))?(?: (?:for|to|on))?) {_ANY_TRIP}(?: again)?|"
                   rf"how (?:long|many days|many sleeps|soon)(?: is it| is| are)?(?: left)? (?:until|till|to|before) {_ANY_TRIP.replace('?P<p>', '?P<p2>').replace('?P<q>', '?P<q2>')}")
_ABOUT = re.compile(rf"(?:tell me about|what about|how's|how is) (?:my|our|the) {_SORT}(?:trip|holiday)(?: to {_P.format('p')})?(?: looking| shaping up)?")
_TRIPS = re.compile(r"(?:what|which)(?: are| 're|'re)? ?(?:my |the )?(?:upcoming |next )?trips?(?: do i have| have i got| are)?(?: coming up| planned| next| saved)?|(?:do i have|have i got|are there) (?:any |a )?trips?(?: coming up| planned)?|"
                    r"(?:list|show me|tell me about|read me|what about) (?:all )?(?:my |the )?(?:upcoming )?trips?|where am i going(?: next)?|what's my next trip")
_CANCEL = re.compile(rf"(?:cancel|delete|remove|forget|forget about|call off|scrap|drop) (?:my|our|the|that|this) {_SORT}(?:trip|holiday)(?: to {_P.format('p')})?|"
                     rf"(?:my|our|the) {_SORT}(?:trip|holiday)(?: to {_P.format('p2')})?(?: is|'s| was| got| has been) (?:off|cancelled|canceled)(?: now)?|"
                     rf"(?:i'm|we're|i am|we are) not going to {_P.format('p3')} (?:any ?more|after all)")
_MOVE = re.compile(rf"(?:move|change|shift|push|push back|bring forward|extend|make) (?:my|our|the|that|this) {_SORT}(?:trip|holiday)(?: to {_P.format('p')})?|"
                   rf"(?:my|our|the) {_SORT}(?:trip|holiday)(?: to {_P.format('p2')})?(?: is|'s| has been| got)?(?: now)?(?: moved| changed)?")
_IS_OFF = re.compile(r"(?:(?:actually|sorry|turns out|no|so|oh|ok|okay|well|yo) )*(?:(?P<p>[^\W\d][\w ]{1,30}?)(?:'s| is| got| has been| was)(?: been)?(?: now)? (?:off|cancell?ed|not happening)(?: now| any ?more)?|"
                     r"(?:cancel|scrap|call off) (?P<c>[^\W\d][\w ]{1,30}?)|(?:i'm|we're|i am|we are) not going(?: to (?P<q>[^\W\d][\w ]{1,30}?))?(?: any ?more| after all| now)?)")
_TAKE_BACK = re.compile(r"(?:no |sorry |actually |wait )*(?:forget|cancel|scrap|delete|remove|drop|undo)(?: about)? (?:that|it|that one|that trip|this)")
_WEATHER = re.compile(r"\b(?:weather|forecast|rain|raining|snow|snowing|cold|hot|warm|sunny|windy|temperature|umbrella|jacket|coat)\b")
_ASKING = re.compile(r"(?:and |so |but )?(?:what|how|will|is|do|should|tell|give|check|show|any|the weather|weather|forecast)\b.*")
_NOT_THOSE_DAYS = re.compile(rf"\b(?:now|right now|today|tomorrow|tonight|yesterday|currently|at the moment|{_WD})\b")
_JUST_DATES = re.compile(r"(?:(?:no|nope|wait|sorry|actually|i meant|i mean|it's|it is|make it|make that|change it to|we're|i'm|i am|we are|we|i|leave|leaving|going|go|there|probably|about|not|"
                         r"from|on|to|sir|um|uh|and|back|stay|staying|be|we'll|i'll|only|just) ?)*")


class Trips:
    def __init__(self, weather=None, reminders=None, *, path: Path | None = None, user: str = "sir",
                 remind_at: str = REMIND_AT, now=datetime.now):
        """weather: a WeatherService, for the forecast and for telling a trip from an errand (may be None)."""
        self.weather, self.reminders, self.path, self.user, self.now = weather, reminders, path, user, now
        self.remind_at = _clock(remind_at)
        self.stage = None            # the HUD, set by Brain.show_on
        self.card: dict | None = None  # to go on the display with the last answer
        self.trips: list[dict] = []  # id, place, where, start, end, said, made, items, offered
        self._last = ("", 0.0)       # the trip last talked about, and when
        self._expect = ("", 0.0)     # "dates" or "place", when that is what the next words may be
        self._forecasts: dict[tuple, tuple[float, list[dict]]] = {}
        self._lock = threading.RLock()
        self._load()
        if reminders:
            reminders.speak["trip"] = self.evening_before
            self._sync()

    # ---------- keeping them ----------
    def _load(self):
        try:
            self.trips = [t for t in json.loads(self.path.read_text(encoding="utf-8")) if t["id"] and t["place"] and t["items"] is not None] \
                if self.path and self.path.exists() else []
        except (OSError, ValueError, TypeError, KeyError) as e:
            print(f"(trips: starting afresh, {self.path.name} couldn't be read: {e})")
            try:  # the user's own, so it is put aside, not written over
                self.path.replace(self.path.with_suffix(".unreadable"))
            except OSError:
                pass
            self.trips = []

    def _save(self):
        with self._lock:
            if self.path:
                try:
                    self.path.parent.mkdir(parents=True, exist_ok=True)
                    new = self.path.with_suffix(".new")
                    new.write_text(json.dumps(self.trips, ensure_ascii=False), encoding="utf-8")
                    new.replace(self.path)
                except OSError as e:
                    print(f"(trips couldn't be saved: {e})")

    def _sync(self):
        """One reminder a trip, the evening before. One already due but not said yet (Jarvis was closed) stays."""
        if not self.reminders:
            return
        now, new = self.now(), []
        waiting = {r.what: r for r in self.reminders.items if r.kind == "trip" and r.at <= now}
        for t in self.current():
            what = f"pack for {t['place']}"
            at = self._reminder_at(t)
            if at and at > now:
                new.append(Reminder(at.isoformat(), "trip", what))
            elif at and what in waiting:
                new.append(waiting[what])
        self.reminders.replace("trip", new)

    def _reminder_at(self, t: dict) -> datetime | None:
        return datetime.combine(_date(t["start"]) - timedelta(days=1), self.remind_at) if t["start"] else None

    def current(self) -> list[dict]:
        """Trips that aren't over, soonest first; ones without dates last."""
        now = self.now()
        keep = [t for t in self.trips if (_date(t["end"]) >= now.date() if t["start"] else now - datetime.fromisoformat(t["made"]) < UNDATED_KEPT)]
        return sorted(keep, key=lambda t: t["start"] or "9999")

    def _pick(self, place: str = "") -> dict | None:
        """The trip meant: to that place, or the one just talked about, or the next one."""
        found = self.current()
        if place:
            key = _key(place)
            return next((t for t in found if key in (_key(t["place"]), _key(t["heard"]))), None)
        last, at = self._last
        return next((t for t in found if t["id"] == last and time.time() - at < 3 * TALKING), found[0] if found else None)

    def _talking_of(self, t: dict):
        self._last = (t["id"], time.time())

    # ---------- where and what weather ----------
    def _home(self) -> dict:
        try:
            return (self.weather.home() if self.weather else None) or {}
        except Exception:
            return {}

    def _locate(self, place: str) -> dict | None:
        """None: not on the map. Raises OSError if there's no asking (offline)."""
        from .weather import locate

        if not self.weather:
            return None
        try:
            return locate(place, near=self._home().get("code", ""))
        except (ValueError, KeyError):
            return None

    def _where(self, t: dict) -> dict | None:
        if not t["where"] and self.weather:
            try:
                t["where"] = self._locate(t["heard"])
                self._save()
            except OSError:
                pass
        return t["where"]

    def _abroad(self, t: dict) -> bool:
        there, home = (t["where"] or {}).get("code"), self._home().get("code")
        return bool(there and home and there.upper() != home.upper())

    def forecast(self, t: dict) -> list[dict]:
        """A dict a day (see weather.py) for the days of the trip still to come, as far as forecasts go. [] if none."""
        if not t["start"] or not self._where(t):
            return []
        today = self.now().date()
        first, last = max(_date(t["start"]), today), min(_date(t["end"]), today + timedelta(days=REACH))
        if first > last:
            return []
        key = (t["where"]["lat"], t["where"]["lon"], first.isoformat(), last.isoformat())
        at, days = self._forecasts.get(key, (0.0, []))
        if time.time() - at > FORECAST_KEPT:
            from .weather import fetch_days

            try:
                days = fetch_days(t["where"], key[2], key[3], self.weather.units)
                self._forecasts = {**{k: v for k, v in self._forecasts.items() if time.time() - v[0] < 6 * 3600}, key: (time.time(), days)}
            except Exception as e:  # offline: what was read before still helps
                print(f"[trips] forecast: {e}")
        return days

    def _celsius(self, degrees: float) -> float:
        return (degrees - 32) / 1.8 if getattr(self.weather, "units", "") == "fahrenheit" else degrees

    def _wear(self, w: dict) -> str:
        """What sort of clothes, going by the days ahead there now."""
        days = [d for d in w.get("days") or [] if d.get("max") is not None and d.get("min") is not None]
        if not days:
            return ""
        high, low = max(self._celsius(d["max"]) for d in days), min(self._celsius(d["min"]) for d in days)
        return "At the moment you'd want warm clothes and a proper coat." if high < 14 else \
            "At the moment you'd want light clothes" + (", and something warmer for the evenings." if low < 16 else ".") if high >= 24 else \
            f"At the moment you'd want layers, and a {'proper coat' if low <= 9 else 'jacket'} for the evenings."

    def _weather_words(self, t: dict, asked: bool = False) -> str:
        """The forecast in a sentence or two. asked: say why there isn't one."""
        days = self.forecast(t)
        today = self.now().date()
        if not days:
            if not asked:
                return ""
            if not t["where"]:
                return f"I can't find {t['place']} on the map, {self.user}, so I have no forecast for it."
            if _date(t["start"]) > today + timedelta(days=REACH):
                return f"Forecasts don't reach that far, {self.user}. Ask me from {say_day(_date(t['start']) - timedelta(days=REACH))}."
            return f"I couldn't get the forecast for {t['place']} just now, {self.user}."
        high, low = [round(d["max"]) for d in days], [round(d["min"]) for d in days]
        if len(days) == 1:
            d = days[0]
            said = f"{d['text']}, with a high of {high[0]} and a low of {low[0]}"
        else:
            said = f"Highs {_span(high)} and lows {_span(low)}"
        snow = [d for d in days if d["icon"] == "snow"]
        wet = [d for d in days if (d.get("rain") or 0) >= 40 and d not in snow]

        def on(which):
            return "" if len(days) == 1 else " every day" if len(which) == len(days) else f" on {_join([_date(d['date']).strftime('%A') for d in which])}"
        if snow:
            said += f", and snow{on(snow)}"
        if wet:
            most = max(d["rain"] for d in wet)
            said += f", {'and ' if not snow else 'with '}rain {'likely' if most >= 70 else 'possible'}{on(wet)}"
        elif not snow and all(d.get("rain") is not None for d in days):
            said += ", and it should stay dry"
        short = _date(t["end"]) > _date(days[-1]["date"])
        return said + (f". That's up to {_date(days[-1]['date']).strftime('%A')}, as far as the forecast goes." if short else ".")

    # ---------- the list ----------
    def _suggest(self, t: dict) -> list[str]:
        """What to pack, from how long, where, what for and the weather."""
        about = f"{t['place']} {t['said']}".lower()
        nights = (_date(t["end"]) - _date(t["start"])).days if t["start"] else None
        away = nights != 0
        out = ["Passport", "Plug adapter", "Some local money"] if self._abroad(t) else ["ID and wallet"]
        out += ["Phone charger", "Power bank"]
        if away:
            out += [f"Clothes for {nights + 1} days" if nights else "Clothes", "Underwear and socks", "Sleepwear", "Toothbrush and toiletries", "Any medicine you take"]
        else:
            out += ["Water bottle", "Snacks"]
        for words, things in (
                (r"petra|wadi|dana|ajloun|jerash|hik\w+|trek\w*|climb\w*", ["Comfortable walking shoes", "Water bottle"]),
                (r"aqaba|dead sea|beach|swim\w*|div\w+|snorkel\w*|maldives|sharm|hurghada|dahab", ["Swimwear", "Towel", "Sandals", "Sunscreen"]),
                (r"camp\w*|wadi rum", ["Torch", "Warm layer for the night"]), (r"ski|skiing|snowboard\w*", ["Ski clothes", "Gloves", "Goggles"]),
                (r"fly\w*|flight", ["Boarding pass"]), (r"wedding|interview|ceremony", ["Something smart to wear"])):
            if re.search(rf"\b(?:{words})\b", about):
                out += things
        days = self.forecast(t)
        if days:
            high, low = max(self._celsius(d["max"]) for d in days), min(self._celsius(d["min"]) for d in days)
            if low <= 3:
                out += ["Warm coat", "Hat and gloves"]
            elif low <= 9:
                out += ["Warm coat"]
            elif low <= 16:
                out += ["Jacket or hoodie for the evenings"]
            if high >= 25:
                out += ["Sunscreen", "Sunglasses", "Hat"]
            if any(d["icon"] == "snow" for d in days):
                out += ["Waterproof boots"]
            if any((d.get("rain") or 0) >= 40 for d in days):
                out += ["Umbrella or raincoat"]
        return list(dict.fromkeys(out))

    def _fill(self, t: dict) -> list[str]:
        """Bring the list up to date with the dates and forecast. What was taken off isn't put back. Returns what is new."""
        wanted = self._suggest(t)
        with self._lock:
            clothes = next((w for w in wanted if w.startswith("Clothes")), None)
            for i in t["items"]:
                if clothes and i["what"] != clothes and re.fullmatch(r"Clothes(?: for \d+ days)?", i["what"]):
                    i.update(what=clothes, done=False)
            offered = {re.sub(r" for \d+ days", "", o) for o in t["offered"]}
            new = [w for w in wanted if re.sub(r" for \d+ days", "", w) not in offered and not self._find(t, w, exact=True)]
            t["items"] += [{"what": w, "done": False} for w in new]
            t["offered"] = list(dict.fromkeys([*t["offered"], *wanted]))
        return new

    @staticmethod
    def _find(t: dict, said: str, exact: bool = False) -> list[dict]:
        """The things on the list that `said` means: "my charger" -> Phone charger."""
        words = _words(said)
        if not words:
            return []
        same = [i for i in t["items"] if _words(i["what"]) == words]
        if same or exact:
            return same
        inside = [i for i in t["items"] if words <= _words(i["what"])]
        return inside if len(inside) == 1 or len(words) == 1 else inside[:1]

    def _things(self, t: dict, said: str) -> tuple[list[dict], list[str]]:
        """(things on the list, things that aren't) out of "the charger, my towel and a book"."""
        whole = self._find(t, said)
        if whole:
            return whole, []
        found, other = [], []
        for part in _parts(said):
            got = self._find(t, part)
            found += [g for g in got if g not in found]
            other += [] if got else [part]
        return found, other

    def _left(self, t: dict) -> list[str]:
        return [i["what"] for i in t["items"] if not i["done"]]

    def _show(self, t: dict) -> dict:
        lines = [f"**{say_days(_date(t['start']), _date(t['end']))}**" if t["start"] else "**No dates yet**", ""]
        days = self.forecast(t)
        if days:
            lines += ["| Day | Weather | High | Low | Rain |", "|---|---|---|---|---|"]
            lines += [f"| {_date(d['date']).strftime('%a')} {_date(d['date']).day} | {d['text']} | {round(d['max'])}° | {round(d['min'])}° | "
                      + ("-" if d.get("rain") is None else f"{d['rain']}%") + " |" for d in days]
            lines.append("")
        lines += [f"- [{'x' if i['done'] else ' '}] {i['what']}" for i in t["items"]]
        # Being away is nobody else's business, so it stays off the lock screen.
        self.card = {"title": f"Trip to {t['place']}", "text": "\n".join(lines), "key": f"trip-{t['id']}", "private": True}
        return self.card

    def ticked(self, card: dict):
        """A line was ticked on the display (stage.py)."""
        t = next((t for t in self.trips if card.get("key") == f"trip-{t['id']}"), None)
        if not t:
            return
        marks = {m[2].strip(): m[1] != " " for m in re.finditer(r"^- \[([ xX])\] (.+)$", card["text"], re.M)}
        with self._lock:
            for i in t["items"]:
                i["done"] = marks.get(i["what"], i["done"])
            self._talking_of(t)
        self._save()

    def _on_display(self) -> str:
        return " It's on your display." if self.stage else ""

    # ---------- doing things ----------
    def plan(self, place: str, start: date | None, end: date | None, said: str = "", where: dict | None = None) -> str:
        """Keep a trip, or change the dates of the one there."""
        t = self._pick(place)
        if not t:
            heard = place
            if where is None:
                try:
                    where = self._locate(place)
                except OSError:
                    pass
            name = (where or {}).get("name") or ""
            name = name if _key(name) == _key(place.partition(",")[0]) else _titled(place.partition(",")[0])
            t = {"id": f"{int(time.time() * 1000):x}", "place": name, "heard": heard, "where": where, "start": None, "end": None, "said": said,
                 "made": self.now().isoformat(timespec="seconds"), "items": [], "offered": []}
            with self._lock:
                self.trips = [*self.current(), t]
        elif said:
            t["said"] = f"{t['said']} {said}"[-400:]
        self._talking_of(t)
        return self._dated(t, start, end)

    def _dated(self, t: dict, start: date | None, end: date | None, one_day: bool = False) -> str:
        """one_day: just that day, even if it was longer before."""
        before = t["start"], t["end"], len(t["items"])
        if start:
            if t["start"] and (end or start) == start and not one_day:  # another day for it, or for leaving
                old, back = _date(t["start"]), _date(t["end"])
                end = back if old <= start <= back else start + (back - old)
            t["start"], t["end"] = start.isoformat(), (end or start).isoformat()
        self._where(t)
        self._fill(t)
        self._save()
        self._sync()
        self._show(t)
        self._expect = ("dates", time.time())
        shown = "Your packing list is on the display" if self.stage else "The packing list is as it was" if before[2] else "I've started a packing list"
        if not t["start"]:
            return f"{shown}, {self.user}. When are you going to {t['place']}? Then I can check the weather for those days and remind you to pack."
        a, b, today = _date(t["start"]), _date(t["end"]), self.now().date()
        at = self._reminder_at(t)
        soon = {0: "That's today", 1: "That's tomorrow"}.get((a - today).days)
        remind = f", and I'll remind you {'this' if at.date() == today else 'on ' + at.strftime('%A')} evening" if (at.date() - today).days < 7 else \
            ", and I'll remind you the evening before"
        weather = self._weather_words(t)
        return " ".join(filter(None, [
            f"{t['place']}, {say_days(a, b)}, {self.user}.", weather,
            f"{shown}{remind}." if at > self.now() else f"{soon}, so it's time to pack. {shown}." if soon else f"{shown}."]))

    def _list(self, t: dict) -> str:
        new = self._fill(t)
        self._save()
        self._show(t)
        left = self._left(t)
        if not left:
            return f"Everything for {t['place']} is packed, {self.user}."
        if len(left) == len(t["items"]):
            said = f"{len(left)} things for {t['place']}, {self.user}: {_some(left, not self.stage)}."
        else:
            said = f"{len(left)} left to pack for {t['place']}, {self.user}: {_some(left, not self.stage)}."
        fresh = [n for n in new if n in left]
        if fresh and len(fresh) < len(t["items"]):
            said += f" I've added {_join([_lower(n) for n in fresh[:3]])}."
        return said + (self._on_display() if len(left) > MOST_SPOKEN else "")

    def _when(self, t: dict) -> str:
        if not t["start"]:
            self._expect = ("dates", time.time())
            return f"You haven't told me when you're going to {t['place']}, {self.user}. When is it?"
        a, b = _date(t["start"]), _date(t["end"])
        days = (a - self.now().date()).days
        self._show(t)
        away = "today" if days == 0 else "tomorrow" if days == 1 else f"in {days} days"
        return f"{t['place']} is {away}, {self.user}: {say_days(a, b)}." if days >= 0 else f"You're on it, {self.user}. {t['place']}, until {say_day(b)}."

    def _yes_or_no(self, days: list[dict], asked: str) -> str:
        """ "Will it rain on my trip?", "do I need a coat there?" deserve one first."""
        if not re.match(r"(?:and |so |but )?(?:will|is|do|should) ", asked):
            return ""
        if re.search(r"\b(?:rain|raining|umbrella)\b", asked):
            chance = max((d.get("rain") or 0) for d in days)
            if not re.search(r"\bwill it\b|\bgoing to rain\b", asked):
                return "Yes, bring one. " if chance >= 70 else "It's worth taking one. " if chance >= 40 else "You shouldn't need one. "
            return "Very likely. " if chance >= 70 else "Quite possibly. " if chance >= 40 else "Probably not. "
        if re.search(r"\b(?:jacket|coat)\b", asked):
            low = min(self._celsius(d["min"]) for d in days)
            return "Yes, a proper coat. " if low <= 9 else "Yes, for the evenings. " if low <= 16 else "No, you won't need one. "
        return ""

    def _weather(self, t: dict, asked: str = "") -> str:
        if not t["start"]:
            self._expect = ("dates", time.time())
            now = None
            if self.weather and self._where(t):
                now = _weather_line("weather", self.weather.at(t["heard"]), self.user)
                if now and re.search(r"\b(?:clothes|wear|warm|cold|jacket|coat|pack)\b", asked):
                    now += " " + self._wear(self.weather.at(t["heard"]))
            return " ".join(filter(None, [now, f"When are you going to {t['place']}, {self.user}? Then I can look at those days."]))
        said = self._weather_words(t, asked=True)
        new = self._fill(t)
        if new:
            self._save()
        self._show(t)
        if not self.forecast(t):
            return said
        a, b = _date(t["start"]), _date(t["end"])
        lead = f"{self._yes_or_no(self.forecast(t), asked)}{t['place']}, {say_days(a, b)}. "
        return lead + said + (f" I've added {_join([_lower(n) for n in new[:3]])} to your packing list." if new else "")

    def _add(self, t: dict, said: str) -> str:
        parts = [re.sub(r"^(?:a|an|the|my|some|our) ", "", p) for p in _parts(said)]
        new = [_capital(p) for p in parts if p and not self._find(t, p, exact=True)]
        if not new:
            return f"That's on your list already, {self.user}."
        with self._lock:
            t["items"] += [{"what": n, "done": False} for n in new]
        self._save()
        self._show(t)
        return f"Added {_join([_lower(n) for n in new])}, {self.user}."

    def _mark(self, t: dict, said: str, done: bool = True) -> str | None:
        """None if nothing on the list is meant."""
        everything = bool(_ALL_OF_IT.fullmatch(said))
        found, other = ([i for i in t["items"] if i["done"] != done], []) if everything else self._things(t, said)
        if not found and not everything:
            return None
        with self._lock:
            for i in found:
                i["done"] = done
        self._save()
        self._show(t)
        left = self._left(t)
        missed = f" {_capital(_join(other))} {'isn' if len(other) == 1 else 'aren'}'t on the list." if other else ""
        if not done:
            return f"Back on the list, {self.user}. {len(left)} to go.{missed}"
        return (f"That's everything packed for {t['place']}, {self.user}." if not left else
                f"Ticked off. {'Just ' + _lower(left[0]) if len(left) == 1 else str(len(left)) + ' things'} to go.") + missed

    def _take_off(self, t: dict, said: str) -> str | None:
        found, _ = self._things(t, said)
        if not found:
            return None
        with self._lock:
            t["items"] = [i for i in t["items"] if i not in found]
        self._save()
        self._show(t)
        return f"{_capital(_join([_lower(i['what']) for i in found]))} {'is' if len(found) == 1 else 'are'} off the list, {self.user}."

    def _cancel(self, t: dict) -> str:
        with self._lock:
            self.trips = [x for x in self.trips if x["id"] != t["id"]]
        self._save()
        self._sync()
        return f"{t['place']} is off, {self.user}. I've dropped the list and the reminder."

    def _all(self) -> str:
        found = self.current()
        if not found:
            return f"You haven't told me about any trips, {self.user}."
        if len(found) == 1:
            return self._when(found[0])
        return f"You have {len(found)} trips, {self.user}: " + "; ".join(
            f"{t['place']}, " + (say_days(_date(t["start"]), _date(t["end"])) if t["start"] else "no dates yet") for t in found[:5]) + "."

    # ---------- speaking first, and what others say about them ----------
    def evening_before(self, r: Reminder) -> str:
        """What to say when a trip's reminder comes due (see reminders.py)."""
        t = next((t for t in self.current() if r.what == f"pack for {t['place']}"), None)
        days = (_date(t["start"]) - self.now().date()).days if t and t["start"] else -1
        if not 0 <= days <= 1:
            return ""
        # Other reminders wait for this one, so the forecast gets a few seconds and no more.
        ready = threading.Thread(target=self.forecast, args=(t,), daemon=True)
        ready.start()
        ready.join(4)
        if ready.is_alive():
            left, weather = self._left(t), ""
        else:
            self._fill(t)
            self._save()
            left, weather = self._left(t), self._weather_words(t)
            if self.stage and left:
                self.stage.put_up(**self._show(t))
        self._talking_of(t)
        pack = "and you're all packed" if not left else f"with {'one thing' if len(left) == 1 else f'{len(left)} things'} still to pack: {_some(left)}"
        return f"You're off to {t['place']} {'today' if days == 0 else 'tomorrow'}, {self.user}, {pack}. {weather}".strip()

    def brief(self, day: date) -> str:
        """For the daily briefing: "You leave for Petra tomorrow, with 5 things still to pack." or ""."""
        t = next((t for t in self.current() if t["start"] == day.isoformat()), None)
        if not t:
            return ""
        left, ahead = len(self._left(t)), (day - self.now().date()).days
        when = "today" if ahead == 0 else "tomorrow" if ahead == 1 else f"on {day.strftime('%A')}"
        return f"You leave for {t['place']} {when}, " + (f"with {'one thing' if left == 1 else f'{left} things'} still to pack." if left else "and you're all packed.")

    def away_on(self, day: date) -> str:
        """ " You're in Petra then, from Friday the 25th to Sunday the 27th.", or ""."""
        t = next((t for t in self.current() if t["start"] and _date(t["start"]) <= day <= _date(t["end"])), None)
        return f" You're in {t['place']} {'that day' if t['start'] == t['end'] else 'then, ' + say_days(_date(t['start']), _date(t['end']))}." if t else ""

    def about(self) -> str:
        """The trips, for a model's prompt."""
        lines = []
        for t in self.current()[:3]:
            when = f"{_date(t['start']):%A %d %B %Y} to {_date(t['end']):%A %d %B %Y}" if t["start"] else "no dates yet"
            days = next((d for (lat, lon, first, _), (_, d) in self._forecasts.items() if t["where"] and (lat, lon) == (t["where"]["lat"], t["where"]["lon"])
                         and t["start"] and first == max(t["start"], self.now().date().isoformat())), [])
            lines.append(f"- {t['place']}, {when}. Still to pack: {', '.join(self._left(t)) or 'nothing'}." + (
                " Forecast: " + "; ".join(f"{d['date']} {d['text'].lower()}, {round(d['min'])} to {round(d['max'])} degrees" for d in days) + "." if days else ""))
        return "Trips the user has told you about, with their packing lists (you keep both):\n" + "\n".join(lines) if lines else ""

    def act(self, what: str, place: str = "", text: str = "") -> str:
        """The model's `trip` action. Raises ValueError if it makes no sense."""
        self.card = None
        what, place, text = what.strip().lower(), place.strip(), text.strip()
        if what == "save":
            found = [date.fromisoformat(d) for d in re.findall(r"\d{4}-\d\d-\d\d", text)]
            if not place and not self._pick():
                raise ValueError("no place")
            start, end = (found[0], found[-1]) if found else (None, None)
            if start and not (0 <= (end - start).days <= LONGEST and end >= self.now().date()):
                raise ValueError("dates that make no sense")
            said = self.plan(place or self._pick()["place"], start, end)
            self._expect = ("dates", time.time()) if said.count("?") else ("", 0.0)
            return said
        t = self._pick(place)
        if not t:
            if what == "list" and place:
                return self.plan(place, None, None)
            return f"I don't know of a trip {'to ' + place if place else 'yet'}, {self.user}."
        self._talking_of(t)
        do = {"list": lambda: self._list(t), "weather": lambda: self._weather(t), "when": lambda: self._when(t), "cancel": lambda: self._cancel(t),
              "add": lambda: self._add(t, text), "remove": lambda: self._take_off(t, text), "packed": lambda: self._mark(t, text.lower())}.get(what)
        if not do or (what in ("add", "remove", "packed") and not text):
            raise ValueError(what)
        return do() or f"I can't see that on your list for {t['place']}, {self.user}."

    # ---------- by voice ----------
    def handle(self, text: str) -> str | None:
        """What to say if `text` is about a trip, else None. `card` is what to show with it."""
        self.card = None
        (expect, asked), self._expect = self._expect, ("", 0.0)
        expect = expect if time.time() - asked < ANSWERING else ""
        joined = re.sub(r"(\d(?:st|nd|rd|th)?)\s*[-–]\s*(?=\d)", r"\1 to ", text)
        t = tidy(re.sub(r"\band (?:make|give|write|create|start) (?:me |us )?a packing list\b", "", joined, flags=re.I))
        t = re.sub(r"^(?:(?:so|um|uh|well|oh|hi|right|by the way|btw|let's) )+", "", t)
        if not t or len(t.split()) > 26:
            return None
        return self._answered(t, text, expect) or self._ask(t, text) or self._tell(t, text)

    def take_back(self, text: str) -> str | None:
        """ "Forget that", straight after a trip was saved: he isn't going after all, or was misheard."""
        kind, asked = self._expect
        trip = self._pick() if kind == "dates" and time.time() - asked < ANSWERING and _TAKE_BACK.fullmatch(tidy(text)) else None
        if not trip:
            return None
        self.card, self._expect = None, ("", 0.0)
        return self._cancel(trip)

    def _weekend(self) -> int:
        return 4 if self._home_code() in WEEKEND_FRI_SAT else 5

    def _home_code(self) -> str:
        return ((getattr(self.weather, "_place", None) or {}).get("code") or "").upper()  # only what is known already

    def _answered(self, t: str, text: str, expect: str) -> str | None:
        """The words after "When are you going?" or a trip just saved: dates, or a correction to them."""
        if not expect and self._talking() and re.search(r"\b(?:staying|coming back|be back|returning)\b", t):
            expect = "dates"  # "actually we're staying until Monday"
        if not expect:
            return None
        start, end, rest = find_dates(t, self.now().date(), self._weekend())
        if expect == "place":
            place = re.sub(r"^(?:to|it's|i'm going to|we're going to) ", "", _LEFT_OVER.sub("", rest))
            if not place or len(place.split()) > 4 or not self._placelike(place):
                return None
            place = _as_written(place, text)
            try:
                where = self._locate(place)
            except OSError:
                where = None
            return self.plan(place, start, end, where=where) if where or start else None  # not "never mind"
        trip = self._pick()
        if not trip or (not start and end is None) or not _JUST_DATES.fullmatch(rest):
            return None
        if start is None:  # "until Sunday", "for three days"
            if not trip["start"]:
                return None
            start = _date(trip["start"])
            end = start + end if isinstance(end, timedelta) else end
            if not 0 <= (end - start).days <= LONGEST:
                return None
            return self._dated(trip, start, end, one_day=True)
        return self._dated(trip, start, end)

    def _talking(self) -> bool:
        trip = self._pick()
        return trip is not None and self._last[0] == trip["id"] and time.time() - self._last[1] < TALKING

    @staticmethod
    def _placelike(place: str) -> bool:
        return not _NOT_A_PLACE.fullmatch(place)

    def _named(self, m: re.Match) -> tuple[str, bool]:
        """(the place in a match, whether there was one). "my trip" names none."""
        g = m.groupdict()
        said = next((g[k] for k in ("p", "q", "p1", "p2", "p3", "q2", "own") if g.get(k)), "") or ""
        said = re.sub(r"^(?:going to|a trip to|the trip to|my trip to) ", "", said.strip())
        return ("", False) if said in ("", "it", "that", "there", "the trip", "a trip", "trip") else (said, True)

    def _ask(self, t: str, text: str) -> str | None:
        """Questions about a trip, and changes to its list."""
        if ANOTHER_STEP.search(re.sub(r"^\w+ ", "", t)):
            return None
        if _TRIPS.fullmatch(t):
            return self._all()
        trip = self._pick()
        talking = self._talking()
        if self.trips and _WEATHER.search(t) and _ASKING.fullmatch(t) and not _NOT_THOSE_DAYS.search(t):
            about = next((x for x in self.current() if re.search(rf"\b(?:in|at|for|to) (?:the )?{re.escape(_key(x['place']))}\b", t)), None)
            if about and about["start"] and _date(about["start"]) <= self.now().date():
                about = None  # he's there: the weather now is what he wants
            if not about and trip and (re.search(r"\b(?:my|our|the) (?:\w+ )?trip\b|\bwhen (?:i'm|we're|i am|we are|i|we) (?:there|go|get there)\b", t) or
                                       (talking and re.search(r"\b(?:there|those days)\b", t))):
                about = trip
            if about:
                self._talking_of(about)
                return self._weather(about, t)
        listed = re.sub(r"\band(?: and)+\b", "and", tidy(text.replace(",", " and ")))  # "the charger, my towel": commas tell things apart
        listed = re.sub(r"^(?:(?:so|um|uh|well|oh|right|and) )+", "", listed)
        off = _IS_OFF.fullmatch(t)  # "Aqaba's cancelled", "we're not going to Aqaba": only for a trip he keeps
        gone = off and (off["p"] or off["q"] or off["c"])
        if off and (kept := next((x for x in self.current() if _key(x["place"]) == _key(gone or (trip or {}).get("place", "")) and
                                  (gone or (talking and re.search(r"any ?more|after all", t)))), None)):
            return self._cancel(kept)
        for rx in (_ADD, _OFF, _NOT_PACKED, _PACKED, _ALL_DONE, _LEFT, _CANCEL, _WHEN, _ABOUT, _WHAT_TO):
            m = rx.fullmatch(listed if rx in (_ADD, _OFF, _NOT_PACKED, _PACKED) else t)
            if not m:
                continue
            place, named = self._named(m)
            it = self._pick(place) if named else trip
            if rx is _ADD:
                if not it and named:
                    return None  # some other list
                if not it:
                    self._expect = ("place", time.time())
                    return f"Which trip is that for, {self.user}? Tell me where you're going, and when."
                w = re.search(r"\b(?:add|put|include|stick) (.+) (?:to|on|onto|in) ", plain(text), re.I)  # with its capitals
                said = self._add(it, w[1] if w else m["i"])
            elif not it:
                return None
            elif rx is _OFF:
                what = m["i"] or m["i2"]
                said = self._take_off(it, re.sub(r"^to (?:pack|bring|take) ", "", what)) if m["i"] or talking else None
                said = said or (f"I can't see that on your list, {self.user}." if m["i"] else None)
            elif rx in (_PACKED, _NOT_PACKED):
                what = m["i"] or m["i2"]
                sure = rx is _NOT_PACKED or (m["sure"] and True) or bool(m["i2"])
                said = self._mark(it, what, done=rx is _PACKED) if sure or not _ALL_OF_IT.fullmatch(what) else None
            elif rx is _ALL_DONE:
                said = self._mark(it, "everything")
            elif rx is _CANCEL:
                said = self._cancel(it)
            elif rx is _WHEN:
                said = self._when(it)
            elif rx is _ABOUT:
                left = len(self._left(it))
                said = " ".join(filter(None, [self._when(it), self._weather_words(it), f"{left} thing{'s' * (left != 1)} left to pack." if left else "You're all packed."]))
            else:
                said = self._list(it)
            if said:
                if rx is not _CANCEL:
                    self._talking_of(it)
                return said
        return None

    def _tell(self, t: str, text: str) -> str | None:
        """A trip told about, moved, or given a packing list; any of them with the dates in the same breath."""
        start, end, rest = find_dates(t, self.now().date(), self._weekend())
        one_day = bool(re.search(r"\bfor (?:one|a|1) day\b|\bday trip\b", t))
        if ANOTHER_STEP.search(rest):
            return None
        rest = re.sub(r" (?:some ?time |maybe |probably )?(?:next (?:week|month|year|summer)|this (?:week|month|summer)|soon|in (?:%s)|some ?time|some day)\b" % _MO, "", rest)
        rest = re.sub(r"\bfor (?:a|an|my|our|the) (?:[\w]+ ){0,2}(?:weekend|week|night|nights|days|day|trip|holiday)(?: away)? (?:in|at|to) ", "for ", rest)
        rest = _LEFT_OVER.sub("", rest)
        m = _LIST.fullmatch(rest) or (_WHAT_TO.fullmatch(rest) if start else None)
        if m:
            place, named = self._named(m)
            trip = self._pick(place)
            if trip:
                self._talking_of(trip)
                return self._dated(trip, start, end) if start else self._list(trip)
            if named and self._placelike(place):
                return self.plan(_as_written(place, text), start, end)
            if named:
                return None  # "a packing list for school"
            self._expect = ("place", time.time())
            return f"Where are you going, {self.user}, and when?"
        m = _MOVE.fullmatch(rest)
        if m and (start or end is not None):
            place, named = self._named(m)
            trip = self._pick(place)
            if trip and (start or trip["start"]):
                self._talking_of(trip)
                first = start or _date(trip["start"])
                if isinstance(end, timedelta):
                    end = first + end
                if start and end == start and trip["start"] and not one_day:
                    end = start + (_date(trip["end"]) - _date(trip["start"]))  # moved: just as long as before
                return self._dated(trip, first, end, one_day) if 0 <= (end - first).days <= LONGEST else None
            if not named:
                return None
        m = _PLAN.fullmatch(rest)
        if m:
            place, named = self._named(m)
            if not named:
                if re.match(r"(?:help me |let's )?plan|i'm planning|we're planning", rest):
                    self._expect = ("place", time.time())
                    return f"Where are you going, {self.user}, and when?"
                return None
            if m["p3"] and not start:
                return None  # "my trip to Dubai is going to be great"
            return self.plan(_as_written(place, text), start, end, said=rest) if self._placelike(place) else None
        m = _GOING.fullmatch(rest)
        if not m or not start or not self._placelike(m["p"]) or not self.weather:
            return None
        place = _as_written(m["p"], text)
        sight = _key(place) in _sights()
        if not sight and not all(w[:1].isupper() for w in place.replace(",", " ").split() if len(w) > 3):
            return None
        try:
            where = self._locate(place)
        except OSError:
            return None
        home = self._home()
        known = self._pick(place)
        if not known and (not where or _key(where["name"]) != _key(place.partition(",")[0])):
            return None  # not a town: a shop, or a friend's house
        if not known and not sight and end == start and not (home and _km(home, where) > A_DRIVE and home.get("code") == where.get("code")):
            return None  # for one day it has to be a drive away in the same country, or "Carrefour" is in Haiti
        if not known and not sight and home and _km(home, where) <= A_DRIVE:
            return None
        return self.plan(place, start, end, said=rest, where=where)


# ---------- words ----------
def _date(iso: str) -> date:
    return date.fromisoformat(iso)


def _sights() -> dict:
    from .weather import SIGHTS

    return SIGHTS


def _key(place: str) -> str:
    return re.sub(r"^the ", "", re.sub(r"\s+", " ", place.partition(",")[0].strip().lower()))


def _titled(place: str) -> str:
    return " ".join(w if any(c.isupper() for c in w) else w if w in ("the", "of", "and", "al", "el") else w.capitalize() for w in place.split())


def _as_written(place: str, text: str) -> str:
    """The place with the capitals it was written with, and "petra in jordan" as "Petra, Jordan"."""
    at = text.lower().find(place)
    said = text[at:at + len(place)] if at >= 0 else place
    return re.sub(r"\s*,\s*|\s+in\s+", ", ", said.strip(), count=1)


def _words(said: str) -> set[str]:
    small = {"a", "an", "the", "my", "our", "some", "and", "or", "of", "for", "your", "to", "you", "all", "any", "take", "in"}
    words = re.findall(r"[^\W_]+", said.lower())
    return {w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in words if w not in small}


def _parts(said: str) -> list[str]:
    return [p.strip() for p in re.split(r"\s*,\s*(?:and\s+)?|\s+and\s+(?:also\s+)?", said.strip()) if p.strip()]


def _capital(s: str) -> str:
    return s[:1].upper() + s[1:]


def _lower(s: str) -> str:
    """For the middle of a sentence; "ID and wallet" stays."""
    return s if s[1:2].isupper() else s[:1].lower() + s[1:]


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}" if items else ""


def _some(items: list[str], all_of_them: bool = False) -> str:
    items = [_lower(i) for i in items]
    return _join(items) if all_of_them or len(items) <= MOST_SPOKEN + 1 else f"{', '.join(items[:MOST_SPOKEN])} and {len(items) - MOST_SPOKEN} more"


def _span(figures: list[int]) -> str:
    low, high = min(figures), max(figures)
    return f"around {round((low + high) / 2)}" if high - low <= 1 else f"of {low} to {high}"


def _km(a: dict, b: dict) -> float:
    la, lb, dlon = math.radians(a["lat"]), math.radians(b["lat"]), math.radians(b["lon"] - a["lon"])
    return 6371 * math.acos(min(1.0, math.sin(la) * math.sin(lb) + math.cos(la) * math.cos(lb) * math.cos(dlon)))


def make_trips(cfg, weather=None, reminders=None) -> Trips | None:
    """From config.yaml's `trips:` section; on, with the defaults, if there is none."""
    s = cfg.raw.get("trips") or {}
    if not s.get("enabled", True):
        return None
    return Trips(weather, reminders, path=cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_trips.json",
                 user=cfg.raw.get("user_name", "sir"), remind_at=s.get("remind_at", REMIND_AT))
