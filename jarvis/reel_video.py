"""The video work for a highlight reel (see reels.py), with the FFmpeg that speech recognition already brings along (PyAV).

It only reads the clips, and writes one new file. It runs as its own low-priority program, so a game goes first:
    python -m jarvis.reel_video look <clip>          the moments in it that stand out
    python -m jarvis.reel_video make <job> <reel>    the reel. The job is a JSON file, see make()
Each prints one line of JSON.
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import numpy as np

from . import reel_music
from .replay_video import LOOKS, _begins, _open, liveliness
from .reel_music import RATE

APART = 10.0           # seconds between two moments of one clip
MOST_IN_ONE = 3        # moments taken from one clip
SHOT = (3.0, 9.0)      # how long a shot may be, in seconds
FADE = 1.0             # to black, at the end
FULL = 1080            # the highest picture
GAME, AT_PEAK = .4, .95     # how loud the game is under the music, and at the moment itself
AUDIO = 192_000
HEARD = 100            # looks a second at how loud a clip is


# ---------- what is worth seeing ----------
def _loudness(path: Path, start: float, seconds: float) -> np.ndarray:
    """How loud a clip is, HEARD times a second, from 0 to 1 at its loudest. Empty if it has no sound."""
    try:
        sound = reel_music.read(path, start, seconds).mean(1)
    except ValueError:
        return np.zeros(0)
    step = RATE // HEARD
    level = np.sqrt((sound[:len(sound) // step * step].reshape(-1, step) ** 2).mean(1))
    return level / level.max() if len(level) and level.max() > .003 else np.zeros(0)


def standing_out(look: dict, loud: np.ndarray) -> list[dict]:
    """[{"at", "score"}] from what liveliness() and _loudness() say of a clip: where the sound jumps and the picture moves most, the best first."""
    motion = np.array(look["motion"])
    n, every = len(motion), HEARD / LOOKS
    if not n:
        return []
    sound = np.array([loud[int(i * every):int((i + 1) * every) + 1].max(initial=0) for i in range(n)])

    def rise(a):
        return np.array([max(0.0, a[i] - a[max(0, i - LOOKS):i].mean()) if i else 0.0 for i in range(n)])
    # how much it jumps, and how much goes on in the second and a half after it
    goes_on = np.array([(.5 * motion[i:i + 12] + .5 * sound[i:i + 12]).sum() / 12 for i in range(n)])
    score = rise(sound) + .5 * rise(motion) + .6 * goes_on
    ends = np.arange(n) / LOOKS
    score[(ends < .5) | (ends > ends[-1] - .7)] = 0  # nothing to see before it, or after
    long = look["seconds"] - look["from"]
    if long <= 120:  # "clip that" is said just after it happened
        score *= .75 + .25 * ends / max(long, 1)
    out = []
    for i in np.argsort(-score, kind="stable"):
        at = look["from"] + _starts(loud, i / LOOKS)
        if len(out) >= MOST_IN_ONE or score[i] <= (.7 * out[0]["score"] if out else .1):
            break
        if all(abs(at - o["at"]) >= APART for o in out):
            out.append({"at": round(float(at), 2), "score": round(float(score[i]), 3)})
    return out


def _starts(loud: np.ndarray, at: float) -> float:
    """The hundredth of a second near `at` at which a sound sets in: that is what goes on the beat."""
    a = max(5, int((at - .5) * HEARD))
    near = [loud[i:i + 5].mean() - loud[i - 5:i].mean() for i in range(a, min(len(loud) - 5, int((at + .25) * HEARD)))]
    return (a + int(np.argmax(near))) / HEARD if near and max(near) > .05 else at + .5 / LOOKS


def look(path: Path) -> dict:
    seen = liveliness(path, 99.5)  # what stands out may last only a moment
    return {"seconds": seen["seconds"], "from": seen["from"], "moments": standing_out(seen, _loudness(path, seen["from"], seen["seconds"] - seen["from"]))}


# ---------- the cut ----------
@dataclass
class Shot:
    path: str
    start: float     # in the clip, in seconds
    peak: float
    first: int       # the beat of the music it comes in on
    beats: int
    lead: int        # beats before its moment, which lands on one


def _lead(beats: int) -> int:
    """Where in a shot its moment goes: on the first beat of a bar, past the middle."""
    return 2 if beats < 8 else -(-beats // 8) * 4


def _fits(m: dict, beats: int, beat: float) -> int | None:
    """The beats before a moment for which a shot stays inside its clip, as near to the usual as can be."""
    ok = [n for n in range(1, beats) if m["at"] - n * beat >= m["from"] - .01 and m["at"] + (beats - n) * beat <= m["to"] + .01]
    return min(ok, key=lambda n: (abs(n - _lead(beats)), n)) if ok else None


def _bounded(moments: list[dict]) -> list[dict]:
    """Each with how much of its clip is its own ("from", "to"), so that nothing is seen twice."""
    out = []
    for m in moments:
        near = [o["at"] for o in moments if o["path"] == m["path"] and o is not m]
        before, after = [a for a in near if a < m["at"]], [a for a in near if a > m["at"]]
        out.append({**m, "from": max([m["from"], *((a + m["at"]) / 2 for a in before)]), "to": min([m["seconds"], *((a + m["at"]) / 2 for a in after)])})
    return out


def plan(moments: list[dict], seconds: float, beat: float) -> list[Shot]:
    """The shots of a reel of about that length, to music with a beat every `beat` seconds. The best moment comes last, the next best first,
    and the others in the order they were played. moments: "path", "at", "score", "from", "seconds" (of the clip) and "made"."""
    chosen, last = sorted(moments, key=lambda m: -m["score"]), []
    sizes = [n for n in range(4, 65, 4) if SHOT[0] <= n * beat <= SHOT[1]] or [4]
    while chosen:
        ready = _bounded(chosen)
        usual = min(sizes, key=lambda n: abs(n * beat - seconds / len(chosen)))
        for size in [n for n in reversed(sizes) if n <= usual]:
            fitting = [(m, *next(((n, lead) for n in range(size, 3, -4) for lead in [_fits(m, n, beat)] if lead), (0, 0))) for m in ready]
            last = [f for f in fitting if f[1]]
            if sum(n for _, n, _ in last) * beat <= seconds * 1.12:
                break
        else:
            if len(chosen) > 1:
                chosen = chosen[:-1]
                continue
        break
    if not last:
        return []
    middle = sorted(last[2:], key=lambda x: (x[0]["made"], x[0]["at"]))
    out, at = [], 0
    for m, n, lead in ([last[1]] if len(last) > 1 else []) + middle + [last[0]]:
        out.append(Shot(m["path"], m["at"] - lead * beat, m["at"], at, n, lead))
        at += n
    return out


def drops(shots: list[Shot]) -> list[int]:
    """The beats the music builds up to: the first moment and the last."""
    return sorted({s.first + s.lead for s in (shots[0], shots[-1])})


def score(shots: list[Shot], music: dict, beat: float) -> tuple[np.ndarray, list[float]]:
    """(the music, the time of each beat, with one more for the end)."""
    beats = shots[-1].first + shots[-1].beats
    if not music.get("file"):
        return reel_music.tune(music["style"], music["seed"], beats, drops(shots))
    sound, times, levels = music["heard"]
    first = reel_music.best_part(levels, beats, drops(shots)[0])
    start = times[first]
    return reel_music.even(sound[int(start * RATE):int((times[first + beats] + .5) * RATE)]), [t - start for t in times[first:first + beats + 1]]


# ---------- the picture ----------
def _frames(path: Path, start: float, fps: Fraction, count: int):
    """`count` pictures of a clip from `start` on, `fps` a second, whatever it was recorded at."""
    with _open(path) as f:
        video, origin = f.streams.video[0], _begins(f)
        f.seek(int((origin + start) * 1_000_000), backward=True)
        now, sent = None, 0
        for frame in f.decode(video):
            if frame.time is None:
                continue
            at = frame.time - origin
            while now is not None and sent < count and start + float(sent / fps) < at - .0005:
                yield now
                sent += 1
            now = frame
            if sent >= count:
                return
        while now is not None and sent < count:  # the last picture stands
            yield now
            sent += 1


class _Fit:
    """Each picture brought to the size of the reel, with black beside it where its shape is another."""

    def __init__(self, width: int, height: int):
        self.width, self.height = width, height

    def __call__(self, frame):
        import av

        part = min(self.width / frame.width, self.height / frame.height)
        w, h = round(frame.width * part / 2) * 2, round(frame.height * part / 2) * 2
        if self.width - w <= self.width * .02 and self.height - h <= self.height * .02:
            return frame.reformat(width=self.width, height=self.height, format="yuv420p")
        small = frame.reformat(width=w, height=h, format="yuv420p").to_ndarray()
        whole = np.full((self.height * 3 // 2, self.width), 128, np.uint8)
        whole[:self.height] = 16
        x, y = (self.width - w) // 4 * 2, (self.height - h) // 4 * 2
        whole[y:y + h, x:x + w] = small[:h]
        # the two colours lie below the picture, half as wide and high, two rows of them to a row
        for n in (0, 1):
            into = whole[self.height + n * self.height // 4:self.height + (n + 1) * self.height // 4].reshape(self.height // 2, self.width // 2)
            into[y // 2:(y + h) // 2, x // 2:(x + w) // 2] = small[h + n * h // 4:h + (n + 1) * h // 4].reshape(h // 2, w // 2)
        return av.VideoFrame.from_ndarray(whole, format="yuv420p")


def _dimmed(frame, light: float):
    """The picture at `light` of its brightness: 0 is black, more than 1 a flash."""
    import av

    a, h = frame.to_ndarray(), frame.height
    table = np.arange(256, dtype=np.float32)
    luma = np.clip((table - 16) * min(1, light) + 16 + max(0, light - 1) * 235, 16, 235) if light != 1 else table
    chroma = (table - 128) * min(1, light) + 128
    a[:h], a[h:] = luma.astype(np.uint8)[a[:h]], chroma.round().astype(np.uint8)[a[h:]]
    return av.VideoFrame.from_ndarray(a, format="yuv420p")


def _light(at: float, total: float, hits: list[float]) -> float:
    """How bright the reel is at a time: up from black, down to it, and a short flash at each of `hits`."""
    fade = min(1.0, at / .3 + .05, max(0.0, (total - at) / FADE))
    flash = max((.3 * (1 - (at - h) / .14) for h in hits if 0 <= at - h < .14), default=0)
    return fade if fade < 1 else 1 + flash


def _size(paths) -> tuple[int, int, Fraction]:
    """Width, height and pictures a second: 16:9, as sharp and smooth as the best of the clips, up to 1080p60."""
    high = fast = 0
    for p in set(paths):
        with _open(Path(p)) as f:
            v = f.streams.video[0]
            c = v.codec_context
            high, fast = max(high, min(c.height, round(c.width * 9 / 16))), max(fast, float(v.average_rate or 30))
    height = min(FULL, max(360, high)) // 4 * 4
    return round(height * 16 / 9 / 4) * 4, height, Fraction(60 if fast > 40 else 30)


# ---------- the sound ----------
def _mixed(shots: list[Shot], times: list[float], music: np.ndarray, game: bool, total: float) -> np.ndarray:
    n = int(total * RATE)
    out = np.zeros((n, 2), np.float32)
    if game:
        for s in shots:
            a, b = int(times[s.first] * RATE), min(n, int(times[s.first + s.beats] * RATE))
            try:
                heard = reel_music.read(Path(s.path), max(0.0, s.start), (b - a) / RATE)[:b - a]
            except ValueError:
                continue  # a clip with no sound
            top = np.percentile(np.abs(heard), 99.5) if len(heard) else 0
            if top < .003:
                continue
            t = np.arange(len(heard), dtype=np.float32) / RATE
            near = np.clip(np.minimum((t - (s.peak - s.start) + .5) / .3, (s.peak - s.start + 1.6 - t) / .6), 0, 1)
            edge = np.clip(np.minimum(t, (len(heard) / RATE - t)) / .015, 0, 1)  # a cut that doesn't click
            out[a:a + len(heard)] = heard * min(8, .6 / top) * ((GAME + (AT_PEAK - GAME) * near) * edge)[:, None]
    m = music[:n]
    out[:len(m)] += (.75 if game else 1) * m
    end = int(FADE * RATE)
    out[-end:] *= np.linspace(1, 0, end, dtype=np.float32)[:, None]
    out = np.tanh(out) if game else out
    return out


# ---------- all of it ----------
def make(job: dict, out: Path) -> dict:
    """job: "moments" (see plan()), "target" (seconds), "music" ({"style", "seed"}, or {"file"}, and "none" to leave it out) and "game", whether the game is heard.
    Returns {"seconds", "shots": [{"path", "at"}]}."""
    music = dict(job["music"])
    if music.get("file"):
        sound = reel_music.read(Path(music["file"]))
        times, levels = reel_music.hear_beats(sound)
        music["heard"] = sound, times, levels
        beat = float(np.median(np.diff(times)))
        target = min(job["target"], (times[-1] - times[0]) * .95)
    else:
        beat, target = 60 / reel_music.STYLES[music["style"]].bpm, job["target"]
    shots = plan(job["moments"], target, beat)
    if not shots:
        raise ValueError("none of the clips is long enough")
    tune, times = score(shots, music, beat)
    if music.get("none"):  # cut to it all the same
        tune = tune * 0
    for s in shots:  # a song isn't as steady as a clock
        s.start = max(0.0, s.peak - (times[s.first + s.lead] - times[s.first]))
    total = times[-1]
    _write(shots, times, _mixed(shots, times, tune, job.get("game", True), total), out)
    return {"seconds": round(total, 1), "shots": [{"path": s.path, "at": s.peak} for s in shots]}


def _write(shots: list[Shot], times: list[float], sound: np.ndarray, out: Path):
    """On the graphics card's own video encoder, or else on the processor."""
    import av

    width, height, fps = _size([s.path for s in shots])
    rate = int(width * height * (float(fps) / 30) ** .5 * 4)  # 12 megabits a second for 1080p60
    fit, hits = _Fit(width, height), [times[d] for d in drops(shots)]
    for codec, options in (("h264_nvenc", {"preset": "p5", "rc": "vbr"}), ("libx264", {"preset": "veryfast"})):
        try:
            with av.open(str(out), "w", options={"movflags": "faststart"}) as f:
                v = f.add_stream(codec, rate=fps, options={**options, "maxrate": str(int(rate * 1.5)), "bufsize": str(rate * 2)})
                c = v.codec_context
                c.width, c.height, c.pix_fmt, c.bit_rate, c.time_base = width, height, "yuv420p", rate, 1 / fps
                c.color_range, c.colorspace, c.color_primaries, c.color_trc = 1, 1, 1, 1  # what games are recorded in
                a = f.add_stream("aac", rate=RATE, layout="stereo")
                a.codec_context.bit_rate = AUDIO
                sent, heard, total = 0, 0, times[-1]
                for s in shots:
                    until = round(times[s.first + s.beats] * fps)
                    for frame in _frames(Path(s.path), s.start, fps, until - sent):
                        light = _light(sent / float(fps), total, hits)
                        frame = fit(frame)
                        if abs(light - 1) > .004:
                            frame = _dimmed(frame, light)
                        frame.pts, frame.time_base, frame.pict_type = sent, 1 / fps, 0
                        f.mux(v.encode(frame))
                        sent += 1
                        heard = _sound_up_to(f, a, sound, heard, int(sent / fps * RATE))
                    if sent != until:
                        raise ValueError(f"{Path(s.path).name} couldn't be read there")
                f.mux(v.encode())
                _sound_up_to(f, a, sound, heard, len(sound), True)
                f.mux(a.encode())
            return
        except (av.FFmpegError, ValueError) as e:  # ValueError: this FFmpeg has no such codec
            if codec == "libx264":
                raise ValueError(str(e)) from e
            print(f"[reel] not on the graphics card: {e}", file=sys.stderr)


def _sound_up_to(f, stream, sound, heard: int, until: int, all_of_it: bool = False) -> int:
    import av

    while heard < len(sound) and (heard + 1024 <= until or all_of_it):
        piece = av.AudioFrame.from_ndarray(np.ascontiguousarray(sound[heard:heard + 1024].T), format="fltp", layout="stereo")
        piece.sample_rate, piece.time_base, piece.pts = RATE, Fraction(1, RATE), heard
        f.mux(stream.encode(piece))
        heard += piece.samples
    return heard


if __name__ == "__main__":
    if sys.argv[1] == "look":
        print(json.dumps(look(Path(sys.argv[2]))))
    else:
        print(json.dumps(make(json.loads(Path(sys.argv[2]).read_text(encoding="utf-8")), Path(sys.argv[3]))))
