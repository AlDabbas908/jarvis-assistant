"""Read table geometry locally. PDFium runs in its own process, as in making/sources.py."""
from __future__ import annotations

import ctypes
import io
import json
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

from . import screenshot_reader
from .table_layout import Grid, Word, layout
from .table_values import Reading


def _straight(image):
    """Find the angle at which the ink forms the strongest horizontal bands, even without borders."""
    import numpy as np
    from PIL import Image

    small = image.convert("L")
    small.thumbnail((800, 800))
    pixels = np.asarray(small)
    y, x = np.nonzero(pixels < min(175, np.median(pixels) * .74))
    if len(x) < 100 or len(x) > pixels.size * .45:
        return image
    step = max(1, len(x) // 25000)
    x, y = x[::step], y[::step] + small.width

    def score(degrees):
        counts = np.bincount(np.rint(y - x * np.tan(np.radians(degrees))).astype(int))
        return counts @ counts

    coarse = max(range(-25, 26), key=score)
    angle = max((coarse + .1 * i for i in range(-10, 11)), key=score)
    if abs(angle) < .3 or score(angle) < 1.12 * score(0):
        return image
    return image.rotate(angle, expand=True, resample=Image.Resampling.BICUBIC, fillcolor="white")


def _square_up(image):
    """For a photographed grid, fit four long borders. Leave the photo intact without strong evidence."""
    import numpy as np
    from PIL import Image

    ink = np.asarray(image.convert("L")) < 150

    def sides(rows):
        at = np.flatnonzero(rows.any(axis=1))
        if len(at) < 80:
            return None
        lo, hi = at[0], at[-1]
        if len(at) < .85 * (hi - lo):
            return None
        # Ignore the corners, where a sloping end stops short of one side.
        middle = at[(at > lo + (hi - lo) * .15) & (at < lo + (hi - lo) * .85)]
        fits = []
        for bounds in (rows.argmax(axis=1), rows.shape[1] - 1 - rows[:, ::-1].argmax(axis=1)):
            values = bounds[middle]
            slope, intercept = np.polyfit(middle, values, 1)
            if abs(slope) > .45 or np.quantile(abs(values - middle * slope - intercept), .85) > 2:
                return None
            fits.append((slope, intercept))
        return fits

    x, y = sides(ink), sides(ink.T)
    if not x or not y or max(abs(x[0][0] - x[1][0]), abs(y[0][0] - y[1][0])) < .025:
        return image

    def cross(vertical, horizontal):
        a, b = vertical
        c, d = horizontal
        u = (a * d + b) / (1 - a * c)
        return u, c * u + d

    corners = [cross(x[i], y[j]) for i, j in ((0, 0), (1, 0), (1, 1), (0, 1))]
    if any(not (-3 <= u <= image.width + 3 and -3 <= v <= image.height + 3) for u, v in corners):
        return image
    w = round(max(corners[1][0] - corners[0][0], corners[2][0] - corners[3][0]))
    h = round(max(corners[3][1] - corners[0][1], corners[2][1] - corners[1][1]))
    if min(w, h) < 80:
        return image
    # PIL asks for the inverse mapping, from each corner of the square-on view back to the original.
    system = []
    for (i, j), (u, v) in zip(((2, 2), (w + 2, 2), (w + 2, h + 2), (2, h + 2)), corners):
        system.extend([[i, j, 1, 0, 0, 0, -i * u, -j * u], [0, 0, 0, i, j, 1, -i * v, -j * v]])
    try:
        mapping = np.linalg.solve(system, np.ravel(corners))
    except np.linalg.LinAlgError:
        return image
    return image.transform((w + 5, h + 5), Image.Transform.PERSPECTIVE, mapping, Image.Resampling.BICUBIC, fillcolor="white")


def _strokes(ink, minimum):
    import numpy as np

    for level in np.flatnonzero(ink.sum(axis=1) >= minimum):
        edges = np.flatnonzero(np.diff(ink[level], prepend=False, append=False))
        for start, end in zip(edges[::2], edges[1::2]):
            if end - start >= minimum:
                yield int(level), int(start), int(end)


def corners(words):
    """What the local text reader found. Windows doesn't say how sure it is."""
    return [Word(w.text, w.x, w.y, w.x + w.w, w.y + w.h, 1.0 if w.confidence is None else w.confidence) for w in words]


def image_tables(image):
    import numpy as np
    from PIL import ImageOps

    if image.width * image.height > 45_000_000:
        raise ValueError("Photo too large")
    image = ImageOps.exif_transpose(image).convert("RGB")
    image.thumbnail((3200, 3200))
    image = _square_up(_straight(image))
    image.thumbnail((3200, 3200))
    data = io.BytesIO()
    image.save(data, "PNG")
    words = corners(screenshot_reader.words(data.getvalue(), image.size))
    if not words:
        return []
    h = np.median([w.bottom - w.top for w in words])
    ink = np.asarray(image.convert("L")) < 165
    return layout(words, list(_strokes(ink, max(3 * h, 25))), list(_strokes(ink.T, max(1.8 * h, 18))))


def picture(data):
    from PIL import Image

    with Image.open(io.BytesIO(data)) as image:
        return image_tables(image)


def word_spans(text, box, *, loose=False):
    """Words with their first character index, so a document can also recover type sizes."""
    import pypdfium2.raw as raw

    if text.count_chars() > 100000:
        raise ValueError("Page too large")
    part = None
    for i in range(text.count_chars()):
        char = chr(raw.FPDFText_GetUnicode(text, i))
        if char.isspace() or not ord(char):
            if part:
                yield part, start
                part = None
            continue
        l, t, r, b = box(*text.get_charbox(i, loose=loose))
        if r <= l or b <= t:
            continue
        if part and max(l - part.right, part.left - r) < .38 * max(b - t, part.bottom - part.top) and part.top < b and part.bottom > t:
            part = Word(part.text + char, min(part.left, l), min(part.top, t), max(r, part.right), max(b, part.bottom))
        else:
            if part:
                yield part, start
            part, start = Word(char, l, t, r, b), i
    if part:
        yield part, start


def _words(page):
    """Group consecutive PDF characters into words, without depending on a PDF's reading order."""
    height = page.get_height()
    text = page.get_textpage()
    try:
        return [w for w, _ in word_spans(text, lambda l, b, r, t: (l, height - t, r, height - b))]
    finally:
        text.close()


def _rules(page, project=None):
    """Include both individual strokes and the sides of drawn rectangles."""
    import pypdfium2.raw as raw

    if project is None:
        height = page.get_height()
        project = lambda x, y: (x, height - y)

    horizontal, vertical = [], []

    def add(p, q):
        x, y = p
        u, v = q
        if abs(y - v) < 1 and abs(u - x) > 4:
            horizontal.append((y, min(x, u), max(x, u)))
        if abs(x - u) < 1 and abs(y - v) > 4:
            vertical.append((x, min(y, v), max(y, v)))

    for obj in page.get_objects(filter=[raw.FPDF_PAGEOBJ_PATH]):
        matrix = obj.get_matrix()
        start = previous = None
        for i in range(raw.FPDFPath_CountSegments(obj)):
            segment = raw.FPDFPath_GetPathSegment(obj, i)
            x, y = ctypes.c_float(), ctypes.c_float()
            if not raw.FPDFPathSegment_GetPoint(segment, x, y):
                continue
            point = project(*matrix.on_point(x.value, y.value))
            kind = raw.FPDFPathSegment_GetType(segment)
            if kind == raw.FPDF_SEGMENT_MOVETO:
                start = point
            elif previous and kind == raw.FPDF_SEGMENT_LINETO:
                add(previous, point)
            if start and raw.FPDFPathSegment_GetClose(segment):
                add(point, start)
            previous = point
    return horizontal, vertical


def _pdf(data):
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(data)
    try:
        if len(pdf) > 20:
            raise ValueError("Too many pages")
        for i in range(len(pdf)):
            page = pdf[i]
            try:
                words = _words(page)
                if words:
                    yield layout(words, *_rules(page))
                else:
                    scale = min(3, 3000 / max(1, *page.get_size()))
                    bitmap = page.render(scale=scale)
                    try:
                        yield image_tables(bitmap.to_pil())
                    finally:
                        bitmap.close()
            finally:
                page.close()
    finally:
        pdf.close()


def pdf_pages(data):
    done = subprocess.run([sys.executable, "-m", "jarvis.table_reader"], input=data, check=True, timeout=100,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=Path(__file__).resolve().parents[1],
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    for page in json.loads(done.stdout):
        out = []
        for grid in page:
            rows = [[Reading(**r) for r in row] for row in grid.pop("rows")]
            out.append(Grid(rows, **grid))
        yield out


if __name__ == "__main__":
    json.dump([[asdict(g) for g in page] for page in _pdf(sys.stdin.buffer.read())], sys.stdout)
