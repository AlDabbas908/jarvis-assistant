"""The day in under a minute: "good morning" or "brief me" gets the weather, the calendar, school,
email worth reading and reminders, with no model call.

It begins at once, with the greeting, which waits for nothing. Everything is looked up at the same time, and what is
ready is said while the slower parts (Outlook starting, Toddle) are still coming, out of the usual order if need be. A part
that fails or takes too long is named rather than left out quietly, so silence about school never sounds like "nothing is due".

When a briefing is likely (the morning until one is given, and the evening), what it needs is looked up
ahead in the background: see prepare(). The rest of the day it is looked up now and then, for a second one. Only what was read is kept, never the wording, so the greeting, what
is already over and what is overdue are right for the moment it is given. A look-up is still made then:
what was prepared stands in only if that is slow and it is recent, or if it fails, and then he says how old it is.
WhatsApp is never looked at ahead, only for a briefing that was asked for, and nothing of it is kept.

"Wrap up my day" is its shorter partner for the night: tomorrow's lessons and events, what is due then, the next step
on one IA and any alarm. It never closes Jarvis: "good night" does that, as fast as ever (see commands.py).
"""
from __future__ import annotations

import re
import threading
from contextvars import copy_context
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from . import clock as timing, corrections
from .actions.runner import plain
from .chats import brief
from .mac import IS_MAC
from .personality import _weather_line, normalize, part_of_day

PARTS = ("weather", "calendar", "school", "email", "whatsapp", "reminders")
WAIT_SECONDS = 25.0   # for the slowest part
FIRST_WORD = 0.3      # seconds the first facts get to come along with the greeting
PATIENCE = 0.7        # after that, with nothing new for this long, he goes on with whatever is ready
STILL = 5.0           # seconds of silence before he says what he is waiting for, once
SETTLE = 8.0          # and before he makes do with what was read earlier today, saying when
EVENING = 18          # from this hour "my briefing" is about tomorrow
GRACE = 0.5           # how long a fresh look-up gets when something recent is ready
RECENT = {"weather": 30, "calendar": 10, "email": 10, "lessons": 60, "due": 60, "tests": 60}  # minutes
OLDEST = timedelta(hours=6)  # beyond this, what was read isn't worth saying even with its time
READ_AGAIN = {"weather": 10, "outlook": 5, "school": 15}  # minutes between looks while a briefing is likely
AFTER_FAILING = timedelta(minutes=15)
BETWEEN = 4  # times as long between looks when none is likely, and Outlook is then never started for it
START_OUTLOOK_EVERY = timedelta(hours=2)  # at most, if it's closed
NO_EMAIL = "No new email."
WRAP_UP = "wrap up"   # the "day" that asks for the night's version
NIGHT, SMALL_HOURS = 19, timing.SMALL_HOURS  # "I'm going to bed" gets one between these; before 5 AM "tomorrow" is the day already begun
ONE_NIGHT = timedelta(hours=8)
_WHERE = {"weather": "the weather", "lessons": "Toddle", "due": "Toddle", "tests": "Toddle", "whatsapp": "WhatsApp", "ia": "your IAs",
          "calendar": "your calendar" if IS_MAC else "Outlook", "email": "your email" if IS_MAC else "Outlook", "reminders": "your reminders"}
MOST_SPOKEN = 3       # of anything; the rest is on the card

_SORT = r"(?:quick |short |brief |full |daily |morning |evening |day's |today's |tomorrow's )*"
_FOR = r"(?: (?:for|of|on|about))?(?: (?:the|my))?(?: (?:day|morning|today|tomorrow|day tomorrow))?"
_ASKED = re.compile(
    rf"(?:(?:give|read|tell|show|get)(?: me)?|(?:let's|can i|could i|may i) (?:have|hear|get)|i want|i'd like|i'll have|what's|what is|"
    rf"do|start|run|play|pull up|open|time for)? ?(?:the |my |a |your )?{_SORT}(?:briefing|rundown|run down){_FOR}|"
    rf"(?:quickly )?brief me(?: quickly| again| now)?{_FOR}(?: again| now)?|"
    r"update me on (?:my day|the day|today|tomorrow)|"
    r"(?:run|walk|talk|take) me through (?:(?:my|the) (?:day|morning)(?: today| tomorrow)?|today|tomorrow)|"
    r"(?:what|how)(?:'s| is| does)? (?:(?:my|the) day|today|tomorrow|my day tomorrow) (?:look|looking|shaping up)(?: like)?(?: today| tomorrow)?|"
    r"what's my day like(?: today| tomorrow)?|"
    r"what do i need to know(?: (?:for |about )?(?:today|tomorrow))?|"
    r"(?:catch me up|(?:get|bring) me up to speed)(?: on (?:my day|today|tomorrow))?")
# However else it is put, "briefing" among only these words is his own: "I'm ready for my briefing", "put the briefing on the screen".
# Anything more ("write a briefing on Suez", "move my briefing to 8") is about something else.
_ITS_NAME = re.compile(r"\b(?:briefings?|(?:(?<=the )|(?<=my )|(?<=a ))run ?down|(?:morning|daily|evening|day's|today's|tomorrow's) brief|brief(?= (?:for|of|on) (?:today|tomorrow|my day|the day)\b))\b")
_AROUND = set("i i'd i'll i'm we we'll me my the a an your can could may will would please like want need get have hear see give tell read show do start begin run "
              "play open pull bring put up go ahead with on of for about let's let us to ready time now again repeat quick quickly short full whole daily "
              "morning evening day day's today today's tomorrow tomorrow's out loud aloud screen display another what's sir jarvis just so ok "
              "okay and then right away hit next".split())
_WANTED = re.compile(r"\b(?:want|need|give|tell|read|show|start|begin|run|play|open|pull|bring|put|go ahead|ready|time|again|repeat|another|hit|(?:let's|can i|could i|may i|i'd like(?: to)?|i'll|let me|let us|to|we|and then) "
                     r"(?:have|get|hear|see|do)|(?:get|have|hear|see|do) (?:me )?(?:the|my)|on to|what's|now|please)\b")
_BARE = re.compile(r"(?:the|my|a|today's|tomorrow's|this|short|full|quick|whole|daily|morning|evening|for|of|on|day|today|tomorrow|just|so|ok|okay|and|jarvis|sir| )*")
_OF_ANOTHER = re.compile(r"(?:i|we) (?:have|do|need to|want to|can|could|may|will|would|get|see|hear)\b(?! (?:a |the |my |another )?(?:briefing|(?:hear|have|get|see|start|begin)\b))|"
                         r"^(?:i|we) (?:have|do|get|see|hear|start)\b|^what(?:'s| is) an?\b|^do i\b|^is\b|^what's up\b|\bto do\b|\b(?:a|an|another) briefing (?:today|tomorrow)$")
_THE_DAY = r"(?:my|the) (?:day|morning)|today|tomorrow"
_IN_SHORT = re.compile(
    rf"(?:(?:give|tell|read|show)(?: me)? |(?:can|could|may) i (?:have|get|hear) |i want |i'd like |i'll have |what's )?(?:a |an |the |my )?(?:quick |short |brief )?"
    rf"(?:summary|overview|outline|run ?through) (?:of|for) (?:{_THE_DAY})|"
    rf"summari[sz]e (?:{_THE_DAY})(?: for me)?|(?:my|today's|tomorrow's) summary")
_THE_PLAN = re.compile(
    rf"tell me about (?:my day|my morning|tomorrow)|(?:start|begin) my (?:day|morning)|(?:let's )?(?:start|begin|get started with) (?:the|my) (?:day|morning)|"
    rf"what's the plan(?: for)? (?:{_THE_DAY})|what should i know (?:about|for)? ?(?:today|tomorrow)|"
    r"(?:is there )?anything (?:important|i (?:should|need to) know)(?: about| for| on)? (?:today|tomorrow|this morning)|"
    r"how(?:'s| is| does) my morning (?:look|looking|shaping up)")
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
    if not t or re.match(r"what(?:'s| is) an? (?:briefing|run ?down)$", t) or not (_ASKED.fullmatch(t) or _THE_PLAN.fullmatch(t) or _IN_SHORT.fullmatch(t) or _any_other_way(t)):
        return None
    return "tomorrow" if "tomorrow" in t else "today" if "today" in t else ""


_MAIL = re.compile(r"(?:(?:do i have|have i got|did i get|are there|is there)(?: any)?|any)(?: new| unread)? (?:important|urgent) (?:new |unread )?(?:e ?mails?|mail)(?: today| from today)?|"
                   r"(?:any|do i have any|did i get any|are there any) e ?mails? (?:worth reading|worth a look|i should (?:read|see|know about)|that matter)|"
                   r"anything (?:important|urgent|worth reading) in my (?:e ?mails?|inbox|mail)")


def asks_for_mail(text: str) -> bool:
    return bool(_MAIL.fullmatch(normalize(plain(text))))


def _any_other_way(t: str) -> bool:
    name = _ITS_NAME.search(t)
    if not name or len(t.split()) > 14 or _OF_ANOTHER.search(t):
        return False
    around = f"{t[:name.start()]} {t[name.end():]}"
    if re.fullmatch(r"(?:let's )?(?:get|have) (?:the|my) (?:morning |daily )?briefing (?:going|started)", t):
        return True
    return set(around.split()) <= _AROUND and bool(_WANTED.search(t) or _BARE.fullmatch(around))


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
                 reminders=None, names=lambda: (), school=None, path: Path | None = None, now=timing.now,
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
        self.run_out = None   # a RunOut (run_out.py), likewise
        self.group_projects = None  # a GroupProjects (group_projects.py), likewise
        self.ias = None       # an IAs (ia.py), set by Brain
        self.whatsapp = None  # returns the chats with new messages (WhatsApp.unread), set by Brain
        self.say = None       # say(text): speak part of it early; False if the user cut in. Set in main.py
        self.on_start = lambda: None  # told when one begins
        self.problems: dict[str, str] = {}  # part -> what went wrong last time, for the debug log
        self._kept: dict[str, tuple] = {}   # part -> (what was read, when)
        self._next: dict[str, datetime] = {}  # when to look again, see prepare()
        self._next_start = datetime.min
        self.at: datetime | None = None  # when the last one was given
        self.began: float | None = None  # seconds until its first words, if they were said before it was complete
        self._briefed = ""
        self._wrapped = datetime.min  # when the last wrap-up was given

    def wanted(self, text: str) -> str | None:
        """The day to brief on if `text` calls for a briefing now, else None."""
        day, now = asked_for(text), self.now()
        if day == "bed":  # the night's "good morning": one a night, and not for a nap
            late = now.hour >= NIGHT or now.hour < SMALL_HOURS
            return WRAP_UP if self.good_morning and late and (self._wrapped == datetime.min or timing.elapsed(now, self._wrapped) > ONE_NIGHT) else None
        if day != "morning":
            over = now.hour >= EVENING and day != "tomorrow" and _IN_SHORT.fullmatch(normalize(plain(text)))
            return None if over else day  # "sum up my day" in the evening is about the day that was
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
        ahead = now.hour >= SMALL_HOURS if wrap or day == "tomorrow" else day != "today" and now.hour >= EVENING
        focus = now.date() + timedelta(days=1 if ahead else 0)
        parts = [(("calendar", "lessons"), self._next_day), (("due", "tests"), self._due_next), (("ia",), lambda got, *_: got.get("ia") or Section()),
                 (("reminders",), self._alarms)] if wrap else [
            (("weather",), self._outside), (("calendar", "lessons"), self._day), (("due", "tests"), self._school),
            (("reminders",), self._reminders), (("email", "whatsapp"), self._messages)]
        midnight = datetime(focus.year, focus.month, focus.day)
        self.problems = {}
        self.on_start()
        started = time.monotonic()
        self.began = None
        jobs = self._start(now, {name for names, _ in parts for name in names if not corrections.quiet(f"briefing {name}")})
        since = midnight if day == "tomorrow" and ahead else now
        until, grace = started + self.wait, started + GRACE
        missing, old = {}, {}  # what couldn't be read, and what is from earlier for that reason
        said, ready, cards = [], [], {}
        facts = 0    # sentences that tell him more than the hour and the weather
        cut = False  # the user talked over it: don't keep them waiting for the rest
        quiet = started  # since when nothing has been said, or come
        aloud = bool(aloud and self.say)

        def add(section: Section, place: int = -1):
            if section.said:
                said.append(section.said)
                ready.append(section.said)
            if section.lines:
                cards[place] = f"## {section.title}\n" + "\n".join(f"- {line}" for line in section.lines)

        def write_up(place: int, got: dict):
            names, write = parts[place]
            nonlocal facts
            before = len(said)
            try:
                got = {n: _fit(n, value, now, focus, since) for n, value in got.items()}
                got = {n: value for n, value in got.items() if value is not None}
                if not cut or got:
                    add(write(got, now, focus), place)
            except Exception as e:  # something odd in it: say so and carry on with the rest
                self.problems[names[0]] = missing[names[0]] = f"{e.__class__.__name__}: {e}"
            facts += len(said) > before and names != ("weather",)

        def settled(names) -> dict | None:
            """What there is to say of these, or None while it is worth waiting for."""
            got, lost, earlier, late, clock = {}, {}, {}, {}, time.monotonic()
            for name in names:
                job = jobs.get(name)
                if job is None:
                    continue
                kept, at = self._kept.get(name, (None, None))
                today = at is not None and timing.local(at).date() == now.date()
                recent = today and timing.elapsed(now, at) <= timedelta(minutes=RECENT.get(name, 0))
                done = job["done"].is_set()
                if done and "got" in job:
                    got[name] = job["got"]
                elif recent and (clock >= grace if not done else not self.problems.get(name, "").startswith("NotSignedIn")):
                    got[name] = kept
                elif done or cut or clock >= until or (today and timing.elapsed(now, at) <= OLDEST and clock - quiet >= SETTLE):
                    if not done:
                        late[name] = "late"
                    lost[name] = "late" if not done else self.problems.get(name, "late")
                    if today and timing.elapsed(now, at) <= OLDEST and not cut:
                        got[name], earlier[name] = kept, timing.local(at)
                else:
                    return None
            self.problems.update(late)
            missing.update(lost)
            old.update(earlier)
            return got

        if greet or not wrap:
            add(Section(f"Wrapping up, {self.user}." if wrap else self._greeting(now, focus)))
        waiting, waited_for = list(range(len(parts))), False
        while waiting:
            idle = time.monotonic() - quiet
            here = waiting[:1] if not aloud or cut or idle < self.patience else waiting  # in the usual order, unless that means a silence
            for place in here:
                got = settled(parts[place][0])
                if got is not None:
                    break
            else:
                got = None
            if aloud and ready and not cut and got is None and idle >= (self.patience if self.began is not None else min(self.patience, FIRST_WORD)):
                cut = self._speak(" ".join(ready), started) is False
                ready.clear()
                quiet = time.monotonic()
                continue
            if got is not None:
                waiting.remove(place)
                before = len(said)
                write_up(place, got)
                if len(said) > before:
                    quiet = time.monotonic()
                continue
            if aloud and not cut and not waited_for and idle >= STILL:
                slow = dict.fromkeys(_WHERE[n] for place in waiting for n in parts[place][0] if n in jobs and not jobs[n]["done"].is_set())
                waited_for = True
                cut = self.say(f"I'm still waiting for {_join(list(slow)[:2])}.") is False  # not part of the briefing itself
                quiet = time.monotonic()
                continue
            time.sleep(0.02)
        try:
            add(self._trouble({"missing": missing, "old": old}, now, focus), len(parts))
        except Exception as e:
            self.problems["missing"] = missing["missing"] = f"{e.__class__.__name__}: {e}"
        if wrap:
            if not missing and not cut and not facts:
                add(Section(f"There's nothing waiting for you {self._named(now, focus)[1]}."))
            if not cut and greet:
                add(Section("Say good night when you're done with me."))
            self.at, self._wrapped = now, timing.fixed(now)
        else:
            if not missing and not cut and not facts and len(self.include) > 1:
                add(Section("Nothing else needs you. Enjoy the quiet."))
            if day == "tomorrow" and not ahead:
                self.at = now  # a bedtime preview leaves the morning greeting available
            else:
                self._done(now)
        whole = " ".join(said)
        title = f"{focus.strftime('%A')} {focus.day} {focus.strftime('%B')}"
        if not greet and not wrap:
            whole = whole.removeprefix(f"{part_of_day(now)}, {self.user}. ")
        return whole, "" if cut else " ".join(ready) or f"That's everything, {self.user}.", \
            {"title": title, "text": "\n\n".join(cards[place] for place in sorted(cards)) or "Nothing on.", "kind": "briefing"}

    def _speak(self, text: str, started: float):
        """Say some of it before the rest is known. False if the user cut in."""
        if self.began is None:
            self.began = round(time.monotonic() - started, 2)
        return self.say(text)

    def _sources(self, now: datetime, launch: bool = True) -> dict[str, list]:
        """How to look up each part, by where it comes from. launch: start Outlook if it's closed."""
        today = datetime(now.year, now.month, now.day)
        groups = {}
        if "weather" in self.include and self.weather:
            groups["weather"] = [("weather", self.weather.latest)]
        outlook = []
        if self.outlook:
            if "calendar" in self.include and getattr(self.outlook, "has_calendar", True):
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
            if name == "calendar":
                value = [timing.event_times(e, timing.fixed) for e in value]
            self._kept[name] = (value, timing.fixed(at or self.now()))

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
                threading.Thread(target=copy_context().run, args=(look, g), daemon=True, name=f"briefing-{g[0][0]}").start()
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
                if at is None or timing.local(at).date() != now.date() or timing.elapsed(now, at) > OLDEST:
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

    def for_place(self, school=False) -> str:
        """One short, read-only answer for Shortcuts. Nothing read here goes to the conversation."""
        from .conversation import unkept

        now = self.now()
        focus = now.date()
        names = ("due",) if school else ("calendar", "lessons", "weather")
        got, _ = self.look(names, focus, wait=5)
        if school:
            words = self._school(got, now, focus).said or "I couldn't check what's due at school."
        else:
            day = self._day(got, now, focus).said
            weather = self._outside(got, now, focus).said if "weather" in got else ""
            words = f"It's {_clock(now)}. " + (" ".join(filter(None, (day, weather))) or "I couldn't check your day.")
        return unkept(_short(words, 360 if school else 220))

    def mail(self, wait: float = 3.0) -> Section | None:
        """Only the emails worth a look. None if they can't be read just now."""
        now, self.problems = self.now(), {}
        job = self._start(now, {"email"}).get("email")
        if not job or not job["done"].wait(wait) or job.get("got") is None:
            return None
        return self._email({"email": job["got"]}, now, now.date())

    # ---------- having it ready ----------
    def likely(self, now: datetime, away: bool = False) -> bool:
        """Whether a briefing may well be asked for soon. away: nobody is at the PC, so only for
        someone about to walk up to it in the morning."""
        if 4 <= now.hour < 15:
            return self._last() != now.date().isoformat() and (not away or 5 <= now.hour < 11)
        tonight = now.replace(hour=EVENING, minute=0, second=0, microsecond=0)
        return EVENING <= now.hour < 23 and not away and not (self.at and self.at >= tonight)

    def prepare(self, away: bool = False, launch: bool = True) -> dict[str, float]:
        """Look up again whatever is getting old: often if a briefing is likely, now and then while someone is there and could
        ask for another. Returns the seconds each took.
        Outlook is started at most every few hours, in case the user is closing it on purpose."""
        now = self.now()
        likely = self.likely(now, away)
        if not likely and (away or not 7 <= now.hour < 23):
            return {}
        took = {}
        start = launch and likely and now >= self._next_start
        for source, parts in self._sources(now, launch=start).items():
            if source in ("reminders", "whatsapp", "ia") or now < self._next.get(source, datetime.min):
                continue
            kept = self._kept.get(parts[0][0])
            if not likely and kept and timing.elapsed(now, kept[1]) < timedelta(minutes=READ_AGAIN[source] * BETWEEN):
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
            self._next[source] = max(timing.local(at) + wait, now + timedelta(minutes=1))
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
    def _greeting(self, now, focus) -> str:
        if now.hour < SMALL_HOURS:
            return f"{part_of_day(now)}, {self.user}. It's {timing.named(focus)}."
        return f"{part_of_day(now)}, {self.user}. " + (f"Tomorrow is {focus.strftime('%A')}." if focus != now.date() else
                                                       f"It's {focus.strftime('%A')} the {_ordinal(focus.day)}.")

    def _outside(self, got, now, focus) -> Section:
        later = focus != now.date()
        line = _weather_line("weather tomorrow" if later else "weather", got.get("weather"), self.user)
        if not line:
            return Section()
        line = line.replace(f", {self.user}", "").replace(", 0 percent chance of rain", "")
        if later:
            line = line.replace("Tomorrow in", "In", 1)
        return Section(line, [line], "Weather")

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
            said.append(f"Your calendar is {_else(got['calendar'], 'clear')}.")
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
            said.append(f"{_else(got['due'])} is due at school in the next two days.")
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
            said.append(f"Your calendar is {_else(events, 'clear')}{'' if lessons is not None else ' ' + on}.")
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
            said.append(f"{_else(got['due'])} is due {on}.")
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
        found = sorted((r for r in got.get("reminders") or [] if now.timestamp() < r.at.timestamp() < end.timestamp()), key=lambda r: r.at.timestamp())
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
        lines = [f"{m['sender']}: {_short(m['subject'], 100) or 'no subject'}" for m in best[:8]]
        if any(m.get("gmail") for m in best):
            from .conversation import unkept

            source = lambda m: f"Gmail, {m['gmail']}" if m.get("gmail") else "Outlook"
            said = unkept(f"{_capital(_n(len(top), 'email'))} worth a look. " + ". ".join(
                f"{source(m)}. {m['sender']}, about {_short(m['subject'])}" for m in top))
            lines = [unkept(f"{source(m)}. {line}") for m, line in zip(best, lines)]
        elif any(m.get("source") == "Mail" for m in best):
            from .conversation import unkept

            return Section("In Mail, " + unkept(said), [unkept(line) for line in lines], "Mail")
        return Section(said, lines, "Email")

    def _reminders(self, got, now, focus) -> Section:
        end = datetime(focus.year, focus.month, focus.day) + timedelta(days=1)
        found = [r for r in got.get("reminders") or [] if r.kind == "reminder" and now.timestamp() < r.at.timestamp() < end.timestamp()]
        trip = self.trips.brief(focus) if self.trips and not corrections.quiet("briefing trips") and "reminders" in self.include else ""
        orders = self.orders.brief(focus) if self.orders and not corrections.quiet("briefing orders") and "reminders" in self.include else ""
        tracked = self.trackers.brief() if self.trackers and not corrections.quiet("briefing trackers") and "reminders" in self.include else ""
        if self.group_projects and not corrections.quiet("briefing group projects") and "reminders" in self.include:
            tracked = f"{tracked} {self.group_projects.brief()}".strip()
        if self.run_out and not corrections.quiet("briefing run out") and "reminders" in self.include:
            tracked = f"{tracked} {self.run_out.brief()}".strip()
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
        return corrections.without([timing.event_times(e, timing.local) for e in value
                                    if e["start"].timestamp() < end.timestamp() and e["end"].timestamp() > since.timestamp()])
    if name == "lessons":
        return value.get(focus)
    if name == "due":
        return corrections.without([{**x, "overdue": x["overdue"] or bool(x["due"] and x["due"] < now)} for x in value])
    if name == "tests":
        return corrections.without(value)
    return value


def _else(found, nothing: str = "Nothing") -> str:
    """"Nothing", or "Nothing else" where there is something he was told to leave out."""
    left = getattr(found, "left_out", 0)
    return ("otherwise clear" if nothing == "clear" else f"{nothing} else") if left else nothing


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
