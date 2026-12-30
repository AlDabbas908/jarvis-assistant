""" "What do I need for school tomorrow?": the things that go with tomorrow's lessons.

The user says once what goes with a lesson or a day ("I need to bring my calculator for maths", "I need my PE kit on Sundays"), or what is only for one day
("put the poster board in my bag for tomorrow"). From then on the timetable from Toddle says which of it is for tomorrow. It is also said in "wrap up my day" and in the
morning's briefing. No model is asked. Kept in workspace/.jarvis_bag.json, and the same on both computers where his memory is shared.
"""
from __future__ import annotations

import json
import re
import threading
from datetime import date, datetime, timedelta
from pathlib import Path

from .conversation import unkept_lists
from . import toddle as school
from .personality import normalize

DAYS = "monday tuesday wednesday thursday friday saturday sunday".split()
LOOK_AHEAD = 5      # days, to find the next one with lessons
MOST = 60           # things kept
LONGEST = 60        # letters of one thing
WAIT = 6.0          # seconds for Toddle

_SUBJECT = school._SUBJECT.replace("?P<s>", "?P<{0}>").replace("tok|", r"tok|p\.?e|physical education|sports?|swimming|art|music|drama|cas|geography|")
_DAY = r"(?:today|tomorrow|(?:this |next |on )?(?:mon|tues|wednes|thurs|fri|satur|sun)day)"
_EVERY = r"(?:(?:on |every |each )*(?P<{0}>(?:mon|tues|wednes|thurs|fri|satur|sun)day)s|every (?P<{0}2>(?:mon|tues|wednes|thurs|fri|satur|sun)day)|every (?P<{0}3>day|school day))"
_FOR = rf"(?:(?:for|to|in|with|when i have) (?:my |every |each )?{_SUBJECT.format('sub')}(?: (?:lessons?|class(?:es)?))?|{_EVERY.format('every')}|(?:for |on )?(?P<once>{_DAY}))"
_LEAD = re.compile(r"^(?:(?:please|ok|okay|so|and|also|now|jarvis|remember that|remember|don't forget|note|can you|could you|tell me|remind me) )+(?!to )")
_TAIL = re.compile(r"(?: (?:please|now|jarvis|sir|thanks|thank you|too|as well|then))+$")
_BAG = r"(?:my |the )?(?:school ?)?(?:bag|backpack|back pack|rucksack)"
_THING = r"(?:(?:my|a|an|the|some) )?(?P<what>[\w' -]+?)"
# What nobody asks an assistant to fetch, so "I need my calculator for maths" can only be about the bag.
_PACKED = re.compile(r"\b(?:calculators?|lab ?coats?|goggles|kit|trainers|sneakers|shoes|boots|books?|textbooks?|notebooks?|workbooks?|booklets?|copybooks?|ruler|compass|protractor|geometry set|laptop|charger|headphones|earphones|"
                     r"folder|binder|pens?|pencils?|pencil case|racket|racquet|uniform|clothes|t-?shirt|swimsuit|towel|water bottle|bottle|lunch|snacks?|apron|sketch ?book|paints?|poster(?: board)?|tie|jacket|hoodie|id(?: card)?|usb(?: stick)?)\b")
_NOT_A_THING = re.compile(r"^(?:to|it|that|this|help|you|know|be|do|more|better|new)\b|\b(?:to|up|back|sister|brother|mum|mom|dad|mother|father|friends?|cousin|someone|everyone)\b")
_KEEP = (
    re.compile(rf"i(?: always| will|'ll)? (?:need|have|'ve got|got|must|should|'m supposed) ?(?:to )?(?:(?P<sure>bring|pack)|take|have) {_THING}(?: (?:to|in|into) school)? {_FOR}"),
    re.compile(rf"i(?: always)? need {_THING} {_FOR}"),
    re.compile(rf"(?:for |in )?(?:my )?{_SUBJECT.format('sub')}(?: (?:lessons?|class(?:es)?))? (?:i (?:always )?need|i (?:always )?(?:need|have) to (?:(?P<sure>bring|pack)|take)|needs) {_THING}"),
    re.compile(rf"(?P<sure>put|add|pack|stick) {_THING} (?:in|into|to|on) {_BAG}(?: list)?(?: {_FOR})?"),
    re.compile(rf"(?P<sure>pack) {_THING} {_FOR}"),
)
_DROP = (
    re.compile(rf"(?:take|remove|delete|drop|get) {_THING} (?:out of|from|off|off of) {_BAG}(?: list)?(?: {_FOR})?"),
    re.compile(rf"i (?:don't|do not|no longer) (?:need|have)(?: to (?:bring|take|pack))? {_THING} {_FOR}(?: any ?more)?"),
)
_CLEAR = re.compile(rf"(?:clear|empty|forget|wipe)(?: out)? (?:everything in |all of )?(?:{_BAG}(?: list)?|what i (?:need|pack) for school)")
_WHEN = rf"(?: (?:for |on )?(?P<day>{_DAY}))?"
_ASK = (
    re.compile(rf"what (?:do|should|must|will) (?:i|we) (?:need(?: to)?|have to) ?(?:bring|take|pack|have)?(?: with me)? (?:for|to|at) school{_WHEN}"),
    re.compile(rf"what (?:do|should|must|will) (?:i|we) (?:(?:need|have) to )?(?:bring|take|pack)(?: (?:for|to) school)?(?: for| on)? (?P<day>{_DAY})(?: (?:for|to) school)?"),
    re.compile(rf"what (?:do|should|must) i (?:(?:need|have) to )?(?:bring|take|pack) (?:to|for) school{_WHEN}"),
    re.compile(rf"what (?:do i need|should i (?:put|have)|do i put|goes|should go|needs to go)(?: to (?:put|have))? in {_BAG}{_WHEN}"),
    re.compile(rf"what(?:'s| is| should be) (?:in|on) {_BAG}(?: list)?{_WHEN}"),
    re.compile(rf"(?:help me )?(?:to )?pack {_BAG}(?: for school)?{_WHEN}"),
    re.compile(rf"what do i need (?P<day>tomorrow)"),
)
_ASK_ONE = re.compile(rf"what do i (?:need|have to bring|need to bring|bring|take|need to take|pack|need to pack) (?:for|to) (?:my )?{_SUBJECT.format('sub')}(?: (?:lessons?|class))?")


def _subject(said: str) -> str:
    """As the timetable has it."""
    said = said.strip().lower()
    if re.fullmatch(r"p\.? ?e\.?|physical education|sports?|gym", said):
        return "PE"
    return school.subject_in(said) or (said.capitalize() if said != "cas" else "CAS")


def _same(a: str, b: str) -> bool:
    a, b = _subject(a) if a else "", _subject(b) if b else ""
    return a == b or a == "Arabic" and b.startswith("Arabic ") or b == "Arabic" and a.startswith("Arabic ")


def _and(items: list[str]) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


def _your(what: str) -> str:
    what = re.sub(r"\bpe\b", "PE", re.sub(r"\bid\b", "ID", re.sub(r"\busb\b", "USB", what)))
    return what if re.match(r"(?:your|two|three|four|five|\d)\b", what) else f"your {what}"


def whens(it: dict) -> str:
    """ "for Maths", "on Sundays"."""
    if it["subject"]:
        return f"for {it['subject']}"
    if it["weekday"] is not None:
        return f"on {DAYS[it['weekday']].capitalize()}s"
    if it["on"]:
        at = date.fromisoformat(it["on"])
        return f"for {at:%A} {at.day} {at:%B}"
    return "every day"


class SchoolBag:
    def __init__(self, toddle=None, file: Path | None = None, user: str = "sir", now=datetime.now, wait: float = WAIT):
        """toddle: a toddle.Toddle for the timetable, or None. file: where it is kept; None: not at all."""
        self.toddle, self.file, self.user, self.now, self.wait = toddle, file, user, now, wait
        self.away = None  # away(day): whether a trip starts then (trips.py)
        self.card: dict | None = None
        self._lock = threading.RLock()
        self.items: dict[str, dict] = {}  # {key: {"what", "subject", "weekday", "on"}}, with one of the last three, or none: every day
        try:
            kept = json.loads(file.read_text(encoding="utf-8")) if file else {}
            self.take_in(kept.get("items") or {}, save=False)
        except (OSError, ValueError, AttributeError):
            pass

    # ---------- what is kept ----------
    @staticmethod
    def _key(it: dict) -> str:
        when = it["subject"] or (DAYS[it["weekday"]] if it["weekday"] is not None else it["on"]) or "every day"
        return f"{when}|{it['what']}".lower()

    def shareable(self) -> dict[str, dict]:
        with self._lock:
            return {k: dict(v) for k, v in self.items.items()}

    def take_in(self, changes: dict, save: bool = True):
        """From the other computer, from the file, or to undo something. None: it is gone."""
        with self._lock:
            for key, v in changes.items():
                if v is None:
                    self.items.pop(key, None)
                    continue
                try:
                    it = {"what": str(v["what"])[:LONGEST], "subject": str(v.get("subject") or ""), "weekday": v.get("weekday"), "on": str(v.get("on") or "")}
                    if it["weekday"] is not None and it["weekday"] not in range(7):
                        continue
                    if it["on"]:
                        date.fromisoformat(it["on"])
                except (KeyError, TypeError, ValueError):
                    continue
                if v.get("restored") is True:
                    it["restored"] = True
                self.items[key] = it
            if save:
                self._save()

    def _save(self):
        today = self.now().date().isoformat()
        self.items = {k: v for k, v in self.items.items() if not v["on"] or v["on"] >= today}
        if self.file:
            try:
                self.file.parent.mkdir(parents=True, exist_ok=True)
                self.file.write_text(json.dumps({"items": self.items}, ensure_ascii=False), encoding="utf-8")
            except OSError as e:
                print(f"[school bag] not saved: {e}")

    # ---------- what is said ----------
    @unkept_lists("items")
    def handle(self, text: str) -> str | None:
        """What to say if `text` is about what to take to school, else None."""
        self.card = None
        t = normalize(re.sub(r"\bp\. ?e\b\.?", "pe", text.replace("’", "'"), flags=re.I))
        t = _TAIL.sub("", _LEAD.sub("", t))
        for rx in _DROP:
            m = rx.fullmatch(t)
            if m:
                return self._drop(m, sure="bag" in t or "pack" in t)
        for rx in _KEEP:
            m = rx.fullmatch(t)
            if m and (m.groupdict().get("sure") or _PACKED.search(m["what"])):
                return self._add(m)
        if _CLEAR.fullmatch(t):
            return self._clear()
        for rx in _ASK:
            m = rx.fullmatch(t)
            if m:
                if self.away and not re.search(r"school|bag|backpack|rucksack", t) and self.away(self._day(m["day"])):
                    return None  # what to pack for a trip that starts that day
                return self._tell(m["day"] or "")
        m = _ASK_ONE.fullmatch(t)
        if m:
            about = _subject(m["sub"])
            found = [v["what"] for v in self.shareable().values() if v["subject"] and _same(v["subject"], about)]
            return f"{_cap(_and([_your(w) for w in found]))}, {self.user}." if found else None  # else it may be about marks, or a trip to the library
        return None

    def _where(self, m: re.Match) -> dict:
        g = m.groupdict()
        weekly = g.get("every") or g.get("every2")
        on = self._day(g["once"]) if g.get("once") else None
        return {"subject": _subject(g["sub"]) if g.get("sub") else "", "weekday": DAYS.index(weekly) if weekly else None, "on": on.isoformat() if on else ""}

    def _add(self, m: re.Match) -> str | None:
        what = m["what"].strip()
        if not what or len(what) > LONGEST or _NOT_A_THING.search(what):
            return None
        where = self._where(m)
        if not (where["subject"] or where["weekday"] is not None or where["on"] or m.groupdict().get("every3")):  # "put my charger in my bag"
            where["on"] = self._next()[0].isoformat()
        for one in re.split(r" and (?:my |a |an |the |some )?", what):
            it = {"what": one, **where}
            with self._lock:
                if len(self.items) >= MOST and self._key(it) not in self.items:
                    return f"Your school bag list is full, {self.user}. Take something off it first."
                self.items[self._key(it)] = it
        self._save()
        return f"Noted, {self.user}: {_and([_your(x) for x in re.split(r' and (?:my |a |an |the |some )?', what)])} {self._said(it)}."

    def _said(self, it: dict) -> str:
        if it["on"]:
            return self._named(date.fromisoformat(it["on"]), "for ")
        return whens(it)

    def _drop(self, m: re.Match, sure: bool) -> str | None:
        what, where = m["what"].strip(), self._where(m)
        words = set(what.split())
        any_day = not (where["subject"] or where["weekday"] is not None or where["on"])
        with self._lock:
            found = {k: v for k, v in self.items.items() if words <= set(v["what"].lower().split()) and
                     (any_day or (v["weekday"] == where["weekday"] and v["on"] == where["on"] and _same(v["subject"], where["subject"])))}
            for k in found:
                del self.items[k]
            self._save()
        if not found:
            return f"I didn't have {_your(what)} down for your bag, {self.user}." if sure else None
        off = [_your(v["what"]) for v in found.values()]
        several = len(off) > 1 or off[0].endswith("s") and not off[0].endswith("ss")  # "your goggles"
        return f"{_cap(_and(off))} {'are' if several else 'is'} off your list, {self.user}. Say undo that to put {'them' if several else 'it'} back."

    def _clear(self) -> str:
        with self._lock:
            n = len(self.items)
            self.items = {}
            self._save()
        return f"Your school bag list is empty, {self.user}." + (" Say undo that to bring it all back." if n else "")

    # ---------- what is for a day ----------
    def _lessons(self, on: date) -> list[dict] | None:
        """That day's lessons, or None if the timetable can't be told just now."""
        t = self.toddle
        if t is None or not t.connected:
            return None
        got = t.lessons_lately(on)
        if got is not None:
            t.refresh_soon()
            return got
        out: list = []

        def work():
            try:
                out.append(t.lessons(on))
            except Exception as e:  # signed out, or no internet
                print(f"[school bag] {e.__class__.__name__}: {e}")
        look = threading.Thread(target=work, name="school-bag", daemon=True)
        look.start()
        look.join(self.wait)
        return out[0] if out else None

    def _next(self) -> tuple[date, list[dict] | None]:
        """The next day to pack for: today until the lessons begin, then the next one that has any."""
        now = self.now()
        for ahead in range(LOOK_AHEAD + 1):
            on = now.date() + timedelta(days=ahead)
            lessons = self._lessons(on)
            if lessons is None:
                break
            if lessons and (ahead or lessons[0]["start"] > now):
                return on, lessons
        on = now.date() + timedelta(days=0 if now.hour < 8 else 1)
        return on, self._lessons(on) if lessons is not None else None

    def _things(self, on: date, lessons: list[dict] | None) -> list[tuple[str, str]]:
        """(thing, what it is for) for one day. What comes every day or week is left out when there is no school."""
        out = []
        for v in self.shareable().values():
            if v["on"]:
                fits = v["on"] == on.isoformat()
            elif v["subject"]:
                fits = any(_same(v["subject"], x["subject"]) for x in lessons or ())
            else:
                fits = lessons != [] and (v["weekday"] is None or v["weekday"] == on.weekday())
            if fits:
                out.append((v["what"], v["subject"]))
        order = {_subject(x["subject"]): i for i, x in reversed(list(enumerate(lessons or ())))}
        return sorted(out, key=lambda x: order.get(x[1], 99))

    @unkept_lists("items")
    def to_pack(self, on: date, lessons: list[dict] | None) -> str:
        """For the briefings: "your calculator and your lab coat", or ""."""
        return _and(found) if (found := list(dict.fromkeys(_your(w) for w, _ in self._things(on, lessons)))) else ""

    def _named(self, on: date, before: str = "") -> str:
        days = (on - self.now().date()).days
        return f"{before}{'today' if days == 0 else 'tomorrow' if days == 1 else f'{on:%A}' if before else f'on {on:%A}'}"

    def _day(self, said: str) -> date:
        today = self.now().date()
        on = school.day_named(re.sub(r"^on ", "", said), today) or today
        return on + timedelta(days=7) if on == today and said != "today" else on  # "on Sunday", said on a Sunday, is the next one

    def _tell(self, day: str) -> str:
        if day:
            on = self._day(day)
            lessons = self._lessons(on)
        else:
            on, lessons = self._next()
        name = self._named(on)
        found = self._things(on, lessons)
        subjects = list(dict.fromkeys(x["subject"] for x in lessons or ()))
        unsure = " I can't see your timetable just now, so that leaves out what goes with a lesson." if lessons is None and any(v["subject"] for v in self.shareable().values()) else ""
        if not found:
            if lessons == []:
                return f"You have no lessons {name}, {self.user}, and nothing to bring."
            if not self.items:
                have = f"You have {_and(subjects)} {name}, {self.user}, but" if subjects else f"{self.user[:1].upper()}{self.user[1:]},"
                return f"{have} you haven't told me what goes in your bag yet. Say, for one, I need to bring my calculator for maths."
            return f"Nothing you've told me about, {self.user}, {name}.{unsure}"
        said = []
        for what in dict.fromkeys(w for w, _ in found):
            why = _and(list(dict.fromkeys(s for w, s in found if w == what and s)) or [""])
            said.append(f"{_your(what)}{f' for {why}' if why else ''}")
        self.card = {"title": f"In your bag {name}", "text": "\n".join(
            [f"- {_cap(_your(w).removeprefix('your '))}{f', for {s}' if s else ''}" for w, s in found] + ([f"\nLessons: {', '.join(subjects)}"] if subjects else []))}
        return f"{_cap(name)}, {self.user}: {_and(said)}.{unsure}"


def _cap(said: str) -> str:
    return said[:1].upper() + said[1:]


def make_school_bag(cfg, toddle=None, keep: bool = True) -> SchoolBag | None:
    """From `school_bag:` in config.yaml (on when it's missing)."""
    if not (cfg.raw.get("school_bag") or {}).get("enabled", True):
        return None
    return SchoolBag(toddle, cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_bag.json" if keep else None, cfg.raw.get("user_name", "sir"))
