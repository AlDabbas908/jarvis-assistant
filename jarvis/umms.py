"""Hearing "um", "uh" and "er" by their sound. Speech recognition learnt from subtitles, which leave them out: of 41 in recordings
of real people, small.en wrote down none.

A small network of our own (210,000 numbers, umms.npz) goes over the sound's 40 mel bands and says, 50 times a second, how much it is
like one. It was trained on 32 hours of the AMI Meeting Corpus (150 people, many of them speaking English as a second language), whose
umms were marked by hand. tools/umms/train.py made it, and measures it.

On 40 minutes of ten podcasts, with people and microphones it had never heard: of 199 umms it found three in four, and three in four of
the 200 it counted were one. In the half that nothing was tuned on it counted 89 where there were 90, and was out by 2 in a piece of two
minutes on average. So the number is close, and any one of them may be wrong: always say "about".

It runs on the processor in numpy: half a minute of sound takes well under a second. Nothing leaves this computer.
"""
from __future__ import annotations

import functools
from pathlib import Path

import numpy as np

from .turn_end import _FILTERS, _WINDOW, RATE

WEIGHTS = Path(__file__).with_name("umms.npz")
CATCHES = "3 in 4"        # on people it had never heard. As many of those it counts are something else, so the number comes out close
SURE, ALSO = 0.8, 0.48    # how sure it has to be of one somewhere, and all through it
SHORTEST = 0.24           # seconds
STEP = 2 * 160 / RATE     # seconds: how often it says
_BANDS = _FILTERS[0::2] + _FILTERS[1::2]


def bands(audio: np.ndarray) -> np.ndarray:
    """(time, 40): how strong each band is, 100 times a second, on a log scale."""
    x = np.pad(np.asarray(audio, np.float32), 200)
    pieces = np.lib.stride_tricks.sliding_window_view(x, 400)[::160]
    return np.log10(np.maximum(np.concatenate([(np.abs(np.fft.rfft(pieces[i:i + 1000] * _WINDOW, axis=1)).astype(np.float32) ** 2) @ _BANDS.T
                                               for i in range(0, len(pieces), 1000)]), 1e-10))


def level(mel: np.ndarray) -> np.ndarray:
    """With the microphone's own colour, and how near it was, taken out."""
    mel = np.maximum(mel, mel.max() - 6.0)
    return mel - mel.mean(axis=0)


class Net:
    """The network as numpy: a convolution, five blocks that each look further round, and one number out."""

    def __init__(self, file=WEIGHTS):
        with np.load(file) as z:
            self.w = {k: z[k].astype(np.float32) for k in z.files}

    @staticmethod
    def _along(x: np.ndarray, w: np.ndarray, b: np.ndarray, step: int, apart: int) -> np.ndarray:
        """A convolution over time, five wide. x: (time, in). w: (out, in, 5), or (in, 5) for each channel by itself."""
        wide, n = np.pad(x, ((2 * apart, 2 * apart), (0, 0))), (len(x) + step - 1) // step
        at = lambda k: wide[k * apart:k * apart + len(x)][::step]  # noqa: E731
        return sum((at(k) * w[:, k] if w.ndim == 2 else at(k) @ w[:, :, k].T) for k in range(5))[:n] + b

    def __call__(self, mel: np.ndarray) -> np.ndarray:
        w = self.w
        x = np.maximum(self._along(mel, w["in_w"], w["in_b"], 2, 1), 0)
        for i, apart in enumerate(w["apart"].astype(int)):
            y = self._along(x, w[f"{i}_near_w"], w[f"{i}_near_b"], 1, int(apart))
            x = x + np.maximum(y @ w[f"{i}_up_w"].T + w[f"{i}_up_b"], 0) @ w[f"{i}_down_w"].T + w[f"{i}_down_b"]
        return 1 / (1 + np.exp(-np.clip(x @ w["out_w"] + w["out_b"], -30, 30)))


def places(sure: np.ndarray, least: float = SURE, also: float = ALSO, shortest: float = SHORTEST) -> list[tuple[float, float]]:
    """(from, to) in seconds of each one."""
    inside = np.r_[False, sure >= also, False].astype(int)
    starts, ends = np.flatnonzero(np.diff(inside) == 1), np.flatnonzero(np.diff(inside) == -1)
    return [(a * STEP, b * STEP) for a, b in zip(starts, ends) if sure[a:b].max() >= least and (b - a) * STEP >= shortest - 1e-6]


@functools.cache
def finder():
    """A function from sound (16 kHz, -1 to 1) to when each umm in it begins, in seconds."""
    net = Net()

    def find(audio: np.ndarray) -> list[float]:
        if len(audio) < RATE // 2:
            return []
        return [round(a, 2) for a, _ in places(net(level(bands(audio))))]
    return find
