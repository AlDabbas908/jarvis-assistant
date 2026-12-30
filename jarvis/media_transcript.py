"""Read only local media. Keep time against the original presentation clock, including gaps and delayed sound."""
from __future__ import annotations

import os
import re
from contextlib import contextmanager
from pathlib import Path

import numpy as np

from . import file_io
from .conversation import shown
from .file_work import CantDo, publish
from .files import TYPES, words_in
from .lessons import louder, quietest
from .media_edits import MOVIES, SECONDS
from .other_computer import _free
from .voice_in import FRAME, SAMPLE_RATE as RATE

SOUNDS = {"." + ext for ext in TYPES["audio"]} | {".opus", ".weba", ".aiff", ".aif", ".caf"}
UNCLEAR = "[hard to hear]"
PICK = "Select one recording in its folder or open it, then ask me again."


def source(files, target, kinds):
    """Use the same front window and index as file edits. Never choose among ambiguous names."""
    if not files:
        raise CantDo(PICK)
    if not target:
        paths = files._these("this")
    elif files.files:
        newest = target in ("newest", "latest", "most recent", "last")
        words = words_in(target)
        matches = [f for f in files.files.index.files() if not f.folder and not f.code and "." + f.ext in kinds]
        if newest:
            matches = sorted(matches, key=lambda f: f.modified, reverse=True)[:1]
        else:
            exact = [f for f in matches if target.casefold() in (f.name.casefold(), f.stem.casefold())]
            matches = exact or [f for f in matches if words and f.words == words]
        paths = [f.path for f in matches]
    else:
        paths = []
    if len(paths) != 1:
        raise CantDo(PICK)
    path = Path(os.path.abspath(paths[0]))
    if path.suffix.lower() not in kinds or path.is_symlink():
        raise CantDo(PICK)
    try:
        if not file_io.ready(path).is_file():
            raise CantDo(PICK)
        return path
    except OSError as e:
        raise CantDo(file_io.message(e)) from e


@contextmanager
def output(folder, name, *, save=None):
    """A complete file or nothing. The caller checks for stop and source changes before leaving the block."""
    folder.mkdir(parents=True, exist_ok=True)
    dst = _free(folder, name)
    with file_io.temporary(dst) as part:
        yield part, dst
        (save or publish)(part, dst)


@contextmanager
def _sound(path):
    import av

    from .media_video import _source

    if path.suffix.lower() in MOVIES:
        with _source(path) as (movie, video, sound):
            if sound is None:
                raise CantDo("There is no sound track in that video.")
            yield movie, video, sound
        return

    # Force the container. A playlist disguised as a recording mustn't open a URL or a second file.
    fmt = {".m4a": "mov", ".opus": "ogg", ".weba": "matroska", ".wma": "asf", ".aif": "aiff"}.get(
        path.suffix.lower(), path.suffix[1:].lower())
    with path.open("rb") as file, av.open(file, format=fmt, options={"protocol_whitelist": "none", "max_streams": "16"}) as movie:
        sound = next(iter(movie.streams.audio), None)
        if not sound or sound.codec_context.channels > 8 or sound.codec_context.sample_rate > 192000:
            raise CantDo("I couldn't read the sound in that file.")
        yield movie, sound, sound


def _samples(movie, sound, origin, offset, check):
    """Yield blocks with absolute sample numbers. Seek back a little for the decoder on restart."""
    import av

    from .media_video import MAX_PACKET

    if offset > 3 * RATE and sound.start_time is not None:
        try:
            movie.seek(int((origin + offset / RATE - 3) / sound.time_base), stream=sound)
        except (ValueError, OSError, av.FFmpegError):
            pass  # unseekable formats can still be read from the start
    resample = av.AudioResampler(format="s16", layout="mono", rate=RATE)
    at = 0
    for packet in movie.demux(sound):
        check()
        if packet.size > MAX_PACKET:
            raise CantDo("That recording has a damaged sound track.")
        for frame in packet.decode() if packet.size else [None]:
            for item in resample.resample(frame):
                if item.pts is not None:
                    at = round((float(item.pts * item.time_base) - origin) * RATE)
                end = at + item.samples
                if end > SECONDS * RATE:
                    raise CantDo("That recording is too long. I can take up to twelve hours.")
                if end > offset:
                    yield max(at, offset), item.to_ndarray().ravel()[max(0, offset - at):]
                at = end


def _pieces(blocks, offset):
    """Up to ten seconds, cutting at a pause. Do not accumulate hours of sound or fill long gaps."""
    data = np.empty(0, dtype=np.int16)
    start = offset
    for at, block in blocks:
        gap = at - start - len(data)
        if gap > FRAME:
            if len(data):
                yield start, data
            start, data = at, block
        else:
            data = np.concatenate((data, block[max(0, -gap):] if gap < -FRAME else block))
        while len(data) >= 10 * RATE:
            cut = FRAME * quietest(data[:10 * RATE].reshape(-1, FRAME), 7 * RATE // FRAME)
            yield start, data[:cut]
            start, data = start + cut, data[cut:]
    if len(data):
        yield start, data


def clean(text):
    return " ".join(re.sub(r"[\x00-\x1f\ud800-\udfff\u202a-\u202e\u2066-\u2069]", " ", shown(text)).split())


def transcribe(path, hear, offset, check):
    """Yield (next sample, estimated length in seconds, timed lines in milliseconds)."""
    import av

    with _sound(path) as (movie, clock, sound):
        origin = float(clock.start_time * clock.time_base) if clock.start_time is not None else (movie.start_time or 0) / av.time_base
        seconds = float(clock.duration * clock.time_base) if clock.duration else (movie.duration or 0) / av.time_base
        if seconds > SECONDS:
            raise CantDo("That recording is too long. I can take up to twelve hours.")
        for start, block in _pieces(_samples(movie, sound, origin, offset, check), offset):
            check()
            audio = louder(block)
            end = start + len(block)
            rows = []
            if audio is not None and len(audio) >= RATE // 10:
                for a, b, text in hear(audio):
                    left = max(start, start + round(a * RATE))
                    right = min(end, start + round(b * RATE))
                    if right - left >= RATE // 100:
                        rows.append([round(left * 1000 / RATE), round(right * 1000 / RATE), clean(text) or UNCLEAR])
                if not rows:
                    rows.append([round(start * 1000 / RATE), round(end * 1000 / RATE), UNCLEAR])
            yield end, seconds, rows


def stamp(ms):
    mm, ss = divmod(ms // 1000, 60)
    return f"{mm // 60:02}:{mm % 60:02}:{ss:02}"
