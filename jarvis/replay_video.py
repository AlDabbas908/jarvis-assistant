"""The video work for going through a game clip (see replays.py), with the FFmpeg that speech recognition already brings along (PyAV).

It only ever reads a saved file, never the game or its window. It runs as its own low-priority program and writes to a folder:
    python -m jarvis.replay_video look <clip> <folder>                          how lively each moment is, and sheets of frames from all of it
    python -m jarvis.replay_video near <clip> <folder> <s>,<s> <length> <start>  larger frames from just around each of those seconds
    python -m jarvis.replay_video copy <clip> <file>                            a copy that his window can play
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

from . import file_io

LONGEST = 600       # seconds of a clip he goes through: the end of it
LOOKS = 8           # looks a second at how much is going on
BARS = 160          # how finely that is drawn under the clip
SHEET, SHEETS = 9, 12
SMALL, LARGE = 512, 768       # how wide a frame is on a sheet of all of it, and on one from around a moment
AROUND = (-2.0, -1.2, -0.6, 0.0, 0.6, 1.4)  # seconds from the moment
PLAYS = {"h264", "av1", "vp9", "vp8"}       # and in 8 bits: his window is a browser's


def _open(path: Path):
    import av

    f = av.open(str(path))
    if not f.streams.video:
        f.close()
        raise ValueError("there is no picture in that file")
    f.streams.video[0].codec_context.thread_type = "AUTO"
    return f


def _begins(f) -> float:
    return (f.start_time or 0) / 1_000_000


def plays(path: Path) -> bool:
    """Whether a browser can play it as it is."""
    with _open(path) as f:
        c = f.streams.video[0].codec_context
        name = c.name.replace("libdav1d", "av1").replace("libvpx-", "")
        return name in PLAYS and str(c.pix_fmt) in ("yuv420p", "yuvj420p") and path.suffix.lower() in (".mp4", ".m4v", ".webm")


# ---------- how much is going on ----------
def liveliness(path: Path, top: float = 97) -> dict:
    """{"seconds", "from", "motion", "sound"}: how much the picture changes and how loud it is, LOOKS times a second, from 0 to 1.
    top: the percentile that counts as 1."""
    import av
    import numpy as np

    with _open(path) as f:
        video, sound = f.streams.video[0], next(iter(f.streams.audio), None)
        total, origin = (f.duration or 0) / 1_000_000, _begins(f)
        start = max(0.0, total - LONGEST)
        if start:
            f.seek(int((origin + start) * 1_000_000))
        motion, power, heard = {}, {}, {}
        before, due, end = None, start, start
        for frame in f.decode([s for s in (video, sound) if s]):
            if frame.time is None:
                continue
            at = frame.time - origin
            slot = int((at - start) * LOOKS)
            if at < start:
                continue
            if isinstance(frame, av.VideoFrame):
                end = max(end, at)
                if at < due:
                    continue
                due = at + 0.9 / LOOKS
                now = frame.reformat(width=64, height=36, format="gray").to_ndarray().astype(np.float32)
                if before is not None:
                    motion[slot] = max(motion.get(slot, 0.0), float(np.abs(now - before).mean()))
                before = now
            else:
                wave = frame.to_ndarray().astype(np.float32)
                power[slot] = power.get(slot, 0.0) + float((wave ** 2).mean())
                heard[slot] = heard.get(slot, 0) + 1
    if before is None:
        raise ValueError("there is no picture in that file")
    seconds = max(total, end)
    slots = max(1, math.ceil((seconds - start) * LOOKS))

    def scaled(values: dict) -> list[float]:
        a = np.array([values.get(i, 0.0) for i in range(slots)])
        return np.clip(a / (np.percentile(a, top) or a.max() or 1), 0, 1).round(3).tolist()

    return {"seconds": round(seconds, 2), "from": round(start, 2), "motion": scaled(motion),
            "sound": scaled({i: math.sqrt(p / heard[i]) for i, p in power.items()})}


def bars(values: list[float]) -> list[int]:
    """The same in BARS steps from 0 to 99, for drawing."""
    n = len(values)
    return [round(99 * max(values[i * n // BARS:max(i * n // BARS + 1, (i + 1) * n // BARS)])) for i in range(BARS)]


def _rises(values: list[float]) -> list[float]:
    """How much more there is in each look than in the second before it."""
    return [max(0.0, v - sum(values[max(0, i - LOOKS):i]) / max(1, min(i, LOOKS))) for i, v in enumerate(values)]


def loud_at(look: dict, most: int = 8) -> list[float]:
    """The seconds at which the sound jumps: a shot, a goal, a shout."""
    rise = _rises(look["sound"])
    out: list[float] = []
    for i in sorted(range(len(rise)), key=rise.__getitem__, reverse=True):
        at = look["from"] + (i + 0.5) / LOOKS
        if rise[i] < 0.3 or len(out) >= most:
            break
        if all(abs(at - o) > 1.5 for o in out):
            out.append(round(at, 1))
    return sorted(out)


def which(look: dict) -> list[float]:
    """The seconds to show a model: spread over all of it, and closer together where something changes."""
    start, end = look["from"], look["seconds"]
    long = max(0.1, end - start)
    most = min(SHEETS * SHEET, max(SHEET, math.ceil(long * 2 / SHEET) * SHEET))
    even = max(1, round(most * 0.6))
    out = [start + (i + 0.5) * long / even for i in range(even)]
    m, s = _rises(look["motion"]), _rises(look["sound"])
    gap = min(0.3, long / most / 2)
    for i in sorted(range(len(m)), key=lambda i: m[i] + s[i], reverse=True):
        at = start + (i + 0.5) / LOOKS
        if len(out) >= most:
            break
        if all(abs(at - o) >= gap for o in out):
            out.append(at)
    return sorted(round(max(start, min(t, end - 0.05)), 3) for t in out)


# ---------- frames ----------
def frames(path: Path, times: list[float]):
    """(second, picture) for each of those seconds, in order: the frame that is on the screen then, with its own time."""
    with _open(path) as f:
        video, origin = f.streams.video[0], _begins(f)
        stream, last, at = None, None, -1e9
        for t in sorted(times):
            if stream is None or t - at > 3:
                f.seek(int((origin + max(0.0, t)) / video.time_base), stream=video, backward=True)
                stream, last = f.decode(video), None
            while last is None or at < t:
                following = next(stream, None)
                if following is None:
                    break
                if following.time is not None:
                    last, at = following, following.time - origin
            if last is None:
                stream = None
                continue
            yield round(at, 2), last.to_image()


def sheet(pictures: list, across: int, wide: int):
    """Several frames in one picture, each under the second it is from."""
    from PIL import Image, ImageDraw, ImageFont

    first = pictures[0][1]
    tall, bar, gap = round(wide * first.height / first.width), 26, 4
    down = math.ceil(len(pictures) / across)
    out = Image.new("RGB", (across * (wide + gap) - gap, down * (tall + bar + gap) - gap), "black")
    draw, font = ImageDraw.Draw(out), ImageFont.load_default(20)
    for i, (at, picture) in enumerate(pictures):
        x, y = i % across * (wide + gap), i // across * (tall + bar + gap)
        draw.text((x + 6, y + 1), f"{at:.2f} s", fill="white", font=font)
        out.paste(picture.resize((wide, tall)), (x, y + bar))
    return out


def _save(picture, to: Path) -> str:
    picture.save(to, "JPEG", quality=86)
    return to.name


def look(path: Path, folder: Path) -> dict:
    out = liveliness(path)
    held, sheets, seen = [], [], []
    for at, picture in frames(path, which(out)):
        if seen and at <= seen[-1]:
            continue
        picture.thumbnail((SMALL, SMALL))
        seen.append(at)
        held.append((at, picture))
        if len(held) == SHEET:
            sheets.append(_save(sheet(held, 3, SMALL), folder / f"all-{len(sheets) + 1}.jpg"))
            held = []
    if held:
        sheets.append(_save(sheet(held, 3, SMALL), folder / f"all-{len(sheets) + 1}.jpg"))
    return {"seconds": out["seconds"], "from": out["from"], "motion": bars(out["motion"]), "sound": bars(out["sound"]), "loud": loud_at(out),
            "sheets": sheets, "plays": plays(path)}


def near(path: Path, folder: Path, moments: list[float], seconds: float, start: float = 0.0) -> dict:
    """A sheet for each moment, with the times of the frames on it."""
    sheets, times = [], []
    for n, moment in enumerate(moments, 1):
        got: list = []
        for t, picture in frames(path, [min(max(start, moment + d), max(start, seconds - 0.05)) for d in AROUND]):
            if not got or t > got[-1][0]:
                picture.thumbnail((LARGE, LARGE))
                got.append((t, picture))
        sheets.append(_save(sheet(got, 2, LARGE), folder / f"near-{n}.jpg") if got else "")
        times.append([t for t, _ in got])
    return {"sheets": sheets, "times": times}


def copy(path: Path, to: Path) -> dict:
    from .clip_video import _encode

    with file_io.staged(to) as part:
        _encode(file_io.ready(path), part, 6_000_000, 1080)
    return {}


def main(argv: list[str]):
    what, path, to = argv[0], Path(argv[1]), Path(argv[2])
    if what == "copy":
        done = copy(path, to)
    elif what == "look":
        done = look(path, to)
    else:
        done = near(path, to, [float(t) for t in argv[3].split(",")], float(argv[4]), float(argv[5]))
    sys.stdout.flush()  # what was printed on the way comes first
    print(json.dumps(done), flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
