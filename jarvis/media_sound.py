"""Put sound from one or two videos on a single clock. Cut by sample, not by AAC packet."""
from __future__ import annotations

from fractions import Fraction

import av
import numpy as np

from .clip_video import AUDIO
from .file_work import CantDo

RATE = 48_000
TICK = Fraction(1, RATE)


def _tempo(speed, layout):
    """One fixed pitch-preserving filter. Its sole parameter is a checked number."""
    return graph_for([("atempo", dict(tempo=speed))], layout)


def graph_for(steps, layout, rate=RATE):
    """Filter in planar floats and return to the input rate, even after loudnorm."""
    graph = av.filter.Graph()
    graph.threads = 2
    previous = graph.add_abuffer(sample_rate=rate, format="fltp", layout=layout, time_base=Fraction(1, rate))
    for name, options in steps + [("aformat", dict(sample_fmts="fltp", channel_layouts=layout, sample_rates=rate)),
                                   ("abuffersink", {})]:
        step = graph.add(name, **{k: str(v) for k, v in options.items()})
        previous.link_to(step)
        previous = step
    graph.configure()
    return graph


def sound(out, channels, seconds, speed, smaller):
    if not channels:
        return None
    layout = "mono" if channels == 1 else "stereo"
    bitrate = (64_000 if smaller else 80_000) if channels == 1 else (96_000 if smaller else AUDIO)
    try:
        graph = _tempo(speed, layout) if speed != 1 else None
    except (ValueError, av.FFmpegError, AttributeError):
        return None
    return Sound(out, graph, seconds / speed, layout, bitrate)


class Sound:
    def __init__(self, out, graph, seconds, layout, bitrate):
        self.out, self.graph = out, graph
        self.layout = layout
        self.stream = out.add_stream("aac", rate=RATE, layout=layout)
        self.stream.codec_context.bit_rate = bitrate
        self.channels = self.stream.codec_context.channels
        self.total = round(seconds * RATE)
        self.received = self.sent = 0

    def begin(self, start, length, offset):
        self.start, self.offset = start, offset
        self.until = round((offset + length) * RATE)
        self.resample = av.AudioResampler(format="fltp", layout=self.layout, rate=RATE)

    def add(self, frame):
        if frame is not None and (not 8000 <= frame.sample_rate <= 192000 or frame.samples > 2 * frame.sample_rate):
            raise CantDo("I couldn't read the sound in that video.")
        for piece in self.resample.resample(frame):
            if piece.pts is None:
                raise CantDo("I couldn't tell when the sound goes with the picture.")
            at = round((float(piece.pts * piece.time_base) - self.start + self.offset) * RATE)
            if at >= self.until or at + piece.samples <= self.received:
                continue
            if at - self.received > RATE * 60:
                raise CantDo("There's a long gap in that soundtrack, so I've left it alone.")
            self.silence(at)
            first, last = self.received - at, min(piece.samples, self.until - at)
            self._feed(np.ascontiguousarray(piece.to_ndarray()[:, first:last]))

    def silence(self, until):
        while self.received < min(until, self.until):
            self._feed(np.zeros((self.channels, min(8192, until - self.received, self.until - self.received)), dtype=np.float32))

    def _feed(self, data):
        frame = av.AudioFrame.from_ndarray(data, format="fltp", layout=self.layout)
        frame.sample_rate, frame.time_base, frame.pts = RATE, TICK, self.received
        self.received += frame.samples
        if self.graph:
            self._filter(frame)
        else:
            self._write(frame)

    def _filter(self, frame):
        self.graph.push(frame)
        while True:
            try:
                self._write(self.graph.pull())
            except (av.error.BlockingIOError, av.error.EOFError):
                return

    def _write(self, frame):
        left = self.total - self.sent
        if left <= 0:
            return
        if frame.samples > left:
            frame = av.AudioFrame.from_ndarray(np.ascontiguousarray(frame.to_ndarray()[:, :left]), format="fltp", layout=self.layout)
        frame.sample_rate, frame.time_base, frame.pts = RATE, TICK, self.sent
        self.sent += frame.samples
        self.out.mux(self.stream.encode(frame))

    def end(self):
        self.add(None)
        if self.until - self.received > RATE * 60:
            raise CantDo("The sound ended long before the picture, so I've left it alone.")
        self.silence(self.until)

    def finish(self):
        if self.graph:
            self._filter(None)
        # atempo works in windows, so its last one can be a few samples short.
        while self.sent < self.total:
            self._write(av.AudioFrame.from_ndarray(np.zeros((self.channels, min(4096, self.total - self.sent)), np.float32), "fltp", self.layout))
        self.out.mux(self.stream.encode())
