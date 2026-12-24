"""Hearing "shhh" by its sound. Speech recognition writes nothing for it, or something made up, so without this he took it
for a cough and carried on talking.

A "shhh" is breath: a third of a second or more of hiss, most of it above 2 kHz, with hardly any voice under it and no note
to it. The "sh" and "s" inside words, his own included, are over much sooner. Nothing is kept, and no model is asked.
"""
from __future__ import annotations

import numpy as np

RATE = 16000
LASTS = 5            # frames of 80 ms: 0.4 s
SPLIT = 1500         # Hz: voices are mostly below this, a hiss above it
MORE_ABOVE = 5.0     # how many times as much energy there has to be above it
NO_NOTE = 0.25       # how flat the hiss is, from 0 (a whistle) to 1 (pure noise)


def hisses(frame: np.ndarray, floor: float) -> bool:
    """Whether these 80 ms sound like part of a "shhh". floor: how loud it has to be at least (as voice_in.rms has it)."""
    x = np.asarray(frame, dtype=np.float32)
    power = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2
    at = np.fft.rfftfreq(len(x), 1 / RATE)
    voice, hiss = power[(at > 80) & (at < SPLIT)], power[(at >= SPLIT) & (at < 7500)]
    total = float(hiss.sum())
    if total <= 0 or float(np.sqrt(np.mean(x ** 2))) < floor or total < MORE_ABOVE * float(voice.sum()):
        return False
    bands = np.array([b.mean() for b in np.array_split(hiss, 24)]) + 1e-9  # wide enough to even out what is only chance
    loud = np.sort(bands)[-14:]  # a hiss is flat where it is strong, and needn't fill all of it
    return float(np.exp(np.mean(np.log(loud))) / loud.mean()) > NO_NOTE


class Shush:
    """Listens frame by frame for one that begins while he is talking. A tap or a fan that was on already isn't one."""

    def __init__(self):
        self.reset()

    def reset(self):
        self._before, self._run, self._gap = False, 0, 0

    def heard(self, frame: np.ndarray, floor: float) -> bool:
        if hisses(frame, floor):
            if self._before:
                self._run += 1
            self._gap = 0
        else:
            self._gap += 1
            if self._gap > 1:  # his own voice coming back can spoil one frame of it
                self._before, self._run = True, 0
        return self._run >= LASTS


def only_a_shush(audio: np.ndarray, floor: float, frame: int = 1280) -> bool:
    """Whether that is what a whole recording was: a "shhh", with next to nothing else said."""
    x = np.asarray(audio, dtype=np.float32) * 32768.0
    frames = [x[i:i + frame] for i in range(0, len(x) - frame + 1, frame)]
    loud = [f for f in frames if float(np.sqrt(np.mean(f ** 2))) > floor]
    run = most = 0
    for f in frames:
        run = run + 1 if hisses(f, floor) else 0
        most = max(most, run)
    return most >= LASTS - 1 and sum(hisses(f, floor) for f in loud) >= 0.6 * len(loud)
