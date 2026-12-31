"""What Jarvis knows about the user from one day to the next, picked up as they talk.

"I play padel on Sundays" is worth knowing next week too. Requests that say something about the user are
set aside (spotted here, with no model call). Once the conversation is over a model picks out the facts that
will last, checked here against what was really said. They then go along with later requests, so nobody has
to ask for them to be used.

Facts are kept in the user's own words ("I play padel on Sundays"), in one file on this PC. Passwords,
health, money, religion and the like are never picked up. "Remember that ..." is different: it is asked for,
so it goes in notes.md (notes.py), whatever it is.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path

from . import failures
from . import unreadable
from .actions.runner import _LEAD, confirm_reply
from .meaning import about as _about, stem as _stem  # noqa: F401 (used from here too)
from .notes import ABOUT_ME, add_note, parse_remember
from .personality import normalize, pick

QUIET_SECONDS = 90       # after the last request, before learning from the conversation
RETRY_SECONDS = 1800
TRIES = 3
MAX_WAITING, MAX_CHARS = 20, 400
MAX_FACTS, MAX_PROMPT = 200, 3000  # facts kept; characters of them sent with a request
SPOKEN = 6               # said in one go
RECENT = 600             # seconds "forget that" still means the last thing said
UNDO_SECONDS = 120

LEARN_SCHEMA = {
    "type": "object",
    "properties": {
        "facts": {"type": "array", "items": {
            "type": "object",
            "properties": {"text": {"type": "string"}, "from": {"type": "integer"},
                           "replaces": {"type": "string"}, "until": {"type": "string"}},
            "required": ["text", "from", "replaces", "until"], "additionalProperties": False}},
        "gone": {"type": "array", "items": {
            "type": "object", "properties": {"id": {"type": "string"}, "from": {"type": "integer"}},
            "required": ["id", "from"], "additionalProperties": False}},
    },
    "required": ["facts", "gone"],
    "additionalProperties": False,
}

# Never learned by itself. Broad on purpose: missing a fact costs nothing.
_CREDENTIALS = (
    r"pass ?(word|code|phrase)s?|pin( (code|number))?|log ?in|(wi-?fi|door|gate|alarm|security|access) (code|key)|code is|"
    r"api key|secret|passport|(id|card|account|phone|mobile|national) number|my number|iban|cvv|credit card|debit card|card ends")
_PRIVATE = re.compile(
    rf"\b({_CREDENTIALS}|"
    r"live (at|on)|my (home )?address|"
    r"medic(ation|ine|al)\w*|pills?|diagnos\w+|therap\w+|depress\w+|anxi\w+|adhd|autis\w+|asthma\w*|diabet\w+|allerg\w+|"
    r"disease|disorder|illness|sick|cancer|surgery|hospital|pregnan\w+|suicid\w+|self harm|eating disorder|weigh|"
    r"relig\w+|muslim|islam\w*|christian\w*|jew(ish)?|atheist|pray\w*|mosque|church|fasting|"
    r"politic\w*|vot(e|ed|ing)|gay|lesbian|bisexual|trans(gender)?|sex\w*|dating|girlfriend|boyfriend|crush|"
    r"salary|earn|income|debts?|loan|owe[sd]?|savings|bank|dinars?|jod|dollars?|in trouble|arrested|police)\b", re.I)
_DIGITS = re.compile(r"\d(?:[\s-]?\d){5,}")

# "What have I got on?" and "tell Omar I'm late" aren't the user talking about themselves.
_ASKING = set("what what's when's where where's who who's whose why how how's which can could would will should shall do does did "
              "is are am was were has may might have had don't".split())
_TELLING = set("open close play pause stop start turn set tell text message whatsapp send email reply write draft type say ask show read find search "
               "add put move make create remind translate explain fix check go switch call google look give get let let's help "
               "remember forget delete cancel mute change use".split())
_SAYS_I = re.compile(r"\b(i|i'm|i've|i'd|i'll|we|we're|we've)\b")
_NOT_ABOUT_ME = re.compile(r"\b(i|we)( just| already| never| only)? (said|say|meant|mean|asked|told|(want|need) you|didn't (say|ask|mean)|"
                           r"guess|think so|see|heard you|can't hear|don't (know|understand|think so))\b|\bif i\b|\bi (was|am) (asking|saying|talking)\b")
_MY_IS = re.compile(r"^(my|our) (\w+'?\w* ){1,5}(is|are|was|has|have|starts?|ends?)\b|^(my|our) \w+'s\b")
_CALL_ME = re.compile(r"\bcall me \w+|\bfrom now on\b")

_WHAT = re.compile(r"(?:(?:so |and )?what (?:else )?(?:do|did|have) you (?:know|remember|learn(?:ed|t)?|got|have) (?:about|on) me|"
                   r"(?:tell me |list |show me )(?:what|everything|all) you(?:'ve| have)? (?:know|remember|learn(?:ed|t)|got) about me|"
                   r"(?:do|have) you (?:know|remember|learn(?:ed|t)?) (?:anything|something|much) about me|"
                   r"what(?:'s| is) in your memory|what do you remember)"
                   r"(?: so far| today| lately| recently| already| by now)?")
_ELSE = re.compile(r"(?:and )?(?:what else|anything else|the rest|go on|more|tell me more|what are the others)(?: do you know)?(?: about me)?")
_THAT = re.compile(r"(?:forget|don't remember|delete|scrap) (?:that|this|what i (?:just )?(?:said|told you))(?: one| again)?")
_WIPE = re.compile(r"(?:forget|delete|erase|wipe|clear) (?:everything|all|anything)(?: of it)?(?: that)? "
                   r"(?:you(?:'ve| have)? (?:know|remember|learn(?:ed|t)|got|have)(?: about me)?|about me)|"
                   r"(?:wipe|clear|erase|delete|reset) your (?:whole |entire )?memory(?: of me| about me)?")
_ONE = re.compile(r"(?:(?:forget|delete|erase)|stop remembering)(?: (?:what|everything|anything|the fact) you (?:know|remember)| the fact)?"
                  r"(?: (?P<about>about)| that)? (?P<what>.+)")
_UNDO = re.compile(r"(?:no )?(?:put (?:that|it|them) back|undo that|keep (?:that|it|them)|remember (?:that|it|them) again|"
                   r"i didn't mean (?:that|that one))(?: again| after all)?")
_REMEMBER_IT = re.compile(r"(?:remember|don't forget|note|save(?= that$| (?:that|this|it) for)) (?:that|this|it)(?: for me| for (?:good|later|next time))?|"  # "save this" is the document
                          r"(?:keep|bear) (?:that|this) in mind|make a note of (?:that|this)")
_IN_MIND = re.compile(r"^\W*(?:(?:hey |ok |okay )?jarvis\W+)?(?:please )?(?:keep in mind|bear in mind|for future reference|just so you know)"
                      r",?(?: that)? (?P<what>.+)$", re.I)
_REMEMBER_AFTER = re.compile(r"^(?P<what>.+?)[,.;!]+ (?:and |so )?(?:please )?(?:remember (?:that|this|it)|don['’]t forget (?:that|this|it)|"
                             r"keep (?:that|this) in mind)(?: please)?[.!]*$", re.I)
_OFF = re.compile(r"(?:stop|don't|quit) (?:learn(?:ing)?|remember(?:ing)?|pick(?:ing)? up|keep(?:ing)?|sav(?:e|ing)) "
                  r"(?:(?:things|stuff|anything|facts|new things|any more)(?: about me)?|about me)(?: from now on)?")
_ON = re.compile(r"(?:you can )?(?:start |resume |carry on |go back to |keep )?(?:learn(?:ing)?|remember(?:ing)?) (?:things |stuff |facts |new things )?about me(?: again)?")

# Exchanges whose words aren't the user talking about themselves, or are dealt with elsewhere.
_SKIP = {"taste", "new_pc", "diary", "dictation", "copied", "had_open", "ask_video", "explain_later", "ask_page", "scam_check", "selection", "quiz", "debate", "presenting", "partner", "chess", "note_added", "my_note", "suggestion", "memory", "confirmation", "pipeline_command",
         "trip",  # trips.py keeps those, and drops them when they are called off
         "leave",  # leaving.py keeps the places
         "research", "page_watch", "screen_watch", "shown",  # a question to look up
         "lesson",
         "mind_map",  # ideas for a map, which mind_map.py keeps
         "trackers",  # trackers.py keeps those
         "group_projects",  # and group_projects.py these
         "bills",  # and bills.py who owes whom
         "run_out",  # run_out.py keeps the day, and nothing keeps the number
         "correction",  # corrections.py keeps those
         "school_bag", "agreed", "trouble"}  # school_bag.py keeps that


def _plain(text: str) -> str:
    """The request as said, less the "please" and "actually"."""
    t = normalize(text.replace("’", "'"))
    t = re.sub(r"^(?:(?:please|actually|oh|ok|okay|no wait|wait|sorry|can you|could you|just|you can) )+", "", t)
    return re.sub(r"(?: (?:please|sir|thanks|thank you|now))+$", "", t)


def disclosure(text: str) -> bool:
    """Whether the user is saying something about themselves, as far as can be told without a model."""
    for clause in re.split(r"[.?!,;]+", text.lower().replace("’", "'")):
        clause = _LEAD.sub("", clause.strip()).strip()
        words = clause.split()
        if _CALL_ME.search(clause):
            return True
        if len(words) < 3 or words[0] in _ASKING or words[0] in _TELLING or _NOT_ABOUT_ME.search(clause):
            continue
        if _SAYS_I.search(clause) or _MY_IS.match(clause):
            return True
    return False


def private(text: str) -> bool:
    return bool(_PRIVATE.search(text) or _DIGITS.search(text))


def _same(a: str, b: str) -> bool:
    return normalize(a) == normalize(b)


def to_you(text: str) -> str:
    """'I'm in grade 12' -> 'You're in grade 12', to say it back."""
    swap = {"i": "you", "i'm": "you're", "i've": "you've", "i'd": "you'd", "i'll": "you'll", "me": "you", "my": "your",
            "mine": "yours", "myself": "yourself", "you're": "I'm", "you've": "I've", "you'll": "I'll", "your": "my", "yours": "mine"}
    t = text.replace("’", "'")
    # "You" is Jarvis here: "I" where a verb follows, else "me". Marked so the swap below leaves them.
    t = re.sub(r"\byou are\b", "<I> am", t, flags=re.I)
    t = re.sub(r"\byou(?= +(?!(?:to|for|about|with|and|or|in|on|at|when|because|but|so)\b)\w)(?!')", "<I>", t, flags=re.I)
    t = re.sub(r"\byou\b(?!')", "<me>", t, flags=re.I)
    t = re.sub(r"\bI am\b(?!>)", "you are", t)
    t = re.sub(r"\bI was\b", "you were", t)
    t = re.sub(r"(?<![\w'<])[A-Za-z]+(?:'[a-z]+)?(?![\w>])", lambda m: swap.get(m.group().lower(), m.group()), t)
    t = re.sub(r"<(I|me)>", r"\1", t)
    return t[:1].upper() + t[1:]


def fact_key(text: str) -> str:
    return hashlib.sha1(normalize(text).encode()).hexdigest()[:16]


@dataclass
class Fact:
    text: str        # as the user would say it
    at: float        # when it was learned
    until: str = ""  # the last day it's true, if that's known (YYYY-MM-DD)
    item: int = 0    # the request it came from. -1: from a backup, for local recall only


def learn_prompt(waiting: list[dict], facts: list[Fact], noted: list[str], today: date) -> str:
    return "\n".join([
        "You keep a voice assistant's long-term memory of its user. Below are things the user said to it (through speech "
        "recognition, so words may be misheard). Pick out what is worth knowing about the user weeks from now: what they "
        "like, dislike and prefer, how they want the assistant to behave, routines, school or work, hobbies, plans that "
        "run for weeks, the people and pets in their life.",
        "",
        "Rules:",
        "- Most requests hold nothing worth keeping. An empty list is the usual answer.",
        "- Only what the user said about themselves. Never guess, conclude or add anything.",
        "- Not today's mood, plans for the next few days, one-off tasks, or what they want done right now.",
        "- Words meant for an email, a message or a document are not about the user. Nor are quotes, jokes and hypotheticals.",
        "- Leave out anything garbled or that you aren't sure of.",
        "- Never keep passwords, codes, numbers, addresses, health, religion, politics, money, sexuality or love life, or "
        "anything private about another person.",
        "- text: one short sentence in the first person, as the user would say it (\"I play padel on Sundays\"), a whole "
        "sentence with \"I\" or \"my\", clear by itself, using their own words. One fact each. The assistant is \"you\" (\"I hate it when you ramble\").",
        "- from: the number of the request it is in.",
        "- replaces: the id of a known fact this one updates, else \"\". Keep what is still true of the old one. "
        "Don't return a fact that is already known or noted.",
        "- until: the last day it is true, as YYYY-MM-DD, only if the user gave an end. Else \"\".",
        "- gone: known facts the user said are no longer true, with nothing in their place.",
        "",
        f"Today is {today:%A %d %B %Y}.",
        "",
        "Known facts:", *([f"k{i}: {f.text}" for i, f in enumerate(facts, 1)] or ["(none)"]),
        *(["", "Already in the user's own notes:", *[f"- {n}" for n in noted]] if noted else []),
        "",
        "What the user said:", *[f"{i}. ({w['day']}) {w['text']}" for i, w in enumerate(waiting, 1)],
    ])


class Memory:
    def __init__(self, path: Path, ask=None, notes=None, log=None, *, user: str = "sir", learn: bool = True,
                 per_day: int = 20, clock=time.time):
        """ask(prompt, output_schema=...) sends the learning prompt to a model. notes is the user's Notes."""
        self.path, self.ask, self.notes, self.log = Path(path), ask, notes, log
        self.user, self.may_learn, self.per_day, self.clock = user, learn, per_day, clock
        self.on_drop = None    # the same, when it was forgotten on the user's other computer
        self.on_wipe = lambda: None  # called when everything is
        self.on_forget = None  # called with a test for sentences about what was forgotten; set by Brain
        self.facts: list[Fact] = []
        self.waiting: list[dict] = []  # requests to learn from: id, text, day
        self.paused = False  # "stop learning about me"
        self.card: dict | None = None  # for the display, along with what handle() returned
        self.forgetting_all = False  # everything is being forgotten just now
        self.kept_too = ""   # what "forget everything" leaves alone besides the notes, for saying so. Set by Brain
        self.forgot = False  # whether handle() has just forgotten something
        self._next = 1
        self._calls: list = ["", 0]  # today, and how often the model was asked
        self._failed, self._not_before = 0, 0.0
        self._lock = threading.RLock()
        self._said: dict | None = None    # the last thing said, for "forget that" and "remember that"
        self._rest: list[str] = []        # what "what else?" goes on with
        self._undo: tuple | None = None   # (until when, what to put back)
        self._wiping = 0.0                # until when a yes wipes everything
        self.unreadable = False
        self._load()

    # ---------- the file ----------
    def _load(self):
        if not self.path.exists():
            return
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            self.facts = [Fact(str(f["text"]), float(f["at"]), str(f.get("until", "")), int(f.get("item", 0))) for f in d["facts"]]
            self.waiting = [{"id": int(w["id"]), "text": str(w["text"]), "day": str(w["day"])} for w in d.get("waiting", [])]
            if type(d.get("paused", False)) is not bool:
                raise ValueError
            self.paused, self._next = d.get("paused", False), int(d.get("next", 1))
            day, count = d.get("calls", ["", 0])
            self._calls = [str(day), int(count)]
        except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError):
            self.unreadable = True
            self.facts, self.waiting, self.paused = [], [], True
            unreadable.keep(self.path)
            self._save()  # don't silently start learning again on the next launch

    def _save(self):
        d = {"facts": [asdict(f) for f in self.facts], "waiting": self.waiting, "paused": self.paused, "next": self._next,
             "calls": self._calls}
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_name(self.path.name + ".tmp")
            tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError as e:
            print(f"I couldn't save that memory. {failures.caught(e)}")

    def _today(self) -> date:
        return datetime.fromtimestamp(self.clock()).date()

    def _expire(self):
        today = self._today().isoformat()
        kept = [f for f in self.facts if not f.until or f.until >= today]
        if len(kept) < len(self.facts):
            self.facts = kept
            self._save()

    # ---------- learning ----------
    @property
    def learning(self) -> bool:
        return self.may_learn and not self.paused

    def after(self, entry: dict):
        """Take in a finished exchange (its debug-log entry)."""
        local = entry.get("local")
        if local in ("memory", "note_added"):
            return  # so "forget that" and "what else?" can still follow
        with self._lock:
            self.moved_on()
            text = " ".join(str(entry.get("text", "")).split())[:MAX_CHARS]
            if not text or local in _SKIP:
                return
            about_me = disclosure(text)
            if not about_me and not self._names_someone(text):
                return
            self._said = {"id": 0, "text": text, "at": self.clock()}
            if about_me and self.learning and not private(text):
                self._said["id"] = self._next
                self.waiting = [*self.waiting, {"id": self._next, "text": text, "day": self._today().isoformat()}][-MAX_WAITING:]
                self._next += 1
                self._save()

    @staticmethod
    def _names_someone(text: str) -> bool:
        """ "Lina is my cousin": worth keeping if they then say "remember that"."""
        first = (normalize(text).split() or [""])[0]
        note = parse_remember(f"remember that {text}") if first not in _ASKING | _TELLING else None
        return bool(note and note[1])

    def moved_on(self):
        """The user is on to something else, so "forget that" isn't about the last thing any more."""
        self._said, self._rest, self._undo, self._wiping = None, [], None, 0.0

    def due(self, last_request: float, busy: bool = False) -> bool:
        """Whether to learn from the conversation now: it's over, and nothing is in the way."""
        now = self.clock()
        with self._lock:
            used = self._calls[1] if self._calls[0] == self._today().isoformat() else 0
            return bool(self.waiting and self.ask and self.learning and not busy and now - last_request > QUIET_SECONDS
                        and now >= self._not_before and used < self.per_day)

    def learn(self) -> int:
        """Have a model pick the lasting facts out of what was said. Returns how many changed."""
        with self._lock:
            self._expire()
            batch, known = list(self.waiting), [f for f in self.facts if f.item != -1]
            if not batch or not self.ask:
                return 0
            today = self._today().isoformat()
            self._calls = [today, (self._calls[1] if self._calls[0] == today else 0) + 1]
            self._save()
        noted = self.notes.facts() if self.notes else []
        try:
            reply = self.ask(learn_prompt(batch, known, noted, self._today()), output_schema=LEARN_SCHEMA)
            found = json.loads(re.search(r"\{.*\}", reply or "", re.DOTALL).group(0))
            new, gone = list(found["facts"]), list(found["gone"])
        except Exception as e:  # out of allowance, offline, or no sense in the answer: the words are still there
            with self._lock:
                self._failed += 1
                self._not_before = self.clock() + RETRY_SECONDS * self._failed
                if self._failed >= TRIES:
                    self._done(batch)
            self._note("learning failed", error=f"{e.__class__.__name__}: {e}")
            return 0
        with self._lock:
            changed = sum([self._take(f, batch, known, noted) for f in new] + [self._drop(g, batch, known) for g in gone])
            self.facts = self.facts[-MAX_FACTS:]
            self._done(batch)
        self._note("learned", facts=changed)
        return changed

    def _done(self, batch: list[dict]):
        ids = {w["id"] for w in batch}
        self.waiting = [w for w in self.waiting if w["id"] not in ids]
        self._failed, self._not_before = 0, 0.0
        self._save()

    def _source(self, d, batch: list[dict]) -> dict | None:
        """The request a fact came from, unless it has been forgotten meanwhile."""
        n = d.get("from") if isinstance(d, dict) else None
        if not isinstance(n, int) or not 1 <= n <= len(batch) or not any(w["id"] == batch[n - 1]["id"] for w in self.waiting):
            return None
        return batch[n - 1]

    @staticmethod
    def _known(id_, known: list[Fact]) -> Fact | None:
        m = re.fullmatch(r"k(\d+)", str(id_ or "").strip())
        return known[int(m[1]) - 1] if m and 1 <= int(m[1]) <= len(known) else None

    def _take(self, d, batch, known, noted) -> int:
        src = self._source(d, batch)
        text = " ".join(str(d.get("text", "")).split()).rstrip(" .") if src else ""
        if not text or len(text) > 200 or private(text):
            return 0
        old = self._known(d.get("replaces"), known)
        about = _about(text)
        said = _about(src["text"])
        # Most of it was really said just now, or is still true of the fact it updates.
        if not about & said or len(about & (said | (_about(old.text) if old else set()))) < len(about) / 2:
            return 0
        if any(_same(text, f.text) for f in self.facts if f is not old) or any(_same(text, n) for n in noted):
            return 0
        until = str(d.get("until") or "")
        try:
            until = date.fromisoformat(until).isoformat() if until else ""
        except ValueError:
            until = ""
        if old in self.facts:
            self.facts.remove(old)
        self.facts.append(Fact(text, self.clock(), until, src["id"]))
        return 1

    def _drop(self, d, batch, known) -> int:
        src = self._source(d, batch)
        old = self._known(d.get("id"), known) if src else None
        if old not in self.facts or not _about(old.text) & _about(src["text"]):
            return 0
        self.facts.remove(old)
        return 1

    def _note(self, what: str, **data):
        if self.log:
            self.log.write("memory", what=what, **data)

    def run(self, last_request, busy=lambda: False, every: float = 15.0):
        """Learn after each conversation, for ever (on its own thread)."""
        while True:
            time.sleep(every)
            try:
                if self.due(last_request(), busy()):
                    self.learn()
            except Exception as e:
                print(f"[memory] {e.__class__.__name__}: {e}")

    # ---------- using it ----------
    def about(self, text: str) -> str:
        """For a prompt: what is known about the user, the parts nearest this request first if there's too much."""
        with self._lock:
            self._expire()
            facts = [f for f in reversed(self.facts) if f.item != -1]  # newest first
        lines = []
        if facts:
            if sum(len(f.text) + 3 for f in facts) > MAX_PROMPT:
                near = _about(text)
                facts.sort(key=lambda f: -len(near & _about(f.text)))
            room = MAX_PROMPT
            for f in facts:
                room -= len(f.text) + 3
                if room < 0:
                    break
                lines.append(f"- {f.text}")
            lines = ["What you have picked up about the user on earlier days, in their words (\"I\" is the user):", *lines,
                     "Let these shape what you say and do where they matter, without being asked and without remarking on it. "
                     "Leave them out where they don't. What the user says now, and their own notes, count for more: these "
                     "may be out of date. Never put any of it in an email or message unless the user asks for it there."]
        if self.learning:
            lines.append("Everyday lasting things the user tells you about themselves are kept for good, on this PC. Passwords, health, "
                         "money, religion and other private things are not, unless they say \"remember that\". Don't announce that "
                         "you'll keep something, and never promise to keep a private one.")
        return "\n".join(lines)

    # ---------- talking about it ----------
    def handle(self, text: str, asking: bool = False) -> str | None:
        """What to say if `text` is about this memory, else None.
        asking: Jarvis is waiting on a question, which is what a bare "forget that" would be about."""
        self.card, self.forgot = None, False
        with self._lock:
            now, t = self.clock(), _plain(text)
            if asking and any(p.fullmatch(t) for p in (_THAT, _UNDO, _ELSE, _REMEMBER_IT)):
                return None
            if self._wiping:
                still, self._wiping = now < self._wiping, 0.0
                answer = confirm_reply(text) if still else None
                if answer == "yes":
                    return self._wipe()
                if answer == "no":
                    return f"Very good, {self.user}. I'll keep it all."
            if self._undo and _UNDO.fullmatch(t):
                return self._put_back()
            if _WHAT.fullmatch(t):
                return self._tell()
            if self._rest and _ELSE.fullmatch(t):
                return self._go_on()
            if _OFF.fullmatch(t):
                self.paused = True
                self.waiting = []
                self._save()
                return f"As you wish, {self.user}. I'll keep what I know, but pick up nothing new until you say start learning about me again."
            if self.paused and _ON.fullmatch(t):
                self.paused = False
                self._save()
                return f"Very good, {self.user}. I'll pick things up again as we talk."
            if _WIPE.fullmatch(t):
                return self._ask_wipe()
            if _THAT.fullmatch(t):
                return self._forget_last()
            m = _ONE.fullmatch(t)
            if m:
                return self._forget(m["what"], bool(m["about"]))
            return self._keep(text, t)

    def _keep(self, text: str, t: str) -> str | None:
        """ "Remember that", about what was just said, and other ways of asking. It goes in the notes."""
        if not self.notes:
            return None
        if _REMEMBER_IT.fullmatch(t):
            if not self._said or self.clock() - self._said["at"] > RECENT or not self._said["text"]:
                return None
            what = self._said["text"]
            self.waiting = [w for w in self.waiting if w["id"] != self._said["id"]]
            self._save()
        else:
            m = _IN_MIND.match(text) or _REMEMBER_AFTER.match(text)
            if not m or not (disclosure(m["what"]) or self._names_someone(m["what"])):
                return None
            what = m["what"]
        what = what.strip(" .!?")
        if not self.notes.remember(f"remember that {what}"):
            self.notes.add(ABOUT_ME, None, what[:1].upper() + what[1:])
        self.noted()
        return pick(["I'll remember that, {user}.", "Noted, {user}.", "I'll keep that in mind, {user}.", "That's worth knowing, {user}. I'll remember it."], user=self.user)

    def noted(self):
        """A line was just added to the notes, which "forget that" would take out again."""
        self._said = {"id": 0, "text": "", "at": self.clock(), "noted": True}

    def _tell(self) -> str:
        self._expire()
        from .conversation import unkept

        mine = [f.text for f in reversed(self.facts)]
        noted = [n for n in (self.notes.facts() if self.notes else []) if not any(_same(n, f) for f in mine)]
        imported = {f.text for f in self.facts if f.item == -1}
        known = [unkept(to_you(f).rstrip(".") + ".") if f in imported else to_you(f).rstrip(".") + "." for f in [*mine, *noted]]
        people = len(self.notes.names()) if self.notes else 0
        also = f"your notes on {people} people and places" if people > 1 else ""
        if not known:
            return (f"Not much about you yourself yet, {self.user}{', beyond ' + also if also else ''}. I pick up lasting things as "
                    "you mention them, or you can say remember that, and tell me.")
        self.card = {"title": "What I know about you", "text": "\n".join(f"- {k}" for k in known)}
        self._rest = known
        return self._go_on(f" I also have {also}." if also else "")

    def _go_on(self, end: str = "") -> str:
        now, self._rest = self._rest[:SPOKEN], self._rest[SPOKEN:]
        left = f" There {'is' if len(self._rest) == 1 else 'are'} {len(self._rest)} more. Say what else to hear them." if self._rest else ""
        return " ".join(now) + end + left

    # ---------- on two computers (shared.py) ----------
    def shareable(self) -> dict[str, dict]:
        with self._lock:
            there = {fact_key(f.text): {"text": f.text, "at": f.at, "until": f.until, **({"restored": True} if f.item == -1 else {})} for f in self.facts}
            return {**there, "paused": {"paused": True}} if self.paused else there

    def settled(self) -> bool:
        """Whether nothing is about to be put back or wiped, which would undo what comes in."""
        now = self.clock()
        return not (self._undo and now < self._undo[0] or self._wiping and now < self._wiping)

    def take_in(self, changes: dict[str, dict | None]):
        """Changes made on the other computer: {key: the fact, or None once it is forgotten}."""
        with self._lock:
            changes = dict(changes)
            if "paused" in changes:
                self.paused = bool(changes.pop("paused"))
                self.waiting = [] if self.paused else self.waiting
            key = {id(f): fact_key(f.text) for f in self.facts}
            gone = [f.text for f in self.facts if key[id(f)] in changes and changes[key[id(f)]] is None]
            self.facts = [f for f in self.facts if key[id(f)] not in changes]
            self.facts += [Fact(str(d["text"]), float(d["at"]), str(d.get("until", "")), -1 if d.get("restored") else 0) for d in changes.values() if d]
            self.facts = sorted(self.facts, key=lambda f: f.at)[-MAX_FACTS:]
            concerns = self._concerning(gone)
            self.waiting = [w for w in self.waiting if not concerns(w["text"])]
            self._save()
        if gone and self.on_drop:
            self.on_drop(concerns)

    # ---------- forgetting ----------
    def learn_none_of_it(self):
        """The user wants today's conversations forgotten: nothing is learned from what is still waiting to be looked at."""
        with self._lock:
            self.waiting = []
            self._save()

    @staticmethod
    def _concerning(forgotten: list[str]):
        """A test for sentences about these."""
        words = [_about(f) for f in forgotten]

        def concerns(sentence: str) -> bool:
            s = _about(sentence)
            return any(w and len(w & s) >= len(w) * 0.6 for w in words)
        return concerns

    def _told(self, forgotten: list[str], restore) -> str:
        """Forget it everywhere else too, and say what it was."""
        self.forgot = True
        concerns = self._concerning(forgotten)
        self._undo = (self.clock() + UNDO_SECONDS, restore, forgotten)
        self._said = None
        self.waiting = [w for w in self.waiting if not concerns(w["text"])]
        self._save()
        if self.on_forget:
            self.on_forget(concerns)
        self._note("forgot", facts=len(forgotten))
        said = [to_you(f).rstrip(".") for f in forgotten]
        return f"Forgotten, {self.user}: {'; '.join(s[:1].lower() + s[1:] if s.lower().startswith('you') else s for s in said[:3])}" \
               f"{f' and {len(said) - 3} more' if len(said) > 3 else ''}."

    def _forget_last(self) -> str | None:
        said = self._said
        if not said or self.clock() - said["at"] > RECENT:
            return None
        if said.get("noted"):
            line = self.notes.undo() if self.notes else None
            return self._told([line], lambda: self.notes.undo()) if line else None
        if not said["id"]:
            return None
        facts, waiting = list(self.facts), list(self.waiting)
        self.facts = [f for f in facts if f.item != said["id"]]

        gone = [f for f in facts if f.item == said["id"]]
        self.waiting = [w for w in waiting if w["id"] != said["id"]]
        return self._told([said["text"]], lambda: self._restore(facts, waiting, gone))

    def _restore(self, facts: list[Fact], waiting: list[dict], gone: list[Fact]):
        """Put these facts back where they were, and keep what has been learned since."""
        self.facts = [*(f for f in facts if f in gone or f in self.facts), *(f for f in self.facts if f not in facts)]
        self.waiting = [*waiting, *(w for w in self.waiting if w not in waiting)]

    def _forget(self, what: str, about: bool) -> str | None:
        """ "Forget that I play padel" or "forget about padel". None if nothing here is about it."""
        words = _about(what)
        if not words:
            return None

        def score(fact: str) -> float:
            return len(words & _about(fact)) / len(words)
        noted = self.notes.facts() if self.notes else []
        need = 1.0 if about else 0.6
        best = max([score(f) for f in [*(f.text for f in self.facts), *noted, *(w["text"] for w in self.waiting)]], default=0.0)
        if best >= need:
            facts, waiting = list(self.facts), list(self.waiting)
            gone = [f for f in facts if score(f.text) >= best]
            lines = [n for n in noted if score(n) >= best]
            self.facts = [f for f in facts if f not in gone]
            before = self.notes.drop(lines) if lines else None
            left = self.notes._raw() if lines else ""

            def restore():
                self._restore(facts, waiting, gone)
                if before is not None:
                    self.notes.put_back(before, left)
            unlearned = [] if gone or lines else [w["text"] for w in waiting if score(w["text"]) >= best]
            return self._told([*(f.text for f in gone), *lines, *unlearned], restore)
        note = parse_remember(f"remember that {what}") if self.notes and not about else None
        if note and note[1]:  # "forget that Lina is my cousin"
            before = self.notes.drop_about(note[1], note[2])
            if before is not None:
                left = self.notes._raw()
                return self._told([f"{note[1]}, {note[2]}"], lambda: self.notes.put_back(before, left))
        return None

    def _put_back(self) -> str | None:
        until, restore, forgotten = self._undo
        self._undo = None
        if self.clock() > until:
            return None
        restore()
        self._save()
        return f"Back it goes, {self.user}: {to_you(forgotten[0]).rstrip('.')}."

    def _ask_wipe(self) -> str:
        n = len(self.facts)
        if not n and not self.waiting:
            return f"There's nothing to forget, {self.user}. All I have is what's in your notes{self.kept_too}."
        self._wiping = self.clock() + 60
        return f"What's in your notes{self.kept_too} would stay, {self.user}. Shall I forget " \
               f"{f'all {n} things' if n > 2 else 'both things' if n == 2 else 'the one thing' if n else 'everything'} I've picked up about you?"

    def _wipe(self) -> str:
        texts = [f.text for f in self.facts] + [w["text"] for w in self.waiting]
        self.facts, self.waiting = [], []
        self.forgetting_all = True  # the diary stays, as he has just said
        try:
            self._told(texts, None)
        finally:
            self.forgetting_all = False
        self.on_wipe()
        self._undo = None
        return f"Done, {self.user}. All I know of you now is what's in your notes{self.kept_too}."


def make_memory(cfg, ask, notes=None, log=None) -> Memory | None:
    """From `memory:` in config.yaml; None when it's switched off. ask is the services' ask function for that section."""
    c = cfg.raw.get("memory") or {}
    if not c.get("enabled", True):
        return None

    def learn(prompt: str, **kw) -> str:
        return ask(prompt, model=str(c.get("model", "gpt-6-luna")), effort=str(c.get("effort", "low")), **kw)
    return Memory(cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_memory.json", ask=learn if ask else None,
                  notes=notes, log=log, user=str(cfg.raw.get("user_name", "sir")), learn=bool(c.get("learn", True)))
