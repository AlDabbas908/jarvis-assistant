"""What the floating Jarvis and the undo strip look like, as pictures: rows of blue, green, red and alpha, already multiplied by the alpha,
which is how both Windows and macOS want a see-through window.

He is the hologram himself: orb.webp is eight seconds of holo.js, filmed as brightness alone (tools/orb) so that it can be any of his
colours, and its last picture leads into its first.
"""
from __future__ import annotations

import functools
import math
import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageSequence, features

from ..arabic_names import arabic

HERE = Path(__file__).resolve().parent
FILM_FPS = 12
SOLID = 0.8      # a picture's brightest strokes, so that a pulse has somewhere to go
WHITE, SOFT, GOLD = (246, 236, 220), (179, 164, 140), (247, 181, 72)
TONES = {  # dim, body and bright, as in core.js
    "gold": ((255, 96, 14), (255, 164, 44), (255, 236, 190)), "ice": ((16, 104, 196), (84, 190, 246), (226, 246, 255)),
    "violet": ((98, 58, 220), (170, 142, 255), (240, 234, 255)), "rose": ((214, 44, 92), (255, 134, 160), (255, 232, 238)),
    "white": ((120, 132, 142), (206, 216, 222), (255, 255, 255)), "friday": ((112, 34, 196), (240, 108, 186), (255, 234, 224)),
    "ultron": ((20, 60, 200), (70, 140, 255), (214, 232, 255)), "edith": ((12, 120, 70), (92, 232, 150), (232, 255, 240)),
}


@functools.lru_cache(8)
def tones_of(colour: str) -> tuple:
    """The same for whatever the stage's colour is: one of those above, or "#rrggbb"."""
    if colour.startswith("#"):
        from ..style import tones

        return tones(colour)
    return TONES.get(colour, TONES["gold"])


@functools.lru_cache(4)
def film(size: int) -> np.ndarray:
    """Every picture of him at this size, one after another."""
    with Image.open(HERE / "orb.webp") as f:
        return np.stack([np.asarray(p.convert("L").resize((size, size), Image.LANCZOS)) for p in ImageSequence.Iterator(f)])


@functools.lru_cache(4)
def shade(size: int) -> np.ndarray:
    """The dark behind him, so that he shows on a white page. It is gone before the edge."""
    y, x = np.mgrid[:size, :size]
    out = np.hypot(x + 0.5 - size / 2, y + 0.5 - size / 2) / (size / 2)
    return (255 * np.interp(out, [0, 0.62, 0.8, 1], [0.96, 0.96, 0.7, 0])).astype(np.uint8)


def ramp(tones, strong: float) -> np.ndarray:
    """The colour (blue, green, red, alpha) of each brightness from 0 to 255."""
    at = np.minimum(np.arange(256) * SOLID * strong, 255)
    low, mid, high = (np.array(t, float) for t in tones)
    rgb = np.stack([np.interp(at, [0, 45, 105, 225], [0, low[k] * 0.55, mid[k], high[k]]) for k in range(3)], 1)
    return np.concatenate([rgb[:, ::-1], rgb.max(1, keepdims=True)], 1).astype(np.uint8)


def orb(size: int, at: float, tones, strong: float = 1.0) -> np.ndarray:
    """Him, `at` seconds into the film, which goes round and round."""
    pictures, dark = film(size), shade(size)
    n, part = divmod(at * FILM_FPS, 1)
    a, b, part = pictures[int(n) % len(pictures)], pictures[(int(n) + 1) % len(pictures)], int(part * 256)
    lit = ((a.astype(np.uint16) * (256 - part) + b.astype(np.uint16) * part) >> 8).astype(np.uint8)
    out = ramp(tones, strong)[lit]
    np.maximum(out[..., 3], dark, out=out[..., 3])
    out[dark == 0] = 0  # nothing at all past his edge
    return out


# ---------- words ----------
@functools.lru_cache(16)
def font(size: int, weight: int = 400) -> ImageFont.FreeTypeFont:
    try:
        f = ImageFont.truetype(str(HERE / "static" / "saira.woff2"), size)
        f.set_variation_by_axes([weight, 88])
        return f
    except (OSError, NotImplementedError):  # a Pillow that can't read this kind of font
        return ImageFont.load_default(size)


def drawable(text: str) -> str:
    """The text without emoji, or "" if it is in letters his font hasn't got, such as Arabic: boxes would say nothing."""
    text = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200D]+", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return "" if any(c.isalpha() and ord(c) > 0x24F for c in text) else "".join(c for c in text if ord(c) < 0x250 or 0x2010 <= ord(c) <= 0x2044 or c == "€")


@functools.lru_cache(16)
def _arabic_font(size):
    # RAQM handles joining, combining marks and bidi, including the Latin parts of the same line.
    if features.check("raqm"):
        for path in ("C:/Windows/Fonts/arial.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf",
                     "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
            if Path(path).is_file():
                try:
                    return ImageFont.truetype(path, size, layout_engine=ImageFont.Layout.RAQM)
                except (OSError, ValueError):
                    pass
    return None


def _label(text, size, weight=400):
    if arabic(text) and (face := _arabic_font(size)):
        return " ".join(text.split()), face
    return drawable(text), font(size, weight)


def fit(text: str, f, wide: int) -> str:
    """As much of the text as there is room for."""
    if f.getlength(text) <= wide:
        return text
    while text and f.getlength(text + "…") > wide:
        text = text[:-1]
    return text.rstrip(" ,.;:") + "…"


def _finished(img: Image.Image) -> np.ndarray:
    a = np.asarray(img).astype(np.uint16)
    out = np.empty(a.shape, np.uint8)
    for i, k in enumerate((2, 1, 0)):
        out[..., i] = a[..., k] * a[..., 3] // 255
    out[..., 3] = a[..., 3]
    return out


def card(title: str, text: str, scale: float, right: bool = True, accent=GOLD) -> np.ndarray:
    """What he is doing, beside him. right: he is to the right of it."""
    px = lambda v: round(v * scale)
    title, small = _label(title, px(15))
    text, big = _label(text, px(18))
    text = fit(text, big, px(310))
    wide = math.ceil(max(small.getlength(title), big.getlength(text))) + px(40)
    high = px(74 if title and text else 44)
    img = Image.new("RGBA", (wide, high), (10, 9, 11, 242))
    glow = np.linspace(26, 0, max(2, round(wide * 0.45))).astype(np.uint8)
    side = np.zeros((high, wide), np.uint8)
    side[:, :len(glow)] = glow
    if not right:
        side = side[:, ::-1]
    img = Image.composite(Image.new("RGBA", img.size, (255, 190, 100, 242)), img, Image.fromarray(side))
    d, edge = ImageDraw.Draw(img), max(2, px(2))
    d.rectangle((wide - edge, 0, wide, high) if right else (0, 0, edge - 1, high), fill=(*accent, 255))
    if title and text:
        d.text((px(20), px(24)), title, font=small, fill=SOFT, anchor="lm")
        d.text((px(20), px(49)), text, font=big, fill=WHITE, anchor="lm")
    else:
        d.text((px(20), high // 2), title or text, font=small if title else big, fill=WHITE, anchor="lm")
    return _finished(img)


STRIP = (620, 92)
UNDO = (492, 24, 102, 42)  # the button: left, top, width, height


@functools.lru_cache(2)
def _corners(scale: float) -> np.ndarray:
    """How much of each point of the strip is there: its two lower corners are round."""
    w, h, k = round(STRIP[0] * scale), round(STRIP[1] * scale), 3
    img = Image.new("L", (w * k, h * k), 0)
    ImageDraw.Draw(img).rounded_rectangle((0, -60 * k, w * k - 1, h * k - 1), round(22 * scale * k), fill=255)
    return np.asarray(img.resize((w, h), Image.LANCZOS)).astype(np.uint16)


@functools.lru_cache(4)
def _strip(who: str, words: str, app: str, scale: float, key: str) -> np.ndarray:
    px = lambda v: round(v * scale)
    img = Image.new("RGBA", (px(STRIP[0]), px(STRIP[1])), (6, 7, 11, 255))
    d = ImageDraw.Draw(img)
    who, big = _label(who, px(20), 450)
    words, small = _label(words, px(17))
    room = px(UNDO[0] - 108 - 16)
    top = (f"Handing in {who}" if who else "Handing in your work") if app == "Toddle" else f"Sending to {who}" if who else f"Sending your {'email' if app == 'email' else 'message'}"
    line, action = f"“{words}”" if words else app, "Undo"
    if app == "recording":
        top, line, action = "Recording your voice message", "Say “that's it” or press Esc to finish", "Stop"
    d.text((px(108), px(31)), fit(top, big, room), font=big, fill=WHITE, anchor="lm")
    d.text((px(108), px(57)), fit(line, small, room), font=small, fill=SOFT, anchor="lm")
    x, y, w, h = (px(v) for v in UNDO)
    d.rectangle((x, y, x + w, y + h), outline=(150, 112, 60), width=max(1, px(1)))
    button = font(px(18), 450)
    whole = button.getlength(action + " ") + button.getlength(key)
    d.text((x + (w - whole) / 2, y + h / 2), action, font=button, fill=WHITE, anchor="lm")
    d.text((x + (w - whole) / 2 + button.getlength(action + " "), y + h / 2), key, font=button, fill=SOFT, anchor="lm")
    return _finished(img)


def strip(who: str, words: str, app: str, left: float, at: float, scale: float, tones=TONES["gold"], key: str = "Esc") -> np.ndarray:
    """The strip while something is about to go. left: how much of the time is still there, from 1 to 0."""
    out = _strip(who, words, app, scale, key).copy()
    size, x, line = round(92 * scale), round(8 * scale), max(3, round(4 * scale))
    him = orb(size, at, tones, 1.05)[:out.shape[0]]
    him = him[..., :3].astype(np.uint16) + out[:him.shape[0], x:x + size, :3]
    out[:him.shape[0], x:x + size, :3] = np.minimum(him, 255)
    out[-line:, :max(0, round(out.shape[1] * min(1.0, left)))] = (*GOLD[::-1], 255)
    return (out.astype(np.uint16) * _corners(scale)[..., None] // 255).astype(np.uint8)
