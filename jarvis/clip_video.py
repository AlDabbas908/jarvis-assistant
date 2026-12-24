"""The video work for game clips (see clips.py), with the FFmpeg that speech recognition already brings along (PyAV).

cut() takes the end of a long recording without encoding it again, so it takes no time and loses nothing.
shrink() makes the copy that is small enough to send. It runs as its own low-priority program, so a game goes first:
    python -m jarvis.clip_video <clip> <copy> <megabytes>
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
IDLE = getattr(subprocess, "IDLE_PRIORITY_CLASS", 0)
AUDIO = 128_000  # bits a second
VOICE = 48_000   # screen recordings keep just the mono microphone


def length(path: Path) -> float:
    import av

    with av.open(str(path)) as f:
        return (f.duration or 0) / av.time_base


def cut(src: Path, dst: Path, seconds: float, before_end: float = 0.0) -> float:
    """Keep `seconds` of a recording, up to `before_end` seconds from its end. It can only start where the video has a
    whole picture, so it may begin a moment sooner. Returns how long it came out."""
    import av

    total = length(src)
    end = max(min(total, 1.0), total - before_end)
    with av.open(str(src)) as f, av.open(str(dst), "w", options={"movflags": "faststart"}) as out:
        video = f.streams.video[0]
        kept = {s.index: out.add_stream_from_template(s) for s in (video, *f.streams.audio)}
        origin = (f.start_time or 0) / av.time_base
        f.seek(int((origin + max(0.0, end - seconds)) / video.time_base), stream=video, backward=True)
        first, last, early = None, 0.0, []

        def put(p):
            nonlocal last
            at = float(p.pts * p.time_base) - origin
            if at >= end or at < first - 0.05:
                return
            last = max(last, at - first)
            shift = round((first + origin) / p.time_base)
            p.pts -= shift
            p.dts = (p.dts if p.dts is not None else p.pts + shift) - shift
            p.stream = kept[p.stream.index]
            out.mux(p)
        for p in f.demux([video, *f.streams.audio]):
            if p.pts is None:
                continue
            if first is None:
                if p.stream.index != video.index or not p.is_keyframe:
                    early.append(p)  # sound from just before the first picture is let go by put()
                    continue
                first = float(p.pts * p.time_base) - origin
                for e in early:
                    if e.stream.index != video.index:
                        put(e)
            if p.stream.index == video.index and float((p.dts or p.pts) * p.time_base) - origin >= end + 1:
                break
            put(p)
    if first is None or last <= 0:
        raise ValueError("there is no picture in that recording")
    return last


def _microphone(sound) -> bool:
    return bool(sound and sound.codec_context.channels == 1 and sound.codec_context.sample_rate == 16000)


def shrink(src: Path, dst: Path, megabytes: float):
    """A copy of at most that size, 720p, or 480p when it's long."""
    import av

    limit = int(megabytes * 1_000_000)
    with av.open(str(src)) as f:
        seconds = max(1.0, (f.duration or 0) / av.time_base)
        sound = next(iter(f.streams.audio), None)
        rate = int(limit * 8 * 0.9 / seconds) - (VOICE if _microphone(sound) else AUDIO if sound else 0)
        floor = 150_000 if sound and not _microphone(sound) else 80_000
    for _ in range(4):
        _encode(src, dst, max(floor, min(rate, 8_000_000)), 720 if seconds <= 75 else 480)
        if dst.stat().st_size <= limit:
            return
        rate = int(rate * 0.75)
    raise ValueError(f"it won't fit in {megabytes:g} MB")


def _encode(src: Path, dst: Path, rate: int, height: int):
    """On the graphics card's own video encoder, which a game doesn't use, or else on the processor."""
    import av

    for codec, options in (("h264_nvenc", {"preset": "p5", "rc": "vbr"}), ("libx264", {"preset": "veryfast"})):
        try:
            with av.open(str(src)) as f, av.open(str(dst), "w", options={"movflags": "faststart"}) as out:
                video, sound = f.streams.video[0], next(iter(f.streams.audio), None)
                video.codec_context.thread_type = "AUTO"
                fps = float(video.average_rate or 60)
                v = out.add_stream(codec, rate=min(round(fps), 60), options={**options, "maxrate": str(int(rate * 1.2)), "bufsize": str(rate * 2)})
                was, to = video.codec_context, v.codec_context
                to.height = min(height, was.height) // 2 * 2
                to.width = round(was.width * to.height / was.height / 2) * 2
                to.pix_fmt, to.bit_rate, to.time_base = "yuv420p", rate, video.time_base
                mic = _microphone(sound)
                a = out.add_stream("aac", rate=16000 if mic else 48000, layout="mono" if mic else "stereo") if sound else None
                if a:
                    a.codec_context.bit_rate = VOICE if mic else AUDIO
                due, gap = None, 1 / min(fps, 60) * 0.9
                for frame in f.decode([s for s in (video, sound) if s]):
                    if isinstance(frame, av.VideoFrame):
                        if due is not None and frame.time < due:
                            continue  # 120 pictures a second come down to 60
                        due = frame.time + gap
                        small = frame.reformat(width=to.width, height=to.height, format="yuv420p")
                        small.pict_type = 0
                        out.mux(v.encode(small))
                    else:
                        out.mux(a.encode(frame))
                out.mux(v.encode())
                if a:
                    out.mux(a.encode())
            return
        except (av.FFmpegError, ValueError) as e:  # ValueError: this FFmpeg has no such codec
            if codec == "libx264":
                raise
            print(f"[clips] not on the graphics card: {e}")


def shrink_quietly(src: Path, dst: Path, megabytes: float, timeout: float = 600):
    """shrink(), in a program of its own that gives way to everything else. Raises ValueError if it didn't work."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        done = subprocess.run([sys.executable, "-m", "jarvis.clip_video", str(src), str(dst), str(megabytes)], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=timeout, creationflags=NO_WINDOW | IDLE,
                              cwd=Path(__file__).resolve().parent.parent)
    except subprocess.TimeoutExpired as e:
        raise ValueError("it took too long") from e
    if done.returncode or not dst.is_file():
        raise ValueError((done.stderr or done.stdout or "no reason given").strip().splitlines()[-1])


if __name__ == "__main__":
    shrink(Path(sys.argv[1]), Path(sys.argv[2]), float(sys.argv[3]))
