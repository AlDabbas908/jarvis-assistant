"""The music under a highlight reel (reels.py): a tune he makes up, or a song file of the user's own, with where its beats are.

His own tunes are worked out here from sine waves and noise. No recording and no sample goes into them, so there is nobody to ask before a
reel is shared. Each week gets another key, other chords and another melody. They are written for the reel: they build up to the
beats in `drops`, where the best of a clip is to land.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

RATE = 48_000
TAIL = 1.5             # seconds the last note rings on
LONGEST_SONG = 600     # seconds of the user's song that are looked at
SLOWEST, FASTEST = 70, 180   # beats a minute that are looked for in it


@dataclass(frozen=True)
class Style:
    bpm: int
    kick: str          # a bar in sixteenths: x is a hit
    clap: str
    hat: str
    bass: str
    lead: tuple        # how strong each overtone of the melody is
    swing: float = 0.0
    drums: float = 1.0


STYLES = {
    "fast": Style(128, "x...x...x...x...", "....x.......x...", "..x...x...x...x.", "..xx..xx..xx..xx", (1, .5, .33, .25, .2, .16, .14, .12)),
    "heavy": Style(142, "x.....x...x.....", "........x.......", "x.x.x.xxx.x.xxxx", "x.....x...x.....", (1, 0, .6, 0, .25, 0, .1)),
    "calm": Style(92, "x......xx.......", "....x.......x...", "x.x.x.x.x.x.x.x.", "x.....x.x.......", (1, .25, .08), .12, .6),
}
_CHORDS = ((0, 5, 2, 6), (0, 3, 5, 4), (0, 5, 3, 4), (0, 2, 6, 5))  # steps of the scale
_MINOR = (0, 2, 3, 5, 7, 8, 10)


def _hertz(root: int, step: int) -> float:
    octave, at = divmod(step, 7)
    return 440 * 2 ** ((root + 12 * octave + _MINOR[at] - 69) / 12)


def _time(seconds: float) -> np.ndarray:
    return np.arange(int(seconds * RATE), dtype=np.float32) / RATE


def _note(hertz: float, seconds: float, overtones, fade: float, attack: float = .004) -> np.ndarray:
    """One note. Its higher overtones die away first, as a plucked string's do."""
    t, out = _time(seconds), 0
    for n, strength in enumerate(overtones, 1):
        if strength and hertz * n < 16_000:
            out = out + strength * np.sin(2 * np.pi * hertz * n * t) * np.exp(-t * fade * (1 + .5 * (n - 1)))
    return out * np.minimum(1, t / attack) * np.minimum(1, (seconds - t) / .01)


class _Tape:
    """Sounds laid down at their times, in stereo."""

    def __init__(self, seconds: float):
        self.sound = np.zeros((int(seconds * RATE), 2), np.float32)

    def put(self, sound: np.ndarray, at: float, loud: float, side: float = 0.0):
        first = int(at * RATE)
        n = min(len(sound), len(self.sound) - first)
        if first >= 0 and n > 0:
            self.sound[first:first + n] += loud * sound[:n, None] * np.array([1 - max(0, side), 1 + min(0, side)], np.float32)


def _bright(noise: np.ndarray, times: int = 1) -> np.ndarray:
    """Noise with its low end taken out."""
    for _ in range(times):
        noise = np.diff(noise, prepend=0) * .7
    return noise


def _room(sound: np.ndarray, rng, seconds: float = 1.4) -> np.ndarray:
    """The echo of a hall."""
    t = _time(seconds)
    size = 1 << (len(sound) + len(t) - 1).bit_length()
    out = np.empty_like(sound)
    for side in (0, 1):
        hall = rng.standard_normal(len(t)).astype(np.float32) * np.exp(-t * 4.5)
        hall /= np.sqrt((hall ** 2).sum())
        out[:, side] = np.fft.irfft(np.fft.rfft(sound[:, side], size) * np.fft.rfft(hall, size), size)[:len(sound)]
    return out


def tune(style: str, seed: int, beats: int, drops: list[int]) -> tuple[np.ndarray, list[float]]:
    """(the sound, the time of each beat, with one more for the end). It is quiet up to the first of `drops`, and holds its breath for a
    bar before each of the others."""
    s, rng = STYLES[style], np.random.default_rng(seed)
    beat, sixteenth = 60 / s.bpm, 15 / s.bpm
    times = [i * beat for i in range(beats + 1)]
    root, chords = int(rng.integers(43, 51)), _CHORDS[rng.integers(len(_CHORDS))]
    drums, music = _Tape(times[-1] + TAIL), _Tape(times[-1] + TAIL)
    first = drops[0] if drops else 0
    still = {b for d in drops[1:] for b in range(max(first, d - 4), d)}  # beats without drums

    t = _time(.32)
    kick = np.sin(2 * np.pi * (46 * t + 5.2 * (1 - np.exp(-t * 32)))) * np.exp(-t * 11) + .3 * np.exp(-t * 400)
    t = _time(.22)
    clap = _bright(rng.standard_normal(len(t)), 1) * (np.exp(-t * 26) + .7 * np.exp(-((t - .012) / .004) ** 2)) * .6
    t = _time(.06)
    hat = _bright(rng.standard_normal(len(t)), 3) * np.exp(-t * 80)
    t = _time(2.2)
    boom = np.sin(2 * np.pi * (36 * t + 6 * (1 - np.exp(-t * 9)))) * np.exp(-t * 2.2)
    crash = _bright(rng.standard_normal(len(t)), 2) * np.exp(-t * 2.4)

    tones = [int(x) for x in rng.choice([0, 2, 4, 7, 9, 11], 8)]  # the melody's steps above the chord, the same two beats all through
    plays = rng.random(8) < .7
    plays[0] = True
    for b in range(beats):
        at, bar, inside = times[b], b // 4, b % 4
        chord, full = chords[bar % 4], b >= first and b not in still
        last = b >= beats - 2
        if inside == 0:
            long = min(4 * beat, times[-1] - at + TAIL) + .15
            for i, step in enumerate((0, 2, 4)):
                for off, side in ((-.003, -.6), (.003, .6)):  # a hair apart, which makes it wide
                    music.put(_note(_hertz(root + 12, chord + step) * (1 + off), long, (1, .4, .2, .1), .35, .12), at, .055 if full else .07, side)
        for q in range(4):
            i = inside * 4 + q
            when = at + (q + (s.swing if q % 2 else 0)) * sixteenth
            if plays[i % 8] and (b >= first // 2 or q == 0):
                music.put(_note(_hertz(root + 24, chord + tones[i % 8]), .5, s.lead if full else s.lead[:2], 7), when, .11 if full else .07, .45 if i % 2 else -.45)
            if not full or last:
                continue
            if s.kick[i] == "x":
                drums.put(kick, when, .8 * s.drums)
            if s.clap[i] == "x":
                drums.put(clap, when, .5 * s.drums)
            if s.hat[i] == "x":
                drums.put(hat, when, (.35 if q == 2 else .22) * s.drums, .25)
            if s.bass[i] == "x":
                music.put(_note(_hertz(root - 12, chord), 1.5 * sixteenth if style == "fast" else 3 * sixteenth, (1, .5, .3, .18, .1), 3), when, .3)
    for d in drops:
        if d:
            up = min(4, d) * beat
            t = _time(up)
            drums.put(_bright(rng.standard_normal(len(t)), 2) * (t / up) ** 3, times[d] - up, .35 * s.drums)
        drums.put(boom, times[d], .6 * s.drums)
        drums.put(crash, times[d], .3 * s.drums)
    drums.put(boom, times[-1], .5 * s.drums)
    for i, step in enumerate((0, 2, 4, 7)):
        music.put(_note(_hertz(root + 12, chords[0] + step), TAIL, s.lead, 2), times[-1], .08)

    # the music gives way to each kick, which is what makes it pump
    since = np.full(len(music.sound), 1.0, np.float32)
    for b in range(first, beats):
        for q in range(4):
            if b not in still and b < beats - 2 and s.kick[b % 4 * 4 + q] == "x":
                at = int((times[b] + q * sixteenth) * RATE)
                dip = 1 - .6 * np.exp(-_time(.3) * 12)
                since[at:at + len(dip)] = np.minimum(since[at:at + len(dip)], dip[:max(0, len(since) - at)])
    for d in drops:  # and is held back before what it builds up to
        at, was = int(times[d] * RATE), int(times[max(0, d - 4 if d != first else 0)] * RATE)
        since[was:at] *= .55
    mixed = (music.sound + .3 * _room(music.sound, rng)) * since[:, None] + drums.sound
    return even(mixed), times


def even(sound: np.ndarray, peak: float = .89) -> np.ndarray:
    """As loud as it goes: the few highest peaks are rounded off, not cut."""
    top = np.percentile(np.abs(sound[::7]), 99.7) if sound.size else 0
    return (peak * np.tanh(sound / top * .9) if top else sound).astype(np.float32)


# ---------- a song of the user's own ----------
def read(path: Path, start: float = 0.0, seconds: float = LONGEST_SONG) -> np.ndarray:
    """The sound of a file, 48,000 times a second in stereo."""
    import av

    with av.open(str(path)) as f:
        if not f.streams.audio:
            raise ValueError("there is no sound in that file")
        track, turn, out, got = f.streams.audio[0], av.AudioResampler(format="fltp", layout="stereo", rate=RATE), [], 0
        origin = (f.start_time or 0) / av.time_base
        if start:
            f.seek(int((origin + start) * av.time_base))
        skip = None
        for frame in f.decode(track):
            if skip is None:
                skip = max(0, round((start - ((frame.time or 0) - origin)) * RATE))
            for piece in turn.resample(frame):
                out.append(piece.to_ndarray().T)
                got += len(out[-1])
            if got >= skip + seconds * RATE:
                break
    return np.concatenate(out)[skip:skip + int(seconds * RATE)].astype(np.float32) if out else np.zeros((0, 2), np.float32)


HOP = 256
_LISTEN = RATE // 2


def _onsets(sound: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """How much starts in each moment, in all and in the bass, and how loud it is. A moment is HOP samples at half RATE."""
    low = sound.mean(1)
    low = (low[:len(low) // 2 * 2:2] + low[1:len(low) // 2 * 2:2]) / 2
    size, window = 1024, np.hanning(1024).astype(np.float32)
    n = max(0, (len(low) - size) // HOP + 1)
    edges = np.unique(np.geomspace(2, size // 2, 32).astype(int))
    bands = np.empty((n, len(edges) - 1), np.float32)
    for i in range(0, n, 2048):
        rows = low[(np.arange(i, min(n, i + 2048)) * HOP)[:, None] + np.arange(size)] * window
        power = np.abs(np.fft.rfft(rows)) ** 2
        bands[i:i + len(rows)] = np.add.reduceat(power, edges[:-1], axis=1)
    loud = np.sqrt(bands.sum(1))
    rise = np.maximum(0, np.diff(np.log1p(bands / (bands.mean() or 1) * 100), axis=0, prepend=np.zeros((1, bands.shape[1]), np.float32)))
    if n:
        rise[0] = 0
    deep = np.sqrt(bands[:, :6].sum(1))  # as it is, so that a big drum counts for more than a bass note
    return rise.sum(1), np.maximum(0, np.diff(deep, prepend=deep[:1])), loud


def hear_beats(sound: np.ndarray) -> tuple[list[float], np.ndarray]:
    """(the time of each beat of a song, how loud it is from each to the next). The first one starts a bar, as far as he can tell.
    Raises ValueError when it has no beat to speak of."""
    onset, bass, loud = _onsets(sound)
    per = _LISTEN / HOP
    if len(onset) < 6 * per or onset.max() <= 0:
        raise ValueError("that song is too short, or has no beat")
    o = onset / onset.std() + 1.5 * bass / (bass.std() or 1)  # the drum that keeps the beat is a low one: hi-hats fall between
    o = o - np.convolve(o, np.ones(int(per)) / int(per), "same")
    o = np.maximum(0, o) / (o.std() or 1)
    lags = np.arange(int(per * 60 / FASTEST), int(per * 60 / SLOWEST) + 2)
    size = 1 << (2 * len(o)).bit_length()
    alike = np.fft.irfft(np.abs(np.fft.rfft(o, size)) ** 2, size)
    # a beat also comes round after two and four, which tells it from what is between the beats
    score = [(alike[k] + .5 * alike[2 * k - 1:2 * k + 2].max() + .5 * alike[4 * k - 2:4 * k + 3].max()) * np.exp(-.5 * (np.log2(60 * per / k / 120) / .6) ** 2) for k in lags]
    gap = int(lags[int(np.argmax(score))])
    if alike[gap] < .05 * alike[0]:
        raise ValueError("that song has no steady beat")
    four = 4 * gap - 3 + int(np.argmax(alike[4 * gap - 3:4 * gap + 4]))
    gap = four / 4
    # the row of beats that hits most, each about one gap after the last
    back = np.arange(-round(gap * 1.5), -round(gap * .6) + 1)
    cost = -80 * np.log(-back / gap) ** 2
    best, came = o.copy(), np.full(len(o), -1)
    for i in range(len(o)):
        frm = i + back
        ok = frm >= 0
        if ok.any():
            got = best[frm[ok]] + cost[ok]
            k = int(np.argmax(got))
            if got[k] > 0:
                best[i] += got[k]
                came[i] = frm[ok][k]
    at = int(len(o) - 1 - round(gap) + np.argmax(best[-round(gap) - 1:]))
    beats = []
    while at >= 0:
        beats.append(at)
        at = int(came[at])
    beats = np.array(beats[::-1])
    if len(beats) < 12:
        raise ValueError("that song has no steady beat")
    hit = np.array([bass[max(0, b - 2):b + 3].max() + .3 * o[max(0, b - 2):b + 3].max() for b in beats])
    bar = int(np.argmax([hit[i::4].mean() for i in range(4)]))
    beats = beats[bar:]
    levels = np.array([loud[a:b].mean() for a, b in zip(beats, beats[1:])])
    return [float((b * HOP + 512) / _LISTEN) for b in beats], levels


def best_part(levels: np.ndarray, beats: int, drop: int) -> int:
    """The beat of a song to start from: a bar where, `drop` beats on, it gets louder the most and stays so."""
    last = len(levels) - beats
    if last < 0:
        raise ValueError("that song is too short")
    top = np.percentile(levels, 95) or 1
    worth = {}
    for i in range(0, last + 1, 4):
        d = i + drop
        before, after = levels[i:d].mean() if drop else 0, levels[d:d + 16].mean()
        worth[i] = (after - .7 * before + .5 * levels[d:i + beats].mean()) / top
    return max(worth, key=worth.get)
