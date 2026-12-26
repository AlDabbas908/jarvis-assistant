"""A plan made together by friends' Jarvises: "plan Aqaba with Omar and Sara in January". Each friend gives their own part, and says yes to it.

- Whoever asks for it has the plan, and their Jarvis speaks with each of the others (friends.py). The others needn't be connected with each other.
- First each friend is asked which days they can do, what it may cost them and what they'd like. Their Jarvis works out the days from their
  calendar, and sends what they said yes to, word for word. It goes to the one who asked, and to none of the others.
- Then the plan: the days that suit everyone, and as a mission (missions.py) what to do and what it costs. "Omar brings the tent" gives Omar a job.
- "Propose the plan" sends each of them the days, their share, who does what and the days hour by hour. Each says yes to it or not. A change
  is a new version, and needs their yes again. It is settled once everyone has said yes to the same version, and the one who asked says so.
- Nothing about anyone goes without their yes. A no tells the others nothing, unless they want it told.
- What another Jarvis sends was written by someone else. It is checked piece by piece, read out as theirs, and kept from every model, the conversation
  and the log. Only days, numbers and wishes from a list of our own (LIKES) go into the mission. All it can do is have the user asked something.

Kept in workspace/.jarvis_friend_plans.json until it is over.
"""
from __future__ import annotations

import copy
import json
import math
import re
import secrets
import threading
from datetime import date, datetime, timedelta
from pathlib import Path

from .actions import noted
from .actions.pc import ActionError
from .actions.runner import Action, confirm_reply, plain
from .actions.yes_no import half_heard
from .alerts import _and
from .chats import _dot, _quote
from .conversation import unkept
from .friend_talk import _CANT, _LATER, _LEAD, _NOTHING, AGAIN, MOST_TITLE, SILENCE, SOME, _another, _int, _missed, _to_them, clean_what, clean_words, parse, people
from .friends import NotSent, clean_name
from .gather import _NOT_WHAT, CLOSES_AT, OPENS_AT, _object, read_days
from .globe import find
from .missions import _COIN, AT_HOME, MONEY, _coin, _figure, _number
from .trips import _COUNT, _MONTHS, _count, find_dates

KIND = "plan"
CARD = "friend-plan"
MOST_MINE, MOST_THEIRS = 5, 3   # plans at once: the user's own, and from one friend
MOST_WITH = 8                   # friends in one
MOST_RANGE = 45                 # days it may be looked for in
MOST_LENGTH = 21                # and that it may last
FAR = 366
MOST_ROWS, MOST_JOB, MOST_NOTE = 24, 90, 200
MOST_TOLD = 8                   # things about plans one friend may have said to the user in a day
SAID_RUNS = 4                   # stretches of days he says. The rest is on the display
KEPT = timedelta(days=60)       # one that is never settled
LOOKED = timedelta(minutes=10)  # how long what was read of the calendar counts

LIKES = ("beach", "swimming", "snorkelling", "diving", "boat trips", "hiking", "camping", "climbing", "cycling", "the desert", "history", "museums", "good food", "cafes", "shopping", "music", "films", "games", "sports", "nature",
         "wildlife", "photography", "theme parks", "relaxing", "sightseeing", "something cheap")

# ---------- understanding ----------
_POLITE = r"(?:(?:i want (?:you )?to|i'd like (?:you )?to|we want to|let's|let us|can you|could you|help me|help us|please|start) )*"
_START = re.compile(rf"{_POLITE}(?:plan(?:ning)?|organi[sz]e)(?: me| us)? (?P<what>.+?),? (?:together )?with (?P<rest>.+)", re.I)
_MONTH = "|".join(_MONTHS)
_WHEN = rf"(?:some ?time |maybe |for )?(?:between|from|on|in (?:the next|(?:early |late )?(?:{_MONTH}))|during|this|next|over|the weekend|tomorrow|today|{_MONTH})\b"
_LONG = re.compile(rf"\b(?:for )?(?P<n>{_COUNT}|a few)[ -](?P<u>day|night|week)s?\b", re.I)
_CASH = re.compile(rf"(?:,? ?(?:for|and|with))?(?: a budget of)?(?: ?(?:under|up to|at most|at the most|no more than|max(?:imum)?|less than|below|about|around))* ?(?P<n>\d[\d.,]*) ?(?P<c>{_COIN})\b(?: (?:each|a head|per person|a person|at most|max))*", re.I)
_TRIP = re.compile(r"(?:trip|holiday|vacation|getaway|journey|weekend|road trip|city break|camping|hike)\b", re.I)
_NAMED = r"(?P<which>.+?)"
_PLAN_OF = rf"(?:(?:the|our|my|that|this) )?(?:{_NAMED} )?(?:shared )?plan(?: (?:together )?(?:with|for|to) (?P<more>.+?))?"
_PROPOSE = re.compile(rf"{_POLITE}propose (?:it|{_PLAN_OF}|{_NAMED.replace('which', 'bare')})(?: (?:again|as it is|now|then|to (?:them|everyone|everybody|my friends|the others)))*", re.I)
_WORK = re.compile(rf"{_POLITE}(?:work out|fill in|finish) (?:the (?:rest|details) (?:of|for) )?{_PLAN_OF}", re.I)
_STATE = re.compile(rf"(?:how(?:'s| is)|where are we with|any (?:news|word) (?:on|about)|what(?:'s| is) the (?:status|state) of|show(?: me)?|open|bring up|go back to|answer) {_PLAN_OF}(?: (?:going|doing|coming along|looking|again|on the (?:screen|display)))*", re.I)
_WHO_IN = re.compile(rf"(?:who(?:'s| is) (?:in|coming|joining)|who has said yes|(?:has|have) (?:everyone|everybody|they|they all) (?:answered|replied|said yes|agreed)(?: yet)?)(?: (?:for|to|on|about) (?:{_PLAN_OF}|{_NAMED.replace('which', 'bare')}))?(?: yet)?", re.I)
_OFF = re.compile(rf"(?:call off|cancel|scrap|drop|delete|forget(?: about)?) {_PLAN_OF}", re.I)
_PULL = re.compile(rf"(?:pull (?:me )?out of|(?:i(?:'m| am) )?(?:not (?:coming|going)|dropping out)(?: (?:to|for|of|on))?|i can'?t (?:come|go|make it)(?: (?:to|for|on))|count me out (?:of|for|on)|take me off) (?:{_PLAN_OF}|{_NAMED.replace('which', 'bare')})(?: after all)?", re.I)
_WITHOUT = re.compile(rf"(?:leave|take|drop) (?P<who>[\w' -]{{2,40}}?) (?:out|off)(?: (?:of|from) (?:{_PLAN_OF}|{_NAMED.replace('which', 'bare')}))?", re.I)
_VERBS = "bring book drive cook buy pay make pack carry take get sort organise organize look do find reserve plan rent borrow print arrange choose pick prepare".split()
_ONE = {**{v + "s": v for v in _VERBS}, "does": "do", "carries": "carry"}
_JOB = re.compile(rf"(?:(?:and|also|no|yes|but|then|have|let|get|ask|with) )*(?P<who>[\w' -]{{1,40}}?)(?:'ll| will| can| could| should| has to| is going to| to)? (?P<do>(?:{'|'.join(_VERBS)}|{'|'.join(_ONE)})\b.+)", re.I)
_FREE_HANDS = re.compile(r"(?:(?:and|no|but) )*(?P<who>[\w' -]{1,40}?) (?:has nothing to (?:do|bring)|doesn'?t (?:have to|need to) (?:do|bring) anything|does nothing|brings nothing)", re.I)
_FOR_PLAN = re.compile(r",? (?:for|on|to|in) (?:the|our|my) (?:(?!(?:for|on|to|in)\b)[\w']+ )*(?:plan|trip)$", re.I)
_NOT_ME = re.compile(r"(?:(?:no|sorry),? )*(?:i can'?t (?:come|go|make it)|i(?:'m| am) not (?:coming|going)|count me out)(?: to .{1,40})?", re.I)
_EACH = re.compile(rf"(?:(?:no|yes|but|and|make it|say|it's|it is|it costs?|it'll cost|about|around|set (?:it|the (?:cost|price|share)) (?:to|at)) )*(?P<n>\d[\d.,]*) ?(?P<c>{_COIN})? (?:each|a head|per person|a person)", re.I)
_NO_ROWS = re.compile(r"(?:(?:yes|no|but|propose it) )*(?:without|leave out) (?:the )?(?:details|timeline|programme|program|schedule|hours|day by day)", re.I)
_HOLD = re.compile(r"\b(?:no|yes|but|and|instead|make it|move it to|what about|how about|rather|better|please|let'?s (?:say|do)|start(?:ing)?|propose it)\b|[,.!?]", re.I)


def _long(said: str) -> int:
    """Days it lasts: "two nights" is three, "a weekend" two. 0 when it isn't said."""
    m = _LONG.search(said)
    if m:
        n = 3 if m["n"].lower() == "a few" else _count(m["n"].lower())
        return n * 7 if m["u"].lower() == "week" else n + (m["u"].lower() == "night")
    return 2 if re.search(r"\b(?:a|our|the|long|whole) weekend\b|\bweekend (?:in|away|trip)\b", said, re.I) and not re.search(r"\b(?:this|next) weekend\b", said, re.I) else 0


def when_of(said: str, now: datetime, weekend: int = 4) -> tuple[date, date, bool] | None:
    """(first, last, whether it is just those days) of "in January", "between the 5th and the 20th", "from Thursday to Saturday". None if that isn't understood."""
    t, today = " ".join(re.sub(r"\b(?:some ?time|maybe|please|either)\b|[,.!?]", " ", said.lower()).split()), now.date()
    if not t:
        return None
    first = last = None
    exact = False
    m = re.fullmatch(rf"(?:in |during |for |over )*(?:(early|late) )?(?:(next|this) month|(?:next )?({_MONTH})(?: (\d{{4}}))?)", t)
    if m:
        n = _MONTHS.index(m[3]) + 1 if m[3] else (today.month if m[2] == "this" else today.month % 12 + 1)
        year = int(m[4]) if m[4] else today.year + (n < today.month)
        first, after = date(year, n, 1), date(year + n // 12, n % 12 + 1, 1)
        last = after - timedelta(days=1)
        first, last = (first, first + timedelta(days=14)) if m[1] == "early" else (first + timedelta(days=14), last) if m[1] == "late" else (first, last)
    if not first and (m := re.fullmatch(rf"(?:in |over |during )?(?:the )?next ({_COUNT}|few) (day|week|month)s", t)):
        n = 3 if m[1] == "few" else _count(m[1])
        first, last = today + timedelta(days=1), today + timedelta(days=n * {"day": 1, "week": 7, "month": 30}[m[2]])
    if not first:
        a, b, rest = find_dates(t, today, weekend)
        if isinstance(a, date) and not re.sub(r"\b(?:on|for|in|over)\b", "", rest).strip():
            first, last, exact = a, b if isinstance(b, date) else a, not t.startswith("between")
    if not first:
        w = read_days(t, now, weekend)
        if w and w.days and not w.exact and not w.at and not w.part and not w.after:
            first, last, exact = w.days[0], w.days[-1], "weekend" in t or len(w.days) == 1
    if not first:
        return None
    first = max(first, today)
    if last < first or (first - today).days > FAR:
        return None
    return first, min(last, first + timedelta(days=MOST_RANGE - 1)), exact


# ---------- days ----------
def runs(days, least: int = 1) -> list[tuple[date, date]]:
    """The days as stretches, those of at least that many."""
    out: list[list[date]] = []
    for d in sorted(set(days)):
        if out and d - out[-1][1] == timedelta(days=1):
            out[-1][1] = d
        else:
            out.append([d, d])
    return [(a, b) for a, b in out if (b - a).days + 1 >= least]


def said_run(a: date, b: date) -> str:
    """ "Thursday 7 to Saturday 9 January"."""
    end = f"{b:%A} {b.day} {b:%B}"
    return end if a == b else f"{a:%A} {a.day}{'' if a.month == b.month else f' {a:%B}'} to {end}"


def said_days(days, most: int = SAID_RUNS) -> str:
    got = runs(days)
    if len(got) > most:
        return f"{_and([said_run(*r) for r in got[:most - 1]])}, and {len(got) - most + 1} more times"
    return _and([said_run(*r) for r in got]) if got else ""


def count(n: int, what: str) -> str:
    return f"{'one two three four five six seven eight nine ten'.split()[n - 1] if n <= 10 else n} {what}{'' if n == 1 else 's'}"


def money(n: float, currency: str) -> str:
    return f"{_figure(n)} {MONEY.get(currency, currency)}".strip()


def _each_day(a: date, n: int) -> list[date]:
    return [a + timedelta(days=i) for i in range(n)]


# ---------- what comes from others ----------
def _day(x) -> date | None:
    try:
        return date.fromisoformat(x) if isinstance(x, str) and re.fullmatch(r"\d{4}-\d\d-\d\d", x) else None
    except ValueError:
        return None


def _span(body: dict, a: str, b: str, most: int, today: date) -> tuple[date, date] | None:
    first, last = _day(body.get(a)), _day(body.get(b))
    return (first, last) if first and last and today <= last and first <= last and (last - first).days < most and (first - today).days <= FAR + 1 else None


def _cash(body: dict, key: str) -> tuple[float | None, str]:
    n, c = body.get(key), body.get("currency")
    n = _number(n) if type(n) in (int, float) else None
    return n, c if isinstance(c, str) and re.fullmatch(r"[A-Z]{3}", c) else ""


def read_ask(body: dict, today: date) -> dict | None:
    """Someone wants to plan something with the user."""
    span, long, what = _span(body, "first", "last", MOST_RANGE, today), _int(body.get("long"), 1, MOST_LENGTH), clean_what(body.get("what"))
    others = body.get("with")
    if not span or not long or not what or not isinstance(others, list):
        return None
    return {"what": what, "trip": body.get("trip") is True, "first": span[0].isoformat(), "last": span[1].isoformat(), "long": long, "with": [n for n in (clean_name(x) for x in others[:MOST_WITH] if isinstance(x, str)) if n]}


def read_part(body: dict, p: dict) -> dict | None:
    """What a friend gives to a plan of the user's."""
    if not isinstance(body.get("days"), list) or not isinstance(body.get("likes"), list):
        return None
    days = {d for d in map(_day, body["days"][:MOST_RANGE]) if d and p["first"] <= d.isoformat() <= p["last"]}
    n, c = _cash(body, "limit")
    return {"days": [d.isoformat() for d in sorted(days)], "limit": n, "currency": c, "likes": [x for x in LIKES if x in body["likes"][:40]], "note": clean_words(body.get("note"), MOST_NOTE)}


def read_offer(body: dict, today: date) -> dict | None:
    """The plan as it is proposed to the user."""
    span, ver = _span(body, "start", "end", MOST_LENGTH, today), _int(body.get("ver"), 1, 10_000)
    if not span or not ver:
        return None
    each, c = _cash(body, "each")
    others, rows = [], []
    for x in body["others"][:MOST_WITH + 1] if isinstance(body.get("others"), list) else []:
        if isinstance(x, list) and len(x) == 2 and isinstance(x[0], str) and (job := clean_words(x[1], MOST_JOB)):
            others.append([clean_name(x[0]), job])
    for x in body["rows"][:MOST_ROWS] if isinstance(body.get("rows"), list) else []:
        day = _day(x[0]) if isinstance(x, list) and len(x) == 3 else None
        if day and span[0] <= day <= span[1] and (what := clean_words(x[2], 100)):
            rows.append([day.isoformat(), x[1] if isinstance(x[1], str) and re.fullmatch(r"[0-2]\d:[0-5]\d", x[1]) else "", what])
    return {"ver": ver, "start": span[0].isoformat(), "end": span[1].isoformat(), "each": each, "currency": c, "job": clean_words(body.get("job"), MOST_JOB), "others": others, "rows": sorted(rows, key=lambda r: (r[0], r[1] or "99"))}


PART = _object(understood={"type": "boolean"}, coming={"type": "boolean"}, days={"type": "array", "items": {"type": "string"}}, limit={"type": "number"}, currency={"type": "string"},
               likes={"type": "array", "items": {"type": "string", "enum": list(LIKES)}}, note={"type": "string"})


def part_prompt(p: dict, part: dict, heard: str, now: datetime) -> str:
    """Only the user's own words go in, never what the friend wrote."""
    return "\n".join([
        f"Now is {now:%A %d %B %Y, %H:%M}. A friend wants to plan something with the user that lasts {count(p['long'], 'day')}, some time from {p['first']} to {p['last']}. The user gives their part of it: when they can, what it may cost them, what they'd like to do.",
        f"What would be told the friend so far: {json.dumps(part, ensure_ascii=False)}",
        "The user now says how it should be. Give it again, whole:",
        "- days: every single day the user can do, as YYYY-MM-DD, only from that time. Keep the days so far if they say nothing about when. \"Only\" some days takes the others away.",
        f"- limit: the most it may cost them, 0 if they never said. currency: three letters, \"\" if unknown{'; they most likely pay in ' + p['currency'] if p['currency'] else ''}.",
        "- likes: what they'd like to do, only from the list allowed.",
        "- note: anything else they want the friend to be told, short, in their own words as \"I\". Usually \"\". Never why they can't do a day, unless they say to tell that.",
        "- coming: false if they don't want to come at all. understood: false if what they said isn't about this.",
        "", f"What the user said (heard by speech recognition): {heard}", "", 'Reply with JSON only: {"understood": true, "coming": true, "days": ["..."], "limit": 0, "currency": "", "likes": [], "note": ""}'])


class FriendPlans:
    def __init__(self, talk, path: Path | None = None):
        """talk: the FriendTalk, which has the way to the friends, the questions and the moments to speak up."""
        self.talk, self.path = talk, path
        self.plans: list[dict] = []   # {id, mine, what, trip, first, last, long, made, state, tell, told, last_told, ...}: see _new and _asked
        self.card: dict | None = None
        self._just: dict | None = None         # the plan he has only just spoken of
        self._told: dict[str, list] = {}       # when each friend had something said
        self._free: dict[str, tuple] = {}      # the user's free days, by plan, and when that was read
        self._lock = threading.RLock()
        self._load()
        talk.friends.on(KIND, self._came)
        talk.more.append(self.due)
        talk.forgotten.append(self.forget)

    @property
    def runner(self):
        return self.talk.runner

    @property
    def user(self) -> str:
        return self.talk.user

    def _today(self) -> date:
        return self.talk.now().date()

    # ---------- what is kept ----------
    def _load(self):
        try:
            got = json.loads(self.path.read_text(encoding="utf-8")) if self.path and self.path.exists() else []
            for p in got:
                p["id"], p["what"], p["tell"], p["told"], date.fromisoformat(p["first"]), date.fromisoformat(p["last"]), datetime.fromisoformat(p["made"]), p["people"] if p["mine"] else p["from"]
            self.plans = got
        except (OSError, ValueError, TypeError, KeyError) as e:
            print(f"(friends' plans: starting afresh, they couldn't be read: {e.__class__.__name__})")

    def _save(self):
        """Raises OSError if it can't."""
        if not self.path:
            return
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            new = self.path.with_suffix(".new")
            new.write_text(json.dumps(self.plans, ensure_ascii=False), encoding="utf-8")
            new.replace(self.path)

    def _keep(self):
        try:
            self._save()
        except OSError as e:
            print(f"(friends' plans: couldn't write it down: {e.__class__.__name__})")

    def forget(self, id: str = ""):
        """That friend is gone, or everyone."""
        with self._lock:
            for p in self.plans:
                if p["mine"]:
                    p["people"].pop(id, None)
                    p["jobs"].pop(id, None)
            self.plans = [p for p in self.plans if id and (p["people"] if p["mine"] else p["from"] != id)]
            self._keep()

    def _drop(self, p: dict):
        with self._lock:
            self.plans = [x for x in self.plans if x is not p]
            self._keep()

    def _tidy(self):
        now, today = self.talk.now(), self._today().isoformat()

        def over(p: dict) -> bool:
            if p["state"] == "settled":
                return p["end"] < today
            return p["last"] < today or now - datetime.fromisoformat(p["made"]) > KEPT or p["state"] == "over" and not p["tell"]
        with self._lock:
            if any(map(over, self.plans)):
                self.plans = [p for p in self.plans if not over(p)]
                self._keep()

    # ---------- saying it ----------
    def _what(self, p: dict) -> str:
        """What it is called. A friend's word for it is kept from the conversation."""
        return p["what"] if p["mine"] else unkept(p["what"])

    def _friend(self, p: dict) -> str:
        return (self.talk.friends.get(p["from"]) or {"name": "Someone"})["name"]

    def _in(self, p: dict) -> list[str]:
        """Who is in a plan of the user's, by id."""
        return [k for k, x in p["people"].items() if not x["out"]]

    def _names(self, p: dict, ids) -> str:
        return _and([p["people"][k]["name"] for k in ids])

    def _them(self, p: dict, ids=None) -> list[dict]:
        return [f for f in (self.talk.friends.get(k) for k in (self._in(p) if ids is None else ids)) if f]

    def _shows(self) -> bool:
        return self.runner.display is not None and self.talk.here()

    def _show(self, title: str, text: str) -> str:
        """Put it up. text may have a friend's words in it, marked as unkept. " on my display" or ""."""
        if not self._shows():
            return ""
        self.runner.display.put_up(title, text, key=CARD, private=True)
        return "on my display"

    def _sent(self, p: dict, ids, body) -> list[str]:
        """body(id) to each of them. The names of those it couldn't go to."""
        failed = []
        for k in ids:
            try:
                p["people"][k]["msg"] = self.talk.friends.send(k, KIND, {**body(k), "id": p["id"]})
            except NotSent as e:
                print(f"[friends' plans] not sent: {e.__class__.__name__}")
                failed.append(k)
        if len(failed) == len(list(ids)):
            raise ActionError(f"I couldn't hand it over to {self._names(p, failed)}'s Jarvis, {self.user}, so nothing was sent.")
        self.talk._did(f"sent something about a plan to {self.talk._whose(self._them(p, [k for k in ids if k not in failed]))}")
        return failed

    # ---------- the user's own days ----------
    def _my_days(self, p: dict) -> list[date] | None:
        """The days of its time on which nothing is on, or None if that can't be told from here."""
        now = self.talk.now()
        at, days = self._free.get(p["id"], (None, None))
        if at and now - at < LOOKED:
            return days
        run, first, last = self.runner, max(date.fromisoformat(p["first"]), now.date()), date.fromisoformat(p["last"])
        if run.outlook is None:
            return None
        try:
            start = datetime.combine(first, datetime.min.time())
            taken = [(e["start"].replace(tzinfo=None), e["end"].replace(tzinfo=None)) for e in run.outlook.events(start, datetime.combine(last, datetime.max.time())) if not e["all_day"]]
        except Exception as e:  # Outlook is closed, or won't answer
            print(f"[friends' plans] the calendar couldn't be read: {e.__class__.__name__}")
            return None
        weekend = self.talk.weekend()

        def free(day: date) -> bool:
            midnight = datetime.combine(day, datetime.min.time())
            if any(a < midnight.replace(hour=CLOSES_AT) and b > midnight.replace(hour=OPENS_AT) for a, b in taken) or run.trips and run.trips.away_on(day):
                return False
            if any(x is not p and x["state"] == "settled" and x["start"] <= day.isoformat() <= x["end"] for x in list(self.plans)):
                return False
            if run.toddle is None:
                return True
            try:
                return not run.toddle.lessons(day, wait=False)
            except Exception:  # not read yet, so a school day counts as one
                return day.weekday() in (weekend, (weekend + 1) % 7)
        days = [d for d in _each_day(first, (last - first).days + 1) if free(d)]
        self._free[p["id"]] = now, days
        return days

    def _currency(self) -> str:
        missions = self.runner.missions
        return AT_HOME.get(((missions._home() if missions else None) or {}).get("code", ""), "")

    # ---------- starting one ----------
    def _new(self, what: str, trip: bool, them: list[dict], limit, currency: str) -> dict:
        """state: asking (for their parts), choosing (they are in), proposed, settled, over. tell: what there is to say: parts, worked, answers."""
        return {"id": secrets.token_hex(8), "mine": True, "what": what, "trip": trip, "first": "", "last": "", "long": 0, "made": self.talk.now().isoformat(timespec="minutes"), "state": "asking", "tell": "", "told": 0, "last_told": "",
                "people": {f["id"]: {"name": f["name"], "msg": "", "part": None, "out": False, "yes": 0, "but": "", "heard": False} for f in them}, "limit": limit, "currency": currency,
                "ver": 0, "start": "", "end": "", "each": None, "jobs": {}, "rows": True, "mission": "", "fixed": False, "booked": []}

    def _begin(self, said: str) -> str | None:
        """ "Plan Aqaba with Omar and Sara in January, for two nights and under 100 dinars"."""
        m = _START.fullmatch(said)
        if not m or _NOT_WHAT.search(m["what"]):
            return None
        limit, currency = None, ""
        whole, rest, what = said, m["rest"], m["what"]
        if g := _CASH.search(whole):
            limit, currency = _number(g["n"].replace(",", "").rstrip(".")), _coin(g["c"])
        rest, what = (_CASH.sub("", s) for s in (rest, what))
        long = _long(whole)
        rest, what = (re.sub(r"\s+", " ", _LONG.sub("", s)).strip(" ,") for s in (rest, what))
        when = []
        for i, s in enumerate((what, rest)):
            if g := re.search(rf"(?:^|,? )(?={_WHEN})", s, re.I):
                when.append(s[g.end():])
                s = s[:g.start()]
            what, rest = (s, rest) if not i else (what, s)
        spoke = bool(re.search(r"\bjarvis", rest, re.I))
        rest = re.sub(r"(?:'s|s')? jarvis(?:es)?\b", "", rest, flags=re.I)
        names = [n for n in people(rest.strip(" ,")) if n]
        if not names or len(names) > MOST_WITH:
            return None
        got = {n: self.talk.friends.find(n) for n in names}
        them, missing = [f for f in got.values() if f], [n if n != n.lower() else n.title() for n, f in got.items() if not f]
        if not them:
            if not spoke:
                return None  # something of the user's own, which a mission does
            raise ActionError(f"I'm not connected with {_and([n + chr(39) + 's' for n in missing])} Jarvis, {self.user}. Say, connect me with {missing[0]}'s Jarvis, and I'll make an invitation.")
        what = re.sub(r"^(?:a|an|the|our|my|some|this|that) (?=\w)", "", what.strip(" ,"), flags=re.I)
        place = re.fullmatch(r"(?:trip|holiday|vacation|getaway) (?:to|in) (.+)", what, re.I)
        trip = bool(_TRIP.search(what) or place or find(what.lower()))
        what = clean_what(place[1] if place else what)
        if not what or re.fullmatch(r"something|anything|it|that|day|weekend|trip|time", what, re.I) and not when:
            what = what if re.fullmatch(r"day|weekend|trip", what, re.I) else "something to do"
        if sum(p["mine"] and p["state"] != "over" for p in self.plans) >= MOST_MINE:
            raise ActionError(f"We have {MOST_MINE} plans with friends going already, {self.user}. Call one off first.")
        p = self._new(what, trip, list({f["id"]: f for f in them}.values()), limit, currency or (self._currency() if limit else ""))
        found = when_of(" ".join(when), self.talk.now(), self.talk.weekend()) if when else None
        if when and not found:
            raise ActionError(f"I didn't catch when that should be, {self.user}. Say, for instance, in January, or between the fifth and the twentieth.")
        self._dates(p, found, long)
        if missing:
            return self.talk._question(f"I'm not connected with {_and([n + chr(39) + 's' for n in missing])} Jarvis. Shall I plan it with {self._names(p, p['people'])}, and leave {_and(missing)} to you?", lambda: self._offer_ask(p), f"Planning {what} with friends.")
        return self._offer_ask(p)

    @staticmethod
    def _dates(p: dict, found, long: int):
        if found:
            p["first"], p["last"] = found[0].isoformat(), found[1].isoformat()
            whole = (found[1] - found[0]).days + 1
            p["long"] = min(long, whole) if long else whole if found[2] and whole <= MOST_LENGTH and (p["trip"] or whole == 1) else 0 if p["trip"] else 1
        else:
            p["long"] = long
        p["long"] = min(p["long"], MOST_LENGTH)

    def _offer_ask(self, p: dict, lead: str = "") -> str:
        if not p["first"] or not p["long"]:
            def answer(heard: str):
                t = plain(heard)
                if _another(heard) and not re.search(rf"\b(?:day|night|week|month|weekend|{_MONTH})", t, re.I):
                    return None
                return lambda: self._timed(p, t)
            question = f"When could it be, {self.user}, and how many days should it last?" if not p["first"] and not p["long"] else f"How many days should it last, {self.user}?" if p["first"] else f"When could it be, {self.user}?"
            return lead + self.talk._question(question, None, f"Planning {p['what']} with {self._names(p, p['people'])}. You asked when, and for how long.", answer, needs=True)
        them = self._them(p, p["people"])
        time = said_run(date.fromisoformat(p["first"]), date.fromisoformat(p["last"]))
        whole = (date.fromisoformat(p["last"]) - date.fromisoformat(p["first"])).days + 1 == p["long"]
        others = f" They'll see that it's for {_and([f['name'] for f in them])}." if len(them) > 1 else ""
        words = f"to plan {p['what']} with you, {'' if whole else count(p['long'], 'day') + ' from '}{time}"
        return lead + self.talk._question(f"I'd ask {self.talk._whose(them)} {words}: which days they can, what they can spend and what they'd like to do.{others} Shall I?", lambda: self._ask(p), f"Asking {self.talk._whose(them)} {words}.",
                                          refused=lambda: f"Then I've asked nobody, {self.user}.", to=self.talk._whose(them), words=f"Shall we plan {p['what']}, {time}?")

    def _timed(self, p: dict, said: str) -> str:
        long, rest = _long(said), _LONG.sub("", said)
        if not long and p["first"] and (m := re.search(rf"\b({_COUNT})\b", said.lower())):
            long = _count(m[1])
        found = when_of(re.sub(r"^\s*(?:and|for|it|just|so|then|could be|should be|be| )+\b|\b(?:and|for|lasting)\s*$", "", " ".join(rest.replace(",", " ").split())), self.talk.now(), self.talk.weekend()) if not p["first"] else None
        if found:
            self._dates(p, found, long or p["long"])
        elif long:
            p["long"] = min(long, MOST_LENGTH)
        else:
            raise ActionError(f"I didn't catch that, {self.user}, so I've asked nobody. Say it all at once, such as: plan {p['what']} with {self._names(p, p['people'])} in January for three days.")
        return self._offer_ask(p)

    def _ask(self, p: dict) -> str:
        with self._lock:
            self.plans.append(p)  # before it goes, so that no answer can come too early
            try:
                self._save()
            except OSError as e:
                self.plans.remove(p)
                raise ActionError(f"I couldn't write that down, {self.user}, so nothing was sent.") from e
        names = {k: x["name"] for k, x in p["people"].items()}
        try:
            failed = self._sent(p, list(names), lambda k: {"do": "ask", "what": p["what"], "trip": p["trip"], "first": p["first"], "last": p["last"], "long": p["long"], "with": [n for i, n in names.items() if i != k]})
        except ActionError:
            self._drop(p)
            raise
        with self._lock:
            for k in failed:
                p["people"].pop(k)
            self._keep()
        self._just = p
        return f"Asked, {self.user}. I'll tell you what they say." + (f" It couldn't go to {_and([names[k] for k in failed])}." if failed else "")

    # ---------- what comes ----------
    def _came(self, friend: dict, body: dict):
        """From the letterbox: only put down. Raises OSError if that fails, and it comes again."""
        id, do = body.get("id"), body.get("do")
        if not isinstance(id, str) or not re.fullmatch(r"[0-9a-f]{16}", id) or not isinstance(do, str):
            return
        with self._lock:
            before, was = list(self.plans), copy.deepcopy(self.plans)
            theirs = next((p for p in self.plans if not p["mine"] and p["id"] == id and p["from"] == friend["id"]), None)
            mine = next((p for p in self.plans if p["mine"] and p["id"] == id and friend["id"] in p["people"] and not p["people"][friend["id"]]["out"]), None)
            if mine:
                fresh = self._from_guest(mine, mine["people"][friend["id"]], do, body)
            elif do == "ask":
                fresh = not theirs and self._asked(friend, id, body)
            else:
                fresh = theirs and self._from_host(theirs, do, body)
            if not fresh:
                return
            if not mine or self._may_tell(friend["id"], True):  # however often they change their mind
                fresh["told"], fresh["last_told"] = 0, ""
            try:
                self._save()
            except OSError:
                self.plans = before
                for p, old in zip(before, was):  # the same ones, as a question that waits may be about one
                    p.clear()
                    p.update(old)
                raise

    def _asked(self, friend: dict, id: str, body: dict) -> dict | None:
        got = read_ask(body, self._today())
        if not got or sum(not p["mine"] and p["from"] == friend["id"] and p["state"] not in ("over", "left") for p in self.plans) >= MOST_THEIRS or sum(not p["mine"] and p["from"] == friend["id"] for p in self.plans) >= 4 * MOST_THEIRS:
            return None
        # state: asked, given (the user's part has gone), proposed, yes, settled, left (the user wants nothing of it), over
        p = {"id": id, "mine": False, "from": friend["id"], **got, "made": self.talk.now().isoformat(timespec="minutes"), "state": "asked", "tell": "ask", "told": 0, "last_told": "", "limit": None, "currency": "", "offer": None, "start": "", "end": "", "booked": []}
        self.plans.append(p)
        return p

    def _from_host(self, p: dict, do: str, body: dict) -> dict | None:
        """What the one who asked sends of a plan the user is asked to. Whoever has pulled out hears no more of it."""
        if p["state"] in ("left", "over"):
            return None
        if do == "offer":
            got = read_offer(body, self._today())
            if not got or got["ver"] <= (p["offer"] or {"ver": 0})["ver"]:
                return None
            p.update(offer=got, state="proposed", tell="offer", last=max(p["last"], got["end"]))
        elif do == "settled":
            if p["state"] != "yes" or body.get("ver") != p["offer"]["ver"]:  # only what the user has said yes to can be settled
                return None
            who = body.get("with")
            p.update(state="settled", tell="settled", start=p["offer"]["start"], end=p["offer"]["end"], **{"with": [n for n in (clean_name(x) for x in who[:MOST_WITH] if isinstance(x, str)) if n]} if isinstance(who, list) else {})
        elif do == "off":
            p.update(state="over", tell="off")
        else:
            return None
        return p

    def _from_guest(self, p: dict, x: dict, do: str, body: dict) -> dict | None:
        """What a friend sends to a plan of the user's."""
        n = _int(body.get("n"), 1, 1_000_000)
        if p["state"] == "over" or n and n <= x.get("n", 0):  # an earlier answer that comes after a later one
            return None
        if do == "part":
            part = read_part(body, p)
            if not part or x["part"] == part or p["state"] not in ("asking", "choosing"):
                return None
            x["part"], x["heard"], p["tell"] = part, False, "parts"
        elif do in ("yes", "but"):
            if p["state"] != "proposed" or body.get("ver") != p["ver"]:  # that was about an older one
                return None
            note = clean_words(body.get("note"), MOST_NOTE) if do == "but" else ""
            if do == "but" and not note or do == "yes" and x["yes"] == p["ver"] or note and note == x["but"]:
                return None
            x["yes"], x["but"], x["heard"], p["tell"] = p["ver"] if do == "yes" else 0, note, False, "answers"
        elif do == "out":
            x["out"], x["heard"] = True, False
            p["jobs"].pop(next(k for k, v in p["people"].items() if v is x), None)
            p["tell"] = "parts" if p["state"] in ("asking", "choosing") else "answers"
        else:
            return None
        x["n"] = n or x.get("n", 0)
        return p

    # ---------- by himself ----------
    def _may_tell(self, who: str, spend: bool = False) -> bool:
        now = self.talk.now()
        with self._lock:
            told = self._told[who] = [t for t in self._told.get(who, []) if now - t < timedelta(days=1)]
            if len(told) >= MOST_TOLD:
                return False
            if spend:
                told.append(now)
            return True

    def due(self) -> tuple | None:
        """As FriendTalk.due: the next thing to tell the user about a plan."""
        self._tidy()
        self._look_round()
        now = self.talk.now()
        for p in list(self.plans):
            again = p["told"] == 1 and p["last_told"] and now - datetime.fromisoformat(p["last_told"]) > AGAIN
            if not p["tell"] or p["told"] and not (again and not p["mine"] and p["tell"] in ("ask", "offer")):
                continue
            if p["mine"] and not self._ripe(p) or not p["mine"] and not self._may_tell(p["from"]):
                continue
            text, ask = self._bring_up(p)
            return text, ask and (lambda p=p, ask=ask: self._ask_now(p, ask)), lambda p=p, tell=p["tell"], over=ask is None: self._heard(p, tell, over)
        return None

    def _ripe(self, p: dict) -> bool:
        """Whether to speak of what has come so far: when everyone has answered, or some haven't for half a day."""
        if p["tell"] in ("worked", "silence"):
            return True
        waiting = [x for x in p["people"].values() if not x["out"] and not (x["part"] if p["tell"] == "parts" else x["yes"] == p["ver"] or x["but"])]
        since = datetime.fromisoformat(p.get("since") or p["made"])
        return not waiting or p["tell"] == "answers" and any(not x["heard"] and (x["but"] or x["out"]) for x in p["people"].values()) or self.talk.now() - since > SOME

    def _ask_now(self, p: dict, ask):
        self._just = p
        ask()

    def _heard(self, p: dict, tell: str, over: bool = False):
        with self._lock:
            p["told"], p["last_told"] = p["told"] + 1, self.talk.now().isoformat(timespec="minutes")
            if p["mine"]:
                for x in p["people"].values():
                    x["heard"] = True
                if p["tell"] == tell:
                    p["tell"] = ""
            else:
                self._may_tell(p["from"], True)
                if over or tell in ("settled", "off"):
                    p["tell"] = "" if p["tell"] == tell else p["tell"]
            self._keep()
        self._just = p

    def _bring_up(self, p: dict) -> tuple[str, object]:
        """(what to say, what then asks for the answer, or None)."""
        if p["mine"]:
            return {"parts": self._parts, "worked": self._worked, "answers": self._answers}.get(p["tell"], self._stands)(p)
        name, what = self._friend(p), self._what(p)
        if p["state"] == "over":
            return f"{name} has called off {what}, {self.user}." + (" It's still on your calendar." if p["booked"] else ""), None
        if p["state"] == "settled":
            return self._is_settled(p, name)
        if p["state"] in ("proposed", "yes"):
            return self._proposed(p, name)
        return self._wanted(p, name)

    # ---------- a friend's plan: the user's part ----------
    def _with(self, p: dict) -> str:
        """ "you and Sara"."""
        return "you" + (f" and {unkept(_and(p['with']))}" if p["with"] else "")

    def _wanted(self, p: dict, name: str) -> tuple[str, object]:
        first, last = date.fromisoformat(p["first"]), date.fromisoformat(p["last"])
        time = said_run(first, last) if (last - first).days + 1 == p["long"] else f"{count(p['long'], 'day')} from {said_run(first, last)}"
        days = self._my_days(p)
        part = {"days": [d.isoformat() for a, b in runs(days or [], p["long"]) for d in _each_day(a, (b - a).days + 1)], "limit": None, "currency": "", "likes": [], "note": ""}
        lead = f"{name}'s Jarvis asks {self._with(p)} to plan {self._what(p)} together, {time}."
        if days is None:
            question = "Which days can you do, what may it cost you, and what would you like to do?"
            return f"{lead} {question} I read it back before {name} hears it.", lambda: self._ask_part(p, name, question)
        ask = f"Shall I tell {name} that? Or say what else to tell, such as what it may cost you and what you'd like to do."
        return f"{lead} {self._would(p, part)} {ask}", lambda: self._ask_yes(p, name, part, ask)

    def _would(self, p: dict, part: dict) -> str:
        """The part as it goes, all of it."""
        days = [date.fromisoformat(d) for d in part["days"]]
        many = len(runs(days)) > SAID_RUNS
        where = many and self._show(f"What {self._friend(p)} would hear", "\n".join(f"- {said_run(*r)}" for r in runs(days)))
        out = [f"you can do {said_days(days, SAID_RUNS if where else 99)}{', all of it on my display' if where else ''}" if days else "none of the days suits you"]
        if part["limit"]:
            out.append(f"it may cost you {money(part['limit'], part['currency'])} at most")
        if part["likes"]:
            out.append(f"you'd like {_and(part['likes'])}")
        return f"I'd say {_and(out) if len(out) < 3 else ', '.join(out[:-1]) + ' and ' + out[-1]}." + (f" And from you: \"{part['note']}\"" if part["note"] else "")

    def _part_answer(self, p: dict, name: str, part: dict, again, yes: bool):
        """What an answer about the user's part does. yes: a yes or a no is one, as something was offered."""
        def answer(heard: str):
            t, kind = plain(heard), confirm_reply(heard, sending=True)
            if _missed(heard):
                return again
            if _LATER.fullmatch(t):
                return lambda: f"All right. Ask me what {name}'s Jarvis asked when you're ready."
            if _NOTHING.fullmatch(t) or kind == "no":
                return lambda: self._leave(p, name)
            if _CANT.fullmatch(t) or _NOT_ME.fullmatch(t):
                return lambda: self._offer_out(p)
            if kind == "yes" and yes or half_heard(heard) or _another(_to_them(heard, name)) or heard.strip().endswith("?") or len(t.split()) > 70:
                return None
            return lambda: self._other_part(p, name, part, heard, yes)
        return answer

    def _ask_part(self, p: dict, name: str, question: str, lead: str = "") -> str:
        part = {"days": [], "limit": None, "currency": "", "likes": [], "note": ""}
        return lead + self.talk._question(question, None, f"{name} asks the user to plan something together. You asked what to answer.", self._part_answer(p, name, part, lambda: self._again(p), False), needs=True)

    def _ask_yes(self, p: dict, name: str, part: dict, question: str) -> str:
        return self.talk._question(question, lambda: self._give(p, name, part), f"Telling {name}'s Jarvis the user's part of a plan. Nothing has gone yet.", self._part_answer(p, name, part, lambda: self._offer_part(p, name, part), True),
                                   lambda: self._leave(p, name), to=f"{name}'s Jarvis", words=self._would(p, part))

    def _offer_part(self, p: dict, name: str, part: dict, lead: str = "") -> str:
        question = f"Shall I tell {name} that?"
        would = self._would(p, part)
        self._ask_yes(p, name, part, question)
        return f"{lead}{would} {question}"

    def _other_part(self, p: dict, name: str, part: dict, heard: str, offered: bool) -> str:
        got = self.talk._json(part_prompt({**p, "currency": self._currency()}, part, heard, self.talk.now()), PART) or {}
        if got.get("understood") is True and got.get("coming") is False:
            return self._offer_out(p)
        currency = got.get("currency") if isinstance(got.get("currency"), str) else ""
        new = read_part({**got, "limit": got.get("limit") or None, "currency": currency.upper() or part["currency"] or self._currency()}, p) if got.get("understood") is True else None
        if not new:
            lead = "I couldn't make that out. "
            return self._offer_part(p, name, part, lead) if offered else self._ask_part(p, name, "Which days can you do, what may it cost you, and what would you like to do?", lead)
        if not new["limit"]:
            new["currency"] = ""
        return self._offer_part(p, name, new)

    def _leave(self, p: dict, name: str) -> str:
        """The user said no: the other side hears nothing."""
        with self._lock:
            p["tell"] = ""
            self._keep()
        return f"Then I've told {name} nothing. To let them know, say, I can't come to {self._what(p)}."

    def _back(self, p: dict, body: dict, words: str):
        """One answer to the one who asked, after the yes."""
        f = self.talk.friends.get(p["from"])
        if not f or p not in self.plans or p["state"] == "over":
            raise ActionError(f"That plan has been called off, {self.user}.")
        with self._lock:
            p["n"] = p.get("n", 0) + 1  # which of our answers is the later one, as they may arrive in any order
        try:
            self.talk.friends.send(f, KIND, {**body, "id": p["id"], "n": p["n"]})
        except NotSent as e:
            raise ActionError(f"{str(e).rstrip('.')}, {self.user}.") from e
        self.talk._did(f"told {f['name']}'s Jarvis {words}")

    def _give(self, p: dict, name: str, part: dict) -> str:
        if p["state"] not in ("asked", "given"):  # it has gone on since it was read out
            raise ActionError(f"{name} has gone on with the plan since, {self.user}. Ask me what {name}'s Jarvis asked.")
        self._back(p, {"do": "part", **part}, "your part of a plan")
        with self._lock:
            p["state"], p["limit"], p["currency"] = "given", part["limit"], part["currency"]
            if p["tell"] == "ask":
                p["tell"] = ""
            self._keep()
        return f"Told {name}'s Jarvis, {self.user}. You'll get the plan to say yes to before anything is agreed."

    def _offer_out(self, p: dict) -> str:
        name = self._friend(p)

        def go() -> str:
            self._back(p, {"do": "out"}, "that you're not coming")
            with self._lock:
                p["state"], p["tell"] = "left", ""
                self._keep()
            return f"Told {name}'s Jarvis, {self.user}." + (" It's still on your calendar." if p["booked"] else "")
        return self.talk._question(f"I'd tell {name}'s Jarvis that you're not coming. Shall I?", go, f"Telling {name}'s Jarvis that the user isn't coming.", None, lambda: self._leave(p, name), to=f"{name}'s Jarvis", words="I'm not coming")

    # ---------- a friend's plan: yes to the user's part ----------
    def _proposed(self, p: dict, name: str) -> tuple[str, object]:
        o, days = p["offer"], self._my_days({**p, "id": f"{p['id']} {p['offer']['ver']}", "first": p["offer"]["start"], "last": p["offer"]["end"]})
        a, b = date.fromisoformat(o["start"]), date.fromisoformat(o["end"])
        share = f", about {money(o['each'], o['currency'])} for you" if o["each"] else ""
        said = [f"{name}'s Jarvis {'has changed the plan for' if o['ver'] > 1 else 'proposes'} {self._what(p)} with {self._with(p)}: {said_run(a, b)}{share}."]
        if o["job"]:
            said.append(f"Your part: {unkept(_dot(o['job']))}")
        if o["each"] and p["limit"] and o["currency"] == p["currency"] and o["each"] > p["limit"]:
            said.append(f"That's more than the {money(p['limit'], p['currency'])} you gave.")
        if days is not None and (busy := [d for d in _each_day(a, (b - a).days + 1) if d not in days]):
            said.append(f"You have something on {'then' if len(busy) > 2 else 'on ' + _and([f'{d:%A}' for d in busy])}.")
        if self._show(f"A plan from {name}", self._as_card(p, name)):
            said.append("The rest is on my display.")
        elif o["others"]:
            said.append(unkept(" ".join(f"{n or name}: {_dot(j)}" for n, j in o["others"])))
        question = f"Shall I say yes to your part? {name} and the others hear that you did."
        return f"{' '.join(said)} {question}", lambda: self._ask_offer(p, name, question, o["ver"])

    def _as_card(self, p: dict, name: str) -> str:
        """What a friend proposed. All but the days and numbers is their words."""
        o = p["offer"]
        lines = [f"**{said_run(date.fromisoformat(o['start']), date.fromisoformat(o['end']))}**", "", f"With {name}{''.join(', ' + n for n in p['with'])}"]
        lines += [f"Your share: about {money(o['each'], o['currency'])}"] if o["each"] else []
        lines += ["", "**Who does what**", *([f"- You: {o['job']}"] if o["job"] else []), *(f"- {n or name}: {j}" for n, j in o["others"])] if o["job"] or o["others"] else []
        return unkept("\n".join([*lines, *self._rows(o["rows"])]))

    @staticmethod
    def _rows(rows) -> list[str]:
        out, day = [], ""
        for d, at, what in rows:
            if d != day:
                out += ["", f"**{said_run(date.fromisoformat(d), date.fromisoformat(d))}**"]
                day = d
            out.append(f"- {at + ' ' if at else ''}{what}")
        return out

    def _ask_offer(self, p: dict, name: str, question: str, ver: int) -> str:
        """ver: the one that was read out. Another may have come while he spoke, and a yes isn't to that."""
        def answer(heard: str):
            t, kind = plain(heard), confirm_reply(heard, sending=True)
            if _missed(heard):
                return lambda: self._again(p)
            if _CANT.fullmatch(t) or _NOT_ME.fullmatch(t):
                return lambda: self._offer_out(p)
            if _NOTHING.fullmatch(t) or _LATER.fullmatch(t):
                return lambda: self._leave(p, name)
            if kind in ("yes", "no") or half_heard(heard) or _another(_to_them(heard, name)) or heard.strip().endswith("?"):
                return None
            return lambda: self._offer_but(p, name, ver, _to_them(heard, name))
        return self.talk._question(question, lambda: self._say_yes(p, name, ver), f"Saying yes to the user's part of a plan by {name}.", answer, lambda: self._leave(p, name), to=f"{name}'s Jarvis", words="Yes to my part")

    def _current(self, p: dict, ver: int):
        if p["state"] not in ("proposed", "yes") or p["offer"]["ver"] != ver:
            raise ActionError(f"The plan has changed since I read it out, {self.user}, so I've said nothing. I'll tell you the new one.")

    def _say_yes(self, p: dict, name: str, ver: int) -> str:
        self._current(p, ver)
        self._back(p, {"do": "yes", "ver": ver}, "yes to your part of a plan")
        with self._lock:
            p["state"], p["tell"] = "yes", ""
            self._keep()
        return f"Told {name}'s Jarvis, {self.user}. I'll tell you when it's settled."

    def _offer_but(self, p: dict, name: str, ver: int, heard: str) -> str:
        words = clean_words(_LEAD.sub("", " ".join(heard.split()), count=1), MOST_NOTE).strip(" ,")
        words = f"{words[:1].upper()}{words[1:]}" + ("" if words[-1:] in (".", "!", "?") else ".")

        def go() -> str:
            self._current(p, ver)
            self._back(p, {"do": "but", "ver": ver, "note": words}, "what you'd change in a plan")
            with self._lock:
                p["state"], p["tell"] = "proposed", ""
                self._keep()
            return f"Told {name}'s Jarvis, {self.user}. You haven't said yes to it."

        def changed(again: str):
            again = _to_them(again, name)
            return (lambda: self._offer_but(p, name, ver, again)) if _LEAD.match(plain(again) + " ") and confirm_reply(again, sending=True) not in ("yes", "no") else None
        return self.talk._question(f'Not a yes yet, and to {name}: "{words}" Shall I send it?', go, f"The user's answer to {name}'s plan, not sent yet: {words}", changed, lambda: self._leave(p, name), to=f"{name}'s Jarvis", words=words)

    def _is_settled(self, p: dict, name: str) -> tuple[str, object]:
        old = " The days it had before are still on your calendar." if p["booked"] and p["booked"] != [p["start"], p["end"]] else ""
        said = f"{self._what(p)} with {_and([name, *([unkept(_and(p['with']))] if p['with'] else [])])} is settled, {self.user}: {said_run(date.fromisoformat(p['start']), date.fromisoformat(p['end']))}.{old}"
        if self.runner.outlook is None or p["booked"] == [p["start"], p["end"]]:
            return said, None
        question = "Shall I put it on your calendar?"
        # Their word for it goes on the calendar, which models do read later: a few words, or none of them.
        what = p["what"] if len(p["what"].split()) <= MOST_TITLE else "Plan"
        return f"{said} {question}", lambda: self.talk._question(question, lambda: self._book(p, what, [name]), f"Putting a plan with {name} on the calendar.")

    def _book(self, p: dict, what: str, names: list[str]) -> str:
        days = (date.fromisoformat(p["end"]) - date.fromisoformat(p["start"])).days + 1
        a = Action("calendar_add", f"{p['start']}T00:00", subject=f"{what[:1].upper()}{what[1:]} with {_and(names)}", count=days * 24 * 60)
        said = self.runner.outlook.add_event(a.subject, a.target, a.count, all_day=True)
        noted.write_down(self.runner, a, "done", said, {})
        with self._lock:
            p["booked"] = [p["start"], p["end"]]
            self._keep()
        return said if p["mine"] else unkept(said)

    # ---------- the user's plan: their parts ----------
    def _parts(self, p: dict) -> tuple[str, object]:
        said = []
        for x in p["people"].values():
            if x["out"]:
                said.append(f"{x['name']} isn't coming.")
            elif x["part"]:
                g = x["part"]
                days = said_days([date.fromisoformat(d) for d in g["days"]])
                does = [f"can do {days or 'none of the days'}"] + ([f"can spend {money(g['limit'], g['currency'])} at most"] if g["limit"] else []) + ([f"would like {_and(g['likes'])}"] if g["likes"] else [])
                said.append(f"{x['name']} {_and(does)}." + (f" And they say: {_dot(_quote(g['note'], MOST_NOTE))}" if g["note"] else ""))
            else:
                said.append(f"{x['name']} hasn't answered yet.")
        text, given = f"About {p['what']}, {self.user}. {' '.join(said)}", [k for k in self._in(p) if p["people"][k]["part"]]
        if not self._in(p):
            return f"{text} So nobody is left. Say call off the {p['what']} plan, and it's gone.", None
        if len(given) < len(self._in(p)):
            return text, None
        text += " " + self._pick(p)
        self._show(p["what"], self._mine(p))
        if self.runner.missions is not None and self._shows() and not p["mission"]:
            question = f"Shall I work out what to do{' there' if p['trip'] else ''} and what it costs, before I propose it?"
            return f"{text} {question}", lambda: self._ask_work(p, question)
        if not p["start"]:
            return text, None
        question = f"Shall I propose that to {self._names(p, self._in(p))}?"
        return f"{text} {question}", lambda: self._ask_work(p, question, lambda: self._propose(p))

    def _pick(self, p: dict) -> str:
        """Choose the days, and say which."""
        n, first, last = p["long"], date.fromisoformat(p["first"]), date.fromisoformat(p["last"])
        can = {k: set(map(date.fromisoformat, p["people"][k]["part"]["days"])) for k in self._in(p) if p["people"][k]["part"]}
        mine = self._my_days(p)
        if mine is not None:
            can["me"] = set(mine)
        weekend = (self.talk.weekend(), (self.talk.weekend() + 1) % 7)
        # The start with the most people, then the most days off, then the soonest
        starts = [d for d in _each_day(first, (last - first).days + 2 - n) if d > self._today() or n == 1] or [first]
        best = max(starts, key=lambda d: (sum(set(_each_day(d, n)) <= c for c in can.values()), sum(x.weekday() in weekend for x in _each_day(d, n)), -d.toordinal()))
        cannot = [k for k, c in can.items() if not set(_each_day(best, n)) <= c]
        if len(cannot) == len(can):
            with self._lock:
                p["state"] = "choosing"
                self._keep()
            return "None of the days suits anyone." if not p["start"] else ""
        with self._lock:
            if not p["fixed"]:
                p["start"], p["end"] = best.isoformat(), (best + timedelta(days=n - 1)).isoformat()
            p["state"] = "choosing"
            self._keep()
        if p["fixed"]:
            return ""
        time = said_run(best, best + timedelta(days=n - 1))
        if not cannot:
            return f"{time} suits {'you all' if mine is not None else 'them, and I can’t see your calendar'}."
        return f"No time suits everyone. The best is {time}, but not for {_and([p['people'][k]['name'] if k != 'me' else 'you' for k in cannot])}."

    def _ask_work(self, p: dict, question: str, run=None) -> str:
        def answer(heard: str):
            t = plain(heard)
            if p["start"] and re.fullmatch(r"(?:(?:no|yes|just) )*propose it(?: (?:now|as it is|like that|first))*", t, re.I):
                return lambda: self._propose(p)
            return (lambda: self._propose(p)) if self._tweak(p, heard) else None
        return self.talk._question(question, run or (lambda: self._work(p)), f"The plan {p['what']} with friends.", answer, lambda: f"All right, {self.user}. Say propose the plan when you're ready.")

    # ---------- the user's plan: working it out ----------
    def request(self, p: dict) -> str:
        """What the mission is asked for. Of the friends' parts only days, numbers and wishes from LIKES are in it, and nobody's name."""
        inside, n = [p["people"][k] for k in self._in(p)], len(self._in(p)) + 1
        a, b = date.fromisoformat(p["start"]), date.fromisoformat(p["end"])
        time = f"on {a:%A} {a.day} {a:%B} {a.year}" if a == b else f"from {a:%A} {a.day} {a:%B} {a.year} to {b:%A} {b.day} {b:%B} {b.year}"
        out = [f"Plan {'a trip to ' if p['trip'] and not _TRIP.search(p['what']) else ''}{p['what']} for {n} people, {time}. The days are agreed, so don't change them. Put the costs on the board for all {n} together."]
        limit, currency = self._limit(p)
        if limit:
            out.append(f"It may cost at most {_figure(limit * n)} {currency} in all, which is {_figure(limit)} each.")
        likes = [x for x in LIKES if any(x in (y["part"] or {"likes": ()})["likes"] for y in inside)]
        if likes:
            out.append(f"Between them they'd like: {', '.join(likes)}.")
        return " ".join(out)

    def _limit(self, p: dict) -> tuple[float | None, str]:
        """The least anyone may spend, of those in the user's own money."""
        given = [(p["limit"], p["currency"]), *((x["limit"], x["currency"]) for k in self._in(p) if (x := p["people"][k]["part"]))]
        given = [(n, c) for n, c in given if n and c]
        currency = p["currency"] or (given[0][1] if given else "")
        return min((n for n, c in given if c == currency), default=None), currency

    def _work(self, p: dict) -> str:
        missions = self.runner.missions
        if missions is None or not self._shows():
            raise ActionError(f"I need my display and Claude to work out a plan, {self.user}. Say propose the plan to send it as it is.")
        if not p["start"]:
            raise ActionError(f"Which days shall it be, {self.user}? Say, for instance, start on the eighth.")
        request = self.request(p)
        _, said = missions.start(request)
        m = next((m for m in reversed(missions.missions) if m["request"] == request), None)
        with self._lock:
            self._reopen(p)
            p["mission"], p["worked"] = m["id"] if m else "", False
            self._keep()
        return said

    def _mission(self, p: dict) -> dict | None:
        missions = self.runner.missions
        return missions._get(p["mission"]) if missions and p["mission"] else None

    def _look_round(self):
        """What there is to say with nothing having come: nobody has answered for a day, or a mission is done."""
        for p in list(self.plans):
            if p["mine"] and p["state"] in ("asking", "proposed") and not p["tell"] and not p.get("quiet") and self.talk.now() - datetime.fromisoformat(p.get("since") or p["made"]) > SILENCE and \
                    not any(p["people"][k]["part"] if p["state"] == "asking" else p["people"][k]["yes"] or p["people"][k]["but"] for k in self._in(p)):
                with self._lock:
                    p["quiet"], p["tell"], p["told"] = True, "silence", 0
                    self._keep()
            m = self._mission(p) if p["mine"] and p["state"] == "choosing" and not p.get("worked") else None
            if m and m["state"] in ("done", "failed"):
                with self._lock:
                    p["worked"], p["tell"], p["told"] = True, "worked", 0
                    self._keep()

    def _share(self, p: dict) -> tuple[float | None, str]:
        """What it costs each: as the user said, or from the mission's board."""
        if p["each"]:
            return p["each"], p["currency"]
        m = self._mission(p)
        spent = self.runner.missions._spent(m) if m else 0
        return (float(math.ceil(spent / (len(self._in(p)) + 1))), m["currency"]) if spent else (None, "")

    def _timeline(self, p: dict) -> list[list[str]]:
        m = self._mission(p) if p["rows"] else None
        return [[r["day"], r["at"], clean_words(r["what"], 100)] for r in (m or {"timeline": ()})["timeline"] if p["start"] <= r["day"] <= p["end"]][:MOST_ROWS]

    def _worked(self, p: dict) -> tuple[str, object]:
        each, currency = self._share(p)
        question = f"Shall I propose it to {self._names(p, self._in(p))}?"
        return f"The plan for {p['what']} is worked out, {self.user}{f': about {money(each, currency)} each' if each else ''}. {question}", lambda: self._ask_work(p, question, lambda: self._propose(p))

    # ---------- the user's plan: proposing it ----------
    def _reopen(self, p: dict):
        """It isn't what they were asked about any more: their yeses don't count, and it has to be proposed again."""
        if p["state"] in ("proposed", "settled"):
            p["state"], p["tell"] = "choosing", ""
            for x in p["people"].values():
                x["yes"], x["but"] = 0, ""

    def _tweak(self, p: dict, heard: str, surely: bool = True) -> bool:
        """Change the plan as the user says: "Omar brings the tent", "80 dinars each", "start on Friday". Whether it was one.
        surely: it is an answer about the plan, or names it. Else "I'll get some coffee" and "tomorrow" are about something else."""
        t = _FOR_PLAN.sub("", plain(heard))
        with self._lock:
            if _NO_ROWS.fullmatch(t):
                p["rows"] = False
            elif (m := _EACH.fullmatch(t)) and _number(m["n"].replace(",", "")):
                p["each"], p["currency"] = _number(m["n"].replace(",", "")), _coin(m["c"] or "") or p["currency"] or self._share(p)[1] or self._currency()
            elif (m := _FREE_HANDS.fullmatch(t)) and (k := self._one(p, m["who"])):
                p["jobs"].pop(k, None)
            elif (m := _JOB.fullmatch(t)) and (k := self._one(p, m["who"])) and (surely or k != "me"):
                verb, _, rest = m["do"].partition(" ")
                rest, instead = re.subn(r",? instead$", "", rest, flags=re.I)
                job, had = clean_words(f"{_ONE.get(verb.lower(), verb.lower())} {rest}", MOST_JOB), p["jobs"].get(k)
                p["jobs"][k] = job if instead or not had or had == job else clean_words(f"{had}, {job}", MOST_JOB)
            elif surely and p["first"] and (w := when_of(_HOLD.sub(" ", t), self.talk.now(), self.talk.weekend())) and w[2]:
                n = (w[1] - w[0]).days + 1
                if n > MOST_LENGTH:
                    raise ActionError(f"Three weeks is the longest I can plan with friends, {self.user}.")
                p["long"] = n if n > 1 else p["long"]
                p["start"], p["end"], p["fixed"] = w[0].isoformat(), (w[0] + timedelta(days=p["long"] - 1)).isoformat(), True
                p["first"], p["last"] = min(p["first"], p["start"]), max(p["last"], p["end"])
            else:
                return False
            self._reopen(p)
            self._keep()
        return True

    def _one(self, p: dict, who: str) -> str | None:
        """Whose name that is in the plan: an id, or "me"."""
        who = who.strip()
        if re.fullmatch(r"i|i'll|me|i'm", who, re.I):
            return "me"
        name = clean_name(who).casefold()
        found = [k for k in self._in(p) if name and (p["people"][k]["name"].casefold() == name or name in p["people"][k]["name"].casefold().split())]
        return found[0] if len(found) == 1 else None

    def _offer(self, p: dict, k: str) -> dict:
        """What one of them gets: the plan, and of the others only what the user gave them to do."""
        each, currency = self._share(p)
        others = [["" if j == "me" else p["people"][j]["name"], job] for j, job in p["jobs"].items() if j != k]
        return {"do": "offer", "ver": p["ver"] + 1, "start": p["start"], "end": p["end"], "each": each, "currency": currency if each else "", "job": p["jobs"].get(k, ""), "others": others, "rows": self._timeline(p) if self._shows() else []}

    def _propose(self, p: dict) -> str:
        if not p["start"]:
            if not any(p["people"][k]["part"] for k in self._in(p)):
                raise ActionError(f"Nobody has given their part yet, {self.user}. Say, for instance, start on the eighth, to choose the days yourself.")
            self._pick(p)
            if not p["start"]:
                raise ActionError(f"No days suit anyone, {self.user}. Say which, for instance, start on the eighth.")
        them = self._them(p)
        if not them:
            raise ActionError(f"Nobody is left in that plan, {self.user}.")
        offers = {f["id"]: self._offer(p, f["id"]) for f in them}
        one = next(iter(offers.values()))
        shown_ = self._show(f"{p['what']}: what they get", self._as_offered(p, offers))
        cost = f", about {money(one['each'], one['currency'])} each" if one["each"] else ""
        jobs = f" {' '.join(f'{self._called(p, k)}: {_dot(j)}' for k, j in p['jobs'].items())}" if p["jobs"] else ""
        whose, time = self.talk._whose(them), said_run(date.fromisoformat(p["start"]), date.fromisoformat(p["end"]))

        def answer(heard: str):
            return (lambda: self._propose(p)) if self._tweak(p, heard) else None

        def go() -> str:
            now = json.dumps({f["id"]: self._offer(p, f["id"]) for f in self._them(p)}, sort_keys=True)
            if now != json.dumps(offers, sort_keys=True):  # a friend pulled out, or the mission went on, since the user was asked
                raise ActionError(f"The plan has changed since I asked, {self.user}, so I sent nothing. Say propose the plan again.")
            failed = self._sent(p, list(offers), offers.get)
            with self._lock:
                p["ver"], p["state"], p["tell"], p["since"] = p["ver"] + 1, "proposed", "", self.talk.now().isoformat(timespec="minutes")
                p["quiet"] = False
                for x in p["people"].values():
                    x["yes"], x["but"], x["heard"] = 0, "", False
                self._keep()
            self._just = p
            return f"Proposed, {self.user}. It's settled once {'they have all' if len(offers) > 1 else self._names(p, offers) + ' has'} said yes." + (f" It couldn't go to {self._names(p, failed)}." if failed else "")
        return self.talk._question(f"I'd propose {p['what']}, {time}{cost}, to {whose}.{jobs}{' What each of them gets is on my display.' if shown_ else ''} Shall I?", go, f"Proposing the plan {p['what']} to {whose}.", answer, to=whose, words=f"{p['what']}, {time}{cost}")

    def _called(self, p: dict, k: str) -> str:
        return "You" if k == "me" else p["people"][k]["name"] if k in p["people"] else "Someone"

    def _as_offered(self, p: dict, offers: dict) -> str:
        """Everything that goes, and to whom."""
        one = next(iter(offers.values()))
        lines = [f"**{said_run(date.fromisoformat(p['start']), date.fromisoformat(p['end']))}**", ""] + ([f"About {money(one['each'], one['currency'])} each"] if one["each"] else [])
        lines += [f"- {self._called(p, k)}: {j}" for k, j in p["jobs"].items()] or ["Nobody has a job yet. Say, for instance, Omar brings the tent." if "Omar" in self._names(p, offers) else "Nobody has a job yet."]
        return "\n".join([*lines, *self._rows(one["rows"]), "", "Not in it: what anyone can spend, or which other days they can."])

    def _answers(self, p: dict) -> tuple[str, object]:
        """How they took the proposal."""
        x = {k: p["people"][k] for k in self._in(p)}
        yes, but = [k for k, v in x.items() if v["yes"] == p["ver"]], [k for k, v in x.items() if v["but"]]
        silent, out = [k for k in x if k not in yes and k not in but], [v["name"] for v in p["people"].values() if v["out"] and not v["heard"]]
        said = [f"{_and(out)} {'has' if len(out) == 1 else 'have'} pulled out."] if out else []
        said += [f"{self._names(p, yes)} {'has' if len(yes) == 1 else 'have'} said yes."] if yes else []
        said += [f"{x[k]['name']} hasn't said yes, but says: {_dot(_quote(x[k]['but'], MOST_NOTE))}" for k in but]
        said += [f"{self._names(p, silent)} {'has' if len(silent) == 1 else 'have'}n't answered yet."] if silent else []
        text = f"About {p['what']}, {self.user}. {' '.join(said)}"
        self._show(p["what"], self._mine(p))
        if not x:
            return f"{text} So nobody is left.", None
        if p["state"] == "settled":
            return text, None
        if silent or but:
            return text + (" Change the plan if you like, and say propose it again." if but else ""), None
        on = self.runner.outlook is not None and p["booked"] != [p["start"], p["end"]]
        question = f"Shall I tell {'them all' if len(x) > 1 else x[yes[0]]['name']} that it's settled{', and put it on your calendar' if on else ''}?"
        ver, them = p["ver"], list(x)
        return f"{text} {question}", lambda: self._ask_settle(p, question, ver, them)

    def _ask_settle(self, p: dict, question: str, ver: int, them: list[str]) -> str:
        def go() -> str:
            if p["ver"] != ver or self._in(p) != them or any(p["people"][k]["yes"] != ver for k in them):
                raise ActionError(f"Someone has changed their mind since, {self.user}, so I've told nobody.")
            failed = self._sent(p, them, lambda k: {"do": "settled", "ver": ver, "with": [p["people"][j]["name"] for j in them if j != k]})
            with self._lock:
                p["state"], p["tell"] = "settled", ""
                self._keep()
            said = f"It's settled, {self.user}: {p['what']}, {said_run(date.fromisoformat(p['start']), date.fromisoformat(p['end']))}." + (f" I couldn't tell {self._names(p, failed)}." if failed else "")
            if self.runner.outlook is None or p["booked"] == [p["start"], p["end"]]:
                return said
            old = " The days it had before are still there too." if p["booked"] else ""
            try:
                return f"{said} {self._book(p, p['what'], [p['people'][k]['name'] for k in them])}{old}"
            except ActionError as e:
                return f"{said} But it isn't on your calendar: {e}"
        return self.talk._question(question, go, f"Telling friends that the plan {p['what']} is settled.", None, lambda: f"Then I'll wait, {self.user}. Say how's the {p['what']} plan when you want to settle it.", to=self.talk._whose(self._them(p)), words=f"{p['what']} is settled")

    # ---------- how it stands ----------
    def _mine(self, p: dict) -> str:
        """The user's plan as a card."""
        lines = []
        if p["start"]:
            each, currency = self._share(p)
            lines += [f"**{said_run(date.fromisoformat(p['start']), date.fromisoformat(p['end']))}**" + (f", about {money(each, currency)} each" if each else ""), ""]
        for x in p["people"].values():
            g = x["part"]
            how = "not coming" if x["out"] else "said yes" if p["ver"] and x["yes"] == p["ver"] else f"not yet: {unkept(x['but'])}" if x["but"] else "proposed, no answer yet" if p["state"] == "proposed" else "in" if g else "no answer yet"
            lines.append(f"- **{x['name']}**: {how}")
            if g and not x["out"] and p["state"] in ("asking", "choosing"):
                lines += [f"  - {said_days([date.fromisoformat(d) for d in g['days']], 99) or 'none of the days'}"] + ([f"  - {money(g['limit'], g['currency'])} at most"] if g["limit"] else []) + ([f"  - {', '.join(g['likes'])}"] if g["likes"] else []) + ([f"  - {unkept(g['note'])}"] if g["note"] else [])
        if p["jobs"]:
            lines += ["", "**Who does what**", *(f"- {self._called(p, k)}: {j}" for k, j in p["jobs"].items())]
        return "\n".join(lines)

    def _stands(self, p: dict) -> tuple[str, object]:
        """What to say of the user's own plan when they ask."""
        inside = self._in(p)
        if not inside:
            return f"Nobody is left in {p['what']}, {self.user}. Say call off the {p['what']} plan, and it's gone.", None
        if p["state"] == "settled":
            self._show(p["what"], self._mine(p))
            return f"{p['what']} is settled, {self.user}: {said_run(date.fromisoformat(p['start']), date.fromisoformat(p['end']))}, with {self._names(p, inside)}.", None
        if p["state"] == "proposed" and any(p["people"][k]["yes"] or p["people"][k]["but"] for k in inside):
            return self._answers(p)
        if p["state"] != "proposed" and any(p["people"][k]["part"] or p["people"][k]["out"] for k in p["people"]):
            m = self._mission(p)
            if m and p["state"] == "choosing":
                return self._worked(p) if m["state"] in ("done", "failed") else (f"I'm working out {p['what']}, {self.user}. Say show me the mission to watch.", None)
            return self._parts(p)
        self._show(p["what"], self._mine(p))
        x = p["people"][inside[0]]
        way = {"waiting": "It hasn't left yet: I can't reach the internet, or what carries it.", "left": f"{x['name']}'s Jarvis hasn't fetched it yet. Their computer is probably off."}.get(self.talk.friends.on_its_way(x["msg"]), "") if len(inside) == 1 else ""
        return f"{self._names(p, inside)} {'has' if len(inside) == 1 else 'have'}n't answered about {p['what']} yet, {self.user}. {way}".strip(), None

    def _again(self, p: dict) -> str:
        """How a plan stands, said because the user asked, with the question that goes with it."""
        if not p["mine"] and p["state"] in ("given", "yes", "left") or not p["mine"] and p["state"] == "settled" and not p["tell"]:
            name, what = self._friend(p), self._what(p)
            if p["offer"]:
                self._show(f"A plan from {name}", self._as_card(p, name))
            return {"given": f"{name} has your part of {what}, {self.user}, and hasn't proposed the plan yet.", "yes": f"You've said yes to {what}, {self.user}. {name} hasn't said that it's settled yet.", "left": f"You aren't coming to {what}, {self.user}.",
                    "settled": f"{what} is settled, {self.user}: {said_run(date.fromisoformat(p['start']), date.fromisoformat(p['end']))}."}[p["state"]]
        tell = p["tell"]
        text, ask = self._bring_up(p)
        if tell:
            self._heard(p, tell, ask is None)
        self._just = p
        if ask:
            ask()
        return text

    # ---------- what the user says ----------
    def _find(self, *said) -> dict | None:
        """The plan these words are about: what it is called, or who it is with."""
        words = {w.removesuffix("'s") for s in said if s for w in re.findall(r"[\w']+", s.casefold())} - {"the", "our", "my", "a", "trip", "to", "with", "and", "plan", "shared", "jarvis", "for", "of"}
        live = [p for p in reversed(self.plans) if p["state"] != "over"]
        if not words:
            return None

        def about(p: dict) -> set:
            who = " ".join(x["name"] for x in p["people"].values()) if p["mine"] else self._friend(p)
            return set(re.findall(r"[\w']+", f"{p['what']} {who}".casefold()))
        return next((p for p in live if words <= about(p)), None)

    def _meant(self, m, just: dict | None, alone: bool = False) -> dict | None:
        """The plan a match is about. alone: "the plan" is enough if there is only one, as nothing else can be meant by the words round it."""
        d = m.groupdict()
        said = [d.get(k) for k in ("which", "more", "bare")]
        if any(said):
            return self._find(*said)
        live = [p for p in self.plans if p["state"] not in ("over", "left")]
        return just or (live[-1] if alone and len(live) == 1 or live and re.search(r"\bshared plan\b", m[0], re.I) else None)

    def handle(self, text: str) -> str | None:
        """What to say to it, or None if it isn't about a plan with friends."""
        self.card, just, self._just = None, self._just, None
        said = " ".join(plain(text.replace("’", "'")).split())
        if not said or len(said.split()) > 60:
            return None
        if just not in self.plans:
            just = None
        try:
            got = self._does(text, said, just)
        except (ActionError, NotSent) as e:
            self.runner.moved_on()
            return str(e) if isinstance(e, ActionError) else f"{str(e).rstrip('.')}, {self.user}."
        return got

    def _does(self, text: str, said: str, just: dict | None) -> str | None:
        if self.talk.friends.all() and _START.fullmatch(said):
            self.runner.moved_on()
            return self._begin(said)
        for m in filter(None, (rx.fullmatch(said) for rx in (_PROPOSE, _WORK, _STATE, _OFF))):
            if m["more"] and not m["which"] and not self._meant(m, just) and (them := [f for f in map(self.talk.friends.find, people(m["more"])) if f]):
                self.runner.moved_on()
                who = _and([f["name"] for f in them])
                return f"There's no such plan with {who}, {self.user}. Say, for instance, plan Aqaba with {who} in January."
        if not self.plans:
            return None
        if (w := parse(text, self.talk.now())) and w.kind == "news" and len(w.who) == 1 and (f := self.talk.friends.find(w.who[0])):
            p = next((p for p in reversed(self.plans) if not p["mine"] and p["from"] == f["id"] and p["state"] in ("asked", "proposed", "settled", "over") and (p["tell"] or p["state"] in ("asked", "proposed"))), None)
            return self._go(p, self._again) if p and not any(c["from"] == f["id"] and not c["left"] for c in self.talk.came) else None
        for rx, does, alone, whose in ((_PROPOSE, self._propose, True, True), (_WORK, self._work, False, True), (_WHO_IN, self._again, False, None), (_STATE, self._again, False, None), (_OFF, self._offer_off, False, True), (_PULL, self._offer_out, False, False)):
            m = rx.fullmatch(said)
            p = self._meant(m, just, alone) if m else None
            if p and (whose is None or p["mine"] is whose):
                return self._go(p, does)
            if p and rx is _OFF and p["state"] != "left":
                return self._go(p, self._offer_out)  # it is the friend's, so only the user's part in it can be called off
        if (m := _WITHOUT.fullmatch(said)) and (p := self._meant(m, just)) and p["mine"] and (k := self._one(p, m["who"])) and k != "me":
            return self._go(p, lambda p: self._offer_without(p, k))
        named = _FOR_PLAN.search(said)
        if named:  # "for the Aqaba plan", or "for the plan" when it can only be the one there is
            name = re.fullmatch(r"\W*\w+ \w+ (.*?) ?(plan|trip)", named[0], re.I)
            p = self._find(name[1]) if name[1] else (just or next((x for x in reversed(self.plans) if x["mine"] and x["state"] != "over"), None)) if name[2].lower() == "plan" else None
        else:
            p = just
        again = bool(p) and p["state"] in ("proposed", "settled")
        if p and p["mine"] and p["state"] != "over" and self._tweak(p, said, bool(named)):
            self._just = p
            self.runner.moved_on()
            self._show(p["what"], self._mine(p))
            return f"Noted, {self.user}. " + ("They've been sent the plan without that, so say propose it again." if again else "Say propose the plan when it's ready.")
        return None

    def _go(self, p: dict, does) -> str:
        self.runner.moved_on()
        self._just = p
        return does(p)

    def _offer_off(self, p: dict) -> str:
        them = self._them(p)
        if not them:
            self._drop(p)
            return f"{p['what']} is off, {self.user}."

        def go() -> str:
            failed = self._sent(p, [f["id"] for f in them], lambda k: {"do": "off"})
            self._drop(p)
            return f"{p['what']} is off, {self.user}, and I've told {self.talk._whose(them)}." + (f" It couldn't go to {self._names(p, failed)}." if failed else "") + (" It's still on your calendar." if p["booked"] else "")
        return self.talk._question(f"Shall I call off {p['what']}, and tell {self.talk._whose(them)}?", go, f"Calling off the plan {p['what']}.", to=self.talk._whose(them), words=f"{p['what']} is off")

    def _offer_without(self, p: dict, k: str) -> str:
        name = p["people"][k]["name"]

        def go() -> str:
            if k in p["people"]:  # not disconnected meanwhile
                self._sent(p, [k], lambda k: {"do": "off"})
            with self._lock:
                p["people"].pop(k, None)
                p["jobs"].pop(k, None)
                if not p["people"]:
                    self._drop(p)
                    return f"{name} is out, {self.user}. That was everyone, so the plan is gone."
                if p["tell"] == "" and p["people"] and p["state"] in ("asking", "proposed"):
                    p["tell"], p["told"] = "parts" if p["state"] == "asking" else "answers", 0  # the others may all have answered
                self._keep()
            return f"{name} is out of the plan, {self.user}."
        return self.talk._question(f"Shall I leave {name} out, and tell {name}'s Jarvis that it's off for them?", go, f"Leaving {name} out of the plan {p['what']}.", to=f"{name}'s Jarvis", words=f"{p['what']} is off")


def make_friend_plans(talk) -> FriendPlans:
    return FriendPlans(talk, talk.path and talk.path.with_name(".jarvis_friend_plans.json"))
