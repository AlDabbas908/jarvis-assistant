"""Recording a voice for him: "record a voice for you". He shows a few lines, the user reads them aloud, and from then on he speaks in
that voice (recorded_voice.py). "Use your usual voice" goes back, "use my recorded voice" returns to it, "delete my recorded voice" is
the end of it.

Nobody's voice may be taken without them, so there is one way in: his own microphone, now. No file is ever read, nothing that comes from
the phone or the other computer counts, and the lines are picked at random, so that a recording of someone can't have been made ready.
The first of them says that it is their own voice and that he may have it. All have to be read as they are, by one and the same person.
"""
from __future__ import annotations

import random
import re
import threading
import time
from difflib import SequenceMatcher

import numpy as np

from . import known_as
from .arabic_voice import GivenUp
from .personality import normalize
from .recorded_voice import HEARD_AT, NAME, SIZE, cannot, installed

CONSENT = ("This is my own voice, and I am happy for you to speak in it from now on.",
           "You may speak in this voice from today, because it is mine and I am giving it to you.",
           "I am reading this myself, in my own voice, and you have my permission to use it.")
LINES = (
    "The harbour was quiet that morning, except for a few gulls and the slow knock of boats against the wall.",
    "If you leave before eight, you should miss the worst of the traffic and still have time for a coffee.",
    "She opened the old wooden box, and inside it she found three letters and a very small brass key.",
    "Could you check whether the lights are still on upstairs? I thought I heard somebody moving about.",
    "We planned to walk along the river, but it rained so hard that we watched a film at home instead.",
    "There are five new messages, two of them from your brother, and one that really shouldn't wait.",
    "The train was twenty minutes late, which gave us just enough time to finish our game of chess.",
    "What a wonderful idea! Let's try it tomorrow, before anyone has the chance to change their mind.",
    "Most people think the desert is empty, yet at night it is full of small and very busy animals.",
    "He put the kettle on, looked out of the window, and wondered where the whole afternoon had gone.",
    "Turn left after the bridge, go past the bakery, and you will see the house with the yellow door.",
    "I usually measure everything twice, because fixing a mistake takes far longer than avoiding it.",
    "The youngest of the three pilots smiled, took a deep breath, and pushed the engines to full power.",
    "Nothing in the garden had been touched for years, and somehow that made it even more beautiful.",
)
COUNT = 5              # lines read, with the first: about 25 seconds
LIKE_THE_LINE = 0.72   # how much of a line has to have been heard as it is
SAME_VOICE = 0.35      # how alike two lines' voiceprints are, if one person read them (my_voice.py: about 0.1 for two people)
TRIES = 3              # at one line, before he shows another
COSTS = "about 2 gigabytes of memory for as long as it's my voice"
GIVE_UP = 9            # lines that didn't count, in all
WAITS = 20.0           # seconds he listens for a line
ASKED_FOR = 180.0      # seconds "shall I begin?" stands

_HIS = r"(?:for (?:you|him|jarvis)(?: to (?:use|speak (?:in|with)|have))?|as (?:yours|your (?:own )?voice)|to (?:be|use as) your (?:own )?voice)"
_START = re.compile(rf"(?:(?:can|could|may) i |(?:i want|i'd like|i would like) to |i wanna |let me |let's |help me |(?:can|could) you )?"
                    rf"(?:(?:record|make|give you|create|set up) (?:you )?(?:a|a new|another|my|my own|a custom|your new) (?:own )?voice(?: again)?(?: {_HIS})|"
                    rf"record (?:you )?(?:a (?:new |custom )?|your new )voice(?: again)?|(?:record|redo) my recorded voice(?: again)?|record my (?:own )?voice(?: again)?|(?:give|lend) you my (?:own )?voice|"
                    rf"(?:clone|copy|mimic|imitate) my (?:own )?voice(?: {_HIS})?|(?:sound|speak|talk) (?:just |exactly )?like me|make your voice (?:mine|sound like (?:me|mine)))")
_USE = re.compile(r"(?:(?:can|could) you |i want you to )?(?:(?:use|take|take on|have|switch to|go back to|change (?:your voice )?(?:back )?to|speak (?:to me )?(?:in|with)|talk (?:to me )?(?:in|with)|answer (?:me )?in) "
                  r"(?:my (?:own )?(?:recorded )?voice|the (?:voice (?:that )?i (?:recorded|made|gave you)|recorded voice)|my recording)|(?:change|switch|set) your voice (?:back )?(?:to|into) (?:mine|my (?:own )?(?:recorded )?voice|my recording|the recorded (?:one|voice)))"
                  r"(?: (?:as|for|instead of) (?:yours|your (?:own )?voice))?")
_DROP = re.compile(r"(?:delete|forget|remove|erase|get rid of|throw away) (?:(?:my|your) recorded voice|the (?:recorded voice|voice (?:that )?i (?:recorded|made|gave you)|copy of my voice|recording of my voice)|(?:the |my )voice recording)(?: (?:from|off) (?:this|the|my) (?:computer|pc|mac))?")
_YES = re.compile(r"(?:(?:yes|yeah|yep|sure|ok|okay|alright|please|go ahead|go on|go|do it|let's go|let's do it|start|begin|ready|i'm ready|i am ready|let's start|let's begin)(?: (?=\w)|$))+(?:please|sir|jarvis|now)?")
_NO = re.compile(r"(?:no|nope|nah|not(?: now)?|later|not yet|never mind|nevermind|forget it|cancel|stop|don't)(?: (?:thanks|thank you|now|it|that|cancel|leave it))*")
_ENOUGH = re.compile(r"(?:please )?(?:stop|cancel|never mind|nevermind|forget it|leave it|enough|that's enough|i'm done|quit|i changed my mind|i don't want to(?: do this)?)(?: (?:it|that|this|please|now|recording|the recording|jarvis))*")
_AGAIN = re.compile(r"(?:(?:can i |let me )?(?:try |do |read |say )?(?:it |that |this )?(?:once )?again|(?:once|one time|one) more(?: time)?|what(?: was that| was it)?|repeat(?: that| it)?|(?:show me )?another (?:one|line)|(?:next|skip)(?: (?:one|line|it|this))?)")
_NUMBER = ("one", "two", "three", "four", "five", "six")

COVERED = "I can't show you the lines to read just now, {user}, with my screen covered. Ask me again when that is over."


def _plain(text: str) -> str:
    return re.sub(r"^(?:(?:hey|ok|okay|so|and|please|jarvis|now) )+(?=\w)|(?: (?:please|now|jarvis|sir))+$", "", normalize(text))


def as_read(line: str, heard: str) -> float:
    """How much of the line was heard as it is, 0 to 1."""
    a, b = normalize(line).split(), normalize(heard).split()
    return SequenceMatcher(None, a, b, autojunk=False).ratio() if a and b else 0.0


def quality(audio: np.ndarray) -> tuple[np.ndarray, str]:
    """The part of a take with speech in it, evened out in loudness, and what is wrong with it, or ""."""
    audio = np.asarray(audio, np.float32)
    step = HEARD_AT // 50
    n = len(audio) // step
    if n < 60:
        return audio[:0], "short"
    loud = np.sqrt((audio[:n * step].reshape(n, step) ** 2).mean(1))
    top = float(np.percentile(loud, 95))
    talk = np.flatnonzero(loud > max(0.003, top * 0.12))
    if top < 0.008 or not len(talk):
        return audio[:0], "quiet"
    take = audio[max(0, talk[0] - 6) * step:(talk[-1] + 9) * step]
    if len(take) < 2.0 * HEARD_AT:
        return take, "short"
    if float((np.abs(take) > 0.985).mean()) > 0.0008:
        return take, "loud"
    if top < 5 * float(np.percentile(loud, 5)):
        return take, "noisy"
    spoken = float(np.sqrt((loud[talk] ** 2).mean()))
    return np.clip(take * min(20.0, 0.07 / spoken), -0.98, 0.98), ""


WRONG = {"short": "That was very short. All of it, please.", "quiet": "I could barely hear that. A little closer to the microphone, please.",
         "loud": "That was too loud for the microphone. A little further away, please.", "noisy": "There is a lot of noise around you. Somewhere quieter would copy better."}


class VoiceRecording:
    def __init__(self, voice, user: str = "sir", now=time.monotonic, pick=random):
        """voice: a RecordedVoice."""
        self.voice, self.user, self.now, self.pick = voice, user, now, pick
        self.state = ""                      # "", "asked", "reading" or "making"
        self.hears = lambda: False           # his microphone is on and his. Set by main
        self.listen = threading.Event()      # set while a line is wanted, so that he listens without being called
        self.choose = lambda voice: (False, "")  # Style.set_voice
        self.tell = lambda text: None        # says something by himself. Set by main
        self.show = lambda title, text: None  # puts a line on his screen, or takes it off when there is none. Set by the brain
        self.able = lambda: True             # the engine he speaks with can take it. Set by the brain
        self.shows = lambda: False           # whether there is a screen to put it on
        self.covered = lambda: False         # the curtain is up on his screen, so nothing could be read from it. Set by the brain
        self.prints = None                   # gives the function from sound to voiceprint (my_voice.load_model)
        self._embed = None
        self._dropped = False                # the voice that is being made isn't wanted any more
        self._lock = threading.RLock()
        self._clear()

    def _clear(self):
        self.lines: list[str] = []
        self.spare: list[str] = []
        self.takes: list[np.ndarray] = []
        self.voices: list[np.ndarray] = []
        self._tries = self._failed = self._silences = 0
        self._asked_at = 0.0
        self._back = False  # what was asked is whether to download again what speaks in the voice there is
        self.listen.clear()

    @property
    def reading(self) -> bool:
        return self.state == "reading"

    # ---------- what is asked ----------
    def begin(self, text: str):
        """Whatever is said next answers "shall I begin?" or ends it, whoever answers that. "What?" leaves it open."""
        t = _plain(text)
        with self._lock:
            if self.state == "asked" and not any(rx.fullmatch(t) for rx in (_YES, _NO, _AGAIN)):
                self.stop()

    def handle(self, text: str, here: bool = True) -> str | None:
        """What he says to it, or None when it isn't about this. here: it was asked at this computer, by whoever sits at it."""
        t = _plain(text)
        with self._lock:
            if self.state == "asked":
                if self.now() - self._asked_at > ASKED_FOR:
                    self.state = ""
                elif here and _YES.fullmatch(t):
                    return self._fetch_again() if self._back else self._begin()
                elif _NO.fullmatch(t):
                    self.stop()
                    return f"As you like, {self.user}."
            if self.reading and here:  # typed. What is said comes to heard()
                if _ENOUGH.fullmatch(t):
                    return self._left()
                if _AGAIN.fullmatch(t):
                    return self._line()
            if _DROP.fullmatch(t):
                return self._drop()
            if self.voice.here and re.fullmatch("(?:delete|erase|clear|remove) my voice", t):  # there are two things that can be
                return f"Which one, {self.user}? Say “delete my recorded voice” for the one I speak in, or “forget my voice” for how I tell you from others."
            if self.voice.here and _USE.fullmatch(t) and self.state != "making":
                return self.choose(NAME)[1] if self.voice.added else self._ask_again(here)
            if _START.fullmatch(t) or _USE.fullmatch(t):
                return self._ask(here)
            if self.state == "asked":  # they went on to something else, and a later "yes" is about that
                self.state = ""
        return None

    def _ask(self, here: bool) -> str:
        if self.state == "making":
            return f"I'm still working on the voice you just read, {self.user}."
        if not here:
            return f"For that I have to hear you at my own microphone, {self.user}. Ask me again at the computer."
        if not self.able():
            return f"I can't here, {self.user}: a recorded voice needs the Kokoro engine, and I'm speaking with another one."
        why = cannot(self.voice.folder)
        if why:
            return f"I can't take on a recorded voice here, {self.user}: {why}."
        if not self.hears():
            return f"I need to hear you for that, {self.user}, and my microphone is off or missing."
        if self.covered():
            return COVERED.format(user=self.user)
        self._clear()
        self.state, self._asked_at = "asked", self.now()
        size = f" It takes {COSTS}." if self.voice.added else f" It's an extra that isn't here yet: {SIZE / 1e9:.0f} gigabytes to download, once, and {COSTS}."
        return (f"I can, {self.user}. I show you {_NUMBER[COUNT - 1]} lines, you read them aloud, and I speak in that voice from then on. It has to be read live, by the person whose voice it is, "
                f"and it stays on this computer.{size}{' It takes the place of the one I have.' if self.voice.here else ''} Shall I begin?")

    def _ask_again(self, here: bool) -> str:
        """There is a voice, but what speaks in it is gone, or was for an older version of him."""
        if not here:
            return f"What speaks in it has to be downloaded again first, {self.user}. Ask me at the computer."
        why = "it needs the Kokoro engine, and I'm speaking with another one" if not self.able() else cannot(self.voice.folder)
        if why:
            return f"I can't speak in it here, {self.user}: {why}."
        self._clear()
        self.state, self._asked_at, self._back = "asked", self.now(), True
        return f"I still have your voice, {self.user}, but not what speaks in it. That is {SIZE / 1e9:.0f} gigabytes to download, and {COSTS}. Shall I?"

    def _fetch_again(self) -> str:
        self._clear()
        self.state, self._dropped = "making", False
        self.voice.unwanted.clear()
        threading.Thread(target=self._finish, args=(None,), name="recorded voice", daemon=True).start()
        return f"Downloading it, {self.user}. I'll change over when it's here."

    def _drop(self) -> str:
        if self.state == "making":
            self._dropped = True
            self.voice.unwanted.set()
            return f"I'll stop there, {self.user}, and what you read is gone{', with the voice I had before' if self.voice.here else ''}."
        if not self.voice.here:
            if self.voice.folder.exists():
                self.stop()
                self.voice.forget()
                return f"There is no recorded voice, {self.user}. What I had downloaded for one is deleted."
            return f"There is no recorded voice, {self.user}."
        self.forget()
        left = " Some of what I had downloaded for it is still in use, though. Ask me once more after a restart." if self.voice.folder.exists() else ""
        return f"Deleted, {self.user}. This is my own voice again.{left}"

    def forget(self):
        self.stop()
        if self.state == "making":
            self._dropped = True
            self.voice.unwanted.set()
        self.choose("")  # first, so that nobody asks it for another sentence
        self.voice.forget()

    # ---------- reading ----------
    def _begin(self) -> str:
        if not self.hears():
            self.stop()
            return f"My microphone is off, {self.user}. Turn it on and ask me again."
        if self.covered():
            self.stop()
            return COVERED.format(user=self.user)
        self._clear()
        some = self.pick.sample(LINES, len(LINES))
        self.lines, self.spare = [self.pick.choice(CONSENT), *some[:COUNT - 1]], some[COUNT - 1:]
        self.state = "reading"
        self.voice.unwanted.clear()

        def meanwhile():
            try:
                if self.prints and self._embed is None:
                    self._embed = self.prints()
            except Exception as e:
                print(f"[voice] can't tell voices apart for now ({e.__class__.__name__}: {e}).")
            try:
                self.voice.fetch()
            except Exception as e:  # tried again once the lines are read
                print(f"[voice] {e.__class__.__name__}: {e}")
        threading.Thread(target=meanwhile, name="voice download", daemon=True).start()
        return self._line("Read each line as you would say it to a friend.")

    def _line(self, before: str = "") -> str:
        if self.covered():
            self.stop()
            return COVERED.format(user=self.user)
        n = len(self.takes)
        line = self.lines[n]
        self.show(f"Read this aloud: line {n + 1} of {len(self.lines)}", line)
        self.listen.set()
        ask = f"Line {_NUMBER[n]}." if n else "Here is the first."
        return " ".join(x for x in (before, ask if self.shows() else f"Say after me: {line}") if x)

    def _left(self) -> str:
        self.stop()
        rest = "" if self.voice.added or not self.voice.folder.exists() else " What has been downloaded so far stays for another time. “Delete my recorded voice” removes it."
        return f"I'll leave it there, {self.user}. Nothing you read was kept.{rest}"

    def stop(self):
        """Not now after all. What was read is forgotten."""
        with self._lock:
            if self.state in ("asked", "reading"):
                if self.reading:
                    self.show("", "")
                    self.voice.unwanted.set()
                self.state = ""
                self._clear()

    def silence(self) -> str:
        """Nothing was said for WAITS seconds."""
        with self._lock:
            if not self.reading:
                return ""
            self._silences += 1
            return self._line("Whenever you're ready.") if self._silences < 3 else self._left()

    def heard(self, audio: np.ndarray, text: str, over_him: bool = False) -> str | None:
        """Something was said while he waits for a line. over_him: he was still talking himself. None: it isn't about this at all."""
        with self._lock:
            if not self.reading:
                return None
            t, line = _plain(text), self.lines[len(self.takes)]
            if _ENOUGH.fullmatch(t):
                return self._left()
            if _AGAIN.fullmatch(t):
                if re.search("another|skip|next", t):
                    self._other_line()
                return self._line()
            self._silences = 0
            if over_him:
                return self._not_that("I was still talking, sorry.")
            if as_read(line, text) < LIKE_THE_LINE:
                return self._not_that("I didn't hear the line as it's written." if t else "I didn't catch that.")
            take, wrong = quality(audio)
            if wrong and not (wrong == "noisy" and self._tries):  # a noisy room may be all they have
                return self._not_that(WRONG[wrong])
            mark = self._print(take)
            if mark is not None and self.voices and float(mark @ _middle(self.voices)) < SAME_VOICE:
                return self._not_that("That sounded like someone else. One person has to read them all.")
            self.takes.append(take)
            if mark is not None:
                self.voices.append(mark)
            self._tries = 0
            if len(self.takes) < len(self.lines):
                return self._line("Good.")
            return self._make()

    def _print(self, take):
        try:
            return self._embed(take) if self._embed else None
        except Exception as e:
            print(f"[voice] couldn't tell whose voice that was ({e.__class__.__name__}: {e}).")
            return None

    def _not_that(self, why: str) -> str:
        self._tries += 1
        self._failed += 1
        if self._failed >= GIVE_UP:
            self.stop()
            return f"{why} I'm not getting this well enough to copy, {self.user}, so I've stopped. Try again somewhere quieter, or with another microphone."
        if self._tries >= TRIES:
            self._other_line()
            return self._line(f"{why} Let's try another one.")
        return self._line(f"{why} Once more.")

    def _other_line(self):
        self._tries = 0
        at = len(self.takes)
        if at and self.spare:  # the first is theirs to say, whatever it takes
            self.lines[at] = self.spare.pop()

    # ---------- and then ----------
    def _make(self) -> str:
        gap = np.zeros(HEARD_AT // 4, np.float32)
        sound = np.concatenate([x for take in self.takes for x in (take, gap)])
        self.show("", "")
        self._clear()
        self.state, self._dropped = "making", False
        threading.Thread(target=self._finish, args=(sound,), name="recorded voice", daemon=True).start()
        return (f"That's all of them, {self.user}. " + ("Give me half a minute, and I'll speak in it." if installed(self.voice.folder)
                else f"I'm {self.voice.fetched():.0%} through the download, and I'll speak in your voice as soon as I have it."))

    def _finish(self, sound):
        try:
            if sound is None:
                self.voice.fetch()
            else:
                self.voice.learn(sound)
            if self._dropped:
                raise GivenUp("not wanted any more")
            done, why = self.choose(NAME)
        except Exception as e:
            print(f"[voice] the recorded voice didn't work ({e.__class__.__name__}: {e}).")
            done, why = False, f"I couldn't make that voice, {self.user}. " + ("The download didn't come through. Ask me again later." if not installed(self.voice.folder) else "Ask me to record it again.")
        finally:
            self.state = ""
        if self._dropped:
            self.forget()
            return
        if not done:
            self.voice.rest()  # it was left running
        self.tell(f"This is how {known_as.name()} sounds from now on, {self.user}. Say “use your usual voice” if you'd rather have my own voice back." if done else why)


def _middle(prints) -> np.ndarray:
    m = np.mean(prints, axis=0)
    return m / (float(np.linalg.norm(m)) or 1.0)


def make_voice_recording(cfg, voice) -> VoiceRecording:
    from .my_voice import load_model

    it = VoiceRecording(voice, cfg.raw.get("user_name", "sir"))
    it.prints = lambda: load_model(cfg.path((cfg.raw.get("voice") or {}).get("voices_dir", "./voices")))
    return it
