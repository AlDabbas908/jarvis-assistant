"""What runs out, and when: "my passport runs out on 14 March 2031", "the dryer has a two year warranty from 3 June", "the trip form is due back
on Thursday", then "when does my passport run out?" and "what runs out this year?".

- Only what it is and the day are kept, never a number: one that is said along with it is left out of what is kept, logged and remembered.
- The date is told, or found in a file the user names. The file is read on this computer (run_out_file.py), no model sees it, and nothing of it but
  the date is kept. He says the date he found. Where a file has two that could be it, or 3/4 could be March or April, he asks.
- He speaks up in good time for what it is: eight months before for a passport, a month for a warranty, a week for a form. Each step is said once, by one of
  the user's computers, and "remind me two months before my passport runs out" changes it.
- Subscriptions, memberships and trials are orders.py's.

No model is asked. Kept in workspace/.jarvis_run_out.json, and the same on both computers where his memory is shared.
"""
from __future__ import annotations

import json
import re
import threading
import time
from calendar import monthrange
from datetime import date, datetime, timedelta
from datetime import time as clock_time
from pathlib import Path

from .request_words import after_preface
from . import corrections
from . import clock as timing
from .headsup import _clock
from .trackers import _and, _cap, _clean, _rx, _stems
from .trips import _COUNT, _DAY, _MO, _MONTHS, _count, _day

MOST = 200           # things kept
LONGEST = 60         # letters of a name
SPOKEN, ON_CARD = 3, 40
JUST_NOW = 180       # seconds "no, the 15th" is about the date just given
ASKED = 120          # and a date alone answers his question
OVER = 14            # days after it that he still says it has run out
GONE = 60            # and that it stays in "what has run out?"
SOON = 90            # days ahead that "soon" means

# ---------- what it can be ----------
# (which it is, by its name; how many days before he speaks up; what else is worth saying, the first time)
KINDS = {
    "passport": (r"passports?", (240, 90, 30, 7), "Many countries want six months left on it, and a new one takes a while."),
    "permit": (r"visas?|residen(?:ce|cy)(?: permit| card)?|iqamas?|(?:work|residence|parking|building) permits?|permits?", (90, 30, 7), ""),
    "card": (r"(?:id|identity|national id|student|library|bank|credit|debit|travel|health)(?: id)? cards?|national ids?|ids?|(?:driving |driver'?s? )?licen[cs]es?", (60, 14, 3), ""),
    "warranty": (r"warrant(?:y|ies)|guarantees?", (30, 7), "If anything is wrong with it, this is the time to say so."),
    "form": (r"forms?|slips?", (7, 2, 1, 0), ""),
    "papers": (r"insurances?|(?:insurance )?polic(?:y|ies)|contracts?|leases?|tenanc(?:y|ies)|registrations?|certificates?|certifications?|mot|road tax|domains?(?: names?)?", (60, 14, 3), ""),
    "voucher": (r"vouchers?|gift ?cards?|coupons?|store credit|air ?miles|(?:loyalty |reward )?points|tickets?", (30, 7, 1), ""),
    "medicine": (r"medicines?|medications?|prescriptions?|inhalers?|epi-?pens?|vaccin(?:e|es|ation|ations)|jabs?|contact lenses|sun ?cream|first aid kit|fire extinguisher|car seat", (30, 7, 1), ""),
}
_ELSE = ((14, 2), "")
_THING = "|".join(f"(?:{k[0]})" for k in KINDS.values())
_KNOWN = _rx(rf"(?:.*\b)?(?:{_THING})(?: (?:on|for|of) .+)?")
_FORM = _rx(rf"(?!.*\bapplication\b)(?:.*\b)?(?:{KINDS['form'][0]})(?: for .+)?")
_SUBSCRIPTION = re.compile(r"\b(?:subscriptions?|memberships?|trials?|parcels?|orders?|deliver(?:y|ies)|game ?pass|plan)\b", re.I)  # orders.py's
# What runs out in another sense, or is nobody's to keep a date of.
_NOT_ONE = re.compile(r"\b(?:it|that|this|these|those|they|he|she|we|you|i|time|timers?|alarms?|reminders?|battery|patience|money|storage|space|disk|fuel|petrol|quota|usage|limit|session|token|sale|offer|deal|ias?|essays?|homework|assignments?|projects?|exams?|tests?|"
                      r"meetings?|lessons?|class|school|term|holidays?|trips?|match|game|film|movie|show|season|war|world|what|who|when|which|everything|something|anything|nothing)$", re.I)
_NO_DATE = r"(?!\d{4}-\d\d?-\d\d?\b|\d\d?-\d\d?-\d{2,4}\b)"
_NUMBER = re.compile(r"(?:[,;(] ?(?:(?:and|with|its|the|my) )*(?:(?:passport|document|card|policy|licen[cs]e|permit|visa|id|serial|account|reference) )?| (?:(?:and|with|its) )*)(?:numbers?\b|no\b\.?|#)(?:'s| is| are)?:? ?"
                     rf"{_NO_DATE}(?=(?:[A-Z]*[ -]?\d){{5}})[A-Z]{{0,3}}[ -]?\d[\dA-Z]*(?:[ -]\d[\dA-Z]*)*(?:\)?,? (?:and|which)(?: (?:it|that))?(?= )|[,)])?", re.I)
_LOOSE = re.compile(rf"\b{_NO_DATE}(?=[A-Z0-9-]*\d{{4}})[A-Z0-9][A-Z0-9-]{{5,}}\b", re.I)

# ---------- when ----------
_YEAR = r"(?:19|20)\d\d"
_LONG = rf"(?:{_COUNT}|(?:a |one )?half a|eighteen|twenty[- ]four|thirty[- ]six)"
_WHEN = (rf"(?:(?:the )?end of (?:(?:{_MO})(?: {_YEAR})?|(?:this|next) (?:month|year)|{_YEAR})|in {_LONG} (?:months?|years?)|(?:{_DAY})(?:,? {_YEAR})?|{_YEAR}-\d\d?-\d\d?|\d\d?[/.-]\d\d?[/.-](?:{_YEAR}|\d\d)|"
         rf"(?:0?[1-9]|1[0-2])/(?:{_YEAR}|\d\d)|(?:next )?(?:{_MO})(?:,? {_YEAR})?|(?:this|next) (?:month|year)|{_YEAR})")
_DATE = rf"(?P<day>{_WHEN})"
_WORDS = {"eighteen": 18, "twenty four": 24, "thirty six": 36}


class Unsure(Exception):
    """It could be either of these days."""


def _many(said: str) -> int:
    said = said.lower().replace("-", " ")
    return _WORDS[said] if said in _WORDS else _count(said)


def later(d: date, months: int) -> date:
    y, m = divmod(d.year * 12 + d.month - 1 + months, 12)
    return date(y, m + 1, min(d.day, monthrange(y, m + 1)[1]))


def _whole(y: int, m: int) -> tuple[date, bool]:
    return date(y, m, monthrange(y, m)[1]), True


def the_day(said: str, today: date) -> tuple[date, bool] | None:
    """(the last day it is good, whether only the month is known). Raises Unsure for 3/4/2031, which is two days, with both."""
    s = re.sub(r"\s+", " ", said.lower().replace(",", " ")).strip()
    try:
        if m := re.fullmatch(rf"({_YEAR})-(\d\d?)-(\d\d?)", s):
            return date(*map(int, m.groups())), False
        if m := re.fullmatch(rf"(\d\d?)[/.-](\d\d?)[/.-]({_YEAR}|\d\d)", s):
            a, b, y = int(m[1]), int(m[2]), int(m[3]) + (2000 if len(m[3]) == 2 else 0)
            if a <= 12 and b <= 12 and a != b:
                raise Unsure(date(y, b, a), date(y, a, b))
            return (date(y, b, a) if b <= 12 else date(y, a, b)), False
        if m := re.fullmatch(rf"(\d\d?)/({_YEAR}|\d\d)", s):
            return _whole(int(m[2]) + (2000 if len(m[2]) == 2 else 0), int(m[1]))
        if m := re.fullmatch(rf"in ({_LONG}) (month|year)s?", s):
            half = "half a" in m[1]
            return later(today, 6 if half else _many(m[1]) * (12 if m[2] == "year" else 1)), False
        s = re.sub(r"^(?:the )?end of ", "", s)
        if m := re.fullmatch(r"(this|next) (month|year)", s):
            if m[2] == "year":
                return _whole(today.year + (m[1] == "next"), 12)
            at = later(today.replace(day=1), m[1] == "next")
            return _whole(at.year, at.month)
        if re.fullmatch(_YEAR, s):
            return _whole(int(s), 12)
        if m := re.fullmatch(rf"(?:next )?({_MO})(?: ({_YEAR}))?", s):
            month = _MONTHS.index(m[1]) + 1
            return _whole(int(m[2]) if m[2] else today.year + (month < today.month), month)
        m = re.fullmatch(rf"(.+?) ({_YEAR})", s)
        at = _day(m[1] if m else s, date(int(m[2]), 1, 1) if m else today)
        return (at, False) if at and (not m or at.year == int(m[2])) else None
    except ValueError:  # 31 June
        return None


# ---------- what is said ----------
_WHO = r"(?:my |our |the |a |an )?"
_X = rf"(?P<x>{_WHO}(?:[^\W_][\w'&.-]*)(?: [\w'&.-]+){{0,5}}?)"
_ENDS = r"(?:expires?|runs? out|ends?|is up|lapses?|finishes)"
_IS = r"(?:'s| is| are)"
_TILL = r"(?:until|till|up to|through|to)"
_SET = (
    _rx(rf"{_X}(?: (?:only|now|actually|already))? (?:(?P<sure>expire[sd]?|(?:is|are) (?:expiring|due to expire|going to expire)|lapse[sd]?)|runs? out|ran out|ends?|ended|(?:is|are) (?:running out|ending|up)|finish(?:es)?)(?: at)?(?: on| in| by)? {_DATE}"),
    _rx(rf"{_X}{_IS}(?: only| still)? (?P<sure>valid|in date|good|covered|under (?:warranty|guarantee))(?: for travel)? {_TILL} {_DATE}"),
    _rx(rf"{_X} (?:lasts?|goes|runs) {_TILL} {_DATE}"),
    _rx(rf"(?:the )?(?P<sure>(?:expiry|expiration|run-?out|end|due) date) (?:of|on|for) {_X} is {_DATE}"), _rx(rf"{_X}(?:'s)? (?P<sure>expiry|expiration|run-?out)(?: date)? is {_DATE}"),
)
_DUE = (
    _rx(rf"{_X}{_IS} (?:due|needed|wanted)(?: back| in)?(?: at school)?(?: on| by| for)? {_DATE}"),
    _rx(rf"{_X} (?:has|have|needs?|must)(?: got)?(?: to)? (?:be |go )(?:back|in|returned|handed (?:in|back)|given (?:in|back)|signed(?: and returned)?|filled in|sent (?:in|back))(?: at school| to school)?(?: on| by| for| before)? {_DATE}"),
    _rx(rf"i(?:'ve| have)?(?: got)?(?: need| must)? ?(?:to )?(?:hand in|hand back|return|give back|sign|fill in|bring back) {_X}(?: to school)? (?:by|on|for|before) {_DATE}"),
)
_SPAN = rf"(?P<n>{_LONG}|a|an)[- ](?P<unit>months?|years?)"
_FROM = rf"(?:,? (?:(?:and )?i (?:bought|got) it|(?:starting |counting |running )?(?:from|since)|bought|it started)(?: on| in)? (?P<from>{_WHEN}))"
_COVER = (
    _rx(rf"{_X} (?:has|have|came with|comes with|is under)(?: got)? (?:a )?{_SPAN}(?:'s|'|s')? (?:warranty|guarantee){_FROM}?"),
    _rx(rf"(?:the )?(?:warranty|guarantee) (?:on|for|of) {_X} (?:is|lasts|runs)(?: for)? {_SPAN}{_FROM}?"), _rx(rf"{_X}(?:'s)? (?:warranty|guarantee) (?:is|lasts|runs)(?: for)? {_SPAN}{_FROM}?"),
    _rx(rf"i (?:bought|got) {_X}(?: on| in)? (?P<from>{_WHEN}),?(?: and)? (?:it (?:has|came with|comes with)|with) (?:a )?{_SPAN}(?:'s|'|s')? (?:warranty|guarantee)"),
)
_BEFORE = rf"(?:(?P<n>{_LONG}|a|an) (?P<unit>days?|weeks?|months?|years?) )"
_REMIND = _rx(rf"(?:(?:remind|warn|tell|alert|nudge) me|let me know|give me a heads.?up|i want to know)(?: about it)? (?:{_BEFORE}|in (?:good )?time )?(?:before|when) {_X} (?:{_ENDS}|(?:is|are) (?:about to (?:expire|run out)|due(?: back)?|running out|expiring))(?P<rest>.*)")
_OFF = _rx(rf"(?:stop|quit|don't|no need to) (?:remind(?:ing)?|warn(?:ing)?|tell(?:ing)?|nag(?:ging)?) me (?:about|that|when) {_X}(?: (?:expir\w+|runs? out|running out|run-?out))?(?: any ?more| again)?")
_ASK_WHEN = (
    _rx(rf"when (?:do|does|did|will|is|are) {_X} (?:expire|expiring|run out|running out|end|due(?: back)?|up|lapse)"), _rx(rf"(?:what(?:'s| is)|when(?:'s| is)) (?:the )?(?:expiry|expiration|run-?out|end|due)(?: date)? (?:of|on|for) {_X}"),
    _rx(rf"(?:what(?:'s| is)|when(?:'s| is)) {_X}(?:'s)? (?:expiry|expiration|run-?out)(?: date)?"), _rx(rf"how long (?:is|are) {_X}(?: still)? (?:valid|good|covered|under warranty)(?: for)?"),
    _rx(rf"how (?:long|much time) (?:do i have |have i got |is |is there )?(?:left )?(?:on|until|till|before) {_X}(?: {_ENDS})?"), _rx(rf"until when is {_X} (?:valid|good|covered)"),
)
_ASK_GOOD = (
    _rx(rf"(?:is|are) {_X} (?:still )?(?:valid|in date|good|out of date|expired|covered|under (?:warranty|guarantee))(?: still| now| yet)?"), _rx(rf"(?:has|have|did) {_X} (?:expired?|run out|ended?|lapsed?)(?: yet| already)?"),
    _rx(rf"(?:will|is|are) {_X} (?:still )?(?:be )?(?:still )?(?:valid|in date|good|covered|under (?:warranty|guarantee))(?: still)?(?: for travel)? (?:on|in|by|until|till) {_DATE}"),
)
_WITHIN = r"(?P<within>soon|next|today|tomorrow|this week|next week|this month|next month|this year|next year|in the next (?:few )?(?:weeks?|months?|year))"
_LIST = (
    _rx(rf"(?:what(?:'s| is)|which (?:of my )?(?:things|documents|papers|cards) (?:are|is)) (?:of mine )?(?:expiring|about to expire|going to expire|(?P<vague>running out|about to run out|going to run out))(?: {_WITHIN})?"),
    _rx(rf"what(?: of mine)? (?:expires|(?P<vague>runs out|ends)) {_WITHIN}"), _rx(rf"(?:is|are|do|does|will|have i got|do i have)(?: there)? (?:anything|any of my (?:things|documents|papers|cards))(?: of mine| i have)?(?: that)?(?:'s| is)? (?:expir(?:e|es|ing)|about to expire|(?P<vague>run(?:s|ning)? out))(?: {_WITHIN})?"),
    _rx(r"(?:show me|show|list|read me|what are|bring up)(?: all)? (?:of )?(?:my|the|your) (?:expiry|expiration|run-?out) (?:dates|list)"), _rx(r"what (?:are you|do you) (?:keep|keeping|have|know)(?: the)? (?:expiry|expiration|run-?out) dates(?: of| for)?"),
    _rx(r"what(?:'s| has) (?:expired|(?P<vague>run out))(?P<gone>)(?: already)?"),
)
_WARRANTIES = _rx(r"(?:what|which) (?:warranties|guarantees) (?:do i have|have i got|are (?:still )?(?:running|valid|left|on))|(?:show me|list|what are)(?: all)? my (?:warranties|guarantees)|what(?:'s| is) still under (?:warranty|guarantee)")
_NEW_ONE = _rx(rf"i(?:'ve| have)?(?: just| already| finally)? (?:renewed|replaced|extended|got a new) {_X}(?:,? (?:(?:and )?(?:it|the new one) (?:runs out|expires|ends|is (?:valid|good) (?:until|till))|(?:it's|it is) (?:valid|good) (?:until|till)|until|till|to)(?: on| in)? {_DATE})?")
_HANDED = (_rx(rf"i(?:'ve| have)?(?: just| already| finally)? (?:handed in|handed back|returned|given back|gave back|given in|sent (?:in|back|off)|signed(?: and (?:returned|handed in))?|filled in|done|brought back) {_X}(?: (?:in|back))?"),
           _rx(rf"{_X}(?:'s| is| has been)(?: all| now)? (?:handed in|returned|sent (?:in|off)|in|done|back at school)"))
_DROP = (_rx(rf"(?:forget|remove|delete|drop|scrap)(?: about)? {_X}(?:'s)? (?:(?:expiry|expiration|run-?out|end|due) )?date"), _rx(rf"(?:forget|remove|delete|drop|scrap)(?: about)? (?:the )?(?:(?:expiry|expiration|run-?out|end|due) )?date (?:of|on|for) {_X}"),
         _rx(rf"(?:take|remove|delete|drop) {_X} (?:off|from) (?:my|the|your) (?:expiry|expiration|run-?out)(?: dates?)?(?: list)?"))
_FIX = _rx(rf"(?:(?:no|nope|sorry|wait|actually)[, ]+)+(?:(?:it's|it is|i meant|i mean|make (?:it|that)|that's|it (?:runs out|expires|ends))(?: on| in)? )?{_DATE}|(?:make (?:it|that)|i meant) {_DATE.replace('?P<day>', '?P<day2>')}")
_JUST_DATE = _rx(rf"(?:(?:it|that)(?:'s| is| (?:runs out|expires|ends|says)(?: on| in)?) |on |in |until |by )*{_DATE}")
_WHICH = _rx(r"(?:the )?(?P<n>first|second|third|former|latter|earlier|later|last)(?: one| date)?")
# "Find when my passport runs out in passport scan.pdf"
_DATES = r"(?:(?:expiry|expiration|run-?out|end|due) )?date"
_FILE = (
    _rx(r"(?:find|get|read|take|add|keep|look up|check|save)(?: me)? (?:the |any )?(?:expiry|expiration|run-?out) dates? (?:in|from|on|out of) (?P<file>.+)"),
    _rx(rf"(?:find|get|read|take|look up|check|see|tell me|work out)(?: out)? (?:when {_X} (?:{_ENDS}|(?:is|are) (?:due|valid until))|(?:the )?{_DATES} (?:of|on|for) {_X.replace('?P<x>', '?P<x2>')}|{_X.replace('?P<x>', '?P<x3>')}(?:'s)? (?:expiry|expiration|run-?out)(?: date)?) (?:in|from|on|out of|using) (?P<file>.+)"),
    _rx(rf"when (?:do|does|will) {_X} (?:expire|run out|end) (?:in|according to|by) (?P<file>.+)"),
)
_LOOK_IN = _rx(r"(?:(?:it's|it is|the date is|the date's|that's|you'll find it|look|check|see|have a look|read it)(?: up)? )(?:in|from|on|at|out of|inside) (?P<file>.+)")


def _tidy(said: str) -> str:
    """How something is called here, with no number in it."""
    said = _LOOSE.sub(" ", said)
    said = re.sub(r"\bid(?= cards?\b|$)", "ID", re.sub(r"\b\d{5,}\b", " ", said))
    return re.sub(r"\s+", " ", said).strip(" .,:;'\"-|").replace("|", " ")[:LONGEST].strip()


def without_numbers(text: str) -> str:
    """What was said, less the number of a document in it."""
    out = _NUMBER.sub(" ", text)
    return re.sub(r"\s+", " ", _LOOSE.sub("", out)).replace(" ,", ",").strip()


def tells(text: str) -> bool:
    """Whether it says on which day a passport, a warranty or the like runs out."""
    t = _clean(without_numbers(text))
    return any((m := rx.fullmatch(t)) and _KNOWN.fullmatch(m["x"]) and not _SUBSCRIPTION.search(m["x"]) for rx in (*_SET, *_DUE))


def kind_of(name: str) -> str:
    return next((k for k, (rx, _, _) in KINDS.items() if re.search(rf"\b(?:{rx})$", name, re.I)), "")


def steps(kind: str) -> tuple:
    return KINDS[kind][1] if kind in KINDS else _ELSE[0]


def named(said: str, cover: bool = False) -> tuple[str, bool]:
    """(what it is called, whether it is "my" one). cover: it is what a warranty is on."""
    said = _tidy(said)
    m = re.match(r"(my|our|the|a|an)\s+(?=\S)", said, re.I)
    name = re.sub(r"^(?:new|old|current) ", "", said[m.end():] if m else said, flags=re.I)
    if w := re.fullmatch(r"(warranty|guarantee) (?:on|for|of) (?:my |our |the )?(.+)", name, re.I):
        name = f"{w[2]} {w[1]}"
    elif cover and not re.search(r"\b(?:warranty|guarantee)$", name, re.I):
        name = f"{re.sub(r'^(?:my|our|the) ', '', name, flags=re.I)} warranty"
    if kind_of(name) == "warranty":
        name = re.sub(r"'s (?=(?:warranty|guarantee)$)", " ", name, flags=re.I)
    elif w := re.fullmatch(r"(.+?) (?:of|for) (?:my |our |the )?(.+)", name, re.I):
        name = f"{w[2]} {w[1]}" if kind_of(w[1]) == "form" else name
    return name[:LONGEST], bool(m) or not re.match(r"\S+'s\b", name)


def _left(days: int) -> str:
    if days < 14:
        return "today" if not days else "tomorrow" if days == 1 else f"in {days} days"
    if days < 60:
        return f"in {round(days / 7)} weeks"
    return f"in {round(days / 30.44)} months" if days < 700 else f"in {days // 365} years" if days % 365 < 120 else f"in about {round(days / 365.25, 1):g} years"


def _long(days: int) -> str:
    """A step, as he says it."""
    return "on the day" if not days else "the day before" if days == 1 else f"{days} days before" if days < 7 or days % 7 and days < 28 else "a week before" if days == 7 else f"{days // 7} weeks before" if days < 28 else \
        "a month before" if days < 45 else f"{round(days / 30.44)} months before" if days < 360 else "a year before" if days < 400 else f"{round(days / 365)} years before"


def describe(was: dict | None, now: dict | None) -> tuple[str, str]:
    """What was done, and what to say once it is taken back."""
    called = _called(now or was)
    if not was:
        return f"noted when {called} runs out", f"I've forgotten when {called} runs out."
    if not now:
        return f"forgot when {called} runs out", f"I know when {called} runs out again."
    return f"changed what I keep about {called}", f"That is as it was for {called}."


def _called(it: dict) -> str:
    return f"your {it['name']}" if it["mine"] else it["name"]


class RunOut:
    def __init__(self, file: Path | None = None, user: str = "sir", *, night=("23:00", "07:00"), now=timing.now, clock=time.time):
        """file: where they are kept; None: not at all."""
        self.file, self.user, self.now, self.clock = file, user, now, clock
        self.night = tuple(_clock(t) for t in night)
        self.card: dict | None = None
        self.read = None                      # read(what the user called the file) -> (dates found in it, its name) or what to say. None: no files here. Set by Brain
        self.last_said = lambda: None         # the last thing he said, None: not known. "No, the 15th" and a date alone are for here only while it was said here
        self.elsewhere = lambda name: False   # whether the user's notes know about it, so that a model answers from there
        self.say = None                       # say(text), which speaks; set by main
        self.quiet = lambda: False            # true while he should keep it to himself
        self.turn = lambda key, due: "now"    # else it may be for the user's other computer to say (shared.py)
        self.mark = lambda keys: None         # tells that one what has been said here
        self._lock, self._stop = threading.RLock(), threading.Event()
        self._recent = ("", 0.0)              # the one last talked about, and when
        self.spoken = lambda said: said       # how something he said stands in last_said
        self._mine = ""                       # what was said last from here
        self._question: dict = {}             # {"said", "at", "name", "mine", "lead", "days"}: what he has just asked
        self.kept: dict[str, dict] = {}       # name in small letters -> {"name", "mine", "on", "month", "lead", "quiet"}
        self.said: dict[str, str] = {}        # what has been mentioned -> when
        try:
            d = json.loads(file.read_text(encoding="utf-8")) if file else {}
            self.said = {str(k): str(v) for k, v in (d.get("said") or {}).items()}
            self.take_in(d.get("kept") or {}, save=False)
        except FileNotFoundError:
            pass
        except (OSError, ValueError, AttributeError) as e:
            print(f"(run-out dates: {file.name} couldn't be read: {e.__class__.__name__})")
            try:  # the user's own, so it is put aside, not written over
                from .other_computer import _free

                file.replace(_free(file.parent, file.with_suffix(".unreadable").name))
            except OSError:
                pass

    # ---------- what is kept ----------
    def shareable(self) -> dict[str, dict]:
        with self._lock:
            return json.loads(json.dumps(self.kept))

    def take_in(self, changes: dict, save: bool = True):
        """From the other computer, from the file, or to undo something. None: it is gone."""
        with self._lock:
            for key, v in changes.items():
                if v is None:
                    self.kept.pop(key, None)
                    continue
                try:
                    name, lead = _tidy(str(v["name"])), v.get("lead")
                    if name and (key in self.kept or len(self.kept) < MOST):
                        self.kept[name.lower()] = {"name": name, "mine": bool(v.get("mine", True)), "on": date.fromisoformat(str(v["on"])).isoformat(), "month": bool(v.get("month")),
                                                   "lead": min(max(int(lead), 0), 3660) if lead is not None else None, "quiet": bool(v.get("quiet"))}
                except (KeyError, TypeError, ValueError, AttributeError):
                    continue
            if save:
                self._save()

    def _save(self):
        old = (self.now() - timedelta(days=400)).isoformat()
        self.said = {k: at for k, at in self.said.items() if at > old}
        if self.file:
            try:
                self.file.parent.mkdir(parents=True, exist_ok=True)
                new = self.file.with_name(self.file.name + ".new")
                new.write_text(json.dumps({"kept": self.kept, "said": self.said}, ensure_ascii=False, indent=1), encoding="utf-8")
                new.replace(self.file)
            except OSError as e:
                print(f"[run-out dates] not saved: {e.__class__.__name__}")

    # ---------- which one ----------
    def _find(self, said: str, cover: bool = False, whole: bool = False) -> str:
        """The key of the one that is meant, or "". whole: by its whole name, so that "my insurance" doesn't take the place of "car insurance"."""
        name, _ = named(said, cover)
        if name.lower() in self.kept:
            return name.lower()
        words = set(_stems(name))
        if not words:
            return ""
        there = [k for k in self.kept if "'s " in name or not re.search(r"'s (?!consent|permission)", k)]  # "my passport" is never Mum's
        found = [k for k in there if words == set(_stems(k))] or ([] if whole else [k for k in there if words <= set(_stems(k))])
        return found[0] if len(found) == 1 else ""

    def _just(self) -> str:
        key, at = self._recent
        return key if key in self.kept and self.clock() - at < JUST_NOW and self._still(self._mine) else ""

    def _still(self, said: str) -> bool:
        """Whether nothing has been said since."""
        last = self.last_said()
        return last is None or last == self.spoken(said)

    def _open(self) -> dict:
        """The question that is still open: nothing has been said since."""
        q = self._question
        return q if q and self.clock() - q["at"] < ASKED and self._still(q["said"]) else {}

    def _asks(self, said: str, **about) -> str:
        self._question = {"said": said, "at": self.clock(), **about}
        return said

    # ---------- what is said ----------
    def handle(self, text: str) -> str | None:
        """What to say if `text` is about something that runs out, else None."""
        self.card = None
        t = _clean(without_numbers(text) if re.search(r"\d", text) else text)
        if not t or len(t.split()) > 40:
            return None
        with self._lock:
            open_, self._question = self._open(), {}
            said = (self._answered(t, open_) if open_ else None) or self._fixed(t) or self._understood(after_preface(t))
            if said is None:
                self._question = open_
            else:
                self._mine = said
            return said

    def _answered(self, t: str, q: dict) -> str | None:
        if q.get("days"):
            days = [date.fromisoformat(d) for d in q["days"]]
            if m := _WHICH.fullmatch(t):
                i = {"first": 0, "former": 0, "second": 1, "third": 2}.get(m["n"].lower())
                by_age = {"earlier": min(days), "later": max(days)}
                day = by_age.get(m["n"].lower()) or (days[i] if i is not None and i < len(days) else days[-1] if i is None else None)
                return self._put(q["name"], q["mine"], day, False, q.get("lead")) if day else None
            m = _JUST_DATE.fullmatch(t)
            near = [d for d in days if m and re.search(rf"\b{d.day}\b", m["day"]) and d.strftime("%B").lower() in m["day"].lower()]
            if len(near) == 1:
                return self._put(q["name"], q["mine"], near[0], False, q.get("lead"))
        if m := _JUST_DATE.fullmatch(t):
            return self._date(q["name"], q["mine"], m["day"], q.get("lead"))
        if self.read and (m := _LOOK_IN.fullmatch(t) or re.fullmatch(r"(?P<file>.+\.(?:pdf|docx|jpe?g|png|heic|webp|txt)|(?:this|that|the) (?:file|one|photo|picture|scan|document))", t, re.I)):
            return self._from_file(m["file"], q["name"], q["mine"], q.get("lead"))
        return None

    def _fixed(self, t: str) -> str | None:
        """ "No, it's the 15th"."""
        key = self._just()
        if not key or not (m := _FIX.fullmatch(t)):
            return None
        it, said = self.kept[key], m["day"] or m["day2"]
        at = re.fullmatch(r"(?:the )?(\d\d?)(?:st|nd|rd|th)?", said, re.I) or re.fullmatch(r"the (\d\d?)(?:st|nd|rd|th)", said, re.I)
        if at:  # of that same month
            try:
                return self._put(it["name"], it["mine"], date.fromisoformat(it["on"]).replace(day=int(at[1])), False, it["lead"])
            except ValueError:
                return None
        year = "" if re.search(rf"{_YEAR}|\bin\b|[/.-]\d\d$", said) else f" {it['on'][:4]}"  # "no, 14 May" is of the same year
        return self._date(it["name"], it["mine"], said + (year if re.search(_MO, said, re.I) else ""), it["lead"])

    def _understood(self, t: str) -> str | None:
        first = lambda rxs: next((m for rx in rxs if (m := rx.fullmatch(t))), None)
        ours = lambda x: not _SUBSCRIPTION.search(x)
        if self.read and (m := first(_FILE)):
            g = m.groupdict()
            what = g.get("x") or g.get("x2") or g.get("x3") or ""
            if not what or ours(what) and self._one(what, True):
                return self._from_file(g["file"], *(named(what) if what else ("", True)))
        if m := _REMIND.fullmatch(t):
            if ours(m["x"]) and (self._find(m["x"]) or _KNOWN.fullmatch(m["x"])):
                return self._remind(m)
            return None
        if (m := _OFF.fullmatch(t)) and (key := self._find(m["x"])):
            it = self.kept[key]
            self.kept[key] = {**it, "quiet": True}
            self._about(key)
            return f"I won't bring {_called(it)} up any more, {self.user}. I still know when it runs out, if you ask."
        if m := first(_COVER):
            return self._covered(m) if ours(m["x"]) and not _NOT_ONE.search(m["x"]) else None
        if (m := _NEW_ONE.fullmatch(t)) and ours(m["x"]) and ((key := self._find(m["x"])) or m["day"] and _KNOWN.fullmatch(m["x"])):
            name, mine = (self.kept[key]["name"], self.kept[key]["mine"]) if key else named(m["x"])
            lead = self.kept[key]["lead"] if key else None
            if m["day"]:
                return self._date(name, mine, m["day"], lead)
            self.kept.pop(key)
            self._save()
            return self._asks(f"Good, {self.user}. When does the new one run out? Say the date" + (", or name a file it's in." if self.read else "."), name=name, mine=mine, lead=lead)
        if m := first(_DUE):
            return self._date(*named(m["x"]), m["day"]) if _FORM.fullmatch(m["x"]) and not re.match(r"(?:what|which|when|who|how|if)\b", m["x"], re.I) else None
        for rx in _SET:
            m = rx.fullmatch(t)
            if m and ours(m["x"]) and self._one(m["x"], bool(m.groupdict().get("sure"))):
                cover = bool(re.search(r"under|covered", m.groupdict().get("sure") or "", re.I))
                return self._date(*named(m["x"], cover), m["day"], past=bool(re.search(r"\b(?:expired|ran out|ended|lapsed)\b", t[len(m["x"]):], re.I)))
        for rx in _DROP:
            if (m := rx.fullmatch(t)) and (key := self._find(m["x"])):
                it = self.kept.pop(key)
                self._save()
                return f"I've forgotten when {_called(it)} runs out, {self.user}."
        if (m := first(_HANDED)) and (key := self._find(m["x"])) and kind_of(self.kept[key]["name"]) == "form":
            it = self.kept.pop(key)
            self._save()
            return f"Good, {self.user}. {_cap(_called(it))} is off my list."
        if _WARRANTIES.fullmatch(t):
            return self._list([k for k in self._sorted() if kind_of(k) == "warranty" and self._days(k) >= 0], "Your warranties", "You haven't told me of any warranty that's still running")
        for rx in _LIST:
            if m := rx.fullmatch(t):
                g = m.groupdict()
                return None if g.get("vague") and not self.kept else self._when_list(g.get("within") or "", "gone" in g)
        for rx in _ASK_GOOD:
            if (m := rx.fullmatch(t)) and not re.match(r"an? ", m["x"], re.I):
                return self._good(m, bool(re.search(r"\bunder (?:warranty|guarantee)\b|\bcovered\b", t, re.I)))
        if (m := first(_ASK_WHEN)) and not re.match(r"an? ", m["x"], re.I):  # "how long is a passport valid?" is about any
            return self._when(m["x"], "under warranty" in t.lower())
        return None

    @staticmethod
    def _one(x: str, sure: bool) -> bool:
        """Whether it is something that runs out on a day. sure: the words leave no doubt ("expires"), so it needn't be of a kind he knows."""
        return x.lower() not in ("the", "my", "our", "a", "an") and not re.match(r"(?:what|which|when|who|how|if|that|because|and|but|so)\b", x, re.I) and bool(_KNOWN.fullmatch(x) or sure and not _NOT_ONE.search(x))

    # ---------- changing them ----------
    def _about(self, key: str):
        self._recent = (key, self.clock())
        self._save()

    def _spoken_date(self, said: str, today: date):
        if said.lower() == "tomorrow":
            return timing.tomorrow(self.now()), False
        return the_day(said, today)

    def _date(self, name: str, mine: bool, said: str, lead: int | None = None, past: bool = False) -> str | None:
        """Keep the date as it was said, or ask which it is."""
        today = self.now().date()
        try:
            got = self._spoken_date(said, today)
        except Unsure as e:
            return self._which(name, mine, list(e.args), lead)
        if not got:
            return None
        on, month = got
        if past and on > today and not re.search(_YEAR, said):  # "it expired on 3 March"
            on = later(on, -12)
        return self._put(name, mine, on, month, lead)

    def _which(self, name: str, mine: bool, days: list[date], lead: int | None = None, found: str = "") -> str:
        days = sorted(set(days))[:3]
        return self._asks(f"{found}Is that {' or '.join(self._on(d) for d in days)}, {self.user}?", name=name, mine=mine, lead=lead, days=[d.isoformat() for d in days])

    def _put(self, name: str, mine: bool, on: date, month: bool, lead: int | None = None, found: str = "") -> str:
        name = _tidy(name)
        key = self._find(name, whole=True) or name.lower()
        if not name:
            return f"What is it that runs out {self._on(on, month)}, {self.user}? Say it with the date."
        if key not in self.kept and len(self.kept) >= MOST:
            return f"I'm keeping {MOST} dates already, {self.user}. Tell me to forget one first."
        old = self.kept.get(key) or {}
        it = self.kept[key] = {"name": old.get("name") or name, "mine": mine, "on": on.isoformat(), "month": month, "lead": lead if lead is not None else old.get("lead"), "quiet": False}
        days = self._days(key)
        if step := self._step(key):  # they have just heard it
            self.said[self._key(key, step[0])] = self.now().isoformat()
        self._about(key)
        form = kind_of(key) == "form"
        does = ("was due" if form else "ran out") if days < 0 else "is due" if form else "runs out"
        ahead = [s for s in self._steps(key) if s < self._to_go(key)]
        then = f"I'll remind you {_long(ahead[0])}." if ahead else "" if days < 0 else f"That's {_left(days)}." if days > 1 else ""
        if days >= 0 and not ahead and kind_of(key) == "passport":
            then += " Many countries want six months left on it."
        return f"{found}{_cap(_called(it))} {does} {self._on(on, month)}, {self.user}. {then}".strip()

    def _covered(self, m: re.Match) -> str | None:
        today, name = self.now().date(), named(m["x"], cover=True)
        months = 6 if "half" in m["n"].lower() else _many(m["n"]) * (12 if m["unit"].lower().startswith("year") else 1)
        start = today
        if m["from"]:
            try:
                got = self._spoken_date(m["from"], today)
            except Unsure as e:
                return self._which(*name, [later(d, months) for d in e.args])
            if not got:
                return None
            start = got[0].replace(day=1) if got[1] else got[0]
            if start > today and not re.search(_YEAR, m["from"]):  # it was bought, so the last 3 June
                start = later(start, -12)
            end = later(start, months)
            if got[1]:
                end, _ = _whole(end.year, end.month)
            return self._put(*name, end, got[1])
        said = self._put(*name, later(start, months), False)
        return f"{said} I counted from today: say the day if you bought it before."

    def _remind(self, m: re.Match) -> str | None:
        lead = None
        if m["n"]:
            unit = m["unit"].lower().rstrip("s")
            lead = round(_many(m["n"]) * {"day": 1, "week": 7, "month": 30.44, "year": 365.25}[unit]) if "half" not in m["n"].lower() else 182
        rest = m["rest"].strip(" ,.")
        name, mine = named(m["x"])
        if rest:
            if d := re.fullmatch(rf"(?:(?:which is|that's|it's|on|in|at|by) )*{_DATE}", rest, re.I):
                return self._date(name, mine, d["day"], lead)
            if self.read and (f := re.fullmatch(r"(?:(?:and )?(?:the date is|the date's|it's|look|see|which is|as it says) )?in (?P<file>.+)", rest, re.I)):
                return self._from_file(f["file"], name, mine, lead)
            return None
        key = self._find(m["x"])
        if not key:
            return self._asks(f"When does {_called({'name': name, 'mine': mine})} run out, {self.user}? Say the date" + (", or name a file it's in." if self.read else "."), name=name, mine=mine, lead=lead)
        it = self.kept[key] = {**self.kept[key], "quiet": False, **({"lead": lead} if lead is not None else {})}
        self._about(key)
        days, ahead = self._days(key), [s for s in self._steps(key) if s < self._to_go(key)]
        when = f"{'ran' if days < 0 else 'runs'} out {self._on(date.fromisoformat(it['on']), it['month'])}"
        return f"{_cap(_called(it))} {when}, {self.user}. " + (f"I'll remind you {_long(ahead[0])}." if ahead else "It has run out already." if days < 0 else f"That's {_left(days)}, so take this as the reminder.")

    def _from_file(self, file: str, name: str, mine: bool, lead: int | None = None) -> str | None:
        got = self.read(file, kind_of(name))
        if got is None or isinstance(got, str):
            return got
        days, called, kind = got
        name = name or _from_name(called, kind)
        if not days:
            return self._asks(f"I couldn't find in {called} when it runs out, {self.user}. What's the date?", name=name, mine=mine, lead=lead)
        if len(days) > 1:
            return self._which(name, mine, days, lead, f"There's more than one date in {called}. ")
        return self._put(name, mine, days[0], False, lead, "Found it. ")

    # ---------- asked ----------
    def _days(self, key: str) -> int:
        """Days until it runs out. Where only the month is known, that is its last day."""
        return (date.fromisoformat(self.kept[key]["on"]) - self.now().date()).days

    def _to_go(self, key: str) -> int:
        """The days his steps are counted by: to the first of the month where only that is known."""
        days = self._days(key)
        return max(0, days - date.fromisoformat(self.kept[key]["on"]).day + 1) if self.kept[key]["month"] and days >= 0 else days

    def _on(self, d: date, month: bool = False) -> str:
        if month:
            return f"at the end of {d.strftime('%B')} {d.year}"
        now = self.now()
        days = (d - now.date()).days
        if now.hour < timing.SMALL_HOURS and days in (0, 1):
            return "on " + timing.named(d)
        return {0: "today", 1: "tomorrow", -1: "yesterday"}.get(days) or (f"on {d.strftime('%A')}" if 1 < days < 7 else f"on {d.day} {d.strftime('%B')}{f' {d.year}' if d.year != self.now().year or abs(days) > 150 else ''}")

    def _line(self, key: str) -> str:
        """ "your passport runs out on 14 March 2031"."""
        it, days, form = self.kept[key], self._days(key), kind_of(key) == "form"
        does = ("was due" if form else "ran out") if days < 0 else "is due" if form else "runs out"
        return f"{_called(it)} {does} {self._on(date.fromisoformat(it['on']), it['month'])}"

    def _sorted(self) -> list[str]:
        return sorted(self.kept, key=lambda k: self.kept[k]["on"])

    def _unknown(self, x: str, cover: bool = False) -> str | None:
        """Asked about one he has no date for: only what is surely the user's own is his to ask about."""
        name, mine = named(x, cover)
        if not (cover or _KNOWN.fullmatch(x)) or _SUBSCRIPTION.search(x) or not re.match(r"(?:my|our)\b|\S+'s\b", x.strip(), re.I) or self.elsewhere(name):
            return None
        return self._asks(f"You haven't told me when {_called({'name': name, 'mine': mine})} runs out, {self.user}. Say the date" + (", or name a file it's in." if self.read else "."), name=name, mine=mine)

    def _when(self, x: str, cover: bool = False) -> str | None:
        key = self._find(x, cover)
        if not key:
            return self._unknown(x, cover)
        self._recent = (key, self.clock())
        days = self._days(key)
        return f"{_cap(self._line(key))}, {self.user}" + (f", {_left(days)}." if days > 6 else ".")

    def _good(self, m: re.Match, cover: bool) -> str | None:
        key = self._find(m["x"], cover)
        if not key:
            return self._unknown(m["x"], cover)
        self._recent = (key, self.clock())
        on, it = date.fromisoformat(self.kept[key]["on"]), self.kept[key]
        asked = self.now().date()
        if said := m.groupdict().get("day"):
            try:
                got = self._spoken_date(said, asked)
            except Unsure as e:
                got = (max(e.args), False)
            if not got:
                return None
            asked = got[0]
        out = bool(re.search(r"\b(?:out of date|expired?|run out|ended?|lapsed?)\b", m[0][len(m["x"]):], re.I))
        said = f"{'Yes' if (on < asked) == out else 'No'}, {self.user}. {_cap(self._line(key))}."
        if kind_of(key) == "passport" and asked <= on < later(asked, 6):
            said += " Many countries want six months left on it, so check before you travel."
        return said

    def _when_list(self, within: str, gone: bool) -> str:
        today = self.now().date()
        if gone:
            return self._list([k for k in self._sorted() if -GONE <= self._days(k) < 0], "Run out", "Nothing I know of has run out lately")
        w = within.lower()
        first, last = today, None
        if w.startswith("this week") or w == "next week":
            last = today + timedelta(days=6 - today.weekday() + (7 if w[0] == "n" else 0))
            first = last - timedelta(days=6) if w[0] == "n" else today
        elif w in ("this month", "next month", "this year", "next year"):
            last = the_day(w, today)[0]
            first = max(today, last.replace(day=1) if "month" in w else last.replace(month=1, day=1))
        elif w in ("today", "tomorrow"):
            first = last = timing.tomorrow(self.now()) if w == "tomorrow" else today
            if w == "tomorrow" and last == today:
                w = "on " + timing.named(last)
        elif w.startswith("in the next") and "week" in w:
            last = today + timedelta(weeks=3 if w.endswith("weeks") else 1)
        elif w.startswith("in the next") and "month" in w:
            last = later(today, 3 if w.endswith("months") else 1)
        elif w == "in the next year":
            last = later(today, 12)
        elif w == "soon":
            last = today + timedelta(days=SOON)
        found = [k for k in self._sorted() if self._days(k) >= 0 and first.isoformat() <= self.kept[k]["on"] and (last is None or self.kept[k]["on"] <= last.isoformat())]
        if w == "next":
            found = found[:1]
        if not found and last and (after := [k for k in self._sorted() if self._days(k) >= 0]):
            return f"Nothing {w}, {self.user}. The next is {self._line(after[0]).replace(' runs out', ', which runs out').replace(' is due', ', which is due')}."
        return self._list(found, "What runs out", "I don't know of anything that runs out")

    def _list(self, keys: list[str], title: str, none: str) -> str:
        keys = corrections.without(keys, lambda k: self.kept[k]["name"])
        if not keys:
            return f"{none}, {self.user}." + ("" if self.kept else " Tell me, for one, my passport runs out on 14 March 2031.")
        if len(keys) > 1:
            self.card = {"title": title, "text": "\n".join(f"- **{_cap(self.kept[k]['name'])}**, {self._on(date.fromisoformat(self.kept[k]['on']), self.kept[k]['month']).removeprefix('on ')}" for k in keys[:ON_CARD]), "private": True}
        more = len(keys) - SPOKEN
        return f"{'. '.join(_cap(self._line(k)) for k in keys[:SPOKEN])}, {self.user}." + (f" And {more} more, on my display." if more > 0 else "")

    # ---------- speaking up ----------
    def _steps(self, key: str) -> tuple:
        lead = self.kept[key]["lead"]
        usual = steps(kind_of(key))
        return tuple(sorted({lead, *(s for s in usual if s < min(lead, 31))}, reverse=True)) if lead is not None else usual

    def _step(self, key: str) -> tuple[int, date] | None:
        """(the step it has come to, since when), or None. -1: it has run out."""
        days, on = self._to_go(key), date.fromisoformat(self.kept[key]["on"])
        if self.kept[key]["month"] and days >= 0:
            on = on.replace(day=1)
        if days < 0:
            return (-1, on + timedelta(days=1)) if days >= -OVER and kind_of(key) != "warranty" else None
        at = [s for s in self._steps(key) if days <= s]
        return (min(at), on - timedelta(days=min(at))) if at else None

    def _key(self, key: str, step: int) -> str:
        return f"run out {key} {self.kept[key]['on']} {step}"

    def due(self) -> list[tuple[str, str, datetime]]:
        """What is worth saying today, as (key, which one, from when)."""
        found, now = [], self.now()
        for k in self._sorted():
            step = None if self.kept[k]["quiet"] or corrections.leaves_out(self.kept[k]["name"]) else self._step(k)
            if step and self._key(k, step[0]) not in self.said:
                # A form due today can't wait until the morning is over, and one for tomorrow is for when the user is home.
                days, form = self._days(k), kind_of(k) == "form"
                hour = 7 if form and not days else 16 if form and days == 1 else 10
                at = datetime.combine(max(step[1], now.date()), clock_time(hour))
                found.append((self._key(k, step[0]), k, at))
        return found

    def line(self) -> str:
        """What to say about them now, or "". Each step is given once."""
        now, (a, b) = self.now(), self.night
        t = now.time()
        if (a <= t or t < b if a > b else a <= t < b) or self.quiet() or corrections.quiet("run out"):
            return ""
        with self._lock:
            news = [(k, which) for k, which, at in self.due() if at <= now and self.turn(k, at) == "now"]
            if not news:
                return ""
            self._told([k for k, _ in news])
            said = f"A heads-up, {self.user}. {'. '.join(_cap(self._line(w)) + self._how_long(w) for _, w in news[:SPOKEN])}."
            tip = KINDS.get(kind_of(news[0][1]), ("", (), ""))[2]
            if len(news) == 1 and tip and self._days(news[0][1]) > 0:
                said += f" {tip}"
            if len(news) == 1:
                self._recent = (news[0][1], self.clock())
            self._mine = said = said + (f" And {len(news) - SPOKEN} more: ask me what runs out soon." if len(news) > SPOKEN else "")
            return said

    def _how_long(self, key: str) -> str:
        days = self._days(key)
        return f", {_left(days)}" if days > 6 else ""

    def _told(self, keys: list[str]):
        self.said.update(dict.fromkeys(keys, self.now().isoformat()))
        self._save()
        self.mark(keys)

    def due_by(self, last: date) -> list[dict]:
        """[{"key", "name", "on", "form"}] of what runs out from today to `last`, soonest first."""
        with self._lock:
            return [{"key": k, "name": self.kept[k]["name"], "on": date.fromisoformat(self.kept[k]["on"]), "form": kind_of(k) == "form"} for k in self._sorted()
                    if not self.kept[k]["quiet"] and self._days(k) >= 0 and self.kept[k]["on"] <= last.isoformat()]

    def brief(self) -> str:
        """For the briefing: what has come to one of its steps, or "". It counts as said."""
        with self._lock:
            news = self.due()[:SPOKEN]
            if news:
                self._told([k for k, _, _ in news])
            return " ".join(f"{_cap(self._line(w))}{self._how_long(w)}." for _, w, _ in news)

    def run(self):
        def loop():
            while not self._stop.wait(20):
                try:
                    if self.say and (text := self.line()):
                        self.say(text)
                except Exception as e:  # never the end of it
                    print(f"[run-out dates] {e.__class__.__name__}")
        threading.Thread(target=loop, name="run-out", daemon=True).start()

    def close(self):
        self._stop.set()


def _from_name(file: str, kind: str) -> str:
    """What a file is about, by its name: "passport scan.pdf" is a passport."""
    stem = _tidy(re.sub(r"[_\-.]+", " ", re.sub(r"\.\w{2,5}$", "", file)))
    stem = re.sub(r"\b(?:scan(?:ned)?|copy|photo|picture|img|image|receipt|invoice|final|new|signed|my|the|of|pdf|\d+)\b", " ", stem, flags=re.I)
    name = re.sub(r"\s+", " ", stem).strip().lower()
    return (name if kind_of(name) else f"{name} {kind}" if kind else name).strip() or kind or "document"


def make_run_out(cfg, brain, keep: bool = True) -> RunOut | None:
    """From `run_out:` in config.yaml (on when it's missing)."""
    if not (cfg.raw.get("run_out") or {}).get("enabled", True):
        return None
    from .brain import clean_for_speech
    from .run_out_file import Reader

    quiet = cfg.raw.get("headsup") or {}  # the same hours as the other things he says unasked
    it = RunOut(cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_run_out.json" if keep else None, cfg.raw.get("user_name", "sir"),
                night=(str(quiet.get("quiet_from", "23:00")), str(quiet.get("quiet_until", "07:00"))))
    it.spoken = clean_for_speech
    it.last_said = lambda: brain.history[-1][1] if brain.history else ""
    it.elsewhere = lambda name: bool(brain.notes and set(_stems(name)) <= set(_stems(brain.notes.text())))
    if brain.files:
        it.read = Reader(brain, it.user, lambda: it.now())
    return it
