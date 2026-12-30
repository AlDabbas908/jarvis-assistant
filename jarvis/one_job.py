"""One job, once, at a time the user names: "at 1 tonight, build my chemistry vault". The computer wakes up for it, goes back to
sleep afterwards, and the result is ready in the morning.

- The work itself is done by whoever does it by day: a vault, research, a skill or a longer job (background.py, errands.py), each
  of which plans and asks its questions now. Its job is held in its own queue until the time comes (`holds`). What is only one
  quick thing ("open Spotify") is kept here in the user's words and done as a request, the way repeats.py does its jobs.
- What is kept here says what is to happen: moving, cancelling and "do it now" go through it. In workspace/.jarvis_one_jobs.json.
- Nothing is done twice: that a job has begun is on the disk before it begins, and one that was cut off is asked about.
- Nothing is dropped without a word: over an hour late, as after a night with the computer off, he says so and asks whether to
  do it now. Whatever couldn't be done is told too.
- At night he makes no sound: he works without a word, and tells how it went once they are there and the quiet hours are over.
- He never sends anything because of the hour: a message still waits for a yes, or for the leave given beforehand (errands.py).
"""
from __future__ import annotations

import copy
import json
import re
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from . import failures
from . import unreadable
from .request_words import after_preface
from . import proof
from .actions.pc import ActionError
from .later import read_when, say
from .repeats import KEEP_QUESTION, _and, _cap, _lower, _said_back, _told_something, sends
from .schedule import RECURS

LATE_OK = timedelta(hours=1)             # up to this late a job is simply done
AHEAD = timedelta(seconds=90)            # the computer is woken this long before
STAY_FOR = timedelta(hours=12)           # one that can't be woken is kept up from this long before
WORTH_SAYING = timedelta(minutes=30)     # a job nearer than this needs no word about sleep
SOON = timedelta(hours=1)          # set less than this ahead, it is about now, and not a job for the night
TALKING = timedelta(minutes=3)           # how long "make it 2" is about the job just talked about
OFFER_AGAIN = timedelta(hours=1)
OFFERS = 2                               # after this many questions with no answer he waits to be asked
KEEP_MISSED, KEEP_DONE = timedelta(days=14), timedelta(days=2)
ANSWERING = 120                          # seconds his question stays open
MOST = 20
WORDS = 14                               # a quick thing takes no more to say

NAMES = {"vault_maker": "vault", "research": "research", "skills": "skill", "errands": "job"}  # who does the longer ones

# ---------- what is said to him ----------
_LEAD = re.compile(r"^(?:(?:hey|ok|okay|so|and|also|then|now|well|um|uh|jarvis|sir|please|just|can you|could you|would you|will you|you should|i want you to|i need you to|i'd like you to|i would like you to|go ahead and|"
                   r"(?:schedule|set up|set|plan|queue)(?: up)? (?:a |one |this )?(?:one[- ]time |single |new )?(?:job|task)(?: for me)?(?: for| to)?)[,.:!]? )+", re.I)
_TAIL = re.compile(r"(?:,? (?:please|jarvis|sir|for me|thanks|thank you|automatically|by yourself))+$", re.I)
_STARTS = re.compile(r"(?:at|in|on|tonight|tomorrow|today|this|later|overnight|during|(?:mon|tues|wednes|thurs|fri|satur|sun)day|\d{1,2}(?::\d\d)? ?[ap]\.?m|midnight|noon)\b", re.I)
_NIGHT = re.compile(r"(?:(?:later )?tonight|overnight|during the night|in the middle of the night|(?:tonight,? )?(?:while|when) (?:i'm|i am) asleep tonight)", re.I)
_CLOCKED = re.compile(r"\d|\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|noon|midday|midnight|half|quarter|an? (?:hour|minute)|in an?|in half)\b", re.I)
_LATE_ONE = re.compile(r"\b(?:tonight|night|overnight|midnight)\b|\b(?:0?[1-5]|12)(?::\d\d)? ?a\.?m\b", re.I)
# What a longer job may start with, and what one quick thing may.
_LONG = re.compile(r"(?:build|make|create|write|draft|prepare|put together|compile|generate|organi[sz]e|sort|tidy|clean|go through|go over|look (?:into|up|through)|look at|research|find|compare|summari[sz]e|sum up|"
                   r"work (?:on|out|through)|finish|plan|collect|gather|translate|transcribe|convert|turn (?=.+ into )|rename|review|rewrite|proofread|improve|fix|update|back up|download|fill (?:in|out)|"
                   r"use (?:my|the|your)|do|analy[sz]e|calculate|figure out|get (?=.+ (?:ready|done)\b)|set up|start (?:on|working|building|making|writing)|check over|solve|study)\b", re.I)
_QUICK = re.compile(r"(?:open|launch|start|run|play|put on|pause|resume|stop|close|mute|unmute|turn|switch|show|tell me|give me|read|check|brief|wrap up|print|minimi[sz]e|arrange|skip|shuffle|refresh|sync|quiz|empty|take a screenshot)\b", re.I)
_LAST = re.compile(r"(?:open|launch|start|run|play|put on|pause|resume|stop|close|mute|unmute|turn|switch|build|empty|refresh|sync|print)\b", re.I)  # with these a time at the end is plainly theirs
# Others have a time of their own: reminders, messages, the calendar, the power.
_OTHERS = re.compile(r"(?:remind|wake|alarm|timer|message|text|whatsapp|dm|ping|email|e-mail|mail|send|reply|tell (?!me\b)|ask|call|ring|shut|restart|reboot|hibernate|sleep|sign (?:me )?out|log (?:me )?(?:out|off)|lock|book|"
                     r"set (?:an?|my|the) (?:\w+ )?(?:alarm|timer|reminder)|(?:put|turn|switch) (?:off )?(?:the |my |this )?(?:pc|computer|laptop|mac)\b|let me know (?:when|if)|tell me (?:when|if|to)|watch\b)", re.I)
_DIARY = re.compile(r"\b(?:event|appointment|meeting|reminder|alarm|timer|calendar|diary|agenda)s?\b", re.I)
_UNFINISHED = re.compile(r"\b(?:for|of|on|about|at|in|to|with|from|by|open|leaving|starting|arriving|landing|happening|showing|playing|going|free|available)$", re.I)  # the time belongs to that
_ASKED = re.compile(r"do (?:i|we|you|they)\b", re.I)
_REFERS = re.compile(r"(?:do |start |run |finish )?(?:it|that|this|them|those)(?: (?:job|one|task))?", re.I)

_IT = r"(?:it|that|this|that one|this one|(?:that|this) job)"
_THE = r"(?:(?:the|my|that|this|your|tonight's|tomorrow's|one[- ]time) )*"
_ONE = rf"{_THE}(?:(?P<name>(?!all\b|everything\b)[\w' -]+?) )??(?:job|task)s?(?: (?:for |from |set for )?(?:tonight|later|tomorrow))?"
_LIST = re.compile(r"(?:what|which|list|show(?: me)?|tell me|do you have|have you got|any)(?:'s| is| are| have| do)?(?: (?:all|the|my|your|any))*(?: (?:one[- ]time|single|scheduled))?(?: (?:jobs?|tasks?|things?))?"
                   r"(?: (?:do|have|are|is|did|i|you|we|got|set|there|to|doing|going|be|up|planned|scheduled))* ?(?:(?:for )?(?P<when>tonight|overnight|later|while i(?:'m asleep| sleep)))?", re.I)
_DID = re.compile(r"(?:so )?what (?:did|have) you (?:do|done|get done|got done|manage|finish)(?: for me)? (?:last night|overnight|in the night|during the night|tonight|while i (?:was asleep|slept|was sleeping))|"
                  r"how did (?:last night|the night|tonight)(?:'s jobs?)? go|(?:how did|did) (?:last night's|tonight's) jobs? (?:go|work)", re.I)
_OFF = re.compile(rf"(?:cancel|stop|drop|scrap|forget(?: about)?|call off|delete|remove|don't do|do not do|skip)(?: doing)? (?:(?P<it>{_IT})|(?P<all>(?:all|everything)(?: (?:of )?{_THE}(?:jobs|tasks))?(?: (?:set )?(?:for )?tonight)?)|{_ONE})(?: any ?more| tonight| for tonight)?", re.I)
_OFF_BARE = re.compile(r"(?:cancel|stop|drop|scrap|forget(?: about)?|call off|don't|do not|skip) (?P<name>.+?)(?: tonight| later| overnight)", re.I)
_NOW = re.compile(rf"(?:do|start|run|begin) (?:(?P<it>{_IT})|{_ONE}) (?:(?:right )?now|straight away|already|immediately)|(?:do|start) (?P<it2>{_IT}) now instead", re.I)
_MOVE = re.compile(rf"(?:(?:no|actually|sorry|wait)[, ]+)*(?:make|move|change|push|shift|do|start|run|set|reschedule|bring)(?: back| forward)? (?:(?P<it>{_IT})|{_ONE})(?: back| forward)?(?: to| for)? (?P<new>.+?)(?: instead)?", re.I)
_NO_AT = re.compile(r"(?:(?:no|actually|sorry|wait|i meant|i mean)[, ]+)+(?P<new>.+?)(?: instead)?", re.I)
_BARE = re.compile(r"(?:at )?(\d{1,2})(?::(\d\d))?(?: o'clock)?")
_SPARE = frozenset("a an the my your that this it to of for on at in me i you is with from and job task tonight later tomorrow build make do some all about please into".split())


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[^\W_]+", text.lower()) if w not in _SPARE}


def _iso(at: datetime) -> str:
    return at.isoformat(timespec="seconds")


def at_time(due: datetime, now: datetime) -> str:
    """ "tonight at 1 AM": the small hours belong to the night before, as people say it."""
    evening = now if now.hour >= 5 else now - timedelta(days=1)
    clock = say(due, due)
    if clock != "at midnight" and due.hour < 5 and due.date() == evening.date() + timedelta(days=1):
        return f"tonight {clock}"
    return say(due, now)


@dataclass
class Item:
    id: str
    what: str                # as the user would ask for it now
    due: str                 # ISO local time
    made: str
    how: str = "plain"       # or who does it, one of NAMES
    state: str = "waiting"   # setting (it is being planned), asking (who does it needs an answer first), waiting, running, missed, done, failed
    title: str = ""          # what a longer job is called
    said: str = ""           # how it went, for one that is told here
    told: bool = True        # whether they have heard how it went
    cut: bool = False        # it had begun when he was closed
    busy: bool = False       # or something else went on at that time
    asks: bool = False       # what came of it waits for a yes
    theirs: str = ""         # what the user said when they set it, word for word. `what` may be a model's version of that
    because: str = ""        # what happened that it was for ("Omar messaged you on WhatsApp"), rather than a time (reactions.py)
    game: bool = False       # it may be done during a game, as that is what it was for
    power: str = ""          # what is to become of the computer, which takes a minute's warning rather than a question
    offered: int = 0
    offered_at: str = ""
    ended: str = ""
    rows: list[dict] = field(default_factory=list)
    group: str = ""

    @property
    def at(self) -> datetime:
        return datetime.fromisoformat(self.due)


class OneJobs:
    deeds = None

    def __init__(self, path: Path | None = None, user: str = "sir", now=datetime.now, night: str = "01:00", quiet_from="23:00", quiet_until="07:00", waker=None):
        from .headsup import _clock

        self.path, self.user, self.now, self.waker = path, user, now, waker
        self.night, self.quiet_from, self.quiet_until = _clock(night), _clock(quiet_from), _clock(quiet_until)
        self.items: list[Item] = []
        self.on: Item | None = None           # the quick one being done now
        self.card: dict | None = None
        # Brain:
        self.workers = lambda: {}             # who does the longer ones, by name; only those there are
        self.history = lambda: ()
        self.last_request = lambda: None      # for "do that at 1 tonight"
        self.ask = None                       # ask(question, yes, no): his own question, with what to do about either answer
        self.repeating = lambda: ""           # the jobs that repeat, for "what jobs do you have?"
        # Main, once there is a voice:
        self.do = None                        # do(what, lead, quiet): has it done as a request, and returns its log entry (None: it failed)
        self.say = None
        self.offer = lambda text, check: check() and self.say(text, None) is not False
        self.listen = lambda: None
        self.free = lambda: True              # nothing else is going on
        self.own_words = lambda: ""           # what the user is saying now, for `theirs`
        self.playing = lambda: False          # nothing is going on but a game
        self.power = None                     # power(what, lead): switches the computer off in a minute, and says so
        self.working = lambda: False          # any of his longer jobs is being worked on now
        self.unasked = lambda: False          # whether he may send without asking when it comes to that (always_allow.py)
        self.at_it = lambda: False            # something one of these set going is still being made
        self.clear = lambda: True             # and he may speak up
        self.away = lambda: False
        self.asking = lambda: None            # the question about sending something that is open, if one is (a Pending)
        self._about: tuple[str, datetime] | None = None
        self._leads: dict[str, str] = {}      # what he says of what has happened, before he does what was asked for then
        self._held: set[str] = set()          # came due while something else was going on
        self._parked: dict[str, object] = {}  # jobs that wait for "send it"
        self._gone: dict[str, dict] = {}      # what was called off, as its queue had it, for "undo that"
        self._lock = threading.RLock()
        self._wake, self._stop = threading.Event(), threading.Event()
        self._load()

    # ---------- what is kept ----------
    def _load(self):
        try:
            for d in json.loads(self.path.read_text(encoding="utf-8")) if self.path and self.path.exists() else []:
                item = Item(**{k: v for k, v in d.items() if k in Item.__dataclass_fields__})
                item.at
                if item.state == "setting":
                    item.state = "waiting"
                if item.state == "running" and item.how == "plain":  # perhaps done, perhaps not
                    item.state, item.cut = "missed", True
                self.items.append(item)
        except (OSError, ValueError, TypeError, AttributeError, RecursionError, OverflowError):
            self.items.clear()  # do not run a partial queue
            unreadable.keep(self.path, move=True, ending=".unreadable")

    def _save(self):
        if not self.path:
            return
        with self._lock:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                new = self.path.with_suffix(".tmp")
                new.write_text(json.dumps([asdict(i) for i in self.items], ensure_ascii=False), encoding="utf-8")
                new.replace(self.path)
            except OSError as e:
                print(f"(jobs for later couldn't be saved: {e})")

    def get(self, id: str) -> Item | None:
        return next((i for i in self.items if i.id == id), None)

    def coming(self) -> list[Item]:
        """Those still to be done, soonest first."""
        return sorted((i for i in self.items if i.state in ("asking", "waiting", "missed")), key=lambda i: i.due)

    def snapshot(self) -> dict[str, dict]:
        """For "undo that" (deeds_kept.py)."""
        return {i.id: {k: getattr(i, k) for k in ("id", "what", "due", "made", "how", "title")} for i in self.coming() if not i.because}

    def put(self, id: str, d: dict | None):
        """Have it as it was, or take it away with None. ValueError (speakable) if it can't be."""
        with self._lock:
            item = self.get(id)
            if d is None:
                if item:
                    self._cancel(item)
                return
            if item:
                self._move(item, datetime.fromisoformat(d["due"]))
                return
            item = Item(**d)
            if item.how != "plain":
                worker, job = self.workers().get(item.how), self._gone.pop(id, None)
                if not worker or not job:
                    raise ValueError(f"I can't bring that one back, {self.user}. Ask me for it again.")
                with worker._lock:
                    worker.jobs.append(job)
                    worker._save()
            self.items.append(item)
            self._save()
        self._wake.set()

    # ---------- the queues of those who do the work ----------
    def attach(self):
        """Have every queue leave jobs that are for later to this, before any of them begins."""
        for worker in self.workers().values():
            worker.held, worker.hush = self.holds, self.hushed
        if errands := self.workers().get("errands"):
            errands.for_later = lambda job: self._about_sleep(datetime.fromisoformat(job["at"])) if job.get("by") and self.get(job["by"]) else ""

    def holds(self, job: dict) -> bool:
        """Whether its queue is to leave this job alone for now."""
        item = self.get(job.get("by") or "")
        return item is not None and item.state in ("setting", "asking", "waiting", "missed")

    def hushed(self, job: dict) -> bool:
        """Whether how it went, or what it wants to know, can wait for the morning."""
        return bool(job.get("by")) and self.quiet()

    def quiet(self) -> bool:
        t, a, b = self.now().time(), self.quiet_from, self.quiet_until
        return a <= t or t < b if a > b else a <= t < b

    def _job(self, item: Item) -> dict | None:
        worker = self.workers().get(item.how)
        if not worker:
            return None
        with worker._lock:
            return next((j for j in reversed(worker.jobs) if j.get("by") == item.id), None)

    @staticmethod
    def _has_question(name: str, worker) -> bool:
        """Whether that one asked for something before it can begin."""
        if name == "vault_maker":
            return any(x and worker.clock() < x[-1] for x in (worker._sure, worker._which, worker._dropping))
        return bool(getattr(worker, "_offered", None))

    def _catch(self, item: Item, call) -> str | None:
        """What `call` says, with the job it leaves in the queue kept for this item's time."""
        worker = self.workers()[item.how]
        worker.held, worker.hush = self.holds, self.hushed
        with worker._lock:
            before = {id(j) for j in worker.jobs}
            said = call()
            new = [j for j in worker.jobs if id(j) not in before and j["state"] == "waiting"]
            if new:
                new[-1].update(by=item.id, not_before=item.due)
                item.state = "waiting"
                worker._save()
            elif self._has_question(item.how, worker):
                item.state = "asking"
            else:
                item.state = ""
        return said

    def follow(self, name: str, text: str, call) -> str | None:
        """What a worker says to `text`. If that settles what it had asked about a job for later, the job waits for its time."""
        from .actions.runner import confirm_reply

        with self._lock:
            item = next((i for i in reversed(self.items) if i.state == "asking" and i.how == name), None)
            again = item is not None and self._who(text) == name
            more = again and name == "vault_maker" and bool(_words(text) & _words(item.what) - {"vault", "notes"}) and not re.search(r"\bnow\b", text, re.I)
            if item is None or again and not more:  # asked for again, or something else
                if item:
                    self.items.remove(item)
                    self._save()
                return call()
            asked = self._has_question(name, self.workers()[name])
            said = self._catch(item, call)
            if said is None and asked and confirm_reply(text) == "no":
                said, item.state = f"Very well, {self.user}. I won't do that then.", ""
            if item.state == "waiting":
                said = self._settled(item)
            elif said is None or item.state:  # about something else, or another question
                item.state = "asking"
            else:  # they said no
                self.items.remove(item)
            self._save()
        self._wake.set()
        return said

    def called_off(self, name: str):
        """They said "never mind" to what that worker had asked."""
        with self._lock:
            self.items = [i for i in self.items if not (i.state == "asking" and i.how == name)]
            self._save()

    def decline(self) -> str | None:
        """ "Never mind" to what is needed for the job just set (what to say), or None if nothing was asked."""
        item = self.get(self._about[0]) if self._about and self.now() - self._about[1] < TALKING else None
        if not item or item.state != "asking":
            return None
        self._cancel(item)
        return f"Very well, {self.user}. I won't do that then."

    # ---------- understanding ----------
    def _time(self, said: str, now: datetime) -> tuple[datetime, bool] | None:
        """(the moment, whether they gave a time of day), or None."""
        said = re.sub(r"\s+", " ", said.replace(",", " ").replace("’", "'")).strip(" .!?:")
        if RECURS.search(said.lower()):
            return None
        if _NIGHT.fullmatch(said):
            due = datetime.combine(now.date(), self.night)
            return (due if due > now else due + timedelta(days=1)), False
        due = read_when(said, now)
        return (due, bool(_CLOCKED.search(said))) if due else None

    def split(self, text: str) -> tuple[str, datetime] | None:
        """A request without the time it is to be done at, and that time: "at 1 tonight, build my chemistry vault". None if it isn't one,
        if the time may belong to what is asked for, or if someone else sees to it (reminders, messages, the calendar, the power)."""
        now = self.now()
        t = re.sub(r"\s+", " ", text.replace("’", "'")).strip(" .!")
        t = _TAIL.sub("", _LEAD.sub("", t)).strip(" .!")
        asks = t.endswith("?")
        t = t.rstrip(" ?")
        if asks and not re.match(r"\W*(?:can|could|will|would) you\b", text.strip(), re.I) or RECURS.search(t.lower()):
            return None
        words = t.split(" ")
        if _STARTS.match(t):
            for n in range(min(9, len(words) - 1), 0, -1):
                got = self._time(" ".join(words[:n]), now)
                if got:
                    what = _LEAD.sub("", " ".join(words[n:]).lstrip(" ,:"))
                    return (what, got[0]) if self._fits(what, got[1]) else None
            return None
        for n in range(min(9, len(words) - 1), 0, -1):
            tail = " ".join(words[-n:])
            got = self._time(tail, now) if _STARTS.match(tail) else None
            if got:
                what = _TAIL.sub("", " ".join(words[:-n])).rstrip(" ,")
                plain = _LAST.match(what) or _REFERS.fullmatch(what) or self._who(what) or got[1] and _LATE_ONE.search(tail)
                return (what, got[0]) if plain and not _UNFINISHED.search(what) and self._fits(what, got[1]) else None
        return None

    def _fits(self, what: str, clocked: bool) -> bool:
        if not what or self._time(what, self.now()) or _OTHERS.match(what) or _DIARY.search(what) or _ASKED.match(what) or len(what.split()) > 80:
            return False
        if _REFERS.fullmatch(what):
            return True
        return bool(_LONG.match(what) or self._who(what)) or clocked and bool(_QUICK.match(what)) and " " in what

    def _who(self, what: str) -> str:
        """Which of those who do longer things this is plainly for, or ""."""
        there = self.workers()
        if "vault_maker" in there and there["vault_maker"].builds(what):
            return "vault_maker"
        if "skills" in there and (there["skills"].wants(what) or ("",))[0] == "start":
            return "skills"
        if "research" in there:
            from .research import understand

            if (understand(what) or ("",))[0] == "start":
                return "research"
        return ""

    def _how(self, what: str) -> str:
        """Who is to do it."""
        who = self._who(what)
        if who:
            return who
        quick = _QUICK.match(what) and not (_LONG.match(what) and not re.match(r"(?:start|turn)\b", what, re.I)) and len(what.split()) <= WORDS and not re.search(r"\bthen\b", what, re.I) and not sends(what)
        return "plain" if quick or not (errands := self.workers().get("errands")) or errands.unable() else "errands"

    def wants(self, text: str) -> bool:
        """Whether this sets a job, which may take a while to plan."""
        return self.on is None and self.split(text) is not None

    def is_quick(self, text: str) -> bool:
        """Whether setting it takes no model."""
        got = self.split(text)
        return bool(got) and not _REFERS.fullmatch(got[0]) and self._how(got[0]) != "errands"

    # ---------- setting one ----------
    def set(self, text: str) -> tuple[str, str]:
        """(kind, what to say) for a request that `wants` took. kind "ask": there is a question open."""
        got = self.split(text)
        return self.add(*got) if got else ("data", f"I didn't catch when that should be, {self.user}.")

    def add(self, what: str, due: datetime) -> tuple[str, str]:
        from .commands import classify

        self.card, now = None, self.now()
        what = what.strip().strip(",.;: ")
        if _REFERS.fullmatch(what):
            what = self.last_request() or ""
            if not what or self.split(what) or _OTHERS.match(what):
                return "data", f"Tell me what to do then, {self.user}, with the time."
        if classify(what) in ("quit", "stop", "end"):
            return "data", f"I can't do that one by myself, {self.user}."
        if due <= now:
            return "data", f"That time has gone, {self.user}. Give me one that's still to come."
        worker = self.workers().get(self._how(what))
        if getattr(worker, "budget", None) and (question := worker.budget.ask(worker, lambda: self.add(what, due)[1])):
            return "ask", question
        with self._lock:
            same = next((i for i in self.coming() if i.what.lower() == what.lower()), None)
            if same:
                if same.at == due and same.state == "waiting":
                    return "data", f"I have that one already, {self.user}, for {at_time(due, now).removeprefix('at ')}."
                if same.state != "asking":
                    return "data", self._move(same, due)
                self.items.remove(same)
            if len(self.coming()) >= MOST:
                return "data", f"You have {MOST} jobs set already, {self.user}. Cancel one first."
            item = Item(uuid.uuid4().hex[:8], what, _iso(due), _iso(now), self._how(what), "setting", theirs=self.own_words())
            self.items.append(item)
        try:
            kind, said = self._hand_over(item)
        except Exception:
            self._drop(item)
            raise
        if item.state:
            self._touch(item)
        else:
            self._drop(item)
        return kind, said

    def happened(self, what: str, because: str, theirs: str = "", lead: str = "", during_game: bool = False, power: str = "") -> Item:
        """Do this as soon as nothing else is going on, as what it was to wait for has happened (reactions.py). lead: what he says first, which isn't kept."""
        now = _iso(self.now())
        item = Item(uuid.uuid4().hex[:8], what, now, now, theirs=theirs, because=because, game=during_game, power=power)
        with self._lock:
            self.items.append(item)
            self._leads[item.id] = lead
            self._save()
        self._wake.set()
        return item

    def _hand_over(self, item: Item) -> tuple[str, str]:
        if item.how == "plain":
            item.state = "waiting"
            return "data", self._settled(item)
        worker = self.workers()[item.how]
        if item.how == "errands":
            self.attach()
            kind, said = worker.start(item.what, list(self.history())[-3:], at=item.at, by=item.id)
            job = worker.find(item.id)
            if job:
                item.title, item.state = job["title"], "waiting"
                self.card = worker.card
            else:
                item.state = ""  # it is on that already, or has too many
            return kind, said
        said = self._catch(item, lambda: worker.start(item.what, list(self.history())) if item.how == "skills" else worker.handle(item.what))
        self.card = worker.card
        if item.state == "waiting":
            return "data", self._settled(item)
        if item.state == "asking":
            return "data", f"I can do that {at_time(item.at, self.now())}. {said}"
        return "data", said or f"I didn't catch what to do then, {self.user}."

    def _settled(self, item: Item) -> str:
        said = f"{_cap(at_time(item.at, self.now()))}, I'll {_lower(_said_back(item.what))}, {self.user}."
        if item.how == "plain" and sends(item.what):
            said += f" I'll ask you before anything goes{', unless always allow is still on then' if self.unasked() else ''}."
        return said + self._about_sleep(item.at)

    def _about_sleep(self, due: datetime) -> str:
        """What to do with the computer until then, if that matters."""
        if due - self.now() < WORTH_SAYING or not self.waker:
            return ""
        way = self.waker.way()
        if way == "wake":
            return " The computer may go to sleep, as I'll wake it for that. Just don't shut it down."
        if way == "stay" and due - self.now() <= STAY_FOR:
            return " I'll keep the computer awake for it, so leave it on, plugged in and open."
        return " Leave the computer on, plugged in and open for that: I can't be sure to wake it up."

    def _touch(self, item: Item):
        self._about = (item.id, self.now())
        self._save()
        self._wake.set()

    def _drop(self, item: Item):
        with self._lock:
            self.items = [i for i in self.items if i is not item]
            self._save()

    # ---------- seeing to them ----------
    def handle(self, text: str) -> str | None:
        """What to say if this lists, moves, starts or cancels jobs set for later, else None. No model."""
        self.card = None
        if self.on:
            return None
        t = re.sub(r"\s+", " ", re.sub(r"[?!.,]+(?=\s|$)", "", text.replace("’", "'"))).strip()
        t = _TAIL.sub("", re.sub(r"^(?:(?:hey|ok|okay|so|and|jarvis|please|just|can you|could you|will you) )+", "", t, flags=re.I))
        with self._lock:
            said = self._manage(t)
            if said is None:
                self._about = None
            return said

    def _manage(self, t: str) -> str | None:
        there = self.coming()
        if re.fullmatch(r"(?:(?:mate|hey|so) )*(?:how did (?:the|my) overnight job go(?: then)?|"
                        r"(?:show )?(?:me )?(?:my |the )?(?:overnight )?job report)", after_preface(t), re.I):
            return self._night_report() or f"I have no recent job for later to report, {self.user}."
        if _DID.fullmatch(t):
            return self._night_report()
        m = _LIST.fullmatch(t)
        jobs = bool(re.search(r"\bjobs?\b", t, re.I))  # "what do I have tonight" is about the calendar, and "my tasks" about school
        if m and (jobs and (there or m["when"]) or m["when"] and re.search(r"\bset\b", t, re.I) or m["when"] and there and re.search(r"\byou\b", t, re.I) and not re.search(r"\b(?:i|my|we)\b", t, re.I)):
            return self._listed()
        if not there:
            return None
        recent = self.get(self._about[0]) if self._about and self.now() - self._about[1] < TALKING else None
        recent = recent if recent in there else None
        for rx, does in ((_NOW, self.start_now), (_OFF, self._cancelled), (_OFF_BARE, self._cancelled), (_MOVE, None)):
            m = rx.fullmatch(t)
            if not m:
                continue
            g = m.groupdict()
            new = self._new_time(g["new"], recent or there[0]) if does is None else None
            if does is None and new is None:
                continue
            if g.get("all"):
                return self._all_off(there) if re.search(r"\b(?:jobs|tasks|tonight)\b", t, re.I) else None
            if does == self._cancelled and g.get("it") and re.match(r"(?:skip|stop|delete|remove)\b", t, re.I):
                continue  # a song, or what he is saying
            if g.get("it") or g.get("it2"):
                found = [recent] if recent else []
            elif g.get("name"):
                found = self._named(g["name"], there)
            else:  # "the job"
                errands = self.workers().get("errands")
                found = [] if errands and errands.working() else [recent] if recent else there
            if not found:
                continue
            if len(found) > 1:
                return f"Which one, {self.user}: {self._each(found[:4])}? Say its name with that."
            return does(found[0]) if does else self._move(found[0], self._new_time(g["new"], found[0]))
        m = _NO_AT.fullmatch(t) if recent else None
        new = self._new_time(m["new"], recent) if m else None
        return self._move(recent, new) if new else None

    @staticmethod
    def _named(name: str, there: list[Item]) -> list[Item]:
        want = _words(name)
        return [i for i in there if want and want <= _words(f"{i.what} {i.title} {NAMES.get(i.how, '')}")]

    def _new_time(self, said: str, item: Item) -> datetime | None:
        """ "2" for a job at 1 AM is 2 AM: the one nearest to what it was."""
        said, now = said.strip().lower(), self.now()
        m = _BARE.fullmatch(said)
        if m and int(m[1]) <= 12 and int(m[2] or 0) < 60:
            day = item.at.replace(hour=int(m[1]) % 12, minute=int(m[2] or 0))
            day = max(day, day.replace(year=now.year, month=now.month, day=now.day))
            near = [d for k in range(-3, 4) if (d := day + timedelta(hours=12 * k)) > now]
            return min(near, key=lambda d: abs(d - item.at))
        got = self._time(said, now)
        return got[0] if got else None

    def _move(self, item: Item, due: datetime) -> str:
        with self._lock:
            item.due, item.offered, item.cut, item.busy = _iso(due), 0, False, False
            job = self._job(item)
            if job:
                worker = self.workers()[item.how]
                with worker._lock:
                    job["not_before"] = item.due
                    if "at" in job:
                        job["at"] = item.due
                    worker._save()
            if item.state == "missed":
                item.state = "waiting"
            self._held.discard(item.id)
            self._touch(item)
        return f"Moved, {self.user}. {_cap(at_time(due, self.now()))} it is." + self._about_sleep(due)

    def start_now(self, item: Item) -> str:
        if item.state == "asking":
            return f"I need an answer first, {self.user}, before I can start on that."
        with self._lock:
            item.due, item.state, item.cut, item.busy = _iso(self.now()), "waiting", False, False
            self._save()
        self._wake.set()
        return f"Very well, {self.user}. I'm starting on it."

    def _cancel(self, item: Item):
        with self._lock:
            worker, job, stop = self.workers().get(item.how), self._job(item), None
            if job:
                with worker._lock:
                    self._gone[item.id] = copy.deepcopy(job)
                    stop = worker.stop_job(job)
            self._drop(item)
        if stop:
            stop()
        self._wake.set()

    def _cancelled(self, item: Item) -> str:
        self._cancel(item)
        return f"Cancelled, {self.user}: I won't {_lower(self._short(item))}."

    def _all_off(self, there: list[Item]) -> str:
        for item in there:
            self._cancel(item)
        return self._cancelled(there[0]) if len(there) == 1 else f"All {len(there)} are cancelled, {self.user}."

    @staticmethod
    def _short(item: Item, most: int = 12) -> str:
        words = _said_back(item.what).split()
        return " ".join(words[:most]) + ("..." if len(words) > most else "")

    def _each(self, items: list[Item]) -> str:
        return "; ".join(f"{_lower(self._short(i))}, {self._when(i)}" for i in items)

    def _when(self, item: Item) -> str:
        return "not done yet" if item.state == "missed" else at_time(item.at, self.now()) + (", once you've answered me" if item.state == "asking" else "")

    def _listed(self) -> str:
        there, more = self.coming(), self.repeating()
        if not there:
            return more or f"There's nothing set for later, {self.user}. Say something like: at 1 tonight, build my chemistry vault."
        if len(there) == 1:
            self._about = (there[0].id, self.now())
            said = f"One job, {self.user}: {self._each(there)}."
        else:
            self.card = {"title": "Set for later", "text": "\n".join(f"- **{_cap(self._when(i))}**: {_said_back(i.what)}" for i in there)}
            said = f"{len(there)} jobs, {self.user}: {self._each(there[:4])}{f'; and {len(there) - 4} more' if len(there) > 4 else ''}."
        return f"{said} {more}".strip()

    def about(self) -> str:
        """For the prompts."""
        said = []
        if there := self.coming():
            said.append("Jobs you are to do by yourself once, at a set time (the `one_job` action changes these): " + "; ".join(
                f"{self._when(i)}: {i.what}" for i in there) + ".")
        done = [i for i in self.items if i.state in ("done", "failed") and i.how == "plain" and i.told and self.now() - datetime.fromisoformat(i.ended) < timedelta(hours=12)]
        if done:
            said.append("Jobs you did by yourself at a set time, and what came of them: " + "; ".join(f"{i.what}: {i.said or i.state}" for i in done[-3:]))
        return "\n".join(said)

    # ---------- for a model's plan ----------
    def act(self, do: str, what: str = "", when: str = "", which: str = "") -> tuple[str, str]:
        """The `one_job` action: (kind, what to say). Raises ValueError (speakable)."""
        self.card = None
        if self.on:
            raise ValueError("That's one of my jobs for later already, so I haven't set another.")
        do = {"cancel": "stop", "delete": "stop", "move": "change", "start": "now", "": "add", "set": "add"}.get(do.strip().lower(), do.strip().lower())
        if do == "list":
            return "data", self._listed()
        got = self._time(when, self.now()) if when.strip() else None
        if do == "add":
            if not got:
                raise ValueError("I didn't catch when to do that, or that time has gone.")
            if not what.strip():
                raise ValueError("I didn't catch what to do then.")
            return self.add(what, got[0])
        there = self.coming()
        if re.fullmatch(r"(?:all|everything|all of them)", which.strip().lower()) and do == "stop" and there:
            return "data", self._all_off(there)
        recent = self.get(self._about[0]) if self._about else None
        found = self._named(which, there) if which.strip() else [recent] if recent in there else there
        if not found:
            return "data", f"I have no job like that set for later, {self.user}."
        if len(found) > 1:
            return "data", f"Which one, {self.user}: {self._each(found[:4])}?"
        if do == "stop":
            return "data", self._cancelled(found[0])
        if do == "now":
            return "data", self.start_now(found[0])
        if do == "change":
            if not got:
                raise ValueError("I didn't catch when it should be instead.")
            return "data", self._move(found[0], got[0])
        raise ValueError("I didn't catch what to do about that job.")

    # ---------- when the time comes ----------
    def step(self) -> bool:
        """Whatever is to be done now. Returns whether something is waiting for a better moment."""
        self._follow_up()
        waiting = False
        for item in self.coming():
            now = self.now()
            if item.state == "missed" or item.at > now or item not in self.items:
                continue
            if item.state == "asking" and not self._last_try(item):
                continue
            if now - item.at > LATE_OK:
                with self._lock:
                    item.state, item.busy = "missed", item.id in self._held
                    self._held.discard(item.id)
                    self._save()
                continue
            if item.how != "plain":
                self._release(item)
            elif item.power and self.working():
                item.due, waiting = _iso(now), True  # he is still working on something for them, and that would end it
            elif self.free() or item.game and self.playing():
                self._run(item)
            else:
                self._held.add(item.id)
                waiting = True
        self._power()
        self._tell()
        self._offer()
        return waiting

    def _last_try(self, item: Item) -> bool:
        """It is time, and what was asked is still open. Perhaps the files are there by now."""
        with self._lock:
            if item.how == "vault_maker" and item.how in self.workers() and self.now() - item.at <= LATE_OK:
                self._catch(item, lambda: self.workers()[item.how].handle(item.what, here=False))
                if item.state == "waiting":
                    self._save()
                    return True
            self._over(item, "failed", "I still needed an answer from you before I could start.")
        return False

    def _release(self, item: Item):
        """Let the one who does it begin."""
        with self._lock:
            worker, job = self.workers().get(item.how), self._job(item)
            self._held.discard(item.id)
            if not worker or not job:
                self._over(item, "failed", "What does that kind of job is switched off now, or has lost it.")
                return
            item.state = "running"
            self._save()
        self._power()  # before it begins, or the computer may be asleep again by then
        with worker._lock:
            for k in ("not_before", "at"):
                job.pop(k, None)
            worker._save()
            worker._go()

    def _run(self, item: Item):
        """Have it done as a request. That it has begun is on the disk first."""
        with self._lock:
            self._held.discard(item.id)
            item.state = "running"
            self._save()
        self._power()
        soon = item.at - datetime.fromisoformat(item.made) < SOON  # "pause it in ten minutes": whoever set it is still up
        quiet, before = self.quiet() and not soon or self.away() or not self.clear() and not (item.game and self.playing()), self.asking()
        lead = self._leads.pop(item.id, "") or (f"{item.because}, {self.user}." if item.because else f"Your {say(item.at, item.at).removeprefix('at ')} job, {self.user}.")
        if item.power:
            try:
                self.power(item.power, lead)
                self._over(item, "done", told=True)
            except Exception as e:
                self._over(item, "failed", str(e) if isinstance(e, ActionError) else failures.caught(e))
            return
        self.on, entry = item, None
        try:
            entry = self.do(item.what, lead, quiet)
        finally:
            self.on = None
            asked = self.asking() if entry else None
            asked = asked if asked is not before else None  # one from earlier isn't about this
            steps = [s for s in (entry or {}).get("steps") or [] if isinstance(s, dict)]
            item.rows = proof.actions(steps)
            if asked and getattr(asked, "rest", None):
                from .actions.runner import _to_come
                from .hud.stage import describe

                item.rows.extend(proof.row(describe(a), "Not done", "Waiting for your answer.") for a in _to_come(asked.rest))
            if entry is None or entry.get("error"):
                key = (entry or {}).get("error_kind")
                self._over(item, "failed", failures.explain(key), told=False)
            elif asked:
                asked.expires = time.time() + KEEP_QUESTION.total_seconds()
                asked.parked = quiet
                self._parked[item.id], item.asks = asked, True
                self._over(item, "done", asked.question, told=not quiet)
                if not quiet:
                    self.listen()
            elif any(s.get("result") == "ask" for s in steps):
                self._over(item, "failed", "It needed an answer from you, so I left it.", told=not quiet)
                if not quiet:
                    self.listen()
            elif any(s.get("error") for s in steps):
                self._over(item, "failed", str(entry.get("reply") or failures.UNKNOWN), told=not quiet)
            else:
                said = str(entry.get("reply") or "") if _told_something(entry) else ""
                self._over(item, "done", said, told=not quiet or soon and not said and not item.because and len(item.rows) <= 1)

    def _over(self, item: Item, state: str, said: str = "", told: bool = False):
        with self._lock:
            item.state, item.said, item.told, item.ended = state, said, told, _iso(self.now())
            self._save()

    def _follow_up(self):
        """What became of those the others are doing. They tell that themselves (see hushed)."""
        now = self.now()
        with self._lock:
            before = len(self.items)
            for item in list(self.items):
                if item.how != "plain" and item.state in ("waiting", "running", "missed") and item.how in self.workers():
                    job = self._job(item)
                    if job is None:  # called off over there
                        self.items.remove(item)
                    elif item.state == "running" and job["state"] in ("done", "failed"):
                        self._over(item, job["state"], told=True)
                if item.state in ("done", "failed") and item.told and now - datetime.fromisoformat(item.ended) > KEEP_DONE:
                    self.items.remove(item)
                elif item.state == "missed" and now - item.at > KEEP_MISSED:
                    self._cancel(item)
            if len(self.items) != before:
                self._save()

    # ---------- the computer ----------
    def _working(self, item: Item) -> bool:
        """Whether a job that has begun is being worked on, rather than waiting for something."""
        if item.how == "plain":
            return True
        worker, job = self.workers().get(item.how), self._job(item)
        return bool(worker and job) and (job["state"] == "running" or worker._ready(job))

    def _power(self):
        """See that the computer is up for the next one, and until the last is done."""
        if not self.waker:
            return
        now, going = self.now(), [i for i in self.items if i.state == "running"]
        times = [i.at for i in self.coming() if i.state != "missed" and i.at > now]
        for item in going:  # one that waits for the plan goes on by itself
            job = self._job(item)
            if job and job["state"] == "waiting" and job.get("not_before") and (at := datetime.fromisoformat(job["not_before"])) > now:
                times.append(at)
        nxt = min(times, default=None)
        up = nxt - AHEAD if nxt else None
        self.waker.at(up if up and up > now else None)
        self.waker.hold(not self._stop.is_set() and (any(self._working(i) for i in going) or bool(nxt) and (nxt - now <= AHEAD + timedelta(seconds=30) or nxt - now <= STAY_FOR and self.waker.way() == "stay") or self.at_it()))

    # ---------- telling ----------
    def _tell(self):
        """How it went, once they are there to hear it."""
        news = [i for i in self.items if i.state in ("done", "failed") and not i.told]
        if not news or self.say is None or self.quiet() or self.away() or not self.clear():
            return
        kept = next((i for i in news if self._live(i)), None)
        news = [kept] if kept else news  # one that ends in a question is told by itself
        said = " ".join(self._how_it_went(i) for i in news[:5]) + (f" And {len(news) - 5} more, which are on your display." if len(news) > 5 else "")
        with self._lock:
            for i in news:
                i.told = True
            self._save()
        if kept:
            self._parked.pop(kept.id).parked = False
        self.say(said, proof.combine([self._card(i) for i in news]))
        if kept:
            self.listen()

    def _card(self, item):
        title = _cap(_said_back(item.what))
        rows = item.rows or [proof.row(title, "Not done" if item.state == "failed" else "Needs you" if item.asks else "Unchecked",
                                       item.said if item.state == "failed" else "No separate check was recorded.")]
        return proof.card(title, rows, item.said if item.asks or not item.rows else "", key=item.id, deeds=self.deeds, group=item.group)

    def _live(self, item: Item) -> bool:
        """Whether a yes would still send what this one got ready."""
        return item.id in self._parked and self.asking() is self._parked[item.id]

    def _how_it_went(self, item: Item) -> str:
        what, at = _lower(self._short(item)), say(item.at, item.at)
        if not item.asks and item.state == "done" and (item.group or len(item.rows) > 1) and (
                not item.rows or any(r["state"] != "Checked" for r in item.rows)):
            return f"I couldn't verify every step of your job {at}, {self.user}. The details are on your display."
        if item.state == "failed" and len(item.rows) > 1:
            return f"Some of your job {at} didn't work, {self.user}. The details are on your display."
        if item.because:
            if item.asks:
                return f"{item.because}, {self.user}, and what you wanted then is ready: {what}. " + (item.said if self._live(item) else "The question about it has lapsed, so nothing was sent. Ask me for it again.")
            return f"{item.because}, {self.user}, " + (f"but I couldn't {what}. {item.said}" if item.state == "failed" else f"so I did what you asked: {what}. {item.said}").strip()
        if item.asks:
            return f"The job for {at.removeprefix('at ')} is ready, {self.user}: {what}. " + (item.said if self._live(item) else "The question about it has lapsed, so nothing was sent. Ask me for it again.")
        if item.state == "failed":
            return f"I couldn't {what} {at}, {self.user}. {item.said}".strip()
        return f"I did what you set for {at.removeprefix('at ')}, {self.user}: {what}. {item.said}".strip()

    def _night_report(self) -> str | None:
        now = self.now()
        done = [i for i in self.items if i.state in ("done", "failed") and now - datetime.fromisoformat(i.ended) < timedelta(hours=18)]
        going = [i for i in self.items if i.state == "running"]
        missed = [i for i in self.items if i.state == "missed"]
        if not (done or going or missed):
            return None
        said, cards = [], []
        for i in done:
            job = self._job(i)
            if i.how != "plain" and job:
                worker = self.workers()[i.how]
                said.append(worker.report(job))
                if worker.card:
                    cards.append(worker.card)
            else:
                said.append(self._how_it_went(i))
                cards.append(self._card(i))
                if self._live(i):
                    self._parked.pop(i.id).parked = False
            i.told = True
        self._save()
        if cards:
            self.card = proof.combine(cards)
        if going:
            said.append(f"I'm still on this: {_and([_lower(self._short(i)) for i in going])}.")
        if missed:
            said.append(f"I haven't done this: {_and([_lower(self._short(i)) for i in missed])}. Say do the job now, if you want it.")
        return " ".join(said)

    def _offer(self):
        """One whose time went by without him: say so, and ask."""
        now = self.now()
        item = next((i for i in self.coming() if i.state == "missed" and i.offered < OFFERS and (not i.offered_at or now - datetime.fromisoformat(i.offered_at) > OFFER_AGAIN)), None)
        if not item or self.say is None or self.ask is None or self.quiet() or self.away() or not self.clear():
            return
        what, was = self._short(item), at_time(item.at, now) if item.at.date() == now.date() else say(item.at, item.at) + (" yesterday" if (now.date() - item.at.date()).days == 1 else f" on {item.at:%A}")
        why = "Something else was going on" if item.busy else "I wasn't running then, or the computer was off or asleep"
        if item.because:
            question = f"{item.because}, {self.user}, and I was cut off in the middle of what you wanted then: {_lower(what)}. I can't tell whether it got done. Shall I do it again?" if item.cut else \
                f"{item.because}, {self.user}, and I haven't done what you wanted then: {_lower(what)}. {why}. Shall I do it now?"
        else:
            question = f"I was cut off in the middle of a job, {self.user}: {_lower(what)}. I can't tell whether it got done. Shall I do it again?" if item.cut else \
                f"I missed a job you had set, {self.user}: {_lower(what)}, {was}. {why}. Shall I do it now?"

        def no() -> str:
            self._cancel(item)
            return f"Very well, {self.user}. I'll leave it."

        def install():
            # The announcer has the floor. Only count a question we can still ask.
            with self._lock:
                if self.get(item.id) is not item or item.state != "missed":
                    return False
                item.offered, item.offered_at = item.offered + 1, _iso(now)
                self._save()
            self.ask(question, lambda: self.start_now(item) if self.get(item.id) else f"That one is cancelled, {self.user}.", no)
            return True

        if self.offer(question, install):
            self.listen()

    def run(self, settle: float = 20):
        """Look after them for ever, on a thread of its own: the computer is kept up by the thread that asks for it."""
        first = True
        while not self._stop.is_set():
            self._wake.clear()
            waiting = False
            try:
                if first:  # the greeting comes before any news, but the computer may be about to sleep again
                    self._power()
                    if self._stop.wait(settle):
                        break
                    first = False
                waiting = self.step()
            except Exception as e:
                print(f"[one job] {e.__class__.__name__}: {e}")
            now = self.now()
            nxt = min((i.at for i in self.coming() if i.at > now), default=None)
            wait = 20.0 if nxt is None else min(20.0, max(0.05, (nxt - now).total_seconds()))
            self._wake.wait(min(wait, 3.0) if waiting else wait)  # at least every 20 s: the computer may have slept
        if self.waker:
            self.waker.at(None)
            self.waker.hold(False)

    def close(self):
        self._stop.set()
        self._wake.set()


def make_one_jobs(cfg, keep: bool = True) -> OneJobs | None:
    """From config.yaml's `one_jobs:` section; on when it's missing. None when switched off."""
    c, quiet = cfg.raw.get("one_jobs") or {}, cfg.raw.get("headsup") or {}
    if not c.get("enabled", True):
        return None
    from .pc_wake import Waker

    folder = cfg.path(cfg.codex.get("workspace", "./workspace"))
    return OneJobs(folder / ".jarvis_one_jobs.json" if keep else None, user=cfg.raw.get("user_name", "sir"), night=str(c.get("night_at", "01:00")),
                   quiet_from=quiet.get("quiet_from", "23:00"), quiet_until=quiet.get("quiet_until", "07:00"), waker=Waker() if keep else None)
