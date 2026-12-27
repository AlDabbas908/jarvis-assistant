"""Your school site, Toddle, by voice: "what's due this week?", "what lessons do I have tomorrow?",
"any tests coming up?".

Toddle has no public API. Jarvis has a Chrome of his own (own_chrome.py) where you sign in
once, by hand, and he asks the site's own questions from inside it with no window showing. He never
sees your password, the sign-in stays in that browser, and toddle.js can only read. The one thing he can
change there is to hand in a file, after a yes each time (hand_in.py).

due_items(), lessons() and tests() return plain data for other parts of Jarvis (the daily briefing).
"""
from __future__ import annotations

import json
import re
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path

from . import corrections
from .own_chrome import ChromeError, OwnChrome, Page, PageError, or_offline, own_chrome

SITE = "https://web.toddleapp.com"
KEEP_SECONDS = 15 * 60      # answers younger than this are used again without asking Toddle
LOAD_SECONDS = 45           # for the whole site to load, the slow way
SIGN_IN_SECONDS = 12        # what a site that is only just loading gets before it counts as signed out
AHEAD_DAYS = 14             # how far ahead is fetched
_DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


class ToddleError(ChromeError):
    """Something Jarvis can say out loud."""


class NotSignedIn(ToddleError):
    pass


# Signed in, and still nothing he can read: what T.state in toddle.js says, and what to do about it.
NOT_THEIRS = {"parent": "That's a parent's Toddle account, and I can only read a student's. Say sign in to Toddle, sign out there, then sign in with the student's account.",
              "staff": "That's a teacher's Toddle account, and I can only read a student's. Say sign in to Toddle, sign out there, then sign in with a student's account."}
NO_PROGRAMME = "You're signed in to Toddle, but it doesn't show me which classes are yours. Say sign in to Toddle, open your classes there once, then ask me again."
NO_CLASSES = "Toddle shows no classes of yours just now. That can happen between two school years."


def _is_in(page, began: float) -> bool:
    """Whether they are signed in to an account he can read. False while the site may still be loading; what is wrong is raised."""
    state = page.eval("window.__jarvis.state()")
    if state == "in":
        return True
    if state in NOT_THEIRS:
        raise ToddleError(NOT_THEIRS[state])
    if time.time() - began > SIGN_IN_SECONDS:
        raise ToddleError(NO_PROGRAMME) if state == "none" else NotSignedIn("I'm not signed in to Toddle yet.")
    return False


# ---------- reading what Toddle says ----------
_NAMES = [("Computer Science", r"computer science|\bcs\b"), ("Business Management", r"business|\bbm\b"),
          ("Global Politics", r"global politics|\bgp\b"), ("Design Technology", r"design tech\w*|\bdt\b"),
          ("Arabic B", r"arabic b\b"), ("Arabic A", r"arabic a\b"), ("English B", r"english b\b"),
          ("English", r"english"), ("Maths", r"math\w*"), ("Physics", r"physics"), ("Chemistry", r"chem\w*"),
          ("Biology", r"bio\w*"), ("Economics", r"econ\w*"), ("Psychology", r"psych\w*"), ("Spanish", r"spanish"),
          ("French", r"french"), ("History", r"history"), ("Visual Arts", r"visual arts?|\bva\b"), ("ESS", r"\bess\b|environmental systems"),
          ("TOK", r"\btok\b|theory of knowledge"), ("Extended Essay", r"\bee\b|extended essay"), ("CAS", r"\bcas\b")]


def subject(title: str) -> str:
    """ "DP2 - B4 - Physics HL/SL (A.B)- 2027" -> "Physics". """
    for name, words in _NAMES:
        if re.search(words, title, re.I):
            return name
    t = re.sub(r"\(.*?\)|\b(?:DP|CP|MYP|Gr|G)\s?\d+\b|\bB\d\b|\b(?:HL|SL)\b|\b20\d\d\b", " ", title)
    return re.sub(r"\s+", " ", re.sub(r"\s[-/|]+(?=\s|$)|^[-/|]+", " ", t)).strip(" -/|")


def _when(value) -> datetime | None:
    """A Toddle time as this PC's own time."""
    if not value:
        return None
    try:
        t = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t.astimezone().replace(tzinfo=None) if t.tzinfo else t


def _clock(day: str, value) -> datetime | None:
    """A lesson's start or end, given as "08:00", "8:00 AM" or a full time."""
    m = re.fullmatch(r"\s*(\d{1,2}):(\d\d)(?::\d\d(?:\.\d+)?)?\s*([ap]m)?\s*", str(value or ""), re.I)
    if not m:
        return _when(value)
    h = int(m[1])
    if m[3]:
        h = h % 12 + (12 if m[3].lower() == "pm" else 0)
    try:
        return datetime.fromisoformat(day[:10]).replace(hour=h, minute=int(m[2]))
    except ValueError:
        return None


def is_mine(label: str, courses: list[str]) -> bool | None:
    """Whether a school calendar entry ("DP2-B4 Physics") is for someone taking `courses`. The school
    calendar shows everyone's, so it goes by year, then subject, then block: Physics in block 6 is not
    yours if you have it in block 4. None: it doesn't name a subject."""
    years = {m[1].upper() + m[2] for c in courses for m in re.finditer(r"^\s*(DP|CP|MYP)\s?(\d)\b", c, re.I)}  # not "DP/CP2- LS", which is everyone's
    m = re.match(r"\s*(?:(DP|CP|MYP)\s?(\d)?|(?:Grade|Gr|G)\s?(\d{1,2}))\b", label, re.I)
    if m and years:
        if m[1]:
            ok = m[1].upper() + m[2] in years if m[2] else any(y.startswith(m[1].upper()) for y in years)
        else:
            ok = {"6": "MYP1", "7": "MYP2", "8": "MYP3", "9": "MYP4", "10": "MYP5", "11": "DP1", "12": "DP2"}.get(m[3]) in years
        if not ok:
            return False
    named = [(n, w) for n, w in _NAMES if re.search(w, label, re.I)]
    if not named:
        return None
    name = named[0][0]
    mine = [c for c in courses if subject(c) == name]
    if not mine:
        return False
    level = re.search(r"\b(HL|SL)\b(?!\s*/)", re.sub(r"\bHL\s*/\s*SL\b", "", label, flags=re.I), re.I)
    if level and all(re.search(r"\b(HL|SL)\b", c, re.I) and not re.search(rf"\b{level[1]}\b", c, re.I) for c in mine):
        return False  # "English A HL Essay" when you take it at SL
    blocks = set(re.findall(r"\bB(\d)\b", label))
    my_blocks = {b for c in mine for b in re.findall(r"\bB(\d)\b", c)}
    return not blocks or not my_blocks or bool(blocks & my_blocks)


_TEST = re.compile(r"\b(?:exams?|tests?|mocks?|assessments?|quiz(?:zes)?|papers?|p\d|orals?|viva|listening|comprehension)\b", re.I)
_TO_HAND_IN = re.compile(r"\b(?:drafts?|submissions?|submit|criteri\w+|checkpoints?|portfolio|proposal|outline|final (?:ia|ee)|(?:ia|ee) final|hl essay|ia)\b", re.I)


# ---------- understanding ----------
_DAY = r"(?:today|tomorrow|tonight|this week|next week|(?:on |this |next )?(?:mon|tues|wednes|thurs|fri|satur|sun)day)"
_FOR = rf"(?: (?:for|on|by|in))?(?: {_DAY})?"
_WORK = r"(?:homework|assignments?|deadlines?|school ?work|coursework|tasks? (?:on|in) toddle)"
_DUE = re.compile(rf"(?:what(?:'s| is|'ve i got| have i got| do i have)(?: (?:still|got))? due|what (?:{_WORK}) (?:do i have|have i got|is due|are due)(?: due)?|"
                  rf"(?:do i have|have i got|is there|are there)(?: any| some)? (?:{_WORK}|anything due|work due)(?: due)?|"
                  rf"what(?:'s| is| are) my (?:next )?{_WORK}|(?:check|read|tell me|show me)(?: me)? (?:my )?{_WORK}|any {_WORK}(?: due)?|anything due)"
                  rf"(?: (?:on|in) toddle)?{_FOR}(?: (?:on|in) toddle)?", re.I)
_CHECK = re.compile(rf"(?:check|toddle check|check my|what's on|what is on|anything on|anything new on|look at) toddle{_FOR}|toddle check", re.I)
_OVERDUE = re.compile(rf"(?:what(?:'s| is| do i have| have i got)|(?:do i have|have i got|is there|are there)(?: any| anything)?|anything|any)(?: {_WORK})? "
                      rf"(?:overdue|late|missing)(?: {_WORK})?(?: (?:on|in) toddle)?|what (?:{_WORK}) (?:is|are) (?:overdue|late|missing)|"
                      r"what (?:have i|haven't i) (?:not )?(?:handed in|submitted)|what am i missing (?:on|in) toddle", re.I)
_LESSONS = re.compile(rf"(?:what(?:'s| is)|read(?: me)?|tell me|show me|check) my (?:school )?(?:time ?table|lessons|classes){_FOR}|"
                      rf"(?:what|which) (?:lessons?|class(?:es)?|periods?)(?: do i have| have i got| am i in)?{_FOR}|"
                      rf"(?:do i have|have i got) (?:any )?(?:school|lessons?|class(?:es)?){_FOR}|time ?table{_FOR}|"
                      rf"(?:and )?what (?:about|are) (?P<day>today|tomorrow|\w+day)'s (?:lessons|classes|time ?table)", re.I)
_NEXT = re.compile(r"(?:what(?:'s| is)|when(?:'s| is)|where(?:'s| is)) my next (?:lesson|class|period)|"
                   r"what (?:lesson|class|period) (?:do i have|have i got|is) next|(?:when|what time) (?:does|do) my next (?:lesson|class|period) (?:start|begin)|what do i have next|which room am i in(?: next)?", re.I)
_TESTS = re.compile(rf"(?:what|which|do i have(?: any)?|have i got(?: any)?|are there(?: any)?|any|when(?:'s| is| are)(?: my)?(?: next)?|what(?:'s| are| is) my(?: next)?) "
                    rf"(?:upcoming )?(?:tests?|exams?|quiz(?:zes)?|assessments?|mocks?)(?: do i have| have i got)?(?: coming up)?{_FOR}(?: coming up)?", re.I)
_SIGN_IN = re.compile(r"(?:sign|log)(?: me)? ?in(?:to)? (?:to )?(?:my )?toddle|connect (?:to )?toddle|link toddle", re.I)


# One subject's test or lesson, and when the school day starts and ends.
_SUBJECT = (r"(?P<s>computer science|comp sci|cs|business(?: management)?|global politics|design tech\w*|dt|arabic(?: [ab])?|english(?: [ab])?|math\w*|physics|chem\w*|"
            r"bio\w*|econ\w*|psych\w*|spanish|french|history|visual arts?|ess|tok|theory of knowledge)(?: (?:hl|sl))?")
_EXAM = r"(?:tests?|exams?|quiz(?:zes)?|assessments?|mocks?|papers?(?: \d)?)"
_ITS_TEST = re.compile(rf"(?:when(?:'s| is| are)|what (?:day|time|date) is|do i have|have i got|is there|are there|any|how (?:long|many days)(?: is it| are there| do i have| have i got)?(?: left)?(?: until| till| to| before))"
                       rf"(?: (?:my|the|a|an|any))?(?: next| upcoming)? {_SUBJECT} {_EXAM}(?: coming up)?{_FOR}(?: coming up)?", re.I)
_ITS_LESSON = re.compile(rf"(?:do i have|have i got) {_SUBJECT}(?: (?:lesson|class))?{_FOR}|(?:when|what time) (?:do i have|have i got) {_SUBJECT.replace('?P<s>', '?P<s2>')}{_FOR}|"
                         rf"(?:when(?:'s| is)|what time is) (?:my )?(?:next )?{_SUBJECT.replace('?P<s>', '?P<s3>')} (?:lesson|class){_FOR}|"
                         rf"(?:what|which) room (?:is|am i in for|do i have(?: for)?|do i go to for) (?:my )?(?:next )?{_SUBJECT.replace('?P<s>', '?P<s4>')}(?: (?:lesson|class))?(?: in)?{_FOR}|"
                         rf"where(?:'s| is| do i have) (?:my )?(?:next )?{_SUBJECT.replace('?P<s>', '?P<s5>')}(?: (?:lesson|class))?{_FOR}", re.I)
_STARTS = re.compile(rf"(?:what time|when) (?:does school|do i|do my lessons|do my classes) (?:start|begin)(?: school)?{_FOR}|"
                     rf"what(?:'s| is) my first (?:lesson|class|period){_FOR}|what (?:do i have|have i got) first{_FOR}", re.I)
_ENDS = re.compile(rf"(?:what time|when) (?:does school|do i|do my lessons|do my classes) (?:end|finish|get out|get off|stop)(?: (?:of |from )?school)?{_FOR}|"
                   rf"what(?:'s| is) my last (?:lesson|class|period){_FOR}|what (?:do i have|have i got) last(?! (?:week|month|year|night)){_FOR}", re.I)
_ANY_SCHOOL = re.compile(rf"(?:is there|do we have) (?:any )?school{_FOR}", re.I)
# "Look on Toddle for the deadline and draft for the TOK essay": one thing by name, however far off.
_HUNT = re.compile(r"(?:look|check|search|have a look|go)(?: (?:on|in|at|through|to))? toddle (?:for|and (?:find|see|tell me|check|look for)) (?P<x>.+)|"
                   r"(?:find|look for|look up|check) (?P<x2>.+?) (?:on|in) toddle|"
                   r"when(?:'s| is| are) (?:the |my )?(?P<x3>[\w ]*?(?:essay|draft|proposal|portfolio)(?: (?:draft|final))?)(?: due)?", re.I)
_NOT_ITS_NAME = set("""the a an my for of on in due date dates deadline deadlines when is are what what's whats and stuff things it that this there up here
put show me please all any about to get handed assignment assignments task school toddle dp dp2 information info details""".split())
_NEXT_IN = re.compile(r"how long (?:is it )?(?:until|till|to|before) my next (?:lesson|class|period)", re.I)


def subject_in(said: str) -> str:
    """The subject named in it, as Toddle's courses are called here, or ""."""
    said = re.sub(r"\bcomp sci\b", "computer science", said, flags=re.I)
    return next((name for name, words in _NAMES if re.search(words, said, re.I)), "") or ("Arabic" if re.search(r"\barabic\b", said, re.I) else "")


def understand(text: str) -> tuple[str, str] | None:
    """(what, day) for a plain question about school, with no model call: ("due", "tomorrow").
    When it is about one subject, that goes before the day: ("tests", "physics this week")."""
    t = re.sub(r"\s+", " ", re.sub(r"[?!.,]+", " ", text.replace("’", "'"))).strip()
    m = _HUNT.fullmatch(t)
    if m:
        name = re.sub(r" (?:and )?(?:put|show|bring|pull) (?:it|that|them|this) (?:up|on).*$", "", m["x"] or m["x2"] or m["x3"] or "", flags=re.I)
        words = [w for w in name.lower().split() if w not in _NOT_ITS_NAME]
        while len(words) > 1 and words[0] in ("draft", "drafts", "final", "finals"):  # "the draft for the TOK essay": both dates are wanted
            words.pop(0)
        if words and not set(words) & {"homework", "tests", "exams", "lessons", "timetable", "overdue", "anything", "everything", "new", "email", "emails"} \
                and len(words) <= 5 and (words[-1] in ("essay", "draft", "final", "ia", "io", "oral", "portfolio", "proposal", "outline", "submission", "exhibition") or subject_in(name)):
            return "find", " ".join(words)
    for what, rx in (("sign in", _SIGN_IN), ("overdue", _OVERDUE), ("next", _NEXT), ("tests", _TESTS), ("due", _DUE), ("due", _CHECK),
                     ("lessons", _LESSONS), ("tests", _ITS_TEST), ("lesson", _ITS_LESSON), ("first", _STARTS), ("last", _ENDS),
                     ("lessons", _ANY_SCHOOL), ("next", _NEXT_IN)):
        m = rx.fullmatch(t)
        if m:
            if m.groupdict().get("day"):
                return what, m["day"].lower()
            about = next((v.lower() for k, v in m.groupdict().items() if v and k.startswith("s")), "")
            day = re.search(_DAY + "$", re.sub(r" (?:(?:on|in) toddle|coming up)$", "", t, flags=re.I), re.I)
            return what, f"{about} {re.sub(r'^on ', '', day[0].lower()) if day else ''}".strip()
    return None


def day_named(said: str, today: date) -> date | None:
    following = said.strip().lower().startswith("next ")  # on a Thursday, "next Thursday" isn't today
    said = re.sub(r"^(on|this|next) ", "", said.strip().lower())
    if said in ("today", "tonight", ""):
        return today
    if said == "tomorrow":
        return today + timedelta(days=1)
    if said in _DAYS:
        return today + timedelta(days=(_DAYS.index(said) - today.weekday()) % 7 or 7 * following)
    try:
        return date.fromisoformat(said)
    except ValueError:
        return None


# ---------- saying it ----------
def _and(items: list[str]) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


def _time(t: datetime) -> str:
    return f"{t.hour % 12 or 12}{f':{t.minute:02d}' if t.minute else ''} {'AM' if t.hour < 12 else 'PM'}"


def _day(d: date, today: date) -> str:
    gap = (d - today).days
    return {0: "today", 1: "tomorrow", -1: "yesterday"}.get(gap) or (f"on {d:%A}" if 1 < gap < 7 else f"on {d.day} {d:%B}")


def _count(n: int, one: str) -> str:
    small = "no one two three four five six seven eight nine ten".split()
    return f"{small[n] if n < len(small) else n} {one}{'' if n == 1 else 's'}"


def _titled(x: dict) -> str:
    """The title, with its subject unless the title already says it."""
    known = dict(_NAMES).get(x["subject"], re.escape(x["subject"]) or "^$")
    return x["title"] if not x["subject"] or re.search(known, x["title"], re.I) else f"{x['title']} for {x['subject']}"


# ---------- Toddle ----------
class Toddle:
    def __init__(self, folder: Path, chrome: OwnChrome, now=datetime.now, site: str = SITE, *, ahead: int = AHEAD_DAYS,
                 keep: float = KEEP_SECONDS, file: str = ".jarvis_toddle.json"):
        self.ahead, self.keep = ahead, keep  # how many days of deadlines are fetched, and how long that stays good
        self.folder, self.chrome, self.now, self.site = Path(folder), chrome, now, site
        self.file, self.queries_file = self.folder / file, self.folder / ".jarvis_toddle_queries.json"
        self._lock = threading.Lock()
        self._data: dict | None = _load(self.file)
        self.far: Toddle | None = None  # the one that looks months ahead, set by ia.py

    def further(self, days: int, keep: float, file: str) -> Toddle:
        """The same Toddle looking further ahead, for what is due months from now (ia.py). It has a file of its own."""
        return Toddle(self.folder, self.chrome, self.now, self.site, ahead=days, keep=keep, file=file)

    # --- getting it ---
    @property
    def connected(self) -> bool:
        """Whether it has ever been read, so the user has signed in."""
        return bool(self._data)

    def fresh(self) -> bool:
        return bool(self._data) and 0 <= time.time() - self._data.get("at", 0) < self.keep

    def data(self, wait: bool = True, again: bool = False, spare: bool = False) -> dict:
        """again: look now, even if what is saved is still good. spare: not if the user has his Chrome's window open."""
        if self.fresh() and not again:
            return self._data
        if not wait:
            raise ToddleError("I haven't looked at Toddle recently.")
        with self._lock:
            if self.fresh() and not again:  # another part of Jarvis has just asked
                return self._data
            now = self.now().astimezone()
            today = now.date()
            iso = lambda t: t.astimezone().isoformat()
            midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
            got = self._read({"queries": _load(self.queries_file) or {}, "now": iso(now),
                                     "until": iso(midnight + timedelta(days=self.ahead + 1)), "lessonsFrom": today.isoformat(),
                                     "lessonsTo": (today + timedelta(days=AHEAD_DAYS)).isoformat(),
                                     "eventsTo": (today + timedelta(days=self.ahead)).isoformat()}, **({"spare": True} if spare else {}))
            queries = got.pop("queries", None)
            if queries:
                _save(self.queries_file, queries)
            self._data = {**got, "at": time.time()}
            _save(self.file, self._data)
            return self._data

    def _read(self, want: dict, spare: bool = False) -> dict:
        try:
            with self.chrome.page(**({"spare": True} if spare else {})) as page:
                return self._gather(page, want)
        except ToddleError:
            raise
        except ChromeError as e:
            raise ToddleError(str(e)) from e

    def _gather(self, page: Page, want: dict) -> dict:
        if self.site != SITE:
            want = {**want, "endpoint": self.site + "/graphql"}
        code = Path(__file__).with_name("toddle.js").read_text(encoding="utf-8")
        run = f"window.__jarvis.gather({json.dumps(want)})"
        if want.get("queries"):  # a bare page of the same site is enough, and takes a moment
            try:
                page.go(self.site + "/robots.txt")
                page.eval(code)
                if page.eval("window.__jarvis.signedIn()"):
                    got = page.eval(run)
                    if not got["failed"]:
                        return got
                    print(f"[toddle] the short way failed: {got['failed']}")
            except PageError as e:  # signed out for the moment, or Toddle changed: load it properly
                print(f"[toddle] the short way failed: {e}")
            run = f"window.__jarvis.gather({json.dumps({**want, 'queries': {}})})"
        page.go(self.site)
        until, why, waited = time.time() + LOAD_SECONDS, "", time.time()
        while time.time() < until:
            time.sleep(0.7)
            try:
                page.eval(code)
                if not _is_in(page, waited):
                    continue
                got = page.eval("(window.__jarvis.mods = null, window.__jarvis.cache = {}, window.__jarvis.queries = {}, " + run + ")")
                if not got["failed"] or time.time() > until - LOAD_SECONDS / 2:
                    return got  # some of it is better than none
                why = str(got["failed"])
            except PageError as e:  # the site is still loading its code
                why = str(e)
                if "NO_CLASSES" in why:
                    raise ToddleError(NO_CLASSES) from e
        print(f"[toddle] {why}")
        if "SIGNED_OUT" in why:
            raise NotSignedIn("Toddle has signed me out.")
        raise ToddleError(or_offline("Toddle didn't answer properly just now. Try again in a few minutes."))

    def on_page(self, do, need: tuple[str, ...], *, patient: bool = False, whole: bool = False, keep: str = ""):
        """What do(page) gives, on a page of Toddle that is signed in and has toddle.js. need: the questions it will ask there.
        whole: with the site itself loaded, which handing in needs. Otherwise a bare page of it is tried first, and `do` may run twice.
        patient: it's for something in the background. keep: see OwnChrome.page."""
        try:
            with self.chrome.page(patient=patient, **({"keep": keep} if keep else {})) as page:
                saved = _load(self.queries_file) or {}
                if not whole and all(op in saved for op in need):
                    try:
                        page.go(self.site + "/robots.txt")
                        self._prepare(page, saved)
                        if page.eval("window.__jarvis.signedIn()"):
                            return do(page)
                    except PageError as e:  # signed out for the moment, or Toddle changed: load it properly
                        print(f"[toddle] the short way failed: {e}")
                if not (keep and page.kept and self._still_there(page, need)):
                    self._load_site(page, need)
                got = do(page)
                _save(self.queries_file, {**(_load(self.queries_file) or {}), **(page.eval("window.__jarvis.queries") or {})})
                if keep:
                    page.keep = True
                return got
        except ToddleError:
            raise
        except PageError as e:
            if "SIGNED_OUT" in str(e):
                raise NotSignedIn("Toddle has signed me out.") from e
            print(f"[toddle] {e}")
            raise ToddleError(NO_CLASSES if "NO_CLASSES" in str(e) else "Toddle didn't answer properly just now.") from e
        except ChromeError as e:
            raise ToddleError(str(e)) from e

    def _prepare(self, page: Page, queries: dict):
        page.eval(Path(__file__).with_name("toddle.js").read_text(encoding="utf-8"))
        at = json.dumps(self.site + "/graphql") if self.site != SITE else "undefined"
        page.eval(f"(window.__jarvis.endpoint = {at}, Object.assign(window.__jarvis.queries, {json.dumps(queries)}), true)")

    @staticmethod
    def _ready(page: Page, need: tuple[str, ...]) -> bool:
        """Whether the site has loaded the code for these questions."""
        return bool(page.eval(f"(window.__jarvis.mods = null, window.__jarvis.cache = {{}}, {json.dumps(need)}.every(op => window.__jarvis.doc(op, {{}})))"))

    def _still_there(self, page: Page, need: tuple[str, ...]) -> bool:
        try:
            return bool(page.eval("!!window.__jarvis && window.__jarvis.signedIn()")) and self._ready(page, need)
        except PageError:
            return False

    def _load_site(self, page: Page, need: tuple[str, ...]):
        page.go(self.site)
        began, why = time.time(), "its code never came"
        while time.time() - began < LOAD_SECONDS:
            time.sleep(0.7)
            try:
                self._prepare(page, {})
                if _is_in(page, began) and self._ready(page, need):
                    return
            except PageError as e:  # the site is still loading its code
                why = str(e)
        print(f"[toddle] {why}")
        raise ToddleError(or_offline("Toddle didn't load properly just now. Try again in a few minutes."))

    def handed_in(self, id: str):
        """This piece of work went in a moment ago, so what was read before it is put right."""
        for t in filter(None, (self, self.far)):
            rows = [r for kind in ("overdue", "upcoming") for r in (t._data or {}).get(kind) or [] if str(r.get("id")) == str(id)]
            for r in rows:
                r["state"] = "TURNED_IN_LATE" if (_when(r.get("due")) or datetime.max) < self.now() else "TURNED_IN_ON_TIME"
            if rows:
                _save(t.file, t._data)

    def refresh_soon(self):
        """Look now, in the background, so the first question is answered at once. Only once signed in."""
        def work():
            try:
                self.data()
            except ToddleError as e:
                print(f"[toddle] {e}")
        if self.connected and not self.fresh():
            threading.Thread(target=work, name="toddle", daemon=True).start()

    def _part(self, name: str, wait: bool) -> list[dict]:
        part = self.data(wait).get(name)
        if part is None:
            raise ToddleError(f"Toddle wouldn't show me your {'timetable' if name == 'lessons' else 'calendar' if name == 'events' else 'assignments'} just now.")
        return part

    def due_items(self, days: int = 2, wait: bool = True) -> list[dict]:
        now, out = self.now(), []
        last = datetime.combine(now.date() + timedelta(days=days), datetime.max.time())
        for kind in ("overdue", "upcoming"):
            for t in self._part(kind, wait):
                due = _when(t["due"])
                late = kind == "overdue" or bool(due and due < now)
                if t.get("state") in ("SUBMISSION_NOT_REQUIRED", "TURNED_IN_ON_TIME", "TURNED_IN_LATE"):
                    continue
                if late or (due and due <= last):
                    out.append({"id": str(t.get("id") or ""), "title": _clean(t["title"]), "subject": subject(t["course"]) if t["course"] else "", "due": due, "overdue": late})
        return sorted(out, key=lambda x: x["due"] or datetime.min)

    def lessons(self, day: date | None = None, wait: bool = True) -> list[dict]:
        return _lessons_on(self._part("lessons", wait), day or self.now().date())

    def lessons_lately(self, day: date, hours: float = 72) -> list[dict] | None:
        """The same from what was read in the last few days, without asking Toddle: a timetable seldom changes. None if there is nothing to go by."""
        data = self._data
        if not data or time.time() - data.get("at", 0) > hours * 3600 or data.get("lessons") is None:
            return None
        if not 0 <= (day - datetime.fromtimestamp(data["at"]).date()).days <= AHEAD_DAYS:
            return None
        return _lessons_on(data["lessons"], day)

    def tests(self, days: int = 7, wait: bool = True) -> list[dict]:
        found = [x for x in self._mine(days, wait) if not x["hand_in"]]
        own = {(x["subject"], x["when"].date()) for x in found if x["own"]}  # the teacher's own entry has the time
        return [_plain(x) for x in found if x["own"] or (x["subject"], x["when"].date()) not in own]

    def deadlines(self, days: int = 7, wait: bool = True) -> list[dict]:
        """Things to hand in from the school calendar, such as an IA draft. Whether they are handed in isn't known."""
        return [_plain(x) for x in self._mine(days, wait) if x["hand_in"]]

    def _mine(self, days: int, wait: bool) -> list[dict]:
        """The user's own tests and deadlines in the school calendar."""
        courses, now, out = self.data(wait)["courses"], self.now(), []
        for e in self._part("events", wait):
            when = _when(e["start"])
            if not when or not now.date() <= when.date() <= now.date() + timedelta(days=days):
                continue
            mine = bool(_TEST.search(e["label"])) if e["own"] else is_mine(e["label"], courses) \
                if re.search(r"assessment|exam|test", e["tag"], re.I) or _TEST.search(e["label"]) or _TO_HAND_IN.search(e["label"]) else False
            if mine or (mine is None and re.search(r"exam|test|mock|assessment|quiz", e["label"], re.I)):
                title = re.sub(r"^\s*(?:DP|CP|MYP|Gr|G)\s?\d*\s*-?\s*(?:B\d(?:\s*[+&,]\s*B\d)*)?[\s:-]*", "", e["label"]).strip() or e["label"]
                title = re.sub(r"\s*\(all [^)]*\)", "", title, flags=re.I)  # "Math (All courses and levels) Paper 1"
                known = [t["course"] for k in ("upcoming", "overdue") for t in self._data.get(k) or [] if t["title"] == e["label"] and t["course"]]
                course = e["course"] or (known[0] if e["own"] and known else "")
                about = subject(course or e["label"]) if course or any(re.search(w, e["label"], re.I) for _, w in _NAMES) else ""
                out.append({"title": _clean(title), "subject": about, "when": when, "own": e["own"],
                            "hand_in": not e["own"] and bool(_TO_HAND_IN.search(e["label"]))})
        return sorted(out, key=lambda x: x["when"])

    def holiday(self, day: date) -> str:
        """ "Winter Break" if the school calendar says there is no school that day, else ""."""
        for e in self._data.get("events") or [] if self._data else []:
            first, last = _when(e["start"]), _when(e.get("end") or e["start"])
            if re.search(r"holiday|break", e["tag"], re.I) and first and last and first.date() <= day <= last.date():
                return _clean(e["label"])
        return ""

    # --- answering ---
    def answer(self, what: str, day: str = "") -> str:
        what = what.strip().lower()
        try:
            if what in ("sign in", "signin"):
                self.chrome.open(self.site, sign_in=True)
                return "I've opened Toddle in my own Chrome. Sign in there once, then ask me what's due."
            say = {"overdue": self._say_overdue, "lessons": self._say_lessons, "timetable": self._say_lessons, "next": self._say_next,
                   "tests": self._say_tests, "lesson": self._say_lesson, "first": self._say_first, "last": self._say_last, "find": self._say_found}.get(what, self._say_due)
            return say(day.strip().lower())
        except NotSignedIn as e:
            self.chrome.open(self.site, sign_in=True)
            raise ToddleError(f"{e} I've opened it in my own Chrome: sign in there once, then ask me again.") from e

    def _span(self, day: str) -> tuple[date, date, str]:
        """First day, last day, and how to say it."""
        today = self.now().date()
        to_saturday = (5 - today.weekday()) % 7  # the school week is Sunday to Thursday, so it ends on Saturday
        if day == "next week":
            first = today + timedelta(days=to_saturday + 1)
            return first, first + timedelta(days=6), "next week"
        if day == "this week":
            return today, today + timedelta(days=to_saturday), "this week"
        d = day_named(day, today) if day else None
        if d:
            return d, d, _day(d, today)
        return today, today + timedelta(days=7), "in the next week"

    def _say_due(self, day: str) -> str:
        first, last, when = self._span(day)
        today = self.now().date()
        items = self.due_items((last - today).days)
        due = [x for x in items if not x["overdue"] and x["due"].date() >= first]
        found, due = due, corrections.without(due)
        listed = {(x["subject"], x["due"].date()) for x in found}
        other = [x for x in self.deadlines((last - today).days) if x["when"].date() >= first and (x["subject"], x["when"].date()) not in listed] \
            if self._data.get("events") else []
        every, other = len(found) + len(other), corrections.without(other)
        nothing = "Nothing" if len(due) + len(other) == every else "Nothing else"
        tail = ""  # what's overdue is only said when asked for: much of that list was never real work
        one_day = first == last
        if other:
            tail = f" The school calendar {'also ' if due else ''}has {_and([_titled(x) + ('' if one_day else ' ' + _day(x['when'].date(), today)) for x in other[:3]])}.{tail}"
        if not due:
            return f"No {'' if len(due) == len(found) else 'other '}assignments are due {when}.{tail}" if other else f"{nothing} is due {when}.{tail}"
        said = [_titled(x) + (f" at {_time(x['due'])}" if one_day else f", {_day(x['due'].date(), today)}") for x in due[:5]]
        more = f" And {len(due) - 5} more." if len(due) > 5 else ""
        n = _count(len(due), "thing")
        return f"{n[0].upper()}{n[1:]} {'is' if len(due) == 1 else 'are'} due {when}: {'; '.join(said)}.{more}{tail}"

    def find(self, name: str, wait: bool = True) -> list[dict]:
        """Everything of the user's with these words in its title, in the assignments and in the school calendar: title, when,
        and state ("" for a date in the calendar, which doesn't say whether it has been handed in)."""
        words = [w for w in re.findall(r"\w+", name.lower()) if w not in ("draft", "drafts", "final")] or re.findall(r"\w+", name.lower())
        about = subject_in(name)
        source = self.far if self.far and self.far.fresh() else self
        data, out, seen = source.data(wait), [], set()
        for kind in ("overdue", "upcoming"):
            for t in data.get(kind) or []:
                out.append({"title": _clean(t["title"]), "course": t.get("course") or "", "when": _when(t["due"]),
                            "state": "in" if str(t.get("state")).startswith("TURNED_IN") else "late" if kind == "overdue" else "not in"})
        for e in data.get("events") or []:
            if e["own"] or is_mine(e["label"], data["courses"]) is not False:
                title = re.sub(r"^\s*(?:DP|CP|MYP|Gr|G)\s?\d*\s*[-:]*\s*", "", e["label"]).strip() or e["label"]
                out.append({"title": _clean(re.sub(r"\s*\(all [^)]*\)", "", title, flags=re.I)), "course": e.get("course") or "", "when": _when(e["start"]), "state": ""})
        found = []
        for x in out:
            said = f"{x['title']} {subject(x['course']) if x['course'] else ''} {subject_in(x['title'])}".lower()
            here = set(re.findall(r"\w+", said))
            key = (x["title"].lower(), x["when"] and x["when"].date())
            if x["when"] and key not in seen and all(w in here or (about and subject_in(w) == about and about.lower() in said) for w in words):
                seen.add(key)
                found.append(x)
        return sorted(found, key=lambda x: x["when"])

    def _say_found(self, name: str) -> str:
        today, found = self.now().date(), self.find(name)
        shown = " ".join(w.upper() if w in ("tok", "ia", "io", "cs", "ee", "hl", "sl") else w for w in name.split())
        ahead = [x for x in found if x["when"].date() >= today][:4]
        # What Toddle calls overdue is only said when nothing is still to come: much of that list was never real work.
        past = [] if ahead else [x for x in found if x["when"].date() < today and x["state"] in ("late", "not in")][-2:]
        if not ahead and not past:
            return f"I see nothing for your {shown} in Toddle or the school calendar."
        said = [f"{x['title']} is due {_day(x['when'].date(), today)}{', and it is handed in' if x['state'] == 'in' else ''}" for x in ahead]
        said += [f"{x['title']} was due {_day(x['when'].date(), today)} and Toddle has nothing handed in" for x in past]
        return ". ".join(said) + "."

    def _say_overdue(self, _day_said: str) -> str:
        late = [x for x in self.due_items(0) if x["overdue"]][::-1]  # newest first
        every, late = len(late), corrections.without(late)
        if not late:
            return "Nothing else is overdue." if every else "Nothing is overdue."
        said = "; ".join(_titled(x) for x in late[:4])
        n = _count(len(late), "thing")
        return f"{n[0].upper()}{n[1:]} {'is' if len(late) == 1 else 'are'} overdue. {'The newest are ' if len(late) > 4 else ''}{said}."

    def _say_lessons(self, day: str) -> str:
        if subject_in(day):
            return self._say_lesson(day)
        today = self.now().date()
        d = day_named(day, today)
        if d is None or not today <= d <= today + timedelta(days=AHEAD_DAYS):
            raise ToddleError("I can read your timetable for one day at a time, up to two weeks ahead. Which day?")
        found = self.lessons(d)
        if not found:
            off = self.holiday(d)
            return f"You have no lessons {_day(d, today)}{f': the school calendar says {off}' if off else ''}."
        slots: list[tuple[str, datetime]] = []
        for x in found:
            if slots and slots[-1][1] == x["start"]:  # Toddle sometimes has two classes in one period
                if x["subject"] not in slots[-1][0].split(" or "):
                    slots[-1] = (f"{slots[-1][0]} or {x['subject']}", x["start"])
            else:
                slots.append((x["subject"], x["start"]))
        said, i = [], 0
        while i < len(slots):
            twice = i + 1 < len(slots) and slots[i + 1][0] == slots[i][0]
            said.append(f"{'double ' if twice else ''}{slots[i][0]} at {_time(slots[i][1])}")
            i += 1 + twice
        return f"You have {_count(len(slots), 'lesson')} {_day(d, today)}: {_and(said)}."

    def _say_next(self, about: str) -> str:
        if subject_in(about):
            return self._say_lesson(subject_in(about))
        now = self.now()
        for ahead in range(AHEAD_DAYS + 1):
            d = now.date() + timedelta(days=ahead)
            x = next((x for x in self.lessons(d) if x["start"] > now), None)
            if x:
                room = f", in {_room(x['room'])}" if x["room"] else ""
                return f"{x['subject']} at {_time(x['start'])}{'' if not ahead else ' ' + _day(d, now.date())}{room}."
        return "You have no lessons in the next two weeks."

    def _say_lesson(self, said: str) -> str:
        """One subject's lesson: on that day, or else the next one."""
        name, now = subject_in(said), self.now()
        day = re.search(_DAY + "$", said)
        d = day_named(day[0], now.date()) if day else None
        for ahead in range(AHEAD_DAYS + 1) if d is None else [(d - now.date()).days]:
            on = now.date() + timedelta(days=ahead)
            found = [x for x in self.lessons(on) if x["subject"].startswith(name) and (d or x["start"] > now)]
            if found:
                room = found[0]["room"]
                return f"{'Yes. ' if d else ''}{name} {_day(on, now.date())} at {_and(list(dict.fromkeys(_time(x['start']) for x in found)))}{f', in {_room(room)}' if room else ''}."
        return f"No {name} {_day(d, now.date())}." if d else f"You have no {name} lessons in the next two weeks."

    def _say_first(self, day: str) -> str:
        return self._say_end(day, 0)

    def _say_last(self, day: str) -> str:
        return self._say_end(day, -1)

    def _say_end(self, day: str, which: int) -> str:
        today = self.now().date()
        d = day_named(day, today)
        if d is None:
            raise ToddleError("I can read your timetable for one day at a time. Which day?")
        found = self.lessons(d)
        if not found:
            return self._say_lessons(day)
        x = found[which]
        if which:
            x = max(found, key=lambda x: x["end"] or x["start"])
            return f"You finish at {_time(x['end'] or x['start'])} {_day(d, today)}, after {x['subject']}."
        room = f" in {_room(x['room'])}" if x["room"] else ""
        return f"You start at {_time(x['start'])} {_day(d, today)}, with {x['subject']}{room}."

    def _say_tests(self, day: str) -> str:
        about = subject_in(day)
        named = re.search(_DAY + "$", day)
        day = named[0] if about and named else "" if about else day
        first, last, when = self._span(day) if day else (self.now().date(), self.now().date() + timedelta(days=AHEAD_DAYS), "in the next two weeks")
        today = self.now().date()
        found = [x for x in self.tests((last - today).days) if x["when"].date() >= first and x["subject"].startswith(about)]
        if not found and about and not day and self.far:  # only what it has saved, so there is nothing to wait for
            try:
                found = [x for x in self.far.tests(self.far.ahead, wait=False) if x["when"].date() > last and x["subject"].startswith(about)]
            except Exception as e:
                print(f"[toddle] no later tests: {e}")
        every, found = len(found), found if about else corrections.without(found)
        if every and not found:
            return f"I see no other tests of yours {when}."
        if not found:
            return f"I see no {about + ' ' if about else ''}tests of yours {when}."
        if about:
            said = [f"{_day(x['when'].date(), today)}{'' if x['when'].hour < 6 else ' at ' + _time(x['when'])}" for x in found[:3]]
            days = (found[0]["when"].date() - today).days
            return f"Your {about} test is {_and(said)}{f', {days} days from now' if days > 1 and len(said) == 1 else ''}." if len(said) == 1 else \
                f"You have {len(found)} {about} tests: {_and(said)}."
        said = [_titled(x) + ("" if first == last else f", {_day(x['when'].date(), today)}") for x in found[:6]]
        n = _count(len(found), "test")
        return f"{n[0].upper()}{n[1:]} {when}: {'; '.join(said)}."


def _room(room: str) -> str:
    return room if re.search(r"room|lab|hall|gym", room, re.I) else f"room {room}"


def _lessons_on(lessons: list[dict], day: date) -> list[dict]:
    out = [{"subject": subject(x["course"]), "start": _clock(x["date"], x["start"]), "end": _clock(x["date"], x["end"]), "room": str(x["room"] or ""),
            "period": x["period"]} for x in lessons if str(x["date"])[:10] == day.isoformat()]
    return sorted((x for x in out if x["start"]), key=lambda x: x["start"])


def _plain(x: dict) -> dict:
    return {k: x[k] for k in ("title", "subject", "when")}


def _clean(title: str) -> str:
    return re.sub(r"\s+", " ", str(title or "")).strip(" .") or "something untitled"


def _load(path: Path) -> dict | None:
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def _save(path: Path, data: dict):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except OSError as e:
        print(f"[toddle] not saved: {e}")


_made: dict[str, Toddle] = {}


def make_toddle(cfg) -> Toddle | None:
    """The one Toddle for this config (None when `toddle:` is switched off)."""
    if not (cfg.raw.get("toddle") or {}).get("enabled", True):
        return None
    folder = Path(cfg.path(cfg.codex.get("workspace", "./workspace")))
    if str(folder) not in _made:
        _made[str(folder)] = Toddle(folder, own_chrome(cfg))
    return _made[str(folder)]


def _for(cfg) -> Toddle:
    t = make_toddle(cfg)
    if t is None:
        raise ToddleError("Toddle is switched off in my settings.")
    if not t.connected:
        raise NotSignedIn("I'm not signed in to Toddle yet. Say, sign in to Toddle.")
    return t


def read_at(cfg) -> datetime | None:
    """When Toddle was last read, or None if it never was. The answers below can be that old."""
    t = make_toddle(cfg)
    return datetime.fromtimestamp(t._data["at"]) if t and t.connected and t._data.get("at") else None


def due_items(cfg, days: int = 2, wait: bool = True) -> list[dict]:
    """[{"id", "title", "subject", "due": datetime or None, "overdue": bool}], soonest first, not handed in: due by the end of the
    day `days` days ahead, and everything overdue. wait=False: only what is already saved."""
    return _for(cfg).due_items(days, wait)


def lessons(cfg, day: date | None = None, wait: bool = True) -> list[dict]:
    """[{"subject", "start", "end", "room", "period"}] for one day, in order."""
    return _for(cfg).lessons(day, wait)


def tests(cfg, days: int = 7, wait: bool = True) -> list[dict]:
    """[{"title", "subject", "when"}]: the user's own tests, picked out of the whole school's calendar."""
    return _for(cfg).tests(days, wait)


def deadlines(cfg, days: int = 7, wait: bool = True) -> list[dict]:
    """[{"title", "subject", "when"}]: IA drafts and the like from the school's calendar, which can't say if they are handed in."""
    return _for(cfg).deadlines(days, wait)
