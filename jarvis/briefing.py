"""The day in under a minute: "good morning" or "brief me" gets the weather, the calendar, school,
email worth reading and reminders, with no model call.

Everything is looked up at the same time. What is ready is said while the slower parts (Outlook
starting, Toddle) are still coming, and a part that fails or takes too long is named rather than
left out quietly, so silence about school never sounds like "nothing is due".

When a briefing is likely (the morning until one is given, and the evening), what it needs is looked up
ahead in the background: see prepare(). Only what was read is kept, never the wording, so the greeting, what
is already over and what is overdue are right for the moment it is given. A look-up is still made then:
what was prepared stands in only if that is slow and it is recent, or if it fails, and then he says how old it is.
WhatsApp is never looked at ahead, only for a briefing that was asked for, and nothing of it is kept.

"Wrap up my day" is its shorter partner for the night: tomorrow's lessons and events, what is due then, the next step
on one IA and any alarm. It never closes Jarvis: "good night" does that, as fast as ever (see commands.py).
"""
from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from .actions.runner import plain
from .chats import brief
from .mac import IS_MAC
from .personality import _weather_line, normalize, part_of_day

PARTS = ("weather", "calendar", "school", "email", "whatsapp", "reminders")
WAIT_SECONDS = 25.0   # for the slowest part
PATIENCE = 1.5        # with nothing new for this long, what is ready is said
EVENING = 18          # from this hour "my briefing" is about tomorrow
GRACE = 0.5           # how long a fresh look-up gets when something recent is ready
RECENT = {"weather": 30, "calendar": 10, "email": 10, "lessons": 20, "due": 20, "tests": 20}  # minutes
OLDEST = timedelta(hours=6)  # beyond this, what was read isn't worth saying even with its time
READ_AGAIN = {"weather": 10, "outlook": 5, "school": 15}  # minutes between looks while a briefing is likely
AFTER_FAILING = timedelta(minutes=15)
START_OUTLOOK_EVERY = timedelta(hours=2)  # at most, if it's closed
NO_EMAIL = "No new email."
WRAP_UP = "wrap up"   # the "day" that asks for the night's version
NIGHT, SMALL_HOURS = 19, 5  # "I'm going to bed" gets one between these; before 5 AM "tomorrow" is the day already begun
ONE_NIGHT = timedelta(hours=8)
MOST_SPOKEN = 3       # of anything; the rest is on the card

_SORT = r"(?:quick |short |brief |full |daily |morning |evening |day's |today's |tomorrow's )*"
_FOR = r"(?: (?:for|of|on|about))?(?: (?:the|my))?(?: (?:day|morning|today|tomorrow|day tomorrow))?"
_ASKED = re.compile(
    rf"(?:(?:give|read|tell|show|get)(?: me)?|(?:let's|can i|could i|may i) (?:have|hear|get)|i want|i'd like|i'll have|what's|what is|"
    rf"do|start|run|play|pull up|open|time for)? ?(?:the |my |a |your )?{_SORT}(?:briefing|rundown|run down){_FOR}|"
    rf"brief me{_FOR}|"
    r"(?:run|walk|talk|take) me through (?:(?:my|the) (?:day|morning)(?: today| tomorrow)?|today|tomorrow)|"
    r"(?:what|how)(?:'s| is| does)? (?:(?:my|the) day|today|tomorrow|my day tomorrow) (?:look|looking|shaping up)(?: like)?(?: today| tomorrow)?|"
    r"what's my day like(?: today| tomorrow)?|"
    r"what do i need to know(?: (?:for |about )?(?:today|tomorrow))?|"
    r"(?:catch me up|(?:get|bring) me up to speed)(?: on (?:my day|today|tomorrow))?")
_MORNING = re.compile(r"(?:good )?morning(?: sir| there)?")
_WRAP = r"(?:w?rap(?:ping)?[ -]?up|round[ -]?up)"
_NIGHT = r"(?:(?:the|my|this) (?:day|night|evening)|(?:for )?(?:today|tonight|the (?:day|night|evening)))"
_BED = r"(?:(?:i )?(?:go|head|get)(?: off)? to (?:bed|sleep)|(?:i )?(?:sleep|turn in)|bed|bedtime)"
_WRAPS_UP = re.compile(
    rf"(?:(?:let's|let us|can we|help me|time to|i want to|i'd like to) )?(?:w?rap (?:up {_NIGHT}|(?:the|my|this) (?:day|evening|night) up)|w?rap (?:things|everything) up {_NIGHT})|"
    rf"(?:(?:give|read|tell|show)(?: me)? |(?:let's|can i|could i) (?:have|hear|get) |i want |i'd like |i'll have |do |start |run |time for )?"
    rf"(?:(?:the|my|a|your|tonight's|today's) )?(?:(?:quick|short|daily|nightly|evening|night|bedtime|day's|end of (?:the )?day) )*"
    rf"(?:{_WRAP}|(?<=nightly )(?:briefing|summary)|(?<=bedtime )(?:briefing|summary)|(?<=of day )(?:briefing|summary|report)|(?<=of the day )(?:briefing|summary|report))(?: {_NIGHT})?|"
    rf"(?:is there |have you got |do you have )?anything (?:else )?(?:i (?:should|need to|must) (?:know|do) |for me )?before {_BED}|"
    rf"what (?:do i need to|should i|must i) (?:know|do) before {_BED}|"
    r"(?:am i|are we) (?:all )?(?:ready|set|good|sorted) for tomorrow(?: morning)?")
_TOO_LITTLE = {"wrap up", "rap up", "wrapping up", "round up"}  # could be about anything
_AND_NIGHT = re.compile(r"(?: (?:and|then))* (?:good ?night|before i (?:go to )?(?:bed|sleep))$")
_OFF_TO_BED = re.compile(r"(?:(?:right|well|okay|ok|so) )?(?:i'm |i am |i think i'm |i think i'll |i'll )?(?:(?:about to |gonna |going to )?(?:go|going|heading|head|off|getting ready)(?: off)? (?:to|for) bed|"
                         r"gonna (?:go to )?(?:bed|sleep)|(?:about to |going to |gonna )(?:go to )?sleep|turning in)(?: now| soon)?(?: for the night)?|(?:it's )?(?:bedtime|time for bed)")
_BULK = re.compile(r"no-?reply|do-?not-?reply|notif|newsletter|mailer|marketing|promo|digest|(?:^|[^a-z])(?:info|news|updates?|offers?|"
                   r"hello|team|support|billing|automated?)@", re.I)


def asked_for(text: str) -> str | None:
    """"today", "tomorrow" or "" (whichever fits the hour) if `text` asks for a briefing, WRAP_UP for the night's,
    "morning" if it only says good morning and "bed" if it only says they are off to bed, else None."""
    t = normalize(plain(text))
    if _OFF_TO_BED.fullmatch(t):
        return "bed"
    if t not in _TOO_LITTLE and (_WRAPS_UP.fullmatch(t) or _WRAPS_UP.fullmatch(_AND_NIGHT.sub("", t))):
        return WRAP_UP
    if _MORNING.fullmatch(t):
        return "morning"
    t = re.sub(r"^good morning (jarvis )?", "", t)
    if not t or not _ASKED.fullmatch(t):
        return None
    return "tomorrow" if "tomorrow" in t else "today" if "today" in t else ""


@dataclass
class Section:
    said: str = ""                                  # one or two spoken sentences
    lines: list[str] = field(default_factory=list)  # and for the display
    title: str = ""


def _clock(at) -> str:
    return at.strftime("%I:%M %p").lstrip("0").replace(":00 ", " ")


def _join(items: list[str], last: str = "and") -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} {last} {items[-1]}" if items else ""


def _some(items: list[str]) -> str:
    """The first few, and how many more there are."""
    if len(items) <= MOST_SPOKEN + 1:
        return _join(items)
    return f"{', '.join(items[:MOST_SPOKEN])} and {len(items) - MOST_SPOKEN} more"


def _n(count: int, word: str) -> str:
    return f"{'one' if count == 1 else count} {word}{'' if count == 1 else 's'}"


def _short(text: str, limit: int = 70) -> str:
    text = re.sub(r"\s+", " ", re.sub(r"^\s*((re|fwd?|aw)\s*:\s*)+", "", text or "", flags=re.I)).strip()
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "..."


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]


class Briefing:
    def __init__(self, user: str = "sir", include=PARTS, good_morning: bool = True, weather=None, outlook=None,
                 reminders=None, names=lambda: (), school=None, path: Path | None = None, now=datetime.now,
                 wait: float = WAIT_SECONDS, patience: float = PATIENCE):
        """school: a module like toddle.py (due_items, lessons, tests), already tied to the config.
        names: the people in the user's notes, whose emails matter most. path: remembers the last
        day briefed, so only the first "good morning" of a day gets one."""
        self.user, self.include, self.good_morning = user, [p for p in PARTS if p in include], good_morning
        self.weather, self.outlook, self.reminders = weather, outlook, reminders
        self.names, self.school, self.path, self.now = names, school, path, now
        self.wait, self.patience = wait, patience
        self.trips = None     # a Trips (trips.py), set by Brain
        self.orders = None    # an Orders (orders.py), likewise
        self.trackers = None  # a Trackers (trackers.py), likewise
        self.ias = None       # an IAs (ia.py), set by Brain
        self.whatsapp = None  # returns the chats with new messages (WhatsApp.unread), set by Brain
        self.say = None       # say(text): speak part of it early; False if the user cut in. Set in main.py
        self.on_start = lambda: None  # told when one begins
        self.problems: dict[str, str] = {}  # part -> what went wrong last time, for the debug log
        self._kept: dict[str, tuple] = {}   # part -> (what was read, when)
        self._next: dict[str, datetime] = {}  # when to look again, see prepare()
        self._next_start = datetime.min
        self.at: datetime | None = None  # when the last one was given
        self._briefed = ""
        self._wrapped = datetime.min  # when the last wrap-up was given

    def wanted(self, text: str) -> str | None:
        """The day to brief on if `text` calls for a briefing now, else None."""
        day, now = asked_for(text), self.now()
        if day == "bed":  # the night's "good morning": one a night, and not for a nap
            late = now.hour >= NIGHT or now.hour < SMALL_HOURS
            return WRAP_UP if self.good_morning and late and now - self._wrapped > ONE_NIGHT else None
        if day != "morning":
            return day
        fresh = self.good_morning and 4 <= now.hour < 15 and self._last() != now.date().isoformat()
        return "today" if fresh else None

    def _last(self) -> str:
        if self.path and not self._briefed:
            try:
                self._briefed = self.path.read_text(encoding="utf-8").strip()
            except OSError:
                pass
        return self._briefed

    def _done(self, now: datetime):
        self.at, self._briefed = now, now.date().isoformat()
        if self.path:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.path.write_text(self._briefed, encoding="utf-8")
            except OSError:
                pass  # at worst he briefs twice

    # ---------- putting it together ----------
    def give(self, day: str = "", aloud: bool = False, greet: bool = True) -> tuple[str, str, dict]:
        """(all of it, what is still to be said, the card). aloud: say what is ready through
        self.say when the rest is slow, so the two can differ. greet: start with "Good morning"."""
        now = self.now()
        wrap = day == WRAP_UP
        ahead = now.hour >= SMALL_HOURS if wrap else day == "tomorrow" or (day != "today" and now.hour >= EVENING)
        focus = now.date() + timedelta(days=1 if ahead else 0)
        parts = ((("calendar", "lessons"), self._next_day), (("due", "tests"), self._due_next), (("ia",), lambda got, *_: got.get("ia") or Section()),
                 (("reminders",), self._alarms), ((), self._trouble)) if wrap else (
            (("weather",), self._opening), (("calendar", "lessons"), self._day), (("due", "tests"), self._school),
            (("reminders",), self._reminders), (("email", "whatsapp"), self._messages), ((), self._trouble))
        midnight = datetime(focus.year, focus.month, focus.day)
        self.problems = {}
        self.on_start()
        jobs = self._start(now, {name for names, _ in parts for name in names})
        since = midnight if day == "tomorrow" else now
        until = time.monotonic() + self.wait
        grace = time.monotonic() + GRACE
        missing, old = {}, {}  # what couldn't be read, and what is from earlier for that reason
        said, ready, cards = [], [], []
        cut = False  # the user talked over it: don't keep them waiting for the rest

        def add(section: Section):
            if section.said:
                said.append(section.said)
                ready.append(section.said)
            if section.lines:
                cards.append(f"## {section.title}\n" + "\n".join(f"- {line}" for line in section.lines))

        if wrap and greet:
            add(Section(f"Wrapping up, {self.user}."))
        for names, write in parts:
            got = {}
            for name in names:
                job = jobs.get(name)
                if job is None:
                    continue
                kept, at = self._kept.get(name, (None, None))
                recent = at is not None and at.date() == now.date() and now - at <= timedelta(minutes=RECENT.get(name, 0))
                if recent and (not job["done"].wait(max(0, grace - time.monotonic())) or "got" not in job):
                    got[name] = kept
                    continue
                if not job["done"].is_set() and aloud and self.say and ready and not job["done"].wait(min(self.patience, max(0, until - time.monotonic()))):
                    cut = self.say(" ".join(ready)) is False
                    ready.clear()
                if cut:
                    until = 0.0
                if not job["done"].wait(max(0, until - time.monotonic())):
                    self.problems[name] = "late"
                if "got" in job:
                    got[name] = job["got"]
                    continue
                missing[name] = self.problems.get(name, "late")
                if at is not None and at.date() == now.date() and now - at <= OLDEST and not cut:
                    got[name], old[name] = kept, at
            try:
                got = {n: _fit(n, value, now, focus, since) for n, value in got.items()}
                got = {n: value for n, value in got.items() if value is not None} if names else {"missing": missing, "old": old}
                if not cut or got:
                    add(write(got, now, focus))
            except Exception as e:  # something odd in it: say so and carry on with the rest
                self.problems[names[0] if names else "missing"] = missing[names[0] if names else "missing"] = f"{e.__class__.__name__}: {e}"
        if wrap:
            if not missing and not cut and len(said) <= bool(greet):
                add(Section("There's nothing waiting for you tomorrow."))
            if not cut and greet:
                add(Section("Say good night when you're done with me."))
            self.at = self._wrapped = now  # but the morning's is still to come, also when this was after midnight
        else:
            if not missing and not cut and len(said) == 1 and len(self.include) > 1:
                add(Section("Nothing else needs you. Enjoy the quiet."))
            self._done(now)
        whole = " ".join(said)
        title = f"{focus.strftime('%A')} {focus.day} {focus.strftime('%B')}"
        if not greet and not wrap:
            whole = whole.removeprefix(f"{part_of_day(now)}, {self.user}. ")
        return whole, " ".join(ready) or f"That's everything, {self.user}.", \
            {"title": title, "text": "\n\n".join(cards) or "Nothing on.", "kind": "briefing"}

    def _sources(self, now: datetime, launch: bool = True) -> dict[str, list]:
        """How to look up each part, by where it comes from. launch: start Outlook if it's closed."""
        today = datetime(now.year, now.month, now.day)
        groups = {}
        if "weather" in self.include and self.weather:
            groups["weather"] = [("weather", self.weather.latest)]
        outlook = []
        if self.outlook:
            if "calendar" in self.include:
                outlook.append(("calendar", lambda: self.outlook.events(now, today + timedelta(days=2), launch=launch)))
            if "email" in self.include:
                outlook.append(("email", lambda: self.outlook.unread_since(today - timedelta(days=1), launch=launch)))
        if outlook:
            groups["outlook"] = outlook
        if "school" in self.include and self.school:
            days = [now.date(), now.date() + timedelta(days=1)]
            groups["school"] = [("lessons", lambda: {d: self.school.lessons(d) for d in days}),
                                ("due", lambda: self.school.due_items(2)), ("tests", lambda: self.school.tests(7))]
        if "whatsapp" in self.include and self.whatsapp:
            groups["whatsapp"] = [("whatsapp", self.whatsapp)]
        if "reminders" in self.include and self.reminders:
            groups["reminders"] = [("reminders", lambda: list(self.reminders.coming()))]
        if "school" in self.include and self.ias:
            groups["ia"] = [("ia", self._next_ia)]
        return groups

    def _keep(self, name: str, value):
        """Remember what was read. School is as old as Toddle's own copy, not as this look at it."""
        at = getattr(self.school, "read_at", lambda: None)() if name in ("lessons", "due", "tests") else None
        if name not in ("reminders", "whatsapp", "ia") and value is not None:
            self._kept[name] = (value, at or self.now())

    def _start(self, now: datetime, wanted: set[str]) -> dict:
        """Look everything wanted up at once, each on its own thread. School's three share one, as each may
        open Toddle, and so do Outlook's two."""
        groups = [[(name, get) for name, get in g if name in wanted] for g in self._sources(now).values()]
        problems = self.problems  # this time's: a slow look-up may outlive the briefing
        jobs = {name: {"done": threading.Event()} for g in groups for name, _ in g}

        def look(group):
            for name, get in group:
                try:
                    found = get()
                    self._keep(name, found)
                    jobs[name]["got"] = found
                except Exception as e:  # one part failing mustn't cost the others
                    problems[name] = f"{e.__class__.__name__}: {e}"
                jobs[name]["done"].set()
        for g in groups:
            if g:
                threading.Thread(target=look, args=(g,), daemon=True, name=f"briefing-{g[0][0]}").start()
        return jobs

    def look(self, names, focus, wait: float) -> tuple[dict, dict]:
        """What the newspaper (paper.py) needs of the same facts: (what was read, for the day `focus`, and what went wrong with
        the rest). What was read earlier today stands in for a part that is slow or fails."""
        now, self.problems = self.now(), {}
        jobs, got, missing = self._start(now, set(names)), {}, {}
        until = time.monotonic() + wait
        for name, job in jobs.items():
            at = None
            if job["done"].wait(max(0, until - time.monotonic())) and "got" in job:
                value = job["got"]
            else:
                value, at = self._kept.get(name, (None, None))
                if at is None or at.date() != now.date() or now - at > OLDEST:
                    missing[name] = self.problems.get(name, "late")
                    continue
            try:
                value = _fit(name, value, now, focus, now)
            except Exception as e:
                value = None
                print(f"[briefing] {name}: {e.__class__.__name__}: {e}")
            if value is None:
                missing[name] = "nothing for that day"
            else:
                got[name] = value
        return got, missing

    # ---------- having it ready ----------
    def likely(self, now: datetime, away: bool = False) -> bool:
        """Whether a briefing may well be asked for soon. away: nobody is at the PC, so only for
        someone about to walk up to it in the morning."""
        if 4 <= now.hour < 15:
            return self._last() != now.date().isoformat() and (not away or 5 <= now.hour < 11)
        tonight = now.replace(hour=EVENING, minute=0, second=0, microsecond=0)
        return EVENING <= now.hour < 23 and not away and not (self.at and self.at >= tonight)

    def prepare(self, away: bool = False, launch: bool = True) -> dict[str, float]:
        """Look up again whatever is getting old, if a briefing is likely. Returns the seconds each took.
        Outlook is started at most every few hours, in case the user is closing it on purpose."""
        now = self.now()
        if not self.likely(now, away):
            return {}
        took = {}
        start = launch and now >= self._next_start
        for source, parts in self._sources(now, launch=start).items():
            if source in ("reminders", "whatsapp", "ia") or now < self._next.get(source, datetime.min):
                continue
            if source == "outlook" and start:
                self._next_start = now + START_OUTLOOK_EVERY
            began, wait = time.monotonic(), timedelta(minutes=READ_AGAIN[source])
            for name, get in parts:
                try:
                    self._keep(name, get())
                except Exception as e:  # what was read before still stands, for as long as it's recent
                    print(f"[briefing] {name}: {e}")
                    wait = AFTER_FAILING
                    break
            at = self._kept["due"][1] if source == "school" and "due" in self._kept and wait != AFTER_FAILING else self.now()
            self._next[source] = max(at + wait, now + timedelta(minutes=1))
            took[source] = round(time.monotonic() - began, 1)
        return took

    def keep_ready(self, hold=lambda: False, away=lambda: False, launch=lambda: True, log=None, first: float = 8, every: float = 20):
        """prepare() for ever, on its own thread. hold: true during a game, when nothing is looked up.
        first: a moment for Jarvis to start and for a game to be noticed."""
        def loop():
            time.sleep(first)
            while True:
                try:
                    took = {} if hold() else self.prepare(away(), launch())
                    if took and log:
                        log.write("briefing_prepared", seconds=took)
                except Exception as e:
                    print(f"[briefing] {e.__class__.__name__}: {e}")
                time.sleep(every)
        threading.Thread(target=loop, daemon=True, name="briefing-ready").start()

    # ---------- the parts ----------
    def _opening(self, got, now, focus) -> Section:
        later = focus != now.date()
        said = f"{part_of_day(now)}, {self.user}. " + (f"Tomorrow is {focus.strftime('%A')}." if later else
                                                      f"It's {focus.strftime('%A')} the {_ordinal(focus.day)}.")
        line = _weather_line("weather tomorrow" if later else "weather", got.get("weather"), self.user)
        if not line:
            return Section(said)
        line = line.replace(f", {self.user}", "").replace(", 0 percent chance of rain", "")
        if later:
            line = line.replace("Tomorrow in", "In", 1)
        return Section(f"{said} {line}", [line], "Weather")

    def _day(self, got, now, focus) -> Section:
        said, lines = [], []
        today = now.date()
        lessons = [x for x in got.get("lessons") or [] if x["end"] and x["end"] > now]
        if lessons:
            first, last = lessons[0], lessons[-1]
            started = focus == today and first["start"] <= now
            if started and len(lessons) == 1:
                said.append(f"You're in your last lesson, {first['subject']}, until {_clock(first['end'])}.")
            else:
                left = " left" if focus == today and len(lessons) < len(got["lessons"]) else ""
                said.append(f"You have {_n(len(lessons), 'lesson')}{left}, " + (
                    f"{first['subject']} at {_clock(first['start'])}." if len(lessons) == 1 else
                    f"{'with' if started else 'starting with'} {first['subject']} "
                    f"{'now' if started else 'at ' + _clock(first['start'])} and finishing at {_clock(last['end'])}."))
            lines += [f"{_clock(x['start'])}: {x['subject']}" + (f", {x['room']}" if x.get("room") else "") for x in lessons]
            pack = self.bag.to_pack(focus, lessons) if getattr(self, "bag", None) and first["start"] > now and len(lessons) == len(got["lessons"]) else ""
            if pack:  # not once he is at school
                said.append(f"Take {pack}.")
                lines.append(f"Take {pack}")
        events = got.get("calendar") or []
        if events:
            def when(e, day=""):
                return f"{e['subject']} " + (f"all day{day}" if e["all_day"] else
                                           "on now" if e["start"] <= now else f"at {_clock(e['start'])}{day}")
            tonight = [e for e in events if focus != today and e["start"].date() <= today]
            there = [e for e in events if e not in tonight]
            if tonight:
                said.append(f"Still to come today: {_some([when(e) for e in tonight])}.")
            if there:
                said.append(f"On your calendar{' tomorrow' if focus != today else ''}: {_some([when(e) for e in there])}.")
            lines += [_capital(when(e, " today" if e in tonight else "")) + (f", {e['location']}" if e["location"] else "") for e in events]
        elif "calendar" in got:
            said.append("Your calendar is clear.")
        return Section(" ".join(said), lines, "Calendar" if not lessons else "Your day")

    def _school(self, got, now, focus) -> Section:
        def day(at) -> str:
            days = ((at.date() if isinstance(at, datetime) else at) - now.date()).days
            return ["today", "tomorrow"][days] if 0 <= days <= 1 else f"on {at.strftime('%A')}" if 1 < days < 7 else \
                f"on {at.day} {at.strftime('%B')}"

        said, lines = [], []
        items = got.get("due") or []
        due = [x for x in items if not x["overdue"]]  # overdue work is only read out when asked for ("what's overdue?")

        def name(x) -> str:
            title, subject = _short(x["title"], 60), (x.get("subject") or "").strip()
            return title if not subject or subject.lower() in title.lower() else f"{subject}, {title}"
        for d in dict.fromkeys(day(x["due"]) if x["due"] else "soon" for x in due):
            titles = [name(x) for x in due if (day(x["due"]) if x["due"] else "soon") == d]
            joined = titles[0] if len(titles) == 1 else "; ".join(titles[:MOST_SPOKEN]) + (
                f"; and {len(titles) - MOST_SPOKEN} more" if len(titles) > MOST_SPOKEN else "")
            said.append(f"Due {d}: {joined}.")
            lines += [f"{_capital(d)}: {t}" for t in titles]
        if "due" in got and not due:
            said.append("Nothing is due at school in the next two days.")
        known = {x["title"].strip().lower() for x in due}
        tests = [x for x in got.get("tests") or [] if x["title"].strip().lower() not in known]
        if tests:
            said.append(f"Coming up: {'; '.join(f'{name(x)} {day(x['when'])}' for x in tests[:2])}.")
            lines += [f"{_capital(day(x['when']))}: {name(x)}" for x in tests]
        return Section(" ".join(said), lines, "School")

    # ---------- the night's version ----------
    @staticmethod
    def _named(now, focus) -> tuple[str, str]:
        """The day it is about, on its own and in a sentence. After midnight "tomorrow" could mean either day."""
        return ("Tomorrow", "tomorrow") if focus != now.date() else (focus.strftime("%A"), f"on {focus:%A}")

    def _next_day(self, got, now, focus) -> Section:
        name, on = self._named(now, focus)
        said, lines = [], []
        lessons = got.get("lessons")
        if lessons:
            first, ends = lessons[0], [x["end"] for x in lessons if x["end"]]
            said.append(f"You have one lesson {on}, {first['subject']} at {_clock(first['start'])}." if len(lessons) == 1 else
                        f"{name} starts with {first['subject']} at {_clock(first['start'])}" + (
                            f", and your {len(lessons)} lessons finish at {_clock(max(ends))}." if ends else "."))
            lines += [f"{_clock(x['start'])}: {x['subject']}" + (f", {x['room']}" if x.get("room") else "") for x in lessons]
        elif lessons is not None:
            said.append(f"You have no lessons {on}.")
        events = got.get("calendar")

        def when(e) -> str:
            return f"{e['subject']} " + ("all day" if e["all_day"] else "on now" if e["start"] <= now else f"at {_clock(e['start'])}")
        pack = self.bag.to_pack(focus, lessons) if getattr(self, "bag", None) else ""
        if pack:
            said.append(f"Pack {pack}.")
            lines.append(f"Pack {pack}")
        tonight = [e for e in events or [] if e["start"].date() < focus and not e["all_day"]]
        there = [e for e in events or [] if e["start"].date() == focus or (e["all_day"] and e["end"].date() > focus)]
        if tonight:
            said.append(f"Still to come tonight: {_some([when(e) for e in tonight])}.")
        if there:
            said.append(f"On your calendar{'' if lessons is not None else ' ' + on}: {_some([when(e) for e in there])}.")
        elif events is not None:
            said.append("Your calendar is clear." if lessons is not None else f"Your calendar is clear {on}.")
        lines += [_capital(when(e)) + (" tonight" if e in tonight else "") + (f", {e['location']}" if e["location"] else "") for e in [*tonight, *there]]
        return Section(" ".join(said), lines, f"{focus:%A}")

    def _due_next(self, got, now, focus) -> Section:
        """What is due by the end of that day, and its tests. Never what is overdue."""
        name, on = self._named(now, focus)
        end = datetime(focus.year, focus.month, focus.day) + timedelta(days=1)
        items = [x for x in got.get("due") or [] if x["due"] and not x["overdue"] and x["due"] < end]
        said, lines = [], []

        def called(x) -> str:
            title, subject = _short(x["title"], 60), (x.get("subject") or "").strip()
            return title if not subject or subject.lower() in title.lower() else f"{subject}, {title}"
        for word, some in (("tonight", [x for x in items if x["due"].date() < focus]), (on, [x for x in items if x["due"].date() == focus])):
            if some:
                titles = [called(x) for x in some]
                said.append(f"Due {word}: {'; '.join(titles[:MOST_SPOKEN])}{f'; and {len(titles) - MOST_SPOKEN} more' if len(titles) > MOST_SPOKEN else ''}.")
                lines += [f"Due {word}: {t}" for t in titles]
        if "due" in got and not items:
            said.append(f"Nothing is due {on}.")
        known = {x["title"].strip().lower() for x in items}
        tests = [x for x in got.get("tests") or [] if (x["when"].date() if isinstance(x["when"], datetime) else x["when"]) == focus and x["title"].strip().lower() not in known]
        if tests:
            said.append(f"Also {on}: {'; '.join(called(x) for x in tests[:MOST_SPOKEN])}.")
            lines += [f"{name}: {called(x)}" for x in tests]
        return Section(" ".join(said), lines, "School")

    def _next_ia(self) -> Section:
        said = self.ias.tonight()
        return Section(said, [said] if said else [], "Your IA")

    def _alarms(self, got, now, focus) -> Section:
        end = datetime(focus.year, focus.month, focus.day) + timedelta(days=1)
        found = sorted((r for r in got.get("reminders") or [] if now < r.at < end), key=lambda r: r.at)
        alarms = [_clock(r.at) for r in found if r.kind == "alarm" and r.at < end - timedelta(hours=12)]
        others = [f"{r.what} at {_clock(r.at)}" for r in found if r.kind == "reminder"]
        said = [f"I'm to remind you: {_some(others)}."] if others else []
        if alarms:
            said.append(f"Your alarm is set for {_some(alarms)}. Leave me running for it, or it won't sound.")
        return Section(" ".join(said), [*(f"Alarm at {a}" for a in alarms), *map(_capital, others)], "Reminders")

    def _messages(self, got, now, focus) -> Section:
        """New email and WhatsApp messages, as one. WhatsApp is only ever read when he asks for a briefing."""
        mail = self._email(got, now, focus)
        if "whatsapp" not in got:
            return mail
        said, lines = brief(got["whatsapp"])
        if not said:
            if mail.said == NO_EMAIL:
                return Section("No new email or WhatsApp messages.")
            said = "Nothing new on WhatsApp."
        return Section(f"{mail.said} {said}".strip(), [f"Email, {line}" for line in mail.lines] + [f"WhatsApp, {line}" for line in lines], "New messages")

    def _email(self, got, now, focus) -> Section:
        if "email" not in got:
            return Section()
        mail = got["email"]
        if not mail:
            return Section(NO_EMAIL)
        best = important(mail, self.names())
        if not best:
            return Section(f"You have {_n(len(mail), 'unread email')} since yesterday, and none looks important.")
        top = best[:MOST_SPOKEN]
        said = f"{_capital(_n(len(top), 'email'))} worth a look: " + "; ".join(
            f"{m['sender']}, about {_short(m['subject']).rstrip('?!. ') or 'nothing in particular'}" for m in top) + "."
        return Section(said, [f"{m['sender']}: {_short(m['subject'], 100) or 'no subject'}" for m in best[:8]], "Email")

    def _reminders(self, got, now, focus) -> Section:
        end = datetime(focus.year, focus.month, focus.day) + timedelta(days=1)
        found = [r for r in got.get("reminders") or [] if r.kind == "reminder" and now < r.at < end]
        trip = self.trips.brief(focus) if self.trips and "reminders" in self.include else ""
        orders = self.orders.brief(focus) if self.orders and "reminders" in self.include else ""
        tracked = self.trackers.brief() if self.trackers and "reminders" in self.include else ""
        if tracked:
            orders = f"{orders} {tracked}".strip()
        if not found:
            return Section(f"{trip} {orders}".strip(), [x for x in (trip, orders) if x], "Coming up" if tracked else "Trip" if not orders else "Parcels and subscriptions" if not trip else "Also")
        listed = [f"{r.what} at {_clock(r.at)}{' tomorrow' if r.at.date() != now.date() else ''}" for r in found]
        return Section(f"{trip} {orders} And I'm to remind you: {_some(listed)}.".replace("  ", " ").strip(), [*(x for x in (trip, orders) if x), *map(_capital, listed)], "Reminders")

    def _trouble(self, got, now, focus) -> Section:
        """What is missing, said once for each place it comes from."""
        said, lines = [], []
        missing, old = got["missing"], got["old"]
        if old:
            what = [w for w, parts in (("calendar", ["calendar"]), ("email", ["email"]), ("school", ["lessons", "due", "tests"]))
                    if any(p in old for p in parts)]
            said.append(f"I couldn't check again just now, so {_join(what)} {'is' if len(what) == 1 else 'are'} as of "
                        f"{_clock(min(old.values()))}.")
        mail = [p for p in ("calendar", "email") if p in missing and p not in old]
        if mail:
            said.append(f"I couldn't get your {_join(mail)}{'' if IS_MAC else ' out of Outlook'} in time." if missing[mail[0]] == "late" else
                        f"I couldn't read your {_join(mail)}{'' if IS_MAC else ' from Outlook'}.")
        parts = [p for p in ("lessons", "due", "tests") if p in missing]
        school = [missing[p] for p in parts if p not in old]
        if parts and missing[parts[0]].startswith("NotSignedIn"):
            if getattr(self.school, "read_at", lambda: None)():  # it worked before
                said.append("Toddle has signed me out. Say sign in to Toddle, and I can check school again.")
            else:  # not everyone uses it, so not said every morning
                lines.append("Toddle isn't signed in, so school isn't included.")
        elif school:
            said.append("Toddle didn't answer in time, so some of school is missing." if "late" in school else
                        "I couldn't read everything from Toddle, so some of school is missing.")
        if "ia" in missing:
            said.append("I couldn't look at your IAs just now.")
        if missing.get("whatsapp", "").startswith("NotLinked"):
            lines.append("WhatsApp isn't linked to me, so it isn't included.")
        elif "whatsapp" in missing:
            said.append("I couldn't get into your WhatsApp just now.")
        return Section(" ".join(said), [*said, *lines], "Missing")


def _fit(name: str, value, now: datetime, focus, since: datetime):
    """What was read, cut down to the day and moment it is for. None: it doesn't cover that day."""
    if value is None:
        return None
    if name == "weather":  # the service hands back its last one when it can't get a new one
        return value if not value.get("fetched") or time.time() - value["fetched"] < 3600 else None
    if name == "calendar":
        end = datetime(focus.year, focus.month, focus.day) + timedelta(days=1)
        return [e for e in value if e["start"] < end and e["end"] > since]
    if name == "lessons":
        return value.get(focus)
    if name == "due":
        return [{**x, "overdue": x["overdue"] or bool(x["due"] and x["due"] < now)} for x in value]
    return value


def important(mail: list[dict], names=()) -> list[dict]:
    """The emails a person would want to know about, best first: from someone in the notes, marked
    important, or simply written by a person rather than sent to a list."""
    known = [set(n.lower().split()) for n in names if n.strip()]
    ranked, seen = [], set()
    for m in mail:
        words = set(re.findall(r"\w+", m["sender"].lower()))
        bulk = m.get("bulk") or bool(_BULK.search(m.get("address") or ""))
        friend = any(k <= words for k in known)
        score = 4 * friend + 2 * bool(m.get("important")) + (not bulk)
        thread = (m["sender"].lower(), _short(m["subject"]).lower())
        if score and thread not in seen:
            seen.add(thread)
            ranked.append((score, m))
    return [m for _, m in sorted(ranked, key=lambda x: (-x[0], -x[1]["at"].timestamp()))]


def _ordinal(day: int) -> str:
    from .personality import _suffix

    return f"{day}{_suffix(day)}"


class School:
    """toddle.py with the config filled in."""

    def __init__(self, module, cfg):
        self.module, self.cfg = module, cfg

    def due_items(self, days):
        return self.module.due_items(self.cfg, days=days)

    def lessons(self, day):
        return self.module.lessons(self.cfg, day=day)

    def tests(self, days):
        more = getattr(self.module, "deadlines", None)  # said the same way: "Coming up: ..."
        return sorted(self.module.tests(self.cfg, days=days) + (more(self.cfg, days=days) if more else []), key=lambda x: x["when"])

    def read_at(self):
        """When Toddle was last really read, or None."""
        return self.module.read_at(self.cfg)


def make_briefing(cfg, weather=None, outlook=None, reminders=None, notes=None) -> Briefing | None:
    """From config.yaml's `briefing:` section. None when it's switched off."""
    b = cfg.raw.get("briefing") or {}
    if not b.get("enabled", True):
        return None
    try:
        from . import toddle
    except ImportError:
        toddle = None
    if not (cfg.raw.get("toddle") or {}).get("enabled", True):
        toddle = None
    include = b.get("include")
    return Briefing(
        user=cfg.raw.get("user_name", "sir"), include=PARTS if include is None else [str(p).lower() for p in include],
        good_morning=bool(b.get("good_morning", True)), weather=weather, outlook=outlook, reminders=reminders,
        names=(lambda: notes.names()) if notes else (lambda: ()), school=School(toddle, cfg) if toddle else None,
        path=cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_briefed")
