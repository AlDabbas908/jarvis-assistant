"""Find the notes of a hum, sung syllables or a whistle. Only the score in beats leaves this module."""
from __future__ import annotations

import numpy as np

RATE = 16_000
LIMIT = 45
HOP = 160
SCALES = {"major": (0, 2, 4, 5, 7, 9, 11), "minor": (0, 2, 3, 5, 7, 8, 10)}


def _pitches(audio):
    """YIN's cumulative difference, in small batches. Each lag compares the same 512 samples."""
    size, lag = 512, 246  # down to 65 Hz
    padded = np.pad(audio, (size // 2, size // 2 + lag))
    frames = np.lib.stride_tricks.sliding_window_view(padded, size + lag)[::HOP]
    notes = np.full(len(frames), np.nan)
    levels = np.zeros(len(frames))
    for first in range(0, len(frames), 96):
        x = frames[first:first + 96]
        energy = np.pad(np.cumsum(x * x, axis=1, dtype=np.float64), ((0, 0), (1, 0)))
        corr = np.fft.irfft(np.fft.rfft(x, 1024) * np.fft.rfft(x[:, :size], 1024).conj(), 1024)
        diff = np.maximum(0, energy[:, size, None] + energy[:, size+1:] - energy[:, 1:lag+1] - 2 * corr[:, 1:lag+1])
        yin = diff * np.arange(1, lag + 1) / np.maximum(1e-12, np.cumsum(diff, axis=1))
        # First good local minimum, rather than an equally good multiple of the period.
        minima = (yin[:, 1:-1] < .20) & (yin[:, 1:-1] <= yin[:, :-2]) & (yin[:, 1:-1] < yin[:, 2:])
        minima[:, :5] = False
        row = np.arange(len(x))
        i = np.argmax(minima, axis=1) + 1
        a, b, c = yin[row, i-1], yin[row, i], yin[row, i+1]
        period = i + 1 + np.clip(.5 * (a-c) / np.maximum(a - 2*b + c, 1e-10), -.5, .5)
        notes[first:first+len(x)] = np.where(minima.any(axis=1), 69 + 12*np.log2(RATE / period / 440), np.nan)
        levels[first:first+len(x)] = np.sqrt(np.mean(x[:, 176:336] ** 2, axis=1))
    notes[levels < max(.0008, np.percentile(levels, 90) * .045)] = np.nan
    return notes, levels


def _phrases(pitch, level):
    # A short jump of an octave between like notes is usually a lost fundamental.
    rounded = np.rint(pitch)
    marks = np.where(np.isfinite(rounded), rounded, -1).astype(int)
    edges = np.r_[0, np.flatnonzero(np.diff(marks)) + 1, len(marks)]
    for a, b in zip(edges[1:-2], edges[2:-1]):
        if b-a <= 7 and marks[a-1] == marks[b] and abs(marks[a]-marks[b]) == 12:
            pitch[a:b] += marks[b] - marks[a]
    phrases = []
    start = 0
    while start < len(pitch):
        if not np.isfinite(pitch[start]):
            start += 1
            continue
        end = start + 1
        while end < len(pitch) and np.isfinite(pitch[end]):
            recent = pitch[max(start, end-7):end]
            following = pitch[end:end+4]
            if len(following) == 4 and np.all(np.isfinite(following)) and abs(np.median(following) - np.median(recent)) > .85 and abs(pitch[end] - np.median(recent)) > .65:
                break
            # A fresh attack after a dip can repeat the very same pitch.
            if end-start >= 8 and level[end] < .35 * max(level[end-6:end]) and level[end] == min(level[end-2:end+3]) and max(level[end:end+6]) > 3 * level[end]:
                break
            end += 1
        if end-start >= 7:
            phrases.append((start*.01, end*.01, float(np.median(pitch[start:end])), float(np.median(level[start:end]))))
        start = end
    return phrases


def _tempo(starts):
    if len(starts) < 3:
        return 108
    bpm = np.arange(60, 171)
    beats = (np.asarray(starts) - starts[0])[:, None] * bpm / 60
    # Prefer beats and eighths to a fit that puts every other onset on a sixteenth.
    error = np.mean(abs(beats*2 - np.rint(beats*2)) + .23*abs(beats-np.rint(beats)), axis=0)
    best = int(bpm[np.argmin(error + .075 * np.abs(np.log2(bpm/108)))])
    # A slow tune also fits a beat twice as fast, with drums that race under it.
    return round(best / 2) if best >= 120 and np.median(np.diff(starts)) * best / 60 > 1.5 else best


def _key(phrases):
    weights = np.zeros(12)
    for a, b, pitch, _ in phrases:
        weights[round(pitch) % 12] += b-a
    # Relative major and minor share their notes. Their tonic and third, especially
    # at the end of the phrase, help tell them apart.
    last = round(phrases[-1][2]) % 12
    def fit(pair):
        root, mode = pair
        pcs = [(root+n) % 12 for n in SCALES[mode]]
        return weights[pcs].sum() + .22*weights[root] + .08*weights[pcs[2]] + .12*weights.sum()*(root == last)
    return max(((r, mode) for r in range(12) for mode in SCALES), key=fit)


def score(audio):
    x = np.asarray(audio[:RATE*LIMIT], dtype=np.float32)
    if x.ndim != 1 or len(x) < RATE//5 or not np.isfinite(x).all():
        raise ValueError("I couldn't hear a clear tune, sir.")
    phrases = _phrases(*_pitches(x - x.mean()))
    if not phrases or sum(b-a for a, b, _, _ in phrases) < .22:
        raise ValueError("I couldn't hear a clear tune, sir.")
    tempo = _tempo([a for a, *_ in phrases])
    root, mode = _key(phrases)
    notes = []
    loud = max(v for _, _, _, v in phrases)
    for a, b, pitch, v in phrases:
        midi = round(pitch)
        # Keep deliberate chromatic notes. A note between keys can lean into the scale.
        if abs(pitch-midi) > .30:
            midi = min((p for p in range(midi-1, midi+2) if (p-root)%12 in SCALES[mode]), key=lambda p: abs(p-pitch), default=midi)
        start = round((a-phrases[0][0])*tempo/60*4)/4
        length = max(.25, round((b-a)*tempo/60*4)/4)
        if notes and start <= notes[-1][0]:
            start = notes[-1][0] + .25
        if notes:
            notes[-1][1] = min(notes[-1][1], start-notes[-1][0])
        notes.append([start, length, midi, round(.65+.35*v/loud, 3)])
    return {"notes": notes, "bpm": tempo, "root": root, "mode": mode}
