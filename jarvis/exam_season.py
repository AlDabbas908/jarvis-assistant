"""A daily revision plan, worked out from your exam dates: "plan my exam season", "what should I revise today?",
"physics paper 1 is on 5 May", "I've done my physics revision", "I can revise two hours a day", "no revision on Fridays".

The dates are ones you have said, or exams in the school's calendar and your own. One is never made up: with none, he asks.
Each day has blocks of work. How many of them a subject gets depends on how near its exam is and how it has been going: marks
in past papers (past_papers.py) and answers in quizzes (quiz.py), so the plan shifts whenever those do. What a block is
about comes from the same place: the topics marks were lost in, then papers against the clock and the notes.

Only today's blocks are kept. The days after are worked out afresh each time, so a day that was missed is simply made up
for over the days that are left. Nothing here needs a model, and nothing here speaks up by itself.
"""
from __future__ import annotations

import json
import re
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path

from . import corrections
from .focus import subject_name
from .ia_plan import day_said, tidied
from .revision import FAR_DAYS, back_on, same_subject, subject_in
from .toddle import AHEAD_DAYS, _day
from .trips import _DAY

BLOCK = 45                 # minutes
SCHOOL_DAY, FREE_DAY = 90, 180  # minutes of revision, unless told otherwise
MOST_BLOCKS = 10           # in a day
SHOWN_DAYS = 7
JUST_NOW, RECENT = 180, 45 * 60  # seconds in which "that's done" and "the first one" mean the plan
SAME_EXAM = 45             # days by which a date may move and still be of the same exam
LOOK_BACK = 14             # days of revision that count towards whose turn it is
USUAL_MARK, DOUBT = 0.6, 3.0  # what a subject with no marks is taken to be at, and how much it takes to believe otherwise
PAPERS_COUNT = 3           # the last ones in each subject
PAPER_EVERY = 3            # each third block of a subject is a past paper,
NEAR = 14                  # and each second one when the exam is this many days off or less
FRESH_DAYS = 120           # a past paper older than this says little
CHANGED = 0.04             # of all the revision: what is worth telling as a change
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")

# ---------- what was said ----------
_PLAN = r"(?:(?:exam|exams|revision|revising|study) (?:season |period )?(?:plan|timetable|schedule|season)|exam season|exam period)"
_MY = r"(?:(?:my|the|a|an|our) )?"
_POLITE = r"(?:(?:can you|could you|would you|please|help me|let's|i want to|i need to|i'd like to|i want you to|i need you to) )*"
_EXAMS = r"(?:(?:school |final |mock |upcoming |ib )*(?:exams?|mocks|finals|exam season|exam period))"
_MAKE = [re.compile(p) for p in (
    rf"{_POLITE}(?:re-?)?(?:plan|schedule|map|organi[sz]e)(?: out)? {_MY}(?:{_EXAMS}|revision|{_PLAN})(?: (?:for|around|from|before) {_MY}{_EXAMS}(?: dates?)?)?(?: for me| again)?",
    rf"{_POLITE}(?:make|build|create|draw up|write|give|get)(?: me)? {_MY}(?:new |daily |day by day )?{_PLAN}(?: (?:for|around|from|before) {_MY}{_EXAMS}(?: dates?)?)?",
    r"(?:look|check)(?: again)? for (?:my |new |more )*exams?(?: again| dates)*")]
_WHEN = r"(?P<day>today|tonight|now|tomorrow|this week|next week|(?:on )?(?:this |next )?(?:mon|tues|wednes|thurs|fri|satur|sun)day)"
_SEE = [re.compile(p) for p in (
    rf"what (?:should|do|must|shall|can) i (?:need to |have to )?(?:revise|be revising|study|be studying)(?: (?:for )?{_WHEN})?(?: for {_MY}{_EXAMS})?",
    rf"what (?:am i|are we) (?:revising|studying|meant to revise|supposed to (?:revise|study))(?: (?:for )?{_WHEN})?",
    rf"(?:what(?:'s| is)|show me|tell me|give me|read me|open|let me see) (?:my |the )?(?:(?P<of>today|tomorrow)'s )?(?:revision|{_PLAN})(?: (?:for |on |looking like )?{_WHEN})?",
    rf"(?:how(?:'s| is) )(?:my |the )?{_PLAN}(?: going| looking)?")]
_DONE_VERB = r"(?:i(?:'ve| have)?(?: just| already| now)* (?:done|did|finished|completed)|(?:mark|tick|check|cross)(?: off)?|(?:i'm |i am )?(?:done|finished) with)"
_WHAT = r"(?:(?P<all>all(?: of)?|both(?: of)?) )?(?:(?:my|the|that|some) )?(?:(?P<of>today)'s )?"
_DID = re.compile(rf"{_DONE_VERB} {_WHAT}(?:(?:revising|studying) (?P<s2>[a-z][a-z ]{{1,24}}?)|(?:(?P<s>[a-z][a-z ]{{1,24}}?) )?(?:revision|revising)(?: blocks?)?)(?: (?:for )?(?:today|now|off|as done))*")
_ORDINAL = {"first": 0, "second": 1, "third": 2, "fourth": 3, "fifth": 4, "last": -1}
_DID_NTH = re.compile(rf"{_DONE_VERB} (?:the )?(?:(?P<n>{'|'.join(_ORDINAL)})(?: one| block)?|(?P<all>all of (?:them|it)|both(?: of them)?|everything))(?: off)?")
_THAT_DONE = re.compile(r"i(?:'ve| have)?(?: just)? (?:done|did|finished) (?:that|it|this)(?: one| block)?|(?:that|this)(?: one| block)?(?:'s| is) (?:done|finished)")
_NUMBER = {w: n for n, w in enumerate("zero one two three four five six seven eight nine ten".split())} | {"a": 1, "an": 1}
_AMOUNT = rf"(?:(?P<h>\d+(?:\.\d+)?|{'|'.join(_NUMBER)}|half an) hours?(?P<half> and a half)?|(?P<m>\d+) min(?:ute)?s?)"
_ON_DAYS = (r"(?: (?:(?P<every>(?:a|per|each|every) day|daily)|(?:on |every )?(?P<days>(?:mon|tues|wednes|thurs|fri|satur|sun)days?|school ?days|school nights|week ?ends?|week ?days|free days|days off|holidays)|"
            r"(?:for )?(?P<once>today|tonight|tomorrow)))?")
_HOURS = [re.compile(p) for p in (
    rf"i (?:can|could|will|want to|have time to|'ll)(?: only)? (?:revise|study|do)(?: for)? (?:about |only |up to )?{_AMOUNT}(?: of (?:revision|revising|studying))?{_ON_DAYS}",
    rf"(?:make|set|change) (?:my |the )?(?:revision|{_PLAN})(?: to)? {_AMOUNT}{_ON_DAYS}",
    rf"(?:plan |give me )?{_AMOUNT} (?:of revision|of revising){_ON_DAYS}")]
_MORE = re.compile(rf"{_POLITE}(?:give me |plan |i want |i need )(?P<which>less|more) revision(?: (?:a|every|each) day)?")
_OFF_DAY = rf"(?P<day>today|tonight|this weekend|(?:on )?(?:{_DAY.replace('?P<', '?:')}))"
_EVERY = r"(?:on |every )?(?P<weekday>(?:mon|tues|wednes|thurs|fri|satur|sun)day)(?P<s>s)?"
_OFF = [re.compile(p) for p in (
    rf"(?:i (?:can't|cannot|won't|can not|don't want to) (?:revise|study)|no (?:revision|revising|studying)|(?:i'm )?not revising|skip (?:my |the )?revision|leave out (?:the )?revision) (?:for )?(?:{_EVERY}|{_OFF_DAY})",
    r"(?:skip|cancel|drop) (?P<day>today|tomorrow)'s revision",
    rf"(?:take|give me|i'm taking) (?:{_EVERY}|{_OFF_DAY}) off (?:from )?(?:revision|revising|studying)",
    r"i(?:'m| am) (?:too|really|so) (?:tired|busy|ill|sick) to (?:revise|study)(?P<day> today| tonight)?")]
_DROP = [re.compile(p) for p in (
    rf"(?:take|drop|remove|leave|cut) (?:the |my )?(?P<s>[a-z][a-z0-9 ]{{1,30}}?)(?: exams?| papers?)?(?: off| out of| from| out)+ (?:my |the )?(?:{_PLAN}|revision)",
    r"i (?:don't|do not|won't) have (?:a |an |any )?(?P<s>[a-z][a-z0-9 ]{1,30}?) (?:exams?|mocks?)(?: any ?more| after all)?",
    r"(?:my |the )?(?P<s>[a-z][a-z0-9 ]{1,30}?) (?:exam|mock)(?:'s| is| has been| was) (?:cancell?ed|called off)")]
_START = re.compile(rf"{_POLITE}(?:start|begin|do|get going (?:with|on)) (?:my |the |today's )(?:next |first )?revision(?: (?:block|step))?(?: now| for today)?")
_STOP = re.compile(rf"(?:stop|cancel|delete|scrap|forget|end|switch off|turn off|get rid of) (?:my |the )?{_PLAN}|stop planning my (?:revision|exams)|(?:my )?exams are (?:over|done|finished)")
_WHY = re.compile(rf"why(?: is there| am i (?:doing|revising)| have i got| do i have| did you give me)?(?: so much| so many| more| less| so little)* (?P<s>[a-z][a-z ]{{1,24}}?)(?: (?:blocks|revision|today|so much|this week|in (?:my |the )?{_PLAN}))*|"
                  rf"(?:what(?:'s| has)?(?: been)? changed|what did you change) in (?:my |the )?(?:{_PLAN}|revision)|why did (?:my |the )?(?:{_PLAN}|revision) change")
_LIST = re.compile(rf"(?:when(?:'s| is| are| do)|how (?:long|many (?:days|weeks))(?: is it| are there| do i have| have i got)?(?: left)?(?: until| till| to| before)|what are) (?:my |the )?(?:next |first )?(?:(?P<s>[a-z][a-z ]{{1,24}}?) )?{_EXAMS}(?: start(?:ing)?| coming up)?")
_WHEN_PAPER = re.compile(r"when(?:'s| is) (?:my |the )?(?P<s>[a-z][a-z ]{1,24}?) (?P<p>paper (?:\d|one|two|three))")

# ---------- exams, as said and as written in a calendar ----------
_P = re.compile(r"\b(?:papers? |p)(\d|one|two|three)([ab])?\b", re.I)
_IS_EXAM = re.compile(r"\b(?:exams?|mocks?|finals?|papers? (?:\d|one|two|three)|p[1-4][ab]?)\b", re.I)
_NOT_ONE = re.compile(r"\b(?:prep\w*|revis\w+|study\w*|results?|regist\w+|fees?|timetables?|schedules?|marking|past papers?|deadline|due|drafts?|driving|eye|blood|practi[cs]e|leave)\b", re.I)
_FILLER = set("my the a an i i've ive have got had there's theres there is it's its it are be on at in and then also with for exam exams mock mocks final finals hl sl higher standard "
              "level paper papers test actually no yes well so um uh first last one next will of from starts now moved to been has date ib okay ok both".split())
_SCHOOLS = re.compile(r"business management|global politics|design tech(?:nology)?|computer sci(?:ence)?|comp sci|theory of knowledge|visual arts?|environmental systems(?: and societies)?|(?:arabic|english) [ab]\b|"
                      r"[a-z]+")


def _paper(text: str) -> str:
    m = _P.search(text)
    return f"Paper {_NUMBER.get(m[1].lower(), m[1])}{(m[2] or '').upper()}" if m else ""


def exams_said(text: str, today: date, bare: bool = False) -> list[tuple[str, str, date]]:
    """ "physics paper 1 on 5 May and paper 2 on the 6th" -> [("Physics", "Paper 1", 5 May), ("Physics", "Paper 2", 6 May)].
    None at all if any of it is something else. bare: he has asked, so "physics on 5 May" will do."""
    t, out, subject, last, at = tidied(text), [], "", today, 0
    if not bare and not _IS_EXAM.search(t):
        return []
    for m in re.finditer(rf"\b{_DAY.replace('?P<', '?:')}\b", t):
        label, at = t[at:m.start()].strip(), m.end()
        when = day_said(m[0], today)
        if when and re.fullmatch(r"the \d{1,2}(?:st|nd|rd|th)", m[0]) and out:
            when = day_said(m[0], last)  # "the 6th", after one on 5 May
        named = subject_in(label)
        left = _P.sub(" ", label)
        if named:
            hit = next(w for w in _SCHOOLS.finditer(left) if subject_in(w[0]))
            left = left[:hit.start()] + " " + left[hit.end():]
        subject = named or subject
        if not when or not subject or (out and not named and not _paper(label)) or set(left.split()) - _FILLER:
            return []
        out.append((subject, _paper(label), when))
        last = when
    return out if out and not set(t[at:].split()) - _FILLER - {"2026", "2027", "2028"} else []


def _and(items: list[str]) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}" if items else ""


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def _long(minutes: int) -> str:
    h, m = divmod(minutes, 60)
    if not h:
        return f"{m} minutes"
    return f"{h} and a half hours" if m == 30 and h > 1 else "an hour and a half" if m == 30 else f"{h} hour{'s' * (h > 1)}" + (f" {m} minutes" if m else "")


def _exam(subject: str, paper: str, when: date) -> dict:
    return {"subject": subject, "paper": paper, "when": when.isoformat()}


def _key(e: dict) -> str:
    return f"{e['subject']}|{e['paper']}|{e['when']}"


def _on(e: dict) -> date:
    return date.fromisoformat(e["when"])


def _same(a: dict, b: dict) -> bool:
    """Whether they are one exam, whichever of the dates is right. A calendar may not say which paper it is."""
    apart = abs((_on(a) - _on(b)).days)
    return same_subject(a["subject"], b["subject"]) and (a["paper"] == b["paper"] and apart <= SAME_EXAM or apart == 0 and not (a["paper"] and b["paper"]))


# ---------- how each subject is going ----------
def standing(subject: str, papers: list[dict], topics: dict[str, dict], today: date) -> tuple[float, bool]:
    """(how well it is going from 0 to 1, whether there is anything to go by). A few answers move it a little, whole papers a lot."""
    parts = [(USUAL_MARK, DOUBT)]
    mine = [p for p in papers if p.get("of") and same_subject(p.get("subject", ""), subject) and (today - date.fromisoformat(p["at"][:10])).days <= FRESH_DAYS]
    for p, counts in zip(reversed(mine), (1.0, 0.6, 0.3)[:PAPERS_COUNT]):
        parts.append((p["got"] / p["of"], 8 * counts * min(1.0, p["of"] / 40)))
    for r in topics.values():
        if r["last"]:
            parts.append((sum(r["last"][-3:]) / len(r["last"][-3:]), min(len(r["last"]), 3) / 3))
    return sum(m * w for m, w in parts) / sum(w for _, w in parts), len(parts) > 1


def need(mark: float) -> float:
    return 0.4 + 1.8 * (1 - mark)


def pull(needs: float, days: int) -> float:
    """How strongly a subject asks for the next block."""
    return needs * (1 + 10 / (days + 2))


def share_out(slots: list[tuple[date, int]], exams: list[dict], needs: dict[str, float], done: dict[str, int]) -> list[tuple[date, list[str]]]:
    """The subject of every block. slots: how many blocks each day has. done: blocks lately behind each subject.

    Everyone's claim grows with each block by its share, and the largest claim gets it, so that all get their share and
    none is left to the end. The day before an exam belongs to that exam."""
    claims, out = {s: 0.0 for s in needs}, []
    first = True
    for day, n in slots:
        ahead = {s: min(((_on(e) - day).days for e in exams if e["subject"] == s and _on(e) > day), default=None) for s in needs}
        pulls = {s: pull(needs[s], d) for s, d in ahead.items() if d is not None}
        if first and pulls:  # what was done lately counts, so a missed block is still owed
            total, first = sum(done.get(s, 0) for s in pulls), False
            claims.update({s: max(-3.0, min(3.0, total * pulls[s] / sum(pulls.values()) - done.get(s, 0))) for s in pulls})
        names, before = [], ""
        tomorrow = [s for s, d in ahead.items() if d == 1]
        for i in range(n if pulls else 0):
            for s in pulls:
                claims[s] += pulls[s] / sum(pulls.values())
            pick = tomorrow[i % len(tomorrow)] if tomorrow else max(pulls, key=lambda s: (claims[s] - 0.5 * (s == before), pulls[s]))
            claims[pick] -= 1
            names.append(pick)
            before = pick
        out.append((day, names))
    return out


class ExamSeason:
    def __init__(self, file: Path | None = None, user: str = "sir", *, papers=lambda: [], record=lambda: None, tests=None, outlook=None, focus=None,
                 now=datetime.now, block: int = BLOCK, school_day: int = SCHOOL_DAY, free_day: int = FREE_DAY, weekend=("friday", "saturday")):
        """papers() gives the past papers marked so far, record() the quiz's Record, tests is a TestDates (revision.py), focus times study sessions."""
        self.file, self.user, self.now = file, user, now
        self.papers, self.record, self.tests, self.outlook, self.focus = papers, record, tests, outlook, focus
        self.block, self.usual = max(10, block), {"school": school_day, "free": free_day}
        self.weekend = {WEEKDAYS.index(d) for d in weekend}
        self.card: dict | None = None
        self._lock = threading.RLock()
        self._said_at = self._asked_at = 0.0
        self.kept = self._empty()
        try:
            if file and file.exists():
                d = json.loads(file.read_text(encoding="utf-8"))
                self.kept.update({k: d[k] for k, v in self.kept.items() if isinstance(d.get(k), type(v))})
                [_on(e) for e in [*self.kept["exams"].values(), *self.kept["found"]]]
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as e:
            print(f"(the revision plan couldn't be read: {e})")
            self.kept = self._empty()

    @staticmethod
    def _empty() -> dict:
        """exams: said by the user. found: in the calendars. not: found, but not theirs. hours: minutes for "school", "free" or a weekday.
        off: minutes for one day. done: blocks done. today: the blocks for today. told: each subject's share when last told."""
        return {"on": {}, "exams": {}, "found": [], "not": {}, "hours": {}, "off": {}, "done": {}, "today": {}, "told": {}}

    def save(self):
        if not self.file:
            return
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            part = self.file.with_suffix(".tmp")
            part.write_text(json.dumps(self.kept, ensure_ascii=False, indent=1), encoding="utf-8")
            part.replace(self.file)
        except OSError as e:
            print(f"(the revision plan couldn't be saved: {e})")

    def forget(self):
        with self._lock:
            self.kept, self.card, self._said_at, self._asked_at = self._empty(), None, 0.0, 0.0
            self.save()

    @property
    def on(self) -> bool:
        return bool(self.kept["on"])

    def _today(self) -> date:
        return self.now().date()

    # ---------- the exams ----------
    def _look(self, calendar: bool):
        """Exams in the school's calendar as last read, and on being asked for a plan, in the user's own."""
        found, today = [], self._today()
        school = [t for t in (getattr(self.tests, "toddle", None), getattr(self.tests, "far", None)) if t is not None and getattr(t, "connected", False)]
        read = False
        for t, days in zip(school, (AHEAD_DAYS, FAR_DAYS)):
            try:
                found += [{**_exam(x["subject"], _paper(x["title"]), x["when"].date()), "from": "school"} for x in t.tests(days, wait=False) if x["subject"] and self._is_one(x["title"])]
                read = True
            except Exception as e:  # never read yet, or signed out
                print(f"[exam season] nothing from school: {e.__class__.__name__}")
        kept = [] if read else [e for e in self.kept["found"] if e["from"] == "school"]
        mine = [e for e in self.kept["found"] if e["from"] == "calendar"]
        if calendar and self.outlook:
            try:
                seen = {(x["subject"], x["start"]) for word in ("exam", "paper", "mock") for x in self.outlook.look_up(word, launch=False, days=FAR_DAYS)}
                if seen:
                    mine = [{**_exam(subject_in(title), _paper(title), start.date()), "from": "calendar"} for title, start in seen if subject_in(title) and self._is_one(title)]
            except Exception as e:  # Outlook: the plan goes on without it
                print(f"[exam season] nothing from the calendar: {e.__class__.__name__}: {e}")
        every: list[dict] = []
        for e in sorted([*found, *kept, *mine], key=lambda e: (e["from"] != "school", not e["paper"], e["when"])):
            if _on(e) >= today and not any(e["when"] == x["when"] and _same(e, x) for x in every):
                every.append(e)
        if every != self.kept["found"]:
            self.kept["found"] = every
            self.save()

    @staticmethod
    def _is_one(title: str) -> bool:
        return bool(_IS_EXAM.search(title)) and not _NOT_ONE.search(title) and not corrections.leaves_out(title)

    def exams(self) -> list[dict]:
        """Those still to come, soonest first. A date the user has said beats a calendar's."""
        said, today = list(self.kept["exams"].values()), self._today()
        out = [*said, *(e for e in self.kept["found"] if _key(e) not in self.kept["not"] and not any(_same(e, x) for x in said))]
        return sorted((e for e in out if _on(e) >= today), key=lambda e: (e["when"], e["subject"], e["paper"]))

    def _called(self, e: dict) -> str:
        return f"{e['subject']} {e['paper'].lower()}" if e["paper"] else f"{e['subject']} exam"

    # ---------- how it is going ----------
    def _topics(self, subject: str) -> dict[str, dict]:
        r = self.record()
        return {t: x for s, t, x in r.of("") if same_subject(s, subject)} if r else {}

    def needs(self) -> dict[str, float]:
        papers, today = self.papers(), self._today()
        return {s: need(standing(s, papers, self._topics(s), today)[0]) for s in dict.fromkeys(e["subject"] for e in self.exams() if _on(e) > today)}

    def _shares(self) -> dict[str, float]:
        needs = self.needs()
        return {s: round(n / sum(needs.values()), 3) for s, n in needs.items()}

    def _reason(self, subject: str) -> str:
        """What its share goes by, to say after its name."""
        mine = [p for p in self.papers() if p.get("of") and same_subject(p.get("subject", ""), subject) and (self._today() - date.fromisoformat(p["at"][:10])).days <= FRESH_DAYS]
        asked = [m for r in self._topics(subject).values() for m in r["last"][-3:]]
        said = [f"{mine[-1]['got']} out of {mine[-1]['of']} in your last past paper"] if mine else []
        if asked:
            said.append(f"{round(100 * sum(asked) / len(asked))}% in your quizzes")
        return _and(said)

    def _weak(self, subject: str) -> list[tuple[str, str]]:
        """(topic, why it is worth a block) for what is due back from quizzes and what cost marks in papers, the most pressing first."""
        out: dict[str, tuple[float, str]] = {}
        today, r = self._today(), self.record()
        done = {(d["topic"].lower(), d["date"]) for d in self.kept["done"].values() if d.get("topic") and same_subject(d["subject"], subject)}
        since = lambda topic, day: any(t == topic.lower() and d >= day for t, d in done)
        papers = [p for p in self.papers() if same_subject(p.get("subject", ""), subject)][-PAPERS_COUNT:]
        for age, p in enumerate(reversed(papers)):
            lost: dict[str, int] = {}
            for x in p["lost"]:
                if x.get("topic"):
                    lost[x["topic"]] = lost.get(x["topic"], 0) + int(x.get("marks") or 1)
            for topic, marks in lost.items():
                if topic not in out and not since(topic, p["at"][:10]):
                    out[topic] = (marks / (1 + age), f"you lost {marks} mark{'s' * (marks != 1)} on it in {'your last paper' if not age else 'a recent paper'}")
        for s, topic, x in (r.to_go_over("") if r else []):
            known = next((t for t in out if t.lower() == topic.lower()), topic)
            if same_subject(s, subject) and not since(topic, x["when"] or "0"):
                missed = sum(1 - m for m in x["last"][-3:])
                due = back_on(x, today) == "now"
                out[known] = (out.get(known, (0, ""))[0] + missed + due, out.get(known, (0, ""))[1] or "you missed it in a quiz")
        return [(t, why) for t, (_, why) in sorted(out.items(), key=lambda x: -x[1][0])]

    # ---------- the plan ----------
    def minutes(self, day: date) -> int:
        k, hours = self.kept, {**self.usual, **self.kept["hours"]}
        if day.isoformat() in k["off"]:
            return k["off"][day.isoformat()]
        if WEEKDAYS[day.weekday()] in hours:
            return hours[WEEKDAYS[day.weekday()]]
        return hours["free" if day.weekday() in self.weekend or self._holiday(day) else "school"]

    def _holiday(self, day: date) -> bool:
        t = getattr(self.tests, "toddle", None)
        try:
            return bool(t and t.holiday(day))
        except Exception:
            return False

    def _slots(self, day: date) -> int:
        minutes = self.minutes(day)
        n = min(MOST_BLOCKS, max(1, round(minutes / self.block))) if minutes else 0
        return (n + 1) // 2 if any(_on(e) == day for e in self.exams()) else n  # an exam is work enough

    def _fill(self, days: list[tuple[date, list[str]]], exams: list[dict]) -> list[tuple[date, list[dict]]]:
        """What each block is about."""
        weak = {s: self._weak(s) for s in {s for _, names in days for s in names}}
        count = {s: sum(d["subject"] == s for d in self.kept["done"].values()) for s in weak}
        out = []
        for day, names in days:
            blocks = []
            for i, s in enumerate(names):
                nxt = min((e for e in exams if e["subject"] == s and _on(e) > day), key=_on)
                n, topic, why = count[s], "", ""
                count[s] += 1
                paper = nxt["paper"].lower() or "past paper"
                if (_on(nxt) - day).days == 1:
                    do = "the topics you keep missing, then rest" if names[:i].count(s) else f"a light look over everything for {'tomorrow' if day == self._today() else 'the next day'}'s {nxt['paper'].lower() or 'exam'}"
                elif n % (every := PAPER_EVERY if (_on(nxt) - day).days > NEAR else 2) == every - 1:
                    do = f"part of {'a past' if nxt['paper'] else 'a'} {paper} against the clock, then have me mark it"
                elif weak[s]:
                    topic, why = weak[s].pop(0)
                    do = topic
                else:
                    do = "a new topic from your notes, then a quiz on it"
                blocks.append({"subject": s, "do": do, "topic": topic, "why": why})
            out.append((day, blocks))
        return out

    def _lately(self) -> dict[str, int]:
        since, out = (self._today() - timedelta(days=LOOK_BACK)).isoformat(), {}
        for d in self.kept["done"].values():
            if d["date"] >= since:
                out[d["subject"]] = out.get(d["subject"], 0) + 1
        return out

    def _worked_out(self, first: date, days: int, n_first: int | None = None, done: dict | None = None) -> list[tuple[date, list[dict]]]:
        """The days from `first`. n_first: blocks on the first of them, if not as usual."""
        exams = self.exams()
        slots = [(d, n_first if i == 0 and n_first is not None else self._slots(d)) for i in range(days) for d in [first + timedelta(days=i)]]
        return self._fill(share_out(slots, exams, self.needs(), self._lately() if done is None else done), exams)

    def _goes_by(self) -> str:
        """Today's blocks change only when one of these does. A quiz changes the days after, so that today doesn't move about."""
        return json.dumps([self._today().isoformat(), [_key(e) for e in self.exams()], self._slots(self._today()), [p["id"] for p in self.papers()][-PAPERS_COUNT:]])

    def today(self) -> list[dict]:
        """Today's blocks, each with its "id" and whether it is done."""
        with self._lock:
            k, day = self.kept, self._today().isoformat()
            by = self._goes_by()
            if k["today"].get("by") != by:
                was = k["today"].get("blocks", []) if k["today"].get("date") == day else []
                kept = [b for b in was if b["id"] in k["done"]]
                left = max(0, self._slots(self._today()) - len(kept))
                n = max([int(i.partition("#")[2]) for i in k["done"] if i.startswith(day)] + [int(b["id"].partition("#")[2]) for b in was], default=0)
                new = self._worked_out(self._today(), 1, left)[0][1]
                k["today"] = {"date": day, "by": by, "blocks": [*kept, *({**b, "id": f"{day}#{n + 1 + i}"} for i, b in enumerate(new))]}
                self.save()
            self._timed()
            return [{**b, "done": b["id"] in k["done"]} for b in k["today"]["blocks"]]

    def _timed(self):
        """A study session of a subject does for a block of it."""
        k, day = self.kept, self._today().isoformat()
        log = [e for e in list(getattr(self.focus, "log", None) or []) if e["start"][:10] == day]
        for s in {b["subject"] for b in k["today"]["blocks"]}:
            worked = sum(e["seconds"] for e in log if same_subject(e["subject"], s)) / 60
            mine = [b for b in k["today"]["blocks"] if b["subject"] == s]
            done = sum(b["id"] in k["done"] for b in mine)
            for b in [b for b in mine if b["id"] not in k["done"]][:max(0, int(worked / self.block + 0.2) - done)]:
                self._tick([b], by="session")

    def _tick(self, blocks: list[dict], by: str = "said"):
        for b in blocks:
            self.kept["done"][b["id"]] = {"date": self._today().isoformat(), "subject": b["subject"], "topic": b["topic"], "do": b["do"], "by": by}
        old = (self._today() - timedelta(days=FRESH_DAYS)).isoformat()
        self.kept["done"] = {i: d for i, d in self.kept["done"].items() if d["date"] >= old}
        self.save()

    def ahead(self, days: int = SHOWN_DAYS - 1) -> list[tuple[date, list[dict]]]:
        """The days after today, as they look now."""
        done = self._lately()
        for b in self.today():
            if not b["done"]:
                done[b["subject"]] = done.get(b["subject"], 0) + 1
        taken = {(b["subject"], b["topic"]) for b in self.today() if b["topic"] and not b["done"]}
        out = self._worked_out(self._today() + timedelta(days=1), days, done=done)
        for _, blocks in out:  # what is on for today isn't on again tomorrow
            for b in blocks:
                if (b["subject"], b["topic"]) in taken:
                    b.update(do="a quiz on what you went over last", topic="", why="")
        return out

    def shifted(self) -> str:
        """What the marks since it was last told have changed, or "". Telling it once is enough."""
        now, told = self._shares(), self.kept["told"]
        if told != now:
            self.kept["told"] = now
            self.save()
        if set(told) != set(now) or not told:
            return ""  # another exam changes them all
        most = max(now, key=lambda s: abs(now[s] - told[s]))  # the one the others made room for, or got the time of
        if abs(now[most] - told[most]) < CHANGED:
            return ""
        return f"I've {'moved more time to' if now[most] > told[most] else 'eased off'} {most}{f', after {r}' if (r := self._reason(most)) else ''}."

    def after_paper(self) -> str:
        """To say once a past paper has been marked. "" if it changes nothing."""
        with self._lock:
            return self.shifted() if self.on and self.exams() else ""

    # ---------- saying it ----------
    def _block_said(self, b: dict) -> str:
        return f"{b['subject']}, {b['do']}{f', as {why}' if (why := b['why']) else ''}"

    def _put_up(self):
        today, exams = self._today(), self.exams()
        blocks = self.today()
        now = [f"### Today, {_long(self.block * len(blocks))}", *(f"- [{'x' if b['done'] else ' '}] **{b['subject']}**: {b['do']}{f' ({b['why']})' if b['why'] else ''}" for b in blocks)] if blocks else ["### Today", "Nothing. A day off."]
        rows = [f"| {'Tomorrow' if (d - today).days == 1 else f'{d:%A}'} | {'; '.join([*(f'**{self._called(e)}**' for e in exams if _on(e) == d), *(f'{b['subject']}: {b['topic'] or b['do'].partition(',')[0]}' for b in bs)]) or 'Off'} |".replace("\n", " ")
                for d, bs in self.ahead()]
        dates = [f"- {self._called(e)}: {_on(e):%A} {_on(e).day} {_on(e):%B}, {self._in(_on(e))}{'' if 'from' not in e else ' (school calendar)' if e['from'] == 'school' else ' (your calendar)'}" for e in exams]
        self.card = {"title": "Your revision", "key": "exam-season", "text": "\n".join([*now, "", "| Day | What |", "|---|---|", *rows, "", "### Your exams", *dates])}

    def _in(self, day: date) -> str:
        n = (day - self._today()).days
        return "today" if not n else "tomorrow" if n == 1 else f"in {n} days"

    def _talked(self, said: str) -> str:
        self._said_at = time.time()
        return said

    def _ask_dates(self, start: str = "") -> str:
        self._asked_at = time.time()
        return self._talked(f"{start or 'I have no exam dates yet'}, {self.user}. Tell me when they are, like: physics paper 1 on 5 May, chemistry on the 8th.")

    def show(self, start: str = "") -> str:
        exams = self.exams()
        if not exams:
            return self._ask_dates("There are no exams ahead that I know of" if self.on else "")
        blocks, left = self.today(), [b for b in self.today() if not b["done"]]
        self._put_up()
        first, said = exams[0], [start]
        if first["when"] == self._today().isoformat():
            said.append(f"Your {self._called(first)} is today. Good luck, {self.user}.")
        else:
            said.append(f"Your {self._called(first)} is {self._in(_on(first))}.")
        said.append(self.shifted())
        if not blocks:
            said.append("Nothing to revise today.")
        elif not left:
            said.append("Today's revision is all done.")
        else:
            said.append(f"{'Still to do' if len(left) < len(blocks) else 'Today'}, {'one block' if len(left) == 1 else f'{len(left)} blocks'} of {self.block} minutes. {_cap(self._block_said(left[0]))}."
                        + (f" Then {'; then '.join(f'{b['subject']}, {b['do']}' for b in left[1:3])}." if len(left) > 1 else "") + (f" The other {'one is' if len(left) == 4 else f'{len(left) - 3} are'} on your screen." if len(left) > 3 else ""))
        return self._talked(" ".join(filter(None, said)))

    def _day(self, day: date) -> str:
        """Another day of the coming week."""
        self._put_up()
        found = next((bs for d, bs in self.ahead(max(SHOWN_DAYS - 1, (day - self._today()).days)) if d == day), [])
        exams = [self._called(e) for e in self.exams() if _on(e) == day]
        when = _cap(_day(day, self._today()))
        said = f"{when} you have your {_and(exams)}. " if exams else ""
        return self._talked(said + (f"{when}, as it looks now: {'; then '.join(f'{b['subject']}, {b['do']}' for b in found[:3])}." if found else f"No revision {_day(day, self._today())}."))

    def _week(self) -> str:
        self._put_up()
        count: dict[str, int] = {}
        for b in [*self.today(), *(b for _, bs in self.ahead() for b in bs)]:
            count[b["subject"]] = count.get(b["subject"], 0) + 1
        most = sorted(count, key=lambda s: -count[s])
        if not most:
            return self._talked(f"No revision in the next seven days, {self.user}.")
        return self._talked(f"The next seven days: {_and([f'{_long(count[s] * self.block)} of {s}' for s in most[:4]])}. " + (f"{most[0]} gets the most{f', after {r}' if (r := self._reason(most[0])) else ''}. " if len(most) > 1 else "") + "It's all on your screen.")

    def about(self) -> str:
        """For the prompt, when they ask about it in a way that isn't recognised here."""
        if not self.on or not self.exams():
            return ""
        with self._lock:
            left = [f"{b['subject']} ({b['do']})" for b in self.today() if not b["done"]]
        return f"Their exams: {'; '.join(f'{self._called(e)} on {e['when']}' for e in self.exams()[:12])}. Left in today's revision plan: {'; '.join(left) or 'nothing'}."

    # ---------- what is said about it ----------
    def handle(self, text: str) -> str | None:
        self.card = None
        with self._lock:
            return self._handle(text)

    def _handle(self, text: str) -> str | None:
        t = tidied(text)
        if len(t.split()) > 45:
            return None
        asked, self._asked_at = time.time() - self._asked_at < JUST_NOW, 0.0
        if any(rx.fullmatch(t) for rx in _MAKE):
            return self.make()
        if asked or self.on:
            told = exams_said(text, self._today(), bare=asked)
            if told:
                return self._told_of(told)
        see = next((m for rx in _SEE if (m := rx.fullmatch(t))), None)
        if see and (self.on or re.search(_PLAN, t)):
            return self._shown(see.groupdict().get("day") or see.groupdict().get("of") or "")
        if not self.on:
            return None
        return self._changed(t) or self._asked_of(t)

    def make(self) -> str:
        new = not self.on
        self.kept["on"] = {"since": self.kept["on"].get("since") or self._today().isoformat()}
        self._look(calendar=True)
        self.save()
        if not self.exams():
            return self._ask_dates()
        if not new:
            return self.show()
        self.kept["told"] = {}
        school, free = self.usual["school"], self.usual["free"]
        found = _and(list(dict.fromkeys(e["subject"] for e in self.exams())))
        return self.show(f"I have exam dates for {found}. I've planned {_long(school)} on school days and {_long(free)} on days off; tell me if you want another amount, or if an exam is missing.")

    def _told_of(self, told: list[tuple[str, str, date]]) -> str:
        said = self.kept["exams"]
        self.kept["on"] = self.kept["on"] or {"since": self._today().isoformat()}
        new = [_exam(*x) for x in told]
        for e in new:
            for k in [k for k, x in said.items() if _same(x, e) and not any(x["when"] == n["when"] and x["paper"] == n["paper"] for n in new if n is not e)]:
                del said[k]
            said[_key(e)] = e
        self.save()
        self.kept["told"] = {}
        self._asked_at = time.time()  # there may be more of them
        names = _and([f"{self._called(e)} {_day(_on(e), self._today())}" for e in new[:4]]) + (f" and {len(new) - 4} more" if len(new) > 4 else "")
        return f"Noted: {names}. {self.show()}"

    def _shown(self, day: str) -> str:
        if not self.on:
            return self.make()
        self._look(calendar=False)
        if not self.exams() or day in ("", "today", "tonight", "now"):
            return self.show()
        if day.endswith("week"):
            return self._week()
        return self._day(day_said(re.sub(r"^on ", "", day), self._today()) or self._today() + timedelta(days=1))

    def _changed(self, t: str) -> str | None:
        """Done, not today, another amount, an exam that isn't theirs."""
        just = time.time() - self._said_at < JUST_NOW
        m = _DID.fullmatch(t)
        if m:
            named = m["s"] or m["s2"] or ""
            subject = subject_in(named)
            if named and not subject:
                return None
            left = [b for b in self.today() if not b["done"] and (not subject or same_subject(b["subject"], subject))]
            return self._did(left if m["all"] or not subject else left[:1], subject)
        m = _DID_NTH.fullmatch(t) if time.time() - self._said_at < RECENT else None
        if m:
            blocks = self.today()
            i = _ORDINAL.get(m["n"] or "", 0)
            return self._did([b for b in (blocks if m["all"] else blocks[i:i + 1 or None][:1]) if not b["done"]])
        if just and _THAT_DONE.fullmatch(t):
            return self._did([b for b in self.today() if not b["done"]][:1])
        m = next((m for rx in _HOURS if (m := rx.fullmatch(t))), None)
        if m:
            return self._hours(m)
        m = _MORE.fullmatch(t)
        if m:
            step = self.block if m["which"] == "more" else -self.block
            for k in ("school", "free"):
                self.kept["hours"][k] = max(self.block, min(MOST_BLOCKS * self.block, self.kept["hours"].get(k, self.usual[k]) + step))
            return self._after_hours(f"{_cap(_long(self.kept['hours']['school']))} on school days and {_long(self.kept['hours']['free'])} on days off, then.")
        m = next((m for rx in _OFF if (m := rx.fullmatch(t))), None)
        if m:
            return self._off(m)
        m = next((m for rx in _DROP if (m := rx.fullmatch(t))), None)
        if m and subject_in(m["s"]):
            return self._drop(subject_in(m["s"]), _paper(t))
        if _STOP.fullmatch(t):
            self.kept["on"], self.kept["today"] = {}, {}
            self.save()
            return f"Very good, {self.user}. The revision plan is off. Say plan my exam season to have it back."
        return None

    def _asked_of(self, t: str) -> str | None:
        if _START.fullmatch(t):
            return self._start()
        m = _WHY.fullmatch(t)
        if m and (not m["s"] or subject_in(m["s"])):
            return self._why(subject_in(m["s"] or ""))
        m = _LIST.fullmatch(t) or _WHEN_PAPER.fullmatch(t)
        subject = subject_in(m["s"]) if m and m["s"] else ""
        if m and (subject or not m["s"]):
            paper = _paper(t)
            found = [e for e in self.exams() if (not subject or same_subject(e["subject"], subject)) and paper in ("", e["paper"])]
            if found:
                self._put_up()
                more = f" All {len(found)} are on your screen." if len(found) > 3 else ""
                return self._talked(f"{_cap(_and([f'{self._called(e)} {_day(_on(e), self._today())}, {self._in(_on(e))}' if self._in(_on(e)).startswith('in ') else f'{self._called(e)} {self._in(_on(e))}' for e in found[:3]]))}.{more}")
        return None

    def _did(self, blocks: list[dict], subject: str = "") -> str:
        if not blocks:
            return self._talked(f"There was no {f'{subject} ' if subject else ''}revision left for today, {self.user}.")
        self._tick(blocks)
        left = [b for b in self.today() if not b["done"]]
        self._put_up()
        return self._talked(f"Well done, {self.user}. " + (f"Next is {self._block_said(left[0])}." if left else "That's today's revision finished."))

    def ticked(self, card: dict):
        """A line was ticked on the display (stage.py)."""
        if card.get("key") != "exam-season":
            return
        with self._lock:
            for m, b in zip(re.finditer(r"^- \[([ xX])\] (.+)$", card["text"], re.M), self.today()):
                if not m[2].startswith(f"**{b['subject']}**: {b['do']}"):
                    return  # it is an older one
                if m[1] == " ":
                    self.kept["done"].pop(b["id"], None)
                elif not b["done"]:
                    self._tick([b])
            self.save()
            self._said_at = time.time()

    def _hours(self, m: re.Match) -> str:
        g = m.groupdict()
        n = 0.5 if g["h"] == "half an" else float(_NUMBER.get(g["h"], 0) or g["h"]) if g["h"] else 0
        minutes = int(g["m"]) if g["m"] else round(60 * (n + 0.5 * bool(g["half"])))
        minutes = min(minutes, MOST_BLOCKS * self.block)
        days = (g["days"] or "").rstrip("s").replace(" ", "")
        if g["once"]:
            day = self._today() + timedelta(days=g["once"] == "tomorrow")
            self.kept["off"][day.isoformat()] = minutes
            return self._after_hours(f"{_cap(_long(minutes))} {g['once']}, then.")
        kept = self.kept["hours"]
        if days in WEEKDAYS:
            kept[days] = minutes
            return self._after_hours(f"{_cap(_long(minutes))} on {days.capitalize()}s from now on.")
        which = ["free"] if days in ("weekend", "freeday", "dayoff", "daysoff", "holiday") else ["school"] if days else ["school", "free"]
        kept.update(dict.fromkeys(which, minutes))
        if len(which) == 2:
            for d in WEEKDAYS:
                if kept.get(d):  # a day that is off stays off
                    del kept[d]
        return self._after_hours(f"{_cap(_long(minutes))} {'a day' if len(which) == 2 else 'on days off' if which == ['free'] else 'on school days'} from now on.")

    def _after_hours(self, said: str) -> str:
        self.save()
        return f"{said} {self.show()}"

    def _off(self, m: re.Match) -> str:
        g, today = m.groupdict(), self._today()
        name = g.get("weekday") or ""
        if name and (g.get("s") or "every " in m[0]):
            self.kept["hours"][name] = 0
            return self._after_hours(f"No revision on {name.capitalize()}s from now on. I've spread it over the other days.")
        said = re.sub(r"^on ", "", name or (g.get("day") or "today").strip())
        if said == "this weekend":
            days = [d for i in range(7) if (d := today + timedelta(days=i)).weekday() in self.weekend]
        else:
            day = today if said in ("today", "tonight") else day_said(said, today)
            if not day:
                return f"Which day was that, {self.user}?"
            days = [day]
        self.kept["off"] = {**{d: n for d, n in self.kept["off"].items() if d >= today.isoformat()}, **{d.isoformat(): 0 for d in days}}
        self.save()
        self._put_up()
        when = "this weekend" if len(days) > 1 else _day(days[0], today)
        return self._talked(f"No matter, {self.user}. Nothing {when}, and I've spread it over the other days.")

    def _drop(self, subject: str, paper: str) -> str:
        gone = [e for e in self.exams() if same_subject(e["subject"], subject) and paper in ("", e["paper"])]
        if not gone:
            return f"There's no {subject} exam in the plan, {self.user}."
        for e in gone:
            self.kept["exams"].pop(_key(e), None)
        self.kept["not"].update({_key(e): True for e in self.kept["found"] if same_subject(e["subject"], subject) and paper in ("", e["paper"])})
        self.kept["told"] = {}
        self.save()
        said = f"{subject}{f' {paper.lower()}' if paper else ''} is out of the plan, {self.user}."
        if not self.exams():
            return self._talked(f"{said} That was the last exam in it.")
        self._put_up()
        return self._talked(said)

    def _start(self) -> str:
        left = [b for b in self.today() if not b["done"]] if self.exams() else []
        if not left:
            return self.show()
        b = left[0]
        self._put_up()
        if not self.focus:
            return self._talked(f"{_cap(self._block_said(b))}. {self.block} minutes, {self.user}.")
        if self.focus.current:
            return self._talked(f"You're in a study session already, {self.user}. After it comes {self._block_said(b)}.")
        said = self.focus.start(subject_name(b["subject"].lower())[0], timedelta(minutes=self.block), timedelta(0))
        return self._talked(f"{_cap(b['do'])}{f', as {b['why']}' if b['why'] else ''}. {said}")

    def _why(self, subject: str) -> str:
        shares, exams = self._shares(), self.exams()
        if not subject:
            most = sorted(shares, key=lambda s: -shares[s])[:3]
            because = [f"{s} for {r}" for s in most if (r := self._reason(s))]
            return self._talked(self.shifted() or (f"It goes by how near each exam is and how you've been doing: {_and(because)}." if because else
                                                   f"It goes by how near each exam is, {self.user}. Once I've marked a past paper or quizzed you, it goes by that too."))
        nxt = next((e for e in exams if same_subject(e["subject"], subject)), None)
        if not nxt:
            return f"There's no {subject} exam in the plan, {self.user}."
        name, r = nxt["subject"], self._reason(nxt["subject"])
        weak = [w for w, _ in self._weak(name)[:2]]
        return self._talked(f"Your {self._called(nxt)} is {self._in(_on(nxt))}" + (f", and you've had {r}" if r else ", and I have no marks of yours to go by yet") + "." + (f" The weak spots are {_and(weak)}." if weak else ""))


def make_exam_season(cfg, brain, keep: bool = True) -> ExamSeason | None:
    """From `exam_season:` in config.yaml; on with its defaults when there isn't one."""
    s = cfg.raw.get("exam_season")
    s = s if isinstance(s, dict) else {}
    if not s.get("enabled", True):
        return None
    minutes = lambda key, usual: max(0, int(usual if s.get(key) is None else s[key]))
    weekend = [d for d in (str(x).strip().lower() for x in s.get("weekend") or ("friday", "saturday")) if d in WEEKDAYS]
    return ExamSeason(cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_exam_season.json" if keep else None, str(cfg.raw.get("user_name", "sir")),
                      papers=lambda: list(brain.past_papers.kept) if brain.past_papers else [], record=lambda: brain.quiz.record if brain.quiz else None,
                      tests=brain.quiz.tests if brain.quiz else None, outlook=getattr(brain.actions, "outlook", None), focus=brain.focus,
                      block=minutes("block_minutes", BLOCK), school_day=minutes("school_day_minutes", SCHOOL_DAY), free_day=minutes("free_day_minutes", FREE_DAY), weekend=weekend)
