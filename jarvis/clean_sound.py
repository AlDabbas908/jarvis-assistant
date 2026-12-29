"""Worker for recording edits. Decode only audio, and never let media choose a path or protocol."""
from __future__ import annotations

import os
import shutil
import wave
from contextlib import contextmanager
from fractions import Fraction

import av
import numpy as np

from . import media_video, recording_levels
from .file_work import CantDo
from .media_edits import MOVIES, SECONDS
from .media_sound import AUDIO, RATE, graph_for

_FORMATS = {".wav": "wav", ".flac": "flac", ".m4a": "mov", ".mp3": "mp3", ".aac": "aac",
            ".ogg": "ogg", ".opus": "ogg", ".wma": "asf", ".aiff": "aiff", ".aif": "aiff"}
FULL = "There's too little free space to finish that recording."


@contextmanager
def source(path):
    ext = path.suffix.lower()
    if ext in MOVIES:
        with media_video._source(path) as streams:
            yield streams
        return
    if ext not in _FORMATS:
        raise CantDo("I need a recording or a video.")
    with path.open("rb") as file, av.open(file, format=_FORMATS[ext],
                                        options={"max_streams": "16", "protocol_whitelist": "none"}) as movie:
        if any(not int(v.disposition) & 0x400 for v in movie.streams.video):
            raise CantDo("That looks like a video with the wrong file ending.")
        yield movie, None, next(iter(movie.streams.audio), None)


def _frames(movie, sound, video=None, copy=None):
    for packet in movie.demux([sound, video] if video else [sound]):
        if packet.size > media_video.MAX_PACKET or packet.is_corrupt:
            raise CantDo("Part of that recording is damaged.")
        if packet.stream.index != sound.index:
            if packet.size:
                if packet.pts is None:
                    raise CantDo("I couldn't keep the timing of the picture.")
                copy(packet)
            continue
        for frame in packet.decode():
            if not 8000 <= frame.sample_rate <= 192000 or frame.samples > 2 * frame.sample_rate:
                raise CantDo("I couldn't read the sound in that recording.")
            yield frame
    yield None  # drain the resampler


def blocks(frames, rate, layout, progress, duration, *, writing=False, minute=False):
    """At most half a second at a time. Don't silently close a gap in a soundtrack."""
    change = av.AudioResampler(format="fltp", layout=layout, rate=rate, frame_size=rate // 2)
    first = None
    count = 0
    for frame in frames:
        for part in change.resample(frame):
            if part.pts is not None:
                at = float(part.pts * part.time_base)
                if first is None:
                    first = at
                elif abs(at - first - count / rate) > .05:
                    raise CantDo("The sound has a gap or a jump in time. I couldn't keep it in sync.")
            count += part.samples
            if count > rate * SECONDS:
                raise CantDo("That recording is too long for me to edit.")
            fraction = min(1, count / rate / duration) if duration else None
            if writing:
                progress("Cleaning the recording", .4 + .6 * fraction if fraction else None)
            else:
                progress("Measuring the sound", .4 * fraction if fraction else None)
            yield part.to_ndarray()
            if minute and count >= 60 * rate:
                return


def _room(dst):
    if shutil.disk_usage(dst.parent).free < media_video.RESERVE:
        raise CantDo(FULL)


def _render(movie, video, sound, dst, levels, rate, layout, duration, options, progress):
    mode, strength, breaths, minute = options
    steps = recording_levels.filters(levels, mode, strength, breaths)
    tick = Fraction(1, rate)
    graph = graph_for(steps, layout, rate)
    # afftdn emits two empty hops up front. Drain them at the far end
    # instead of losing the last consonant or shifting the video.
    latency = 2 * (rate // 80) if any(name == "afftdn" for name, _ in steps) else 0
    skip = latency
    received = sent = 0
    compare = levels.at
    origin = round((sound.start_time or 0) * sound.time_base * rate) if video else 0
    container = {".wav": "wav", ".mp4": "mp4", ".mkv": "matroska"}[dst.suffix]
    with dst.open("wb") as file:
        with av.open(file, "w", format=container, options={"rf64": "auto"} if not video else {}) as out:
            if video:
                picture = out.add_stream_from_template(video)
                picture.time_base = video.time_base
            track = out.add_stream("aac" if video else "pcm_s16le", rate=rate, layout=layout)
            if video:
                track.codec_context.bit_rate = AUDIO

            def copy(packet):
                packet.stream = picture
                out.mux(packet)

            def pcm(data, pts):
                frame = av.AudioFrame.from_ndarray(np.ascontiguousarray(data), "fltp", layout)
                frame.sample_rate, frame.time_base, frame.pts = rate, tick, pts
                return frame

            def write(data):
                nonlocal sent
                if data.shape[1]:
                    out.mux(track.encode(pcm(data, origin + sent)))
                    sent += data.shape[1]

            def feed(frame):
                nonlocal skip
                graph.push(frame)
                while True:
                    try:
                        data = graph.pull().to_ndarray()
                    except (av.error.BlockingIOError, av.error.EOFError):
                        return
                    cut = min(skip, data.shape[1])
                    skip -= cut
                    write(data[:, cut:cut + levels.samples - sent])

            frames = _frames(movie, sound, video, copy)
            for data in blocks(frames, rate, layout, progress, duration, writing=True):
                if received % (5 * rate) < data.shape[1]:
                    _room(dst)
                n = data.shape[1]
                if received < levels.samples:
                    if mode == "pauses" and received <= levels.at * rate < received + n:
                        compare = sent / rate
                    if levels.empty is not None:
                        data[levels.empty] = data[1 - levels.empty]
                    feed(pcm(data, received))
                    if received + n >= levels.samples:
                        if latency:
                            feed(pcm(np.zeros((len(data), latency), np.float32), levels.samples))
                        feed(None)
                        if not sent:
                            raise CantDo("I couldn't find any speech above that silence.")
                        if mode != "pauses" and sent != levels.samples:
                            raise CantDo("I couldn't keep the length of the sound.")
                elif minute:
                    write(data)
                received += n
            if received < levels.samples or not minute and received != levels.samples:
                raise CantDo("The recording ended early.")
            out.mux(track.encode())
        # A buffered write can fail only when the trailer goes out.
        file.flush()
        os.fsync(file.fileno())
    removed = (received - sent) / rate
    return sent / rate, min(compare, max(0, sent / rate - 10)), removed


def clean(path, dst, options, progress):
    _room(dst)
    mode, _, _, minute = options
    with source(path) as (movie, video, sound):
        if not sound:
            raise CantDo("There's no sound in that file.")
        if len(movie.streams.audio) != 1 or len(movie.streams.video) > 1:
            raise CantDo("I need a recording with a single soundtrack and at most one picture track.")
        if video and mode == "pauses":
            raise CantDo("Cutting silences would put the sound out of sync with the picture. I can do that on an audio file.")
        codec = sound.codec_context
        if codec.channels not in (1, 2) or not 8000 <= codec.sample_rate <= 192000:
            raise CantDo("I need mono or stereo sound at a usual recording rate.")
        rate = RATE if video else codec.sample_rate
        layout = "mono" if codec.channels == 1 else "stereo"
        duration = float(sound.duration * sound.time_base) if sound.duration else (movie.duration or 0) / av.time_base
        if duration > SECONDS:
            raise CantDo("That recording is too long for me to edit.")
        length = min(60, duration) if minute else duration
        levels = recording_levels.measure(blocks(_frames(movie, sound), rate, layout, progress, length, minute=minute), rate)
    progress("Preparing the copy")
    with source(path) as streams:
        seconds, after, removed = _render(*streams, dst, levels, rate, layout, duration, options, progress)
    return dict(seconds=seconds, before=levels.at, after=after, clipped=levels.clipped, hum=levels.hum,
                balanced=levels.empty is not None, floor=round(levels.floor), loud=round(levels.loud),
                removed=round(removed, 2))


def _excerpt(path, start):
    """Seek to the same stretch of each file, including a soundtrack that starts late."""
    with source(path) as (movie, _, sound):
        start += float((sound.start_time or 0) * sound.time_base)
        if start > 1:
            movie.seek(int((start - 1) / sound.time_base), stream=sound)
        change = av.AudioResampler(format="s16", layout="stereo", rate=RATE)
        cursor = 0
        left = 10 * RATE
        for frame in _frames(movie, sound):
            for part in change.resample(frame):
                # A few decoders (notably WMA) drain a final frame without a timestamp.
                at = round(part.pts * part.time_base * RATE) if part.pts is not None else cursor
                cursor = at + part.samples
                skip = max(0, round(start * RATE) - at)
                data = part.to_ndarray().reshape(-1, 2)[skip:skip + left]
                if data.size:
                    yield data.tobytes()
                    left -= len(data)
                if not left:
                    return


def preview(paths, times, dst):
    with wave.open(str(dst), "wb") as wav:
        wav.setparams((2, 2, RATE, 0, "NONE", ""))
        for path, start in zip(paths, times, strict=True):
            if wav.tell():
                wav.writeframesraw(bytes(2 * RATE))  # half a second between them
            before = wav.tell()
            for data in _excerpt(path, start):
                wav.writeframesraw(data)
            if wav.tell() == before:
                raise CantDo("I couldn't find that part to play.")
    return {}
