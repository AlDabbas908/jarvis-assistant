"""Has the user finished, or are they only thinking? He used to wait 1.2 seconds after everything: too long when they had finished, and
too short when they were looking for a word ("send an email to... Ms Dina").

A small model (Smart Turn v3.2, run on this computer's processor in about 50 ms) listens to how it was said: a voice settles at the end of
a sentence, and hangs in the middle of one. It is asked once they have been quiet for a quarter of a second. Then
- they have surely finished: he answers after about half a second, a little later the longer they have talked, as people who say a lot
  stop between their sentences;
- they surely haven't: he waits for twice the usual time;
- it can't be told, or the model isn't there: he waits as long as he always did (voice.silence_seconds, which the rest is measured by).
What was said is turned into text during that pause too, so that takes no time of its own.

Nothing is kept, and nothing leaves this computer. When he gets it wrong and they go on while he thinks, he hears that as well (going_on.py).
"""
from __future__ import annotations

import hashlib
import re
import threading
import urllib.request
from pathlib import Path

import numpy as np

MODEL_URL = "https://huggingface.co/pipecat-ai/smart-turn-v3/resolve/f766f81d3cfdf7737ac64aad813d91bbfd56bf93/smart-turn-v3.2-cpu.onnx"
MODEL_SHA256 = "2bb026316b14a660486a75b1733cd3fbab8c2fd0314dc9af7be49f8cca967e4f"

RATE = 16000
SECONDS = 8            # the model looks at the last of what was said
LOOK_AT = 3            # frames of 80 ms without speech before it is asked
FINISHED, GOING_ON = 0.8, 0.3   # how sure it is, from 0 to 1, that they have finished: above the first they have, below the second they haven't
# How long to wait then, as a part of silence_seconds, by how many seconds they have talked: 0.5, 0.65 and 0.9 s with the usual 1.2.
SHORT = ((2.5, 0.40), (5.0, 0.54), (10.0, 0.74))
LONG = 2.0
LONGEST = 3.0          # seconds, whatever is set

# A sentence doesn't end in these, however it sounds. Not "on" or "in" ("turn it on"), nor "to" on its own ("who is it to?").
_HANGING = re.compile(r"(?:\b(?:and|or|but|because|the|a|an|my|your|his|our|their|than|um+|uh+|er+m?|(?:email|message|text|it|that|this|say|write|send|want|need|going) to|"
                      r"(?:called|named|about|saying|says))|[-–—…]|\.\.\.)\W*$", re.I)


def trails_off(text: str) -> bool:
    return bool(_HANGING.search(text.strip())) and not text.rstrip().endswith("?")


# ---------- from sound to what the model was trained on: Whisper's 80 mel bands ----------
def _filters() -> np.ndarray:
    top = 15 + np.log(8.0) * 27 / np.log(6.4)
    mel = np.linspace(0, top, 82)
    edge = np.where(mel >= 15, 1000 * np.exp(np.log(6.4) / 27 * (mel - 15)), mel * 200 / 3)
    at = np.linspace(0, RATE / 2, 201)
    up, down = (at - edge[:-2, None]) / (edge[1:-1] - edge[:-2])[:, None], (edge[2:, None] - at) / (edge[2:] - edge[1:-1])[:, None]
    return (np.maximum(0, np.minimum(up, down)) * (2 / (edge[2:] - edge[:-2]))[:, None]).astype(np.float32)


_FILTERS, _WINDOW = _filters(), np.hanning(401)[:-1].astype(np.float32)


def features(audio: np.ndarray) -> np.ndarray:
    x = np.asarray(audio, np.float32)[-SECONDS * RATE:]
    x = np.pad(x, (SECONDS * RATE - len(x), 0))
    x = (x - x.mean()) / np.sqrt(x.var() + 1e-7)
    pieces = np.lib.stride_tricks.sliding_window_view(np.pad(x, 200, mode="reflect"), 400)[::160][:SECONDS * 100]
    power = np.abs(np.fft.rfft(pieces * _WINDOW, axis=1)).astype(np.float32) ** 2
    mel = np.log10(np.maximum(_FILTERS @ power.T, 1e-10))
    return ((np.maximum(mel, mel.max() - 8) + 4) / 4).astype(np.float32)


def load_model(folder: Path):
    """A function from sound to how sure it is that they have finished. Downloads the model (9 MB) the first time."""
    file = Path(folder) / "smart_turn_v3.2.onnx"
    if not file.exists():
        file.parent.mkdir(parents=True, exist_ok=True)
        print("Downloading the model that hears when you have finished talking (9 MB, once)...")
        with urllib.request.urlopen(MODEL_URL, timeout=60) as r:
            data = r.read()
        if hashlib.sha256(data).hexdigest() != MODEL_SHA256:
            raise ValueError("the download isn't the file it should be")
        tmp = file.with_suffix(".part")
        tmp.write_bytes(data)
        tmp.replace(file)
    import onnxruntime as ort

    o = ort.SessionOptions()
    o.intra_op_num_threads = 1  # it runs beside speech recognition
    model = ort.InferenceSession(str(file), sess_options=o, providers=["CPUExecutionProvider"])
    return lambda audio: float(model.run(None, {"input_features": features(audio)[None]})[0].reshape(-1)[0])


class _Look:
    """One pause, looked at while it lasts."""

    def __init__(self, ends: TurnEnd, audio: np.ndarray, seconds: float):
        self.audio, self.seconds, self.sure, self.text, self.error = audio, seconds, None, None, None
        self._judged, self._heard = threading.Event(), threading.Event()
        self.old = False  # they have gone on, so nobody waits for this
        threading.Thread(target=self._work, args=(ends,), name="has he finished", daemon=True).start()

    def _work(self, ends: TurnEnd):
        try:
            self.sure = ends.model(self.audio)
        except Exception as e:
            ends.trouble(e)
        self._judged.set()
        try:
            # Only then, as speech recognition does one thing at a time: on a processor alone, a pause for thought would hold up the end.
            if ends.hear and self.sure is not None and self.sure > FINISHED and not self.old:
                self.text = ends.hear(self.audio)
        except Exception as e:
            self.error = e
        self._heard.set()


class TurnEnd:
    """What record_utterance asks how long to wait."""

    def __init__(self, load=None, on=lambda: True):
        """load: gives the model. on: whether it is switched on, which can change at any time."""
        self.model, self._load, self._on = None, load, on
        self.hear = None      # speech recognition: audio to text
        self._look: _Look | None = None
        self.told: dict = {}  # about the last recording, for the debug log
        self._complained = False

    def start(self):
        """Get the model ready, in the background. Until it is, he waits as he always did."""
        def run():
            try:
                self.model = self._load()
            except Exception as e:
                self.trouble(e)
        if self._load and self.model is None:
            threading.Thread(target=run, name="turn end", daemon=True).start()

    def trouble(self, e: Exception):
        if not self._complained:
            self._complained = True
            print(f"[voice] can't tell when you have finished talking ({e.__class__.__name__}: {e}). I'll go by the length of the pause.")

    # ---------- one recording ----------
    def begin(self):
        self._drop()
        self.told = {}

    def _drop(self):
        if self._look:
            self._look.old = True
        self._look = None

    def went_on(self):
        """That was only a pause."""
        self._drop()

    def wait(self, quiet: int, frames: list, spoken: int, usual: float, slack: float = 0.0) -> float:
        """How many seconds of silence end it, as far as can be told by now. quiet: frames of silence so far. frames: all that was recorded.
        spoken: how many of them they talked for. usual: silence_seconds. slack: added to it, when people think longer (a quiz)."""
        if quiet < LOOK_AT or self.model is None or not self._on():
            return usual + slack
        if self._look is None:
            self._look = _Look(self, np.concatenate(frames).astype(np.float32) / 32768.0, spoken * 0.08)
        look = self._look
        if not look._judged.is_set() or look.sure is None:
            return usual + slack
        if look.sure > FINISHED and not (look.text and trails_off(look.text)):
            part = next((p for most, p in SHORT if look.seconds < most), 1.0)
            wait = usual * part + slack
        elif look.sure < GOING_ON:
            wait = max(usual, min(LONGEST, usual * LONG)) + slack
        else:
            wait = usual + slack
        self.told = {"finished": round(look.sure, 2), "waited_s": round(wait, 2)}
        return wait

    def text(self) -> str | None:
        """What was said, if it was made out while they paused; otherwise None, and it has to be done now."""
        look, self._look = self._look, None
        if look is None or not look._judged.is_set() or look.sure is None or look.sure <= FINISHED or not self.hear:
            return None
        look._heard.wait()
        return None if look.error else look.text


def make_turn_end(cfg, keep: bool = True) -> TurnEnd:
    """keep=False (tests, one question from the command line): nothing is downloaded, and he goes by the length of the pause."""
    return TurnEnd((lambda: load_model(cfg.path(cfg.voice.get("voices_dir", "./voices")))) if keep else None, on=lambda: bool(cfg.voice.get("notice_the_end", True)))
