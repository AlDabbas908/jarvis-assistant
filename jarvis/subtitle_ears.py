"""What this PC plays, as English lines: the listening half of the live subtitles (subtitles.py), in a program of its own.

Its own, because the model takes up to 1.5 GB of the graphics card: all of that is given back the moment the subtitles are turned off,
and nothing that goes wrong with it reaches Jarvis. It is told things as lines of JSON on stdin ("talking", "language") and tells them
on stdout. It ends when Jarvis does.

A line is worked on while it is still being said. Every second or so the model hears all of it from its beginning and puts it straight
into English, so the words on the screen may still change; at a pause they are settled. Whisper does both in one go, on this PC: nothing of
the sound or the words is sent anywhere, or kept.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass

import numpy as np

RATE = 16000
CHUNK = 512                # samples the voice detector looks at
SECOND = RATE / CHUNK      # looks a second
VOICE, QUIET = 0.5, 0.35   # how sure it is of a voice, to begin a line and to go on with it
LEAD = 0.35                # seconds before the first sound of a voice that belong to the line
FIRST = 1.0                # seconds of a line before the model hears it for the first time
STEP = 1.0                 # and the least between two times
GAMING = 2.0               # the same in a game, which needs the graphics card itself
REST = 0.6                 # it is left alone for this much of the time it took, so a game or a film keeps most of the graphics card
PAUSES = ((6.0, 0.7), (9.0, 0.45), (99.0, 0.25))  # a line of up to so many seconds ends at a pause of so many
LONGEST = 12.0             # a line without a pause is cut at its quietest moment
BREATH = 0.2               # seconds without a voice after which the model hears what was said last, as it may have been the end
TOO_LATE = 20.0           # seconds after which a line that still waits for the model is dropped
LEAST = 0.3                # seconds of voice in a line, or it was a cough
WHOLE = 28.0               # seconds the model takes at once
SAME = 6.0                 # how much likelier another language than the last has to be
CERTAIN = 0.7              # how sure the model is of a language, to go by it from then on

MODELS = {  # name: (what to download, its size in GB, what the graphics card needs free for it, in MB)
    "large": ("large-v3", 3.1, 2600), "medium": ("medium", 1.5, 1700), "small": ("small", 0.5, 1000)}


@dataclass
class Piece:
    """A line so far, or a finished one."""
    number: int
    sound: np.ndarray
    done: bool
    voice: float      # seconds of voice in it
    end: float        # when its last sound was played, by the clock of Lines
    known: bool = False  # the model has heard all of it already


class Lines:
    """The sound cut into lines, and what of it the model should hear next. Times are seconds of sound since the start."""

    def __init__(self, voices, step: float = STEP):
        """voices(sound): how likely a voice is in each CHUNK of it."""
        self.voices, self.step = voices, step
        self._left = np.zeros(0, np.float32)
        self._sound: deque[np.ndarray] = deque()   # the line being said, or the moment before one, CHUNK by CHUNK
        self._likely: deque[float] = deque()
        self._on = False
        self._loud = 0.0
        self._at = 0                               # chunks since the start
        self._heard = 0                            # how many chunks of the line the model has had
        self._voiced = 0                           # and up to which there was a voice
        self._ready: deque[Piece] = deque()        # finished, and not yet heard by the model
        self.number = 0

    @property
    def now(self) -> float:
        return self._at / SECOND

    def add(self, sound: np.ndarray):
        sound = np.concatenate((self._left, sound))
        whole = len(sound) // CHUNK * CHUNK
        self._left = sound[whole:]
        if not whole:
            return
        blocks = sound[:whole].reshape(-1, CHUNK)
        for block, top in zip(blocks, np.abs(blocks).max(1)):  # a film turned down low has voices too
            self._loud = max(float(top), self._loud * 0.998, 0.02)
        for block, likely in zip(blocks, self.voices(np.clip(sound[:whole] * min(20.0, 0.5 / self._loud), -1, 1))):
            self._at += 1
            self._sound.append(block.copy())
            self._likely.append(float(likely))
            self._look()

    def _look(self):
        if not self._on:
            if sum(p >= VOICE for p in list(self._likely)[-3:]) >= 2:
                self._on, self._heard, self._voiced = True, 0, len(self._sound)
                self.number += 1
            else:
                while len(self._sound) > LEAD * SECOND:
                    self._sound.popleft()
                    self._likely.popleft()
            return
        quiet = 0
        for p in reversed(self._likely):
            if p >= QUIET:
                break
            quiet += 1
        if not quiet:
            self._voiced = len(self._sound)
        long = len(self._sound) / SECOND
        pause = next(p for up_to, p in PAUSES if long <= up_to)
        if quiet / SECOND >= pause:
            self._finish(len(self._sound), len(self._sound) - quiet + int(0.2 * SECOND))
        elif long >= LONGEST:
            likely = np.convolve(list(self._likely), np.ones(5) / 5, "same")
            first = int(len(likely) * 0.55)
            cut = first + int(likely[first:-int(0.5 * SECOND)].argmin())
            self._finish(cut, cut, going=True)

    def _finish(self, gone: int, until: int, going: bool = False):
        """The line ends: `until` is where its sound does, and what comes after `gone` belongs to the next."""
        sound, likely = list(self._sound), list(self._likely)
        voice = sum(p >= VOICE for p in likely[:until]) / SECOND
        behind = len(sound) - min(until, len(sound))
        if voice >= LEAST:
            self._ready.append(Piece(self.number, np.concatenate(sound[:until]), True, voice, (self._at - behind) / SECOND, not going and self._heard >= self._voiced))
        self._sound, self._likely = deque(sound[gone:]), deque(likely[gone:])
        self._on, self._heard, self._voiced = going, 0, len(self._sound)
        if going:
            self.number += 1

    def next(self) -> Piece | None:
        """What the model should hear now, if anything."""
        while len(self._ready) > 1 and self.now - self._ready[0].end > TOO_LATE:
            self._ready.popleft()  # nobody is helped by it any more, and it would only fall further behind
        if self._ready:
            piece = self._ready.popleft()
            while self._ready and len(piece.sound) + len(self._ready[0].sound) < WHOLE * RATE:  # it fell behind: these together take no longer than one
                more = self._ready.popleft()
                piece = Piece(more.number, np.concatenate((piece.sound, more.sound)), True, piece.voice + more.voice, more.end)  # known no longer
            return piece
        n = len(self._sound)
        if not self._on or self._voiced <= self._heard:
            return None
        if n - self._voiced < BREATH * SECOND and (n < FIRST * SECOND or n - self._heard < self.step * SECOND):
            return None
        self._heard = n
        return Piece(self.number, np.concatenate(self._sound), False, sum(p >= VOICE for p in self._likely) / SECOND, self.now)


class Voices:
    """Silero's voice detector, which comes with the speech recognition, listening on from where it was."""

    def __init__(self):
        from faster_whisper.vad import get_vad_model

        self._session = get_vad_model().session
        self._h = self._c = np.zeros((1, 1, 128), np.float32)
        self._before = np.zeros(64, np.float32)

    def __call__(self, sound: np.ndarray) -> np.ndarray:
        blocks = sound.reshape(-1, CHUNK)
        before = np.concatenate((self._before[None], blocks[:-1, -64:]))
        self._before = blocks[-1, -64:]
        likely, self._h, self._c = self._session.run(None, {"input": np.concatenate((before, blocks), 1).astype(np.float32), "h": self._h, "c": self._c})
        return likely.reshape(-1)


class Translator:
    """Whisper, putting what it hears straight into English."""

    def __init__(self, model, language: str = ""):
        self.model, self.language = model, language
        self.last = ""     # the language of the last lines
        self._latest = ("", "", 0.0)

    def choose(self, likely: list[tuple[str, float]]) -> tuple[str, float]:
        """The language of a line. Short pieces are easily taken for another, so the one spoken until now is believed sooner."""
        if self.language:
            return self.language, 1.0
        chance = dict(likely)
        best = max(chance, key=lambda c: chance[c] * (SAME if c == self.last else 1))
        return best, chance[best]

    def __call__(self, sound: np.ndarray, done: bool, voice: float = 9.0) -> tuple[str, str, float]:
        """The line in English, the language it was in, and how sure that is."""
        options = {"task": "translate", "beam_size": 1, "temperature": 0.0, "condition_on_previous_text": False, "without_timestamps": True,
                   "no_speech_threshold": None, "max_new_tokens": int(16 + len(sound) / RATE * 9)}  # nobody talks faster, so it can't go in circles for long
        pieces, info = self.model.transcribe(sound, language=self.language or None, **options)  # nothing is written down until the pieces are read
        language, sure = self.choose(info.all_language_probs or [(info.language, 1.0)])
        if language != info.language:
            pieces, _ = self.model.transcribe(sound, language=language, **options)
        text = tidy(" ".join(p.text.strip() for p in pieces if not made_up(p)))
        self._latest = "" if sure < 0.4 and voice < 1 else text, language, sure  # a scrap in no language in particular
        return self.again(voice) if done else self._latest

    def again(self, voice: float) -> tuple[str, str, float]:
        """What it made of the last piece, which has turned out to be all of the line."""
        _, language, sure = self._latest
        if voice >= 1.5 and sure >= CERTAIN:
            self.last = language
        return self._latest


def made_up(piece) -> bool:
    """Whether Whisper wrote something down though nobody spoke, or went in circles. Alone it takes the beginning of many a line for no speech."""
    return piece.compression_ratio > 2.4 or piece.avg_logprob < -1.5 or piece.no_speech_prob > 0.6 and piece.avg_logprob < -1.1


_NOTHING = re.compile(r"\W*(?:(?:thanks?(?: you)?(?: (?:so|very) much)? for (?:watching|viewing|listening)|(?:please )?(?:subscribe|like and subscribe)|"
                      r"(?:english )?subtitles? (?:by|made by|created by)|translated by|don't forget to (?:like|subscribe)|see you in the next video)\b.{0,60}|"
                      r"you|music|applause|laughter)\W*", re.I)
_SOUND = re.compile(r"[\[(*♪][^\])*♪]*[\])*♪]?")  # [Music], (laughs), ♪


def tidy(text: str) -> str:
    """A line as it is shown. What Whisper writes for music and breathing, which it learnt from the ends of videos, is nothing."""
    text = " ".join(_SOUND.sub(" ", text).split())
    if _NOTHING.fullmatch(text) or not re.search(r"\w", text):
        return ""
    return re.sub(r"\b(\w+(?:\W+\w+){0,4}?)(?:\W+\1\b){3,}", r"\1", text, flags=re.I)  # "no, no, no, no, no"


# ---------- which model ----------
def card() -> int:
    """MB free on an NVIDIA graphics card that can do this, or 0."""
    try:
        import ctranslate2

        if not ctranslate2.get_cuda_device_count() or "int8_float16" not in ctranslate2.get_supported_compute_types("cuda"):
            return 0
        got = subprocess.run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=10,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return int(got.stdout.split()[0])
    except Exception:
        return 0


def pick(wanted: str, free: int, room: float = 99.0, here=lambda name: False) -> tuple[str, str]:
    """(model, where it runs). free: MB on the graphics card. room: GB on the drive. here(name): whether it is downloaded.
    The processor only keeps up with the small one."""
    names = [wanted] if wanted in MODELS else list(MODELS)
    for name in names:
        _, size, needs = MODELS[name]
        if free >= needs and (here(name) or room > size + 3):
            return name, "cuda"
    return "small", "cpu"


def _downloaded(name: str) -> str:
    """The folder of a model that is on this PC, or ""."""
    from faster_whisper import download_model

    try:
        return download_model(MODELS[name][0], local_files_only=True)
    except Exception:
        return ""


def load(wanted: str, tell):
    from pathlib import Path

    from faster_whisper import WhisperModel, download_model

    from . import gpu

    gpu.enable_pip_cuda()
    name, where = pick(wanted, card(), shutil.disk_usage(Path.home()).free / 1e9, _downloaded)
    folder = _downloaded(name)
    if not folder:
        tell(getting=MODELS[name][1])
        folder = download_model(MODELS[name][0])
    try:
        model = WhisperModel(folder, device=where, compute_type="int8_float16" if where == "cuda" else "int8")
        list(model.transcribe(np.zeros(RATE, np.float32), language="en", without_timestamps=True)[0])  # NVIDIA's libraries are only looked for now
    except Exception as e:
        if where != "cuda":
            raise
        tell(note=f"the graphics card can't be used ({e.__class__.__name__}: {e})"[:300])
        name, where = "small", "cpu"
        folder = _downloaded(name)
        if not folder:
            tell(getting=MODELS[name][1])
            folder = download_model(MODELS[name][0])
        model = WhisperModel(folder, device="cpu", compute_type="int8")
    return model, name, where


# ---------- the program ----------
class Stream:
    """The PC's sound at the rate speech recognition takes, piece by piece, without a seam between them."""

    def __init__(self, rate: int):
        import av

        self._av, self.rate = av, rate
        self._to = av.AudioResampler(format="flt", layout="mono", rate=RATE)

    def __call__(self, sound: np.ndarray) -> np.ndarray:
        if not len(sound):
            return np.zeros(0, np.float32)
        frame = self._av.AudioFrame.from_ndarray(np.ascontiguousarray(sound, np.float32)[None], format="flt", layout="mono")
        frame.sample_rate = self.rate
        return np.concatenate([np.zeros(0, np.float32), *(f.to_ndarray()[0] for f in self._to.resample(frame))])


def listen(sound, rate: int, lines: Lines, lock, stop: threading.Event, talking, clock=time.monotonic):
    """Put what is played into `lines` until told to stop. While he talks himself there is nothing in it."""
    stream, given, since, talked = Stream(rate), 0, clock(), -9.0
    while not stop.wait(0.05):
        block, now = sound.read(), clock()
        if talking():
            talked = now
        if now - talked < 0.4:
            block = np.zeros_like(block)
        given += len(block)
        missing = (now - since) * rate - given
        if missing > 0.15 * rate:  # nothing is handed over while nothing plays, and a line has to end then too
            block = np.concatenate((block, np.zeros(int(missing), np.float32)))
            given += int(missing)
        with lock:
            lines.add(stream(block))


def work(lines: Lines, translator: Translator, lock, stop: threading.Event, tell, clock=time.monotonic):
    """Have the model hear what is ready, for as long as there is something."""
    rested, latest = 0.0, 0
    while not stop.is_set():
        with lock:
            piece = lines.next() if lines._ready or clock() >= rested else None
        if piece is None:
            stop.wait(0.03)
            continue
        began = clock()
        text, language, sure = translator.again(piece.voice) if piece.known and piece.number == latest else translator(piece.sound, piece.done, piece.voice)
        latest = piece.number
        took = clock() - began
        rested = clock() + took * REST
        with lock:
            behind = lines.now - piece.end
        tell(line=piece.number, text=text, done=piece.done, language=language, sure=round(sure, 2), voice=round(piece.voice, 1), long=round(len(piece.sound) / RATE, 1), behind=round(behind, 2), took=round(took, 2))


def main():
    out, sys.stdout = sys.stdout.buffer, sys.stderr  # libraries print
    sys.coinit_flags = 0  # read by comtypes when it is first imported, here by the thread that hears the PC. Otherwise that thread is
    # set to the one way of using Windows' sound that music_pulse can't work with, and it never opens
    writing = threading.Lock()

    def tell(**what):
        with writing:
            out.write((json.dumps(what) + "\n").encode("utf-8"))
            out.flush()
    told, stop, translator = {"language": "", "talking": False, "gaming": False}, threading.Event(), None
    lines = None

    def hear_him():
        import os

        for line in sys.stdin.buffer:
            try:
                told.update(json.loads(line))
            except ValueError:
                continue
            if translator is not None:
                translator.language = told["language"]
            if lines is not None:
                lines.step = GAMING if told["gaming"] else STEP
        stop.set()
        os._exit(0)  # also in the middle of a download, or of a line. CUDA crashes when it is put away on Windows
    threading.Thread(target=hear_him, daemon=True).start()
    wanted = sys.argv[1] if len(sys.argv) > 1 else "auto"
    try:
        from .missed import pc_sound
        from .music_pulse import RATE as PLAYED

        voices = Voices()
        model, name, where = load(wanted, tell)
        translator = Translator(model, told["language"])
        lines, lock = Lines(voices, GAMING if told["gaming"] else STEP), threading.Lock()
    except Exception as e:
        tell(failed="model", why=f"{e.__class__.__name__}: {e}"[:300])
        return
    opened = threading.Event()

    def hear_the_pc():
        failed = 0
        while not stop.is_set():
            since = time.monotonic()
            try:
                with pc_sound() as sound:
                    opened.set()
                    listen(sound, PLAYED, lines, lock, stop, lambda: told["talking"])
            except Exception as e:  # an older Windows, or its sound service starting again
                failed = 1 if time.monotonic() - since > 30 else failed + 1
                if failed >= 3:
                    tell(failed="sound", why=f"{e.__class__.__name__}: {e}"[:300])
                    stop.set()
                stop.wait(2)
    threading.Thread(target=hear_the_pc, daemon=True).start()
    if opened.wait(8):
        tell(ready=name, on=where)
    work(lines, translator, lock, stop, tell)


if __name__ == "__main__":
    main()
