"""Timed captions, shared by the editor, plain SubRip and FFmpeg's local libass renderer."""
from __future__ import annotations

import json
import re
import shutil
import sys
import tempfile
import textwrap
from pathlib import Path

from . import media_transcript as media
from .file_work import CantDo
from .making.common import right_to_left

WIDTH = 34
MISSING = "I need FFmpeg with its subtitles filter (libass) to burn captions. You can still save an SRT file."


def lines(words):
    return textwrap.wrap(words, width=WIDTH, break_on_hyphens=False) or [media.UNCLEAR]


def _split(start, end, words):
    """When only a segment is timed (e.g. Arabic), divide its time in proportion to the words."""
    pieces = lines(words)
    at = start
    for i, piece in enumerate(pieces):
        until = end if i + 1 == len(pieces) else start + round((end - start) * len(" ".join(pieces[:i + 1])) / len(words))
        if until > at:
            yield at, until, piece
        at = until


def cues(rows):
    out = []
    for start, end, words in rows:
        start = max(start, out[-1][1] if out else 0)
        for a, b, text in _split(start, end, words):
            if out:
                left, right, before = out[-1]
                joined = before + " " + text
                if (a - right < 550 and b - left <= 5500 and len(lines(joined)) <= 2
                        and media.UNCLEAR not in (before, text) and not re.search(r"[.!?؟]$", before)):
                    out[-1][1:] = [b, joined]
                    continue
            out.append([a, b, text])
    return out


def clock(ms):
    return f"{media.stamp(ms)},{ms % 1000:03}"


def _plain(text):
    # No HTML, ASS overrides, embedded line breaks or bidi controls supplied by a file or model.
    return media.clean(text).translate(str.maketrans("<>{}\\", "‹›｛｝⧵"))


def srt(rows):
    def piece(i, a, b, text):
        parts = [("\u200f" if right_to_left(line) else "") + line for line in lines(_plain(text))]
        return f"{i}\n{clock(a)} --> {clock(b)}\n" + "\n".join(parts) + "\n"

    return "\n".join(piece(i, *r) for i, r in enumerate(rows, 1))


def translate(rows, language, ask, check):
    from .making.translate import _words

    class Writer:
        def ask(self, prompt, schema):
            check()
            return json.loads(ask(prompt, output_schema=schema))

    result = [r.copy() for r in rows]
    for start in range(0, len(rows), 60):
        batch = [{"id": i, "text": text} for i, (_, _, text) in enumerate(rows[start:start + 60], start) if text != media.UNCLEAR]
        if batch:
            for i, words in _words(Writer(), batch, language).items():
                text = media.clean(words)
                if not text or len(text) > 180:
                    raise CantDo("A translated line wouldn't fit. I kept the original captions.")
                result[i][2] = text
    return result


def _fonts(folder):
    # Some PyAV wheels build libass without a system font provider. Give it only known local fonts.
    folder.mkdir()
    if sys.platform == "win32":
        fonts = {"Arial": "C:/Windows/Fonts/arialbd.ttf", "Tahoma": "C:/Windows/Fonts/tahomabd.ttf"}
    elif sys.platform == "darwin":
        fonts = {"Arial": "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
                 "Geeza Pro": "/System/Library/Fonts/GeezaPro.ttc"}
    else:
        fonts = {"DejaVu Sans": "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"}
    found = []
    for name, file in fonts.items():
        if Path(file).is_file():
            shutil.copyfile(file, folder / Path(file).name)
            found.append(name)
    if not found:
        raise CantDo("I couldn't find a local font for the video. You can still save an SRT file.")
    return found[0]


def _ass(rows, size, style, family):
    w, h = size
    font = max(9, round(min(w / 20, h / 13) * (1.32 if style["big"] else 1)))
    margin = max(4, round(h * .065))
    colour = "&H0000FFFF" if style["yellow"] else "&H00FFFFFF"
    align = 8 if style["top"] else 2
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 0
ScaledBorderAndShadow: yes
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{family},{font},{colour},&H00FFFFFF,&H00101010,&H80000000,-1,0,0,0,100,100,0,0,1,{max(1, font / 16):.1f},1,{align},{w // 20},{w // 20},{margin},1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    def at(ms):
        return clock(ms)[:-1].replace(",", ".")

    parts = []
    for a, b, text in rows:
        label = r"\N".join(lines(_plain(text)))
        parts.append(f"Dialogue: 0,{at(a)},{at(b)},Default,,0,0,0,,{label}\n")
    return head + "".join(parts)


def burn(path, dst, rows, style, progress):
    """One pass with the usual oriented frames, sound, disk checks and timestamp handling."""
    import av

    from . import media_video as video

    if "ass" not in av.filter.filters_available:
        raise CantDo(MISSING)
    part = video._info(path)
    size = video._even(video._first(part).size, {})
    with tempfile.TemporaryDirectory(prefix="jarvis-captions-") as folder:
        script = Path(folder) / "lines.ass"
        fonts = Path(folder) / "fonts"
        script.write_text(_ass(rows, size, style, _fonts(fonts)), encoding="utf-8")
        graph = av.filter.Graph()
        graph.threads = 2
        source = graph.add_buffer(width=size[0], height=size[1], format="yuv420p", time_base=video.TICK)
        try:
            subtitles = graph.add("ass", filename=str(script), fontsdir=str(fonts), shaping="complex")
            sink = graph.add("buffersink")
            source.link_to(subtitles)
            subtitles.link_to(sink)
            graph.configure()
        except (av.FFmpegError, ValueError) as e:
            raise CantDo(MISSING) from e

        def draw(frame):
            source.push(frame)
            return sink.pull()

        done = video._write(dst, [part], size, {}, "libx264", progress, overlay=draw)
        if part.channels and not done["audio"]:
            raise CantDo("I couldn't keep the sound. You can still save an SRT file.")
