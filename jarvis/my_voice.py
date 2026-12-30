"""Whose voice it is: once he knows the user's, he leaves other people, videos and the television alone.

There is nothing to set up. A small model (WeSpeaker's ResNet34, run on this computer's processor) turns how someone sounds into 256
numbers, a voiceprint. Requests that began with his name are collected until enough of them are clearly the same person, and only then
does he begin to turn anyone away. After that he goes on learning from what is surely the user.

The user must never be shut out, so it all leans their way:
- only a voice that is clearly someone else's is turned away. What is too short to tell is let through;
- he says so when he turns someone away by name, and "it's me" is all it takes: he does what was asked, and knows that voice (a cold, a
  new microphone) for two days, or for good if it is needed twice;
- typing, the phone and a click on his window are never checked, nor is "stop".

It keeps the television from giving orders. It is not a lock: anyone can say "it's me".

Only voiceprints are kept, in workspace/.jarvis_my_voice.json on this computer: never sound, never words. They aren't shared with the
user's other computer (shared.py), which hears through another microphone and learns by itself.
"""
from __future__ import annotations

import base64
import hashlib
import json
import math
import os
import re
import threading
import time
import urllib.request
from concurrent.futures import Future
from pathlib import Path

import numpy as np

from . import unreadable
from .personality import normalize

MODEL_URL = "https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/wespeaker_en_voxceleb_resnet34_LM.onnx"
MODEL_SHA256 = "ce2c5db3fb2c438f1d58de35577c951bc27ea0d41ef74968de4a480a1a59e39b"

RATE = 16000
STEP = RATE // 50           # 20 ms, for telling speech from pauses
ENOUGH = 1.2                # seconds of speech below which a voice can't be told
LONGEST = 8.0               # and no more than this is looked at
PIECE = 2.4                 # someone else may be heard for part of it, so pieces of this length count too

# How alike two voiceprints are goes from about 0.1 (two people) to 0.5 and up (one person).
LOWEST, HIGHEST = 0.22, 0.30  # what a voice needs to be taken for the user's lies between these,
BELOW = 0.15                # this far under what the user's own requests usually get
SURE = 0.45                 # and from here on he learns from it
SAME = 0.40                 # while learning: this near to the middle of a group belongs to it
FIRST, FIRST_SECONDS = 10, 20.0  # requests, and seconds of speech, before he knows a voice
MOST = 0.6                  # and they have to be this much of all he has heard
KEEP = 40                   # voiceprints kept

PATIENCE = 3.0               # seconds he waits at most to know whose voice it was, once the words are there
TOLD_EVERY = 600.0          # he says that he turned someone away at most this often
STILL_WANTED = 120.0        # how long what he turned away can still be asked for by "it's me"
MISTAKEN = 600.0            # and how long "it's me" is about that at all
FOR_NOW = 2 * 86400.0       # a voice that was the user after all is known this long
A_WHILE = 3600.0            # "let my friend talk to you"

_ME = r"(?:it is|it's|its|this is|that is|that's|that was|i am|i'm)"
_ANYONE = r"(?:everyone|everybody|anyone|anybody|other people|all of us|all voices|any voice|whoever)"
_FRIEND = r"(?:my |a )?(?:friends?|brothers?|sisters?|mum|mom|mother|dad|father|family|cousins?|guests?|teacher|classmates?)"
_OPEN = re.compile(rf"(?:you can )?(?:listen|answer|respond) to {_ANYONE}(?: else)?(?: too)?(?P<now> for (?:now|a while|a bit|an hour))?|"
                   rf"let (?:{_ANYONE}|(?P<friend>{_FRIEND})) (?:talk|speak) to you(?P<now2> for (?:now|a while|a bit|an hour))?|"
                   r"(?:stop|quit) (?:checking|recogni[sz]ing) (?:my voice|voices|who (?:is|it is|i am|is talking|is speaking))|don't check (?:my voice|who is (?:talking|speaking))")
_ONLY = re.compile(r"(?:only|just) (?:listen|answer|respond) to (?:me|my voice)|(?:listen|answer|respond) (?:only to|to only|to just|just to) (?:me|my voice)|"
                   rf"(?:don't|do not|stop) (?:listen|listening|answer|answering|respond|responding) to (?:{_ANYONE}|my friends?)(?: (?:else|but me|except me))?|"
                   r"(?:start checking|check) my voice(?: again)?")
_FORGET = re.compile(r"(?:forget|delete|erase|clear|reset) (?:my voice(?: ?print)?|what i sound like|how i sound)|(?:learn|relearn) my voice (?:again|from scratch)")
_STATUS = re.compile(r"(?:do|can|would) you (?:know|recogni[sz]e|remember|tell|learn) (?:my voice|what i sound like)(?: (?:yet|now))?|(?:have you learn(?:ed|t)|are you learning) my voice(?: yet)?|"
                     r"(?:learn|remember|recogni[sz]e|get to know) (?:my voice|what i sound like)|who do you listen to|do you (?:only|just) listen to me")


# ---------- from sound to a voiceprint ----------
def speech(audio: np.ndarray) -> np.ndarray:
    """The parts with someone talking in them, and a little around each."""
    n = len(audio) // STEP
    if not n:
        return audio[:0]
    loud = np.sqrt((audio[:n * STEP].reshape(n, STEP) ** 2).mean(1))
    talk = loud > max(0.004, float(np.percentile(loud, 95)) * 0.12)
    wide = np.convolve(talk, np.ones(7), "same") > 0
    return audio[:n * STEP].reshape(n, STEP)[wide].reshape(-1)


def _mel(f):
    return 1127.0 * np.log1p(np.asarray(f) / 700.0)


def _filters() -> np.ndarray:
    edge = np.linspace(_mel(20), _mel(RATE / 2), 82)
    at = _mel(np.arange(256) * RATE / 512)
    up = (at - edge[:-2, None]) / (edge[1:-1] - edge[:-2])[:, None]
    down = (edge[2:, None] - at) / (edge[2:] - edge[1:-1])[:, None]
    return np.maximum(0, np.minimum(up, down)).astype(np.float32).T


_FILTERS, _WINDOW = _filters(), np.hamming(400).astype(np.float32)


def features(audio: np.ndarray) -> np.ndarray:
    """What the model was trained on: Kaldi's 80 mel bands, every 10 ms, less their average."""
    x = np.asarray(audio, np.float32) * 32768
    f = np.lib.stride_tricks.sliding_window_view(x, 400)[::160]
    f = f - f.mean(1, keepdims=True)
    f = np.concatenate([f[:, :1] * 0.03, f[:, 1:] - 0.97 * f[:, :-1]], axis=1) * _WINDOW
    power = np.abs(np.fft.rfft(f, 512))[:, :256].astype(np.float32) ** 2
    out = np.log(np.maximum(power @ _FILTERS, 1.1920929e-07))
    return out - out.mean(0)


def _unit(v: np.ndarray) -> np.ndarray:
    return v / (float(np.linalg.norm(v)) or 1.0)


def load_model(folder: Path):
    """A function from sound to voiceprint. Downloads the model (26 MB) the first time."""
    file = Path(folder) / "wespeaker_resnet34.onnx"
    if not file.exists():
        file.parent.mkdir(parents=True, exist_ok=True)
        print("Downloading the voice recognition model (26 MB, once)...")
        with urllib.request.urlopen(MODEL_URL, timeout=60) as r:
            data = r.read()
        if hashlib.sha256(data).hexdigest() != MODEL_SHA256:
            raise ValueError("the download isn't the file it should be")
        tmp = file.with_suffix(".part")
        tmp.write_bytes(data)
        tmp.replace(file)
    import onnxruntime as ort

    o = ort.SessionOptions()
    o.intra_op_num_threads = 2  # it runs beside speech recognition
    model = ort.InferenceSession(str(file), sess_options=o, providers=["CPUExecutionProvider"])
    return lambda audio: _unit(model.run(None, {"feats": features(audio)[None]})[0][0])


# ---------- one thing that was said ----------
class Heard:
    """Who said something, as far as can be told."""

    def __init__(self, seconds: float = 0.0, print_=None, like: float | None = None, mine: bool | None = None):
        self.seconds, self.print, self.like = seconds, print_, like
        self.mine = mine  # None: can't tell
        self.short = None  # an open-mic command only, never a print to learn from


NOBODY = Heard()


def saved_voice(d: dict):
    """Read the complete profile before accepting any of its permissions."""
    def expiry(value):
        if value is not None and (type(value) not in (int, float) or not math.isfinite(value)):
            raise ValueError
        return value  # only null means forever

    prints = [_unpack(p) for p in d.get("prints", [])]
    likes = [float(x) for x in d.get("likes", [])]
    also = [{"print": _unpack(a["print"]), "until": expiry(a["until"])} for a in d.get("also", [])]
    first = [(_unpack(p), float(s)) for p, s in d.get("first", [])]
    until = expiry(d.get("anyone_until", 0))
    return prints, likes, also, first, math.inf if until is None else float(until)


class MyVoice:
    def __init__(self, path: Path | None, load=None, user: str = "sir", name: str = "", now=time.time):
        """load: gives the function from sound to voiceprint. It is called on another thread, by start().
        name: the user's own, for "it's Mohammed"."""
        self.path, self.user, self.now = path, user, now
        self._load, self._embed = load, None
        self._its_me = re.compile(rf"(?:(?:no|yes|yeah|but|hey|oi) )*(?:{_ME} (?:(?:only|just|really|actually|still) )?(?:me|my voice{'|' + re.escape(normalize(name)) if name else ''})|"
                                  rf"{_ME} me (?:talking|speaking))(?: (?:again|you idiot|bro|man|dude))*")
        self._lock = threading.RLock()
        self.prints: list[np.ndarray] = []         # the user's, newest last
        self.likes: list[float] = []               # how alike the user's own requests were to those
        self.also: list[dict] = []                 # voices that were the user after all: {"print", "until"} (until None: for good)
        self.first: list[tuple[np.ndarray, float]] = []  # while learning: voiceprints, and seconds of speech
        self.anyone_until = 0.0                    # turned off: until then, or for good (inf)
        self.news = ""                             # something to say once, when there is a moment
        self._told = self._turned_away_at = -math.inf
        self._turned_away: tuple[str, Heard] | None = None
        self._read()

    # ----- kept -----
    def _read(self):
        try:
            d = json.loads(self.path.read_text(encoding="utf-8")) if self.path and self.path.exists() else {}
            self.prints, self.likes, self.also, self.first, self.anyone_until = saved_voice(d)
        except Exception:
            unreadable.keep(self.path)
            self.prints, self.likes, self.also, self.first = [], [], [], []

    def _save(self):
        if not self.path:
            return
        d = {"prints": [_pack(p) for p in self.prints], "likes": [round(x, 3) for x in self.likes],
             "also": [{"print": _pack(a["print"]), "until": a["until"]} for a in self.also],
             "first": [[_pack(p), round(s, 1)] for p, s in self.first],
             "anyone_until": None if math.isinf(self.anyone_until) else self.anyone_until}
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(d), encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError as e:
            print(f"[voice] couldn't keep what you sound like ({e}).")

    # ----- telling -----
    def start(self):
        """Get the model ready, in the background. Until it is, nobody is turned away."""
        def run():
            try:
                self._embed = self._load()
            except Exception as e:
                print(f"[voice] can't tell voices apart for now ({e.__class__.__name__}: {e}). I'll listen to everyone.")
        if self._load and self._embed is None:
            threading.Thread(target=run, daemon=True).start()

    @property
    def known(self) -> bool:
        return bool(self.prints)

    @property
    def checking(self) -> bool:
        """Whether anyone is turned away at the moment."""
        return self.known and self._embed is not None and self.now() >= self.anyone_until

    def needs(self) -> float:
        """How alike a voice has to be to be taken for the user's."""
        usual = float(np.percentile(self.likes, 10)) if len(self.likes) >= 5 else HIGHEST + BELOW
        return min(HIGHEST, max(LOWEST, usual - BELOW))

    def _like(self, print_: np.ndarray) -> float:
        known = [_unit(np.mean(self.prints, axis=0))] if self.prints else []
        known += [a["print"] for a in self.also if a["until"] is None or a["until"] > self.now()]
        return max((float(print_ @ k) for k in known), default=0.0)

    def listen(self, audio: np.ndarray) -> Heard:
        """Whose voice this is (float32, 16 kHz). Its `mine` is True, False, or None when it can't be told: too short, or he doesn't
        know the user's voice yet. Safe from any thread. Never raises."""
        embed = self._embed
        if embed is None or audio is None:
            return NOBODY
        try:
            said = speech(audio)[:int(LONGEST * RATE)]
            seconds = len(said) / RATE
            if seconds < ENOUGH:
                return Heard(seconds)
            whole = embed(said)
            with self._lock:
                if not self.known:
                    return Heard(seconds, whole)
                like, needs = self._like(whole), self.needs()
            size = int(PIECE * RATE)
            if like < needs and len(said) > size * 1.4:  # the television may have been on behind them, or after them
                for at in np.linspace(0, len(said) - size, math.ceil((len(said) - size) / (size / 2)) + 1).astype(int):
                    with self._lock:
                        like = max(like, self._like(embed(said[at:at + size])))
                    if like >= needs:
                        break
            return Heard(seconds, whole, like, like >= needs)
        except Exception as e:
            print(f"[voice] couldn't tell whose voice that was ({e.__class__.__name__}: {e}).")
            return NOBODY

    def listening(self, audio: np.ndarray, *, step=False):
        """listen(), while something else goes on. Returns a function that gives the result."""
        done: Future = Future()

        def result() -> Heard:
            try:
                return done.result(PATIENCE)
            except Exception:  # he doesn't stand there waiting for it: then it can't be told
                return NOBODY

        def run():
            try:
                heard = self.listen(audio)
                if step and self._embed and .24 <= heard.seconds < ENOUGH:
                    heard.short = self._embed(speech(audio))
                done.set_result(heard)
            except Exception as e:
                done.set_exception(e)
        threading.Thread(target=run, daemon=True).start()
        return result

    def someone_else(self, heard: Heard, doubted: bool = False) -> bool:
        """Whether to leave this alone. doubted: he has just turned someone away and is listening for "it's me", so what is too
        short to tell is left alone too."""
        return self.checking and (heard.mine is False or doubted and heard.mine is None)

    def same_speaker(self, heard: Heard, first) -> bool:
        """A short 'next' isn't long enough to learn from. Require a positive match, even while still learning their voice."""
        if heard.mine is not None:
            return heard.mine
        try:
            sample = heard.print if heard.print is not None else heard.short
            if sample is None:
                return False
            with self._lock:
                return self._like(sample) >= HIGHEST if self.checking else first is not None and float(first @ sample) >= SAME
        except Exception:
            return False

    def may_be_theirs(self, audio: np.ndarray) -> bool:
        """Whether a word or two, too short to go by otherwise, can be the user's: it isn't, if it is as unlike them as another person is.
        For "stop" in the middle of long work, which the television may say too."""
        if not self.checking:
            return True
        heard = self.listening(audio, step=True)()
        if heard.mine is not None:
            return heard.mine
        with self._lock:
            return heard.short is not None and self._like(heard.short) >= LOWEST

    def surely(self, heard: Heard) -> bool | None:
        """For guarding the computer (guard.py), where a stranger mustn't pass: True only for what is really like the user's own requests,
        False for what is clearly someone else, None in between, for what is too short, and while he doesn't know the user's voice.
        A voice that got in with "it's me" counts for nothing here, and nor does "listen to everyone"."""
        with self._lock:
            if not self.known or heard.print is None or heard.seconds < ENOUGH:
                return None
            like = float(heard.print @ _unit(np.mean(self.prints, axis=0)))
            usual = float(np.percentile(self.likes, 10)) if len(self.likes) >= 5 else SAME
            if like >= max(HIGHEST, min(SAME, usual)):
                return True
            return False if like < self.needs() else None

    # ----- turning away, and being wrong about it -----
    def leave(self, text: str, heard: Heard):
        """Someone else said this, and nobody called him: nothing is said about it, but "it's me" still gets it done."""
        if heard.print is not None:
            self._turned_away, self._turned_away_at = (text, heard), self.now()

    def turn_away(self, text: str, heard: Heard) -> str:
        """Someone else called him. What to say about it, or "" if he has said so lately."""
        self.leave(text, heard)
        now = self.now()
        if now - self._told < TOLD_EVERY:
            return ""
        self._told = now
        return f"That didn't sound like you, {self.user}. If it was, say \"it's me\"."

    def its_me(self, text: str) -> str | None:
        """What he turned away and should do after all, if `text` says that it was the user ("" if that was too long ago). Else None."""
        if self.now() - self._turned_away_at > MISTAKEN or not self._its_me.fullmatch(_plain(text)):
            return None
        (asked, heard), late = self._turned_away, self.now() - self._turned_away_at > STILL_WANTED
        self._turned_away = None
        self._told = self._turned_away_at = -math.inf
        with self._lock:
            again = next((a for a in self.also if float(a["print"] @ heard.print) >= SAME), None)
            if again:  # needed before, so it is how they sound, not a passing cold
                again["print"], again["until"] = _unit(again["print"] + heard.print), None
            else:
                self.also = [*self.also[-5:], {"print": heard.print, "until": self.now() + FOR_NOW}]
            self._save()
        return "" if late else asked

    # ----- learning -----
    def learn(self, heard: Heard, by_name: bool):
        """From a request he took. by_name: it began with his name, so it was surely meant for him."""
        if heard.print is None or heard.seconds < ENOUGH or self.now() < self.anyone_until:
            return
        with self._lock:
            if self.known:
                if by_name and heard.mine and heard.seconds >= 2:
                    if heard.like >= SURE:
                        self.prints = [*self.prints, heard.print][-KEEP:]
                    self.likes = [*self.likes, heard.like][-KEEP:]
                    self._save()
                return
            if not by_name:
                return
            self.first = [*self.first, (heard.print, heard.seconds)][-KEEP:]
            group = _one_voice([p for p, _ in self.first])
            if len(group) >= max(FIRST, MOST * len(self.first)) and sum(self.first[i][1] for i in group) >= FIRST_SECONDS:
                self.prints = [self.first[i][0] for i in group]
                rest = np.sum(self.prints, axis=0)
                self.likes = [float(p @ _unit(rest - p)) for p in self.prints]
                self.first = []
                self.news = (f"By the way, I know your voice now, {self.user}, so I'll leave other people and the television alone. "
                             "If you'd rather I didn't, say \"listen to everyone\".")
            self._save()

    # ----- what is asked about it -----
    def handle(self, text: str) -> str | None:
        """ "Do you know my voice?", "listen to everyone", "only listen to me", "forget my voice". What to say, or None."""
        t, you = _plain(text), self.user
        m = _OPEN.fullmatch(t)
        if m:
            now = m["now"] or m["now2"] or m["friend"]
            self.anyone_until = self.now() + A_WHILE if now else math.inf
            self._save()
            return f"I'll listen to anyone for the next hour, {you}." if now else f"I'll listen to everyone, {you}. Say \"only listen to me\" to change that."
        if _ONLY.fullmatch(t):
            with self._lock:
                self.anyone_until = 0.0
                self.also = [a for a in self.also if a["until"] is None]  # whoever said "it's me" lately, too
                self._save()
            if self.known:
                return f"Only you from now on, {you}."
            return f"I will, {you}, as soon as I know your voice. {self._to_go()}"
        if _FORGET.fullmatch(t):
            with self._lock:
                self.prints, self.likes, self.also, self.first, self.news = [], [], [], [], ""
                self._save()
            return f"Forgotten, {you}. I'll learn it again as you talk to me, and listen to everyone until then."
        if _STATUS.fullmatch(t):
            if not self.known:
                return f"Not yet, {you}. {self._to_go()}"
            if self.now() < self.anyone_until:
                return f"I do, {you}, but I'm listening to everyone at the moment. Say \"only listen to me\" to change that."
            return f"I do, {you}. I leave everyone else alone, and if I ever get it wrong, just say \"it's me\"."
        return None

    def _to_go(self) -> str:
        left = max(1, FIRST - len(_one_voice([p for p, _ in self.first])))
        few = "one more request" if left == 1 else f"about {left} more requests"
        return f"There's nothing special to do: just talk to me as usual. {few[0].upper() + few[1:]} that start with my name should do it."


def _plain(text: str) -> str:
    return re.sub(r"^(?:(?:hey|ok|okay|yo|no|so|please|jarvis|can you|could you|you can|from now on) )+(?=\w)|(?: (?:please|jarvis|sir|from now on|thanks))+$", "", normalize(text))


def _one_voice(prints: list[np.ndarray]) -> list[int]:
    """The largest group among these that sounds like one person."""
    if not prints:
        return []
    p = np.array(prints)
    alike = p @ p.T
    near = alike >= SAME - 0.1  # single requests vary more than a group's middle does
    group = np.flatnonzero(near[int(near.sum(1).argmax())])
    for _ in range(5):
        now = np.flatnonzero(p @ _unit(p[group].mean(0)) >= SAME)
        if len(now) == 0 or np.array_equal(now, group):
            break
        group = now
    return group.tolist()


def _pack(p: np.ndarray) -> str:
    return base64.b64encode(np.asarray(p, np.float16).tobytes()).decode()


def _unpack(s: str) -> np.ndarray:
    p = np.frombuffer(base64.b64decode(s), np.float16).astype(np.float32)
    if p.shape != (256,):
        raise ValueError("not a voiceprint")
    return _unit(p)


def make_my_voice(cfg, keep: bool = True) -> MyVoice | None:
    """keep=False (tests, one question from the command line): nothing is read, saved or downloaded."""
    if not (cfg.raw.get("my_voice") or {}).get("enabled", True):
        return None
    who = dict(user=cfg.raw.get("user_name", "sir"), name=str(cfg.raw.get("user_real_name") or ""))
    if not keep:
        return MyVoice(None, **who)
    return MyVoice(cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_my_voice.json",
                   load=lambda: load_model(cfg.path(cfg.voice.get("voices_dir", "./voices"))), **who)
