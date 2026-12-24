"""Small weekly steps for your IAs and the TOK essay, worked back from when they are due: "plan my physics IA",
"what are my IA steps this week?", "I've done this week's physics step", "I missed it", "my maths IA is due on 5 March".

The dates are the school's, or ones you have said yourself. One is never made up: where there is none, he asks. The steps
come from the last reading of your draft (ia.py), or are the usual ones for that kind of work until it has been read.
What isn't done by the end of its week moves on, and what is left is spread again over the weeks that remain.
"""
from __future__ import annotations

import re
import time
from datetime import date, datetime, timedelta

from . import ia
from .actions.runner import plain
from .commands import ANOTHER_STEP
from .trips import _DAY, _day

SATURDAY = 5               # the school week is Sunday to Thursday, so a week's step is for the end of Saturday
RECENT = 45 * 60           # how long "I've done the graphs" may mean a step of the plan
JUST_NOW = 120             # and "I've done that", or a date by itself
MOST_SPOKEN = 4
ESSAY = "TOK essay"        # no IA, but planned like one

# ---------- the usual steps, for when the draft hasn't been read ----------
_SCIENCE = ("Settle the research question, and what you change, measure and keep the same", "Write out the method and try it once", "Collect the data",
            "Process the data, with uncertainties and the graph", "Write it up as a full first draft", "Write the evaluation")
_BEGIN = {
    **dict.fromkeys(("Physics", "Chemistry", "Biology", "ESS"), _SCIENCE),
    "Economics": ("Pick the article and the key concept for the next commentary", "Plan its diagrams and what each one shows", "Write the analysis", "Write the evaluation"),
    "Maths": ("Settle the aim and the maths you'll use", "Work the maths through on paper", "Write it up as a full first draft", "Write the reflection and the conclusion"),
    "Computer Science": ("Settle the problem and the success criteria", "Write the plan and the design", "Build the main part", "Test it against the success criteria", "Write the evaluation"),
    ESSAY: ("Settle the title and what it is really asking", "Find real examples on both sides of it", "Plan the argument, one point a paragraph", "Write it out as a full first draft"),
}
_BEGIN_ANY = ("Settle the question", "Gather the sources or evidence", "Plan it, section by section", "Write it out as a full first draft")
_REVISE = ("List what to fix, starting with any comments in the margin", "Strengthen the weakest section", "Fix the rest of the list")
_LAST = ("Check the references, the figures and the length", "Read it aloud once, then hand it in")
_LAST_OF_DRAFT = ("Read it through once, then hand the draft in",)


def is_draft(title: str) -> bool:
    """Whether a date is for something on the way, rather than the finished thing."""
    return bool(re.search(r"\b(?:drafts?|proposal|outline|plan|topic)\b", title, re.I))


def usual(name: str, begun: bool, title: str) -> list[str]:
    first = () if begun else _BEGIN.get(name, _BEGIN_ANY)
    if is_draft(title):
        return [*(first or ("Fill in any section that is still missing", "Strengthen the weakest section")), *_LAST_OF_DRAFT]
    return [*first, *_REVISE, *_LAST]


# ---------- the weeks ----------
def weeks(first: date, due: date) -> list[tuple[date, date]]:
    """(first day, last day) of each week there is for it, the last ending the day before it is due."""
    last = due - timedelta(days=1)
    if last <= first:
        return [(first, min(first, due))]
    out, start = [], first
    end = first + timedelta(days=(SATURDAY - first.weekday()) % 7)
    if (end - first).days < 2:  # begun on a Friday or Saturday: that is no week's work
        end += timedelta(days=7)
    while end < last:
        out.append((start, end))
        start, end = end + timedelta(days=1), end + timedelta(days=7)
    if not out or (last - start).days >= 2:  # a day or two before it is due is better kept free
        out.append((start, last))
    return out


def spread(steps: list[dict], first: date, due: date):
    """Gives each step its days, in order, evenly over the weeks there are."""
    slots, n = weeks(first, due), len(steps)
    for i, s in enumerate(steps):
        a = i * len(slots) // n
        b = max(a, (i + 1) * len(slots) // n - 1)
        s["start"], s["by"] = slots[a][0].isoformat(), slots[b][1].isoformat()


def ticks(plan: dict | None) -> tuple:
    """What the user has said about a plan. The rest of it is worked out."""
    return ([s["do"] for s in plan["steps"] if s["done"]], plan.get("moved", 0)) if plan else ([], 0)


# ---------- what was said ----------
_WORK = r"(?:ia'?s?|i a'?s?|internal assessments?|explorations?|commentar(?:y|ies)|(?:extended )?essay)"
_S = r"(?P<s>[a-z][a-z ]{0,24}?)"
_X = rf"(?:all )?(?:(?:of )?(?:my|the|our) )?(?:{_S} )?(?P<w>{_WORK})"
_WHICH = r"(?P<week>this week's|last week's|next week's|the week's|weekly) "
_STEPS = r"(?P<n>steps?|tasks?)"
_THIS_WEEK = r"(?: (?:for |to do )?(?:this week|today|tonight|now|for the week|next))?"
_STEP = (rf"(?P<all>both(?: of)? |all(?: of)? )?(?:(?:my|the|that|those) )?(?:{_WHICH})?(?:(?:my|the) )?(?:(?P<s>(?!step|task)[a-z][a-z ]{{0,24}}?) )??(?:(?P<w>{_WORK}) )?{_STEPS}"
         rf"(?: (?:for|on|of|in|with) (?:my |the )?(?P<s2>[a-z][a-z ]{{0,24}}?)(?: (?P<w2>{_WORK}))?)?")
_TELL = r"(?:(?:what(?:'s| is| are|'re)|show me|tell me|give me|go over|read me|remind me of|let me see)(?: (?:all )?(?:of )?(?:my|the))? )?"
_SEE = [re.compile(p) for p in (
    rf"{_TELL}{_STEP}{_THIS_WEEK}",
    rf"what (?:are|is|do) {_STEP}{_THIS_WEEK}",
    rf"what (?:should|do|must|can) i (?:do|need to do|have to do|need to get done|get done|work on|finish)(?: this week)? (?:for|on|with|in) {_X} this week",
    rf"what (?:should|do|must|can) i (?:do|need to do|have to do|need to get done|get done|work on|finish) this week (?:for|on|with|in) {_X}",
    rf"{_TELL}plan (?:for|of|on) {_X}{_THIS_WEEK}",
    rf"(?:what(?:'s| is)|show me|tell me|give me|read me|go over) (?:my |the )?(?:{_S} )?(?P<w>{_WORK}) plan{_THIS_WEEK}",
    rf"(?:my |the )?(?:{_S} )?(?P<w>{_WORK}) plan(?: for)? this week")]
_ESSAY_NEXT = re.compile(r"(?:what(?:'s| is| comes) next|what should i do(?: next| now)?|what do i (?:need|have) to do(?: next| now)?) (?:for|on|in|with) (?:my |the )?tok essay|how(?:'s| is) (?:my |the )?tok essay(?: (?:going|coming along|looking))?")
_POLITE = r"(?:(?:can you|could you|please|help me|let's|i want to|i need to|i'd like to|you should) )*"
_MAKE = [re.compile(p) for p in (
    rf"{_POLITE}(?:re-?)?(?:plan|schedule|map)(?: out)? {_X}(?: out)?(?: (?:back(?:wards)? )?from (?:the|its|their|my) (?:deadlines?|due dates?))?(?: (?:for me|by week|week by week))?",
    rf"{_POLITE}(?:make|build|create|draw up|write|give|get|come up with)(?: me)? (?:a |the )?(?:new |weekly |study )?(?:plan|schedule) (?:for|to finish|to do|to get through) {_X}",
    rf"{_POLITE}(?:break|split) {_X}(?: down| up)? into (?:small |smaller |weekly |small weekly )?(?:steps|tasks|chunks|pieces)")]
_HAVE = r"i(?:'ve| have)?(?: just| already| finally| now)*"
_DID = [re.compile(p) for p in (
    rf"(?:{_HAVE} (?:done|did|finished|completed|got through)|(?:i'm |i am )?(?:done|finished) with) {_STEP}(?: (?:for this week|this week|now|already|today))?",
    rf"(?:you can )?(?:mark|tick|check|cross) (?:off )?{_STEP}(?: (?:as )?(?:done|finished|complete|completed|off))?",
    rf"{_STEP}(?:'s| is| are) (?:all |already |now )?(?:done|finished|complete|completed)")]
_MISSED = [re.compile(p) for p in (
    rf"i (?:have |'ve )?(?:missed|skipped|forgot(?: about| to do)?|didn't (?:do|get to|get round to|finish|manage)|did not (?:do|finish)|haven't (?:done|finished|got to|started)|have not done|"
    rf"couldn't (?:do|finish)|can't (?:do|finish)|won't (?:do|get to|finish|manage|have time for)|don't have time for|have no time for) {_STEP}(?: this week| in time| yet)?",
    rf"(?:move|push|shift|put off|postpone|delay|leave) {_STEP}(?: back| off)?(?: (?:to|until|till|for) next week| by a week| a week)?")]
_BEHIND = re.compile(rf"i(?:'m| am)(?: (?:falling|running|really|a bit|way))* behind (?:on|with|in) {_X}")
_THAT_DONE = re.compile(rf"{_HAVE} (?:done|did|finished) (?:that|it|this)(?: one| step)?(?: already)?|(?:that|this)(?: one| step)?(?:'s| is) (?:already )?(?:done|finished)")
_THAT_MISSED = re.compile(r"i (?:didn't do|did not do|haven't done|missed|didn't get to|won't get to) (?:that|it|this)(?: one| step)?(?: yet)?|(?:move|push) (?:that|it)(?: one| back)? to next week")
_DID_SOME = re.compile(rf"{_HAVE} (?:done|did|finished|completed) (?:the |my |all the )?(?P<what>[a-z][a-z' -]{{2,60}})")
_KIND = r"(?P<kind>(?: (?:first |final |second |last )?draft| final(?: version)?)?)"
_DUE = [re.compile(p) for p in (
    rf"(?:no |actually )*(?:(?:my|the) )?(?:{_S} )?(?P<w>{_WORK}){_KIND}(?:'s| is| has to be| needs to be| must be)(?: now| actually)? (?:due|handed in|in|to be handed in)(?: in)?(?: on| by| for| before)? (?P<day>.+)",
    rf"i (?:have|need|'ve got|have got) to (?:hand in|submit|turn in) (?:(?:my|the) )?(?:{_S} )?(?P<w>{_WORK}){_KIND}(?: on| by| for)? (?P<day>.+)",
    rf"(?:the )?(?:deadline|due date) (?:for|of|on) (?:(?:my|the) )?(?:{_S} )?(?P<w>{_WORK}){_KIND} is(?: now| actually)?(?: on)? (?P<day>.+)")]
_VAGUE = re.compile(r"(?:(?:around |about |sometime |some time |early |late |mid |in |the |at |end |start |beginning |middle |of |next |this |a |few |couple |two |three |four )+)?"
                    r"(?:week|weeks|month|months|january|february|march|april|may|june|july|august|september|october|november|december|spring|summer|holidays?|break)")
_JUST_A_DAY = re.compile(r"(?:(?:it's|it is|that's|that is|i think|due|on|by|for|is) )*(?P<day>.+)")
_DUNNO = re.compile(r"(?:i )?(?:don't|do not) know(?: yet)?|(?:i'm )?not sure(?: yet)?|no idea|(?:there's|there is) no (?:date|deadline)(?: yet)?|(?:they|he|she) (?:hasn't|haven't) (?:said|told us)(?: yet)?")
_HANDED = [re.compile(p) for p in (
    rf"{_HAVE} (?P<how>handed in|submitted|turned in|done|finished|completed) {_X}{_KIND}(?: already| today)?",
    rf"(?:my |the )?(?:{_S} )?(?P<w>{_WORK}){_KIND}(?:'s| is| has been)(?: already| now| all)? (?P<how>handed in|submitted|turned in|done|finished|complete)")]
_SCHOOLS = re.compile(rf"(?:use|go by|go back to|follow|trust) (?:the )?(?:school(?:'s)?|toddle(?:'s)?)(?: calendar(?:'s)?)? (?:date|deadline|due date)(?: (?:for|on) {_X})?")


def tidied(text: str) -> str:
    t = re.sub(r"\s+", " ", re.sub(r"[?!,;]+|\.(?!\w)", " ", plain(text).lower().replace("’", "'"))).strip()
    t = re.sub(r"\bi\.? ?a\.?(?=['s ]|$)(?!s\b)", "ia", re.sub(r"\bi\.a\.'?s\b", "ias", t))
    return re.sub(r"^(?:(?:so|ok|okay|and|well|right|alright|yes|yeah|hey|jarvis|um|also|now) )+|(?: (?:please|sir|jarvis|thanks|thank you|then))+$", "", t)


def day_said(said: str, today: date) -> date | None:
    """ "friday the 5th of march" -> that day. None if it names no one day."""
    said = re.sub(r"^(?:on|by|for) |(?:,| in)? 20\d\d$", "", said.strip())
    said = re.sub(r"^(?:mon|tues|wednes|thurs|fri|satur|sun)day (?=.*(?:january|february|march|april|may|june|july|august|september|october|november|december))", "", said)
    return _day(said, today) if re.fullmatch(_DAY, said) else None


def _content(text: str) -> set[str]:
    return {w[:5] for w in re.findall(r"[a-z]{3,}", text.lower())} - {"the", "and", "for", "all", "with", "that", "this", "some", "again", "your"}


class WeeklyPlan:
    def __init__(self, ias):
        self.ias = ias                              # an IAs (ia.py), which keeps the plans with the rest it knows
        self._said = 0.0                            # when the steps were last talked about
        self._just = False                          # whether that was the last thing said to the IAs
        self._asked: tuple[str, str, float] = ("", "", 0.0)  # ("date" | "did" | "missed", which IA, when) behind a question of his
        self._undated: list[str] = []               # what else there is to ask a date for, once that is answered
        self._no_idea: set[str] = set()             # and what he was told there is no date for yet, so it isn't asked every time

    @property
    def plans(self) -> dict:
        return self.ias.kept["plan"]

    def _today(self) -> date:
        return self.ias.now().date()

    # ---------- which there are ----------
    def names(self, files) -> list[str]:
        """What is planned: the written IAs not finished yet, and the TOK essay. An oral or exhibition only if asked for by name."""
        i = self.ias
        subjects = i.subjects(files)
        out = [s for s in subjects if s not in i.kept["done"] and (s not in ia._CALLED or s in self.plans)]
        extra = list(i.extras())
        if ESSAY not in extra and ESSAY not in i.kept["done"] and (i.next_item(ESSAY) or i._named(ESSAY, files)):
            extra.append(ESSAY)
        return [*out, *extra]

    def _file(self, name: str, files):
        """(the user's newest draft, or None, and whether there is one that may be somebody else's)."""
        if name not in ia._HAVE_ONE:
            return self.ias._named(name, files), False
        found = self.ias._candidates(name, files)
        if not found:
            return None, False
        return (found[0], False) if self.ias._sure(name, found[0]) else (None, True)

    def _due(self, name: str) -> dict | None:
        return self.ias._due().get(name) if name in ia._HAVE_ONE else self.ias.next_item(name)

    # ---------- keeping a plan true ----------
    def sync(self, name: str, files) -> dict | None:
        """The plan as it is today: made if there was none, and changed where the date, the draft or the week has. None if
        there is no date to plan back from, or it can't be told which draft is the user's."""
        due, today = self._due(name), self._today()
        plan = self.plans.get(name)
        if not due:
            if self.plans.pop(name, None):
                self.ias._save()
            return None
        f, doubt = self._file(name, files)
        if doubt and not plan:
            return None
        before = repr(plan)
        when, title = due["when"].date(), due["title"]
        reading = self.ias.kept["seen"].get(name) or {}
        read = str(reading.get("when") or "") if self.ias._step(name, f) else ""
        if plan and (date.fromisoformat(plan["due"]) < today or is_draft(plan["title"]) != is_draft(title)):
            plan = None  # that date is behind us, so this is about the next one
        new = None
        if read and read != (plan or {}).get("read"):
            new = [*((s["do"].strip().rstrip("."), s.get("minutes") or 0) for s in reading["steps"]), *((s, 0) for s in (_LAST_OF_DRAFT if is_draft(title) else _LAST))]
        elif not plan or (f and not plan["begun"] and not plan["read"]):
            new = [(s, 0) for s in usual(name, f is not None, title)]
        plan = plan or {"read": "", "moved": 0, "steps": []}
        if new:
            kept = [s for s in plan["steps"] if s["done"]]
            plan["steps"] = [*kept, *({"do": do, "minutes": minutes, "done": ""} for do, minutes in new)]
        left = [s for s in plan["steps"] if not s["done"]]
        late = [s for s in left if s.get("by") and date.fromisoformat(s["by"]) < today]
        for s in late:
            s["late"] = True
        if left and (new or late or plan["due"] != when.isoformat()):
            spread(left, today, when)
        plan.update(due=when.isoformat(), title=title, read=read or plan["read"], begun=bool(f) or plan.get("begun", False))
        self.plans[name] = plan
        if repr(plan) != before:
            self.ias._save()
        return plan

    def now(self, plan: dict) -> list[dict]:
        """The steps for this week that aren't done."""
        today = self._today().isoformat()
        return [s for s in plan["steps"] if not s["done"] and s["start"] <= today]

    def coming(self, name: str) -> str:
        """The next step in the plan for this one, whenever it is, or "" if there is no plan."""
        return next((s["do"] for s in (self.plans.get(name) or {"steps": []})["steps"] if not s["done"]), "")

    def _did_this_week(self, plan: dict) -> bool:
        today = self._today()
        sunday = today - timedelta(days=(today.weekday() + 1) % 7)
        return any(s["done"][:10] >= sunday.isoformat() for s in plan["steps"] if s["done"])

    def worked(self) -> bool:
        return any(self._did_this_week(p) for p in self.plans.values())

    # ---------- saying it ----------
    def _on(self, day: str) -> str:
        return self.ias._on(datetime.fromisoformat(day))

    def _by(self, day: str) -> str:
        said = self._on(day)
        return said if said == "today" else f"by {said.removeprefix('on ')}"

    def called(self, name: str) -> str:
        return self.ias._name(name)

    @staticmethod
    def _doing(s: dict) -> str:
        return s["do"][:1].lower() + s["do"][1:] if re.match(r"[A-Z][a-z]", s["do"]) else s["do"]

    def _step_said(self, s: dict) -> str:
        minutes = f", about {s['minutes']} minutes" if s["minutes"] else ""
        return f"{self._doing(s)}{minutes}, {self._by(s['by'])}"

    def _lines(self, name: str, plan: dict, only_now: bool) -> str:
        steps = self.now(plan) if only_now else plan["steps"]
        lines = [f"**{self.called(name)}**, due {self._on(plan['due'])}", *(f"- [{'x' if s['done'] else ' '}] {s['do']}{self._detail(s)}" for s in steps)]
        nxt = next((s for s in plan["steps"] if not s["done"]), None) if not steps else None
        return "\n".join([*lines, f"Nothing this week. Next: {nxt['do']} ({self._by(nxt['by'])})" if nxt else ""]).strip()

    def _detail(self, s: dict) -> str:
        return "" if s["done"] else f" ({f'{s['minutes']} min, ' if s['minutes'] else ''}{self._by(s['by'])})"

    def _show(self, title: str, plans: list[tuple[str, dict]], only_now: bool):
        self.ias.card = {"title": title, "text": "\n\n".join(self._lines(n, p, only_now) for n, p in plans), "key": "ia-plan"}

    def _talked(self):
        self._said, self._just = time.time(), True

    def week(self) -> str:
        """This week's steps for all of them, nearest deadline first."""
        i, files = self.ias, self.ias.files.index.files()
        names = self.names(files)
        if not names:
            return f"I can't see which IAs you have, {i.user}. Sign me in to Toddle, or tell me when one is due." if not i.subjects(files) else f"You've told me they're all done, {i.user}."
        plans = sorted(((n, p) for n in names if (p := self.sync(n, files))), key=lambda x: x[1]["due"])
        without = [n for n in names if n not in dict(plans)]
        undated = [n for n in without if not self._due(n)]
        whose = [n for n in without if n not in undated]
        said, quiet = [], []
        for n, p in plans[:MOST_SPOKEN + 2]:
            steps = self.now(p)
            if not steps:
                quiet.append((n, p))
                continue
            late = " Left over from before:" if any(s.get("late") for s in steps) else ""
            more = f", and {len(steps) - 2} more" if len(steps) > 2 else ""
            said.append(f"{self.called(n)}, due {self._on(p['due'])}.{late} {ia._cap('; then '.join(map(self._step_said, steps[:2])))}{more}.")
        if said:
            said.insert(0, f"This week, {i.user}.")
        done = [self.called(n) for n, p in quiet if self._did_this_week(p)]
        if done:
            said.append(f"This week's work on your {ia._and(done)} is done.")
        idle = [self.called(n) for n, p in quiet if not self._did_this_week(p)]
        if idle:
            said.append(f"Nothing this week for your {ia._and(idle)}.")
        if whose:
            said.append(f"I can't tell which {ia._and([self.called(n) for n in whose])} draft is yours. Say \"plan my {whose[0]} IA\" and I'll ask.")
        if undated:
            said.append(self._no_date(undated))
        if plans:
            self._show("Your IAs this week", plans, only_now=True)
        self._talked()
        return " ".join(said)

    def _no_date(self, names: list[str], again: bool = False) -> str:
        calendar = "in the school calendar" if self.ias._dates_known() else "yet, and I haven't been able to read the school's"
        said = f"I have no date for your {ia._and([self.called(n) for n in names])} {calendar}."
        ask = [n for n in names if again or n not in self._no_idea]
        if not ask:
            return said
        self._undated = ask[1:]
        self._asked = ("date", ask[0], time.time())
        return f"{said} When is {'it' if len(names) == 1 else f'the {ask[0]} one'} due?"

    def _next_undated(self) -> str:
        """The next question about a date, after an answer to the last."""
        if self._asked[0] or not self._undated:
            return ""
        name, *self._undated = self._undated
        self._asked = ("date", name, time.time())
        return f"And when is your {self.called(name)} due?"

    def one(self, name: str, first: str = "", unread: bool = False) -> str:
        """The whole plan for one of them. unread: its draft couldn't be read just now."""
        files = self.ias.files.index.files()
        plan = self.sync(name, files)
        self._talked()
        if name in ia._HAVE_ONE:
            self.ias._about = (name, time.time())
        if not plan:
            return self._no_date([name], again=True)
        self._show(f"Plan for your {self.called(name)}", [(name, plan)], only_now=False)
        left = [s for s in plan["steps"] if not s["done"]]
        title = f"Your {self.called(name)}{' draft' if is_draft(plan['title']) else ''}"
        said = [first, f"{title} is due {self._on(plan['due'])}."]
        if not left:
            return " ".join(filter(None, [*said, "Every step is done. Tell me once it's handed in."]))
        now = self.now(plan)
        said.append(f"This week: {'; then '.join(map(self._step_said, now[:2]))}." if now else "There's nothing left for this week.")
        after = [s for s in left if s not in now[:2]]
        if after:
            said.append(f"After that: {self._step_said(after[0])}." + (f" The other {len(after) - 1} are on your display." if len(after) > 2 else ""))
        most = max(sum(s["by"] == x["by"] for s in left) for x in left)
        if most > 2:
            said.append(f"It's tight: up to {most} steps in one week.")
        if not plan["read"]:
            f, _ = self._file(name, files)
            said.append("Those are the usual steps, as I couldn't read your draft just now." if unread else
                        f"Those are the usual steps. Say \"plan my {self.called(name)}\" and I'll fit them to your draft." if f and f.ext == "docx" else "Those are the usual steps.")
        return " ".join(filter(None, said))

    def tonight(self, name: str, files) -> str | None:
        """This week's step on this one, for the wrap-up. "" if there's nothing left for this week, None if there is no plan."""
        plan = self.sync(name, files) if name in self.plans else None
        if not plan:
            return None
        steps = self.now(plan)
        return steps[0]["do"] if steps else ""

    # ---------- what he says about it ----------
    def _named(self, said: str, work: str = "") -> str | None:
        """ "tok" -> "TOK essay", "econ" -> "Economics". None if it is neither an IA nor something on the list."""
        said, essay = re.sub(r"^(?:my|the) ", "", (said or "").strip()), "essay" in (work or "")
        full = f"{said} essay" if essay else said
        extra = next((n for n in {ESSAY, *self.ias.kept["extra"]} if n.lower() == full), None)
        if extra or essay:
            return extra
        if said in ("tok", "theory of knowledge") and not work:
            return ESSAY
        return ia.subject_said(said)

    def _which(self, m: re.Match) -> tuple[bool, str]:
        """(whether what is named can be about this at all, its name or "")."""
        g = m.groupdict()
        said, work = (g.get("s") or g.get("s2") or "").strip(), g.get("w") or g.get("w2") or ""
        if not said:
            return "essay" not in work, ""
        name = self._named(said, work)
        return bool(name), name or ""

    def handle(self, text: str) -> str | None:
        """What to say, if this is about the plan. None: it isn't, or the draft is to be read for it (ias.job)."""
        just, self._just = self._just and time.time() - self._said < JUST_NOW, False
        asked, self._asked = self._asked, ("", "", 0.0)
        t = tidied(text)
        if len(t.split()) > 20 or ANOTHER_STEP.search(re.sub(r"^\w+ ", "", t)):
            return None
        if asked[0] and time.time() - asked[2] < JUST_NOW:
            said = self._answered(asked[0], asked[1], t)
            if said:
                return said
        recent = time.time() - self._said < RECENT
        for rx in _DUE:
            m = rx.fullmatch(t)
            if m:
                ok, name = self._which(m)
                return self._dated(name or self.ias._current(), m["day"], m["kind"]) if ok else None
        m = _SCHOOLS.fullmatch(t)
        if m:
            ok, name = self._which(m)
            name = name or self.ias._current() or next(iter(self.ias.kept["due"]), "")
            return self._schools(name) if ok and name else None
        for rx in _HANDED:
            m = rx.fullmatch(t)
            ok, name = self._which(m) if m else (False, "")
            if ok and (m["kind"] or name == ESSAY or name in self.ias.kept["extra"]):
                return self._handed(name or self.ias._current(), m["how"], "draft" in m["kind"])
        for what, rxs in (("did", _DID), ("missed", _MISSED), ("see", _SEE)):
            for rx in rxs:
                m = rx.fullmatch(t)
                if not m:
                    continue
                g = m.groupdict()
                ok, name = self._which(m)
                if not ok:
                    continue
                if "n" in g and not (name or g.get("w") or g.get("w2") or (recent and what != "see") or (recent and g.get("week"))):
                    continue  # "I've finished the steps": of something else
                if what == "see":
                    return self.one(name) if name else self.week()
                every = bool(g["all"]) or g["n"].endswith("s")
                return self._did(name, every) if what == "did" else self._missed(name, last=(g["week"] or "").startswith("last"))
        m = _BEHIND.fullmatch(t)
        if m:
            ok, name = self._which(m)
            return self._missed(name, last=True) if ok else None
        for rx in _MAKE:
            m = rx.fullmatch(t)
            if m:
                ok, name = self._which(m)
                if not ok:
                    return None
                name = name or ("" if re.search(r"s$", m["w"]) else self.ias._current())
                return self.make(name, text) if name else self.week()
        if _ESSAY_NEXT.fullmatch(t):
            return self.make(ESSAY, text)
        if just and _THAT_DONE.fullmatch(t):
            return self._did("", False)
        if just and _THAT_MISSED.fullmatch(t):
            return self._missed("", last=False)
        m = _DID_SOME.fullmatch(t) if recent else None
        return self._did_some(m["what"]) if m else None

    def make(self, name: str, text: str) -> str | None:
        """A plan for one of them. If its draft can be read and hasn't been since it changed, that comes first (ias.look)."""
        i, files = self.ias, self.ias.files.index.files()
        if name in ia._HAVE_ONE:
            i.kept["done"].pop(name, None)  # asked for by name, so it isn't finished with
            asks = i._whose("plan", name, "", files)
            if asks:
                return asks
        f, _ = self._file(name, files)
        due = self._due(name)
        if due and f and f.ext == "docx" and not i._step(name, f):
            i.job = {"text": text, "subject": name, "file": f, "newer": None, "due": due, "notes": i._notes(name, files),
                     "plan": max(3, min(8, len(weeks(self._today(), due["when"].date())) - 1))}
            return None
        return self.one(name)

    def _answered(self, what: str, name: str, t: str) -> str | None:
        if what == "date":
            if _DUNNO.fullmatch(t):
                self._no_idea.add(name)
                return f"Then I'll leave your {self.called(name)} unplanned until there's a date, {self.ias.user}. {self._next_undated()}".strip()
            m = _JUST_A_DAY.fullmatch(t)
            said = self._dated(name, m["day"]) if m and (day_said(m["day"], self._today()) or _VAGUE.fullmatch(m["day"])) else None
            return f"{said} {self._next_undated()}".strip() if said else None
        if re.fullmatch(r"(?:both|all)(?: of (?:them|those))?", t):
            return " ".join(filter(None, (self._did(n, True) if what == "did" else self._missed(n, False) for n in list(self.plans) if self.now(self.plans[n]))))
        m = re.fullmatch(rf"(?:(?:the|my|for|it's|it was) )*(?P<s>[a-z ]+?)(?: (?P<w>{_WORK}))?(?: (?:one|step))?", t)
        found = self._named(m["s"], m["w"] or "") if m else None
        if found not in self.plans:
            return None
        return self._did(found, False) if what == "did" else self._missed(found, False)

    def _open(self, name: str, what: str) -> tuple[str, dict] | str:
        """The plan meant, with something still to do in it, or what to say instead."""
        files = self.ias.files.index.files()
        if name:
            had = name in self.plans
            plan = self.sync(name, files)
            if not plan or not had:
                return self.one(name, f"I hadn't given you a step for your {self.called(name)} yet, {self.ias.user}." if plan else "")
            return name, plan
        plans = [(n, p) for n in self.names(files) if n in self.plans and (p := self.sync(n, files))]
        if not plans:
            return self.week()
        busy = [x for x in plans if self.now(x[1])]
        if len(busy) > 1:
            self._asked = (what, "", time.time())
            return f"Which one, {self.ias.user}? {ia._and([self.called(n) for n, _ in busy])}."
        return busy[0] if busy else f"There was nothing left for this week, {self.ias.user}."

    def _did(self, name: str, every: bool) -> str:
        if not name and every:  # "I've done this week's steps"
            plans = [(n, p) for n in self.names(self.ias.files.index.files()) if n in self.plans and (p := self.plans[n]) and self.now(p)]
            if len(plans) > 1:
                return self._tick([(n, p, s) for n, p in plans for s in self.now(p)])
        got = self._open(name, "did")
        if isinstance(got, str):
            return got
        name, plan = got
        steps = self.now(plan) or [s for s in plan["steps"] if not s["done"]][:1]  # done ahead of its week
        return self._tick([(name, plan, s) for s in (steps if every else steps[:1])]) if steps else f"Every step on your {self.called(name)} was done already, {self.ias.user}."

    def _tick(self, done: list[tuple[str, dict, dict]]) -> str:
        for _, _, s in done:
            s["done"] = self.ias.now().isoformat(timespec="minutes")
            s.pop("late", None)
        self.ias._save()
        self._talked()
        names = list(dict.fromkeys(n for n, _, _ in done))
        self._show("Your IAs this week" if len(names) > 1 else f"Plan for your {self.called(names[0])}", [(n, self.plans[n]) for n in names], only_now=False)
        if len(names) > 1:
            return f"Well done, {self.ias.user}. That's this week's work on your {ia._and([self.called(n) for n in names])}."
        plan, step = done[0][1], done[0][2]
        left = [s for s in plan["steps"] if not s["done"]]
        ticked = f"Ticked off: {self._doing(step)}." if len(done) == 1 else f"That's {len(done)} steps ticked off."
        if not left:
            return f"{ticked} That was the last step on your {self.called(names[0])}, {self.ias.user}. Tell me once it's handed in."
        return f"{ticked} {'Also this week' if self.now(plan) else 'Next, after this week'}: {self._step_said(left[0])}."

    def _did_some(self, what: str) -> str | None:
        """ "I've done the uncertainties": the step that is about that, if just one is."""
        words = _content(what)
        found = [(n, p, s) for n, p in self.plans.items() if n not in self.ias.kept["done"] for s in p["steps"] if not s["done"] and words and words <= _content(s["do"])]
        return self._tick(found) if len(found) == 1 else None

    def _missed(self, name: str, last: bool) -> str:
        """What is left is spread again: over the weeks from next week, or from this one if it was last week's."""
        got = self._open(name, "missed")
        if isinstance(got, str):
            return got
        name, plan = got
        left = [s for s in plan["steps"] if not s["done"]]
        called, today, due = self.called(name), self._today(), date.fromisoformat(plan["due"])
        if not left:
            return f"There's nothing left on your {called}, {self.ias.user}."
        self._talked()
        sunday = today + timedelta(days=(6 - today.weekday()) % 7 or 7)
        if last:
            start = today
        elif not self.now(plan):
            return f"There was nothing left for this week on your {called}, {self.ias.user}. Next is to {self._step_said(left[0])}."
        elif sunday >= due:
            return f"There's no week left to move it to: your {called} is due {self._on(plan['due'])}. The step is still to {self._doing(left[0])}."
        else:
            start = sunday
        spread(left, start, due)
        plan["moved"] = plan.get("moved", 0) + 1
        self.ias._save()
        self._show(f"Plan for your {called}", [(name, plan)], only_now=False)
        most = max(sum(s["by"] == x["by"] for s in left) for x in left)
        fits = f"The {len(left)} steps left still fit before it's due" if len(left) > 1 else "It still fits before it's due"
        tight = f", with up to {most} in a week" if most > 1 else ""
        return f"No matter, {self.ias.user}. {ia._cap(self._step_said(left[0]))}. {fits} {self._on(plan['due'])}{tight}."

    def _dated(self, name: str, said: str, kind: str = "") -> str | None:
        """A date from the user. It counts for more than the school's for the same thing."""
        i = self.ias
        day = day_said(said, self._today())
        if not day and not _VAGUE.fullmatch(said):
            return None
        if not name:
            return f"Which one is due then, {i.user}? Say it with the subject."
        called = f"{self.called(name)}{' draft' if 'draft' in kind else ''}"
        if not day:
            self._asked = ("date", name, time.time())
            return f"Which day exactly, {i.user}? I'd rather not guess at it."
        if day < self._today():
            return f"That's already gone, {i.user}. When is your {called} due?"
        school = next((x for x in i.school_items(name) if is_draft(x["title"]) == is_draft(called)), None)
        i.kept["due"][name] = {"when": day.isoformat(), "title": called}
        i.kept["done"].pop(name, None)
        i._save()
        differs = f"Noted, though the school calendar says {self._on(school['when'].isoformat()).removeprefix('on ')}. I'll go by yours." if school and school["when"].date() != day else "Noted."
        files = i.files.index.files()
        if self._file(name, files)[1] and name not in self.plans:
            return f"{differs} Your {called} is due {self._on(day.isoformat())}. Say \"plan my {name} IA\" and I'll ask which draft is yours."
        return self.one(name, differs)

    def _schools(self, name: str) -> str:
        had = self.ias.kept["due"].pop(name, None)
        if not had:
            return f"I'm already going by the school's date for your {self.called(name)}, {self.ias.user}."
        self.ias._save()
        return self.one(name, "Back to the school's date.") if self._due(name) else f"The school calendar has no date for your {self.called(name)}, so there's nothing to plan back from now."

    def _handed(self, name: str, how: str, draft: bool) -> str | None:
        """A draft handed in leaves the next date to plan for. Anything else finished with comes off the list."""
        i, due = self.ias, self._due(name) if name else None
        if not name or (draft and how in ("done", "finished", "completed", "complete")):
            return None  # a finished draft isn't handed in yet, and says nothing about which step
        if draft or (due and is_draft(due["title"]) and how in ("handed in", "submitted", "turned in")):
            if not due:
                return None
            if not is_draft(due["title"]):
                return f"Good. The next date for your {self.called(name)} is {self._on(due['when'].isoformat()).removeprefix('on ')}, {i.user}."
            i.kept["in"][name] = due["when"].date().isoformat()
            self.plans.pop(name, None)
            i._save()
            return self.one(name, "Good, that's the draft handed in.") if self._due(name) else f"Good, that's the draft of your {self.called(name)} handed in. I have no later date for it."
        i.kept["done"][name] = i.now().isoformat(timespec="minutes")
        i._save()
        return f"Good. I'll leave your {self.called(name)} out from now on. Nothing has changed in Toddle."

    def ticked(self, card: dict):
        """A line was ticked on the display (stage.py)."""
        if card.get("key") != "ia-plan":
            return
        about = None
        for line in card["text"].splitlines():
            head = re.match(r"\*\*(.+?)\*\*", line)
            if head:
                about = next((p for n, p in self.plans.items() if self.called(n) == head[1]), None)
            m = re.match(r"- \[([ xX])\] (.+)$", line)
            for s in about["steps"] if m and about else ():
                if m[2] == s["do"] or m[2].startswith(s["do"] + " ("):
                    s["done"] = (s["done"] or self.ias.now().isoformat(timespec="minutes")) if m[1] != " " else ""
        self.ias._save()
        self._talked()

    def act(self, what: str, said: str) -> str | None:
        """For the planner's `ia` step. None if the draft is to be read first."""
        t = tidied(said)
        m = re.match(rf"(?:(?:my|the) )?(?P<s>[a-z][a-z ]*?)?(?: ?\b(?P<w>{_WORK}))?(?P<kind>(?: (?:first |final )?draft)?)(?:(?: is)?(?: due)?(?: on| by)? (?P<day>{_DAY}|\d{{4}}-\d\d-\d\d))?$", t)
        name = (self._named(m["s"] or "", m["w"] or "") if m else None) or ""
        if (m is None or m["s"]) and not name:
            return "I couldn't tell which one you meant."
        if what == "plan":
            return self.make(name, said) if name else self.week()
        if what == "step done":
            return self._did(name, not name)
        if what == "step missed":
            return self._missed(name, last=False)
        if what == "handed in":
            return self._handed(name, "handed in", bool(m["kind"])) or "I have no date for that draft, so there's nothing to take off."
        day = m["day"] or ""
        if re.fullmatch(r"\d{4}-\d\d-\d\d", day):
            try:
                day = f"{(d := date.fromisoformat(day)).day} {d:%B}".lower()
            except ValueError:
                day = ""
        return (self._dated(name, day, m["kind"]) if day else None) or "I didn't catch the day it's due."
