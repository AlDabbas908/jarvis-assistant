"""Hearing a doorbell in the sound of a room.

CED-tiny, a small sound model (Xiaomi, Apache 2.0, 6 MB, downloaded once), knows 527 kinds of sound. Its own "doorbell" misses about half of
real ones. What it makes of all 527 together says much more, so a single layer of our own on top of it (doorbell.npz, made and measured by
tools/doorbell/train.py) says how much of a doorbell a sound is, and the same numbers tell one bell from another.

It runs on the processor in about 10 ms for two seconds of sound. Nothing leaves this computer.
"""
from __future__ import annotations

import hashlib
import io
import tarfile
import urllib.request
from pathlib import Path

import numpy as np

URL = "https://github.com/k2-fsa/sherpa-onnx/releases/download/audio-tagging-models/sherpa-onnx-ced-tiny-audio-tagging-2024-04-19.tar.bz2"
SHA256 = "84baf315b57d61aa69480c4fee878dab54cbc7be3e877db334e65d8b087e23c3"
FILE = "ced_tiny.onnx"  # in the folder with his voices
WEIGHTS = Path(__file__).with_name("doorbell.npz")

RATE, WINDOW, HOP, BANDS = 16000, 512, 160, 64
SPEECH = 0                    # among the 527


def _filters() -> np.ndarray:
    edge = 700 * (10 ** (np.linspace(0, 2595 * np.log10(1 + RATE / 2 / 700), BANDS + 2) / 2595) - 1)
    at = np.arange(WINDOW // 2 + 1) * RATE / WINDOW
    up = (at - edge[:-2, None]) / (edge[1:-1] - edge[:-2])[:, None]
    down = (edge[2:, None] - at) / (edge[2:] - edge[1:-1])[:, None]
    return np.maximum(0, np.minimum(up, down)).astype(np.float32).T


_FILTERS, _HANN = _filters(), (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(WINDOW) / WINDOW)).astype(np.float32)


def bands(audio: np.ndarray) -> np.ndarray:
    """(64, time): what the model was trained on, mel bands in dB."""
    x = np.pad(audio, WINDOW // 2, mode="reflect")
    pieces = np.lib.stride_tricks.sliding_window_view(x, WINDOW)[::HOP] * _HANN
    db = 10 * np.log10(np.maximum((np.abs(np.fft.rfft(pieces, axis=1)).astype(np.float32) ** 2) @ _FILTERS, 1e-10))
    return np.maximum(db, db.max() - 120).T.astype(np.float32)


def fetch(folder: Path) -> Path:
    """The model, downloaded the first time."""
    file = Path(folder) / FILE
    if file.exists():
        return file
    print("Downloading what hears the doorbell (28 MB, once)...")
    with urllib.request.urlopen(URL, timeout=60) as r:
        data = r.read()
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError("the download isn't the file it should be")
    file.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:bz2") as t:
        inside = next(m for m in t.getmembers() if m.isfile() and m.name.endswith("/model.int8.onnx"))
        part = file.with_suffix(".part")
        part.write_bytes(t.extractfile(inside).read())
        part.replace(file)
    return file


def session(folder: Path):
    import onnxruntime as ort

    o = ort.SessionOptions()
    o.intra_op_num_threads = o.inter_op_num_threads = 1
    return ort.InferenceSession(str(fetch(folder)), sess_options=o, providers=["CPUExecutionProvider"])


class Doorbell:
    def __init__(self, folder: Path, weights=WEIGHTS):
        self._model = session(folder)
        with np.load(weights) as z:
            self._mean, self._spread, self._w, self._b = (z[k].astype(np.float32) for k in ("mean", "spread", "w", "b"))

    def look(self, audio: np.ndarray) -> np.ndarray:
        """What kinds of sound are in this (16 kHz, any loudness): 527 numbers, 0 for as much of each as sounds usually have."""
        x = np.asarray(audio, np.float32)
        p = self._model.run(None, {"feats": bands(x / max(float(np.abs(x).max()), 1e-5) * 0.5)[None]})[0][0]
        p = np.clip(p, 1e-6, 1 - 1e-6)
        return (np.log(p / (1 - p)) - self._mean) / self._spread

    def sure(self, look: np.ndarray) -> float:
        """How much of a doorbell it is: 0 to 1."""
        return float(1 / (1 + np.exp(-np.clip(look @ self._w + self._b, -30, 30))))


def alike(a: np.ndarray, b: np.ndarray) -> float:
    """How much one sound is like another: 1 is the same."""
    return float(a @ b / (float(np.linalg.norm(a)) * float(np.linalg.norm(b)) or 1.0))
