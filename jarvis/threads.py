"""Several longer jobs at the same time, each called by its name: "how's the economics IA?", "pause the racket table", "tell the trip job
to look at Petra too". The work stays with the queues (background.py), and helpers.py sees them all. This only finds which one is meant,
and asks when it could be two of them.
"""
from __future__ import annotations

import re
import time
from datetime import timedelta

from .conversation import unkept
from .errands import _PAUSE, _RESUME, _STATUS, _STOP
from .personality import normalize

WHICH_SECONDS = 60  # how long what is said next is the answer to "Which one?"
_SMALL = set("a an the my your our this that these those of on in for to from with and or by at into about it is are me you up job jobs thread threads one errand errands task tasks work".split())
_SURE = re.compile(r"(?:^| )(?:job|thread|errand|task|one|work)$")
_CALLED = re.compile(r"(?:the|that|this|my|our|your) (?:(?P<x>.+) )?(?:job|thread|errand|task|one)")
_VERBS = [(verb, re.compile(p)) for verb, p in (
    ("status", r"how(?:'s| is| are) (?P<x>.+?)(?P<loose> (?:going|doing|coming(?: along| on)?|getting on|looking))?(?: so far)?"),
    ("status", r"how far (?:are|have) you (?:got(?:ten)? )?(?:with|on|into) (?P<x>.+)"),
    ("status", r"any (?:news|luck|progress) (?:on|with|from) (?P<x>.+)"),
    ("status", r"(?:is|are) (?P<x>.+?)(?P<loose> (?:done|ready|finished))(?: yet)?"),
    ("stop", r"(?:stop|cancel|drop|abandon|call off|end)(?: working on)? (?P<x>.+)"),
    ("pause", r"(?:pause|hold) (?P<x>.+)|put (?P<x2>.+) on hold"),
    ("resume", r"(?:resume|continue|unpause|(?:carry on|go on|get on) with) (?P<x>.+)"),
    ("show", r"(?:show(?: me)?|open(?: up)?|bring up|pull up|let me see) (?P<x>.+)"))]
_TAIL = re.compile(r"(?:[\s,]+(?:please|for me|for now))+[\s.!]*$", re.I)
_WHERE = re.compile(r"where(?:'s| is| are|'re)? (?P<x>(?:the|my|that|this|our) .+?)(?: now)?|where did (?:you|it|he) (?:put|save|leave) (?P<x2>(?:the|my|that|this|our) .+)")
_OPENS = re.compile(r"open\b")
_TELL = re.compile(r"(?:tell|ask) (?P<x>.+?) (?P<do>(?:to|that|not to|it should|they should) .+)")
_SKIP = re.compile(r"(?:skip|leave out) (?P<part>.+?)(?: (?:in|of|on|for) (?P<x>.+?))?")
_PART = re.compile(r"(?:that|this|the)(?: (?:current|last))? (?:step|part)|(?:the )?(?:step|part) (?:number )?\w+|the \w+ (?:step|part)|(?:the )?(?:step|part) (?:about|with|where|on|for) .+|the .+ (?:step|part)")
_LAST = re.compile(r"(?:stop|finish|end)(?: working)?(?: on (?P<x>.+?))? (?:after|with|once you're done with) (?:this|that|the current)(?: (?:one|step|part))")
_ALL = re.compile(r"(?:both|all|everything|every one)(?: of (?:them|those))?")
_NOTHING = re.compile(r"(?:never ?mind|neither|none|no|nothing|forget it|leave it|leave them)(?: of (?:them|those))?")
_ORDER = {"first": 0, "1st": 0, "second": 1, "2nd": 1, "third": 2, "3rd": 2, "last": -1, "former": 0, "latter": -1}
_DOES = {"stop": "stop", "pause": "pause", "resume": "carry on with", "status": "tell you about", "show": "show you", "open": "open", "change": "tell", "skip": "skip that in", "last": "stop after this part"}


def words(text: str) -> set[str]:
    return {w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in re.sub(r"'s\b", "", normalize(text.replace("’", "'"))).split()} - _SMALL


def _named_fully(said: str, title: str) -> bool:
    """Its whole name, or "the ... job" with nothing in between that isn't in its name. "Tell Ms Haddad I'll be late" isn't for the job "Email to
    Ms Haddad", nor "tell Lina at work to call me", nor "cancel my dentist appointment" for "Dentist appointment email"."""
    if words(said) == words(title):
        return True
    m = _CALLED.fullmatch(normalize(said))
    between = m["x"] or "" if m else ""
    return bool(m) and words(between) <= words(title) and _SMALL.intersection(between.split()) <= set(normalize(title).split())


def fits(said: str, title: str, loose: bool = False) -> bool:
    """Whether what they said is a name for the job of that title: nothing in it that isn't in the title, and enough of it not to be about something else."""
    a, b = words(said), words(title)
    return bool(a) and a <= b and (loose or bool(_SURE.search(normalize(said))) or len(a) >= 2 and bool(re.match(r"(?:the|my|our|this|that)\b", normalize(said))) or len(a) == len(b))


def pick(said: str, titles: list[str], loose: bool = False) -> list[int]:
    """Which of them are meant. One whose name is exactly that goes before one that only has it in it."""
    found = [i for i, t in enumerate(titles) if fits(said, t, loose)]
    exact = [i for i in found if words(titles[i]) == words(said)]
    return exact if len(exact) == 1 else found


def _or(names: list[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} or {names[-1]}"


class Threads:
    def __init__(self, brain):
        self.brain = brain
        self._spoken = 0.0  # when one of them was last spoken of: "skip that part" may be about a film otherwise
        self._which: tuple | None = None  # (verb, the jobs' ids, what goes with it, when, what they really said if that is a model's version) behind "Which one?"

    @property
    def user(self) -> str:
        return getattr(self.brain.errands, "user", "sir")

    @property
    def asking(self) -> bool:
        """Whether "Which one?" still waits for an answer."""
        return bool(self._which and time.monotonic() - self._which[3] < WHICH_SECONDS)

    def rows(self) -> list[dict]:
        """What is under way in any queue."""
        return [r for r in self.brain.helpers.snapshot() if r["state"] in ("running", "waiting", "asking", "paused")]

    def job(self, row: dict) -> dict | None:
        """The errand a row is of, else None."""
        e = self.brain.errands
        return next((j for j in e.jobs if j.get("_helper") == row["id"]), None) if e and row["kind"] == "errand" else None

    def titles(self, rows: list[dict]) -> list[str]:
        return [unkept((self.job(r) or r)["title"]).rstrip("…") for r in rows]

    # ---------- by voice, with no model ----------
    def handle(self, text: str, open_question: bool = False) -> str | None:
        """What to say if this names one of the jobs, or could be about several of them, else None.
        open_question: he has asked them something else since, so "no" and "cancel" are for that."""
        said = self._handled(text, open_question)
        if said:
            self._spoken = time.monotonic()
        return said

    def _in_talk(self) -> bool:
        page = getattr(self.brain.errands, "page", None)
        return bool(self._spoken and time.monotonic() - self._spoken < WHICH_SECONDS * 2 or page and page.up())

    def _handled(self, text: str, open_question: bool) -> str | None:
        which, self._which = self._which, None
        text = _TAIL.sub("", text.strip())
        t = re.sub(r"^(?:and |so |ok |okay |please |can you |could you )+", "", normalize(text.replace("’", "'")))
        if open_question:
            if re.match(r"(?:stop|cancel|drop|abandon|call off|end|skip|leave out|finish)\b", t):
                return None
            which = None
        if not t:
            return None
        if which and time.monotonic() - which[3] < WHICH_SECONDS and (said := self._chosen(which, t)):
            return said
        rows = self.rows()
        if not rows:
            return self._told(t, text, rows) or self._where(t) or self._named(t, rows)
        jobs = [r for r in rows if r["kind"] == "errand"]
        if len(at_it := [r for r in jobs if r["state"] == "running"]) > 1 and _STATUS.fullmatch(t):
            return self.status(at_it)
        for verb, asks in (("stop", _STOP), ("pause", _PAUSE)):  # "the job" could be any of them
            if asks.fullmatch(t) and len(either := self.under_way(jobs, verb)) > 1:
                return self.ask(verb, either)
        if len(on_hold := [r for r in jobs if r["state"] == "paused"]) > 1 and _RESUME.fullmatch(t):
            return self.ask("resume", on_hold)
        return self._part(t, jobs) or self._told(t, text, rows) or self._where(t) or self._named(t, rows)

    def under_way(self, jobs: list[dict], verb: str) -> list[dict]:
        """Those that "stop the job" or "pause the job" could be about: begun, and one that has asked something counts as much as one that is at work."""
        states = ("running", "asking") if verb == "pause" else ("running", "asking", "paused")
        return [r for r in jobs if r["state"] in states or r["state"] == "waiting" and (self.job(r) or {}).get("turns")]

    def _named(self, t: str, rows: list[dict]) -> str | None:
        titles = self.titles(rows)
        for verb, asks in _VERBS:
            m = asks.fullmatch(t)
            if not m:
                continue
            if verb == "show":
                return self._shown(m["x"], rows, bool(_OPENS.match(t)))
            got = m.groupdict()
            found = pick(got["x"] or got.get("x2") or "", titles, loose=bool(got.get("loose")))
            if verb in ("stop", "pause"):  # done at once, so part of a name isn't enough: a model sees what else it could be
                found = [i for i in found if rows[i]["kind"] != "errand" or _named_fully(got["x"] or got.get("x2") or "", titles[i])]
            if found:
                return self.do(verb, rows[found[0]]) if len(found) == 1 else self.ask(verb, [rows[i] for i in found])
        return None

    def _where(self, t: str) -> str | None:
        """ "Where's the IA?", of what a job made today: a search through their files finds the older ones."""
        m, e = _WHERE.fullmatch(t), self.brain.errands
        if not m or not e:
            return None
        there = [j for j in e.jobs if j["state"] == "done" and j in self._over() and e.results(j)]
        found = pick(m["x"] or m["x2"], [unkept(j["title"]) for j in there], loose=True)
        return e.where(there[found[-1]]) if found else None

    def _over(self) -> list[dict]:
        """Those that ended today."""
        e = self.brain.errands
        return [j for j in e.jobs if j["state"] in ("done", "failed") and e._age(j) < timedelta(days=1)] if e else []

    def _shown(self, said: str, rows: list[dict], opens: bool) -> str | None:
        """ "Show me the economics IA": its page. One that was finished today can be seen too, and "open" is then for what it made."""
        e, done = self.brain.errands, self._over()
        found = pick(said, [*self.titles(rows), *(unkept(j["title"]) for j in done)])
        if len(found) != 1:
            return self.ask("show", [rows[i] for i in found]) if found and max(found) < len(rows) else None
        if found[0] < len(rows):
            return self.do("show", rows[found[0]])
        job = done[found[0] - len(rows)]
        return e.open(job) if opens and job["files"] else self.page(job)

    def page(self, job: dict) -> str:
        """Its page on the display, or how it stands when there is nobody to see one."""
        page = self.brain.errands.page
        said = page.show(job) if page and not getattr(self.brain, "away_speaker", None) else None
        return said or (self.brain.errands.status(job) if job["state"] not in ("done", "failed") else self.brain.errands._account(job))

    def _told(self, t: str, text: str, rows: list[dict]) -> str | None:
        m = _TELL.fullmatch(t)
        if not m:
            return None
        found = [i for i in pick(m["x"], self.titles(rows)) if _named_fully(m["x"], self.titles(rows)[i])]  # "tell Omar to come" is a message
        if not found:
            # one that is over can't take it, and another's open question would have it for an answer
            over = [j for j in self._over() if _named_fully(m["x"], unkept(j["title"])) and pick(m["x"], [unkept(j["title"])])]
            return f"I've finished {over[-1]['title']} already, {self.user}. Tell me what to change in it, and I'll do that as a new job." if over else None
        heard = re.sub(r"\s+", " ", text).strip().split(" ")
        do = " ".join(heard[-len(m["do"].split()):])  # as they said it, with its capitals and signs
        return self.do("change", rows[found[0]], do) if len(found) == 1 else self.ask("change", [rows[i] for i in found], do)

    def _part(self, t: str, jobs: list[dict]) -> str | None:
        """ "Skip that step", "skip the part about prices", "stop after this one"."""
        jobs = [r for r in jobs if r["state"] != "waiting" or (self.job(r) or {}).get("turns")]
        if not jobs:
            return None
        verb, m = ("last", _LAST.fullmatch(t)) if _LAST.fullmatch(t) else ("skip", _SKIP.fullmatch(t))
        if not m:
            return None
        part = "" if verb == "last" else m["part"]
        if not m["x"] and (not re.search(r"\b(?:step|part)$", t) if verb == "last" else not (self._in_talk() or re.search(r"\b(?:step|part) (?:about|with|where|on|for) ", part) and any(self.brain.errands.which_part(self.job(r), part) for r in jobs))):
            return None  # the song, the video
        if named := m["x"]:
            found = pick(named, self.titles(jobs), loose=True)
            if not found:
                if verb == "last":
                    return None
                part, named = t.partition(" ")[2], ""  # "skip the part about the prices in Jordan"
            else:
                jobs = [jobs[i] for i in found]
        if verb == "skip" and not _PART.fullmatch(part):
            return None  # a song, or a lesson
        if len(jobs) > 1 and verb == "skip" and (having := [r for r in jobs if self.brain.errands.which_part(self.job(r), part)]) and not re.match(r"(?:that|this)\b", part):
            jobs = having
        return self.do(verb, jobs[0], part) if len(jobs) == 1 else self.ask(verb, jobs, part)

    def _chosen(self, which: tuple, t: str) -> str | None:
        verb, ids, more, _, heard = which
        rows = [r for r in self.rows() if r["id"] in ids]
        if _NOTHING.fullmatch(t):
            return f"Very good, {self.user}. I'll leave them as they are."
        if not rows:
            return None
        if _ALL.fullmatch(t):
            return " ".join(self.do(verb, r, more, heard) for r in rows)
        t = re.sub(r"^(?:(?:no|yes|i mean|i meant|stop|pause|skip|with|for) )+", "", t)
        at = re.fullmatch(r"(?:the )?(\w+)(?: one)?", t)
        found = [ids.index(ids[_ORDER[at[1]]])] if at and at[1] in _ORDER and -1 <= _ORDER[at[1]] < len(ids) else None
        there = [r for i in found or () for r in rows if r["id"] == ids[i]] or [rows[i] for i in pick(t, self.titles(rows), loose=True)]
        return self.do(verb, there[0], more, heard) if len(there) == 1 else None

    def ask(self, verb: str, rows: list[dict], more: str = "", heard: str | None = None) -> str:
        self._which = (verb, [r["id"] for r in rows], more, time.monotonic(), heard)
        return f"Which one shall I {_DOES[verb]}, {self.user}: {_or(self.titles(rows))}?"

    # ---------- doing it ----------
    def do(self, verb: str, row: dict, more: str = "", heard: str | None = None) -> str:
        job, title = self.job(row), self.titles([row])[0]
        if job:
            e = self.brain.errands
            e.card = None
            if verb == "show":
                return self.page(job)
            if verb == "change":
                return e.change(job, more, said=heard)
            if verb in ("skip", "last"):
                return e.skip(job, more) if verb == "skip" else e.end_after(job)
            return {"status": e.status, "stop": e.stop, "pause": e.pause, "resume": e.carry_on}[verb](job)
        if verb in ("status", "show"):
            from .helper_voice import _time

            return f"{title[:1].upper()}{title[1:]}: {row['detail'].replace(' · ', ', ').rstrip('.')}. {_time(row)}"
        if verb == "stop":
            if not self.brain.helpers.stop(row["id"], confirmed=True):
                return f"That one's no longer running, {self.user}."
            return "I've stopped listening. I'll write up the notes." if row["listening"] else f"Stopped {title}, {self.user}."
        return f"I can only stop {title}, {self.user}, not {'pause it' if verb in ('pause', 'resume') else 'change it on the way'}."

    def status(self, rows: list[dict]) -> str:
        """All of these, a sentence each."""
        lines = [self.brain.errands.line(job) if (job := self.job(r)) else f"{t[:1].upper()}{t[1:]}: {r['detail']}." for r, t in zip(rows, self.titles(rows))]
        return f"{ {2: 'Two', 3: 'Three'}.get(len(rows), len(rows))} jobs at once, {self.user}. {' '.join(lines)}"
