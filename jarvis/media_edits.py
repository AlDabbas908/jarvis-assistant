"""The entire language for editing a copy. Both the voice side and the file worker check it."""
from __future__ import annotations

import json
import math
from pathlib import Path

from .file_work import CantDo, VIDEOS

PHOTOS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif"}
MOVIES = VIDEOS | {".3gp", ".3g2", ".f4v", ".mts", ".m2t", ".m2ts", ".ts", ".flv", ".mpg", ".mpeg", ".vob", ".ogv", ".asf",
                   ".mxf", ".dv", ".nut", ".rm", ".rmvb"}
RATIOS = {"square": (1, 1), "wide": (16, 9), "vertical": (9, 16), "4:5": (4, 5)}
COLOURS = ("clear", "white", "black", "red", "green", "blue", "yellow", "pink", "orange", "purple", "grey", "beige", "navy", "teal")
AREAS = ("top left", "top", "top right", "left", "centre", "right", "bottom left", "bottom", "bottom right")
HOURS = 12
SECONDS = HOURS * 3600
MOST_BYTES = 128_000_000
MOST_VIDEO_BYTES = 64_000_000_000
PIXELS = 32_000_000
EDGE = 16_384
MAX_EDITS = 16
REFUSAL = "I don't change people or what they wear, do or say, add or remove anyone, or generate pictures."
INVALID = "I can't do that edit as requested."

TOOL = ('Edit a photo or video of the user’s own in ONE action, always a new copy. Never generate images, change a person, face, body, '
        'clothing, age, actions or speech or add/remove people, even via other tools. For that use [["refuse"]]. '
        'target: this (selected or open), it (last result), these (two selected videos) or the file description as for file_job. '
        'text: a JSON array of edits, e.g. [["range",20,35],["crop","vertical"],["keep"]]. '
        'Each edit is an array with one of these names then only its arguments. Both: crop square|wide|vertical|4:5, '
        'rotate 90|-90|180 clockwise degrees, flip horizontal|vertical, width 1..8192, brightness or contrast factor 0.5..2, '
        'warmth -50..50, mono, sharpen, blur area (e.g. top left, centre, bottom). '
        'Photo: edge left|right|top|bottom percent 1..45, straighten clockwise degrees -15..15 (0 auto), '
        'background clear|white|black|red|green|blue|grey, format png|jpeg. Video: first, last, cut (discard beginning) or still '
        'each with seconds, range start end in seconds, keep (entire picture on blurred backing with crop), speed 0.5..2, '
        'sound on|off, smaller, join (two videos). For a GIF use [["gif"]] alone (first 6 seconds) or with just first, last or range. '
        'Use target "last clip" for the clip I saved. No other steps, paths, code or filters. Leave say empty.')


def _number(n, low, high):
    return type(n) in (int, float) and low <= n <= high and math.isfinite(n)


# The arguments are data, including when they have come from a model.
_RULES = {
    "crop": (lambda s: isinstance(s, str) and s in RATIOS,),
    "keep": (), "smaller": (), "mono": (), "sharpen": (), "join": (), "gif": (),
    "rotate": (lambda n: type(n) is int and n in (-90, 90, 180),),
    "flip": (lambda s: s in ("horizontal", "vertical"),),
    "width": (lambda n: type(n) is int and 1 <= n <= 8192,),
    "edge": (lambda s: s in ("left", "right", "top", "bottom"), lambda n: _number(n, 1, 45)),
    "straighten": (lambda n: _number(n, -15, 15),),
    "brightness": (lambda n: _number(n, 0.5, 2),),
    "contrast": (lambda n: _number(n, 0.5, 2),),
    "warmth": (lambda n: _number(n, -50, 50),),
    "blur": (lambda s: s in AREAS,),
    "format": (lambda s: s in ("png", "jpeg"),),
    "background": (lambda s: s in COLOURS,),
    "sound": (lambda s: s in ("on", "off"),),
    "speed": (lambda n: _number(n, 0.5, 2),),
    "range": (lambda n: _number(n, 0, SECONDS), lambda n: _number(n, 0.01, SECONDS)),
    "still": (lambda n: _number(n, 0, SECONDS),),
    **dict.fromkeys(("first", "last", "cut"), (lambda n: _number(n, 0.01, SECONDS),)),
}
_TIME = {"range", "first", "last", "cut", "still"}
_VIDEO = _TIME | {"join", "keep", "sound", "speed", "smaller", "gif"}
_PHOTO = {"format", "background", "edge", "straighten"}


def checked(edits) -> dict:
    if isinstance(edits, str) and len(edits) <= 2048:
        try:
            edits = json.loads(edits)
        except (ValueError, RecursionError):
            raise CantDo(INVALID) from None
    if not isinstance(edits, list) or not 1 <= len(edits) <= MAX_EDITS:
        raise CantDo(INVALID)
    result = {}
    for part in edits:
        if not isinstance(part, list) or not part or not isinstance(part[0], str):
            raise CantDo(INVALID)
        op, *args = part
        if op == "refuse":
            raise CantDo(REFUSAL)
        rules = _RULES.get(op)
        if rules is None or op in result or len(args) != len(rules) or not all(test(a) for test, a in zip(rules, args)):
            raise CantDo(INVALID)
        result[op] = tuple(args) if len(args) > 1 else args[0] if args else True
    if len(_TIME.intersection(result)) > 1 or ("range" in result and result["range"][0] >= result["range"][1]):
        raise CantDo("Give me one stretch of the video, with the start before the end.")
    if "gif" in result and result.keys() - {"gif", "first", "last", "range"}:
        raise CantDo("Give me just the stretch of one video to make into a GIF.")
    if "keep" in result and "crop" not in result:
        raise CantDo("Tell me what shape to fit the whole video into.")
    if "still" in result and _VIDEO.intersection(result) != {"still"}:
        raise CantDo("Take a still from one video at a time, without changing its speed or sound.")
    if result.get("background") == "clear" and result.get("format") == "jpeg":
        raise CantDo("A JPEG can't have a transparent background. Ask for a PNG.")
    return result


def ending(paths: list[Path], ops: dict) -> str:
    """Check the combination before asking about a download or opening a file."""
    if len(paths) != (2 if "join" in ops else 1):
        raise CantDo("Select two videos to join." if "join" in ops else "Select just one photo or video to edit.")
    kinds = {p.suffix.lower() for p in paths}
    if kinds <= PHOTOS:
        if _VIDEO.intersection(ops):
            raise CantDo("That edit needs a video.")
    elif kinds <= MOVIES:
        if "gif" in ops:
            return ".gif"
        if "still" not in ops:
            if _PHOTO.intersection(ops):
                raise CantDo("I can only do that with a photo or a still.")
            return ".mp4"
    else:
        raise CantDo("I need a JPEG, PNG, WebP or HEIC photo, or a video I can read.")
    jpeg = ops.get("format") == "jpeg" or ("format" not in ops and "background" not in ops and kinds <= {".jpg", ".jpeg"})
    return ".jpg" if jpeg else ".png"


def check_size(paths):
    for path in paths:
        if not path.is_file() or path.is_symlink():
            raise CantDo("Select the original file in its folder, then ask me again.")
        size = path.stat().st_size
        if not size:
            raise CantDo("That file is empty.")
        if size > (MOST_VIDEO_BYTES if path.suffix.lower() in MOVIES else MOST_BYTES):
            raise CantDo("That file is too big for me to edit.")


def dimensions(size, *, video=False):
    w, h = size
    if min(w, h) < (2 if video else 1) or max(w, h) > (8192 if video else EDGE) or w * h > (9_000_000 if video else PIXELS):
        raise CantDo("That picture is too large or has an unusual shape, so I've left it alone.")
    return size
