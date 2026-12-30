"""How the user sounds, and how he talks to them because of it: quick when they are in a hurry, lighter when they are taking it easy,
calm when they are fed up, and quieter late at night.

It is worked out on this computer, with no model and no waiting (about a millisecond):
- from what they say: "quickly", "I'm late", "haha", "no rush", "ugh, not again";
- from how fast they say it, against how fast they usually talk. That takes a while to know (KNOWN requests), and one quick sentence
  among calm ones has to stand out more than several in a row;
- from the clock: the quiet hours of the settings page (headsup.quiet_from and quiet_until).

It only changes how he talks: his pace and loudness, how long an answer is, and whether there is a joke in it. It never reaches the
planner, so what he does and when he asks first stay the same. Nor does it touch what he writes for the user, or what he brings up by
himself: an alarm has to be heard (as_usual).

He never mentions it by himself. "How do I sound?" tells what he makes of it and why, "stop reading my mood" ends it.
Kept in workspace/.jarvis_mood.json: how fast and how loud they usually talk, as averages. No sound and no words.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import numpy as np

from .personality import normalize

RATE = 16000
KNOWN = 15                 # sentences before he knows how the user usually talks
KEEP = 60                  # about how many of the last ones the average is of
SECONDS, SYLLABLES = 0.8, 6  # shorter than this says nothing about how fast someone talks
ALONE, IN_A_ROW = 2.4, 1.5  # how far from their usual pace one sentence must be, and the last few together, in spreads
LATELY = 3                 # those few
NARROWEST = {"pace": 0.35, "level": 2.0}  # the least they are taken to vary by: syllables a second, and decibels
TOGETHER = 180.0           # seconds: sentences further apart aren't one mood
LASTS = {"words": 600.0, "voice": 240.0}  # how long a mood holds with nothing new to go on
LOUD = 1.5                 # talking up this much at night, they want to hear him
SOFTER = 0.55              # his loudness late at night: about 5 decibels less
PACES = {"rushed": 1.08, "relaxed": 0.97, "tense": 0.96}
LIGHTER = 2.5              # times as many jokes when they are at ease

_VERY = r"(?:(?:so|really|very|just|a bit|a little|kind of|kinda|pretty|super|too|actually|already|running|getting|honestly|feeling|in|bloody|fucking) )*"
_SIGNS = (  # the first that fits counts
    ("relaxed", re.compile(r"\b(?:no (?:rush|hurry)|(?:not|never) in (?:a|any) (?:rush|hurry)|take your time|whenever you(?:'re| are) ready)\b")),
    ("fine", re.compile(rf"\bi(?:'m| am) (?:(?:fine|okay|ok|all right|alright)\b|(?:not|no longer) {_VERY}(?:stressed|angry|annoyed|upset|sad|late|rushed|tired|mad|tense)\b)")),
    ("tense", re.compile(rf"\bi(?:'m| am| feel) {_VERY}(?:stressed|overwhelmed|exhausted|fed up|frustrated|upset|annoyed|angry|furious|pissed|panicking|freaking out|burnt out|sad|anxious|worried|tired|done with this|losing it)\b|"
                         r"\b(?:ugh+|argh+|wtf|ffs|for (?:god's|goodness|heaven's|fuck's|crying out) sake|what the (?:hell|heck|fuck)|god ?damn(?:it)?|damn it)\b|"
                         r"\bthis is (?:so |really |just |getting )*(?:annoying|frustrating|ridiculous|driving me (?:crazy|mad|insane))\b|\bi (?:can't|cannot) (?:do|take|deal with|handle|stand) this\b|\bnot again\b")),
    ("rushed", re.compile(rf"\b(?:hurry(?: up)?|asap|as (?:fast|quick|quickly|soon) as (?:you can|possible)|make it (?:quick|fast|short)|be (?:quick|fast|brief)|real quick|quick question|(?:in|got) (?:a|such a) (?:rush|hurry)|"
                          rf"i(?:'m| am) {_VERY}late|(?:i )?(?:have|need|got|gotta|i've got)(?: to)? (?:go|run|leave|dash) (?:now|in|soon|right now)|gotta (?:go|run|dash)|"
                          r"(?:don't have|have no|haven't got|no) (?:much )?time(?: for (?:this|that|it))?$|short version|just the answer|just tell me)\b|^(?:quick|quickly)\b|\bquickly$")),
    ("relaxed", re.compile(rf"\b(?:(?:ha){{2,}}h?|(?:he){{2,}}|lol|lmao|chilling|just chillin|hanging out|i(?:'m| am) {_VERY}(?:bored|relaxed|happy|in a good mood)|guess what|what's up|entertain me|"
                           r"let's (?:chat|talk|hang out|have a chat)|tell me (?:a joke|something (?:fun|funny|interesting|cool))|good news)\b")),
)
# What is meant for someone else, or to be looked for, says nothing about the user: "tell Omar I'm late", "play Not Again".
_NOT_THEIRS = re.compile(r"\b(?:tell|text|message|email|e mail|mail|write|reply|send|translate|remind|note|search|google|play|queue|say|ask|draft|post|put|add|call|read|find|open|spell|define|what does|who (?:sings|said|wrote)) (?!me\b|us\b|quickly\b)\w+|\bremind me\b|\bset (?:a|an|my) (?:reminder|alarm)\b")
_HURRY_FIRST = re.compile(r"^(?:quick|quickly|hurry(?: up)?)\b")

_ME = r"(?:my mood|how i (?:sound|feel|talk)|how i'm (?:feeling|talking))"
_OFF = re.compile(rf"(?:stop|quit) (?:reading|checking|watching|guessing|judging|following|noticing|listening (?:for|to)) {_ME}|(?:don't|do not|never) (?:read|check|guess|judge|follow|notice) {_ME}|"
                  r"(?:turn|switch) (?:off )?(?:the )?mood(?: reading)?(?: off)?|(?:turn|switch) off (?:the )?mood(?: reading)?|mood(?: reading)? off")
_ON = re.compile(rf"(?:start |go back to |begin )?(?:read|reading|check|checking|notice|noticing|follow|following) {_ME}(?: again)?|(?:turn|switch) (?:the )?mood(?: reading)? (?:back )?on|"
                 r"(?:turn|switch) (?:back )?on (?:the )?mood(?: reading)?|mood(?: reading)? on")
_ASKS = re.compile(r"(?:how do i (?:sound|seem)|what(?:'s| is) my mood|what mood am i in|(?:can|do) you (?:read|tell|know) my mood|do i (?:sound|seem) (?:rushed|stressed|tired|relaxed|angry|annoyed|happy|tense|in a hurry)|"
                   r"why are you (?:being |talking |speaking |so )*(?:quiet|quietly|short|brief|fast|quick|soft|softly|slow|slowly|serious))(?: (?:to you|today|tonight|now|right now|with me))?")
_NIGHT_OFF = re.compile(r"(?:(?:don't|do not|stop) (?:being|be|get|getting|talk|talking|speak|speaking|go|going) (?:so )?(?:quiet|quieter|quietly|softly|softer)|(?:talk|speak) (?:normally|at your normal volume|as loud as usual)) (?:at night|late at night|in the evening)")
_NIGHT_ON = re.compile(r"(?:be|get|talk|speak|go) (?:quiet|quieter|quietly|softly|softer|more quietly) (?:late )?at night")

_ABOUT = {
    "rushed": "The user sounds in a hurry. Give the bare answer in one short sentence, with no remark, and no suggestion unless going without it would cost them.",
    "relaxed": "The user sounds relaxed and in a mood to talk. Let the briefing manner go a little: easy, warm and conversational, as with an old friend, though no longer than usual.",
    "tense": "The user sounds stressed or fed up. Be calm, plain and kind, with no jokes, and get straight to what helps. If they speak of how they feel, answer that first.",
}
_NIGHT = "It is late at night where the user is. Keep it low-key and short."
_ONLY_MANNER = ("That is only about how you speak to them now. It changes nothing about what you do, how careful you are or what you write for them, "
                "and if they ask for detail they get what they would have got anyway. Never mention it, or tell them how they sound.")
_CALLED = {"rushed": "in a hurry", "relaxed": "relaxed", "tense": "a little tense"}


# ---------- what is in the sound ----------
def syllables(words: str) -> int:
    """About how many there are in English. Digits are said as words."""
    words = words.lower()
    n = sum(max(1, len(re.findall(r"[aeiouy]+", w)) - (w.endswith("e") and not w.endswith(("le", "ee")) and len(w) > 3)) for w in re.findall(r"[a-z']*[a-z][a-z']*", words))
    return n + round(1.5 * len(re.findall(r"\d", words)))


def measure(audio, words: str) -> tuple[float, float] | None:
    """How fast (syllables a second, pauses left out) and how loud (decibels) this was said. None if there is too little of it."""
    from .my_voice import speech

    count = syllables(words)
    if count < SYLLABLES:
        return None
    said = speech(np.asarray(audio, np.float32))
    seconds = len(said) / RATE
    if seconds < SECONDS:
        return None
    pace = count / seconds
    if not 1.5 < pace < 11:  # words that weren't in the sound, or music
        return None
    return pace, 20 * float(np.log10(max(1e-5, np.sqrt(float((said ** 2).mean())))))


class Usual:
    """An average that slowly follows the user, and how much they vary around it."""

    def __init__(self, narrowest: float, n: int = 0, mean: float = 0.0, var: float = 0.0):
        self.narrowest, self.n, self.mean, self.var = narrowest, int(n), float(mean), float(var)

    def off(self, x: float) -> float:
        """How many spreads x is from it. 0 while it isn't known yet."""
        return 0.0 if self.n < KNOWN else (x - self.mean) / max(self.narrowest, self.var ** 0.5)

    def learn(self, x: float):
        if self.n >= KNOWN:  # one odd sentence doesn't drag it along
            reach = 3 * max(self.narrowest, self.var ** 0.5)
            x = min(self.mean + reach, max(self.mean - reach, x))
        self.n = min(self.n + 1, KEEP)
        d = x - self.mean
        self.mean += d / self.n
        self.var += (d * (x - self.mean) - self.var) / self.n


# ---------- what is in the words ----------
def sign(text: str) -> str:
    """The mood the user's words speak of: rushed, relaxed, tense, "fine" if they say it is none of that, or ""."""
    t = normalize(text.replace("’", "'"))
    if _HURRY_FIRST.match(t):
        return "rushed"
    if _NOT_THEIRS.search(t):
        return ""
    return next((mood for mood, p in _SIGNS if p.search(t)), "")


class Moods:
    def __init__(self, cfg, path: Path | None = None, *, clock=time.time, now=datetime.now):
        """path: where the averages are kept. None: nowhere (tests, one question from the command line)."""
        self.cfg, self.path, self.clock, self.now = cfg, path and Path(path), clock, now
        self.user = str(cfg.raw.get("user_name", "sir"))
        self.settings = None  # a Settings, which keeps the switches. Set by Brain
        self._lock = threading.Lock()
        self._usual = 0       # how many parts of him are saying something that has nothing to do with the user's mood
        self.mood, self.why, self._until = "", "", 0.0
        self._last: list[tuple[float, float]] = []  # (when, how far from their usual pace)
        self._loud = (-1e9, 0.0)
        self.pace, self.level = Usual(NARROWEST["pace"]), Usual(NARROWEST["level"])
        self._load()

    # ---------- the switches, on the settings page too ----------
    def _set_to(self, name: str) -> bool:
        return bool((self.cfg.raw.get("mood") or {}).get(name, True))

    @property
    def on(self) -> bool:
        return self._set_to("enabled")

    def _night(self) -> bool:
        if not self.on or not self._set_to("quiet_at_night"):
            return False
        hours = self.cfg.raw.get("headsup") or {}
        try:
            a, b = (datetime.strptime(str(hours.get(k, usual)), "%H:%M").time() for k, usual in (("quiet_from", "23:00"), ("quiet_until", "07:00")))
        except ValueError:
            return False
        t = self.now().time()
        return a <= t < b if a <= b else t >= a or t < b

    # ---------- taking it in ----------
    def listen(self, audio, words: str):
        """What was just said by voice, as it was heard. hear() comes next."""
        if not self.on:
            return
        try:
            got = measure(audio, words)
        except Exception as e:  # never a reason not to answer
            print(f"[mood] {e.__class__.__name__}: {e}")
            return
        if not got:
            return
        with self._lock:
            now, (pace, level) = self.clock(), got
            self._last = [(at, off) for at, off in self._last if now - at < TOGETHER][-(LATELY - 1):] + [(now, self.pace.off(pace))]
            self._loud = (now, self.level.off(level))
            self.pace.learn(pace)
            self.level.learn(level)
            self._save()
            offs = [off for _, off in self._last]
            together = sum(offs) / len(offs) if len(offs) == LATELY else 0.0
            if offs[-1] >= ALONE or together >= IN_A_ROW and offs[-1] > 0:
                self._take("rushed", "voice")
            elif together <= -IN_A_ROW and offs[-1] < 0:
                self._take("relaxed", "voice")
            elif self.why == "voice" and self.mood == ("rushed" if offs[-1] <= 0 else "relaxed"):
                self.mood = ""  # back to how they usually talk

    def hear(self, text: str) -> tuple:
        """What the user asks, said or typed. Their words count for more than how fast they came. Returns how it was before, for take_back."""
        with self._lock:
            was = self.mood, self.why, self._until
            found = sign(text) if self.on else ""
            if found:
                self._take("" if found == "fine" else found, "words")
        return was

    def take_back(self, was: tuple):
        """That was said to someone else after all."""
        with self._lock:
            self.mood, self.why, self._until = was

    def _take(self, mood: str, why: str):
        now = self.clock()
        if why == "voice" and self.why == "words" and self.mood != mood and now < self._until:
            return
        self.mood, self.why, self._until = mood, why, now + LASTS[why]

    # ---------- what it comes to ----------
    @contextmanager
    def as_usual(self):
        """While he says what he brings up by himself, such as an alarm."""
        with self._lock:
            self._usual += 1
        try:
            yield
        finally:
            with self._lock:
                self._usual -= 1

    @property
    def current(self) -> str:
        """rushed, relaxed, tense or ""."""
        return self.mood if self.on and not self._usual and self.clock() < self._until else ""

    @property
    def quiet(self) -> bool:
        """Whether he keeps his voice down: it is late, and the user isn't talking up themselves."""
        at, off = self._loud
        return not self._usual and self._night() and not (off >= LOUD and self.clock() - at < TOGETHER)

    @property
    def short(self) -> bool:
        return self.current == "rushed"

    def manner(self) -> tuple[float, float]:
        """(pace, loudness) of his next sentence, 1 being as usual."""
        return PACES.get(self.current, 1.0), SOFTER if self.quiet else 1.0

    def humour(self, usual: float) -> float:
        """How often he jokes, from how often he usually does. Never at all stays never."""
        mood = self.current
        return 0.0 if mood in ("rushed", "tense") else min(1.0, usual * LIGHTER) if mood == "relaxed" else usual

    def about(self, brief: bool = False, own_tone: bool = False) -> str:
        """For the prompt of an answer. brief: they are in a game, so it is short already. own_tone: Friday or Ultron, who aren't told to be warmer."""
        mood = self.current
        if mood == "relaxed" and (brief or own_tone):
            mood = ""
        lines = [_ABOUT[mood]] if mood else []
        if self.quiet and not brief:
            lines.append(_NIGHT)
        return " ".join([*lines, _ONLY_MANNER]) if lines else ""

    # ---------- by voice ----------
    def handle(self, text: str) -> str | None:
        """What he says if `text` switches this or asks about it, else None."""
        t = re.sub(r"^(?:(?:so|and|ok|okay|hey|please|jarvis|can you|could you|now) )+|(?: (?:please|now|jarvis|from now on|any ?more))+$", "", normalize(text.replace("’", "'")))
        if _ASKS.fullmatch(t):
            return self._status()
        if _OFF.fullmatch(t):
            return self._switch("enabled", False, f"Very good, {self.user}. I'll talk the same whatever your mood. Say “read my mood” to have it back.")
        if _ON.fullmatch(t):
            return self._switch("enabled", True, f"I will, {self.user}. Quick when you're rushed, lighter when you're not, and quieter late at night.")
        if _NIGHT_OFF.fullmatch(t):
            return self._switch("quiet_at_night", False, f"My usual voice at night too, then, {self.user}.")
        if _NIGHT_ON.fullmatch(t):
            if not self.on:
                self._switch("enabled", True, "")
            return self._switch("quiet_at_night", True, f"I'll keep my voice down late at night, {self.user}.")
        return None

    def _switch(self, name: str, on: bool, said: str) -> str:
        if self.settings is not None:
            done = self.settings.change(f"mood.{name}", on)
            if not done["ok"]:
                return f"I couldn't change that, {self.user}. {done['why']}"
        else:
            self.cfg.raw.setdefault("mood", {})[name] = on
        self.mood = ""
        return said

    def _status(self) -> str:
        if not self.on:
            return f"I'm not reading your mood, {self.user}. Say “read my mood” if you'd like me to."
        late = " It's late, so I'm keeping my voice down." if self.quiet else ""
        mood = self.current
        if mood:
            why = "from what you said" if self.why == "words" else "as you're talking faster than you usually do" if mood == "rushed" else "as you're talking slower than you usually do"
            return f"You sound {_CALLED[mood]}, {self.user}, {why}.{late}"
        learning = "" if self.pace.n >= KNOWN else " I'm still learning how fast you usually talk, so I only have your words to go by."
        return f"Much as usual, {self.user}.{late}{learning}"

    # ---------- the averages ----------
    def _load(self):
        try:
            kept = json.loads(self.path.read_text(encoding="utf-8")) if self.path and self.path.exists() else {}
            self.pace, self.level = (Usual(NARROWEST[k], *map(float, kept.get(k) or ())) for k in ("pace", "level"))
        except (OSError, ValueError, TypeError, AttributeError) as e:
            print(f"[mood] starting afresh ({e.__class__.__name__})")

    def _save(self):
        if not self.path:
            return
        try:
            new = self.path.with_suffix(".new")
            new.write_text(json.dumps({k: [u.n, round(u.mean, 3), round(u.var, 3)] for k, u in (("pace", self.pace), ("level", self.level))}), encoding="utf-8")
            os.replace(new, self.path)
        except OSError as e:
            print(f"[mood] couldn't save ({e.__class__.__name__})")

    def forget(self):
        """How the user usually talks. It is learned again, unless this is switched off."""
        with self._lock:
            self.pace, self.level = Usual(NARROWEST["pace"]), Usual(NARROWEST["level"])
            self._last, self._loud, self.mood = [], (-1e9, 0.0), ""
            if self.path:
                self.path.unlink(missing_ok=True)


def make_moods(cfg, keep: bool = True) -> Moods:
    return Moods(cfg, cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_mood.json" if keep else None)


_CURSES = re.compile(r"(?:fuck\w*|motherfuck\w*|shit\w*|bullshit|(?:god)?dam(?:n|mit|nit)|god(?:'?s)?|gosh|jesus|christ|omg|omfg|ffs|wtf|hell|heck|crap|argh+|ugh+|bruh|goodness)", re.I)
_AROUND = set("oh my holy for what the a are you your you're youre is this that it so kidding joking me sake bloody actual actually literally seriously really man bro dude mate sir jarvis come on just why of piece useless stupid idiot dumb wow and pete's heaven's".split())


def only_cursing(text: str) -> bool:
    """ "Oh my god", "for fuck's sake, Jarvis": annoyed, and nothing asked for."""
    said = re.findall(r"[a-z']+", text.lower().replace("\u2019", "'"))
    curse = lambda w: _CURSES.fullmatch(w.removesuffix("'s"))
    return 0 < len(said) <= 9 and any(map(curse, said)) and all(w in _AROUND or curse(w) for w in said)
