"""Heads-ups: Jarvis speaks first, shortly before a calendar event and when schoolwork is nearly due
and not handed in, or there's a test the next day. No model calls.

Built not to nag. An event is mentioned once. Schoolwork is mentioned once, in the evening, with everything
due by the end of the next day and any test then in one go, and then once more two hours before it is due if it still isn't
in. Schoolwork waits while the user is away from the PC, has muted Jarvis's voice or is in a game, and is
never brought up late at night. Overdue work is left to the briefing.

Events come from classic Outlook. While it's open they are read every few minutes. If it has been closed for
hours Jarvis starts it in the background, with no window, and what he read is remembered for a day. Schoolwork comes from Toddle (toddle.py).
"""
from __future__ import annotations

import json
import re
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

from . import corrections
from .mac import IS_MAC
from . import clock
from .reminders import _SPAN, say_length, span, tidy

READ_EVENTS_EVERY = timedelta(minutes=3)
READ_AGAIN_AFTER_FAILING = timedelta(minutes=10)
EVENTS_KEPT = timedelta(hours=36)      # how far ahead the calendar is read
START_OUTLOOK_AFTER = timedelta(hours=4)  # with nothing read for this long, start it in the background
CALENDAR_TOO_OLD = timedelta(hours=24)  # after this long without Outlook, what was read isn't trusted
LAST_CALL = timedelta(hours=2)         # the second and last mention of a piece of schoolwork
TOO_LATE = timedelta(minutes=15)       # less than this before it's due, saying so doesn't help
SCHOOL_RETRY = timedelta(minutes=30)
SCHOOL_TRIES = 3
AFTER_BRIEFING = timedelta(hours=3)
AWAY_AFTER = 10 * 60                   # seconds without the mouse, keyboard or a request
ABOUT_THAT = timedelta(minutes=10)     # how long "stop reminding me about that" means the last one

_SCHOOL = r"(?:homework|school ?work|school|deadlines?|assignments?|due work|what'?s due|toddle)"
_EVENTS = r"(?:calendar events?|events?|meetings?|appointments?|calendar)"
_ALL = rf"(?:my |the |your |any |all |giving me |more |about )*(?:(?P<school>{_SCHOOL})|(?P<events>{_EVENTS}))?"
_NAME = r"(?:heads ?ups?|event warnings?)"


class HeadsUp:
    def __init__(self, outlook=None, due_items=None, tests=None, *, path: Path | None = None, user: str = "sir",
                 event_minutes: int = 10, events: bool = True, school: bool = True, school_time: str = "19:00",
                 quiet_from: str = "23:00", quiet_until: str = "07:00", now=clock.now,
                 away=lambda: False, muted=lambda: False, hold=lambda: False, briefed=lambda: None, phone=lambda: False):
        """outlook: has events(start, end, launch); due_items: a function returning toddle.due_items' list, or None.
        tests: the same for toddle.tests.
        away, muted, hold: true while the user isn't there, has muted Jarvis's voice, or is in a game.
        briefed: when the last daily briefing was given, or None. phone: whether they are away, but take alerts on their phone."""
        self.outlook, self.due_items, self.tests, self.path, self.user, self.now = outlook, due_items, tests, path, user, now
        self.away, self.muted, self.hold, self.briefed, self.phone = away, muted, hold, briefed, phone
        self.turn = lambda key, due: "now"  # else it may be for the user's other computer to say (shared.py)
        self.reserved = lambda: False  # the welcome has first choice when the user returns
        self._reporting = set()
        self.school_time, self.quiet_from, self.quiet_until = _clock(school_time), _clock(quiet_from), _clock(quiet_until)
        self.settings = {"events": events, "school": school, "minutes": event_minutes}
        self._by_voice: dict = {}        # the settings the user changed by talking; config.yaml decides the rest
        self.said: dict[str, str] = {}   # what has been mentioned -> when
        self.events: list[dict] = []     # the calendar as last read
        self.events_at: datetime | None = None
        self.watching: list[dict] = []   # schoolwork mentioned, for the last call
        self._next_school = self._next_start = datetime.min
        self._next_read = None
        self._tries = 0
        self._last: tuple[datetime, list[str]] | None = None  # the schoolwork last mentioned, and when
        self._lock = threading.RLock()
        self._load()

    @property
    def events(self):
        # This is a live list: a cancelled event can disappear even while
        # waiting to speak. Refresh its local readings without replacing it.
        for event, key, moment in self._moments:
            event[key] = clock.local(moment)
        return self._events

    @events.setter
    def events(self, events):
        self._moments = [(e, k, clock.fixed(e[k])) for e in events if not e.get("all_day")
                         for k in ("start", "end") if e.get(k)]
        self._events = events

    @property
    def events_at(self):
        return clock.local(self._read_at) if self._read_at else None

    @events_at.setter
    def events_at(self, at):
        self._read_at = clock.fixed(at) if at else None

    # ---------- what is remembered ----------
    def _load(self):
        try:
            d = json.loads(self.path.read_text(encoding="utf-8")) if self.path and self.path.exists() else {}
            self._by_voice = {k: v for k, v in d.get("settings", {}).items() if k in self.settings}
            self.settings.update(self._by_voice)
            self.said = dict(d.get("said", {}))
            self.events = [_dated(e, "start", "end") for e in d.get("events", [])]
            self.events_at = datetime.fromisoformat(d["events_at"]) if d.get("events_at") else None
            self.watching = [_dated(i, "due") for i in d.get("watching", [])]
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as e:
            print(f"(heads-ups: starting afresh, {self.path.name} couldn't be read: {e})")
            self.said, self.events, self.events_at, self.watching = {}, [], None, []

    def _save(self):
        old = (self.now() - timedelta(days=14)).isoformat()
        self.said = {k: at for k, at in self.said.items() if at > old}
        if not self.path:
            return
        d = {"settings": self._by_voice, "said": self.said, "events": [clock.event_times(e, clock.fixed) for e in self.events],
             "events_at": self._read_at, "watching": self.watching}
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            new = self.path.with_suffix(".tmp")
            new.write_text(json.dumps(d, default=lambda x: x.isoformat()), encoding="utf-8")
            new.replace(self.path)
        except OSError as e:
            print(f"(heads-ups couldn't be saved: {e})")

    def _mark(self, keys):
        with self._lock:
            self.said.update(dict.fromkeys(keys, self.now().isoformat()))
            self._save()

    def welcomed(self, keys):
        self._mark([*keys, *(f"last {key}" for key in keys if key.startswith("work "))])

    def take_in(self, said: dict[str, str]):
        """What the other computer has mentioned."""
        with self._lock:
            self.said.update(said)
            self._save()

    # ---------- events ----------
    def _read_calendar(self):
        now = self.now()
        if not self.outlook or not getattr(self.outlook, "has_calendar", True) or self._next_read and now.timestamp() < self._next_read.timestamp():
            return
        self._next_read = clock.fixed(now, READ_EVENTS_EVERY)
        try:
            found = self.outlook.events(now, now + EVENTS_KEPT, launch=False)
            if found is None and now >= self._next_start and not self.hold() and not _new_outlook() \
                    and (self.events_at is None or clock.elapsed(now, self._read_at) > START_OUTLOOK_AFTER):
                self._next_start = now + START_OUTLOOK_AFTER
                found = self.outlook.events(now, now + EVENTS_KEPT, launch=True)
        except Exception as e:  # busy or closing: what was read before still stands
            print(f"[headsup] calendar: {e}")
            self._next_read = clock.fixed(now, READ_AGAIN_AFTER_FAILING)
            return
        if found is None:  # Outlook isn't open
            return
        found = [e for e in found if not re.match(r"cancell?ed\b", e.get("subject") or "", re.I)]
        with self._lock:
            if self.events_at and clock.elapsed(now, self._read_at) < 2 * READ_EVENTS_EVERY:
                # One put in or moved just now, for a few minutes' time, is no news to whoever did it.
                known = {_event_key(e) for e in self.events}
                self._mark([_event_key(e) for e in found if _event_key(e) not in known
                            and clock.elapsed(e["start"], now) <= timedelta(minutes=self.settings["minutes"])])
            self.events, self.events_at = found, now
            self._save()

    def event_line(self) -> str | None:
        """What to say about events starting soon, or None. Each is returned once."""
        if not self.settings["events"] or corrections.quiet("events"):
            return None
        self._read_calendar()
        now, lead = self.now(), timedelta(minutes=self.settings["minutes"])
        if self.events_at is None or clock.elapsed(now, self._read_at) > CALENDAR_TOO_OLD:
            return None
        soon = [e for e in self.events if not e.get("all_day") and timedelta() < clock.elapsed(e["start"], now) <= lead
                and _event_key(e) not in self.said and not corrections.leaves_out(e.get("subject") or "") and self.turn(_event_key(e), clock.local(clock.fixed(e["start"], -lead))) == "now"]
        with self._lock:
            soon = [e for e in soon if _event_key(e) not in self.said and _event_key(e) not in self._reporting]
            if soon and self.reserved():  # don't lose one that starts before the next look
                soon = [e for e in soon if clock.elapsed(e["start"], now) <= timedelta(seconds=30)]
            if soon:
                self._mark([_event_key(e) for e in soon])
        if not soon:
            return None
        by_start: dict[datetime, list[str]] = {}
        for e in soon:
            by_start.setdefault(clock.fixed(e["start"]), []).append((e.get("subject") or "something").strip() + _place(e.get("location")))
        parts = [f"{_list(names)} {'starts' if len(names) == 1 else 'start'} {_in(clock.elapsed(at, now))}"
                 for at, names in sorted(by_start.items())]
        return f"A heads-up, {self.user}: {_list(parts)}."

    # ---------- schoolwork ----------
    def _quiet(self, now: datetime) -> bool:
        t, a, b = now.time(), self.quiet_from, self.quiet_until
        return a <= t or t < b if a > b else a <= t < b

    def _not_now(self) -> bool:
        return self.reserved() or self.hold() or ((self.away() or self.muted()) and not self.phone())

    def _due(self) -> list[dict] | None:
        """Schoolwork not handed in, due by the end of tomorrow; None if Toddle can't say just now."""
        now = self.now()
        try:
            items = self.due_items()
        except Exception as e:
            print(f"[headsup] schoolwork: {e}")
            self._next_school = now + SCHOOL_RETRY
            self._tries += 1
            return None
        self._tries = 0
        return [i for i in items if i.get("due") and not i.get("overdue") and i["due"] > now
                and i["due"].date() <= now.date() + timedelta(days=1) and not corrections.leaves_out(_work(i))]

    def _tests_tomorrow(self) -> str:
        """ "You have a test tomorrow: Chemistry, Unit 4." or ""."""
        tomorrow = self.now().date() + timedelta(days=1)
        try:
            found = [_work(t) for t in (self.tests() if self.tests else [])
                     if t.get("when") and (t["when"].date() if isinstance(t["when"], datetime) else t["when"]) == tomorrow and not corrections.leaves_out(_work(t))]
        except Exception as e:
            print(f"[headsup] tests: {e}")
            return ""
        return f"You have {'a test' if len(found) == 1 else f'{len(found)} tests'} tomorrow: {'; '.join(found[:3])}." if found else ""

    def school_line(self) -> str | None:
        """What to say about schoolwork, or None. Slow when it asks Toddle, so call it on its own thread."""
        now = self.now()
        if not (self.settings["school"] and self.due_items) or corrections.quiet("schoolwork") or self._quiet(now) or now < self._next_school:
            return None
        evening = f"evening {now:%Y-%m-%d}"
        first = now.time() >= self.school_time and evening not in self.said and self.turn(evening, datetime.combine(now.date(), self.school_time)) == "now"
        last = [i for i in self.watching if f"last {_work_key(i)}" not in self.said
                and TOO_LATE < i["due"] - now <= LAST_CALL and self.turn(f"last {_work_key(i)}", i["due"] - LAST_CALL) == "now"]
        if not (first or last) or self._not_now():
            return None
        briefed = self.briefed()
        if first and not last and briefed and now - briefed < AFTER_BRIEFING:
            return None  # he has just been told
        due = self._due()
        if due is None:
            if self._tries >= SCHOOL_TRIES:  # signed out, or Toddle is down: leave it for today
                self._tries = 0
                self._mark([evening] * first + [f"last {_work_key(i)}" for i in last])
            return None
        tests = self._tests_tomorrow() if first else ""
        if self._not_now():
            return None  # Toddle took a while, and a game or the mute button came first; asked again later
        still = {_work_key(i) for i in due}
        with self._lock:
            if self._reporting.intersection(still):
                return None
            again = [i for i in last if _work_key(i) in still and f"last {_work_key(i)}" not in self.said]
            new = [i for i in due if first and _work_key(i) not in self.said]
            say = again + [i for i in new if _work_key(i) not in {_work_key(a) for a in again}]
            keys = [_work_key(i) for i in say]
            self.watching = [i for i in self.watching if i["due"] > now] + \
                [i for i in new if i["due"] - now > LAST_CALL + timedelta(hours=1)]
            self._mark(keys + [f"last {_work_key(i)}" for i in last] + [evening] * first)
            self._last = (now, keys) if say else self._last
        if not say:
            return f"A heads-up, {self.user}: {tests[0].lower()}{tests[1:]}" if tests else None
        return f"{self._school_words(say, now)} {tests}".strip()

    def _school_words(self, items: list[dict], now: datetime) -> str:
        items = sorted(items, key=lambda i: i["due"])
        if len(items) == 1:
            return f"A heads-up, {self.user}: {_work(items[0])} is due {_due_when(items[0]['due'], now)}, and it isn't handed in yet."
        listed = [f"{_work(i)}, {_due_when(i['due'], now)}" for i in items[:3]]
        more = len(items) - 3
        return (f"A heads-up, {self.user}: {len(items)} things are due soon and not handed in. " + "; ".join(listed)
                + (f"; and {more} more." if more > 0 else "."))

    # ---------- changing them by voice ----------
    def _set(self, **kw):
        with self._lock:
            self.settings.update(kw)
            self._by_voice.update(kw)
            self._save()

    def handle(self, text: str) -> str | None:
        """What to say if `text` is about heads-ups (on, off, how early, "not that again"), else None."""
        t = tidy(text)
        m = re.fullmatch(rf"(?:stop|no more|turn off|switch off|disable|cancel) {_ALL} ?{_NAME}(?: (?:for|about|before) {_ALL.replace('?P<school>', '?P<s2>').replace('?P<events>', '?P<e2>')})?", t)
        off = m or re.fullmatch(rf"(?:stop|quit|don't) (?:remind(?:ing)?|warn(?:ing)?|tell(?:ing)?|nag(?:ging)?|bug(?:ging)?) me "
                                rf"(?:about|before) (?:my |the |any )?(?:(?P<school>{_SCHOOL})|(?P<events>{_EVENTS}))(?: any ?more)?", t)
        if off:
            return self._switch(off, False)
        on = re.fullmatch(rf"(?:turn on|switch on|turn back on|start|enable|resume|give me) {_ALL} ?{_NAME}(?: again)?"
                          rf"(?: (?:for|about|before) {_ALL.replace('?P<school>', '?P<s2>').replace('?P<events>', '?P<e2>')})?(?: again)?", t) \
            or re.fullmatch(rf"turn {_ALL} ?{_NAME} (?:back )?on(?: again)?", t)
        if on:
            return self._switch(on, True)
        m = re.fullmatch(rf"turn {_ALL} ?{_NAME} (?:back )?off", t)
        if m:
            return self._switch(m, False)
        m = re.fullmatch(rf"(?:warn me|remind me|tell me|give me an? {_NAME}|give me) (?P<span>{_SPAN})(?:'s?)?(?: (?:warning|notice|{_NAME}))? "
                         rf"before (?:my |every |each |all |all my |any )?(?:calendar )?(?:events|meetings|appointments|(?<=every )\w+|(?<=each )\w+)", t)
        if m:
            minutes = round(span(m["span"]).total_seconds() / 60)
            if not 1 <= minutes <= 180:
                return f"I can do anything from a minute to three hours, {self.user}."
            self._set(minutes=minutes, events=True)
            return f"I'll speak up {say_length(timedelta(minutes=minutes))} before each event, {self.user}."
        if re.fullmatch(r"(?:stop|don't|do not|no need to) (?:remind(?:ing)?|warn(?:ing)?|tell(?:ing)?|nag(?:ging)?) me"
                        r"(?: about)? (?:that|this|it|that one|those)(?: again| any ?more)?", t):
            if self._last and self.now() - self._last[0] < ABOUT_THAT:
                self._mark([f"last {k}" for k in self._last[1]])
                return f"I won't bring it up again, {self.user}."
            return None
        if re.fullmatch(rf"(?:are |what |which |do i have |have i got |what are )?(?:my |your |the |any )?{_NAME}(?: are| do you (?:have|give me)| do i have)?(?: turned| switched)?(?: on| off| set)?", t) \
                and re.match(r"are |what |which |do |have ", t):
            return self._status()
        return None

    def _switch(self, m: re.Match, on: bool) -> str:
        g = m.groupdict()
        school, events = bool(g.get("school") or g.get("s2")), bool(g.get("events") or g.get("e2"))
        if not school and not events:
            school = events = True
        self._set(**({"school": on} if school else {}), **({"events": on} if events else {}))
        which = "events and schoolwork" if school and events else "schoolwork" if school else "events"
        return f"I'll give you a heads-up about {which}, {self.user}." if on else \
            f"No more heads-ups about {which}, {self.user}."

    def _status(self) -> str:
        parts = []
        if self.settings["events"]:
            parts.append(f"{say_length(timedelta(minutes=self.settings['minutes']))} before each calendar event")
        if self.settings["school"] and self.due_items:
            parts.append("in the evening about tests and schoolwork that isn't handed in")
        return f"I speak up {' and '.join(parts)}, {self.user}." if parts else f"Heads-ups are off, {self.user}."

    # ---------- running ----------
    def run(self, announce, every: float = 20):
        """Call announce(text, why=...) as each one comes up, for ever, on two threads of its own
        (Toddle can take a while, and an event can't wait for it)."""
        def loop(line, why, more):
            while True:
                try:
                    text = line()
                    if text:
                        announce(text, why=why, **more)
                except Exception as e:
                    print(f"[headsup] {e.__class__.__name__}: {e}")
                time.sleep(every)
        for args in ((self.event_line, "a calendar event is about to start", {"lasts": 60 * max(5, self.settings["minutes"])}),
                     (self.school_line, "schoolwork is due soon", {"keep": True})):
            threading.Thread(target=loop, args=args, name="headsup", daemon=True).start()


# ---------- words ----------
def _clock(said) -> "datetime.time":
    """ "19:00" -> 19:00. YAML reads an unquoted 19:00 as 1140 (minutes), so that works too."""
    if isinstance(said, int):
        return (datetime.min + timedelta(minutes=said % 1440)).time()
    return datetime.strptime(str(said).strip(), "%H:%M").time()


def _dated(d: dict, *keys) -> dict:
    return {k: datetime.fromisoformat(v) if k in keys and v else v for k, v in d.items()}


def _event_key(e: dict) -> str:  # with its start, so an event that has been moved is mentioned again
    return f"event {e.get('subject') or e.get('id')} {int(e['start'].timestamp() // 60)}"


def _work_key(i: dict) -> str:
    return f"work {i.get('id') or i.get('title')} {i['due']:%Y-%m-%dT%H:%M}"


def _list(names: list[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _in(left: timedelta) -> str:
    minutes = round(left.total_seconds() / 60)
    return "now" if minutes < 1 else f"in {say_length(timedelta(minutes=minutes))}"


def _place(location) -> str:
    place = (location or "").strip()
    if not place or len(place) > 40 or re.search(r"https?:|www\.|[;\n]", place):
        return ""
    return " on Teams" if "teams" in place.lower() else f", {place}," if re.match(r"(at|in|on) ", place, re.I) else f" at {place}"


def _work(i: dict) -> str:
    title, subject = (i.get("title") or "a piece of work").strip().rstrip("."), (i.get("subject") or "").strip()
    return f"{subject}, {title}" if subject and subject.lower() not in title.lower() else title


def _due_when(due: datetime, now: datetime) -> str:
    day = "today" if due.date() == now.date() else "tomorrow"
    if (due.hour, due.minute) == (0, 0):
        return day
    clock = due.strftime("%I:%M %p").lstrip("0").replace(":00 ", " ")
    return f"{'tonight' if day == 'today' and due.hour >= 18 else day} at {clock}"


def _new_outlook() -> bool:
    """Is the New Outlook switch on? Starting Outlook would then open that one's window, which is no use here."""
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Office\16.0\Outlook\Preferences") as k:
            return bool(winreg.QueryValueEx(k, "UseNewOutlook")[0])
    except (ImportError, OSError):
        return False


def idle_seconds(unknown=0.0) -> float:
    """How long since someone here used the mouse or keyboard, which their phone can do from anywhere (phone_remote.py)."""
    from . import own_hand

    idle = input_seconds(unknown)
    return own_hand.since_a_hand(idle) if isinstance(idle, (int, float)) else idle


def input_seconds(unknown=0.0) -> float:
    """How long since the mouse or keyboard was used, by whatever it was. A return needs to distinguish unknown from just used."""
    try:
        if IS_MAC:
            from .mac.native import idle_seconds as on_a_mac

            return on_a_mac()
        import ctypes

        class LastInput(ctypes.Structure):
            _fields_ = [("size", ctypes.c_uint), ("tick", ctypes.c_uint)]
        info = LastInput(ctypes.sizeof(LastInput), 0)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            return unknown
        return ((ctypes.windll.kernel32.GetTickCount() - info.tick) & 0xFFFFFFFF) / 1000
    except Exception:
        return unknown


def make_headsup(cfg, brain, *, muted=lambda: False, last_request=lambda: 0.0, phone=lambda: False) -> HeadsUp | None:
    """From config.yaml's `headsup:` section; on when it's missing, None when switched off."""
    c = cfg.raw.get("headsup") or {}
    if not c.get("enabled", True):
        return None

    def due_items():
        from .toddle import due_items as due

        return due(cfg, days=1)

    def tests():
        from .toddle import tests as coming

        return coming(cfg, days=2)
    try:
        import importlib.util

        toddle = importlib.util.find_spec("jarvis.toddle") is not None
    except (ImportError, ValueError):
        toddle = False

    def away() -> bool:
        return min(idle_seconds(), time.time() - last_request()) > AWAY_AFTER

    def hold() -> bool:
        try:
            from .gaming import holding  # game mode
        except ImportError:
            return False
        return holding()

    return HeadsUp(getattr(brain.actions, "outlook", None), due_items if toddle else None, tests if toddle else None,
                   path=cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_headsup.json",
                   user=cfg.raw.get("user_name", "sir"), event_minutes=int(c.get("event_minutes", 10)),
                   events=bool(c.get("events", True)), school=bool(c.get("schoolwork", True)),
                   school_time=c.get("schoolwork_at", "19:00"), quiet_from=c.get("quiet_from", "23:00"),
                   quiet_until=c.get("quiet_until", "07:00"), away=away,
                   muted=muted, hold=hold, briefed=lambda: getattr(brain, "briefed_at", None), phone=phone)
