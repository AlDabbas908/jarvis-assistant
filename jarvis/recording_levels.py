"""Half-second measurements and fixed FFmpeg filters for a copy of a recording."""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .file_work import CantDo


def db(power):
    return 10 * math.log10(max(float(power), 1e-12))


@dataclass
class Levels:
    floor: float   # broadband noise, dBFS
    quiet: float   # quieter passages including hum
    loud: float    # active passages, dBFS
    spread: float
    peak: float
    clipped: bool
    hum: int
    empty: int | None
    at: float      # start of the comparison in the original
    samples: int


def measure(blocks, rate):
    """One row of numbers per half second. Keep the channels apart: a silent side
    would lower the reading, and opposite polarities could cancel altogether."""
    length = rate // 2
    window = np.hanning(length)
    rows, peaks, clipped, samples = [], None, False, 0
    for data in blocks:
        samples += data.shape[1]
        absolute = np.abs(data)
        peak = absolute.max(axis=1)
        peaks = peak if peaks is None else np.maximum(peaks, peak)
        clipped |= bool(np.any((absolute[:, 1:] >= .9999) & (absolute[:, :-1] >= .9999)))
        power = (data ** 2).mean(axis=1).max()
        # At two Hz per bin, a narrow, persistent line well above its neighbours
        # distinguishes mains hum from a loud low note or a burst of wind.
        spectrum = np.abs(np.fft.rfft(data * window[:data.shape[1]], n=length)) ** 2
        spectrum = spectrum.max(axis=0) * (2 / (.375 * length ** 2))
        mains = [spectrum[i-1:i+2].sum() for i in (25, 30)]
        nearby = np.median(spectrum[16:40]) * 3
        # Median bin power rejects speech harmonics. For white noise the median
        # is ln(2) times the mean. Exclude the low end and codec cut-off.
        hiss = np.median(spectrum[150:min(4000, rate // 5)]) * len(spectrum) / math.log(2)
        rows.append((power, hiss, nearby, *mains))
    if not samples or not np.isfinite(peaks).all() or max(peaks) < .0001:
        raise CantDo("I found only silence in that recording. There's no voice to bring up.")
    power, hiss, nearby, fifty, sixty = np.array(rows).T
    strongest, hz = max(((fifty, 50), (sixty, 60)), key=lambda pair: np.mean(pair[0]))
    persistent = (strongest > 15 * nearby) & (strongest > 1e-7)
    hum = hz if persistent.mean() >= .3 and len(rows) >= 2 else 0
    noise = hiss + (strongest * persistent if hum else 0)
    # Score overlapping ten-second spans. Prefer audible interference *with*
    # something to hear over the loudest peak, which could just be a door slam.
    width = min(len(rows), 20)
    scores = np.convolve(np.sqrt(noise + 1e-12) * (power + 1e-12) ** .15, np.ones(width), "valid")
    at = min(scores.argmax() * .5, max(0, samples / rate - 10))
    active = power[power >= power.max() / 1000]
    soft, loud = np.percentile(active, [15, 90])
    hiss = hiss[power > 1e-12]  # digital silence is not a measurement of the room
    empty = int(peaks.argmin()) if len(peaks) == 2 and min(peaks) < max(peaks) * .0001 else None
    return Levels(db(np.percentile(hiss, 20)) if hiss.size else -120, db(np.percentile(power, 10)), db(loud), db(loud) - db(soft),
                  db(max(peaks) ** 2), clipped, hum, empty, float(at), samples)


def filters(levels, mode, strength, breaths):
    """All settings come from numbers measured here or a small set of checked choices."""
    if mode == "pauses":
        # Don't treat continuous speech as the noise floor. Keep a little room
        # either side of words. A longer, quieter gap must qualify to keep breaths.
        threshold = min(-32, levels.loud - 18, max(-60, levels.quiet + 5))
        threshold += 3 * strength - (9 if breaths else 0)
        pause = (.85 if breaths else .6) - .15 * strength
        keep = .25 if breaths else .12
        return [("silenceremove", dict(start_periods=1, start_duration=.02, start_threshold=f"{threshold:g}dB",
                                       start_silence=keep, stop_periods=-1, stop_duration=pause,
                                       stop_threshold=f"{threshold:g}dB", stop_silence=keep,
                                       start_mode="any", stop_mode="all"))]

    steps = []
    if levels.hum:
        steps.append(("bandreject", dict(f=levels.hum, width_type="h", width=5 + strength)))
    steps.append(("highpass", dict(f=(75 if levels.hum else 55) + 10 * strength)))
    if levels.floor > -75:
        reduction = (8 if levels.floor > -43 else 5) + strength * 3
        if breaths:
            reduction = max(1, reduction / 2)
        steps.append(("afftdn", dict(nr=reduction, nf=max(-78, min(-20, round(levels.floor))), gs=4)))
    if mode == "louder":
        # A fixed gain where there is headroom, level out widely varying
        # passages gently, otherwise let loudnorm guard the true peak.
        target = -18 + 3 * strength
        gain = max(0, min(18, target - levels.loud))
        if levels.spread > 14 and levels.loud > -28:
            steps.append(("dynaudnorm", dict(f=250, g=9, p=.9, m=3 + strength, r=10 ** (target / 20))))
        elif gain and levels.peak + gain > -2:
            steps.append(("loudnorm", dict(I=target, TP=-2, LRA=11)))
        elif gain:
            steps.append(("volume", dict(volume=f"{gain:g}dB")))
    if levels.peak > -2 and not any(name in ("loudnorm", "dynaudnorm") for name, _ in steps):
        steps.append(("alimiter", dict(limit=.95, level=0, latency=1)))
    return steps
