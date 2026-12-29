"""The work behind paper_scan.py: a phone photo of a sheet of paper becomes a page as a scanner would give it, and pages become a PDF.

For each photo: find the sheet's four sides, pull it straight, take the shadows and the colour of the lamp out, and make the writing dark.
Nothing here guesses at what is written: every mark on the page is from the photo. Where no sheet can be made out, the whole photo is kept.

The pictures are worked on by a program of its own, so that he goes on hearing and speaking meanwhile, and a bad photo can't stop him:
    python -m jarvis.paper_work   with {"pages": [{"jpeg": base64, "turn": 0, "whole": false, "grey": null}]} on its input
It writes nothing on the disk. The PDF is put together by pdf(), with the text a reader found laid over each page, unseen, to be searched.
"""
from __future__ import annotations

import base64
import io
import json
import math
import re
import subprocess
import sys
import zlib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SMALL, MIDDLE = 400, 1000   # pixels along the long side, to find the sheet and then to place its sides exactly
LONGEST = 2600              # of a finished page
LEAST = 0.04                # of the photo a sheet must fill
SURE = 0.52                 # how good four sides must be to cut along them
SHEETS = ((595.28, 841.89), (612.0, 792.0))  # A4 and US Letter, in points
SAME_SHAPE = 0.05           # how far a sheet may be off one of those and still be it: a photo is never exact
LOST = 0.9, 3.0             # what cutting away all the writing would take off that: where all four sides are plain to see, and where one is
                            # the edge of the photo or faint, so that a fold or a shadow isn't taken for the end of the page
COLOURED = 0.004            # the part of a page that has colour before it is kept in colour
QUALITY = 80
BLURRED = 20                # below this, the strongest edges on the page are too soft to be print in focus
WAIT = 15.0, 8.0            # seconds: to start, and for each page


# ---------- finding the sheet ----------
def _rgb(im):
    import numpy as np

    return np.asarray(im.convert("RGB"), dtype=np.float32)


def _slopes(im):
    """(size, across, down) of the change at each pixel, from whichever colour changes most there."""
    import numpy as np

    a = np.pad(_rgb(im), ((1, 1), (1, 1), (0, 0)), mode="edge")
    gx, gy = (a[1:-1, 2:] - a[1:-1, :-2]) / 2, (a[2:, 1:-1] - a[:-2, 1:-1]) / 2
    size = np.hypot(gx, gy)
    most = size.argmax(axis=2)[..., None]
    pick = lambda x: np.take_along_axis(x, most, axis=2)[..., 0]
    return pick(size), pick(gx), pick(gy)


def _extreme(a, size: int, keep):
    """The lightest (np.maximum) or darkest (np.minimum) of what lies round each pixel, in a square `size` wide. Pillow's own filter takes seconds."""
    import numpy as np

    half = size // 2
    for axis in (0, 1):
        a = np.pad(a, [(half, half) if n == axis else (0, 0) for n in range(3)], mode="edge")
        wide = 1
        while wide < size:
            step = min(wide, size - wide)
            here = [slice(None)] * 3
            there = [slice(None)] * 3
            here[axis], there[axis] = slice(None, -step), slice(step, None)
            a, wide = keep(a[tuple(here)], a[tuple(there)]), wide + step
    return a


def _without_writing(im, size: int):
    """The writing closed up, so that only the sheet and what lies round it is left."""
    import numpy as np
    from PIL import Image, ImageFilter

    closed = _extreme(_extreme(np.asarray(im.convert("RGB")), size, np.maximum), size, np.minimum)
    return Image.fromarray(np.ascontiguousarray(closed)).filter(ImageFilter.GaussianBlur(1))


def _lines(size, gx, gy, most: int = 16):
    """The longest straight edges, as (angle of the normal, distance from the corner), strongest first."""
    import numpy as np

    h, w = size.shape
    floor = max(2.0, float(np.percentile(size, 85)))
    ys, xs = np.nonzero(size > floor)
    if len(ys) < 50:
        return []
    weight = np.minimum(size[ys, xs], 12.0)     # a faint side of white paper on a white desk counts too
    angle = np.arctan2(gy[ys, xs], gx[ys, xs]) % math.pi
    steps, reach = 120, int(math.hypot(h, w)) + 2
    votes = np.zeros((steps, 2 * reach))
    first = np.round(angle / math.pi * steps).astype(int)
    for off in range(-3, 4):    # the slope at one pixel says only roughly which way the side runs
        t = (first + off) % steps
        rad = t * math.pi / steps
        r = np.round(xs * np.cos(rad) + ys * np.sin(rad)).astype(int) + reach
        votes += np.bincount(t * 2 * reach + r, weight, steps * 2 * reach).reshape(steps, 2 * reach)
    votes = votes + np.roll(votes, 1, 1) + np.roll(votes, -1, 1)
    found, least = [], votes.max() * 0.08
    for _ in range(most):
        t, r = np.unravel_index(int(votes.argmax()), votes.shape)
        if votes[t, r] < least:
            break
        found.append((t * math.pi / steps, float(r - reach)))
        for off in range(-4, 5):    # what is left of the same side
            n, about = t + off, r
            if not 0 <= n < steps:
                n, about = n % steps, 2 * reach - r
            votes[n, max(0, about - 7):max(0, about + 8)] = 0
    return found


def _score(quads, size, gx, gy, light):
    """How much like a sheet each is, 0 to 1: a straight edge all along each of its sides, light within, and as large as can be."""
    import numpy as np

    h, w = size.shape
    along = np.linspace(0.04, 0.96, 36)
    a, b = quads, np.roll(quads, -1, axis=1)
    d = b - a
    length = np.maximum(np.hypot(d[..., 0], d[..., 1]), 1e-6)
    normal = np.stack([-d[..., 1], d[..., 0]], -1) / length[..., None]      # inwards, as the corners go round clockwise
    at = a[:, :, None] + d[:, :, None] * along[None, None, :, None]         # quad, side, point, xy

    def look(field, shift):
        p = at + normal[:, :, None] * shift
        x, y = np.round(p[..., 0]).astype(int), np.round(p[..., 1]).astype(int)
        inside = (x >= 0) & (y >= 0) & (x < w) & (y < h)
        return field[np.clip(y, 0, h - 1), np.clip(x, 0, w - 1)], inside
    best = np.zeros(at.shape[:3])
    for shift in (-2, -1, 0, 1, 2):
        s, _ = look(size, shift)
        x, _ = look(gx, shift)
        y, _ = look(gy, shift)
        across = np.abs(x * normal[:, :, None, 0] + y * normal[:, :, None, 1])
        best = np.maximum(best, np.where(across > 0.8 * s, across, 0))
    edge = np.clip((best - 1.2) / 3.5, 0, 1)
    lit, _ = look(light, 5)
    dark, there = look(light, -5)
    lighter = np.where(there, np.clip((lit - dark) / 12, -1, 1), 0)
    lighter = lighter.mean((1, 2))
    support = np.where(there.mean(axis=2) > 0.5, edge.mean(axis=2), 0.45)   # a side the photo cuts off can't be seen
    x, y = quads[..., 0], quads[..., 1]
    area = 0.5 * np.abs((x * np.roll(y, -1, 1) - y * np.roll(x, -1, 1)).sum(1)) / (w * h)
    return (0.65 * support.mean(1) + 0.35 * support.min(1)) * (0.7 + 0.3 * np.sqrt(np.minimum(area, 1))) + np.where(lighter > 0, 0.12, 0.4) * lighter, area, support.min(1)


def _corners(lines, w: int, h: int):
    """Every four-sided shape these lines make that a sheet of paper could be, its corners clockwise from the top left."""
    import numpy as np

    n = len(lines)
    if n < 4:
        return np.zeros((0, 4, 2))
    t, r = (np.array(x) for x in zip(*lines))
    apart = lambda a, b: np.abs((a - b + math.pi / 2) % math.pi - math.pi / 2)
    i, j = np.triu_indices(n, 1)
    keep = apart(t[i], t[j]) < math.radians(32)
    i, j = i[keep], j[keep]
    p, q = np.triu_indices(len(i), 1)

    def meet(a, b):
        det = np.cos(t[a]) * np.sin(t[b]) - np.sin(t[a]) * np.cos(t[b])
        ok = np.abs(det) > math.sin(math.radians(35))
        det = np.where(ok, det, 1)
        return np.stack([(r[a] * np.sin(t[b]) - r[b] * np.sin(t[a])) / det, (r[b] * np.cos(t[a]) - r[a] * np.cos(t[b])) / det], -1), ok
    got = [meet(i[p], i[q]), meet(i[p], j[q]), meet(j[p], j[q]), meet(j[p], i[q])]
    quads, ok = np.stack([g[0] for g in got], 1), np.all([g[1] for g in got], axis=0)
    room = 0.06 * max(w, h)
    ok &= np.all((quads[..., 0] > -room) & (quads[..., 0] < w - 1 + room) & (quads[..., 1] > -room) & (quads[..., 1] < h - 1 + room), axis=1)
    return _clockwise(quads[ok])


def _clockwise(quads):
    """Those that are plain four-sided shapes with no corner too sharp or too flat, each from its top left corner round to the right."""
    import numpy as np

    if not len(quads):
        return quads
    d = np.roll(quads, -1, 1) - quads
    turn = d[..., 0] * np.roll(d[..., 1], -1, 1) - d[..., 1] * np.roll(d[..., 0], -1, 1)
    quads = np.where((turn.sum(1) < 0)[:, None, None], quads[:, ::-1], quads)
    d = np.roll(quads, -1, 1) - quads
    size = np.hypot(d[..., 0], d[..., 1])
    after = np.roll(d, -1, 1)
    sine = (d[..., 0] * after[..., 1] - d[..., 1] * after[..., 0]) / np.maximum(size * np.roll(size, -1, 1), 1e-6)
    short = np.minimum(size[:, 0] + size[:, 2], size[:, 1] + size[:, 3]) / np.maximum(size[:, 0] + size[:, 2], size[:, 1] + size[:, 3])
    quads = quads[(sine > 0.6).all(1) & (short > 0.12)]
    start = (quads.sum(2)).argmin(1)
    return np.stack([np.roll(q, -s, 0) for q, s in zip(quads, start)]) if len(quads) else quads


def _writing(im, closed):
    """Where the marks are that closing it up took away: writing, most of it. Up to 600 places, as x and y."""
    import numpy as np

    marks = np.asarray(closed.convert("L"), dtype=np.int16) - np.asarray(im.convert("L"), dtype=np.int16)
    y, x = np.nonzero(marks > max(14, float(np.percentile(marks, 97)) * 0.4))
    some = slice(None, None, max(1, len(x) // 600))
    return np.stack([x[some], y[some]], -1).astype(float)


def _left_out(quads, score, places):
    """How much of the writing would be cut away, 0 to 1, by each. Losing some of a letter is far worse than keeping some of the table."""
    import numpy as np

    out = np.zeros(len(quads))
    if len(places) < 40:
        return out
    for n in np.argsort(-score)[:400]:
        if score[n] < SURE:
            break
        a, d = quads[n], np.roll(quads[n], -1, 0) - quads[n]
        beside = d[None, :, 0] * (places[:, None, 1] - a[None, :, 1]) - d[None, :, 1] * (places[:, None, 0] - a[None, :, 0])
        out[n] = 1 - (beside >= 0).all(1).mean()
    return out


def find(im) -> list[tuple[float, float]] | None:
    """The sheet's corners on the photo, clockwise from the top left, or None if there is no telling."""
    import numpy as np

    k = SMALL / max(im.size)
    small = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), reducing_gap=2.0)
    w, h = small.size
    best, most = None, 0.0
    edges = [(0.0, 0.0), (0.0, w - 1.0), (math.pi / 2, 0.0), (math.pi / 2, h - 1.0)]    # the photo's own, for a sheet that runs out of it
    for closed in (9, 17):      # small print, then large headings and pictures
        flat = _without_writing(small, closed)
        fields = _slopes(flat)
        quads = _corners(_lines(*fields) + edges, w, h)
        if not len(quads):
            continue
        score, area, weakest = _score(quads, *fields, np.asarray(flat.convert("L"), dtype=np.float32))
        score[area < LEAST] = 0
        if score.max() < SURE:
            continue
        score = np.where(score >= SURE, score - np.where(weakest > 0.7, *LOST) * _left_out(quads, score, _writing(small, flat)), 0)
        n = int(score.argmax())
        if score[n] > (most + 0.03 if best is not None else SURE - 0.2):
            best, most = quads[n], float(score[n])
    if best is None:
        return None
    if np.all(np.abs(best - np.array([(0, 0), (w - 1, 0), (w - 1, h - 1), (0, h - 1)])) < 3):
        return None     # the photo itself
    return _exact(im, best / k)


def _exact(im, quad):
    """The same corners, with each side laid along the edge itself in a sharper picture."""
    import numpy as np

    k = min(1.0, MIDDLE / max(im.size))
    middle = _without_writing(im.resize((round(im.width * k), round(im.height * k)), reducing_gap=2.0) if k < 1 else im, 9)
    size, gx, gy = _slopes(middle)
    h, w = size.shape
    q, sides, shifts = quad * k, [], np.arange(-7, 8)
    for n in range(4):
        a, b = q[n], q[(n + 1) % 4]
        d = (b - a) / max(np.hypot(*(b - a)), 1e-6)
        normal = np.array([-d[1], d[0]])
        at = a + (b - a) * np.linspace(0.05, 0.95, 80)[:, None]
        p = at[:, None] + normal * shifts[None, :, None]
        x, y = np.round(p[..., 0]).astype(int), np.round(p[..., 1]).astype(int)
        inside = (x >= 0) & (y >= 0) & (x < w) & (y < h)
        x, y = np.clip(x, 0, w - 1), np.clip(y, 0, h - 1)
        force = np.where(inside, np.abs(gx[y, x] * normal[0] + gy[y, x] * normal[1]), 0)
        off, strong = shifts[force.argmax(1)].astype(float), force.max(1) > 1.5
        line = (a, d)
        if strong.sum() >= 25:
            s, o = np.linspace(0.05, 0.95, 80)[strong], off[strong]
            for _ in range(4):      # without the points that lie beside it: a finger, a pen, a fold
                fit = np.polyfit(s, o, 1)
                close = np.abs(np.polyval(fit, s) - o) <= max(1.0, 1.5 * float(np.median(np.abs(np.polyval(fit, s) - o))))
                if close.all() or close.sum() < 20:
                    break
                s, o = s[close], o[close]
            start, end = a + normal * np.polyval(fit, 0.0), b + normal * np.polyval(fit, 1.0)
            line = (start, (end - start) / max(np.hypot(*(end - start)), 1e-6))
        sides.append(line)
    corners = []
    for n in range(4):
        (p1, d1), (p2, d2) = sides[n - 1], sides[n]
        det = d1[0] * d2[1] - d1[1] * d2[0]
        if abs(det) < 0.3:
            return [tuple(map(float, c)) for c in quad]
        t = ((p2[0] - p1[0]) * d2[1] - (p2[1] - p1[1]) * d2[0]) / det
        corners.append((p1 + d1 * t) / k)
    if max(np.hypot(*(c - o)) for c, o in zip(corners, quad)) > 0.04 * max(im.size):
        corners = quad
    return [tuple(map(float, c)) for c in corners]


# ---------- pulling it straight ----------
def shape(quad, size: tuple[int, int]) -> float:
    """How wide the sheet is for its height, seen square on. From how its sides run together, the camera being behind the photo's middle."""
    import numpy as np

    p = np.array(quad, dtype=float)
    side = lambda a, b: float(np.hypot(*(p[a] - p[b])))
    plain = (side(0, 1) + side(2, 3)) / max(side(1, 2) + side(3, 0), 1e-6)
    m = [np.array([x - size[0] / 2, y - size[1] / 2, 1.0]) for x, y in (p[0], p[1], p[3], p[2])]    # top left, top right, bottom left, bottom right
    try:
        k2 = np.dot(np.cross(m[0], m[3]), m[2]) / np.dot(np.cross(m[1], m[3]), m[2])
        k3 = np.dot(np.cross(m[0], m[3]), m[1]) / np.dot(np.cross(m[2], m[3]), m[1])
        n2, n3 = k2 * m[1] - m[0], k3 * m[2] - m[0]
        if abs(n2[2]) < 0.04 or abs(n3[2]) < 0.04:     # its sides run alongside each other, so there is nothing to go by
            return plain
        f2 = -(n2[0] * n3[0] + n2[1] * n3[1]) / (n2[2] * n3[2])
        long = max(size)
        if not (0.5 * long) ** 2 < f2 < (3 * long) ** 2:    # no phone sees like that
            f2 = (0.8 * long) ** 2
        width, height = (math.sqrt((n[0] ** 2 + n[1] ** 2) / f2 + n[2] ** 2) for n in (n2, n3))
        true = width / height
    except (ZeroDivisionError, ValueError, FloatingPointError):
        return plain
    return true if math.isfinite(true) and 0.75 < true / plain < 1.33 else plain


def paper(ratio: float) -> tuple[float, float]:
    """The page in points: a standard sheet if it is about that, else one with its own shape, as long as A4 is."""
    flat = ratio > 1
    r = 1 / ratio if flat else ratio
    w, h = min(SHEETS, key=lambda s: abs(s[0] / s[1] / r - 1))
    if abs(w / h / r - 1) > SAME_SHAPE:
        h = SHEETS[0][1]
        w = max(72.0, h * r)
    return (h, w) if flat else (w, h)


def straighten(im, quad, ratio: float):
    """What is within those corners, as if it lay flat and square."""
    from PIL import Image
    import numpy as np

    p = np.array(quad, dtype=float)
    side = lambda a, b: float(np.hypot(*(p[a] - p[b])))
    wide, high = max(side(0, 1), side(2, 3)), max(side(1, 2), side(3, 0))
    w, h = (wide, wide / ratio) if wide / ratio >= high else (high * ratio, high)
    k = min(1.0, LONGEST / max(w, h))
    w, h = max(16, round(w * k)), max(16, round(h * k))
    edge = 0.004 * max(w, h)    # a hair inside, so that none of the table comes along
    to = [(-edge, -edge), (w + edge, -edge), (w + edge, h + edge), (-edge, h + edge)]
    rows, right = [], []
    for (x, y), (u, v) in zip(to, p):
        rows += [[x, y, 1, 0, 0, 0, -u * x, -u * y], [0, 0, 0, x, y, 1, -v * x, -v * y]]
        right += [u, v]
    return im.convert("RGB").transform((w, h), Image.Transform.PERSPECTIVE, np.linalg.solve(np.array(rows), np.array(right)).tolist(), Image.Resampling.BICUBIC)


# ---------- even light ----------
def _paper_light(im):
    """How bright bare paper is at each place, for each colour, as a small picture of floats."""
    import numpy as np
    from PIL import Image, ImageFilter

    k = 160 / max(im.size)
    small = im.resize((max(8, round(im.width * k)), max(8, round(im.height * k))), Image.Resampling.BOX, reducing_gap=2.0)
    light = Image.fromarray(np.ascontiguousarray(_extreme(_extreme(np.asarray(small.convert("RGB")), 9, np.maximum), 9, np.minimum)))   # the second puts the edge of a shadow back where it is
    near = _rgb(light.filter(ImageFilter.MedianFilter(5)).filter(ImageFilter.GaussianBlur(3)))
    h, w = near.shape[:2]
    y, x = np.mgrid[-1:1:h * 1j, -1:1:w * 1j]
    terms = np.stack([np.ones_like(x), x, y, x * y, x * x, y * y], -1).reshape(-1, 6)
    light = near.mean(2).ravel()
    use = light >= np.percentile(light, 30)
    whole = np.empty_like(near)
    for _ in range(4):      # the sheet as a whole, without the pictures and dark boxes on it
        fit = np.linalg.lstsq(terms[use], light[use], rcond=None)[0]
        off = light - terms @ fit
        use = off > -max(6.0, 1.2 * float(np.std(off[use])))
    colours = near.reshape(-1, 3)
    for c in range(3):
        whole[..., c] = (terms @ np.linalg.lstsq(terms[use], colours[use, c], rcond=None)[0]).reshape(h, w)
    whole = np.clip(whole, 40, 255)
    # Where it is much darker than the sheet as a whole, or has a colour of its own, that is something printed, and not a shadow.
    part = near / whole
    tinted = part.max(2) - part.min(2)
    printed = np.clip((0.42 - part.mean(2)) / 0.1, 0, 1)
    printed = np.maximum(printed, np.clip((tinted - 0.16) / 0.08, 0, 1))[..., None]
    return near * (1 - printed) + whole * printed


def brighten(im, grey: bool | None = None):
    """The page on white paper, with dark writing. grey: with no colour, in colour, or None to go by what is on it."""
    import numpy as np
    from PIL import Image, ImageFilter

    light = _paper_light(im)
    bg = np.stack([np.asarray(Image.fromarray(light[..., c]).resize(im.size, Image.Resampling.BILINEAR)) for c in range(3)], -1)
    page = _rgb(im) / np.maximum(bg, 1)
    some = page[::4, ::4]
    black = min(0.45, float(np.percentile(some.min(2), 0.4)))
    page = np.clip((page - black) / (0.95 - black), 0, 1)
    page = page ** 1.25      # the writing a little darker, and the white stays white
    out = Image.fromarray((page * 255 + 0.5).astype(np.uint8))
    if grey is None:
        seen = np.asarray(out.resize((max(1, out.width // 3), max(1, out.height // 3)), Image.Resampling.BOX), dtype=np.int16)
        grey = bool(((seen.max(2) - seen.min(2)) > 55).mean() < COLOURED)
    return (out.convert("L") if grey else out).filter(ImageFilter.UnsharpMask(1.4, 60, 2))


def lines(im) -> str:
    """Which way the lines of writing run: "across" the page, "up" it, or "" if there is no telling."""
    import numpy as np

    k = 700 / max(im.size)
    a = 255 - np.asarray(im.convert("L").resize((max(8, round(im.width * k)), max(8, round(im.height * k))), reducing_gap=2.0), dtype=np.float32)
    a = np.where(a > 60, 1.0, 0.0)[12:-12, 12:-12]
    if a.size == 0 or a.mean() < 0.004:
        return ""
    jump = lambda sums, n: float(np.square(np.diff(sums / n)).sum())
    down, across = jump(a.sum(1), a.shape[1]) / a.shape[0], jump(a.sum(0), a.shape[0]) / a.shape[1]
    return "up" if across > 2.0 * down else "across" if down > 2.0 * across else ""


def blurred(im) -> bool:
    """Whether the writing is too soft to be in focus. Measured on the straightened page, before anything is sharpened."""
    import numpy as np

    k = min(1.0, 1600 / max(im.size))
    size = _slopes(im.resize((round(im.width * k), round(im.height * k)), reducing_gap=2.0) if k < 1 else im)[0]
    light = float(np.percentile(np.asarray(im.convert("L").resize((64, 64))), 80))
    return float(np.percentile(size, 99.5)) / max(light, 30) * 255 < BLURRED


def page(jpeg: bytes, turn: int = 0, whole: bool = False, grey: bool | None = None) -> dict:
    """One finished page. turn: how far it is to be turned to the right, once it is straight."""
    from PIL import Image, ImageOps

    im = ImageOps.exif_transpose(Image.open(io.BytesIO(jpeg))).convert("RGB")
    quad = None if whole else find(im)
    if quad:
        ratio = shape(quad, im.size)
        points = paper(ratio)
        im = straighten(im, quad, points[0] / points[1])
    else:
        points = paper(im.width / im.height)
        im.thumbnail((LONGEST, LONGEST))
    soft = blurred(im)
    out = brighten(im, grey)
    if turn % 360:
        out = out.transpose({90: Image.Transpose.ROTATE_270, 180: Image.Transpose.ROTATE_180, 270: Image.Transpose.ROTATE_90}[turn % 360])
        points = points[::-1] if turn % 180 else points
    file = io.BytesIO()
    out.save(file, "JPEG", quality=QUALITY, optimize=True)
    return {"jpeg": file.getvalue(), "width": out.width, "height": out.height, "points": list(points), "found": bool(quad), "grey": out.mode == "L",
            "lines": lines(out), "blurred": soft}


# ---------- the PDF ----------
@dataclass
class Word:
    """Some text and where it stands on the page, as parts of its width and height from the top left corner."""
    text: str
    left: float
    top: float
    width: float
    height: float


def _string(text: str) -> str:
    return "<FEFF" + text.encode("utf-16-be", "replace").hex().upper() + ">"


_LEFTWARDS = re.compile(r"[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufefc]")
_RIGHTWARDS = re.compile(r"[A-Za-z0-9\u00c0-\u024f\u0660-\u0669](?:[^\u0590-\u065f\u066a-\u08ff\ufb1d-\ufefc]*[A-Za-z0-9\u00c0-\u024f\u0660-\u0669])?")


def _as_seen(text: str) -> str:
    """Arabic and Hebrew letters in the order they stand on the page from the left, which is what readers of PDFs expect."""
    return _RIGHTWARDS.sub(lambda m: m[0][::-1], text[::-1]) if _LEFTWARDS.search(text) else text


def _unseen(words: list[Word], w: float, h: float) -> bytes:
    """The words where they stand, in no colour at all, so that the page can be searched and copied from."""
    out = ["BT 3 Tr"]
    for t in words:
        code = _as_seen(t.text).encode("utf-16-be", "replace")
        size = max(1.0, t.height * h * 0.8)
        wide = len(code) / 2 * 0.5 * size
        if not code or t.width <= 0:
            continue
        out.append(f"/F1 {size:.2f} Tf {min(1000.0, max(1.0, 100 * t.width * w / wide)):.1f} Tz 1 0 0 1 {t.left * w:.2f} {h - (t.top + 0.8 * t.height) * h:.2f} Tm <{code.hex()}> Tj")
    return "\n".join([*out, "ET"]).encode("ascii")


def _letters() -> bytes:
    """Says that the numbers in the text are Unicode ones."""
    rows = [f"<{n:02X}00> <{n:02X}FF> <{n:02X}00>" for n in range(256) if not 0xD8 <= n <= 0xDF]
    groups = [rows[n:n + 100] for n in range(0, len(rows), 100)]
    return ("/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def "
            "/CMapName /Adobe-Identity-UCS def /CMapType 2 def\n1 begincodespacerange <0000> <FFFF> endcodespacerange\n"
            + "\n".join(f"{len(g)} beginbfrange\n" + "\n".join(g) + "\nendbfrange" for g in groups)
            + "\nendcmap CMapName currentdict /CMap defineresource pop end end").encode("ascii")


def pdf(pages: list[dict], title: str = "") -> bytes:
    """pages: what page() gives, with "words" (a list of Word) if a reader found any."""
    things: list[bytes] = []

    def add(body: str, stream: bytes | None = None, packed: bool = False) -> int:
        if stream is None:
            things.append(body.encode("ascii"))
        else:
            if packed:
                stream, body = zlib.compress(stream, 9), body + " /Filter /FlateDecode"
            things.append(f"<< {body} /Length {len(stream)} >>\nstream\n".encode("ascii") + stream + b"\nendstream")
        return len(things)
    add("<< /Type /Catalog /Pages 2 0 R >>")
    add("")
    add(f"<< /Title {_string(title)} /Producer (Jarvis) >>")
    font = 0
    if any(p.get("words") for p in pages):
        letters = add("", _letters(), True)
        about = add("<< /Type /FontDescriptor /FontName /Unseen /Flags 4 /FontBBox [0 -200 500 800] /ItalicAngle 0 /Ascent 800 /Descent -200 /CapHeight 800 /StemV 80 >>")
        under = add(f"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /Unseen /CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> /FontDescriptor {about} 0 R /DW 500 /CIDToGIDMap /Identity >>")
        font = add(f"<< /Type /Font /Subtype /Type0 /BaseFont /Unseen /Encoding /Identity-H /DescendantFonts [{under} 0 R] /ToUnicode {letters} 0 R >>")
    kids = []
    for p in pages:
        w, h = p["points"]
        picture = add(f"/Type /XObject /Subtype /Image /Width {p['width']} /Height {p['height']} /ColorSpace /{'DeviceGray' if p['grey'] else 'DeviceRGB'} /BitsPerComponent 8 /Filter /DCTDecode", p["jpeg"])
        words = p.get("words") or []
        draw = add("", f"q {w:.2f} 0 0 {h:.2f} 0 0 cm /P Do Q\n".encode("ascii") + (_unseen(words, w, h) if words else b""), True)
        kids.append(add(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {w:.2f} {h:.2f}] /Contents {draw} 0 R /Resources << /XObject << /P {picture} 0 R >>{f' /Font << /F1 {font} 0 R >>' if words else ''} >> >>"))
    things[1] = f"<< /Type /Pages /Count {len(kids)} /Kids [{' '.join(f'{k} 0 R' for k in kids)}] >>".encode("ascii")
    out, at = io.BytesIO(), []
    out.write(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
    for n, body in enumerate(things, 1):
        at.append(out.tell())
        out.write(f"{n} 0 obj\n".encode("ascii") + body + b"\nendobj\n")
    table = out.tell()
    out.write(f"xref\n0 {len(things) + 1}\n0000000000 65535 f \n".encode("ascii") + b"".join(f"{a:010} 00000 n \n".encode("ascii") for a in at))
    out.write(f"trailer\n<< /Size {len(things) + 1} /Root 1 0 R /Info 3 0 R >>\nstartxref\n{table}\n%%EOF\n".encode("ascii"))
    return out.getvalue()


# ---------- as a program of its own ----------
def run(pages: list[dict]) -> list[dict | None]:
    """page() for each of them ({"jpeg", "turn", "whole", "grey"}), in that program. None where a photo couldn't be worked on."""
    asked = json.dumps({"pages": [{**p, "jpeg": base64.b64encode(p["jpeg"]).decode("ascii")} for p in pages]}).encode("ascii")
    flags = NO_WINDOW | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
    done = subprocess.run([sys.executable, "-m", "jarvis.paper_work"], input=asked, capture_output=True, timeout=WAIT[0] + WAIT[1] * len(pages),
                          creationflags=flags, cwd=Path(__file__).resolve().parent.parent)
    if done.returncode:
        raise OSError(done.stderr.decode("utf-8", "replace")[-400:] or "it stopped")
    got = json.loads(done.stdout.decode("ascii").splitlines()[-1])
    return [p and {**p, "jpeg": base64.b64decode(p["jpeg"])} for p in got]


def main():
    asked = json.loads(sys.stdin.buffer.read())["pages"]

    def one(p: dict) -> dict | None:
        try:
            got = page(base64.b64decode(p["jpeg"]), int(p.get("turn") or 0), bool(p.get("whole")), p.get("grey"))
        except Exception as e:     # one bad photo doesn't lose the others
            print(f"{e.__class__.__name__}: {e}", file=sys.stderr)
            return None
        return {**got, "jpeg": base64.b64encode(got["jpeg"]).decode("ascii")}
    with ThreadPoolExecutor(2) as two:
        got = list(two.map(one, asked))
    sys.stdout.write("\n" + json.dumps(got))


if __name__ == "__main__":
    main()
