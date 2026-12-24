"""Revising what the quiz found weak: when a missed topic comes back, and getting ready for a test.

A topic missed in a quiz comes back the next day, then after longer and longer gaps each time it is answered
right (GAPS). Answering it again before it is due changes nothing, since that only shows it is still fresh.
quiz.py keeps the results and asks the questions. Nothing here speaks up by itself.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from .toddle import _NAMES, AHEAD_DAYS, _day, _titled, day_named

GAPS = (1, 3, 7, 16, 35)  # days until a topic comes back; right after the last of them, and it is learnt
FAR_DAYS = 150            # how far ahead a test is looked for in what ia.py has saved
READY_QUESTIONS = 8       # in a round for a test, unless told how many
MOST_BARS = 8             # topics on the display for one subject

_ALSO_SAID = [("Economics", r"eco"), ("Physics", r"phys"), ("Computer Science", r"comp(?:uter)? sci\w*|computing"), ("Arabic", r"arabic")]


# ---------- subjects ----------
def subject_in(text: str) -> str:
    """The school subject named in what was said or kept: "my chem test" -> "Chemistry". "" if none is."""
    return next((name for name, words in [*_NAMES, *_ALSO_SAID] if re.search(rf"\b(?:{words})\b", text, re.IGNORECASE)), "")


def same_subject(a: str, b: str) -> bool:
    a, b = (subject_in(x) or x.strip() for x in (a, b))
    return a.lower() == b.lower() or bool(re.match(r"(?:Arabic|English)\b", a)) and a.split()[0] == b.split()[0]


# ---------- growing gaps ----------
def schedule(r: dict, points: float, today: date):
    """Set when a topic comes back, after an answer worth `points`."""
    due = r.get("due", "")
    if points < 1:
        r["step"] = max(0, r.get("step", 0) - 1) if points else 0
        r["due"] = (today + timedelta(days=GAPS[0])).isoformat()
    elif due and due <= today.isoformat():
        r["step"] = r.get("step", 0) + 1
        learnt = r["step"] >= len(GAPS)
        r["due"] = "" if learnt else (today + timedelta(days=GAPS[r["step"]])).isoformat()


def lately(r: dict) -> int:
    """The last few marks, as a percentage."""
    return round(100 * sum(r["last"]) / len(r["last"])) if r["last"] else 0


def back_on(r: dict, today: date) -> str:
    """ "tomorrow", "on Friday", "now"; "" for a topic that isn't coming back."""
    if not r["due"]:
        return ""
    due = date.fromisoformat(r["due"])
    return "now" if due <= today else _day(due, today)


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def progress(subjects: dict[str, dict[str, dict]], today: date) -> str:
    """The card: a bar for each topic, weakest first, and when the missed ones come back."""
    parts = []
    for subject, topics in subjects.items():
        rows = sorted(topics.items(), key=lambda x: (lately(x[1]), x[0]))
        shown = [(_cap(" ".join(re.sub(r"[:|]", " ", t).split())), lately(r)) for t, r in rows[:MOST_BARS]]
        text = f"### {subject}\n"
        text += "```chart\nbar %\n" + "\n".join(f"{t}: {n}" for t, n in shown) + "\n```" if len(shown) > 1 else f"{shown[0][0]}: {shown[0][1]}%"
        if len(rows) > MOST_BARS:
            text += f"\nand {len(rows) - MOST_BARS} more, all stronger than these"
        back: dict[str, list[str]] = {}
        for t, r in sorted(topics.items(), key=lambda x: x[1]["due"]):
            when = back_on(r, today)
            if when:
                back.setdefault(when, []).append(t)
        text += "".join(f"\n- **{'Ready to go over' if when == 'now' else f'Back {when}'}:** {', '.join(ts)}" for when, ts in list(back.items())[:4])
        parts.append(text)
    return "\n\n".join(parts)


# ---------- "help me get ready for my physics test" ----------
_TEST = r"(?:tests?|exams?|mocks?|papers?(?: (?:\d|one|two|three))?|quiz|assessments?|midterms?|finals?)"
_WHICH = rf"(?:my|the|a|an|this|that|our|tomorrow's|today's) (?P<about>(?:\S+ ){{0,6}}?){_TEST}(?P<tail>(?: \S+){{0,8}})"
_READY = r"(?:help me (?:to )?(?:get ready|prepare|prep|revise|study|practi[sc]e|cram)|(?:get|make) me ready|prep(?:are)? me|get ready|prep(?:are)?|revise|cram)"
_FOR_TEST = re.compile(rf"(?:{_READY}|(?:quiz|drill|test) me(?: (?:on|about|in) .+?)?) (?:for|before|ahead of) {_WHICH}")
_HAVE_TEST = re.compile(rf"(?:i have|i've got|i got|there's|there is|we have|we've got) {_WHICH.replace('{0,8}', '{0,8}?')}(?: (?:and|so|please|can you|could you))*"
                        rf" (?:{_READY}|quiz me)(?: (?:for|on) (?:it|that))?")
_NOT_SCHOOL = re.compile(r"\b(?:driving|eye|blood|covid|hearing|drugs?|fitness|medical|health|speed|mic|microphone|sound)\b")
_ALSO_DO = re.compile(r"\b(?:and|then) (?:play|open|set|remind|email|message|start|put|turn|add|send|make|write)\b")
_DAY = re.compile(r"\b(?:today|tonight|tomorrow|(?:mon|tues|wednes|thurs|fri|satur|sun)day)\b")


def preparing(t: str) -> dict | None:
    """{"subject", "day"} when what was said (normalized, without its lead-in) asks to get ready for a test of theirs."""
    m = _FOR_TEST.fullmatch(t) or _HAVE_TEST.fullmatch(t)
    if not m or _NOT_SCHOOL.search(m["about"]) or _ALSO_DO.search(t):
        return None
    day = _DAY.search(t)
    return {"subject": subject_in(t), "day": day[0] if day else ""}


class TestDates:
    """The user's own upcoming tests, from Toddle."""
    __test__ = False  # not something for pytest

    def __init__(self, toddle=None, far=None, now=datetime.now):
        """far is the Toddle that looks months ahead (see ia.py). Only what it has saved is used."""
        self.toddle, self.far, self.now = toddle, far, now

    def _all(self) -> list[dict] | None:
        """Soonest first. None if they can't be known."""
        if not self.toddle or not self.toddle.connected:
            return None
        found, looked = [], False
        for t, days, wait in ((self.toddle, AHEAD_DAYS, True), (self.far, FAR_DAYS, False)):
            if t is None:
                continue
            try:
                known = {(x["subject"], x["when"].date()) for x in found}
                found += [x for x in t.tests(days, wait=wait) if (x["subject"], x["when"].date()) not in known]
                looked = True
            except Exception as e:  # Chrome or the network: the quiz goes on without the date
                print(f"[revision] no test dates: {e}")
        now = self.now()
        ahead = [x for x in found if x["when"] > now or (x["when"].date() == now.date() and not x["when"].hour)]  # midnight: no time given
        return sorted(ahead, key=lambda x: x["when"]) if looked else None

    def next(self, subject: str, day: str = "") -> tuple[dict | None, bool]:
        """(the test meant, whether the calendar could be read). With no subject, the soonest of any."""
        tests = self._all()
        if tests is None:
            return None, False
        mine = [x for x in tests if not subject or same_subject(x["subject"] or x["title"], subject)]
        on = day_named(day, self.now().date()) if day else None
        return next((x for x in mine if x["when"].date() == on), None) if on else next(iter(mine), None), True

    def say(self, test: dict) -> str:
        return f"The calendar has {_titled(test)} {_day(test['when'].date(), self.now().date())}."
