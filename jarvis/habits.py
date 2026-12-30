"""Noticing what the user does again and again, and offering to do it: "You usually open Obsidian and Spotify around 7 PM.
Shall I do it for you from now on, every day at 7 PM?"

- What counts: the programs and well-known websites that come to the front (whats_open.py tells him), and what the user asks
  Jarvis for. Of a program or site only the name and the time are kept, never an address, a title or a file.
- A yes makes a repeating job (repeats.py) like any other, so it is listed, moved, stopped and undone the same way. Until
  then he does nothing by himself. Such a job waits for the user to be at the computer, leaves out what they have opened
  already, and is dropped for the day when it is too late to be of use (see fits).
- He asks at most once every few days, just after the user has done the thing, and only when nothing else is going on. A no is
  for good. An offer that is ignored, or put off, is made once more after two weeks and then never again.
- All of it stays in workspace/.jarvis_habits.json on this computer, for four weeks. It isn't shared with the user's other
  computer (shared.py) and no model is told or asked. What was said no to is kept as a fingerprint only, so that
  "forget my habits" can forget the rest and still keep the promise.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from . import unreadable
from . import clock as timing
from .actions import apps
from .commands import classify
from .reminders import tidy
from .repeats import _ASKS, _DO, _LEAD, _TAIL, _and, _in, _lower, _said_back, sends
from .schedule import FRIDAY, RECURS, Rule, adjust, clock, in_words

KEEP = timedelta(days=28)
DAY_STARTS = timedelta(hours=4)       # what is done at 1 AM belongs to the evening before
NEAR = 45                             # minutes either side that still count as "around 7"
TOGETHER = 30                         # minutes between things offered as one
USED = timedelta(seconds=20)          # in front for less than this is only passing by
GAP = timedelta(hours=2)              # after this long without it, coming back to a program is opening it again
SETTLE = timedelta(minutes=3)         # after the last thing was opened, before he says anything: more may follow
FRESH = timedelta(minutes=10)         # how long after doing it the offer still makes sense
NEXT_MORNING = timedelta(hours=14)    # or, if it was too late in the night to speak
QUIET = (23, 7)
ANSWERING = timedelta(minutes=2)
ASK_AGAIN = timedelta(days=14)
MOST_OFFERS = 2
DONE_ALREADY = timedelta(hours=1)
TOO_LATE = timedelta(minutes=45)
HIS_DOING = timedelta(seconds=40)     # what comes to the front this soon after a request, Jarvis opened
MOST = 300

# Nothing to open every evening: what other things are done in, or looked something up with, and what is nobody's business.
_NOT_APPS = re.compile(r"(?:google )?chrome|(?:microsoft )?edge|firefox|brave|opera.*|vivaldi|arc|safari|(?:file )?explorer|finder|(?:system )?settings|task manager|"
                       r"activity monitor|control panel|snipping tool|calculator|clock|.*installer|setup|steam|epic games.*|.*launcher|battle ?net|riot client|"
                       r"1password|bitwarden|keepass.*|lastpass|dashlane|.*passwords?|keychain.*|jarvis|python.*|", re.I)
_NOT_SITES = {"google", "google translate", "translate", "maps", "google maps", "wikipedia", "amazon", "x"}
# Requests that make sense at a set time. Anything that writes, sends, deletes or is about "this" isn't here.
_TOOLS = {"open", "open_url", "play_music", "email_unread", "whatsapp_read", "school", "calendar", "arrange_windows", "use_plugin", "use_skill", "pc_health", "ia"}
_LOCALS = {"pipeline", "ia", "windows", "plugin", "skill"}
_AS_ASKED = {"briefing": "give me my briefing", "wrap_up": "wrap up my day"}
_POINTS = re.compile(r"\b(?:that|this|it|them|these|those|him|her|same|again|instead|other|next|more|actually|back|undo|no|not|don't|stop|cancel|\d{1,2}(?::\d\d)? ?(?:am|pm)|at \d+|in \d+ \w+)\b")

_SURE = r"(?:yes|yeah|yep|yup|sure|ok|okay|alright|please|please do|go ahead|do it|do that|go for it|of course|absolutely|definitely|that would be (?:great|nice|good|lovely)|sounds good|good idea|why not|i'd like that|thanks|thank you|sir|jarvis)"
_YES = re.compile(rf"(?!(?:(?:thanks|thank you|sir|jarvis) ?)+$){_SURE}(?: (?:{_SURE}|for me|from now on|then|every day))*")
_YES_BUT = re.compile(rf"(?:{_SURE} )*(?:but |and )*(?:(?:only|just) (?P<only>.+?)|(?:do it |do that |make it |make that |have it )?(?:at |for |on |to )?(?P<when>.+?))(?: instead| please)?")
_NOT_YET = re.compile(r"(?:no |maybe |perhaps )?(?:not (?:now|yet|today|right now)|later|maybe|another time|some other time|ask (?:me )?(?:again )?(?:later|another time|next week)|i'll think about it|let me think about it)(?: .{0,20})?")
_NO = re.compile(r"(?:no|nope|nah|don't|do not|no need|never|leave it|i'd rather (?:not|you didn't)|i'll do it myself|don't bother|never ?mind|forget it|please don't)(?: .{0,30})?")

_HABITS = r"(?:(?:any |all |of |my |the |new )*(?:habits?|habit spotting))"
_LIST = re.compile(rf"(?:what|which) habits (?:(?:have|did|do|are) )?(?:(?:you|i) )?(?:have )?(?:noticed?|spotted|spot|seen|see|picked up|found|got|have|know(?: about)?)?(?: (?:about me|in me|so far|yet|of mine))*|"
                   rf"(?:what (?:are|do you know about|have you noticed about)|show me|tell me(?: about)?|list) {_HABITS}|(?:have you (?:noticed|spotted|seen)|do i have|did you notice) {_HABITS}(?: (?:yet|so far|lately))?")
_NOTICING = r"(?:notic(?:e|ing)|spot(?:ting)?|watch(?:ing)?(?: for)?|look(?:ing)? for|learn(?:ing)?|track(?:ing)?|pick(?:ing)? up|suggest(?:ing)?|offer(?:ing)?|ask(?:ing)?(?: me)? about)"
_OFF = re.compile(rf"(?:stop|quit|don't|do not|no more) (?:keep )?{_NOTICING} {_HABITS}(?: any ?more)?|(?:turn|switch) off {_HABITS}|(?:turn|switch) {_HABITS} off")
_ON = re.compile(rf"(?:start|resume|go back to|you can)(?: start)? {_NOTICING} {_HABITS}(?: again)?|(?:turn|switch) (?:back )?on {_HABITS}|(?:turn|switch) {_HABITS} (?:back )?on")
_FORGET = re.compile(rf"(?:forget|delete|erase|clear|wipe) (?:(?:everything|what|all) (?:you(?:'ve| have)? )?(?:noticed|know|learned|spotted|kept) about )?{_HABITS}(?: you(?:'ve| have)? (?:noticed|spotted|kept|picked up))?")


@dataclass
class Pattern:
    minute: int              # of the day, counted from 4 AM
    days: list[int]          # 0 is Monday
    hits: int

    def rule(self) -> Rule:
        at = self.minute + int(DAY_STARTS.total_seconds()) // 60
        later = at // (24 * 60)
        return Rule(at=[f"{at // 60 % 24:02d}:{at % 60:02d}"], days=sorted((d + later) % 7 for d in self.days))


@dataclass
class Offer:
    keys: list[str]
    names: list[str]         # what "open" is said of, or [] when it is something he was asked
    what: str                # the job: "open Obsidian and Spotify"
    rule: Rule
    at: datetime = field(default_factory=datetime.now)
    asked: bool = False      # the user wanted to hear about it, so saying nothing to it isn't putting it off


def _day(at: datetime):
    return (at - DAY_STARTS).date()


def _minute(at: datetime) -> int:
    at -= DAY_STARTS
    return at.hour * 60 + at.minute


def pattern(times: list[datetime], on: dict[str, list[int]], now: datetime, weekend: int = FRIDAY) -> Pattern | None:
    """The regular time and days in `times`, or None. on: the hours the user was at the computer, by date: a day on which
    they weren't there around then says nothing either way."""
    today, by_day = _day(now), {}
    for t in times:
        if timing.elapsed(now, t) < KEEP:
            by_day.setdefault(_day(t), []).append(_minute(t))
    if len(by_day) < 3 or sum(map(len, by_day.values())) > 2 * len(by_day):  # used all day long
        return None
    ends = {weekend, (weekend + 1) % 7}
    present = {d: {(int(h) - 4) % 24 for h in hours} for d, hours in on.items()}
    best = None
    for c in sorted({m for ms in by_day.values() for m in ms}):
        hit = {d: min((m for m in ms if abs(m - c) <= NEAR), key=lambda m: abs(m - c)) for d, ms in by_day.items() if any(abs(m - c) <= NEAR for m in ms)}

        def there(d) -> bool:
            return d in hit or d != today and bool(present.get(d.isoformat(), set()) & set(range(max(0, c - NEAR) // 60, min(24 * 60 - 1, c + NEAR) // 60 + 1)))

        def often(weekdays, back: int, least: int, rate: float, of_all: float = 0.0) -> list | None:
            days = [d for d in (today - timedelta(days=i) for i in range(back)) if d.weekday() in weekdays]
            done = [d for d in days if d in hit]
            chances = [d for d in days if there(d)]
            since = [d for d in days if d >= min(done) and (d != today or d in hit)] if done else []
            if len(done) < least or len(done) < rate * len(chances) or len(done) < of_all * len(since) or not any(d in hit for d in chances[:2]):
                return None
            return done
        week = set(range(7))
        done, days = often(week - ends, 14, 4, 0.7, 0.5), week - ends
        if done and (max(done) - min(done)).days < 5:
            done = None  # one busy week isn't a habit yet
        rest = often(ends, 28, 3, 0.6, 0.5)
        if done and rest:
            done, days = done + rest, week
        elif rest and not done and len({d.weekday() for d in rest}) == 2:
            done, days = rest, ends
        elif not done:
            single = {w: found for w in range(7) if (found := often({w}, 28, 3, 0.75))}
            done, days = [d for found in single.values() for d in found], set(single)
        if done and (best is None or len(done) > best.hits):
            middle = sorted(hit[d] for d in done)[len(done) // 2]
            best = Pattern(middle // 15 * 15, sorted(days), len(done))
    return best


class Habits:
    def __init__(self, repeats, path: Path | None = None, user: str = "sir", now=timing.now, weekend=lambda: FRIDAY,
                 offer_days: float = 3, resolve=lambda name: None, logs: Path | None = None):
        """resolve: WindowsPC.resolve, as only what he can open by name is worth noticing. logs: the debug log's folder, read
        once for what has been asked in the last two weeks."""
        self.repeats, self.path, self.user, self.now, self.weekend, self.resolve, self.logs = repeats, path, user, now, weekend, resolve, logs
        self.offer_every = timedelta(days=offer_days)
        self.things: dict[str, dict] = {}     # key: {"kind": app, site or ask; "name"; "at": [ISO times]}
        self.on: dict[str, list[int]] = {}    # date (from 4 AM): the hours the user was at the computer
        self.settled: dict[str, dict] = {}    # fingerprint of a key: {"said": yes, no or later; "at"; "n"}
        self.made: dict[str, dict] = {}       # repeating jobs that came of this: {id: {"what", "keys", "names"}}
        self.last_offer: datetime | None = None
        self.noticing = True
        self.card: dict | None = None
        # What main fills in, once there is a voice:
        self.say = lambda text: False         # says it out loud; whether he did
        self.free = lambda: False             # nothing else is going on
        self.here = lambda: True              # the user is at the computer
        self._open: tuple[Offer, datetime] | None = None   # the question he has asked
        self._ripe: Offer | None = None                    # and one he will, at the first good moment
        self._front: tuple[str, datetime] | None = None    # what is in front, and since when
        self._names: dict[str, tuple[str, str]] = {}       # (name, kind) of each thing that has been
        self._seen: dict[str, datetime] = {}               # when each thing was last in use
        self._new: datetime | None = None                  # when something was last added
        self._his = None                                   # until when what opens is Jarvis's doing
        self._attached = None
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self.first = not self._load()

    # ---------- what is kept ----------
    def _load(self) -> bool:
        try:
            if not self.path or not self.path.exists():
                return False
            d = json.loads(self.path.read_text(encoding="utf-8"))
            self.things = {str(k): {"kind": str(v["kind"]), "name": str(v["name"]), "at": [datetime.fromisoformat(a).isoformat() for a in v["at"]]} for k, v in d["things"].items()}
            self.on = {str(k): [int(h) for h in v] for k, v in d.get("on", {}).items()}
            self.settled, self.made = dict(d.get("settled", {})), dict(d.get("made", {}))
            self.last_offer = datetime.fromisoformat(d["last_offer"]) if d.get("last_offer") else None
            if type(d.get("noticing", True)) is not bool:
                raise ValueError
            self.noticing = d.get("noticing", True)
            return True
        except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError, OverflowError):
            unreadable.keep(self.path, ending=".unreadable")
            self.things, self.on, self.settled, self.made = {}, {}, {}, {}
            self.noticing = False
            self._save()
            return True

    def _save(self):
        if not self.path:
            return
        old = (self.now() - KEEP).isoformat()
        for k, v in list(self.things.items()):
            v["at"] = [a for a in v["at"] if a > old]
            if not v["at"]:
                del self.things[k]
        for k in sorted(self.things, key=lambda k: self.things[k]["at"][-1])[:-MOST]:
            del self.things[k]
        self.on = {d: h for d, h in self.on.items() if d > old[:10]}
        d = {"things": self.things, "on": self.on, "settled": self.settled, "made": self.made, "noticing": self.noticing,
             "last_offer": self.last_offer.isoformat() if self.last_offer else None}
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            new = self.path.with_suffix(".tmp")
            new.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
            new.replace(self.path)
        except OSError as e:
            print(f"(habits couldn't be saved: {e})")

    def from_logs(self):
        """The first time: what was asked for in the last two weeks is in the debug log already."""
        self.first = False
        if not self.logs or not self.noticing:
            return
        try:
            for path in sorted(self.logs.glob("jarvis-*.jsonl")):
                with path.open(encoding="utf-8", errors="replace") as lines:
                    for line in lines:
                        try:
                            entry = json.loads(line)
                            at = datetime.fromisoformat(entry["ts"])
                        except (ValueError, TypeError, KeyError):
                            continue
                        if entry.get("event") == "exchange":
                            with self._lock:
                                self._take(entry, at)
        except OSError as e:
            print(f"(habits: the logs couldn't be read: {e})")
        with self._lock:
            self._new = None
            self._save()

    # ---------- noticing ----------
    def _present(self, at: datetime) -> bool:
        hours = self.on.setdefault(_day(at).isoformat(), [])
        if at.hour in hours:
            return False
        hours.append(at.hour)
        return True

    def _use(self, key: str, at: datetime, name: str = "", kind: str = ""):
        """`key` is in use. A new time is noted if it hadn't been for a while."""
        last = self._seen.get(key)
        self._seen[key] = timing.fixed(at)
        if last and timing.elapsed(at, last) < GAP:
            return
        thing = self.things.setdefault(key, {"kind": kind, "name": name, "at": []})
        thing["name"] = name or thing["name"]
        if thing["at"] and timing.elapsed(at, datetime.fromisoformat(thing["at"][-1])) < GAP:  # before he was restarted
            return
        thing["at"].append(timing.fixed(at).isoformat(timespec="seconds"))
        self._present(at)
        self._new = timing.fixed(at)

    def _named(self, name: str) -> tuple[str, str, str] | None:
        """(key, name, kind) of a program or site by a name that opens it, or None if it isn't worth noticing."""
        found = self.resolve(name) if name else None
        if not found:
            return None
        kind, shown, target = found
        if kind in ("app", "builtin"):
            return None if _NOT_APPS.fullmatch(shown) else (f"app:{shown.lower()}", shown, "app")
        return self._site(re.sub(r"^https?://", "", target).split("/")[0]) if kind == "website" else None

    @staticmethod
    def _site(host: str) -> tuple[str, str, str] | None:
        """Only the well-known ones he can open by name. Any other site goes unnoticed."""
        host = host.lower().removeprefix("www.")
        name = next((n for n, url in apps.WEBSITES.items() if url.split("/")[2].removeprefix("www.") == host), None)
        if not host or not name or name in _NOT_SITES:
            return None
        shown = apps._SPELT.get(name, name.title())
        return f"site:{name}", shown, "site"

    def came_to_front(self, thing, when=None):
        """Something else is in front now (whats_open.py), on its thread."""
        with self._lock:
            now = self.now()
            self._leave(now)
            if not self.noticing:
                return
            kind, app, site = (str(getattr(thing, k, "") or "") for k in ("kind", "app", "site"))
            known = self._site(site) if kind == "page" else None if self._game(thing) else self._named(app)
            if not known:
                return
            key, name, sort = known
            if self._his and now.timestamp() < self._his.timestamp():
                self._seen[key] = timing.fixed(now)
            self._names[key] = (name, sort)
            self._front = (key, timing.fixed(now))

    @staticmethod
    def _game(thing) -> bool:
        from .games import game_name

        return bool(getattr(thing, "kind", "") == "app" and game_name(str(getattr(thing, "key", "") or "")))

    def _leave(self, now: datetime):
        if self._front and timing.elapsed(now, self._front[1]) >= USED:
            self._in_front(now)
        self._front = None

    def _in_front(self, now: datetime):
        key, since = self._front
        last = self._seen.get(key)
        self._use(key, since if not last or timing.elapsed(since, last) >= GAP else now, *self._names[key])
        self._seen[key] = timing.fixed(now)

    def after(self, entry: dict):
        """Take in a finished exchange (its debug-log entry)."""
        with self._lock:
            now = self.now()
            if entry.get("steps") or entry.get("source") == "schedule":
                self._his = timing.fixed(now, HIS_DOING)
            if self.noticing and entry.get("source") != "schedule" and self._take(entry, now):
                self._save()

    def _take(self, entry: dict, at: datetime) -> bool:
        if entry.get("source") not in ("voice", "typed") or entry.get("error"):
            return False
        self._present(at)
        found = self._asked(entry)
        for key, name, kind in found:
            self._use(key, at, name, kind)
        return bool(found)

    def _asked(self, entry: dict) -> list[tuple[str, str, str]]:
        """What was asked for, as [(key, name, kind)], if it could be done at a set time."""
        steps, local, text = [s for s in entry.get("steps") or [] if isinstance(s, dict) and s.get("tool")], entry.get("local"), str(entry.get("text", ""))
        if any(s.get("error") or s.get("result") == "ask" for s in steps):
            return []
        if local in _AS_ASKED:
            return [(f"ask:{local}", _AS_ASKED[local], "ask")]
        tools = [s["tool"] for s in steps]
        if tools and all(t == "open" for t in tools):
            found = [self._named(str(s.get("target", ""))) for s in steps]
            if any(found):
                return [f for f in found if f]
        t = _TAIL.sub("", _LEAD.sub("", tidy(text)))
        weather = local == "instant_answer" and re.search(r"\b(?:weather|forecast|rain)\b", t)
        if not (tools and set(tools) <= _TOOLS or local in _LOCALS or weather) or len(t.split()) > 14 or _POINTS.search(t) or RECURS.search(t):
            return []
        if local != "pipeline" and not re.match(rf"{_DO}\b|{_ASKS}\b", t) or classify(t) or sends(t):
            return []
        same = " ".join(f"{s['tool']} {str(s.get('target', '')).lower()}" for s in steps) if tools and not set(tools) & {"use_plugin", "use_skill"} else t
        return [(f"ask:{same}", _in(text, t).strip(" .!"), "ask")]

    # ---------- what is a habit ----------
    @staticmethod
    def _print(key: str) -> str:
        return hashlib.sha256(key.encode()).hexdigest()[:16]

    def _may_offer(self, key: str) -> bool:
        s = self.settled.get(self._print(key))
        if s:
            if s["said"] != "later" or s.get("n", 1) >= MOST_OFFERS or timing.elapsed(self.now(), datetime.fromisoformat(s["at"])) < ASK_AGAIN:
                return False
        name = self.things[key]["name"].lower()
        return not any(j.kind == "do" and re.search(rf"\b{re.escape(name)}(?!\w)", j.what.lower()) for j in self.repeats.items)

    def _patterns(self) -> dict[str, Pattern]:
        now, weekend = self.now(), self.weekend()
        found = {k: pattern([datetime.fromisoformat(a) for a in v["at"]], self.on, now, weekend) for k, v in self.things.items() if len(v["at"]) >= 3}
        return {k: p for k, p in found.items() if p}

    def _groups(self, patterns: dict[str, Pattern]) -> list[Offer]:
        """What could be offered, most regular first. Things opened around the same time go together."""
        left, out = sorted(patterns, key=lambda k: (-patterns[k].hits, patterns[k].minute, k)), []
        while left:
            key = left.pop(0)
            p, keys = patterns[key], [key]
            if self.things[key]["kind"] != "ask":
                near = [k for k in left if self.things[k]["kind"] != "ask" and patterns[k].days == p.days and abs(patterns[k].minute - p.minute) <= TOGETHER]
                keys += near[:3]
                left = [k for k in left if k not in near]
                keys.sort(key=lambda k: patterns[k].minute)
                p = Pattern(min(patterns[k].minute for k in keys), p.days, p.hits)
            names = [self.things[k]["name"] for k in keys]
            opens = self.things[key]["kind"] != "ask"
            out.append(Offer(keys, names if opens else [], f"open {_and(names)}" if opens else names[0], p.rule(), self.now()))
        return out

    def _to_offer(self) -> Offer | None:
        """Something the user has just done, as they usually do about now, and may be asked about."""
        now = self.now()
        if self.last_offer and timing.elapsed(now, self.last_offer) < self.offer_every:
            return None
        just = {k for k, v in self.things.items() if timing.elapsed(now, datetime.fromisoformat(v["at"][-1])) < FRESH and self._may_offer(k)}
        if not just:
            return None
        about_now = lambda p: abs(p.minute - _minute(now)) <= NEAR + 30 and _day(now).weekday() in p.days
        patterns = {k: p for k, p in self._patterns().items() if self._may_offer(k) and about_now(p)}
        return next((o for o in self._groups(patterns) if just & set(o.keys)), None)

    # ---------- offering ----------
    def step(self):
        """Every so often: what is in front, and whether to ask."""
        with self._lock:
            now = self.now()
            if self._open and timing.elapsed(now, self._open[1]) > ANSWERING:
                self._settle("later")
            if not self.noticing:
                return
            here = self.here()
            if here:
                changed = self._present(now)
                if self._front and timing.elapsed(now, self._front[1]) >= USED:
                    before = self._new
                    self._in_front(now)
                    changed = changed or self._new != before
                if changed:
                    self._save()
            if self._new and timing.elapsed(now, self._new) >= SETTLE:
                self._new = None
                self._ripe = self._to_offer() or self._ripe
            offer = self._ripe
            if not offer:
                return
            quiet = lambda at: at.hour >= QUIET[0] or at.hour < QUIET[1]
            if timing.elapsed(now, offer.at) > (NEXT_MORNING if quiet(offer.at) else FRESH):
                self._ripe = None
                return
            if quiet(now) or not here or self._open:
                return
        if not self.free():  # it looks at the rest of him, so not while holding the lock
            return
        with self._lock:
            if self._ripe is not offer or not all(k in self.things and self._may_offer(k) for k in offer.keys):
                self._ripe = None
                return
            self._ripe, self.last_offer = None, timing.fixed(now)
            self._open = (offer, timing.fixed(now))
            self._save()
        aloud = self.say(self._question(offer))
        with self._lock:
            if self._open and self._open[0] is offer:
                self._open = (offer, timing.fixed(self.now())) if aloud is not False else None  # from when he has finished saying it

    def _question(self, o: Offer) -> str:
        around = clock(o.rule.at[0])
        if o.names:
            return f"I've noticed that you usually open {_and(o.names)} around {around}, {self.user}. Shall I do it for you from now on, {in_words(o.rule)}?"
        if re.match(rf"{_DO}\b", o.what, re.I):
            return f"I've noticed that you usually ask me to {_lower(_said_back(o.what))} around {around}, {self.user}. Shall I do it by myself from now on, {in_words(o.rule)}?"
        return f"I've noticed that you usually ask me “{o.what}” around {around}, {self.user}. Shall I tell you by myself from now on, {in_words(o.rule)}?"

    def _settle(self, said: str):
        offer, self._open = self._open[0], None
        if offer.asked and said == "later":
            return
        for k in offer.keys:
            p = self._print(k)
            self.settled[p] = {"said": said, "at": timing.fixed(self.now()).isoformat(timespec="seconds"), "n": self.settled.get(p, {}).get("n", 0) + 1}
        self._save()

    def waiting(self) -> bool:
        return bool(self._open and timing.elapsed(self.now(), self._open[1]) < ANSWERING)

    def answers(self, text: str) -> bool:
        """Whether `text`, with nobody having called him, answers what he just asked."""
        t = tidy(text)
        return self.waiting() and bool(_YES.fullmatch(t) or _NO.fullmatch(t) or _NOT_YET.fullmatch(t) or self._but(t))

    def refuses(self, text: str) -> bool:
        """ "No thanks" to his question is about that, and doesn't end the conversation."""
        return self.waiting() and bool(_NO.fullmatch(tidy(text)))

    def decline(self) -> str | None:
        """ "Stop" while he asks: not now, which isn't a no."""
        if not self.waiting():
            return None
        self._settle("later")
        return f"Very well, {self.user}. I'll leave it."

    def _but(self, t: str) -> Offer | None:
        """The offer with what "yes, but at 8" or "only Spotify" changes."""
        o, m = self._open[0], _YES_BUT.fullmatch(t)
        if not m:
            return None
        if m["only"]:
            keep = [(k, n) for k, n in zip(o.keys, o.names) if re.search(rf"\b{re.escape(n.lower())}\b", m["only"])]
            return Offer([k for k, _ in keep], [n for _, n in keep], f"open {_and([n for _, n in keep])}", o.rule, o.at) if keep else None
        rule = adjust(o.rule, m["when"], self.now(), self.weekend())
        return Offer(o.keys, o.names, o.what, rule, o.at) if rule else None

    def _answer(self, t: str) -> str | None:
        if not self.waiting():
            return None
        if _NOT_YET.fullmatch(t):
            self._settle("later")
            return f"Very well, {self.user}. Another time."
        if _NO.fullmatch(t):
            self._settle("no")
            return f"Very well, {self.user}. I won't ask about that again."
        o = self._open[0] if _YES.fullmatch(t) else self._but(t)
        if not o:
            self._settle("later")  # they are on to something else
            return None
        said, id = self.repeats.take_on(o.rule, o.what)
        self._settle("yes")
        if id:
            jobs = {j.id for j in self.repeats.items}
            self.made = {**{k: v for k, v in self.made.items() if k in jobs}, id: {"what": o.what, "keys": o.keys, "names": o.names}}
            self._save()
            if o.names:
                said += " What you've opened already by then, I'll leave."
        return said

    # ---------- the jobs that come of it ----------
    def fits(self, job) -> str | None:
        """What a repeating job should do now that it is due: all of it, what the user hasn't done already, "" for nothing
        today, or None to wait until they are at the computer. Jobs the user set themselves are left as they are."""
        made = self.made.get(job.id)
        if not made or made["what"] != job.what:
            return job.what
        with self._lock:
            now = self.now()
            if job.at and timing.elapsed(now, job.at) > TOO_LATE:
                return ""
            if self._front and timing.elapsed(now, self._front[1]) >= USED and self.here():
                self._in_front(now)
            left = [i for i, k in enumerate(made["keys"]) if k not in self._seen or timing.elapsed(now, self._seen[k]) > DONE_ALREADY]
            if not left:
                return ""
            if not self.here():
                return None
            return f"open {_and([made['names'][i] for i in left])}" if made["names"] else job.what

    def opens(self, text: str) -> list[str]:
        """The programs and sites in the job `text`, which need no model to be opened. [] if it is something else."""
        if not text.startswith("open "):
            return []
        for made in self.made.values():
            some = [n for n in made["names"] if re.search(rf"(?:^|, | and |open ){re.escape(n)}(?=$|, | and )", text)]
            if some and text == f"open {_and(some)}":
                return some
        return []

    # ---------- by voice ----------
    def handle(self, text: str) -> str | None:
        """What to say if `text` answers his offer or is about habits, else None."""
        self.card = None
        with self._lock:
            t = tidy(text)
            said = self._answer(t)
            if said:
                return said
            t = _TAIL.sub("", _LEAD.sub("", t))
            if _LIST.fullmatch(t):
                return self._list()
            if _FORGET.fullmatch(t):
                self.forget()
                return f"Forgotten, {self.user}. I'll start afresh." if self.noticing else f"Forgotten, {self.user}."
            if _OFF.fullmatch(t):
                self.noticing, self._ripe, self._front = False, None, None
                self._save()
                return f"I've stopped noticing your habits, {self.user}. Say “forget my habits” if I should drop what I have, too."
            if _ON.fullmatch(t):
                self.noticing = True
                self._save()
                return f"I'll look out for your habits again, {self.user}, and only ever offer."
            return None

    def forget(self):
        """Everything but what was said no to, of which there is only a fingerprint, and the jobs that are set."""
        with self._lock:
            self.things, self.on, self._seen, self._front, self._ripe, self._new, self._open = {}, {}, {}, None, None, None, None
            self._save()

    def _list(self) -> str:
        found = self._groups(self._patterns())
        if not self.noticing and not found:
            return f"I'm not noticing any, {self.user}, as you asked. Say “start noticing my habits” if you'd like me to."
        if not found:
            return f"None yet, {self.user}. It takes me a week or two to be sure of one."
        each = [f"{_lower(_said_back(o.what)) if o.names else f'you ask me “{o.what}”'}, {in_words(o.rule)}" for o in found]
        each = [f"you {e}" if o.names else e for e, o in zip(each, found)]
        if len(found) > 1:
            self.card = {"title": "Habits I've noticed", "text": "\n".join(f"- {e[0].upper()}{e[1:]}" for e in each)}
        said = f"{'One' if len(found) == 1 else len(found)}, {self.user}: {'; '.join(each[:3])}{f'; and {len(found) - 3} more' if len(found) > 3 else ''}."
        new = next((o for o in found if all(self._may_offer(k) for k in o.keys)), None)
        if new:
            new.asked = True
            self._open = (new, timing.fixed(self.now()))
            said += f" Shall I {_lower(_said_back(new.what))} for you from now on?" if new.names or len(found) > 1 else " Shall I do it by myself from now on?"
        return said

    # ---------- all the time ----------
    def run(self, watcher=lambda: None, every: float = 20):
        """For ever, on a thread of its own. watcher: gives the WhatsOpen that says what is in front, once there is one."""
        while not self._stop.wait(every):
            try:
                if self.first:
                    self.from_logs()
                w = watcher()
                if w is not None and w is not self._attached:
                    w.listeners.append(self.came_to_front)
                    self._attached = w
                self.step()
            except Exception as e:
                print(f"[habits] {e.__class__.__name__}: {e}")

    def close(self):
        self._stop.set()


def make_habits(cfg, repeats, resolve, keep: bool = True, weekend=lambda: FRIDAY) -> Habits | None:
    """From config.yaml's `habits:` section; on when it's missing. None when switched off, or with no repeating jobs to make."""
    c = cfg.raw.get("habits") or {}
    if not repeats or not c.get("enabled", True):
        return None
    log = cfg.raw.get("debug_log") or {}
    where = dict(path=cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_habits.json", logs=cfg.path(str(log.get("folder", "./logs")))) if keep else {}
    habits = Habits(repeats, **where, user=cfg.raw.get("user_name", "sir"), weekend=weekend, offer_days=float(c.get("offer_days", 3)), resolve=resolve)
    repeats.fits = habits.fits
    return habits
