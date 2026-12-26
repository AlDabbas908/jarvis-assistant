"""The icon of an app made from a little tool (gadget_apps.py): a picture of what it is for, else its first letters, on a colour of its own.
Drawn here, so that nothing in it comes from a model or from whoever sent it."""
from __future__ import annotations

import io
import re
import zlib

SIZE = 1024
GROUNDS = ((178, 62, 38), (20, 92, 108), (120, 40, 82), (38, 84, 60), (54, 62, 132), (146, 88, 16), (84, 52, 128), (24, 78, 142))
INK, WARM = (255, 246, 230), (255, 194, 92)

# The first that fits the name.
_WHAT = (("timer", r"timer|stopwatch|stop watch|clock|countdown|interval|pomodoro|metronome"), ("dice", r"dice|die|roll"), ("wheel", r"wheel|spinner|picker|chooser|random|decision|raffle|draw"), ("coin", r"coin|flip"),
         ("split", r"split\w*|share|bill|tip"), ("convert", r"convert\w*|conversion|exchange|currency|units?"), ("score", r"score\w*|counter|tally|points?"), ("cards", r"flash ?cards?|cards?|quiz|vocab\w*"),
         ("chart", r"graph\w*|chart|plot\w*|visuali\w+|tracker|simulat\w+|habit"), ("list", r"planner|check ?list|list|schedule|timetable|to-?do|packing|routine"), ("calc", r"calculator|calc|estimator|solver|grades?|marks?|budget|loan|tax"))


def kind(name: str) -> str:
    return next((k for k, rx in _WHAT if re.search(rf"\b(?:{rx})\b", name, re.I)), "letters")


def _letters(name: str) -> str:
    words = re.findall(r"[^\W_]+", name)
    return "".join(w[0] for w in words[:2]).upper() or "J"


def face(name: str, id: str, margin: float = 0.0):
    """The picture, SIZE across. margin: how much is left clear round it, as a Mac's icons have it."""
    from PIL import Image, ImageDraw, ImageFont

    im = Image.new("RGBA", (SIZE, SIZE))
    d = ImageDraw.Draw(im)
    out = SIZE * margin
    whole = SIZE - 2 * out
    at = lambda *p: tuple(out + v * whole / 100 for v in p)   # what is below is drawn in hundredths
    px = lambda v: max(1, round(v * whole / 100))
    ground = GROUNDS[zlib.crc32(id.encode()) % len(GROUNDS)]
    box = lambda a, b, c, e, r, fill=INK: d.rounded_rectangle(at(a, b, c, e), px(r), fill=fill)
    dot = lambda x, y, r, fill=INK: d.ellipse(at(x - r, y - r, x + r, y + r), fill=fill)

    def line(*points, w=6, fill=INK):
        d.line([at(*p) for p in points], fill=fill, width=px(w), joint="curve")
        for x, y in points:
            dot(x, y, w / 2, fill)
    box(0, 0, 100, 100, 22, ground)
    what = kind(name)
    if what == "timer":
        d.arc(at(22, 26, 78, 82), 0, 360, fill=INK, width=px(7))
        box(43, 13, 57, 20, 3)
        line((50, 54), (50, 38), w=7, fill=WARM)
        line((50, 54), (61, 60), w=7, fill=WARM)
    elif what == "dice":
        box(24, 24, 76, 76, 12)
        for x, y in ((37, 37), (63, 37), (50, 50), (37, 63), (63, 63)):
            dot(x, y, 5.4, ground)
    elif what == "wheel":
        for i in range(6):
            d.pieslice(at(20, 23, 80, 83), i * 60 - 90, i * 60 - 30, fill=INK if i % 2 else WARM)
        dot(50, 53, 7, ground)
        d.polygon([at(41, 12), at(59, 12), at(50, 31)], fill=INK, outline=ground, width=px(2.5))
    elif what == "coin":
        dot(50, 50, 31, WARM)
        d.arc(at(26, 26, 74, 74), 0, 360, fill=ground, width=px(3.5))
        line((50, 38), (50, 62), w=6, fill=ground)
    elif what == "split":
        d.pieslice(at(19, 21, 75, 77), 90, 360, fill=INK)
        d.pieslice(at(25, 27, 81, 83), 0, 90, fill=WARM)
    elif what == "convert":
        for y, way, c in ((38, 1, INK), (62, -1, WARM)):
            line((50 - 26 * way, y), (50 + 22 * way, y), w=7, fill=c)
            line((50 + 13 * way, y - 11), (50 + 25 * way, y), (50 + 13 * way, y + 11), w=7, fill=c)
    elif what == "score":
        for x, c in ((18, INK), (53, WARM)):
            box(x, 28, x + 29, 72, 6, c)
            d.rectangle(at(x, 48.6, x + 29, 51.4), fill=ground)
        dot(50, 43, 0.1, ground)
    elif what == "cards":
        box(36, 20, 78, 66, 7, WARM)
        box(20, 32, 66, 82, 9, ground)
        box(23, 35, 63, 79, 6)
        line((33, 50), (53, 50), w=5, fill=ground)
        line((33, 62), (46, 62), w=5, fill=ground)
    elif what == "chart":
        for x, top, c in ((22, 58, INK), (42, 42, INK), (62, 24, WARM)):
            box(x, top, x + 15, 78, 4, c)
    elif what == "list":
        for y, c in ((30, WARM), (50, WARM), (70, INK)):
            line((22, y), (27, y + 5), (36, y - 6), w=5, fill=c) if c == WARM else dot(29, y, 4)
            line((47, y), (77, y), w=6)
    elif what == "calc":
        box(25, 16, 75, 84, 9)
        box(33, 24, 67, 38, 3, ground)
        for r in range(3):
            for c in range(3):
                box(33 + c * 12.5, 45 + r * 11.6, 42 + c * 12.5, 53.4 + r * 11.6, 2, WARM if (r, c) == (2, 2) else ground)
                if (r, c) == (2, 2):
                    d.rounded_rectangle(at(58, 68.2, 67, 76.6), px(2), outline=ground, width=px(1.6))
    else:
        text = _letters(name)
        font = ImageFont.load_default(px(50 if len(text) > 1 else 62))
        d.text(at(50, 51), text, font=font, fill=INK, anchor="mm", stroke_width=px(1.6), stroke_fill=INK)
    return im


def png(name: str, id: str, size: int = 128) -> bytes:
    from PIL import Image

    out = io.BytesIO()
    face(name, id).resize((size, size), Image.LANCZOS).save(out, "PNG")
    return out.getvalue()


def save(path, name: str, id: str):
    """As Windows (.ico) or a Mac (.icns) wants it."""
    if path.suffix == ".icns":
        face(name, id, 0.1).save(path)
    else:
        face(name, id).save(path, sizes=[(n, n) for n in (16, 24, 32, 48, 64, 128, 256)])
