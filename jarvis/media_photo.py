"""Upright pictures and the same edits on a video frame. Only the pixels go into a new file."""
from __future__ import annotations

import base64
import io
import math
from pathlib import Path

from PIL import Image, ImageEnhance, ImageFilter, ImageOps

from . import file_work
from .file_work import CantDo, _flat
from .media_edits import RATIOS, dimensions

_FORMATS = {".jpg": "JPEG", ".jpeg": "JPEG", ".webp": "WEBP", ".png": "PNG"}
_TURN = {90: Image.Transpose.ROTATE_270, -90: Image.Transpose.ROTATE_90, 180: Image.Transpose.ROTATE_180}
_GOOD = Image.Resampling.LANCZOS
_QUICK = Image.Resampling.BILINEAR


def _read(path, fmt):
    with Image.open(path, formats=[fmt]) as source:
        dimensions(source.size)
        if getattr(source, "is_animated", False):
            raise CantDo("That's animated. Select a single photo instead.")
        mode = "RGBA" if "A" in source.getbands() or "transparency" in source.info else "RGB"
        return ImageOps.exif_transpose(source).convert(mode)


def _heic(path):
    """Check the image spatial extents before asking the system's HEIF reader to allocate a bitmap."""
    with path.open("rb") as f:
        data = f.read(4 * 1024 * 1024)
    if data[4:8] != b"ftyp" or data[8:12] not in (b"heic", b"heix", b"hevc", b"hevx", b"mif1", b"msf1"):
        raise CantDo("That file doesn't look like a HEIC photo.")
    marker = b"\x00\x00\x00\x14ispe\x00\x00\x00\x00"
    at = data.find(marker)
    if at < 0:
        raise CantDo("I couldn't check the size of that HEIC photo.")
    while at >= 0:
        dimensions((int.from_bytes(data[at + 12:at + 16], "big"), int.from_bytes(data[at + 16:at + 20], "big")))
        at = data.find(marker, at + 20)


def photo(path):
    try:
        fmt = _FORMATS.get(path.suffix.lower())
        if fmt:
            return _read(path, fmt)
        _heic(path)
        if "HEIF" in Image.registered_extensions().values():
            return _read(path, "HEIF")
        try:
            with file_work._as_jpeg(path) as converted:
                return _read(converted, "JPEG")
        except CantDo as e:
            raise CantDo("I couldn't read that HEIC photo on this computer.") from e
    except CantDo:
        raise
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as e:
        raise CantDo("That photo may be damaged or have the wrong file ending.") from e


def smaller_png(src, dst, limit):
    """A transparent edit must still be transparent when it goes as a smaller attachment."""
    im = photo(src)
    im.info.clear()
    size, scale = src.stat().st_size, 1.0
    for _ in range(5):
        scale *= min(.90, .95 * math.sqrt(limit / size))
        shape = tuple(max(1, round(n * scale)) for n in im.size)
        im.resize(shape, _GOOD).save(dst, "PNG")
        size = dst.stat().st_size
        if size <= limit:
            return
    raise CantDo("I couldn't make that PNG small enough to send.")


def _level(im):
    """Find the angle that brings long edges into the same rows or columns on a small copy."""
    import numpy as np

    sample = im.convert("L")
    sample.thumbnail((400, 400))
    if min(sample.size) < 8:
        return 0
    dy, dx = np.gradient(np.asarray(sample, dtype=np.float32))
    strength = np.hypot(dx, dy)
    y, x = np.nonzero(strength >= max(10, np.percentile(strength, 90)))
    if len(x) < 16:
        return 0
    weights = strength[y, x]
    x, y = x - sample.width / 2, y - sample.height / 2

    def score(degrees):
        a = math.radians(degrees)
        c, s = math.cos(a), math.sin(a)
        return sum(np.square(np.bincount(np.rint(p + 400).astype(int), weights)).sum() for p in (x * c - y * s, y * c + x * s))

    best = max((n / 2 for n in range(-30, 31)), key=score)
    return best if score(best) > score(0) * 1.1 else 0


def _straighten(im, degrees):
    if not degrees:
        return im
    # A centred rectangle of the original proportions that misses all four empty corners.
    w, h = im.size
    angle = math.radians(abs(degrees))
    scale = 1 / (math.cos(angle) + max(w / h, h / w) * math.sin(angle))
    width, height = max(1, int(w * scale)), max(1, int(h * scale))
    x, y = (w - width) // 2, (h - height) // 2
    return im.rotate(-degrees, resample=Image.Resampling.BICUBIC).crop((x, y, x + width, y + height))


def _crop(im, ops):
    if "edge" in ops:
        side, amount = ops["edge"]
        w, h = im.size
        x, y = round(w * amount / 100), round(h * amount / 100)
        im = im.crop((x if side == "left" else 0, y if side == "top" else 0, w - x if side == "right" else w, h - y if side == "bottom" else h))
    if "crop" not in ops:
        return im
    a, b = RATIOS[ops["crop"]]
    w, h = im.size
    unit = min(w // a, h // b)
    if not unit:
        raise CantDo("That picture is too small for this crop.")
    size = a * unit, b * unit
    if "keep" in ops:
        # Keep the original long side when possible. Only the soft background is enlarged.
        unit = max(unit, min(max(w, h), 1920) // max(a, b))
        return fitted(im, (a * unit, b * unit))
    x, y = (w - size[0]) // 2, (h - size[1]) // 2
    return im.crop((x, y, x + size[0], y + size[1]))


def fitted(im, size):
    """Contain a whole frame, with a soft copy behind the unused part."""
    if im.size == size:
        return im
    w, h = size
    small = (max(1, round(96 * w / max(size))), max(1, round(96 * h / max(size))))
    backdrop = ImageOps.fit(im, small, method=_QUICK).filter(ImageFilter.GaussianBlur(6)).resize(size, _QUICK)
    front = ImageOps.contain(im, size, method=_QUICK)
    backdrop.paste(front, ((w - front.width) // 2, (h - front.height) // 2))
    return backdrop


def _blur(im, area):
    w, h = im.size
    x = 0 if "left" in area else 2 if "right" in area else 1
    y = 0 if "top" in area else 2 if "bottom" in area else 1
    box = (x * w // 3, y * h // 3, (x + 1) * w // 3, (y + 1) * h // 3)
    if area in ("top", "bottom"):
        box = (0, box[1], w, box[3])
    if area in ("left", "right"):
        box = (box[0], 0, box[2], h)
    im.paste(im.crop(box).filter(ImageFilter.GaussianBlur(max(3, min(w, h) / 35))), box)
    return im


def _colour(im, ops):
    alpha = im.getchannel("A") if "A" in im.getbands() else None
    if alpha:
        im = im.convert("RGB")
    if "brightness" in ops:
        im = ImageEnhance.Brightness(im).enhance(ops["brightness"])
    if "contrast" in ops:
        im = ImageEnhance.Contrast(im).enhance(ops["contrast"])
    if "warmth" in ops:
        shift = ops["warmth"]
        im = im.point([min(255, max(0, round(i + c))) for c in (shift, 0, -shift) for i in range(256)])
    if "mono" in ops:
        im = ImageOps.grayscale(im).convert("RGB")
    if "sharpen" in ops:
        im = im.filter(ImageFilter.UnsharpMask(radius=1.5, percent=130, threshold=3))
    if alpha:
        im.putalpha(alpha)
    return im


def transform(im, ops, *, video=False, model=None, progress=None):
    if "rotate" in ops:
        im = im.transpose(_TURN[ops["rotate"]])
    if "flip" in ops:
        im = im.transpose(Image.Transpose.FLIP_LEFT_RIGHT if ops["flip"] == "horizontal" else Image.Transpose.FLIP_TOP_BOTTOM)
    if "straighten" in ops:
        im = _straighten(im, ops["straighten"] or _level(im))
    im = _crop(im, ops)
    if "width" in ops or "smaller" in ops:
        width = ops.get("width") or max(2, int(im.width * min(2 / 3, 1280 / max(im.size))))
        height = max(1, round(im.height * width / im.width))
        size = dimensions((width, height), video=video)
        im = im.resize(size, _QUICK if video else _GOOD)
    colour = ops.get("background")
    if colour:
        from .u2net import foreground

        progress("Finding the background")
        alpha = foreground(im, Path(model))
    if ops.keys() & {"brightness", "contrast", "warmth", "mono", "sharpen"}:
        im = _colour(im, ops)
    if colour == "clear":
        im.putalpha(alpha)
        im.paste((0, 0, 0, 0), mask=alpha.point([255] + [0] * 255))  # no old background under fully clear pixels
    elif colour:
        solid = Image.new("RGB", im.size, colour)
        solid.paste(im, mask=alpha)
        im = solid
    if "blur" in ops:
        im = _blur(im, ops["blur"])
    return im


def thumbnail(im):
    """A small, private preview for the display. No file path for the browser to follow."""
    thumb = im.copy() if max(im.size) <= 640 else ImageOps.contain(im, (640, 640), method=_GOOD)
    thumb.info.clear()
    data = io.BytesIO()
    thumb.save(data, "PNG" if "A" in thumb.getbands() else "JPEG", quality=82)
    return "data:image/" + ("png" if "A" in thumb.getbands() else "jpeg") + ";base64," + base64.b64encode(data.getvalue()).decode("ascii")


def save(im, dst, ops, model, progress):
    im = transform(im, ops, model=model, progress=progress)
    progress("Saving the picture")
    jpeg = dst.suffix.lower() in (".jpg", ".jpeg")
    if jpeg:
        im = _flat(im)
    im.info.clear()  # no GPS, EXIF thumbnail, comments, XMP or orientation tag
    im.save(dst, "JPEG" if jpeg else "PNG", quality=94, subsampling=0)
    return {"width": im.width, "height": im.height, "preview": thumbnail(im)}
