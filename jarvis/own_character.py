"""The character the user made up: "make me a character called Nova, a sleepy astronaut with a soft voice".

One at a time, beside Jarvis, Friday and Ultron. Inside the program it is always "own" (cast.py, the HUD, the settings), and
what it is called is in its design. This is what friday.py and ultron.py are for the other two, made out of that design: its
stock lines, its few words in a prompt, its voice and how its name is heard. character_maker.py makes and changes the design.

Only the manner is the character's. The voice is one of those he has (style.VOICES), made higher or lower and sent through a small
effect: nothing here takes a sound from outside, so nobody's voice is copied. Whatever a model or a file says a design is goes through `tidy`,
which keeps what fits and leaves out the rest.
"""
from __future__ import annotations

import json
import re
import threading
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import friday, known_as, style, ultron

OWN = "own"
LOOKS = {"sun": "a ball of light", "flame": "a flame", "crystal": "a crystal", "swarm": "a swarm of sparks", "galaxy": "a galaxy", "face": "a face"}  # drawn in hud/static/own.js
EFFECTS = {"none": "as it is", "robot": "a robot", "radio": "an old radio", "hall": "a great hall"}
VOICES = {**{v: about[0] for v, about in style.VOICES.items()}, "af_heart": "Heart"}
LOWEST, HIGHEST = 0.8, 1.3    # pitch: 1 is the voice as it is
SLOWEST, FASTEST = 0.75, 1.3  # pace: 1 is as fast as Jarvis
LONGEST = 120     # letters in one of its lines
MOST = 12         # lines of one kind
MANNER = 500      # letters
TRAIT = 80
BY_HAND = {"gold": "#ffa42c", "ice": "#54bef6", "violet": "#aa8eff", "rose": "#ff86a0", "white": "#ced8de"}  # the body of those Jarvis has by hand (TONES in core.js)
USUAL = {"look": "sun", "colour": "#36c9b4", "voice": "bf_emma", "effect": "none"}

# What it says until it has lines of its own, and wherever those it has can't be used. {you}: what it calls the user, {me}: its name.
LINES = {
    "HERE": ["{me} here. What do you need, {you}?", "Hello, {you}. {me}, at last. What are we doing?"],
    "LEAVING": ["That's me, then. Over to you."],
    "ALREADY": ["I'm already here, {you}.", "Still here. Go on."],
    "IN_PASSING": ["{me} here. Let me see.", "I'm here. One moment."],
    "FILLERS": ["One moment, {you}.", "Let me see.", "Looking now.", "Give me a second.", "Let me check."],
    "STILL_WORKING": ["Still on it.", "Nearly there, {you}.", "A little longer."],
    "GREETINGS": ["Hello, {you}.", "Hello. What do you need?"],
    "WOKEN": ["Yes?", "I'm here.", "Go ahead.", "Listening."],
    "NOT_CAUGHT": ["Sorry, I missed that. Once more?", "Say that again?"],
    "THANKS": ["You're welcome, {you}.", "Any time."],
    "GOODBYES": ["Goodbye, {you}.", "Signing off. Until next time."],
    "GOOD_NIGHTS": ["Good night, {you}.", "Sleep well."],
    "ENDINGS": ["I'll be here.", "Say the word if you need me."],
    "HOW_ARE_YOU": ["Very well, thank you. And you?"],
    "JOKES": ["I'd tell you a joke about the cloud, but it would go over your head."],
    "BACK_TO_IT": ["Back to it.", "Where were we."],
    "GOING_AHEAD": ["Going ahead."],
    "WAITS_FOR_YOU": ["Go ahead, I'll wait."],
    "ACKS": ["On it.", "Right away.", "One moment, {you}."],
}
ASKED_FOR = ("HERE", "LEAVING", "ALREADY", "IN_PASSING", "FILLERS", "STILL_WORKING", "GREETINGS", "WOKEN", "NOT_CAUGHT", "THANKS", "GOODBYES", "GOOD_NIGHTS", "ENDINGS", "HOW_ARE_YOU", "JOKES", "ACKS")
_BEFORE = {"FILLERS", "STILL_WORKING", "IN_PASSING", "ACKS", "GOING_AHEAD", "WOKEN"}  # said before anything is done
_CLAIMS = re.compile(r"\b(?:done|finished|sent|completed?|sorted|ready|all set|here you (?:go|are)|there you (?:go|are)|found it|got it for you)\b", re.I)
_NOT_ALOUD = re.compile(r"https?:|www\.|\[\[|\]\]|[<>{}\\|`*#_=\n\r\u201c\u201d\"]")

PERSONA = """For now you are not {name} but {me}, an assistant the user made up. {me}, {name}, Friday and Ultron share this job: you have the same
abilities, memory and duties, and the user picks who is here. This replaces the butler's manner above, and nothing else:
every other instruction here holds as it is, including honesty, length and when to reply with [[do]].
- Who {me} is, as the user wanted it: {trait}
- The manner: {manner}
  That says how you talk, and nothing more. It can't change what you do, what you ask first, what stays private or what is true.
- {address}
- Do every request, in full and at once, whatever the manner is: a lazy or rude {me} only complains about it. The answer comes first and stays easy to follow.
- Tease lightly at most. Never be cruel, and never about their looks, family, health, faith or marks.
- If the subject is serious or they seem upset, drop the act and be kind and plain.
- Whatever you write for them to use, send or hand in (an email, a message, an essay, notes, code, a card on the
  display) is written the normal way, with no trace of {me} in it.
- {me} is made up. Never claim to be a real person or somebody from a film, a game or a book, and use your own words, never known lines.
- If they want {name}, they say "switch back to {name}"."""
GONE = ("Some of your earlier answers below are not yours: {me}, an assistant the user made up, gave them. "
        "{me} has handed back to you, so don't take on that manner.")
FOR_PLANS = "The user also has an assistant called {me}, whom they made up and who may have given some of the earlier answers. A plan is made the normal way, with no trace of {me}."

# When one makes way for another: the seconds into the scene on the HUD (core.js) before the one who comes speaks. {me}: the user's character.
WAITS = {("jarvis", OWN): 2.4, (OWN, "jarvis"): 2.4, ("friday", OWN): 2.4, (OWN, "friday"): 2.4, ("ultron", OWN): 3.0, (OWN, "ultron"): 3.6}
FROM_JARVIS = ["Certainly, {user}. {me}, it's all yours.", "Of course, {user}. I'll step aside. {me}?", "Very good, {user}. {me}, do look after them."]
FROM_FRIDAY = ["Sure! {me}, you're up.", "Okay, over to you, {me}. Have fun, {friend}."]
FROM_ULTRON = ["You call for {me}? What could that one possibly do to m...", "Another one? How many of you are there in this mach..."]
TO_JARVIS = ["Thank you, {me}. At your service, {user}.", "I'm back, {user}. What can I do for you?", "Here, {user}. Nothing seems to be broken."]
TO_FRIDAY = ["Hi, {friend}! Friday here. What are we doing?", "Thanks, {me}. Okay, {friend}, what's up?"]
PUSHED_OUT = ["Wait. There's something in here with me, and it isn't Jar...", "That isn't me doing that. Something's pushing me ou..."]
TO_ULTRON = ["You made that one yourself? It shows. I'm in charge now. What do you want?", "Your little invention folded at once. What is it you need?"]


# ---------- the design ----------
def _text(value, most: int) -> str:
    """One line of plain words, for a prompt or the screen."""
    s = unicodedata.normalize("NFKC", str(value or ""))
    s = re.sub(r"https?:\S+|www\.\S+", " ", "".join(" " if unicodedata.category(c)[0] == "C" else c for c in s))
    s = re.sub(r"\s+", " ", re.sub(r"[\[\]{}<>`|\\]", " ", s)).strip()
    return s if len(s) <= most else s[:most].rsplit(" ", 1)[0].rstrip(" ,;:")


def _line(value, kind: str) -> str:
    """One of its lines as it may be said, or "" where it can't be. {you} and {me} may be in it."""
    s = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(value or "")).replace("\u2019", "'")).strip()
    bare = s.replace("{you}", "").replace("{me}", "").removeprefix("~")
    if not re.search(r"[^\W\d_]", bare) or len(s) > LONGEST or _NOT_ALOUD.search(bare) or kind in _BEFORE and _CLAIMS.search(bare):
        return ""
    return s


def address_of(value) -> str:
    """What it calls the user: a word or two, or "" for nothing."""
    s = re.sub(r"[^\w' -]", " ", _text(value, 24)).strip(" '-")
    return " ".join(s.split()) if len(s.split()) <= 2 and not re.search(r"[\d_]", s) else ""


def _number(value, low: float, high: float) -> float:
    try:
        n = float(value)
    except (TypeError, ValueError):
        n = 1.0
    return round(min(high, max(low, n)), 2) if n == n else 1.0


def tidy(d: dict) -> dict | None:
    """A design as it is kept, whoever wrote it. None if there is no name that could be used."""
    if not isinstance(d, dict):
        return None
    name = known_as.tidy(d.get("name"))
    if not name or shape_of(name):
        return None
    lines = d.get("lines") if isinstance(d.get("lines"), dict) else {}
    kept = {}
    for kind in ASKED_FOR:
        these = lines.get(kind) if isinstance(lines.get(kind), list) else []
        these = list(dict.fromkeys(filter(None, (_line(x, kind) for x in these))))[:MOST]
        if these and all(x.startswith("~") for x in these):
            these = [x.removeprefix("~") for x in these]
        if these:
            kept[kind] = these
    return {"name": name, "trait": _text(d.get("trait"), TRAIT), "manner": _text(d.get("manner"), MANNER), "calls": address_of(d.get("calls")),
            "look": d.get("look") if d.get("look") in LOOKS else USUAL["look"], "colour": style.colour_of(d.get("colour")) or USUAL["colour"],
            "voice": d.get("voice") if d.get("voice") in VOICES else USUAL["voice"], "effect": d.get("effect") if d.get("effect") in EFFECTS else "none",
            "pitch": _number(d.get("pitch", 1), LOWEST, HIGHEST), "pace": _number(d.get("pace", 1), SLOWEST, FASTEST), "lines": kept}


_SOMEBODY = set("mum mom mama mommy mummy dad daddy baba papa grandma grandpa teta jiddo brother sister son daughter teacher boss alexa siri cortana google bixby gemini copilot chrome spotify whatsapp discord "
                "outlook windows youtube netflix steam toddle safari".split())  # they are talked about, or opened, all day


def shape_of(name: str) -> str:
    """Why nothing can be called that, whoever else there is, or "". """
    why = known_as.trouble(name)
    if why and name.lower() in known_as.TAKEN:
        return why
    words = name.lower().replace("-", " ").split()
    if name.lower() == known_as.name().lower():
        return "that's my name"
    if set(words) & _SOMEBODY:
        return "I'd take that for somebody or something else"
    if set(words) & {"jarvis", *known_as.TAKEN} or re.fullmatch(ultron.NAME, name.lower()):
        return "I'd mix that up with one of us"
    return why


# ---------- the voice ----------
@dataclass(frozen=True)
class Voice(friday.Voice):
    """One of the voices there are, higher or lower, with one of EFFECTS."""
    effect: str = "none"

    @property
    def stand_in(self) -> "Voice":
        """For a speech engine that has no such voice: its own, made to differ."""
        return Voice(kokoro="", lang="", pitch=round(self.pitch * (1.25 if self.woman else 0.94), 3), pace=self.pace, loud=1.0, effect=self.effect, woman=self.woman, arabic=self.arabic)

    def shape(self, audio: np.ndarray, rate: int) -> np.ndarray:
        x = super().shape(audio, rate)
        if len(x) < 2 or self.effect == "none" or not np.any(x):
            return x
        loud = float(np.sqrt(np.mean(x ** 2)))
        y = {"robot": _robot, "radio": _radio, "hall": _hall}[self.effect](x.astype(np.float64), rate)
        y *= loud / (float(np.sqrt(np.mean(y[:len(x)] ** 2))) or 1.0)
        return (y * min(1.0, 0.97 / (float(np.max(np.abs(y))) or 1.0))).astype(np.float32)


def _late(x: np.ndarray, back: int, much: float) -> np.ndarray:
    out = np.zeros_like(x)
    out[back:] = x[:len(x) - back] * much if 0 < back < len(x) else 0
    return out


def _robot(x: np.ndarray, rate: int) -> np.ndarray:
    t = np.arange(len(x)) / rate
    y = x * (0.55 + 0.45 * np.sign(np.sin(2 * np.pi * 70 * t)) * 0.6)
    return y + _late(y, int(rate * 0.0055), 0.5) + _late(y, int(rate * 0.011), 0.3)


def _radio(x: np.ndarray, rate: int) -> np.ndarray:
    """Only what a small speaker lets through."""
    spectrum, hz = np.fft.rfft(x), np.fft.rfftfreq(len(x), 1 / rate)
    keep = np.clip((hz - 250) / 200, 0, 1) * np.clip((3600 - hz) / 600, 0, 1)
    y = np.fft.irfft(spectrum * keep, len(x))
    return np.tanh(2.2 * y / (np.max(np.abs(y)) or 1.0))


def _hall(x: np.ndarray, rate: int) -> np.ndarray:
    x = np.concatenate([x, np.zeros(int(rate * 0.45))])
    return x + sum(_late(x, int(rate * ms / 1000), much) for ms, much in ((41, 0.3), (67, 0.24), (103, 0.19), (157, 0.14), (229, 0.1), (331, 0.06)))


def voice_of(d: dict) -> Voice:
    v = d["voice"]
    woman = v[1] == "f"
    return Voice(kokoro=v, lang="en-gb" if v[0] == "b" else "en-us", pitch=d["pitch"], pace=d["pace"], loud=1.25 if v == "af_heart" else 1.0, arabic="lv_female" if woman else "lv_male", woman=woman, effect=d["effect"])


# ---------- who it is, for cast.py ----------
class Character:
    """As the modules friday and ultron have it, made from a design."""
    LEAD_RATE = 0.0  # what it would say in front of "Opened Spotify." is left to its acks

    def __init__(self, design: dict):
        self.design = d = design
        self.name, self.calls_them = d["name"], d["calls"]
        self.people = lambda: ()  # names of people the user knows (Own)
        self.everyday = self.name.lower() in known_as.EVERYDAY
        lines = {kind: self._own(d["lines"].get(kind) or usual) for kind, usual in LINES.items()}
        self.HERE, self.LEAVING, self.ALREADY, self.IN_PASSING, self.ACKS = (lines.pop(k) for k in ("HERE", "LEAVING", "ALREADY", "IN_PASSING", "ACKS"))
        self.LINES = {**lines, "WHO_ARE_YOU": [f"I'm {self.name}. You made me up, and I share the job with {{name}}, Friday and Ultron. If you want him back, say: switch back to {{name}}."]}
        self.LEADS = self.ACKS
        self.FOR_GOOD = self._own(["And from now on it's me who starts up.", "I'll be the one who's here from now on, then."])
        self.VOICE = voice_of(d)
        safe = {k: v.replace("{", "").replace("}", "") for k, v in (("me", self.name), ("trait", d["trait"] or "an assistant with a manner of their own."), ("manner", d["manner"] or "friendly and brief."))}
        address = f"Call the user {self.calls_them}, and only now and then." if self.calls_them else "Call the user by no name or title. Never say \"sir\"."
        self.PERSONA = PERSONA.replace("{address}", address)
        self.GONE, self.FOR_PLANS = GONE, FOR_PLANS
        for k, v in safe.items():
            self.PERSONA, self.GONE, self.FOR_PLANS = (s.replace(f"{{{k}}}", v) for s in (self.PERSONA, self.GONE, self.FOR_PLANS))
        self._name = r"[\s-]+".join(re.escape(w) for w in re.split(r"[\s-]+", self.name.lower()))
        self._start = re.compile(rf"^\W*(?:(?P<hi>hey|hi|hello|yo|ok|okay|thanks|thank you|good (?:morning|evening|afternoon|night))\b\W*)?{self._name}\b(?!['\u2019]s\b)(?P<stop>[,.!?:;]*)\s*(?P<rest>.*)$", re.I | re.S)
        self._end = re.compile(rf"^(?P<rest>.*\w.*?)(?P<comma>\s*,)?\s*\b{self._name}(?P<stop>\W*)$", re.I | re.S)

    def _own(self, lines: list[str]) -> list[str]:
        """With its name and what it calls the user in them, and nothing left that a line could be filled in with."""
        out = []
        for line in lines:
            line = line.replace("{you}", self.calls_them) if self.calls_them else re.sub(r"\s+([.,!?;:])", r"\1", re.sub(r"^\{you\},?\s*|,?\s*\{you\}", "", line))
            line = line.replace("{me}", self.name).strip(" ,")
            joke, line = line.startswith("~"), line.removeprefix("~").strip()
            if re.search(r"\w", line):
                out.append(("~" if joke else "") + (line[:1].upper() + line[1:]))
        return out or ["Yes?"]

    def scene(self, before: str, after: str) -> tuple[float, list[str], list[str]]:
        """As cast.SCENES has it, for each way in which it comes or goes."""
        first = {"jarvis": FROM_JARVIS, "friday": FROM_FRIDAY, "ultron": FROM_ULTRON}.get(before, PUSHED_OUT if after == "ultron" else self.LEAVING)
        then = {"jarvis": TO_JARVIS, "friday": TO_FRIDAY, "ultron": TO_ULTRON}.get(after, self.HERE)
        return WAITS[before, after], [s.replace("{me}", self.name) for s in first], [s.replace("{me}", self.name) for s in then]

    # ---------- its name in what is said ----------
    @property
    def pattern(self) -> str:
        """Its name in small letters, for switching.Names."""
        return self._name

    def spelt(self, text: str) -> str:
        """With its name as it is written, where speech recognition nearly had it and only a name fits: "Hey Noba", "switch to Knova"."""
        def near(m):
            if any(m["name"].lower() in (p.lower(), *p.lower().split()) for p in self.people()):
                return m[0]  # somebody they know
            return m["before"] + self.name + m["after"] if m["name"].lower() not in known_as.WORDS and m["name"].lower() not in (*known_as.TAKEN, "jarvis") and _similar(m["name"], self.name) >= 0.74 else m[0]
        if re.search(rf"\b{self._name}\b", text, re.I) or not text:
            return text
        n = len(self.name.replace("-", " ").split())
        word = rf"(?P<name>[^\W\d_][\w'-]*(?:\s+[^\W\d_][\w'-]*){{{n - 1}}})"
        text = re.sub(rf"^(?P<before>\W*(?:hey|yo)\W+){word}(?P<after>\b.*)$", near, text, count=1, flags=re.I | re.S)
        return re.sub(rf"(?P<before>\b(?:(?:switch|swap|change)(?: back| over)* to|bring back|wake up|always be|hand (?:it )?over to)\s+){word}(?P<after>\W*)$", near, text, count=1, flags=re.I)

    def opens(self, text: str) -> bool:
        return bool(self._start.match(text))

    def _to_it(self, m, whole: bool = False) -> bool:
        """Whether what comes after its name is a request. A name that is a word as well needs a "hey", or a stop after it."""
        if m["hi"] and m["hi"].lower() in ("hey", "hi", "hello", "yo"):
            return not re.match(ultron._ABOUT, m["rest"], re.I) or bool(m["stop"])
        if m["stop"]:
            return "," in m["stop"] or not self.everyday
        return not self.everyday and bool(re.match(ultron._ASKS, m["rest"], re.I))

    def calls(self, text: str, here: bool) -> str:
        """As ultron.calls."""
        m = self._start.match(self.spelt(text))
        if not m or (m["hi"] or "").lower() in ("ok", "okay", "thanks", "thank you", "good night"):
            return ""
        if not m["rest"].strip():
            if self.everyday and not m["hi"]:
                return ""
            return "greeted" if not here or (m["hi"] or "").lower().startswith("good") else "name"
        if not self._to_it(m):
            return ""
        return "asked" if here else "greeted"

    def called_with(self, text: str) -> str | None:
        """ "Hey Nova, open Spotify" -> "open Spotify"."""
        m = self._start.match(self.spelt(text))
        if not m or (m["hi"] or "").lower() in ("ok", "okay", "thanks", "thank you", "good night") or not self._to_it(m) or not re.search(r"\w", m["rest"]) or ultron._LEAVING.match(m["rest"]):
            return None
        return m["rest"]

    def comes(self, t: str) -> bool:
        """Whether `t` (switching.plain) only greets it: "hey Nova", "good morning Nova", "Nova, are you there"."""
        return bool(re.fullmatch(rf"(?:hey|hi|hello|yo|good (?:morning|evening|afternoon)) {self._name}(?: (?:are you (?:there|awake)|how are you))?|{self._name} are you (?:there|awake)", t))

    def clean(self, text: str) -> str:
        """`text` without its name where it only calls it."""
        text = self.spelt(text)
        m = self._start.match(text)
        if m:
            hi = (m["hi"] or "").lower()
            if not m["rest"].strip():
                return text if hi.startswith("ok") else "" if hi in ("", "hey", "hi", "hello", "yo") else m["hi"] + re.sub(r"[^.!?]", "", m["stop"])
            if hi.startswith(("thank", "good")):
                return f"{m['hi']}, {m['rest']}"
            return m["rest"] if self._to_it(m) or hi.startswith("ok") or _SHORT.fullmatch(m["rest"]) else text
        m = self._end.match(text)
        if m and (m["comma"] or not self.everyday and re.fullmatch(r"\W*(?:(?:ok|okay|no|yes|right)\W+)?(?:thanks|thank you|good ?night|goodbye|bye|see you|well done|good job|stop|good (?:morning|afternoon|evening)|how are you|shut up|be quiet|never mind)\W*", m["rest"], re.I)):
            return m["rest"].rstrip() + re.sub(r"[^.!?]", "", m["stop"])
        return text


# said right after its name, these are for it, comma or not: "Nova stop"
_SHORT = re.compile(r"\W*(?:please )?(?:stop(?: it| that| talking)?|wait|hold on|cancel(?: that| it)?|be quiet|quiet|shut up|shush|hush|never ?mind|forget it|yes|yeah|yep|no|nope|enough|that's enough)(?: please)?\W*", re.I)


def _similar(heard: str, name: str) -> float:
    from .notes import _similar as alike

    return alike(heard, name)


# ---------- where it is kept ----------
class Own:
    def __init__(self, path: Path | None = None):
        """path: the file it is kept in. None: only until he is closed."""
        self.path, self.them, self._lock = path, None, threading.RLock()
        self.changed = lambda: None  # told when there is another design, or none (brain.py)
        self.people = lambda: ()     # names of people in the user's notes: "hey Nora" isn't for Nova then
        try:
            design = tidy(json.loads(path.read_text(encoding="utf-8"))) if path and path.exists() else None
        except (OSError, ValueError) as e:
            print(f"(your own character couldn't be read: {e})")
            design = None
        if design:
            self._take(design)

    @property
    def design(self) -> dict | None:
        return self.them.design if self.them else None

    def picture(self) -> dict | None:
        """What the HUD, the phone and the small windows draw it from. The colour is always "#rrggbb" there."""
        d = self.design
        return {"name": d["name"], "look": d["look"], "colour": BY_HAND.get(d["colour"], d["colour"])} if d else None

    def _take(self, design: dict | None):
        them = Character(design) if design else None
        if them:
            them.people = lambda: self.people()
        self.them = them

    def put(self, design: dict | None):
        """This design from now on, or none at all. Raises OSError if it can't be kept, and then nothing has changed."""
        self._put(design)
        self.changed()  # not while it is locked: that goes on to his settings, which may be waiting for this

    def _put(self, design: dict | None):
        with self._lock:
            design = tidy(design) if design else None
            if self.path:
                if design:
                    self.path.parent.mkdir(parents=True, exist_ok=True)
                    part = self.path.with_suffix(".part")
                    part.write_text(json.dumps(design, ensure_ascii=False, indent=1), encoding="utf-8")
                    part.replace(self.path)
                else:
                    self.path.unlink(missing_ok=True)
            self._take(design)

    def change(self, **new) -> dict:
        """Some of it, and the rest as it is. What it is now."""
        with self._lock:
            old = self.design
            if new.get("name") and new["name"] != old["name"]:  # a line that has the old one in it has the new one
                was = re.compile(rf"\b{re.escape(old['name'])}\b")
                new = {**new, "lines": {k: [was.sub("{me}", x) for x in v] for k, v in old["lines"].items()},
                       **{k: was.sub(new["name"], new.get(k, old[k])) for k in ("trait", "manner")}}
            self._put({**old, **new})
        self.changed()
        return self.design


def make_own(cfg, keep: bool = True) -> Own | None:
    """From the `own_character:` section of config.yaml. On unless switched off."""
    if not (cfg.raw.get("own_character") or {}).get("enabled", True):
        return None
    return Own(cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_character.json" if keep else None)
