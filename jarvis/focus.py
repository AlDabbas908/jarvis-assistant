"""Study sessions: "start a 45 minute chemistry session", "take a break", "how long did I study this week?".

A session is stretches of work with breaks between, all inside the time asked for. Each stretch ends
through reminders.py, so it is announced, shown on the HUD and survives a restart like any timer. If a
game is opened while you should be working, Jarvis says so. Time worked is kept by subject in a file on
this PC, and only time Jarvis was there for is counted. None of it needs a model call.
"""
from __future__ import annotations

import json
import re
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from .reminders import _CLOCK, _NUM, _SPAN, _UNIT, Reminder, span, tidy, when

LONGEST = timedelta(hours=8)
AWAY = timedelta(minutes=2)  # not running for this long means Jarvis was closed or the PC asleep
MOST_NUDGES = 3              # in one stretch of work, then he lets it go
CHECK_SECONDS = 20
KIND = "focus"               # of the Reminder that ends each stretch

_SUBJECTS = {  # as said -> as kept, so "chem", "chemistry" and "chemistry HL" add up together
    "chemistry": "Chemistry", "chem": "Chemistry", "physics": "Physics", "biology": "Biology", "bio": "Biology",
    "maths": "Maths", "math": "Maths", "mathematics": "Maths", "economics": "Economics", "econ": "Economics",
    "computer science": "Computer Science", "comp sci": "Computer Science", "cs": "Computer Science",
    "business": "Business", "business management": "Business", "english": "English", "arabic": "Arabic",
    "french": "French", "spanish": "Spanish", "history": "History", "geography": "Geography",
    "psychology": "Psychology", "psych": "Psychology", "global politics": "Global Politics",
    "design technology": "Design Technology", "dt": "Design Technology", "visual arts": "Visual Arts",
    "tok": "TOK", "theory of knowledge": "TOK", "ee": "Extended Essay", "extended essay": "Extended Essay",
}
_CAPITALS = {"ia", "ee", "tok", "sat", "ib", "io", "act", "ielts"}
# In a "subject", these mean something other than studying was asked for.
_NOT_A_SUBJECT = re.compile(
    r"\b(gam(e|es|ing)|play(ing)?|new|this|that|it|with|without|at|in|on|to|by|from|about|before|after|and then|today|"
    r"tonight|tomorrow|later|next|every|\w+day|morning|afternoon|evening|week|session|timer|alarm|reminder|recording|"
    r"meeting|call|chrome|app|how|what|why|when|me|you)\b")
_LEVEL = re.compile(r"\b(hl|sl|higher level|standard level|aa|ai)\b")

_WANT = r"(?:(?:i want to|i'd like to|i wanna|i need to|i'm going to|i'm gonna|let's|let us|help me|time to) )"
_VERB = r"(?:start|begin|do|have|set up|set|run|give me|make|i want|i'd like|i need|time for)"
_ART = r"(?:(?:a|an|my|the|another|some) )?"
_KIND = r"(?:study|studying|focus|focused|revision|homework|deep work)"
_STUDY = r"(?:study|studying|revise|revising|focus|focusing)"
_THE = r"(?: (?:the|my|this|that|our))?"
_SESSION = rf"(?:(?: [\w ]+?)? session| {_KIND}| studies)"
_PERIOD = r"(today|yesterday|this week|last week|this month|last month|altogether|in total|overall|so far)"


@dataclass
class Start:
    subject: str                # "" for just studying
    length: timedelta | None    # None: the usual
    breaks: timedelta | None    # None: the usual, zero: none


def spent(seconds: float) -> str:
    """ "1 hour and 15 minutes"."""
    minutes = round(seconds / 60)
    if minutes < 1:
        return "less than a minute"
    parts = [(minutes // 60, "hour"), (minutes % 60, "minute")]
    return " and ".join(f"{n} {u}{'' if n == 1 else 's'}" for n, u in parts if n)


def _of(seconds: float, subject: str) -> str:
    return f"{spent(seconds)} of {subject or 'general study'}"


def _upper(s: str) -> str:
    return s[0].upper() + s[1:]


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


def _clock(at: datetime) -> str:
    return at.strftime("%I:%M %p").lstrip("0").replace(":00 ", " ")


def subject_name(said: str) -> tuple[str, bool]:
    """The subject to keep time under, and whether it is a school subject we know."""
    s = re.sub(r"^((my|the|some|for|up on|a bit of) )+", "", said.strip())
    s = re.sub(r"\s+", " ", _LEVEL.sub(" ", s)).strip()
    if s in _SUBJECTS:
        return _SUBJECTS[s], True
    for name in sorted(_SUBJECTS, key=len, reverse=True):  # "chem ia" -> "Chemistry IA"
        rest = s[len(name) + 1:]
        if s.startswith(name + " ") and len(rest.split()) <= 2 and not _NOT_A_SUBJECT.search(rest):
            return f"{_SUBJECTS[name]} {_titled(rest)}", True
    return _titled(s), False


def _titled(s: str) -> str:
    return " ".join(w.upper() if w in _CAPITALS else w.capitalize() for w in s.split())


def parse_start(text: str, now: datetime) -> Start | None:
    """What session `text` asks for, or None if it doesn't ask for one."""
    t = " " + tidy(re.sub(r"\b(until|till?|til)\b", "until at", text, flags=re.I))
    t = t.replace("half hour", "half an hour")
    t = re.sub(rf" ({_NUM}) and a half (hours?)", r" \1 \2 and a half", t)
    pomodoro = re.search(r" pomodoro(?: session)?\b", t)
    if pomodoro:
        t = t.replace(pomodoro[0], " focus session")
    breaks = None
    m = re.search(rf" (?:with(?: an?| some)? )(?P<each>{_SPAN}) breaks?(?: in between)?$|"
                  r" (?P<none>(?:with )?no breaks|without (?:any |a )?breaks?)$| with breaks$", t)
    if m:
        breaks = timedelta(0) if m["none"] else span(m["each"]) if m["each"] else None
        t = t[:m.start()]
    length = None
    m = re.search(rf" until (at {_CLOCK})$", t)
    if m:
        ends = when(m[1], now)
        if not ends:
            return None
        length, t = ends - now, t[:m.start()]
    else:
        m = re.search(rf"(?: for| of)?(?: an?| another| the next)? (?P<span>{_SPAN})(?: long)?(?= |$)", t)
        if m:
            length, t = span(m["span"]), t[:m.start()] + t[m.end():]
    t = t.strip()
    if pomodoro and length is None:
        length, breaks = timedelta(minutes=25), timedelta(0)
    if length is not None and not timedelta(minutes=1) <= length <= LONGEST:
        return None

    m = re.fullmatch(rf"(?P<verb>{_WANT}?{_VERB} )?{_ART}(?P<a>(?:[\w ]+? )??)(?P<kind>{_KIND} )?session"
                     rf"(?:(?P<link> (?:on|for|of|in))? (?P<b>[\w ]+))?", t)
    must_know = bool(m and m["b"] and not m["link"])
    if m:
        if not m["verb"] and length is None:
            return None
        said, asked = f"{m['a'] or ''} {m['b'] or ''}".strip(), bool(m["kind"])
        if not said and not asked and length is None:
            return None  # "start a session"
    else:
        m = re.fullmatch(rf"(?P<want>(?:{_WANT}|start |begin )*){_STUDY}(?: (?:on|for))?(?: (?P<b>[\w ]+))?", t)
        if m and (length is not None or re.search(r"(let's|let us|start|begin) $", m["want"])):
            said, asked = m["b"] or "", True
        else:  # "let's do an hour of chemistry"
            m = re.fullmatch(rf"{_WANT}do (?:of )?(?P<b>[\w ]+)", t) if length is not None else None
            if not m:
                return None
            said, must_know = m["b"], True
    if not said:
        return Start("", length, breaks)
    subject, known = subject_name(said)
    if not known and (must_know or not asked or len(subject.split()) > 3 or _NOT_A_SUBJECT.search(said)):
        return None
    return Start(subject, length, breaks)


class Focus:
    def __init__(self, path: Path | None, reminders, *, user: str = "sir", now=datetime.now, game=None,
                 minutes: float = 45, break_minutes: float = 10, longest_stretch: float = 50,
                 week_starts: str = "sunday", nudge: bool = True, nudge_minutes: float = 5):
        """game() names the game that is running, or None."""
        self.path, self.reminders, self.user, self.now = path, reminders, user, now
        self.game = game or running_game
        self.minutes, self.break_minutes, self.longest_stretch = minutes, break_minutes, longest_stretch
        days = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
        self.first_day = days.index(week_starts.lower()) if week_starts.lower() in days else 6
        self.nudge, self.nudge_every = nudge, timedelta(minutes=nudge_minutes)
        self._lock = threading.RLock()
        self._saved = 0.0
        self._quiet()
        # The running session: subject, stages still to do as [kind, seconds] with the present one
        # first, when that began and ends, seconds left if paused, seconds worked, and when Jarvis
        # was last seen running.
        self.current: dict | None = None
        self.log: list[dict] = []  # time worked: subject, start, seconds
        self._load()
        reminders.speak[KIND] = self._due
        self._sync()

    # ---------- keeping it ----------
    def _load(self):
        if not self.path or not self.path.exists():
            return
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            log = [{"subject": str(e["subject"]), "start": datetime.fromisoformat(e["start"]).isoformat(),
                    "seconds": float(e["seconds"])} for e in d["log"]]
            c = d.get("current")
            if c:
                [datetime.fromisoformat(c[k]) for k in ("began", "ends", "seen")]
                c["stages"][0][1], c["subject"], c["left"], c["worked"]
            self.log, self.current = log, c
        except (OSError, ValueError, TypeError, KeyError, IndexError) as e:
            print(f"(study sessions couldn't be read: {e})")
            try:  # keep it: it may be weeks of hours
                self.path.replace(self.path.with_name(self.path.name + ".bad"))
            except OSError:
                pass

    def _save(self):
        self._saved = time.monotonic()
        if self.path:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                new = self.path.with_name(self.path.name + ".new")
                new.write_text(json.dumps({"current": self.current, "log": self.log}), encoding="utf-8")
                new.replace(self.path)
            except OSError as e:
                print(f"(study sessions couldn't be saved: {e})")

    def _sync(self):
        """Have the reminders end the present stage, and nothing else of ours."""
        c = self.current
        want = [] if not c or c["left"] is not None else [
            Reminder(c["ends"], KIND, "break" if self.phase == "break" else c["subject"] or "study session")]
        if [r for r in self.reminders.items if r.kind == KIND] != want:
            self.reminders.replace(KIND, want)

    # ---------- the running session ----------
    @property
    def phase(self) -> str:
        """work, break, or "" when there's no session."""
        return self.current["stages"][0][0] if self.current else ""

    def _begin(self, at: datetime):
        c = self.current
        c.update(began=at.isoformat(), ends=(at + timedelta(seconds=c["stages"][0][1])).isoformat(), left=None)
        self._quiet()

    def _quiet(self):
        """Start afresh with the nudges."""
        self._nudges, self._nudged, self._seen_game = 0, None, None

    def _left(self) -> float:
        c = self.current
        return c["left"] if c["left"] is not None else max(0.0, (datetime.fromisoformat(c["ends"]) - self.now()).total_seconds())

    def _so_far(self, until: datetime | None = None) -> float:
        """Seconds of the present stretch of work not yet in the log."""
        c = self.current
        if not c or self.phase != "work" or c["left"] is not None:
            return 0.0
        until = min(until or self.now(), datetime.fromisoformat(c["ends"]))
        return max(0.0, (until - datetime.fromisoformat(c["began"])).total_seconds())

    def _count(self, until: datetime | None = None):
        seconds = self._so_far(until)
        if seconds > 0:
            self.log.append({"subject": self.current["subject"], "start": self.current["began"], "seconds": seconds})
            self.current["worked"] += seconds

    def _stages(self, length: timedelta, rest: timedelta, asked: bool) -> list[list]:
        """Work and breaks that fit in `length`, no stretch of work longer than it should be.
        asked: the user wants breaks, so even a shorter session gets one."""
        total, gap = length.total_seconds(), rest.total_seconds()
        n = 1
        longest = 60 * (min(self.longest_stretch, 30) if asked else self.longest_stretch)
        while gap and (total - (n - 1) * gap) / n > longest and (total - n * gap) / (n + 1) >= 600:
            n += 1
        if n == 1:
            return [["work", total]]
        work = total - (n - 1) * gap
        each = work / n // 60 * 60  # whole minutes, and the odd ones at the end
        stages = []
        for _ in range(n - 1):
            stages += [["work", each], ["break", gap]]
        return [*stages, ["work", work - (n - 1) * each]]

    def start(self, subject: str = "", length: timedelta | None = None, breaks: timedelta | None = None) -> str:
        with self._lock:
            before = f"{self._stop()} " if self.current else ""
            now = self.now()
            length = length or timedelta(minutes=self.minutes)
            rest = timedelta(minutes=self.break_minutes) if breaks is None else breaks
            self.current = {"subject": subject, "stages": self._stages(length, rest, breaks is not None), "worked": 0.0, "seen": now.isoformat(),
                            "muted": False}
            self._begin(now)
            self._save()
            self._sync()
            n = sum(kind == "break" for kind, _ in self.current["stages"])
            if n:
                count = {1: "one", 2: "two", 3: "three"}.get(n, n)
                before += f"{_of(length.total_seconds(), subject)}, with {count} {round(rest.total_seconds() / 60)} minute break{'s' * (n > 1)}, starting now."
            else:
                before += f"{_of(length.total_seconds(), subject)}, starting now."
            return f"{before} You'll be done at {_clock(now + length)}."

    def _stop(self, until: datetime | None = None) -> str:
        self._count(until)
        c, self.current = self.current, None
        self._save()
        self._sync()
        return f"Session over: {_of(c['worked'], c['subject'])}." if c["worked"] >= 30 else "Session cancelled."

    def _due(self, r: Reminder) -> str:
        """A stage has run out: what to say, having moved on to the next. "" if it was called off."""
        with self._lock:
            c, now = self.current, self.now()
            if not c or c["left"] is not None or r.due != c["ends"]:
                return ""
            seen, ended = datetime.fromisoformat(c["seen"]), datetime.fromisoformat(c["ends"])
            name = c["subject"] or "study"
            if now - max(seen, datetime.fromisoformat(c["began"])) > AWAY and now - ended > AWAY:
                self._stop(until=seen)
                return (f"While I was away, {self.user}, your {name} session ran out. "
                        f"I counted {spent(c['worked'])}, up to when I was last here.")
            if len(c["stages"]) == 1:
                self._stop()
                worked, subject = c["worked"], c["subject"]
                week = sum(e["seconds"] for e in self._between("this week") if e["subject"] == subject)
                more = f" That makes {spent(week)} this week." if week - worked >= 60 else ""
                return f"That's time, {self.user}. {_of(worked, subject)} done.{more}"
            self._count()
            was = c["stages"].pop(0)[0]
            self._begin(ended if now - ended < AWAY else now)
            self._save()
            self._sync()
            length = spent(c["stages"][0][1])
            if self.phase == "break":
                return f"Time for a break, {self.user}. Back in {length}."
            back = f"Back to {name}" if was == "break" else f"On with {name}"
            return f"Break's over, {self.user}. {back} for {length}."

    def check(self) -> str | None:
        """Call often. Notes that Jarvis is running, and returns a nudge if a game is open."""
        with self._lock:
            c, now = self.current, self.now()
            if not c:
                return None
            if now < datetime.fromisoformat(c["ends"]) or now - datetime.fromisoformat(c["seen"]) < AWAY:
                c["seen"] = now.isoformat()
                if self.now is not datetime.now or time.monotonic() - self._saved > 55:
                    self._save()
            if not self.nudge or c.get("muted") or self.phase != "work" or c["left"] is not None:
                return None
        game = self.game()  # looks through every program running, so not while holding the lock
        with self._lock:
            if self.current is not c or self.phase != "work" or c["left"] is not None or c.get("muted"):
                return None
            opened, self._seen_game = game != self._seen_game, game
            if not game or self._nudges >= MOST_NUDGES:
                return None
            if not opened and self._nudged and now - self._nudged < self.nudge_every:
                return None
            self._nudges, self._nudged = self._nudges + 1, now
            name, left = c["subject"] or "your study session", spent(self._left())
            if self._nudges == 1:
                return f"{game} is open, {self.user}, and there's {left} of {name} to go. It will keep until you're done."
            return f"{game} is still open, {self.user}. {_upper(left)} of {name} left."

    def run(self, announce):
        """Keep an eye on things for ever (on its own thread), calling announce(text) with any nudge."""
        while True:
            try:
                said = self.check()
                if said:
                    announce(said)
            except Exception as e:
                print(f"[study] {e.__class__.__name__}: {e}")
            time.sleep(CHECK_SECONDS)

    # ---------- talking about it ----------
    def handle(self, text: str) -> str | None:
        """What to say if `text` starts, changes or asks about study sessions, else None."""
        with self._lock:
            t = tidy(text)
            wanted = parse_start(text, self.now())
            if wanted and not re.match(r"(stop|end|finish|pause|resume) ", t):
                return self.start(wanted.subject, wanted.length, wanted.breaks)
            return self._control(t) or self._report(t)

    def _control(self, t: str) -> str | None:
        c = self.current
        if re.fullmatch(rf"(?:stop|end|finish|cancel|quit|close){_THE}{_SESSION}(?: early)?|"
                        rf"(?:i'm |i am |we're )?(?:done|finished|stop)(?: with)?{_THE}(?: {_STUDY}|{_SESSION})(?: for (?:today|now))?", t):
            name = re.search(r"(?:the|my|this|that|our) ([\w ]+?) session", t)
            if name and not c and not subject_name(name[1])[1] and not re.fullmatch(_KIND, name[1]):
                return None  # some other kind of session
            return self._stop() if c else f"There's no study session running, {self.user}."
        if not c:
            return None
        paused, on_break = c["left"] is not None, self.phase == "break"
        name = "your break" if on_break else c["subject"] or "your session"
        if re.fullmatch(rf"(?:pause|hold|freeze){_THE}{_SESSION}", t):
            if not paused:
                left = self._left()
                self._count()
                c["left"] = c["stages"][0][1] = left
                self._save()
                self._sync()
            return f"Paused, {self.user}, with {spent(c['left'])} left of {name}. Say resume the session when you're ready."
        back = re.fullmatch(rf"(?:resume|unpause|continue|carry on with|restart){_THE}{_SESSION}|"
                            rf"(?:let's get |get |i'm )?back(?: to| at)?(?: work| it| {_STUDY})?|(?:resume|continue) {_STUDY}", t)
        to = re.fullmatch(r"(?:(?:let's get|get|i'm|let's go) )?back to ([\w ]+)", t)
        back = back or (to and c["subject"] and subject_name(to[1])[0] == c["subject"])
        if back and paused:
            self._begin(self.now())
            self._save()
            self._sync()
            return f"Resumed. {spent(self._left()).capitalize()} left of {name}."
        if on_break and (back or re.fullmatch(rf"(?:skip|end|stop|finish|cancel){_THE} break|(?:the )?break(?:'s| is) over", t)):
            c["stages"].pop(0)
            self._begin(self.now())
            self._save()
            self._sync()
            return f"Back to {c['subject'] or 'work'}, then. {spent(self._left()).capitalize()} to go."
        m = re.fullmatch(rf"(?:i need |i want |let's |can i |let me )?(?:take|have|give me|start|i need|get)? ?(?:an? )?(?:(?P<span>{_SPAN}) |quick |short |little )?break(?: for (?P<span2>{_SPAN}))?(?: now)?", t)
        if m:
            if on_break:
                return f"You're on one, {self.user}. {spent(self._left()).capitalize()} left."
            said = m["span"] or m["span2"]
            rest = span(said).total_seconds() if said else self.break_minutes * 60
            left = self._left()
            self._count()
            c["stages"][:1] = [["break", rest], ["work", left]]
            self._begin(self.now())
            self._save()
            self._sync()
            return f"{spent(rest).capitalize()} off, {self.user}. Then {spent(left)} more of {c['subject'] or 'work'}."
        more = re.sub(rf"\b({_NUM}) more ({_UNIT})", r"\1 \2 more", t)
        m = re.fullmatch(rf"(?:add|give me|i need)?(?: an(?:other)?)? ?(?P<span>{_SPAN})(?P<more> more)?(?P<to> (?:to|for|on){_THE} (?:[\w ]+ )?(?:session|break))?", more)
        timers = any(r.kind == "timer" for r in self.reminders.items)
        m = m if m and (m["more"] or m["to"] or (more.startswith("add ") and not timers)) else re.fullmatch(rf"extend{_THE} (?:[\w ]+ )?(?:session|break) by (?P<span>{_SPAN})", t)
        if m:
            extra = span(m["span"]).total_seconds()
            c["stages"][0][1] += extra
            if paused:
                c["left"] += extra
            else:
                c["ends"] = (datetime.fromisoformat(c["ends"]) + timedelta(seconds=extra)).isoformat()
            self._save()
            self._sync()
            return f"Added. {spent(self._left()).capitalize()} left of {name}."
        if re.fullmatch(r"(?:please )?(?:stop|quit|no more) (?:nagging|nudging|bugging|bothering|reminding)(?: me)?(?: about (?:it|the game|games|that))?|"
                        r"let me play|leave me alone", t):
            c["muted"] = True
            self._save()
            return f"As you wish, {self.user}. Not another word about it this session."
        asked = re.fullmatch(rf"(?:how long|how much time|how much longer|how many minutes)(?: is| are| do i have| have i got| until)?(?: there)?"
                             rf"(?: left| to go| remaining)?(?P<of> (?:in|on|of|for|until|till){_THE} ?(?:[\w ]*session|break)(?: ends)?)?(?: left)?", t)
        if (asked and (asked["of"] or not timers)) or re.fullmatch(
                rf"when(?:'s| is| does| do i| am i)?{_THE} ?(?:[\w ]*session|next break|break)?(?: (?:end|finish|over|done|finished|due))?(?: with{_THE} [\w ]*session)?", t) and re.search("session|break", t):
            rest = c["stages"][1:]
            if rest and not paused:
                done = _clock(datetime.fromisoformat(c["ends"]) + timedelta(seconds=sum(s for _, s in rest)))
                left = f"{spent(self._left()).capitalize()} left of your break" if on_break else f"{spent(self._left()).capitalize()} to your break"
                return f"{left}, {self.user}, and you'll be done at {done}."
            return f"{spent(self._left()).capitalize()} left of {name}{', paused' if paused else ''}, {self.user}."
        if re.fullmatch(rf"how long have i been (?:{_STUDY}|going|at it|working)(?: for)?", t):
            return _upper(f"{_of(c['worked'] + self._so_far(), c['subject'])} so far this session, {self.user}.")
        return None

    def _between(self, period: str) -> list[dict]:
        """The log for "this week" and so on, with the session still running."""
        now = self.now()
        today = now.replace(hour=0, minute=0, second=0, microsecond=0)
        week = today - timedelta(days=(today.weekday() - self.first_day) % 7)
        month = today.replace(day=1)
        start, end = {"today": (today, None), "yesterday": (today - timedelta(days=1), today),
                      "this week": (week, None), "last week": (week - timedelta(days=7), week),
                      "this month": (month, None), "last month": ((month - timedelta(days=1)).replace(day=1), month),
                      }.get(period, (datetime.min, None))
        log = list(self.log)
        if self._so_far():
            log.append({"subject": self.current["subject"], "start": self.current["began"], "seconds": self._so_far()})
        return [e for e in log if start <= datetime.fromisoformat(e["start"]) < (end or datetime.max)]

    @staticmethod
    def _by_subject(log: list[dict]) -> list[tuple[str, float]]:
        """Most studied first."""
        totals: dict[str, float] = {}
        for e in log:
            totals[e["subject"]] = totals.get(e["subject"], 0.0) + e["seconds"]
        return sorted(totals.items(), key=lambda x: -x[1])

    def _report(self, t: str) -> str | None:
        m = re.search(rf" (?:in |for )?{_PERIOD}\b", t)
        period = m[1] if m else "this week"
        if period in ("so far", "in total", "overall", "altogether"):
            period = "this week" if period == "so far" else "altogether"
        t = re.sub(rf" (?:in |for )?{_PERIOD}\b", "", t)
        m = (re.fullmatch(r"how (?:long|much|much time|many hours)(?: did| have| had) i (?:been )?(?P<study>study|studied|studying|revised?|revising|focus(?:ed)?)"
                          r"(?: (?:for|on|in))?(?: (?P<s>[\w ]+))?", t)
             or re.fullmatch(r"how (?:long|much|much time|many hours)(?: did| have| had) i (?:spend|spent|put|done|do)(?: in)?(?: (?P<study>studying|revising|of studying|of study))?"
                             r"(?: (?:for|on|into|of))?(?: (?P<s>[\w ]+))?", t)
             or re.fullmatch(r"how (?:much|many hours of|much time on) (?P<s>[\w ]+?) (?:did|have|had) i (?:been )?(?P<study>study|studied|studying|revised?|do|done)", t)
             or re.fullmatch(r"(?:what's|what is|what are|show me|tell me|give me|how are|how's)?(?: my)? ?(?P<study>study|studying|revision) (?:time|times|total|totals|hours|report|summary|stats)(?: for (?P<s>[\w ]+))?", t)
             or re.fullmatch(r"what (?:did|have) i (?P<study>study|studied|revised?)(?P<s>)", t))
        if not m or not (m["study"] or m["s"]):
            return None
        log = self._between(period)
        if not m["s"]:
            if not log:
                return f"No study sessions {period if period != 'altogether' else 'yet'}, {self.user}."
            by = self._by_subject(log)
            if len(by) == 1:
                return _upper(f"{_of(by[0][1], by[0][0])} {period}, {self.user}.")
            return f"{spent(sum(s for _, s in by))} {period}, {self.user}: {_join([_of(s, name) for name, s in by])}."
        subject, known = subject_name(m["s"])

        def about(e):  # "chemistry" includes "Chemistry IA"
            return f"{e['subject']} ".startswith(f"{subject} ")
        if not known and not any(about(e) for e in self._between("altogether")):
            return None
        total = sum(e["seconds"] for e in log if about(e))
        return _upper(f"{_of(total, subject)} {period}, {self.user}.") if total else \
            f"No {subject} sessions {period if period != 'altogether' else 'yet'}, {self.user}."

    def about(self) -> str:
        """For the model: what is running and how much has been studied."""
        with self._lock:
            c = self.current
            running = "None is running." if not c else (
                f"One is running: {c['subject'] or 'no subject'}, {'paused' if c['left'] is not None else 'on a break' if self.phase == 'break' else 'working'}, "
                f"{spent(self._left())} left of this part.")

            def said(period):
                return _join([_of(s, name) for name, s in self._by_subject(self._between(period))] or ["none"])
            return (f"You time the user's study sessions on this PC. {running} Studied today: {said('today')}. "
                    f"This week: {said('this week')}. Last week: {said('last week')}. Only sessions they started with you are counted.")

    def act(self, what: str, subject: str = "", minutes: int = 0) -> str:
        """For the model's `study` action. Raises ValueError if it makes no sense."""
        what = what.strip().lower()
        if what == "start":
            if minutes < 0 or timedelta(minutes=minutes) > LONGEST:
                raise ValueError("too long")
            with self._lock:
                return self.start(subject_name(subject.lower())[0], timedelta(minutes=minutes) or None)
        said = {"stop": "stop the session", "pause": "pause the session", "resume": "resume the session",
                "break": f"take a {minutes} minute break" if minutes > 0 else "take a break"}.get(what)
        if not said:
            raise ValueError(what)
        return self.handle(said) or (f"There's no study session running, {self.user}." if not self.current else
                                     f"The session is already going, {self.user}.")


def running_game() -> str | None:
    """The game that is running, from games.py if this Jarvis has it."""
    try:
        from .games import running_game as look
    except ImportError:
        return None
    return look()


def make_focus(cfg, reminders) -> Focus | None:
    """Built from the config's `focus` section. On, with the usual lengths, if there isn't one."""
    f = cfg.raw.get("focus") or {}
    if not f.get("enabled", True):
        return None
    folder = cfg.path(cfg.codex.get("workspace", "./workspace"))
    return Focus(folder / ".jarvis_study.json", reminders, user=cfg.raw.get("user_name", "sir"),
                 minutes=float(f.get("minutes", 45)), break_minutes=float(f.get("break_minutes", 10)),
                 longest_stretch=float(f.get("longest_stretch", 50)), week_starts=str(f.get("week_starts", "sunday")),
                 nudge=bool(f.get("nudge", True)), nudge_minutes=float(f.get("nudge_minutes", 5)))
