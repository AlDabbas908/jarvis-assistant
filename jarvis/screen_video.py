"""Write as we go. Once a second a whole piece of the movie is playable, even if Jarvis never gets to close it."""
from __future__ import annotations

import os
import shutil
import tempfile
from collections import deque
from fractions import Fraction
from pathlib import Path

from .actions.pc import ActionError
from .downloads_fs import stamp

FPS = 30
RATE = 16_000  # the mono microphone in voice_in.py
RESERVE = 256 * 1024**2


def room(folder: Path, extra: int = 0) -> bool:
    return shutil.disk_usage(folder).free >= RESERVE + extra


def size(width: int, height: int) -> tuple[int, int]:
    scale = min(1, 1920 / max(width, height), 1080 / min(width, height))
    return max(2, int(width * scale) & ~1), max(2, int(height * scale) & ~1)


class Voice:
    """Only during a take. Leave silence for lost frames, echo, and any time Jarvis is talking."""

    def __init__(self, speaking, clock):
        self.speaking, self.clock = speaking, clock
        self.waiting = deque(maxlen=25)  # at most two seconds, never hold up the microphone
        self.since, self.quiet_until = None, 0
        self.samples = 0

    def listen(self, since: float | None):
        self.since = since
        if since is not None:
            self.quiet_until = max(self.quiet_until, self.clock() + 0.08)  # discard the block straddling a pause

    def tap(self, samples):
        since = self.since
        if since is None:
            return
        now = self.clock()
        if self.speaking():
            self.quiet_until = now + 0.35
        start = round((now - since) * RATE) - len(samples)
        if start >= 0 and now >= self.quiet_until and self.since == since:
            self.waiting.append((start, samples.copy()))

    def through(self, seconds: float, put):
        """Match wall time, rather than allowing a missed microphone callback to advance the rest of the sound."""
        import numpy as np

        end = max(0, round(seconds * RATE))
        while self.samples < end:
            if self.waiting and self.waiting[0][0] <= self.samples + RATE // 50:
                at, data = self.waiting.popleft()
                if at < self.samples - RATE // 50:
                    data = data[self.samples - at:]
                part = data[:end - self.samples]
                if len(part) < len(data):
                    self.waiting.appendleft((self.samples + len(part), data[len(part):]))
            else:
                until = min(end, self.waiting[0][0]) if self.waiting else end
                part = np.zeros(min(2048, until - self.samples), dtype=np.int16)
            if len(part):
                put(part, self.samples)
                self.samples += len(part)


class Movie:
    """The one encoder and the last frame, for when Windows has no change to show."""

    def __init__(self, path: Path, voice: Voice | None):
        self.path, self.voice = path, voice
        if not path.exists():
            path.touch(mode=0o600, exist_ok=False)
        self.slot = stamp(path)
        self.out = self.video = self.audio = self.last = None
        self.ticks = 0

    def in_place(self):
        try:
            current = stamp(self.path)
            return current[:2] == self.slot[:2] if self.out or self.ticks else current == self.slot
        except OSError:
            return False

    def _start(self, width, height, gpu):
        import av

        # Write the header with the first fragment so AAC priming doesn't stretch the first picture by 64 ms.
        options = {"movflags": "frag_keyframe+delay_moov+default_base_moof", "frag_duration": "500000", "flush_packets": "1"}
        if not self.in_place():
            raise ActionError("The recording file changed. I left it alone.")
        self.out = av.open(str(self.path), "w", format="mp4", options=options)
        codec, settings = ("h264_nvenc", {"preset": "p4", "tune": "ll"}) if gpu else ("libx264", {"preset": "veryfast", "tune": "zerolatency"})
        self.video = self.out.add_stream(codec, rate=FPS, options=settings)
        ctx = self.video.codec_context
        ctx.width, ctx.height = size(width, height)
        ctx.time_base, ctx.pix_fmt = Fraction(1, FPS), "yuv420p"
        ctx.bit_rate, ctx.gop_size, ctx.max_b_frames = min(8_000_000, max(500_000, ctx.width * ctx.height * 4)), FPS, 0
        if not gpu:
            ctx.thread_count = 3
        if self.voice:
            self.audio = self.out.add_stream("aac", rate=RATE, layout="mono")
            self.audio.codec_context.bit_rate = 48_000
        self.out.start_encoding()

    def _sound(self, samples, at):
        import av

        frame = av.AudioFrame.from_ndarray(samples.reshape(1, -1), format="s16", layout="mono")
        frame.sample_rate, frame.time_base, frame.pts = RATE, Fraction(1, RATE), at
        self.out.mux(self.audio.encode(frame))

    def _picture(self, frame):
        w, h = self.video.codec_context.width, self.video.codec_context.height
        if abs(frame.width / frame.height - w / h) < 0.01:
            return frame.reformat(width=w, height=h, format="yuv420p")
        # A window has been resized. Keep its new shape within the original movie.
        import av
        import numpy as np

        scale = min(w / frame.width, h / frame.height)
        x, y = max(1, round(frame.width * scale)), max(1, round(frame.height * scale))
        left, top = (w - x) // 2, (h - y) // 2
        canvas = np.zeros((h, w, 3), dtype=np.uint8)
        canvas[top:top + y, left:left + x] = frame.reformat(width=x, height=y, format="rgb24").to_ndarray()
        return av.VideoFrame.from_ndarray(canvas, format="rgb24").reformat(format="yuv420p")

    def prepare(self, frame):
        import av

        if not self.out:
            try:
                self._start(frame.width, frame.height, True)
            except (av.FFmpegError, ValueError):
                if self.out:
                    self.out.close()
                self._start(frame.width, frame.height, False)

    def mute(self):
        """Keep sound only up to the last safe frame. Drop anything queued while waiting on the check."""
        if self.voice and self.voice.since is not None:
            self.voice.listen(None)
            self.voice.through(self.ticks / FPS, self._sound)
            self.voice.waiting.clear()

    def write(self, frame, tick: int):
        self.prepare(frame)
        if frame is not None:
            self.last = self._picture(frame)
        self.last.pts, self.last.time_base, self.last.pict_type = tick, Fraction(1, FPS), 0
        self.out.mux(self.video.encode(self.last))
        self.ticks = tick + 1
        if self.voice:
            delay = 0.16 if self.voice.since is not None else 0  # while muted, fill this tick with silence now
            self.voice.through(self.ticks / FPS - delay, self._sound)

    def close(self):
        if not self.out:
            return
        try:
            if self.ticks:
                if self.voice:
                    self.voice.through(self.ticks / FPS, self._sound)
                    self.out.mux(self.audio.encode())
                self.out.mux(self.video.encode())
        finally:
            self.out.close()
            self.out = None


def playable(path: Path) -> bool:
    """A full disk might have stopped even the first fragment from reaching the file."""
    import av

    try:
        with av.open(str(path)) as f:
            if path.suffix.lower() == ".mov" and f.streams.audio:
                return False  # Mac screen captures must be silent, even if the native tool changed
            return bool(f.streams.video and any(p.size for p in f.demux(video=0)))
    except (OSError, av.FFmpegError, ValueError):
        return False


def finish(path: Path) -> bool:
    """Put the index first for sharing. Never risk the playable original for this second, lossless pass."""
    import av

    try:
        original = stamp(path)
    except OSError:
        raise ActionError("I couldn't verify the recording file.") from None
    if not room(path.parent, original.size):
        return False
    with tempfile.NamedTemporaryFile(prefix=path.stem, suffix=".finishing", dir=path.parent, delete=False) as temp:
        part = Path(temp.name)
    try:
        with av.open(str(path)) as src, av.open(str(part), "w", format="mp4", options={"movflags": "faststart"}) as out:
            streams = {s.index: out.add_stream_from_template(s) for s in src.streams}
            frames = 0
            for packet in src.demux():
                if packet.dts is not None:
                    frames += packet.stream.type == "video"
                    if frames % (FPS * 5) == 0 and not room(path.parent):
                        return False
                    packet.stream = streams[packet.stream.index]
                    out.mux(packet)
        if not frames:
            return False
        try:
            if stamp(path) != original:
                raise ActionError("The recording changed while I was saving it. I left the file alone.")
        except OSError:
            raise ActionError("I couldn't verify the recording file.") from None
        os.replace(part, path)
        return True
    finally:
        part.unlink(missing_ok=True)
