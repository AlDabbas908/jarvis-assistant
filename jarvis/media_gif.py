"""A silent looping GIF, made by the file worker with PyAV's FFmpeg filters."""
from __future__ import annotations

import io
from dataclasses import replace
from fractions import Fraction

import av
from PIL import Image

from . import media_photo, media_video
from .file_work import CantDo
from .media_edits import dimensions

LIMIT = 8_000_000
TICK = Fraction(1, 100)  # GIF delays are in hundredths of a second
QUALITY = ((480, 15), (480, 10), (480, 6), (360, 6), (240, 6), (160, 6))


def _samples(part):
    """For long requests, seek to samples instead of decoding hours before the first size check."""
    step = part.length / 24
    if part.length > 60:
        for i in range(24):
            at = step * i
            sample = replace(part, start=part.start + at, length=step)
            yield at, av.VideoFrame.from_image(media_video._first(sample))
        return
    with media_video._source(part.path) as (movie, video, _):
        due = 0
        for at, frame in media_video._frames(movie, video, None, part):
            if at >= due:
                yield at, frame
                due = at + step


def _palette(part, progress):
    """One steady palette for the whole stretch. Bound the histogram even on hours of noisy video."""
    graph = av.filter.Graph()
    graph.threads = 2
    source = graph.add_buffer(width=96, height=96, format="rgb24", time_base=TICK)
    colours = graph.add("palettegen")
    sink = graph.add("buffersink")
    source.link_to(colours)
    colours.link_to(sink)
    graph.configure()
    for at, frame in _samples(part):
        progress("Choosing the GIF colours", at / part.length)
        sample = frame.reformat(width=96, height=96, format="rgb24")
        sample.time_base, sample.pts = TICK, round(at * 100)
        source.push(sample)
    source.push(None)
    return sink.pull()


def _filter(size, palette):
    graph = av.filter.Graph()
    graph.threads = 2
    source = graph.add_buffer(width=size[0], height=size[1], format="rgb24", time_base=TICK)
    colours = graph.add_buffer(width=palette.width, height=palette.height, format=palette.format.name, time_base=TICK)
    use = graph.add("paletteuse", dither="bayer")
    sink = graph.add("buffersink")
    source.link_to(use)
    colours.link_to(use, 0, 1)
    use.link_to(sink)
    graph.configure()
    colours.push(palette)
    colours.push(None)
    return source, sink


def _encode(part, size, fps, palette, progress):
    """Stop a failed attempt as soon as its packets fill the budget. Never buffer the movie."""
    source, sink = _filter(size, palette)
    data = io.BytesIO()
    end = max(1, round(part.length * 100))
    total, previous = 0, -1
    with media_video._source(part.path) as (movie, video, _), av.open(data, "w", format="gif", options={"loop": "0"}) as out:
        stream = out.add_stream("gif", rate=fps)
        codec = stream.codec_context
        codec.width, codec.height = size
        codec.time_base, codec.pix_fmt = TICK, "pal8"
        for at, frame in media_video._frames(movie, video, None, part):
            if frame.is_corrupt:
                raise CantDo(media_video.BAD)
            slot = int((at + .0005) * fps)  # timestamps in some containers are rounded to milliseconds
            pts = round(at * 100)
            if slot <= previous or pts >= end:
                continue
            previous = slot
            progress(f"Making the GIF at {size[0]} pixels and {fps} frames a second", at / part.length)
            image = media_video._image(frame, video).resize(size, Image.Resampling.LANCZOS)
            picture = av.VideoFrame.from_image(image)
            picture.time_base, picture.pts = TICK, pts
            source.push(picture)
            for packet in stream.encode(sink.pull()):
                total += packet.size
                if total >= LIMIT:
                    return None, at
                packet.duration = end - packet.pts  # the muxer uses this for the final picture
                out.mux(packet)
        out.mux(stream.encode())
    gif = data.getvalue()
    return (gif if 0 < len(gif) < LIMIT else None), part.length


def make(paths, dst, ops, progress):
    timed = ops.keys() & {"first", "last", "range"}
    part, = media_video._parts(paths, ops if timed else {"first": 6})
    requested = ops.get("first", ops.get("last", 6))
    if "range" in ops:
        start, end = ops["range"]
        requested = end - start
    first = media_video._first(part)
    palette = _palette(part, progress)
    original = part
    for width, fps in QUALITY:
        size = dimensions((width, round(first.height * width / first.width)), video=True)
        data, reached = _encode(part, size, fps, palette, progress)
        if data:
            break
    while not data:
        # Keep the end for "last five seconds", the beginning for a range or a first stretch.
        length = int(reached * .9 * fps) / fps
        if length < 1 / fps:
            raise CantDo("Even one frame is too large. I can't make the GIF small enough. Choose a simpler scene.")
        part = replace(part, start=original.start + (original.length - length if "last" in ops else 0), length=length)
        data, reached = _encode(part, size, fps, palette, progress)
    if part.start != original.start:
        first = media_video._first(part)
    dst.write_bytes(data)
    return {"width": width, "height": size[1], "fps": fps, "size": len(data), "seconds": round(part.length, 2),
            "shortened": part.length < original.length, "short_source": original.length + .005 < requested,
            "preview": media_photo.thumbnail(first)}
