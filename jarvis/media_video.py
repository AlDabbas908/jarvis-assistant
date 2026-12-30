"""One streaming pass over the requested stretch. Presentation times, including gaps, drive both tracks."""
from __future__ import annotations

import math
import shutil
import struct
import time
from contextlib import contextmanager
from dataclasses import dataclass, replace
from fractions import Fraction
from pathlib import Path

import av
from PIL import Image

from . import media_filters, media_photo, media_sound
from .file_work import CantDo
from .media_edits import MOST_VIDEO_BYTES, RATIOS, SECONDS, dimensions

TICK = Fraction(1, 90_000)
BAD = "That video may be damaged or have the wrong file ending."
TOO_LONG = "That video is too long for me to edit."
MAX_PACKET = 64_000_000
MAX_FRAMES = 3_000_000
RESERVE = 128_000_000  # leave room to finish the MP4 and for the computer to keep working


def _format(ext, data):
    """Do not let a renamed playlist, image sequence or URL choose a demuxer or open other files."""
    if ext in (".mov", ".mp4", ".m4v", ".f4v", ".3gp", ".3g2"):
        if data[4:8] == b"ftyp":
            brand = data[8:12].lower()
            if brand in (b"heic", b"heix", b"mif1", b"avif", b"avis", b"msf1"):
                raise CantDo(BAD)
            if (brand == b"qt  ") == (ext == ".mov") and brand.startswith(b"3g") == ext.startswith(".3g"):
                return "mov"
        if ext == ".mov" and data[4:8] in (b"moov", b"mdat", b"wide", b"free"):
            return "mov"
    elif ext in (".mkv", ".webm") and data.startswith(b"\x1aE\xdf\xa3"):
        if (b"webm" if ext == ".webm" else b"matroska") in data[:256]:
            return "matroska"
    elif ext == ".avi" and data.startswith(b"RIFF") and data[8:12] == b"AVI ":
        return "avi"
    elif ext in (".wmv", ".asf") and data.startswith(b"\x30\x26\xb2\x75\x8e\x66\xcf\x11"):
        return "asf"
    elif ext in (".ts", ".mts", ".m2t", ".m2ts") and (data[:1] == data[188:189] == b"G" or data[4:5] == data[196:197] == b"G"):
        return "mpegts"
    elif ext in (".mpg", ".mpeg", ".vob") and data.startswith(b"\0\0\1"):
        return "mpeg"
    elif ext == ".mxf" and data.startswith(b"\x06\x0e\x2b\x34\x02\x05\x01"):
        return "mxf"
    elif ext == ".nut" and data.startswith(b"nut/multimedia container\0"):
        return "nut"
    elif ext == ".dv" and data.startswith((b"\x1f\x07\x00", b"\x1f\x87\x00")):
        return "dv"
    elif ext in (".rm", ".rmvb") and data.startswith(b".RMF"):
        return "rm"
    elif ext == ".flv" and data.startswith(b"FLV"):
        return "flv"
    elif ext == ".ogv" and data.startswith(b"OggS"):
        return "ogg"
    raise CantDo(BAD)


@contextmanager
def _source(path):
    with path.open("rb") as file:
        fmt = _format(path.suffix.lower(), file.read(512))
        file.seek(0)
        options = {"max_pixels": "9000000", "threads": "2", "max_streams": "16", "protocol_whitelist": "none"}
        with av.open(file, format=fmt, options=options) as movie:
            video = next((v for v in movie.streams.video if not int(getattr(v, "disposition", 0)) & 0x400), None)  # skip cover art
            if video is None:
                raise CantDo("I couldn't find a picture in that video.")
            dimensions((video.codec_context.width, video.codec_context.height), video=True)
            video.codec_context.thread_count = 2
            video.codec_context.options = {"max_pixels": "9000000"}
            sound = next(iter(movie.streams.audio), None)
            if sound and (sound.codec_context.channels > 8 or sound.codec_context.sample_rate > 192_000):
                raise CantDo("I couldn't read the sound in that video.")
            yield movie, video, sound


@dataclass
class Part:
    path: Path
    start: float
    length: float
    channels: int
    fps: float


def _info(path):
    with _source(path) as (movie, video, sound):
        start = float(video.start_time * video.time_base) if video.start_time is not None else (movie.start_time or 0) / av.time_base
        fps = float(video.average_rate or video.guessed_rate or 30)
        length = float(video.duration * video.time_base) if video.duration else (movie.duration or 0) / av.time_base
        if not length or path.suffix.lower() in (".mpg", ".mpeg", ".vob", ".nut"):
            # Some headers have no duration, others only an estimate. Count the tail by timestamp.
            if length > 30:
                _seek(movie, video, start + length - 30)
            for i, packet in enumerate(movie.demux(video)):
                if i >= MAX_FRAMES or packet.size > MAX_PACKET:
                    raise CantDo(TOO_LONG)
                if packet.pts is not None:
                    length = max(length, float(packet.pts * video.time_base) - start + (float(packet.duration * video.time_base) if packet.duration else 1 / (fps or 30)))
        if length > SECONDS or fps > 480:
            raise CantDo(TOO_LONG)
        if length <= 0 or fps <= 0:
            raise CantDo(BAD)
        return Part(path, start, length, sound.codec_context.channels if sound else 0, fps)


def _parts(paths, ops):
    parts = [_info(path) for path in paths]
    total = sum(p.length for p in parts)
    first, end = ops.get("range", (ops.get("cut", ops.get("still", 0)), ops.get("first", total)))
    if "last" in ops:
        first = max(0, total - ops["last"])
    if first >= total:
        raise CantDo("That time is past the end of the video.")
    keep, offset = [], 0
    for p in parts:
        start, stop = max(first - offset, 0), min(end - offset, p.length)
        if stop > start:
            keep.append(replace(p, start=p.start + start, length=stop - start))
        offset += p.length
    if not keep or sum(p.length for p in keep) / ops.get("speed", 1) > SECONDS:
        raise CantDo(TOO_LONG)
    return keep


def _turn(frame, video):
    # DISPLAYMATRIX is counterclockwise. Older PyAV also exposes the matrix as side data.
    angle = getattr(frame, "rotation", 0)
    if not hasattr(frame, "rotation"):
        for data in frame.side_data.values():
            if data.type.name == "DISPLAYMATRIX" and data.buffer_size >= 36:
                a, b = struct.unpack_from("=ii", bytes(data))
                angle = round(-math.degrees(math.atan2(b, a)))
                break
    return round((angle or -float(video.metadata.get("rotate", 0))) / 90) * 90 % 360


def _image(frame, video):
    dimensions((frame.width, frame.height), video=True)
    angle = _turn(frame, video)
    image = frame.to_image()
    return image.transpose({90: Image.Transpose.ROTATE_90, 180: Image.Transpose.ROTATE_180, 270: Image.Transpose.ROTATE_270}[angle]) if angle else image


def _seek(movie, video, start):
    if start > float((video.start_time or 0) * video.time_base) + .1:
        try:
            movie.seek(int(start / video.time_base), stream=video, backward=True)
        except av.FFmpegError:
            pass  # non-seekable containers can still be read in order


def _frames(movie, video, sound, part):
    """Hold one picture at the left cut. It may have begun well before it on a variable-rate phone."""
    _seek(movie, video, part.start)
    held, began, over, quiet = None, False, False, sound is None
    streams = [video, sound] if sound else [video]
    pictures = 0
    for packet in movie.demux(streams):
        if packet.size > MAX_PACKET:
            raise CantDo(BAD)
        picture = packet.stream.index == video.index
        if (over if picture else quiet):
            continue
        for frame in packet.decode():
            if frame.pts is None:
                raise CantDo("I couldn't read the timing in that video.")
            at = float(frame.pts * frame.time_base) - part.start
            if picture:
                pictures += 1
                if pictures > MAX_FRAMES:
                    raise CantDo(TOO_LONG)
                if at <= 0:
                    held = frame
                    continue
                if not began and held is not None:
                    yield 0, held
                    began, held = True, None
                if at >= part.length:
                    over = True
                    break
                yield at if began else 0, frame
                began = True
            elif at >= part.length:
                quiet = True
                break
            elif at + frame.samples / frame.sample_rate > 0:
                yield at, frame
        if over and quiet:
            break
    if not began:
        if held is None:
            raise CantDo("I couldn't find a frame at that time.")
        yield 0, held


def _first(part):
    with _source(part.path) as (movie, video, _):
        _, frame = next(_frames(movie, video, None, part))
        return _image(frame, video)


def _even(size, ops):
    w, h = size
    if "crop" in ops and "width" not in ops:
        a, b = RATIOS[ops["crop"]]
        unit = min(w // a, h // b) // 2 * 2
        if unit:
            return dimensions((a * unit, b * unit), video=True)
    return dimensions((w // 2 * 2, h // 2 * 2), video=True)


class _Pictures:
    def __init__(self, out, codec, size, fps, smaller, length, overlay=None):
        self.overlay = overlay
        nv = codec == "h264_nvenc"
        options = ({"preset": "p5", "rc": "vbr", "cq": "30" if smaller else "21"} if nv else
                   {"preset": "veryfast", "crf": "28" if smaller else "20", "threads": "3"})
        self.out, self.size = out, size
        self.filters = media_filters.Frames(size, TICK)
        self.stream = out.add_stream(codec, rate=max(1, min(60, round(fps))), options=options)
        enc = self.stream.codec_context
        enc.width, enc.height = size
        enc.time_base, enc.pix_fmt, enc.max_b_frames = TICK, "yuv420p", 0
        self.length, self.previous = round(length / TICK), None
        self.last = -1
        enc.open()

    def add(self, frame, video, at, ops, first):
        pts = round(at / TICK)
        if pts <= self.last or not first and pts - self.last < 1490:  # at most 60 fps
            return
        angle = (_turn(frame, video) - ops.get("rotate", 0)) % 360
        simple = not ops.keys() & {"crop", "flip", "mono", "brightness", "contrast", "warmth", "sharpen", "blur"}
        if simple and not angle and abs(frame.width * self.size[1] - frame.height * self.size[0]) <= max(self.size):
            picture = frame
        else:
            picture = self.filters.apply(frame, angle, ops, pts)
        if picture is None:
            im = media_photo.transform(_image(frame, video), ops, video=True)
            if im.size != self.size and abs(im.width / im.height - self.size[0] / self.size[1]) > .02:
                im = media_photo.fitted(im, self.size)
            picture = av.VideoFrame.from_image(im)
        picture = picture.reformat(width=self.size[0], height=self.size[1], format="yuv420p")
        picture.time_base, picture.pts, picture.pict_type = TICK, pts, 0
        if self.overlay:
            picture = self.overlay(picture)
        self.last = pts
        self._mux(self.stream.encode(picture))

    def _mux(self, packets):
        for packet in packets:
            if self.previous is not None:
                self.previous.duration = packet.pts - self.previous.pts
                self.out.mux(self.previous)
            self.previous = packet

    def finish(self):
        self._mux(self.stream.encode())
        if self.previous is None:
            raise CantDo(BAD)
        self.previous.duration = max(1, self.length - self.previous.pts)
        self.out.mux(self.previous)


def _write(dst, parts, size, ops, codec, progress, overlay=None):
    speed = ops.get("speed", 1)
    total = sum(p.length for p in parts)
    channels = max(p.channels for p in parts) if ops.get("sound") != "off" else 0
    if not channels and ops.get("sound") == "on":
        raise CantDo("There's no sound in the original video to turn on.")
    check_at = 0.0
    with av.open(str(dst), "w", format="mp4", options={"movflags": "faststart", "max_interleave_delta": "2000000"}) as out:
        pictures = _Pictures(out, codec, size, max(p.fps for p in parts) * speed, "smaller" in ops, total / speed, overlay)
        audio = media_sound.sound(out, channels, total, speed, "smaller" in ops)
        offset = 0
        for part in parts:
            with _source(part.path) as (movie, video, sound):
                if audio:
                    audio.begin(part.start, part.length, offset)
                for at, frame in _frames(movie, video, sound if audio else None, part):
                    if isinstance(frame, av.VideoFrame):
                        if time.monotonic() >= check_at:
                            if shutil.disk_usage(dst.parent).free < RESERVE:
                                raise CantDo("There's too little free space to finish that video.")
                            if dst.exists() and dst.stat().st_size > MOST_VIDEO_BYTES:
                                raise CantDo("That video is too big to save.")
                            check_at = time.monotonic() + 1
                        pictures.add(frame, video, (offset + at) / speed, ops, at == 0)
                        if audio and not sound:
                            audio.silence(round((offset + at) * media_sound.RATE))
                        progress("Encoding the video", (offset + at) / total)
                    else:
                        audio.add(frame)
                offset += part.length
                if audio:
                    if not sound:
                        audio.silence(audio.until)
                    audio.end()
        pictures.finish()
        if audio:
            audio.finish()
        progress("Finishing the video")
    return {"seconds": total / speed, "silent": bool(channels) and not audio, "audio": bool(audio)}


def edit(paths, dst, ops, model, progress):
    if "gif" in ops:
        from . import media_gif

        return media_gif.make(paths, dst, ops, progress)
    parts = _parts(paths, ops)
    first = _first(parts[0])
    if "still" in ops:
        return media_photo.save(first, dst, ops, model, progress)
    first = media_photo.transform(first, ops, video=True)
    size = _even(first.size, ops)
    info = {"width": size[0], "height": size[1], "preview": media_photo.thumbnail(first)}
    del first
    try:
        done = _write(dst, parts, size, ops, "h264_nvenc", progress)
    except (av.FFmpegError, ValueError):
        progress("Encoding on the processor")
        done = _write(dst, parts, size, ops, "libx264", progress)
    if "smaller" in ops and dst.stat().st_size >= sum(p.stat().st_size for p in paths):
        done["not_lighter"] = True
    return {**info, **done}
