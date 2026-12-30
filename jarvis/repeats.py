"""Jobs that repeat: "every Sunday at 6, check my Gmail" is said once, and Jarvis does it from then on.

- A job is a request in the user's own words and a Rule for when (schedule.py). When its time comes the request goes the way
  a spoken one does (main.py), so it can be anything he can be asked, it gets better as he does, and whatever asks before it
  happens still asks, every time: an email or a message is never sent without a yes.
- "Remind me every day at 9 to ..." and "wake me up every weekday at 7" are said rather than done.
- He has to be running. What comes due during a game, a quiz or a conversation is done straight afterwards. Up to an hour
  late he just does it. Later than that, as after a night with the PC off, he asks whether to do it now, once however many
  times it was missed, and not at all once the next time is nearer than the one that was missed.
- A job for one time only ("pause the music in ten minutes", "at eleven, turn everything off") is one of these too, and is gone once done.
- Kept in workspace/.jarvis_repeats.json. Setting, listing, changing and stopping them needs no model, except for wordings
  that take one, which come back here as the `repeat` action (see act).
"""
from __future__ import annotations

import json
import re
import threading
import time
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path

from . import unreadable
from .commands import classify
from . import clock
from .conversation import unkept
from .reminders import Reminder, _was, _yours, minutes_past, say_when, tidy
from .wake_up import described, film
from .schedule import FRIDAY, RECURS, SHORTEST, WHEN, Rule, adjust, following, in_words, is_once, once, read

LATE_OK = timedelta(hours=1)           # up to this late, a job is simply done
LATE_ROUND = timedelta(minutes=10)     # one that goes on all day is left out when it is later than this: another is coming
ALARM_LATE = timedelta(minutes=30)     # an alarm this late wakes nobody
STILL_NEWS = timedelta(days=1)         # nor is a reminder this old worth saying
ASK_WITHIN = timedelta(days=3)         # how long after it was missed he may still offer to do it
ANSWERING = timedelta(minutes=2)       # how long a question of his stays open
TALKING = timedelta(minutes=3)         # how long "make it 7" is about the job just talked about
KEEP_QUESTION = timedelta(hours=12)    # how long "Shall I send it?" waits for someone who is away
IGNORED = 2                            # after this many offers in a row with no yes, he stops offering for that job
MOST = 50

_LEAD = re.compile(r"^(?:(?:so|also|well|um|uh|hey|jarvis|sir|please|just|from now on|i want you to|i need you to|i'd like you to|i would like you to|can you|could you|"
                   r"will you|would you|you should|you can|go ahead and|make sure you|make sure to|and|then) )+")
_TAIL = re.compile(r"(?: (?:from now on|for me|please|jarvis|sir|automatically|by yourself|without me asking|thanks|thank you))+$")
# What a job may start with. Anything else before or after a time ("I play padel every Sunday at 6") is no request.
_DO = (r"(?:open|launch|start|run|play|put on|put|print|read|show|check|brief|wrap up|tell me|give me|let me know|update me|catch me up|quiz|test|turn|set|mute|unmute|pause|resume|"
       r"stop|close|clean|clear|tidy|empty|look|find|search|google|research|get|fetch|make|create|write|draft|send|email|e mail|message|text|whatsapp|reply|use|ask|summari[sz]e|"
       r"sum up|review|go through|go over|do(?! (?:i|you|we|they)\b)|update|back up|lock|shut|restart|sleep|hibernate|sign|switch|move|bring|pull up|list|count|say|remind|shuffle|queue|skip|like|help me|"
       r"record|save|download|take|translate|compare|see|warn|see if|plan|prepare|log|sync|refresh|minimi[sz]e|arrange)")
_ASKS = r"(?:what|what's|whats|how|how's|how much|how many|do i have|have i got|any|is there|are there|is|will|did|who|when)"
# After these the time could belong to what is written or looked for, so with the time last a model decides.
_WORDY = re.compile(r"(?:message|text|whatsapp|email|e mail|send|write|draft|reply|ask|research|search|google|find|look|say|translate|make|create|use|help me|plan|prepare|save|log|record|summari[sz]e)\b")
_NOT_LAST = re.compile(r"(?:put(?! .*\bto sleep\b)|set|get|see|take|like|did|is|will)\b")                  # nor is "put gym in my calendar every Monday" a job of his
_TITLES = re.compile(r"(?:play|put on|queue|open|find)\b")                              # "play Every Day" is a song
_THIS = re.compile(r"(?:do |run |repeat )?(?:this|that|it|the same(?: thing)?|the same again)(?: (?:again|job))?")
_TO_COME = re.compile(r"(?:do |run )?(?:this|this job|the following|something|a job|a task|some(?:thing)? things?|a few things)(?: for me)?")
_REMIND = re.compile(r"(?:remind me|tell me(?= to )|set (?:me )?(?:up )?(?:a |an )?(?:repeating |recurring |regular |daily |weekly )?reminder|give me a reminder)(?: (?P<how>to|that|about|for))? (?P<what>.+)")
_WAKE = re.compile(r"(?:wake me(?: up)?|(?:set |put on |make )?(?:me )?(?:an |my )?(?:repeating |recurring |daily |weekly )?alarm(?: for)?)")
_SENDS = re.compile(r"\b(?:e ?-?mail (?!s\b)\w+ (?:to|that|about|saying)|(?:send|message|text|whatsapp|reply|write (?:to|an? e-?mail)|draft|e-?mail) )", re.I)
_READS = re.compile(r"(?:check|read|show|open|look|any|what|summari[sz]e|tell me|let me know|go through|find|search|count|list)\b", re.I)

_KIND = r"(?:jobs?|tasks?|reminders?|alarms?|schedules?|routines?)"
_SORT = r"(?:repeating|recurring|repeated|scheduled|regular|standing|automatic|daily|weekly|monthly|hourly)"
_THE = r"(?:(?:my|the|your|that|this|those|these|of|all) )*"
_NAMED = rf"{_THE}(?:(?P<name>(?!all\b).+?) )??(?:(?P<sort>{_SORT}) )?(?P<kind>{_KIND})"
_OFF = re.compile(rf"(?:cancel|stop|delete|remove|drop|end|forget(?: about)?|get rid of|turn off|switch off|call off|scrap|kill)(?: doing| running)? (?P<all>all )?{_NAMED}(?: any ?more)?")
_STOP_DOING = re.compile(r"(?:stop|quit|don't|do not|no longer|no need to|you can stop|you don't (?:have|need) to)(?: keep)? (?P<name>.+?)(?: any ?more)?")
_THAT_ONE = r"(?:it|that|this|that one|this one|that job|this job|the job)"
_OFF_THAT = re.compile(rf"(?:cancel|stop|delete|remove|drop|forget(?: about)?|scrap)(?: doing)? {_THAT_ONE}(?: any ?more)?|don't do {_THAT_ONE}(?: any ?more)?")
_PAUSE = re.compile(rf"(?:pause|suspend|hold)(?: doing| running)? (?P<all>all )?{_NAMED}(?: for now| for a while)?")
_RESUME = re.compile(rf"(?:resume|unpause|restart|turn on|switch on|turn back on|start)(?: doing| running)? (?P<all>all )?{_NAMED}(?: (?:back up|again|back on))?")
_NEXT_TIME = r"(?: (?:next time|once|this time|this week|today|tonight|tomorrow|this once|this morning|this evening|this month))"
_SKIP = re.compile(rf"(?:skip (?:(?:the |my )?next )?|(?:don't|do not) (?:do|run) (?=.*{_NEXT_TIME}$)){_NAMED}{_NEXT_TIME}?")
_NOW = re.compile(rf"(?:do|run|start) {_NAMED} (?:right )?now")
_MOVE = re.compile(rf"(?:move|change|push|switch|set|reschedule|make|shift|bring)(?: {_THAT_ONE}| {_NAMED})(?: back| forward)?(?: time)?(?: to(?: be)?| for| at| so (?:it's|it is))? (?P<new>.+?)(?: instead)?")
_NO_MAKE = re.compile(r"(?:no |sorry |actually |i meant |i mean |wait )+(?:make it |at |on )?(?P<new>.+?)(?: instead)?")
_LIST = re.compile(rf"(?:what|which|list|show|show me|read|read me|tell me|tell me about|do i have any|do you have any|are there any|how many|what are|what's)(?: all)? {_THE}"
                   rf"(?:(?P<sort>{_SORT}) )*(?P<kind>jobs?|tasks?|reminders?|alarms?|things|stuff)(?: (?:do i have|do you have|have i got|have you got|have i set|have i given you|are there|are set|are on|are you doing|"
                   r"do you do|will you do|set|set up|for me|now|at the moment|running|you have|i have|i've given you|i've set))*")
_DOING = re.compile(rf"what (?:do you|are you|will you|have you got to|are you going to|else do you) ?(?:do|doing|run|running)? ?(?:for me )?(?P<when>{RECURS.pattern[2:-2]}|by yourself|automatically|on a schedule|regularly|on repeat)(?: for me)?|"
                    r"what(?:'s| is| have you got| do you have)(?: set)? (?:on repeat|repeating|on a schedule|scheduled to repeat)")
_WHEN_NEXT = re.compile(rf"when(?:'s| is| does| do| will) {_NAMED}(?: (?:next|run|due|run next|coming up|happening|going to run|set for))*")
_YES = re.compile(r"(?:yes|yeah|yep|yup|sure|ok|okay|please|go ahead|do it|do them|go on|now|both|all|of|them|it|please do|do|that|then|go for it|absolutely|of course|sir|jarvis|definitely|thanks|thank you|alright)(?: (?:yes|yeah|please|go ahead|do|it|them|both|all|of|now|sir|jarvis|that|then|sure|thanks|thank you|on|go|for|course))*")
_NO = re.compile(r"(?:no|nope|nah|don't|do not|not now|leave it|leave them|skip it|skip them|never ?mind|no need|forget it|later|not today|don't bother)(?: .{0,30})?")
_FOUND = re.compile(r"(?:so )?(?:what (?:did|have) (?:you|it) (?:find|found|say|said)(?: out)?|what was it|what did it say|go on|tell me|let me hear it|read it(?: out| to me)?|yes|yeah|yes please|sure|go ahead)")
_SMALL = set("my the your a an that this those these it one of to for on at in me i you is are and with from some any every each all please doing job jobs task tasks "
             "repeating recurring scheduled regular standing automatic reminder reminders alarm alarms routine schedule o'clock again anymore more about".split())


@dataclass
class Job:
    id: str
    what: str                 # "check my Gmail", as the user would say it; for a reminder, what Jarvis is to say
    rule: Rule
    kind: str = "do"          # or reminder, or alarm
    due: str = ""             # the next time, as ISO local time; "" once it is over
    made: str = ""
    last: str = ""            # when it was last done
    paused: bool = False
    skip: str = ""            # days it is to be left out, as ISO dates, or single times of it
    ignored: int = 0          # offers in a row to do a missed one that got no yes
    theirs: str = ""          # for "do": what the user said when they set it, word for word. `what` may be a model's version of that
    home: str = ""            # the computer it was set on, once the user's two computers share these (shared.py)

    restored: bool = False

    @property
    def at(self) -> datetime | None:
        return clock.read(self.due) if self.due else None

    def after(self, when: datetime) -> datetime | None:
        """The first time after `when`, but for the days to be left out."""
        due = following(self.rule, when, ringing=True)
        while due and {due.date().isoformat(), due.isoformat()} & set(self.skip.split()):
            due = following(self.rule, due, ringing=True)
        return clock.fixed(due) if due and self.rule.minutes else due

    def catch_up(self, now: datetime):
        """After sleep, consider the latest occurrence, including one due right now.
        Never replay a backlog. Go no further back than the longest missed-job window."""
        due = self.at
        if self.rule.minutes and clock.elapsed(now, due) < timedelta(minutes=self.rule.minutes):
            return
        start = max(due, now - ASK_WITHIN)
        while (nxt := self.after(start)) and clock.local(nxt).timestamp() <= now.timestamp():
            self.due = nxt.isoformat()
            start = clock.local(nxt)


@dataclass
class Coming(Reminder):
    """The next time of one of these, for the lists of reminders."""
    every: str = ""


class NotUnderstood(ValueError):
    """Speakable: what was missing."""


class Repeats:
    def __init__(self, path: Path | None = None, user: str = "sir", now=clock.now, weekend=lambda: FRIDAY):
        self.path, self.user, self.now, self.weekend = path, user, now, weekend
        self.items: list[Job] = []
        self.on = None                    # the job being done now
        self.card: dict | None = None
        self.own_words = lambda: ""       # what the user is saying now, for `theirs`. "" when it may not be them
        self.unasked = lambda: False      # whether he may be sending without asking when it comes to that (always_allow.py)
        self.last_request = lambda: None  # what the user last asked for, for "do that every Sunday"
        self.single = None                # the Reminders that come once (reminders.py), for "cancel my alarm" with one of each
        # What main fills in, once there is a voice:
        self.do = None                    # do(what, lead): has it done as a request, and returns its log entry (None: it failed)
        self.say = None                   # say(text, alarm)
        self.remind = lambda text: self.say(text, False)  # a personal reminder may need a bell without its words
        self.film = lambda what, due: False  # starts the alarm that is like in the films (wake_up.py), if it is one
        self._style = ""                  # that it is to be one, from what is being said now
        self.listen = lambda: None        # he has just asked something: listen for the answer
        self.free = lambda: True          # nothing else is going on, and no game
        self.away = lambda: False
        self.turn = lambda key, due: "now"  # "wait" or "never" when the user's other computer says it (shared.py)
        self.rang = lambda key: None
        self.fits = lambda job: job.what    # for jobs that came of a habit: what is left to do, "" for nothing, None to wait (habits.py)
        self.where = lambda home: ""        # the other computer, "your Mac", if that is where a job is done
        self.asking = lambda: None        # the question an action is waiting on (a Pending), if it's about sending something
        self._open: tuple[str, object, datetime] | None = None  # his own question: (kind, what it is about, when)
        self._gone: dict[str, Job] = {}    # jobs for once that were missed, till he is told whether to do them now
        self._about: tuple[str, datetime] | None = None         # the job last talked about, for "make it 7"
        self._sending: tuple | None = None                      # (Pending, job, when asked, whether they were away)
        self._unheard: list[tuple[Job, str]] = []               # done while they were away, with what he said
        self._heard: tuple[str, datetime] | None = None         # and the last of that offered
        self._held: set[str] = set()                            # came due while he was running, but had to wait
        self._due_now: list[str] = []                           # jobs to do straight away, whatever their time
        self._lock = threading.RLock()
        self._wake, self._stop = threading.Event(), threading.Event()
        self._load()

    # ---------- what is kept ----------
    def _load(self):
        self.items, self.unreadable = unreadable.read_list(self.path, self._read, recover=lambda j: j.kind in ("alarm", "reminder"))
        if self.unreadable and self.items:
            self._save()

    @classmethod
    def _read(cls, row):
        job = cls._from(row)
        if not job.id or not job.at or job.at.tzinfo is not None or row.get("kind") not in ("reminder", "alarm", "do"):
            raise ValueError
        if not all(isinstance(s, str) for s in (job.id, job.what, job.skip, job.home, job.theirs)) or type(job.paused) is not bool:
            raise ValueError
        if job.kind == "do" and ("paused" not in row or job.restored is not False):
            raise ValueError  # a missing pause is not permission, and backups only restore bells
        rule = job.rule
        if type(rule.minutes) is not int or rule.minutes < 0 or type(job.ignored) is not int:
            raise ValueError
        if not isinstance(rule.at, list) or not isinstance(rule.days, list) or not (rule.minutes or rule.at):
            raise ValueError
        if type(rule.weeks) is not int or rule.weeks < 1 or type(rule.every) is not int or rule.every < 0:
            raise ValueError
        if any(type(day) is not int or day not in range(7) for day in rule.days):
            raise ValueError
        for at in rule.at:
            datetime.strptime(at, "%H:%M")
        job.after(job.at)  # malformed dates or rules would otherwise kill the scheduler on its first tick
        return job

    @staticmethod
    def _from(d: dict) -> Job:
        d = {k: v for k, v in d.items() if k in Job.__dataclass_fields__}
        return Job(**{**d, "rule": Rule(**{k: v for k, v in d["rule"].items() if k in Rule.__dataclass_fields__})})

    def _save(self):
        if not self.path:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            new = self.path.with_suffix(".tmp")
            new.write_text(json.dumps([asdict(j) for j in self.items], ensure_ascii=False), encoding="utf-8")
            new.replace(self.path)
        except OSError as e:
            print(f"(repeating jobs couldn't be saved: {e})")

    def put(self, id: str, d: dict | None):
        """Put a job back as it was, or take it away with None (deeds_kept.py)."""
        with self._lock:
            self.items = [j for j in self.items if j.id != id]
            if d:
                job = self._from(d)
                job.due = _iso(job.after(self.now()))
                self.items += [job] if job.due else []
            self._save()
        self._wake.set()

    # ---------- on two computers (shared.py) ----------
    SHARED = ("what", "rule", "kind", "paused", "skip", "made", "home", "restored")

    def shareable(self, me: str) -> dict[str, dict]:
        """What makes each job what it is. When it is next due is worked out on each computer."""
        with self._lock:
            for j in self.items:
                j.home = j.home or me
            return json.loads(json.dumps({j.id: {k: v for k, v in asdict(j).items() if k in self.SHARED and (k != "restored" or v)} for j in self.items}))

    def take_in(self, changes: dict[str, dict | None]):
        """Changes made on the other computer: {id: the job, or None}."""
        with self._lock:
            for id, d in changes.items():
                old = next((j for j in self.items if j.id == id), None)
                self.items = [j for j in self.items if j is not old]
                if not d:
                    continue
                job = self._from({**(asdict(old) if old else {}), **{k: d[k] for k in self.SHARED if k in d}, "id": id})
                if not old or (old.rule, old.skip, old.paused) != (job.rule, job.skip, job.paused):
                    job.due = _iso(job.after(self.now()))
                self.items += [job] if job.due else []
            # The same job set on both before they shared: the older one stays, and both computers pick the same.
            seen = set()
            for j in sorted(self.items, key=lambda j: (j.made, j.id)):
                same = (json.dumps(asdict(j.rule), default=str), j.kind, j.what.lower())
                if same in seen:
                    self.items = [x for x in self.items if x is not j]
                seen.add(same)
            self._save()
        self._wake.set()

    def only(self, me: str):
        """The computers no longer share: the other one's jobs are left to it."""
        with self._lock:
            self.items = [j for j in self.items if j.home in ("", me)]
            self._save()

    # ---------- told about elsewhere ----------
    def coming(self) -> list[Coming]:
        """The next time of each, like the reminders they are listed with."""
        return [Coming(j.due, "job" if j.kind == "do" else j.kind, self._called(j) if j.kind == "do" else j.what, in_words(j.rule), restored=j.restored) for j in list(self.items) if j.at and not j.paused]

    def about(self) -> str:
        """For the prompts."""
        trusted = [j for j in self.items if not j.restored]
        if not trusted:
            return ""
        return "What the user has asked you to do by yourself, again and again or once at a later time (the `repeat` action stops and changes these): " + "; ".join(
            f"{in_words(j.rule)}: {self._called(j)}{' (paused)' if j.paused else ''}" for j in trusted[:20]) + "."

    @staticmethod
    def _called(job: Job) -> str:
        return f"wake you up{described(job.what).replace(',', '', 1)}" if job.kind == "alarm" else f"remind you: {job.what}" if job.kind == "reminder" else _said_back(job.what)

    def _short(self, job: Job, most: int = 12) -> str:
        words = self._called(job).split()
        line = " ".join(words[:most]) + ("..." if len(words) > most else "")
        return unkept(line) if job.restored else line

    # ---------- by voice ----------
    def handle(self, text: str) -> str | None:
        """What to say if `text` sets, lists, changes or stops a job that repeats, or answers a question about one. Else None."""
        self.card = None
        if self.on:
            return None  # a job's own words
        with self._lock:
            plain, self._style = film(text)  # "wake me up like Tony Stark every weekday at 7" (wake_up.py)
            text = plain if self._style else text
            t = _TAIL.sub("", _LEAD.sub("", tidy(text)))
            said = self._answer(t, text) or self._manage(t)
            if not said:
                when = minutes_past(t)
                if RECURS.search(when) or "alarm" in when:  # a repeating alarm can leave the days unsaid
                    said = self._remind_inside(when, text) or self._new(when, text)
            if said is None:
                self._about = self._open = self._heard = None
            return said

    def wants_model(self, text: str) -> bool:
        """Whether `text` asks for something again and again in a way that takes a model to work out."""
        t = _TAIL.sub("", _LEAD.sub("", tidy(text)))
        if self.on or not RECURS.search(t):
            return False
        if re.match(rf"(?:{RECURS.pattern[2:-2]}|(?:at|on|in|starting|after|before) ).* {_DO}\b", t):
            return bool(re.match(rf"(?:.*?(?:at|on|in|until|for|from|starting|after|before) [\w: ]+? )?{_DO}\b", t[RECURS.search(t).end():].strip())) if RECURS.match(t) else True
        return bool(re.match(rf"{_DO}\b|wake me", t)) and not _NOT_LAST.match(t) and not (_TITLES.match(t) and not re.search(r"\d|\bat\b", t))

    def _new(self, t: str, text: str) -> str | None:
        when = what = ""
        first = re.fullmatch(rf"(?P<when>{WHEN}) (?P<what>.+)", t)
        last = re.fullmatch(rf"(?P<what>.+?) (?P<when>{WHEN})", t)
        if first:
            when, what = first["when"], _LEAD.sub("", first["what"])
            if not re.match(rf"{_DO}\b|{_ASKS}\b|{_WAKE.pattern}$|{_TO_COME.pattern}$|{_THIS.pattern}$", what) or RECURS.search(what) or re.match(r"(?:what|who|when|how|did|is|will) (?:do|did|does|should|can|am) (?:i|we|you)\b", what):
                first = None
        if not first:
            if not last:
                return None
            when, what = last["when"], last["what"]
            if RECURS.search(what) or not (re.match(rf"{_DO}\b", what) or _THIS.fullmatch(what) or _WAKE.match(what)):
                return None
            if (_WORDY.match(what) or _NOT_LAST.match(what)) and not _THIS.fullmatch(what) and not _WAKE.match(what):
                return None
            if _TITLES.match(what) and not re.search(r"\d|\bnoon\b|\bmidnight\b", when):
                return None
            if re.match(r"(?:stop|remind me (?:that|about) (?:i|we|my)\b.* (?:is|have|am|are)\b)", what) or re.match(r"tell me (?:when|if|about)|let me know (?:when|if)", what):
                return None
        alarm = _WAKE.fullmatch(re.sub(r" (?:at|for)$", "", what))
        rule = read(when, self.now(), self.weekend(), waking=bool(alarm))
        if not rule:
            return None
        if alarm:
            return self._add(rule, self._style, "alarm")
        if first and _TO_COME.fullmatch(what):
            self._open = ("what", rule, self.now())
            return f"{_cap(in_words(rule))}. What shall I do then, {self.user}?"
        if _THIS.fullmatch(what):
            before = self.last_request()
            if not before or self._reads(before):
                self._open = ("what", rule, self.now())
                return f"{_cap(in_words(rule))}. What shall I do then, {self.user}?"
            return self._add(rule, before)
        remind = _REMIND.fullmatch(what)
        if remind:
            return self._add(rule, _reminder(remind, text), "reminder")
        if re.match(r"remind\b", what):
            return None
        return self._add(rule, _in(text, what))

    def _reads(self, text: str) -> bool:
        return bool(RECURS.search(tidy(text)))

    def _remind_inside(self, t: str, text: str) -> str | None:
        """ "Remind me every day at 9 to take my medicine", "set an alarm for 7 every weekday"."""
        m = re.fullmatch(rf"(?P<lead>remind me|set (?:me )?(?:up )?(?:a |an )?(?:repeating |recurring |regular |daily |weekly )?reminder)(?: for)? (?P<when>{WHEN}) (?P<rest>(?:to|that|about|for) .+)", t)
        if m and not RECURS.search(m["rest"]):
            rule = read(m["when"], self.now(), self.weekend())
            return self._add(rule, _reminder(_REMIND.fullmatch(f"remind me {m['rest']}"), text), "reminder") if rule else None
        m = re.fullmatch(rf"(?:set |put on |make )?(?:me )?(?:an? |my )?(?P<daily>daily |repeating |recurring )?alarm (?:for|at) (?P<clock>[\w: ']+?)(?P<every> {WHEN})?", t)
        if m and (m["every"] or m["daily"]):
            rule = read(f"at {m['clock']} {(m['every'] or 'every day').strip()}", self.now(), self.weekend(), waking=True)
            return self._add(rule, self._style, "alarm") if rule else None
        return None

    def _add(self, rule: Rule, what: str, kind: str = "do") -> str:
        what = what.strip().strip(",.;: ")
        if rule.minutes and rule.minutes < SHORTEST:
            return f"Every {SHORTEST} minutes is as often as I can do something, {self.user}."
        if kind == "do" and classify(what) in ("quit", "stop", "end"):
            return f"I can't do that one by myself, {self.user}, as there'd be nobody left to do the rest."
        due = Job("", "", rule).after(self.now())
        if not due:
            return f"That's over already, {self.user}, so I haven't set it."
        if any(j.rule == rule and j.kind == kind and j.what.lower() == what.lower() for j in self.items):
            return f"I have that one already, {self.user}: {in_words(rule)}."
        if len(self.items) >= MOST:
            return f"You have {MOST} of these already, {self.user}. Cancel one first."
        job = Job(uuid.uuid4().hex[:8], what, rule, kind, due.isoformat(), self.now().isoformat(), theirs=self.own_words() if kind == "do" else "")
        alone = not self.items
        self.items.append(job)
        self._touch(job)
        due = job.at
        if is_once(rule):
            said = f"{_cap(say_when(due, self.now()))}, I'll {_lower(_said_back(what))}." if re.match(rf"{_DO}\b", what, re.I) else f"{_cap(say_when(due, self.now()))}, I'll see to this: {_lower(_said_back(what))}."
            return said + (f" I'll ask you before anything goes{self._unless()}." if sends(what) else "")
        words = in_words(rule) + ("" if rule.minutes else f", starting {self._first(due)}")
        said = f"I'll wake you {words}{described(what)}, {self.user}." if kind == "alarm" else f"I'll remind you {words}: {what}." if kind == "reminder" else \
            f"{_cap(words)}, I'll {_lower(_said_back(what))}." if re.match(rf"{_DO}\b", what, re.I) else f"{_cap(words)}, I'll answer this: {_lower(_said_back(what))}."
        if kind == "do" and sends(what):
            said += f" I'll ask you each time before anything goes{self._unless()}."
        if alone:
            said += " I have to be running for it. If I'm not, I'll say so when I'm back."
        return said

    def _unless(self) -> str:
        return ", unless always allow is still on then" if self.unasked() else ""

    def take_on(self, rule: Rule, what: str) -> tuple[str, str]:
        """A job he offered himself (habits.py) and was told to do: what to say, and its id if it was set."""
        with self._lock:
            before = {j.id for j in self.items}
            said = self._add(rule, what)
            return said, next((j.id for j in self.items if j.id not in before), "")

    def _first(self, due: datetime) -> str:
        if self.now().hour < clock.SMALL_HOURS:
            return "on " + clock.named(due.date())
        days = (due.date() - self.now().date()).days
        return "today" if days == 0 else "tomorrow" if days == 1 else f"{due:%A}" if days < 7 else f"on {due.day} {due:%B}"

    def _touch(self, job: Job):
        self._about = (job.id, self.now())
        self._save()
        self._wake.set()

    # ---------- his own questions ----------
    def waiting(self) -> bool:
        return bool(self._open and self.now() - self._open[2] < ANSWERING)

    def answers(self, text: str) -> bool:
        """Whether `text`, with nobody having called him, is an answer to something he just asked or offered here."""
        t = _TAIL.sub("", _LEAD.sub("", tidy(text))) or tidy(text)
        return bool(self.waiting() and (_YES.fullmatch(t) or _NO.fullmatch(t)) or
                    self._heard and self.now() - self._heard[1] < ANSWERING and _FOUND.fullmatch(t))

    def decline(self) -> str | None:
        """ "Never mind" to one of his questions (what to say), or None if there wasn't one."""
        if not self.waiting():
            return None
        kind, about, _ = self._open
        self._open = None
        return f"Very well, {self.user}. I'll leave {'them' if kind == 'missed' and len(about) > 1 else 'it'}."

    def _answer(self, t: str, text: str) -> str | None:
        now = self.now()
        if self._heard and now - self._heard[1] < ANSWERING and _FOUND.fullmatch(t):
            said, self._heard = self._heard[0], None
            return said
        if not self.waiting():
            return None
        kind, about, _ = self._open
        if _NO.fullmatch(t):
            return self.decline()
        if kind == "missed":
            if not _YES.fullmatch(t):
                return None
            self._open = None
            there = [j for j in self.items if j.id in about]
            for j in [self._gone[i] for i in about if i in self._gone and not any(x.id == i for x in there)]:
                self.items.append(j)  # done now, and gone after it
                there.append(j)
            for j in there:
                j.ignored = 0
            self._due_now = [*self._due_now, *(j.id for j in there)]
            self._save()
            self._wake.set()
            return f"Very well, {self.user}." if there else f"That one is cancelled, {self.user}."
        if kind == "what":
            if not re.match(rf"{_DO}\b|{_ASKS}\b", t) or RECURS.search(t):
                return None
            self._open = None
            remind = _REMIND.fullmatch(t)
            return self._add(about, _reminder(remind, text), "reminder") if remind else self._add(about, _in(text, t))
        if kind == "once":
            ids, sort = about
            both, repeating = re.fullmatch(r"(?:both|all)(?: (?:of them|two))?", t), re.search(r"\b(?:repeat\w*|recurring|regular|every|daily|weekly|weekdays?)\b", t)
            if not both and not repeating and not re.search(r"\b(?:once|one off|single|just (?:the )?one|other|tomorrow|tonight|today)\b", t):
                return None
            self._open = None
            there = [j for j in self.items if j.id in ids]
            return self._stop_both(there, sort) if both else self._act_on("stop", there) if repeating else self.single.handle(f"cancel my {sort}")
        verb, ids, more = about  # which of several
        words = _TAIL.sub("", re.sub(r"^(?:the|my|that) | (?:one|job)$", "", t))
        first = {"first": 0, "second": 1, "third": 2, "last": -1}.get(words.removesuffix(" one"))
        there = [j for j in self.items if j.id in ids]
        found = there if words in ("both", "all", "all of them", "both of them") else [there[first]] if first is not None and first < len(there) else self._find(words, there)
        if not found or len(found) == len(there) and words not in ("both", "all", "all of them", "both of them"):
            return None
        self._open = None
        return self._act_on(verb, found, more)

    # ---------- which one ----------
    def _describe(self, job: Job) -> str:
        r, words = job.rule, in_words(job.rule)
        if not r.minutes and not r.month and len(r.days) == 7:
            words += " daily"
        if r.weeks == 1 and len(r.days) == 1:
            words += " weekly"
        if r.month:
            words += " monthly"
        hours = [int(a[:2]) for a in r.at]
        words += " " + " ".join({0: "night", 1: "morning", 2: "afternoon", 3: "evening"}[0 if h < 4 or h >= 20 else 1 if h < 12 else 2 if h < 17 else 3] for h in hours)
        words += " evening" * any(20 <= h < 22 for h in hours) + " night" * any(18 <= h < 20 for h in hours)
        return f"{job.what} {words} {'wake up alarm' if job.kind == 'alarm' else ''}".lower()

    def _find(self, name: str, among=None) -> list[Job]:
        """The jobs `name` could mean: each of its words is in what is done or when."""
        words = [w for w in re.findall(r"[^\W_]+(?:[:'][^\W_]+)*", name.lower()) if w not in _SMALL]
        if not words:
            return list(self.items if among is None else among)

        def has(text: str, w: str) -> bool:
            stem = re.sub(r"(?:ing|s|es|ed)$", "", w) if len(w) > 4 else w
            return bool(re.search(rf"\b{re.escape(stem)}", text)) or len(stem) > 6 and stem in text.replace(" ", "")  # "the shutdown job"
        found = [j for j in (self.items if among is None else among) if all(has(self._describe(j), w) for w in words)]
        days = [re.sub(r"s$", "", w) for w in words if re.fullmatch(r"(?:mon|tues|wednes|thurs|fri|satur|sun)days?", w)]
        # "My Sunday job" is the one for Sundays, though another has Sunday among its days.
        return [j for j in found if len(j.rule.days) == 1 and any(d in in_words(j.rule).lower() for d in days)] or found

    def _mine(self, m: re.Match) -> list[Job] | None:
        """The jobs a command names, or None if it is about something else, such as an ordinary reminder."""
        g = m.groupdict()
        kind, sort, name = (g.get("kind") or "").rstrip("s"), g.get("sort"), g.get("name") or ""
        if kind in ("task", "schedule", "routine") and not sort:
            return None
        found = self._find(f"{name} {sort if sort in ('daily', 'weekly', 'monthly', 'hourly') else ''}")
        if kind in ("reminder", "alarm"):
            found = [j for j in found if j.kind == kind]
        if not found and not sort and not (kind == "job" and self.items):
            return None
        return found

    def _manage(self, t: str) -> str | None:
        now = self.now()
        if _DOING.fullmatch(t):
            m = _DOING.fullmatch(t)
            days = [d for d in re.findall(r"(?:mon|tues|wednes|thurs|fri|satur|sun)day", m["when"] or "")]
            return self._listed([j for j in self.items if not days or any(d in self._describe(j) or "every day" in self._describe(j) for d in days)])
        m = _LIST.fullmatch(t)
        if m and (m["kind"].startswith("job") or m["sort"]) and not (m["kind"].startswith("job") and not self.items and not m["sort"] and not re.search(r"\b(?:i|you|my|your)\b", t)):
            kind = m["kind"].rstrip("s")
            return self._listed([j for j in self.items if kind not in ("reminder", "alarm") or j.kind == kind], kind if kind in ("reminder", "alarm") else "job")
        recent = next((j for j in self.items if self._about and j.id == self._about[0] and now - self._about[1] < TALKING), None)
        if recent and _OFF_THAT.fullmatch(t):
            return self._act_on("stop", [recent])
        if recent and re.fullmatch(rf"skip {_THAT_ONE}{_NEXT_TIME}", t):
            return self._act_on("skip", [recent], _day_said(t))
        for verb, rx in (("skip", _SKIP), ("now", _NOW), ("stop", _OFF), ("pause", _PAUSE), ("resume", _RESUME), ("when", _WHEN_NEXT)):
            m = rx.fullmatch(t)
            found = self._mine(m) if m else None
            if found is None:
                continue
            every = bool(m.groupdict().get("all")) or (m["kind"].endswith("s") and not m["name"])
            sort = m["kind"].rstrip("s")
            once = self.single.once(sort) if verb == "stop" and found and self.single and sort in ("alarm", "reminder") and not m["name"] and not m["sort"] else []
            if once and every:
                return self._stop_both(found, sort)
            if once:
                self._open = ("once", ([j.id for j in found], sort), now)
                return f"Which one, {self.user}: the repeating one, {in_words(found[0].rule)}, or the one {say_when(once[0].at, now)}?"
            return self._act_on(verb, found, _day_said(t) if verb == "skip" else "", all=every)
        m = _STOP_DOING.fullmatch(t)
        if m and (RECURS.search(t) or t.endswith("more")) and self.items:
            found = self._find(m["name"])
            if found and re.search(r"\w", m["name"]) and len(found) < max(2, len(self.items)) or len(found) == 1:
                return self._act_on("stop", found)
        m = _MOVE.fullmatch(t) or (_NO_MAKE.fullmatch(t) if recent else None)
        if m:
            g = m.groupdict()
            named = g.get("kind")
            found = self._mine(m) if named else [recent] if recent else None
            if found:
                return self._act_on("change", found, g["new"])
        return None

    def _stop_both(self, found: list[Job], sort: str) -> str:
        """Cancel these, and the reminders or alarms that come once."""
        many = len(found) + len(self.single.once(sort))
        self._act_on("stop", found, all=True)
        self.single.handle(f"cancel all my {sort}s")
        return f"All {many} {sort}s are cancelled, {self.user}, the repeating {'one' if len(found) == 1 else 'ones'} too."

    def _act_on(self, verb: str, found: list[Job], more="", all: bool = False) -> str | None:
        if not found:
            return f"I have no repeating job like that, {self.user}." if self.items else f"I have no repeating jobs, {self.user}."
        if verb == "when":
            return self._listed(found)
        if verb == "change":
            changed = self._change(found[0], more) if len(found) == 1 else None
            if len(found) == 1:
                return changed
            if not self._changes(found[0], more):
                return None
        if len(found) > 1 and not all:
            self._open = ("which", (verb, [j.id for j in found], more), self.now())
            return f"Which one, {self.user}: {_or([f'{self._short(j)}, {in_words(j.rule)}' for j in found[:4]])}?"
        now = self.now()
        if verb == "stop":
            self.items = [j for j in self.items if j not in found]
            said = f"I won't do that any more, {self.user}: {self._short(found[0])}, {in_words(found[0].rule)}." if len(found) == 1 else f"All {len(found)} are cancelled, {self.user}."
        elif verb == "pause":
            for j in found:
                j.paused = True
            said = f"Paused, {self.user}, until you say resume."
        elif verb == "resume":
            if not any(j.paused for j in found):
                return f"{'That one is' if len(found) == 1 else 'They are all'} on already, {self.user}."
            for j in found:
                j.paused, j.due = False, _iso(j.after(now))
            self.items = [j for j in self.items if j.due]
            said = f"Back on, {self.user}." + (f" Next {say_when(found[0].at, now)}." if len(found) == 1 and found[0].due else "")
        elif verb == "skip":
            day = {"today": now.date(), "tomorrow": clock.tomorrow(now)}.get(more)
            if day:
                start = datetime.combine(day, datetime.min.time()) - timedelta(seconds=1)
                found = [j for j in found if (at := following(j.rule, max(start, now), ringing=True)) and at.date() == day]
                if not found:
                    return f"There's nothing like that set for {more}, {self.user}."
            for j in found:
                out = day.isoformat() if day else max(j.at, following(j.rule, now, ringing=True) or now).isoformat() if j.at else ""
                j.skip = " ".join(sorted({out, *(d for d in j.skip.split() if d >= now.date().isoformat())}))
                j.due = _iso(j.after(now if day else max(j.at, now)))
            self.items = [j for j in self.items if j.due]
            said = f"I'll skip it once, {self.user}." + (f" It's next {say_when(found[0].at, now)}." if len(found) == 1 and found[0].due else "")
        else:  # now
            self._due_now = [*self._due_now, *(j.id for j in found)]
            said = f"Very well, {self.user}."
        if len(found) == 1:
            self._touch(found[0])
        else:
            self._save()
            self._wake.set()
        return said

    def _changes(self, job: Job, new: str) -> Rule | str | None:
        """The new Rule or the new job in "at 7", "mondays" or "check outlook"."""
        rule = adjust(job.rule, tidy(new), self.now(), self.weekend(), job.kind == "alarm")
        return rule or (new if job.kind == "do" and re.match(rf"{_DO}\b", new) and not RECURS.search(new) else None)

    def _change(self, job: Job, new: str) -> str | None:
        got = self._changes(job, new)
        if got is None:
            return None
        return self._put_right(job, got if isinstance(got, Rule) else None, "" if isinstance(got, Rule) else got)

    def _put_right(self, job: Job, rule: Rule | None, what: str) -> str:
        if rule and rule.minutes and rule.minutes < SHORTEST:
            return f"Every {SHORTEST} minutes is as often as I can do something, {self.user}."
        rule = rule or job.rule
        due = Job("", "", rule, skip=job.skip).after(self.now())
        if not due:
            return f"That's over already, {self.user}, so I've left it as it was."
        job.rule, job.due, job.what, job.ignored = rule, due.isoformat(), what or job.what, 0
        if what:
            job.theirs = self.own_words()
        self._touch(job)
        due = job.at
        if is_once(rule):
            return f"Changed, {self.user}: {self._short(job, 20)}, {say_when(due, self.now())}."
        return f"Changed, {self.user}. {_cap(in_words(rule))}: {self._short(job, 20)}. Next is {self._first(due)}." + (
            f" I'll ask you each time before anything goes{self._unless()}." if what and sends(what) else "")

    def _listed(self, found: list[Job], kind: str = "job") -> str:
        if not found:
            return f"No repeating {kind}s, {self.user}." + (" Say something like: every Sunday at 6, check my email." if kind == "job" and not self.items else "")
        now = self.now()
        found = sorted(found, key=lambda j: j.at.timestamp() if j.at else float("inf"))
        next_ = lambda j: ("paused" if j.paused else f"next {say_when(j.at, now)}") + (f", on {self.where(j.home)}" if j.kind == "do" and self.where(j.home) else "")
        if len(found) > 1:
            self.card = {"title": "What I do by myself", "text": "\n".join(f"- **{_cap(in_words(j.rule))}**: {self._called(j)} ({next_(j)})" for j in found)}
        else:
            self._about = (found[0].id, now)
        listed = "; ".join(f"{in_words(j.rule)}, {self._short(j)}{' (paused)' if j.paused else ''}" for j in found[:4])
        if len(found) == 1:
            return f"{_cap(in_words(found[0].rule))}, {self._short(found[0], 20)}. It's {next_(found[0])}, {self.user}."
        return f"{len(found)} of them, {self.user}: {listed}{f'; and {len(found) - 4} more' if len(found) > 4 else ''}."

    # ---------- for a model's plan ----------
    def act(self, do: str, what: str = "", when: str = "", which: str = "") -> str:
        """The `repeat` action. Raises NotUnderstood."""
        self.card = None
        with self._lock:
            if self.on:
                raise NotUnderstood("That's one of my repeating jobs already, so I haven't set another.")
            do, now = do.strip().lower() or "add", self.now()
            t = minutes_past(tidy(when))
            if do == "once":
                try:
                    at = datetime.fromisoformat(when.strip()).replace(tzinfo=None)
                except ValueError:
                    raise NotUnderstood("I didn't catch when to do that.") from None
                if not what.strip():
                    raise NotUnderstood("I didn't catch what to do then.")
                if at <= now:
                    raise NotUnderstood("That time has gone by already.")
                return self._add(once(at), what)
            if do == "add":
                what, style = film(what)
                remind = _REMIND.fullmatch(tidy(what))
                alarm = bool(_WAKE.fullmatch(tidy(what)))
                rule = read(t, now, self.weekend(), alarm)
                if not rule:
                    raise NotUnderstood("I didn't catch how often that should be.")
                if not what.strip():
                    raise NotUnderstood("I didn't catch what to do then.")
                return self._add(rule, style if alarm else _reminder(remind, what) if remind else what, "alarm" if alarm else "reminder" if remind else "do")
            if do == "list":
                return self._listed(self._find(which) if which.strip() else self.items)
            recent = [j for j in self.items if self._about and j.id == self._about[0]]
            everything = bool(re.fullmatch(r"(?:all|everything|all of them|every one)", which.strip().lower()))
            found = list(self.items) if everything else self._find(which) if which.strip() else recent or list(self.items)
            if do != "change":
                verb = {"cancel": "stop", "delete": "stop", "remove": "stop"}.get(do, do)
                if verb not in ("stop", "pause", "resume", "skip", "now"):
                    raise NotUnderstood("I didn't catch what to do about that job.")
                return self._act_on(verb, found, all=everything)
            if len(found) != 1:
                return self._act_on("stop", []) if not found else f"Which one, {self.user}: {_or([self._short(j) for j in found[:4]])}?"
            if t and is_once(found[0].rule):
                try:
                    at = datetime.fromisoformat(when.strip()).replace(tzinfo=None)
                except ValueError:
                    raise NotUnderstood("I didn't catch when it should be instead.") from None
                if at <= now:
                    raise NotUnderstood("That time has gone by already.")
                return self._put_right(found[0], once(at), what.strip())
            rule = adjust(found[0].rule, t, now, self.weekend(), found[0].kind == "alarm") if t else None
            if t and not rule:
                raise NotUnderstood("I didn't catch when it should be instead.")
            remind = _REMIND.fullmatch(tidy(what))
            return self._put_right(found[0], rule, _reminder(remind, what) if remind else what.strip())

    # ---------- when they come due ----------
    def step(self) -> bool:
        """Whatever is due now. Returns whether something is waiting for a better moment."""
        self._chase()
        self._tell_unheard()
        now, held, missed = self.now(), False, []
        for id in self._take_now():
            job = next((j for j in self.items if j.id == id), None)
            if job and (job.kind == "do"):
                if not self.free():
                    self._due_now = [*self._due_now, id]
                    held = True
                else:
                    self._run(job, "")
            elif job:
                said = self._reminding(job, now, False)
                self.say(said, False) if job.kind == "alarm" else self.remind(said)
        for job in list(self.items):
            if job.paused or not job.at or job.at.timestamp() > now.timestamp() or job not in self.items:
                continue
            job.catch_up(now)
            late = clock.elapsed(now, job.at)
            if job.kind == "do" and self.where(job.home):  # done there, whether or not that one is on
                self._advance(job)
                continue
            turn = "now" if job.kind == "do" else self.turn(f"{job.id}@{job.due}", job.at)
            if turn == "wait":
                held = True
                continue
            if turn == "never":
                self._advance(job)
                continue
            what = self.fits(job) if job.kind == "do" else job.what
            if what is None:
                held = True
            elif job.kind == "do" and not what or job.rule.minutes and (late > LATE_ROUND or self.away()):
                self._advance(job)
            elif job.kind != "do":
                due = job.at
                self.rang(f"{job.id}@{job.due}")
                self._advance(job)
                if late <= (ALARM_LATE if job.kind == "alarm" else self._worth(job, due, STILL_NEWS)):
                    if job.kind == "alarm" and late < timedelta(minutes=2) and self.film(job.what, due):
                        continue
                    said = self._reminding(job, due, late > timedelta(minutes=2))
                    self.say(said, late < timedelta(minutes=2)) if job.kind == "alarm" else self.remind(said)
            elif late <= LATE_OK or job.id in self._held and late <= self._worth(job, job.at, ASK_WITHIN):  # after a long game, say
                if self.free() and not (self._sending and self.asking() is self._sending[0] and sends(job.what)):  # one "Shall I send it?" at a time
                    self._run(job, f"Your {_clock(job.at)} job, {self.user}." if late < LATE_ROUND else f"This was for {_clock(job.at)}, {self.user}.", what)
                else:
                    self._held.add(job.id)
                    held = True
            elif late > self._worth(job, job.at, ASK_WITHIN) or job.ignored >= IGNORED:
                self._advance(job)
            elif self.away() or not self.free():
                held = True
            else:
                missed.append((job, job.at))
        if missed and not self.waiting():
            self._offer(missed)
        return held

    def _take_now(self) -> list[str]:
        with self._lock:
            ids, self._due_now = self._due_now, []
        return ids

    @staticmethod
    def _worth(job: Job, due: datetime, most: timedelta) -> timedelta:
        """How late it can still be done or said: not once the next one is nearer."""
        after = following(job.rule, due, ringing=True)
        return min(most, clock.elapsed(clock.local(after), due) / 2) if after else most

    def _advance(self, job: Job):
        with self._lock:
            self._held.discard(job.id)
            # Keep an interval on its original cadence, even if a tick is late.
            job.due = _iso(job.after(job.at if job.rule.minutes else self.now()))
            if not job.due:
                self.items = [j for j in self.items if j is not job]
            self._save()

    def _reminding(self, job: Job, due: datetime, late: bool) -> str:
        if job.kind == "alarm":
            return f"While I was away, {self.user}, your alarm was due, {_was(due, self.now())}." if late else f"It's {due.strftime('%I:%M %p').lstrip('0')}, {self.user}. This is your alarm."
        what = job.what.removeprefix("about ")
        if job.restored:
            what = unkept(what)
        return f"While I was away, {self.user}, I was to remind you: {what}, {_was(due, self.now())}." if late else f"A reminder, {self.user}: {what}."

    def _offer(self, missed: list[tuple[Job, datetime]]):
        self._gone = {j.id: j for j, _ in missed if is_once(j.rule)}  # these have no next time, so asking takes them off the list
        for job, _ in missed:
            job.ignored += 1
            self._advance(job)
        now = self.now()
        each = [f"{self._short(j)}, {_was(due, now)}" for j, due in missed[:3]]
        more = f", and {len(missed) - 3} more" if len(missed) > 3 else ""
        last = [j for j, _ in missed if j.ignored >= IGNORED]
        self._open = ("missed", [j.id for j, _ in missed], now)
        self.say(f"I wasn't running for {'one of your jobs' if len(missed) == 1 else f'{len(missed)} of your jobs'}, {self.user}: {'; '.join(each)}{more}. "
                 + ("I'll stop asking about it unless you say yes. " if last and len(missed) == 1 else "")
                 + f"Shall I do {'it' if len(missed) == 1 else 'them'} now?", False)
        if self._open:
            self._open = (*self._open[:2], self.now())  # from when he has finished saying it
        self.listen()

    def _run(self, job: Job, lead: str, what: str = ""):
        """Have it done. The next time is set first, so one that brings him down isn't done again as he starts."""
        with self._lock:
            job.last, job.ignored = self.now().isoformat(), 0
            if job.at and job.at.timestamp() <= self.now().timestamp() or not job.at and is_once(job.rule):
                self._advance(job)
            else:
                self._save()
        away = self.away()
        self.on = job
        try:
            entry = self.do(what or job.what, lead)
        finally:
            self.on = None
        asked = self.asking()
        if asked:
            asked.expires = time.time() + KEEP_QUESTION.total_seconds()
            self._sending = (asked, job, self.now(), away)
            self.listen()
        elif entry and any(isinstance(s, dict) and s.get("result") == "ask" for s in entry.get("steps") or []):  # "Shut down the PC?"
            if away:
                self._unheard.append((job, "It needed your answer, so I left it."))
            else:
                self.listen()
        elif away and (entry is None or entry.get("error")):
            self._unheard.append((job, "That one didn't work."))
        elif away and _told_something(entry):
            self._unheard.append((job, entry.get("reply", "")))
        elif entry and str(entry.get("reply", "")).rstrip().endswith("?"):
            self.listen()

    def _chase(self):
        """ "Shall I send it?" is asked again when they are back. Meanwhile only "send it" counts, not a stray yes."""
        if not self._sending:
            return
        asked, job, at, away = self._sending
        if self.asking() is not asked:
            self._sending = None
            return
        if self.now() - at > ANSWERING:
            asked.parked = True
        if away and not self.away() and (asked.parked or self.free()) and self.free():
            asked.parked = False
            self.say(f"While you were away, {self.user}, I got one of your jobs ready: {self._short(job)}. {asked.question}", False)
            self._sending = (asked, job, self.now(), False)
            self.listen()

    def _tell_unheard(self):
        if not self._unheard or self.away() or not self.free():
            return
        done, self._unheard = self._unheard, []
        if len(done) == 1 and len(done[0][1].split()) <= 40:
            said = f"While you were away, {self.user}, I did one of your jobs: {self._short(done[0][0])}. {done[0][1]}"
        else:
            said = f"While you were away, {self.user}, I did {'one of your jobs' if len(done) == 1 else f'{len(done)} of your jobs'}: {_and([self._short(j) for j, _ in done])}. " \
                   "Say “what did you find” to hear what came of it."
            self._heard = (" ".join(r for _, r in done), self.now())
        self.say(said, False)
        if self._heard:
            self._heard = (self._heard[0], self.now())
            self.listen()

    def run(self, settle: float = 20):
        """Look after them for ever, on a thread of its own. settle: seconds after he starts, for his greeting to be over."""
        if self._stop.wait(settle):
            return
        while not self._stop.is_set():
            self._wake.clear()
            held = False
            try:
                held = self.step()
            except Exception as e:
                print(f"[repeats] {e.__class__.__name__}: {e}")
            now = self.now()
            nxt = min((j.at for j in list(self.items) if j.at and not j.paused and j.at.timestamp() > now.timestamp()), key=datetime.timestamp, default=None)
            # At least every 20 s: the PC may have slept, or they may be back.
            wait = 20.0 if nxt is None else min(20.0, max(0.05, clock.elapsed(nxt, now).total_seconds()))
            self._wake.wait(min(wait, 3.0) if held else wait)

    def close(self):
        self._stop.set()
        self._wake.set()


# ---------- words ----------
def _day_said(t: str) -> str:
    m = re.search(r"\b(?:(today|tonight|this morning|this evening)|(tomorrow))$", t)
    return "" if not m else "today" if m[1] else "tomorrow"


def sends(what: str) -> bool:
    """Whether a job may send something to someone, which is asked about each time."""
    return bool(_SENDS.search(f"{what} ")) and not _READS.match(what)


def _told_something(entry: dict) -> bool:
    """Whether what he said was the point of it. Not so for music, an app opened or a briefing that wakes them up."""
    steps = [s for s in entry.get("steps") or [] if isinstance(s, dict)]
    return entry.get("local") not in ("briefing", "wrap_up", "reading") and (not steps or any(s.get("result") == "data" for s in steps)) and bool(entry.get("reply"))


def _said_back(what: str) -> str:
    """A request turned round for Jarvis to say: "check my Gmail and tell me" -> "check your Gmail and tell you"."""
    his = {"you": "me", "your": "my", "yourself": "myself", "yours": "mine"}
    return " ".join(his.get(w.lower()) or _yours(w) for w in what.split())


def _in(text: str, what: str) -> str:
    """The tidied words `what` as they were in `text`, with its capitals and punctuation."""
    m = re.search(r"[\W_]+".join(re.escape(w) for w in re.findall(r"[^\W_]+", what)), text, re.I)
    return re.sub(r"\s+", " ", m[0]) if m else what


def _reminder(m: re.Match, text: str) -> str:
    return ("about " if m["how"] in ("about", "for") else "") + _yours(_in(text, m["what"]))


def _clock(at: datetime) -> str:
    return at.strftime("%I:%M %p").lstrip("0").replace(":00 ", " ")


def _iso(at: datetime | None) -> str:
    return at.isoformat() if at else ""


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def _lower(s: str) -> str:
    return s[:1].lower() + s[1:] if not s[1:2].isupper() else s


def _and(items: list[str]) -> str:
    return f"{', '.join(items[:-1])} and {items[-1]}" if len(items) > 1 else "".join(items)


def _or(items: list[str]) -> str:
    return f"{'; '.join(items[:-1])}; or {items[-1]}" if len(items) > 1 else "".join(items)


def make_repeats(cfg, keep: bool = True, weekend=lambda: FRIDAY) -> Repeats | None:
    """From config.yaml's `repeats:` section; on when it's missing. None when switched off."""
    if not (cfg.raw.get("repeats") or {}).get("enabled", True):
        return None
    folder = cfg.path(cfg.codex.get("workspace", "./workspace"))
    return Repeats(folder / ".jarvis_repeats.json" if keep else None, user=cfg.raw.get("user_name", "sir"), weekend=weekend)
