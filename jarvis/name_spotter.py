"""Hearing "Hey Nova", for someone who calls him something else (known_as.py): a small model that listens for any words it is given.

"Hey Jarvis" has a model of its own, which knows nothing else (voice_in.WakeWord). This one is a very small speech recogniser
(k2-fsa's zipformer for keywords, Apache 2.0, 6 MB, downloaded once). It is asked, a third of a second at a time, whether the last
thing said was the name. It takes about a thirtieth of one processor core, and what it hears is kept nowhere.
"""
from __future__ import annotations

import copy
import hashlib
import io
import re
import struct
import tarfile
import urllib.request
from pathlib import Path

import numpy as np

URL = ("https://github.com/k2-fsa/sherpa-onnx/releases/download/kws-models/"
       "sherpa-onnx-kws-zipformer-gigaspeech-3.3M-2024-01-01.tar.bz2")
SHA256 = "f170013b4716e41b62b9bfd809687c207cef798ef9bc6534d524e17af9b6561a"
FOLDER = "names"  # in the folder with his voices
_MODEL = "epoch-12-avg-2-chunk-16-left-64"
FILES = {"encoder.onnx": f"encoder-{_MODEL}.int8.onnx", "decoder.onnx": f"decoder-{_MODEL}.onnx", "joiner.onnx": f"joiner-{_MODEL}.int8.onnx",
         "pieces.model": "bpe.model"}

RATE, WINDOW, HOP = 16000, 400, 160  # 25 ms of sound for each 10 ms
WIDE, STEP = 45, 32                  # how many of those the model looks at, and how far it then moves on
BLANK, START, UNKNOWN = 0, 1, 2      # tokens that aren't pieces of words
PATHS = 4                            # how many readings of what was said are followed at once
PUSH = 1.5                           # how much a reading gains for each piece of the name in it, unless it is told otherwise


# ---------- sound to what the model was trained on ----------
def _mel(f):
    return 1127.0 * np.log1p(np.asarray(f, float) / 700.0)


def _filters(bands: int = 80, low: float = 20.0, high: float = RATE / 2 - 400) -> np.ndarray:
    edge = np.linspace(_mel(low), _mel(high), bands + 2)
    at = _mel(np.arange(256) * RATE / 512)
    up = (at - edge[:-2, None]) / (edge[1:-1] - edge[:-2])[:, None]
    down = (edge[2:, None] - at) / (edge[2:] - edge[1:-1])[:, None]
    return np.maximum(0, np.minimum(up, down)).astype(np.float32).T


_FILTERS = _filters()
_POVEY = ((0.5 - 0.5 * np.cos(2 * np.pi * np.arange(WINDOW) / (WINDOW - 1))) ** 0.85).astype(np.float32)


def features(audio: np.ndarray) -> np.ndarray:
    """Kaldi's 80 mel bands for every 10 ms of `audio` (-1..1)."""
    f = np.lib.stride_tricks.sliding_window_view(audio, WINDOW)[::HOP]
    f = f - f.mean(1, keepdims=True)
    f = np.concatenate([f[:, :1] * 0.03, f[:, 1:] - 0.97 * f[:, :-1]], axis=1) * _POVEY
    power = np.abs(np.fft.rfft(f, 512))[:, :256].astype(np.float32) ** 2
    return np.log(np.maximum(power @ _FILTERS, 1.1920929e-07))


# ---------- words to the pieces the model knows ----------
def read_pieces(data: bytes) -> dict[str, tuple[int, float]]:
    """Each piece of a word in a SentencePiece model, with its number and how likely it is. The file is a protobuf whose field 1
    repeats: a piece (field 1, text) and its score (field 2, a float)."""
    def number(at: int) -> tuple[int, int]:
        value = shift = 0
        while True:
            byte = data[at]
            value, shift, at = value | (byte & 127) << shift, shift + 7, at + 1
            if byte < 128:
                return value, at

    out, at = {}, 0
    while at < len(data):
        key, at = number(at)
        if key & 7 != 2:
            raise ValueError("this isn't a SentencePiece model")
        size, at = number(at)
        inside, at = data[at:at + size], at + size
        if key >> 3 != 1:
            continue  # how it was trained
        length = inside[1]  # a piece is never as long as 128 letters
        score = inside[2 + length:7 + length]
        out[inside[2:2 + length].decode("utf-8")] = (len(out), struct.unpack("<f", score[1:])[0] if score[:1] == b"\x15" else 0.0)
    return out


def pieces(words: str, known: dict[str, tuple[int, float]]) -> list[int]:
    """ "Hey Nova" as the model spells it: "▁HE", "Y", "▁NO", "V", "A". Of all the ways to cut a word up, the likeliest one."""
    out = []
    for word in re.sub(r"[^A-Z' ]", "", words.upper()).split():
        word = "▁" + word
        best: list = [(0.0, [])] + [None] * len(word)  # up to each letter
        for end in range(1, len(word) + 1):
            for start in range(end):
                got = known.get(word[start:end])
                if got and best[start] and (best[end] is None or best[start][0] + got[1] > best[end][0]):
                    best[end] = (best[start][0] + got[1], [*best[start][1], got[0]])
        out += best[-1][1] if best[-1] else [UNKNOWN]
    return out


# ---------- the model ----------
def fetch(folder: Path) -> Path:
    """The folder with the model in it, downloaded the first time."""
    folder = Path(folder) / FOLDER
    if all((folder / f).exists() for f in FILES):
        return folder
    print("Downloading what hears his name (18 MB, once)...")
    with urllib.request.urlopen(URL, timeout=60) as r:
        data = r.read()
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError("the download isn't the file it should be")
    folder.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:bz2") as t:
        inside = {Path(m.name).name: m for m in t.getmembers() if m.isfile()}
        for name, theirs in FILES.items():
            part = folder / (name + ".part")
            part.write_bytes(t.extractfile(inside[theirs]).read())
            part.replace(folder / name)
    return folder


def _log_softmax(x: np.ndarray) -> np.ndarray:
    x = x - x.max(-1, keepdims=True)
    return x - np.log(np.exp(x).sum(-1, keepdims=True))


class _Path:
    """One reading of what is being said: its last pieces, how likely it is, and how much of the name it ends with."""
    __slots__ = ("said", "score", "sure", "quiet")

    def __init__(self, said=(START, BLANK), score=0.0, sure=(), quiet=0):
        self.said, self.score, self.sure, self.quiet = said, score, sure, quiet


class Spotter:
    """Listens for any of `phrases`. It has the few things of openWakeWord's model that voice_in.WakeWord uses."""
    push = PUSH

    def __init__(self, phrases, folder: Path, threshold: float = 0.1, push: float = PUSH):
        """threshold: how sure it must be of the name on average, 0 to 1. push: how much a reading gains for each piece of the name in it."""
        import onnxruntime as ort

        at = fetch(folder)
        o = ort.SessionOptions()
        o.intra_op_num_threads = o.inter_op_num_threads = 1
        self._encoder, self._decoder, self._joiner = (ort.InferenceSession(str(at / f"{n}.onnx"), sess_options=o, providers=["CPUExecutionProvider"])
                                                      for n in ("encoder", "decoder", "joiner"))
        known = read_pieces((at / "pieces.model").read_bytes())
        self.names = [tuple(pieces(p, known)) for p in phrases]
        if not self.names or any(not n or UNKNOWN in n for n in self.names):
            raise ValueError(f"I can't listen for {', '.join(phrases)}")
        self.threshold, self.push = threshold, push
        self._states = [i for i in self._encoder.get_inputs() if i.name != "x"]
        self._after: dict[tuple, np.ndarray] = {}  # what the decoder makes of two pieces, which are often the same two
        self.reset()

    def twin(self) -> Spotter:
        """Another one, with the same model and its own ears."""
        other = copy.copy(self)
        other.reset()
        return other

    def reset(self):
        self._sound = np.zeros(0, np.float32)
        self._rows = np.zeros((0, 80), np.float32)
        self._memory = {i.name: np.zeros([1 if isinstance(d, str) else d for d in i.shape], np.int64 if "int64" in i.type else np.float32) for i in self._states}
        self._paths = [_Path()]

    def predict(self, frame: np.ndarray) -> dict[str, float]:
        """The next piece of sound (int16). 1 if the name has just been said."""
        self._sound = np.concatenate([self._sound, frame.astype(np.float32) / 32768.0])
        n = (len(self._sound) - WINDOW) // HOP + 1
        if n > 0:
            self._rows = np.concatenate([self._rows, features(self._sound[:(n - 1) * HOP + WINDOW])])
            self._sound = self._sound[n * HOP:]
        found = False
        while len(self._rows) >= WIDE:
            found = self._look(self._rows[:WIDE]) or found
            self._rows = self._rows[STEP:]
        return {"name": float(found)}

    def _look(self, rows: np.ndarray) -> bool:
        out = self._encoder.run(None, {"x": rows[None], **self._memory})
        self._memory = {i.name: new for i, new in zip(self._states, out[1:])}
        for heard in out[0][0]:
            if self._hear(heard):
                self._paths = [_Path()]
                return True
        return False

    def _decoded(self, last: tuple) -> np.ndarray:
        got = self._after.get(last)
        if got is None:
            if len(self._after) > 2000:
                self._after.clear()
            y = [BLANK if t == START else t for t in last]
            got = self._after[last] = self._decoder.run(None, {"y": np.array([y], np.int64)})[0][0]
        return got

    def _part(self, said: tuple) -> int:
        """How many of the last pieces said are the start of a name."""
        return max((k for name in self.names for k in range(min(len(name), len(said)), 0, -1) if said[-k:] == name[:k]), default=0)

    def _hear(self, heard: np.ndarray) -> bool:
        """The next 40 ms. Follows the likeliest readings, those with the name in them a little further than they deserve."""
        paths = self._paths
        after = np.stack([self._decoded(p.said[-2:]) for p in paths])
        odds = _log_softmax(self._joiner.run(None, {"encoder_out": np.repeat(heard[None], len(paths), 0), "decoder_out": after})[0])
        total = odds + np.array([[p.score] for p in paths], np.float32)
        kept: dict[tuple, _Path] = {}
        longest = max(map(len, self.names)) + 2
        for at in np.argpartition(total.ravel(), -PATHS)[-PATHS:]:
            i, token = divmod(int(at), total.shape[1])
            p, score = paths[i], float(total.ravel()[at])
            if token in (BLANK, UNKNOWN):
                new = _Path(p.said, score, p.sure, p.quiet + 1)
            else:
                said = (*p.said, token)[-longest:]
                score += self.push * (self._part(said) - self._part(p.said))
                new = _Path(said, score, (*p.sure, float(np.exp(odds[i, token])))[-longest:], 0)
            old = kept.get(new.said)
            if old is None:
                kept[new.said] = new
            else:
                best = max(old, new, key=lambda q: q.score)
                best.score = float(np.logaddexp(old.score, new.score))
                kept[new.said] = best
        top = max(p.score for p in kept.values())
        for p in kept.values():
            p.score -= top  # only how they compare matters
        self._paths = list(kept.values())
        best = max(self._paths, key=lambda p: p.score)
        for name in self.names:
            if best.said[-len(name):] == name and best.quiet >= 1 and sum(best.sure[-len(name):]) / len(name) >= self.threshold:
                return True
        return False
