"""Keeping track of whatever the user is working on: "track my uni applications: UCL, Manchester and Toronto", "UCL is due on 15 January",
"I've written the personal statement for UCL", "how are my uni applications going?", "what's next for UCL?".

A tracker is a list of things, each with a date, the steps to it and how it stands. The kinds he knows (applications, essays, projects and so on)
come with their usual steps, which the user changes as they like. Any other list starts without steps. Where there is a date, the steps that are
left are spread over the weeks until then. A date is never made up. No model is asked, unless it was said in words that take one: then the
planner's `track` step ends up here too. Kept in workspace/.jarvis_trackers.json, and the same on both computers where his memory is shared.

IAs have a tracker of their own (ia.py), which finds the drafts and the school's dates by itself. With that on, "track my IAs" is answered there.
"""
from __future__ import annotations

import json
import re
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path

from .conversation import unkept_lists
from . import corrections
from .ia_plan import spread
from .trips import _DAY, _day

MOST_LISTS, MOST_ITEMS, MOST_STEPS = 20, 40, 20
LONGEST = 80         # letters of a name or a step
JUST_NOW = 180       # seconds "add Leeds" is about the list last talked about
ON_CARD, SOON = 30, 3  # things on the card, and days ahead a date is brought up in the briefing

_ASK, _LAST = "Check what it asks for, and by when", "Read all of it through, then send it"
KINDS = (  # (what the list is called, the usual steps for each thing on it)
    (r"\b(?:uni|university|college|ucas|masters?|school) (?:applications?|apps)\b|\b(?:unis|universities|colleges)\b",
     (_ASK, "Write the personal statement or essays", "Ask for the references", "Get the transcript and test scores", "Fill in the form", _LAST)),
    (r"\b(?:scholarships?|bursar(?:y|ies)|grants?)\b", (_ASK, "Write the essays", "Ask for the references", "Gather the documents", _LAST)),
    (r"\b(?:jobs?|internships?|work experience|placements?)\b", (_ASK, "Fit the CV to it", "Write the cover letter", _LAST, "Write to them if you hear nothing")),
    (r"\bapplications?\b", (_ASK, "Gather what it needs", "Fill it in", _LAST)),
    (r"\b(?:ias?|internal assessments?|essays?|coursework|assignments?|reports?|extended essay|ee)\b",
     ("Settle the question", "Gather the sources or evidence", "Plan it, section by section", "Write it out as a full first draft", "Go over the weakest part", "Check the references and the length, then hand it in")),
    (r"\b(?:exams?|tests?|mocks?|subjects?)\b", ("List the topics", "Go over the weakest ones", "Do a past paper", "Go over what went wrong in it")),
    (r"\b(?:projects?)\b", ("Settle what done looks like", "Make a first version", "Try it out", "Mend what's wrong", "Finish it")),
)
# What others look after, so "track my parcels" is theirs, and what nobody keeps a list of.
_OTHERS = re.compile(r"\b(?:parcels?|packages?|orders?|deliver(?:y|ies)|shipments?|post|subscriptions?|flights?|trips?|screen time|time|hours|day|week|sleep|steps|calories|water|weight|spending|money|expenses|budget|"
                     r"location|phone|friends?|habits?|prices?|open|windows?|tabs?|copied?|clipboard|emails?|messages?|calendar|music|songs?|it|this|that|everything|page|website|lesson|heart ?rate|mood)\b|^apps?$|\b(?:and|so that|then|because) |^(?:where|what|how|when|who|if)\b", re.I)

_MY = r"(?:(?:all )?(?:of )?(?:my|the|our) )?"
_TAIL = r"(?: (?:list|tracker))?"
_START = r"(?:(?:can you |could you |i want you to |i need you to |i'd like you to |help me )?(?:start |begin |to )?(?:track(?:ing)?|keep(?:ing)? track of))"
_DATE = rf"(?P<day>(?:{_DAY})(?: 20\d\d)?)"
_DUE = rf"(?:,? (?:(?:which|it|that)(?:'s| is) )?(?:due|by|for|closing|the deadline is)(?: (?:on|by))? {_DATE})"
_rx = lambda p: re.compile(p, re.I)
_NEW = (
    _rx(rf"{_START} my (?P<list>[\w' -]+?)(?: for me)?(?:(?::|,| -) ?(?P<items>.+))?"),
    _rx(rf"(?:make|create|start|set up|build|begin|give)(?: me)? (?:a |an )(?:new )?(?:tracker|progress list) (?:for|of|to track) (?:my )?(?P<list>[\w' -]+?)(?:(?::|,| with) ?(?P<items>.+))?"),
    _rx(r"(?:make|create|start|set up|build|begin)(?: me)? (?:a |an |my )(?:new )?(?P<list>[\w' -]+?) tracker(?:(?::|,| with) ?(?P<items>.+))?"),
)
_LISTS = _rx(r"what (?:are you|do you) (?:tracking|track|keeping track of|keep track of)(?: for me)?|(?:show me|list|what are) (?:all )?(?:my|the|your) trackers|how(?:'s| is) everything (?:you're tracking|i'm working on)(?: going)?")
_SHOW = (
    _rx(rf"how(?:'s| is| are|'re) (?P<x>{_MY}.+?){_TAIL}(?: (?:going|doing|looking|coming along|coming on|getting on))?(?: so far| now)?"),
    _rx(rf"(?:show me|show|bring up|pull up|check|go through|read me) (?P<only>{_MY}.+?){_TAIL}"),
    _rx(rf"(?:(?:what(?:'s| is)|give me|show me|tell me) (?:the |an? )?)?(?:status|progress|update)(?: (?:of|on|with|for)) (?P<x>{_MY}.+?){_TAIL}"),
    _rx(rf"(?:where am i|how am i (?:doing|getting on)) (?:with|on) (?P<x>{_MY}.+?){_TAIL}"),
    _rx(rf"what(?:'s| is) on (?P<only>{_MY}.+?){_TAIL}"),
)
_NEXT = (
    _rx(rf"what(?:'s| is| comes) (?:next|left|still to do|left to do)(?: to do)? (?:for|on|with|in) (?P<x>{_MY}.+?){_TAIL}"),
    _rx(rf"what (?:should|do|must) i (?:still )?(?:do|need to do|have to do|work on)(?: next| first| now| this week)? (?:for|on|with) (?P<x>{_MY}.+?){_TAIL}(?: next| now| this week)?"),
    _rx(rf"which (?:of my |one of my )?(?P<x>.+?) (?:should i (?:do|work on|start with)|is(?: due)?)(?: first| next| now)"),
)
_WHEN = (
    _rx(rf"when(?:'s| is| are) (?P<x>{_MY}.+?) due"), _rx(rf"(?:when|what)(?:'s| is| are) the (?:deadlines?|due dates?) (?:for|of|on) (?P<x>{_MY}.+?)"),
    _rx(rf"how (?:long|much time) (?:do i have|have i got)(?: left)? (?:for|on|to finish) (?P<x>{_MY}.+?)"),
)
_SET_DUE = (
    _rx(rf"(?P<x>{_MY}.+?)(?:'s| is| are) due(?: in)?(?: on| by)? {_DATE}"), _rx(rf"(?:the )?(?:deadline|due date) (?:for|of) (?P<x>.+?) is(?: on)? {_DATE}"),
    _rx(rf"(?P<x>{_MY}.+?)(?:'s)? (?:deadline|due date) is(?: on)? {_DATE}"), _rx(rf"(?:set|move|change|put) (?:the )?(?:deadline|due date) (?:for|of) (?P<x>.+?) (?:to|on|for) {_DATE}"),
)
_ADD_TO = _rx(rf"(?:add|put) (?P<what>.+?) (?:to|on|onto|in) (?P<x>{_MY}.+?){_TAIL}{_DUE}?")
_WITH_DATE = _rx(rf"(?P<what>.+?){_DUE}")
_ADD = _rx(rf"(?:also )?add (?P<what>.+?){_DUE}?")
_STEP = (
    _rx(r"add (?:a|another|the) (?:new )?step (?:to|for) (?P<x>.+?)(?::|,| to| -) ?(?P<what>.+)"), _rx(r"(?:for|on) (?P<x>.+?),? i(?: still| also)* (?:need|have) to (?P<what>.+)"),
    _rx(r"i(?: still| also)* (?:need|have) to (?P<what>.+) for (?P<x>.+?)"), _rx(r"(?P<x>.+?)(?: also)? needs (?P<what>(?:a|an|another|my) .+)"),
)
_DID = r"(?:finished|done|written|wrote|sent(?: off| in)?|got|asked for|submitted|completed|filled in|handed in|gathered|read|checked|made|did|uploaded)"
_TICK = (
    _rx(rf"i(?:'ve| have)?(?: already| just| now)? (?P<verb>{_DID}) (?P<what>.+?) (?:for|to|of|on) (?P<x>.+?)"), _rx(rf"(?P<what>.+?) (?:for|to|of) (?P<x>.+?)(?:'s| is| are| has been| have been)(?: all| now)? (?:{_DID}|ready)"),
    _rx(r"(?:tick|check|cross) (?:off )?(?P<what>.+?)(?: off)? (?:for|on|from) (?P<x>.+?)"),
)
_TICK_IT = _rx(rf"i(?:'ve| have)?(?: already| just| now)? (?P<verb>{_DID}) (?P<what>.+?)")
_FINISHED = r"(?:finished|done|sent(?: off| in)?|submitted|completed|handed in|sorted)"
_DONE = (_rx(rf"i(?:'ve| have|'m| am)?(?: already| just| now)? {_FINISHED}(?: with)? (?P<x>.+?)(?: off| in)?"), _rx(rf"(?P<x>.+?)(?:'s| is| has been)(?: all| now)? {_FINISHED}"), _rx(r"(?:tick|check|cross) (?:off )?(?P<x>.+?)(?: off)?"))
_UNDONE = (_rx(rf"(?P<x>.+?)(?:'s not| isn't| is not) {_FINISHED}(?: yet)?"), _rx(rf"i haven't {_FINISHED} (?P<x>.+?)(?: yet)?"))
_YES = (_rx(r"i(?:'ve| have)? got (?:in ?to|accepted (?:by|to|at|into)|an offer from|the job at) (?P<x>.+?)"), _rx(r"(?P<x>.+?)(?: has| have)? (?:accepted me|said yes|made me an offer|offered me (?:a|the) (?:place|job))"), _rx(r"i (?:have|had) an offer from (?P<x>.+?)"))
_NO = (_rx(r"i(?:'ve| have)?(?: got| was| been)+ (?:rejected|turned down) (?:by|from) (?P<x>.+?)"), _rx(r"(?P<x>.+?)(?: has| have)? (?:rejected me|said no|turned me down)"), _rx(r"i didn't get in ?to (?P<x>.+?)"))
_MARK = _rx(r"(?:mark|set) (?P<x>.+?) (?:as|to) (?P<what>[\w' -]{2,40})")
_DROP = (_rx(rf"(?:remove|take|drop|delete) (?P<x>.+?) (?:from|off|out of) (?P<list>{_MY}.+?){_TAIL}"), _rx(rf"(?P<verb>stop tracking|don't track|delete|remove|get rid of) (?P<x>{_MY}.+?)(?P<sure>{_TAIL})(?: any ?more)?"))

_LEAD = _rx(r"^(?:(?:please|ok|okay|so|and|also|now|well|jarvis|hey jarvis|can you|could you)[, ]+)+")
_END = _rx(r"(?:[, ]+(?:please|jarvis|sir|thanks|thank you|now))+$")
_INITIALS = {"ucl", "lse", "mit", "nyu", "eth", "epfl", "kcl", "ucla", "usc", "aub", "auc", "ib", "ee", "tok", "ia", "cv", "sat", "act", "ielts", "toefl"}
_EMPTY = {"my", "the", "a", "an", "of", "to", "for", "and", "it", "off", "all", "in", "with"}


def _clean(text: str) -> str:
    t = re.sub(r"\s+", " ", text.replace("’", "'").replace("‘", "'")).strip(" .!?,")
    t = _END.sub("", _LEAD.sub("", t))
    return re.sub(r"\bi\.? a(?='?s?\b)|\bi\.a\.?(?='?s?\b|$)", "IA", t, flags=re.I)  # as Whisper may write it


def _stem(word: str) -> str:
    w = word.lower().removesuffix("'s")
    return "uni" if w in ("university", "universities", "unis") else w[:-3] + "y" if w.endswith("ies") else w[:-1] if len(w) > 2 and w.endswith("s") and not w.endswith("ss") else w


def _stems(said: str) -> list[str]:
    return [_stem(w) for w in re.findall(r"[^\W_]+(?:'[a-z]+)?", said) if w.lower() not in _EMPTY]


def _named(said: str) -> str:
    """A name as it is written: what the user called it, with a capital."""
    said = re.sub(r"^(?:my|the) ", "", said.strip(" .,:;"), flags=re.I)[:LONGEST]
    said = " ".join(w.upper() if w.lower() in _INITIALS else w for w in said.split())
    return said[:1].upper() + said[1:]


def _and(items: list[str]) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}" if items else ""


def _cap(said: str) -> str:
    return said[:1].upper() + said[1:]


def _low(step: str) -> str:
    return step if re.match(r"[A-Z]{2}|I\b", step) else step[:1].lower() + step[1:]


def usual(name: str) -> list[str]:
    """The steps each thing on a list called this usually takes."""
    return list(next((steps for rx, steps in KINDS if re.search(rx, name, re.I)), ()))


def describe(was: dict, now: dict) -> tuple[str, str]:
    """What was done, and what to say once it is taken back. was, now: {key: what is kept, or None}, for what changed."""
    lists = [k for k in now if "|" not in k and bool(was[k]) != bool(now[k])]
    if lists:
        name = (now[lists[0]] or was[lists[0]])["name"]
        return (f"started tracking your {name}", f"I've stopped tracking your {name}.") if now[lists[0]] else (f"stopped tracking your {name}", f"I'm tracking your {name} again.")
    key = next(iter(now))
    it, before = now[key] or was[key], was[key]
    names = _and([(now[k] or was[k])["name"] for k in now][:4])
    where = f"your {it.get('list') or it['name']}"
    if not before:
        return f"added {names} to {where}", f"{names} {'is' if len(now) == 1 else 'are'} off {where}."
    if not now[key]:
        return f"took {names} off {where}", f"{names} {'is' if len(now) == 1 else 'are'} back on {where}."
    return f"changed {names} in {where}", f"{names} {'is' if len(now) == 1 else 'are'} as {'it was' if len(now) == 1 else 'they were'}."


class Trackers:
    def __init__(self, file: Path | None = None, user: str = "sir", now=datetime.now, clock=time.time):
        """file: where it is kept; None: not at all."""
        self.file, self.user, self.now, self.clock = file, user, now, clock
        self.ias = None          # an IAs (ia.py), which tracks those by itself, set by Brain
        self.card: dict | None = None
        self._lock = threading.RLock()
        self._recent = ("", "", 0.0)  # the list and the thing last talked about, and when
        # {"uni applications": {"name"}, "uni applications|ucl": {"list", "name", "due", "done", "status", "steps": [{"do", "done"}]}}
        self.kept: dict[str, dict] = {}
        try:
            kept = json.loads(file.read_text(encoding="utf-8")) if file else {}
            self.take_in(kept.get("kept") or {}, save=False)
        except FileNotFoundError:
            pass
        except (OSError, ValueError, AttributeError) as e:
            print(f"(trackers: {file.name} couldn't be read: {e})")
            try:  # the user's own, so it is put aside, not written over
                file.replace(file.with_suffix(".unreadable"))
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
                    if "|" not in key:
                        self.kept[key] = {"name": str(v["name"])[:LONGEST]}
                        if v.get("restored") is True:
                            self.kept[key]["restored"] = True
                        continue
                    due, done = str(v.get("due") or ""), str(v.get("done") or "")
                    for d in filter(None, (due, done)):
                        date.fromisoformat(d)
                    steps = [{"do": str(s["do"])[:LONGEST], "done": bool(s["done"])} for s in v.get("steps") or []][:MOST_STEPS]
                    self.kept[key] = {"list": str(v["list"])[:LONGEST], "name": str(v["name"])[:LONGEST], "due": due, "done": done, "status": str(v.get("status") or "")[:LONGEST], "steps": steps}
                    if v.get("restored") is True:
                        self.kept[key]["restored"] = True
                except (KeyError, TypeError, ValueError):
                    continue
            if save:
                self._save()

    def _save(self):
        if self.file:
            try:
                self.file.parent.mkdir(parents=True, exist_ok=True)
                new = self.file.with_name(self.file.name + ".new")
                new.write_text(json.dumps({"kept": self.kept}, ensure_ascii=False, indent=1), encoding="utf-8")
                new.replace(self.file)
            except OSError as e:
                print(f"[trackers] not saved: {e}")

    def lists(self) -> list[str]:
        return [k for k in self.kept if "|" not in k]

    def things(self, of: str) -> list[str]:
        """The keys of what is on a list: what is due first, then what has no date, then what is done."""
        found = [k for k in self.kept if k.startswith(f"{of}|")]
        return sorted(found, key=lambda k: (bool(self.kept[k]["done"]), self.kept[k]["due"] or "9"))

    # ---------- which one ----------
    def _just(self) -> tuple[str, str]:
        of, key, at = self._recent
        return (of if of in self.kept else "", key if key in self.kept else "") if self.clock() - at < JUST_NOW else ("", "")

    def _about(self, of: str, key: str = ""):
        self._recent = (of, key, self.clock())

    def _list(self, said: str) -> str:
        """The list that is meant, or ""."""
        words = _stems(re.sub(r" (?:list|tracker)$", "", said, flags=re.I))
        if not words:
            return ""
        same = [k for k in self.lists() if _stems(k) == words]
        part = [k for k in self.lists() if set(words) <= set(_stems(k))]
        return same[0] if same else part[0] if len(part) == 1 else ""

    def _thing(self, said: str, of: str = "") -> str:
        """The thing on a list that is meant, or "". The list last talked about goes first."""
        said = re.sub(r"^(?:my|the) ", "", said.strip(), flags=re.I)
        recent = self._just()
        if re.fullmatch(r"it|that|that one|this one", said, re.I):
            return recent[1]
        words, places = _stems(said), [of] if of else sorted(self.lists(), key=lambda k: k != recent[0])
        if not words:
            return ""
        for exact in (True, False):
            found = []
            for place in places:
                kind = set(_stems(place)) | {"application", "one", "essay", "project"}
                bare = [w for w in words if w not in kind] or words
                for k in self.things(place):
                    name = _stems(self.kept[k]["name"])
                    if name in (words, bare) if exact else set(bare) <= set(name):
                        found.append(k)
            if exact and found or len(found) == 1:
                return found[0]
        return ""

    # ---------- what is said ----------
    @unkept_lists("kept")
    def handle(self, text: str) -> str | None:
        """What to say if `text` is about something he tracks, or asks him to track something, else None."""
        self.card = None
        t = _clean(text)
        if not t or len(t.split()) > (150 if "," in t else 45):  # a list can be long
            return None
        with self._lock:
            if _LISTS.fullmatch(t) and self.kept:  # with none, it is about the pages he watches (page_watch.py)
                return self._all()
            new = next((m for rx in _NEW if (m := rx.fullmatch(t))), None)
            if new and not _OTHERS.search(re.sub(r"\b(applications|apps) (?:to|for|at) .+", r"\1", new["list"], flags=re.I)):
                return self._new(new["list"], new["items"] or "")
            return self._known(t) if self.kept else None

    def _known(self, t: str) -> str | None:
        """About a list or a thing there is. Whatever names neither is somebody else's."""
        first = lambda rxs: ((m, m["x"]) for rx in rxs if (m := rx.fullmatch(t)))
        today = self.now().date()
        for m, x in first(_SET_DUE):
            if (key := self._thing(x) or self._list(x)) and (day := self._date(m["day"])):
                return self._due(key, day)
        for i, rx in enumerate(_STEP):  # "I need to call Omar for physics" is only a step while they are on the subject
            m = rx.fullmatch(t) if i == 0 or self._just()[0] else None
            if m and (key := self._thing(m["x"])):
                return self._step(key, m["what"])
        for m, x in first((_ADD_TO,)):
            if of := self._list(x):
                return self._add(of, m["what"], self._date(m["day"]) if m["day"] else None)
            if key := self._thing(x):
                return self._step(key, m["what"])
        recent, thing = self._just()
        m = _ADD.fullmatch(t) if recent else None
        if m and not re.search(r"\b(?:to|on|in|into|onto|for|at) (?:my|the|your)\b|^(?:it|this|that|these|those|them|one|more|another|some)\b|\b(?:remind\w*|event|minutes?|calendar|timer|alarm|notes?)\b", m["what"], re.I):
            return self._add(recent, m["what"], self._date(m["day"]) if m["day"] else None)
        for m, x in first(_DROP):
            of = self._list(m["list"]) if "list" in m.groupdict() else ""
            if "list" in m.groupdict() and not of:
                continue
            sure = of or m["sure"] or "track" in m["verb"].lower() or recent  # "delete physics" may well be a folder
            if sure and (key := self._thing(x, of) or (not of and self._list(x))):
                return self._drop(key)
            if of:
                return f"There's no {_named(x)} in your {self.kept[of]['name']}, {self.user}."
        for m, x in first(_TICK):
            if key := self._thing(x):
                return self._tick(key, m["what"])
        for rxs, does in ((_YES, lambda k: self._mark(k, "Offer")), (_NO, lambda k: self._mark(k, "Turned down")), (_UNDONE, self._undo_done), (_DONE, self._finish)):
            for _, x in first(rxs):
                if key := self._thing(x):
                    return does(key)
        m = _TICK_IT.fullmatch(t) if thing else None
        if m and (i := self._which_step(self.kept[thing], m["what"])) is not None:
            return self._tick(thing, m["what"], i)
        for m, x in first((_MARK,)):
            if key := self._thing(x):
                return self._finish(key) if re.fullmatch(_FINISHED, m["what"], re.I) else self._mark(key, _named(m["what"]))
        for _, x in first(_WHEN):
            if key := self._list(x) or self._thing(x):
                return self._when(key)
        for _, x in first(_NEXT):
            key = self._list(x) or self._thing(x)
            if key and ("|" not in key or recent or re.search(r"\b(?:next|left|still|first)\b", t, re.I)):  # "what do I have to do for physics?" is homework
                return self._next(key)
        for rx in _SHOW:
            m = rx.fullmatch(t)
            if m and (key := self._list(m["only"]) if "only" in m.groupdict() else self._list(m["x"]) or self._thing(m["x"])):
                return self._show(key)
        return None

    @unkept_lists("kept")
    def act(self, what: str, which: str = "", text: str = "", when: str = "") -> str:
        """The planner's `track` step. Raises ValueError for one that makes no sense."""
        self.card, what = None, what.strip().lower()
        day = date.fromisoformat(when[:10]) if when else None
        with self._lock:
            of = self._list(which)
            if what == "new":
                return self._new(which or text, text if which else "")
            if what == "show" and not which:
                return self._all()
            if what == "add":
                return self._add(of, text, day) if of else self._new(which, text) if which else self._unknown(which)
            key = self._thing(which) or of
            if not key:
                return self._unknown(which)
            if what in ("step", "tick", "done", "status") and "|" not in key:
                return f"Which of your {self.kept[key]['name']}, {self.user}?"
            if what == "due":
                if not day:
                    raise ValueError("no date")
                return self._due(key, day)
            does = {"step": lambda: self._step(key, text), "tick": lambda: self._tick(key, text), "done": lambda: self._finish(key), "status": lambda: self._mark(key, _named(text)),
                    "remove": lambda: self._drop(key), "next": lambda: self._next(key), "show": lambda: self._show(key)}
            if what not in does or what in ("step", "tick", "status") and not text.strip():
                raise ValueError(what)
            return does[what]()

    def about(self) -> str:
        """For the planner: what there is."""
        with self._lock:
            return "; ".join(f"{self.kept[k]['name']}: {', '.join(self.kept[i]['name'] for i in self.things(k)[:12] if not self.kept[i].get('restored')) or 'empty'}" for k in self.lists()[:8] if not self.kept[k].get("restored")) or "nothing yet"

    def _unknown(self, which: str) -> str:
        have = [self.kept[k]["name"] for k in self.lists()]
        return f"I'm not tracking {_named(which) or 'that'}, {self.user}. " + (f"I have your {_and(have)}." if have else "Say, for one, track my uni applications.")

    # ---------- changing it ----------
    def _date(self, said: str) -> date | None:
        said = said.lower()
        m = re.search(r" (20\d\d)$", said)
        at = _day(said[:m.start()] if m else said, self.now().date())
        try:
            return at.replace(year=int(m[1])) if at and m else at
        except ValueError:  # 29 February
            return None

    def _new(self, said: str, items: str) -> str | None:
        m = re.fullmatch(r"((?:.+ )?(?:applications|apps)) (?:to|for|at) (.+)", said, re.I)  # "track my applications to UCL and Leeds"
        if m and not items:
            said, items = m[1], m[2]
        name = re.sub(r"^(?:(?:my|the|all my) )?(?:progress (?:on|with|in|for) )?(?:my )?", "", said.strip(), flags=re.I)[:LONGEST]
        if self.ias and re.fullmatch(r"ias?|ia's|internal assessments?", name, re.I):
            told = self.ias.overview()
            self.card = getattr(self.ias, "card", None)
            return f"I keep track of those already, {self.user}. {told}"
        if not _stems(name):
            return None
        of = self._list(name)
        if of and items:
            return self._add(of, items, None)
        if of:
            return f"I'm on that already, {self.user}. {self._show(of)}"
        if len(self.lists()) >= MOST_LISTS:
            return f"I'm tracking {MOST_LISTS} lists already, {self.user}. Tell me to stop tracking one first."
        name = " ".join(w.upper() if w.lower() in _INITIALS else w for w in name.split())
        of = name.lower().replace("|", " ")
        self.kept[of] = {"name": name}
        if items:
            return self._add(of, items, None, new=True)
        self._about(of)
        self._save()
        return f"I'll keep track of your {name}, {self.user}. What's on the list? Say add, and then the names."

    def _add(self, of: str, said: str, day: date | None, new: bool = False) -> str:
        have, steps = {self.kept[k]["name"].lower() for k in self.things(of)}, usual(self.kept[of]["name"])
        dates = {}
        for part in re.split(r"\s*[,;]\s*(?:and\s+)?|\s+and\s+", said):
            m = _WITH_DATE.fullmatch(part.strip())
            if name := _named(m["what"] if m else part):
                dates.setdefault(name, (self._date(m["day"]) if m else None) or day)
        names = [n for n in dates if n.lower() not in have]
        room = MOST_ITEMS - len(have)
        for n in names[:room]:
            self.kept[f"{of}|{n.lower().replace('|', ' ')}"] = {"list": self.kept[of]["name"], "name": n, "due": dates[n].isoformat() if dates[n] else "", "done": "", "status": "", "steps": [{"do": s, "done": False} for s in steps]}
        if not names:
            return f"That's on your {self.kept[of]['name']} already, {self.user}."
        if room <= 0:
            return f"Your {self.kept[of]['name']} list is full, {self.user}. Take something off it first."
        names = names[:room]
        self._about(of, f"{of}|{names[0].lower().replace('|', ' ')}" if len(names) == 1 else "")
        self._save()
        self.card = self._as_card(of)
        said = f"I'm tracking your {self.kept[of]['name']}, {self.user}: {_and(names)}." if new else f"{_and(names)} {'is' if len(names) == 1 else 'are'} on your {self.kept[of]['name']}, {self.user}{f', due {self._on(day)}' if day else ''}."
        if steps and not have:
            said += f" I've given {'it' if len(names) == 1 else 'each'} the usual steps, and you can change those."
        return said + ("" if any(dates.values()) or have or not steps else f" When {'is it' if len(names) == 1 else 'are they'} due?" + (f" Say, for one, {names[0]} is due on 15 January." if len(names) > 1 else ""))

    def _touch(self, key: str):
        self._about(key.partition("|")[0], key if "|" in key else "")
        self._save()
        self.card = self._as_card(key)

    def _due(self, key: str, day: date) -> str:
        keys = [key] if "|" in key else [k for k in self.things(key) if not self.kept[k]["done"]]
        for k in keys:
            self.kept[k]["due"] = day.isoformat()
        self._touch(key)
        if "|" not in key:
            return f"All of your {self.kept[key]['name']} are due {self._on(day)}, {self.user}." if keys else f"There's nothing on your {self.kept[key]['name']} yet, {self.user}."
        left = [s for s in self._steps(key) if not s["done"]]
        return f"{self.kept[key]['name']} is due {self._on(day)}, {self.user}." + (f" {self._first(left)}" if left and day >= self.now().date() else "")

    def _step(self, key: str, said: str) -> str:
        it, do = self.kept[key], _cap(re.sub(r"^to ", "", said.strip(" .,:"), flags=re.I))[:LONGEST]
        if len(it["steps"]) >= MOST_STEPS:
            return f"{it['name']} has {MOST_STEPS} steps already, {self.user}. That's as many as I keep."
        ends = bool(it["steps"]) and [it["steps"][-1]["do"]] == usual(it["list"])[-1:]  # before "read it through, then send it"
        it["steps"].insert(len(it["steps"]) - ends, {"do": do, "done": False})
        self._touch(key)
        return f"Added to {it['name']}, {self.user}: {_low(do)}."

    @staticmethod
    def _which_step(it: dict, said: str) -> int | None:
        words = set(_stems(said))
        score = [(len(words & set(_stems(s["do"]))), -i) for i, s in enumerate(it["steps"]) if not s["done"]]
        best = max(score, default=(0, 0))
        return -best[1] if best[0] and best[0] * 2 >= len(words) else None

    def _tick(self, key: str, said: str, i: int | None = None) -> str:
        it = self.kept[key]
        i = self._which_step(it, said) if i is None else i
        if i is None:
            left = [_low(s["do"]) for s in it["steps"] if not s["done"]]
            self._about(key.partition("|")[0], key)
            return f"I don't have that as a step for {it['name']}, {self.user}." + (f" What's left is: {'; '.join(left[:4])}." if left else "")
        it["steps"][i]["done"] = True
        left = [s for s in it["steps"] if not s["done"]]
        self._touch(key)
        return f"That's ticked off for {it['name']}, {self.user}. " + (f"Next: {_low(left[0]['do'])}." if left else f"That was the last step. Say {it['name']} is done when it is.")

    def _finish(self, key: str) -> str:
        it = self.kept[key]
        it["done"], it["steps"] = self.now().date().isoformat(), [{**s, "done": True} for s in it["steps"]]
        self._touch(key)
        left = [k for k in self.things(key.partition("|")[0]) if not self.kept[k]["done"]]
        return f"{it['name']} is done. Well done, {self.user}. " + (f"{len(left)} to go." if left else f"That's all of your {it['list']}.")

    def _undo_done(self, key: str) -> str:
        self.kept[key]["done"] = ""
        self._touch(key)
        return f"{self.kept[key]['name']} is back on, {self.user}."

    def _mark(self, key: str, status: str) -> str:
        it = self.kept[key]
        it["status"] = status
        if status in ("Offer", "Turned down"):
            it["done"] = it["done"] or self.now().date().isoformat()
        self._touch(key)
        return {"Offer": f"Congratulations, {self.user}. I've put {it['name']} down as an offer.", "Turned down": f"I'm sorry to hear it, {self.user}. I've put that down for {it['name']}."}.get(status, f"{it['name']} is down as {_low(status)}, {self.user}.")

    def _drop(self, key: str) -> str:
        what = self.kept[key]
        for k in [key, *(self.things(key) if "|" not in key else [])]:
            del self.kept[k]
        self._save()
        self._about(key.partition("|")[0])
        return (f"{what['name']} is off your {what['list']}, {self.user}." if "|" in key else f"I've stopped tracking your {what['name']}, {self.user}.") + " Say undo that to bring it back."

    # ---------- telling ----------
    def _on(self, day: date) -> str:
        days = (day - self.now().date()).days
        return "today" if days == 0 else "tomorrow" if days == 1 else f"on {day:%A}" if 1 < days < 7 else f"on {day.day} {day:%B}" + (f" {day.year}" if day.year != self.now().year and days > 300 else "")

    def _steps(self, key: str) -> list[dict]:
        """With "by", the day each one that is left is best done by, where there is a date."""
        it, today = self.kept[key], self.now().date()
        steps = [dict(s) for s in it["steps"]]
        left = [s for s in steps if not s["done"]]
        if left and it["due"] and date.fromisoformat(it["due"]) > today:
            spread(left, today, date.fromisoformat(it["due"]))
        return steps

    def _first(self, left: list[dict]) -> str:
        by = left[0].get("by")
        return f"Next: {_low(left[0]['do'])}" + (f", best done by {self._on(date.fromisoformat(by)).removeprefix('on ')}" if by else "") + "."

    def _stands(self, key: str) -> str:
        """When it is due, in a few words."""
        it = self.kept[key]
        if it["done"]:
            return _low(it["status"]) if it["status"] else "done"
        if not it["due"]:
            return "no date yet"
        day = date.fromisoformat(it["due"])
        return f"{'was due' if day < self.now().date() else 'due'} {self._on(day)}"

    def _is(self, key: str) -> str:
        said = self._stands(key)
        return said if said.startswith("was") else f"has {said}" if said == "no date yet" else f"is {said}"

    def _all(self) -> str:
        if not self.lists():
            return f"Nothing yet, {self.user}. Tell me what you're working on: say, track my uni applications, and then the names."
        lines, said = [], []
        for of in self.lists():
            things = self.things(of)
            left = [k for k in things if not self.kept[k]["done"]]
            said.append(f"{self.kept[of]['name']}, {len(left)} to go" if left else f"{self.kept[of]['name']}, {'all done' if things else 'empty'}")
            lines += [f"### {_cap(self.kept[of]['name'])}", *(f"- **{self.kept[k]['name']}**, {self._stands(k)}" for k in things[:12])]
        self.card = {"title": "What I'm tracking", "text": "\n".join(lines)}
        return f"{_cap('; '.join(said))}, {self.user}."

    def _show(self, key: str) -> str:
        self._about(key.partition("|")[0], key if "|" in key else "")
        self.card = self._as_card(key)
        if "|" in key:
            it, steps = self.kept[key], self._steps(key)
            left = [s for s in steps if not s["done"]]
            said = f"{it['name']} {self._is(key)}, {self.user}."
            if it["status"] and not it["done"]:
                said += f" It's down as {_low(it['status'])}."
            if steps and not it["done"]:
                said += f" {len(steps) - len(left)} of {len(steps)} steps done. " + (self._first(left) if left else "Only sending it off is left.")
            return said
        name, things = self.kept[key]["name"], self.things(key)
        if not things:
            return f"There's nothing on your {name} yet, {self.user}. Say add, then the names."
        left = [k for k in things if not self.kept[k]["done"]]
        done = len(things) - len(left)
        if not left:
            return f"All of your {name} are done, {self.user}."
        dated = [k for k in left if self.kept[k]["due"]]
        said = f"{len(left)} to go, {self.user}" + (f", and {done} done" if done else "") + "."
        if dated:
            steps = [s for s in self._steps(dated[0]) if not s["done"]]
            said += f" {self.kept[dated[0]]['name']} comes first, {self._stands(dated[0])}." + (f" {self._first(steps)}" if steps else "")
        without = len(left) - len(dated) if dated or usual(name) else 0  # a list of openings to learn needs no dates
        return said + (f" {'None' if not dated else _cap(_and([self.kept[k]['name'] for k in left if k not in dated])) if without < 3 else without} {'has' if without == 1 or not dated else 'have'} {'a' if not dated else 'no'} date yet." if without else "")

    def _next(self, key: str) -> str:
        if "|" not in key:
            left = [k for k in self.things(key) if not self.kept[k]["done"]]
            if not left:
                return self._show(key)
            self._about(key, left[0])
            self.card = self._as_card(key)
            key = left[0]
        else:
            self._about(key.partition("|")[0], key)
            self.card = self._as_card(key)
        left = [s for s in self._steps(key) if not s["done"]]
        if self.kept[key]["done"]:
            return f"Nothing, {self.user}. {self.kept[key]['name']} {self._is(key)}."
        return f"{self.kept[key]['name']}, {self.user}, {self._stands(key)}. " + (self._first(left) if left else f"It has no steps left. Say {self.kept[key]['name']} is done, or add a step to it.")

    def _when(self, key: str) -> str:
        self._about(key.partition("|")[0], key if "|" in key else "")
        if "|" in key:
            return f"{self.kept[key]['name']} {self._is(key)}, {self.user}."
        self.card = self._as_card(key)
        dated = [k for k in self.things(key) if self.kept[k]["due"] and not self.kept[k]["done"]]
        return f"{_and([f'{self.kept[k]['name']} {self._on(date.fromisoformat(self.kept[k]['due']))}' for k in dated[:5]])}, {self.user}." if dated else f"None of your {self.kept[key]['name']} has a date yet, {self.user}."

    def _as_card(self, key: str) -> dict:
        if "|" in key:
            it = self.kept[key]
            lines = [_cap(self._stands(key)) + (f". {it['status']}" if it["status"] and not it["done"] else "")]
            for s in self._steps(key):
                by = f" (by {self._on(date.fromisoformat(s['by'])).removeprefix('on ')})" if s.get("by") and not s["done"] else ""
                lines.append(f"- [{'x' if s['done'] else ' '}] {s['do']}{by}")
            return {"title": it["name"], "text": "\n".join(lines)}
        lines = []
        for k in self.things(key)[:ON_CARD]:
            it = self.kept[k]
            left = [s for s in it["steps"] if not s["done"]]
            lines.append(f"- [{'x' if it['done'] else ' '}] **{it['name']}**, {self._stands(k)}" + (f", {_low(it['status'])}" if it["status"] and not it["done"] else "")
                         + (f". Next: {_low(left[0]['do'])} ({len(it['steps']) - len(left)}/{len(it['steps'])})" if left and not it["done"] else ""))
        return {"title": _cap(self.kept[key]["name"]), "text": "\n".join(lines) or "Nothing on it yet"}

    def due_by(self, last: date) -> list[dict]:
        """[{"name", "list", "due", "step"}] of what isn't done and due from today to `last`, soonest first."""
        today = self.now().date().isoformat()
        with self._lock:
            found = [v for v in self.kept.values() if v.get("due") and not v["done"] and today <= v["due"] <= last.isoformat()]
            return [{"name": v["name"], "list": v["list"], "due": date.fromisoformat(v["due"]), "step": next((s["do"] for s in v["steps"] if not s["done"]), "")} for v in sorted(found, key=lambda v: v["due"])]

    def brief(self) -> str:
        """For the briefing: what is due in the next days, or ""."""
        soon = corrections.without(self.due_by(self.now().date() + timedelta(days=SOON)), lambda x: f"{x['list']} {x['name']}")
        return _and([f"{x['name']} is due {self._on(x['due'])}" for x in soon[:3]]) + "." if soon else ""


def make_trackers(cfg, keep: bool = True) -> Trackers | None:
    """From `trackers:` in config.yaml (on when it's missing)."""
    if not (cfg.raw.get("trackers") or {}).get("enabled", True):
        return None
    return Trackers(cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_trackers.json" if keep else None, cfg.raw.get("user_name", "sir"))
