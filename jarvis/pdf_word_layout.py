"""Read one PDF page at a time in the file worker. All positions below are measured from the upright top left."""
from __future__ import annotations

import io
import math
import re
import unicodedata
from bisect import bisect_left, bisect_right
from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from itertools import chain
from statistics import median

from . import screenshot_reader, table_layout, table_reader
from .making.common import clean, right_to_left
from .table_layout import Grid, Word


@dataclass
class Block:
    content: str | Grid | bytes
    left: float
    top: float
    right: float
    bottom: float
    heading: int = 0


def _block(content, words, heading=0):
    return Block(content, min(w.left for w in words), min(w.top for w in words),
                 max(w.right for w in words), max(w.bottom for w in words), heading)


def _order(blocks, h):
    """Find a sustained gutter. A title, picture or table across it ends both columns."""
    blocks.sort(key=lambda b: (b.top, b.left))
    lines = [b for b in blocks if isinstance(b.content, str) and not b.heading]
    if len(lines) < 4:  # short columns may consist of a heading and just one line each
        lines = [b for b in blocks if isinstance(b.content, str)]
    if len(lines) < 4:
        return blocks
    rtl = right_to_left(" ".join(b.content for b in lines))
    # Look for at least two lines on each side with few spanning lines, even on uneven baselines.
    starts = sorted(b.left for b in lines)
    ends = sorted(b.right for b in lines)
    best, split = None, None
    for edge in ends:
        j = bisect_left(starts, edge + 1.25 * h)
        before, after = bisect_right(ends, edge), len(lines) - j
        if min(before, after) < 2 or j - before > len(lines) / 3:
            continue
        score = (before + after, starts[j] - edge)
        if best is None or score > best:
            best, split = score, (starts[j] + edge) / 2
    if split is None:
        return blocks
    out, left, right = [], [], []

    def flush():
        if left and right and max(left[0].top, right[0].top) < min(left[-1].bottom, right[-1].bottom):
            out.extend(right + left if rtl else left + right)
        else:
            out.extend(sorted(left + right, key=lambda b: b.top))
        left.clear()
        right.clear()

    for b in blocks:
        if b.left < split < b.right:
            flush()
            out.append(b)
        else:
            (left if b.right <= split else right).append(b)
    flush()
    return out


def _rows(words, h):
    """Keep punctuation with its line but leave distinct gaps for columns and unruled cells."""
    rows = []
    for w in sorted(words, key=lambda w: w.y):
        if not rows or w.y - rows[-1][0].y > .65 * max(h, w.bottom - w.top):
            rows.append([])
        rows[-1].append(w)
    for row in rows:
        parts = []
        for w in sorted(row, key=lambda w: w.left):
            if not parts or w.left - parts[-1][-1].right > 1.25 * h:
                parts.append([])
            parts[-1].append(w)
        yield parts


def _tables(words, rules, h):
    """Ruled grids own their words. Require extra evidence before treating parallel prose as a table."""
    taken = set()
    if len(words) > 12000 or sum(map(len, rules)) > 5000:
        return
    for grid, inside in table_layout._ruled(words, *rules, h):
        if not taken.intersection(inside):
            taken.update(inside)
            yield _block(grid, inside)
    words[:] = [w for w in words if w not in taken]
    band = []
    for row in chain(_rows(words, h), [[]]):
        if band and (len(row) < 2 or row[0][0].y - band[-1][0][0].y > 5 * h):
            inside = [w for line in band for cell in line for w in cell]
            # Two text columns alone say nothing about rows. Look for a column of values.
            numeric = sum(any(len(cell) == 1 and re.fullmatch(r"[$£€]?[+-]?\d[\d.,]*%?", cell[0].text) for cell in line) for line in band)
            if len(band) >= 2 and (numeric >= 2 or all(len(line) >= 3 for line in band)):
                grids = list(table_layout._plain(band, h))
                if len(grids) == 1:
                    taken.update(inside)
                    yield _block(grids[0], inside)
            band = []
        if len(row) >= 2:
            band.append(row)
    words[:] = [w for w in words if w not in taken]


def _lines(words, fonts, h):
    lines = [part for row in _rows(words, h) for part in row]
    sizes = [median(fonts[w][0] for w in line) for line in lines]
    if not sizes:
        return
    # A page may have just a title and a table. Include the table's type in the comparison.
    body = min(sorted(sizes)[(len(sizes) - 1) // 2], median(size for size, _ in fonts.values())) or 1
    for line, size in zip(lines, sizes):
        if right_to_left("".join(w.text for w in line)):
            line.reverse()
        text = " ".join(w.text for w in line)
        text = re.sub(r" +([.,;:!?،؛؟])", r"\1", text)
        heading = 0
        if len(text) <= 150 and any(c.isalpha() for c in text):
            if size >= body * 1.5:
                heading = 1
            elif size >= body * 1.18 or all(fonts[w][1] for w in line):
                heading = 2
        yield _block(text, line, heading)


class Page:
    def __init__(self, page):
        from pypdfium2 import raw

        self.page = page
        self.l, self.b, self.r, self.t = page.get_bbox()
        self.turn = page.get_rotation() // 90
        self.fonts = {}
        self.image = None
        with closing(page.get_textpage()) as text:
            # A /Rotate flag can turn upright type sideways or undo an earlier rotation of the ink.
            n = text.count_chars()
            angles = Counter(round(raw.FPDFText_GetCharAngle(text, i) * 2 / math.pi) % 4
                             for i in range(0, n, max(1, n // 80)) if raw.FPDFText_GetUnicode(text, i) > 32)
            if angles:
                self.turn = -angles.most_common(1)[0][0] % 4
            self.width, self.height = (self.t - self.b, self.r - self.l) if self.turn % 2 else (self.r - self.l, self.t - self.b)
            for w, i in table_reader.word_spans(text, self.box, loose=True):
                if not (0 <= w.x < self.width and 0 <= w.y < self.height):
                    continue
                value = clean(w.text.replace("\x02", "-")).strip()
                if value:
                    # Expand Arabic presentation forms without changing superscripts or mathematical symbols.
                    value = re.sub("[\ufb50-\ufdff\ufe70-\ufeff]", lambda m: unicodedata.normalize("NFKC", m[0]), value)
                    self.fonts[w._replace(text=value)] = raw.FPDFText_GetFontSize(text, i), raw.FPDFText_GetFontWeight(text, i) >= 600
        self.scan = not self.fonts

    def point(self, x, y):
        return ((x - self.l, self.t - y), (y - self.b, x - self.l),
                (self.r - x, y - self.b), (self.t - y, self.r - x))[self.turn]

    def box(self, l, b, r, t):
        x, y = self.point(l, b)
        u, v = self.point(r, t)
        return min(x, u), min(y, v), max(x, u), max(y, v)

    def render(self):
        if self.image is None:
            scale = min(3, 2400 / max(1, self.width, self.height))
            rotation = (90 * self.turn - self.page.get_rotation()) % 360
            with closing(self.page.render(scale=scale, rotation=rotation)) as bitmap:
                self.image = bitmap.to_pil().convert("RGB")
        return self.image

    def read_scan(self):
        """Use the same on-device OCR as PDF highlighting. No image or reading goes back to the planner."""
        image = self.render()
        try:
            readings = screenshot_reader.positions(_png(image))
        except Exception:
            return
        for text, (l, b, r, t) in readings:
            if value := clean(text).strip():
                w = Word(value, l * self.width, (1 - t) * self.height, r * self.width, (1 - b) * self.height)
                self.fonts[w] = w.bottom - w.top, False

    def image_boxes(self):
        from pypdfium2 import raw

        for obj in self.page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE]):
            # PDFium 4 called get_bounds() get_pos().
            l, t, r, b = self.box(*(obj.get_bounds() if hasattr(obj, "get_bounds") else obj.get_pos()))
            l, t, r, b = max(l, 0), max(t, 0), min(r, self.width), min(b, self.height)
            if min(r - l, b - t) >= 2:
                yield l, t, r, b

    def pictures(self, boxes):
        for l, t, r, b in boxes:
            page = self.render()
            sx, sy = page.width / self.width, page.height / self.height
            picture = page.crop((l * sx, t * sy, r * sx, b * sy))
            yield Block(_png(picture), l, t, r, b)

    def blocks(self, number, report):
        try:
            boxes = list(self.image_boxes())
        except Exception:
            report["missing"].append(number)
            boxes = []
        # A page number or watermark alone isn't a text layer. Keep it if the reader misses it.
        large = [box for box in boxes if (box[2] - box[0]) * (box[3] - box[1]) > .75 * self.width * self.height]
        if large and len(self.fonts) <= 3:
            self.scan = True
        if self.scan:
            native, self.fonts = self.fonts, {}
            self.read_scan()
            if self.fonts:
                report["ocr"].append(number)
                for w, style in native.items():
                    if not any(other.left <= w.x <= other.right and other.top <= w.y <= other.bottom for other in self.fonts):
                        self.fonts[w] = style
            elif native:
                self.fonts = native
                report["unread"].append(number)
            else:
                image = self.render()
                if image.convert("L").getextrema()[0] >= 250:
                    report["empty"].append(number)
                    return []
                report["pictures_only"].append(number)
                return [Block(_png(image), 0, 0, self.width, self.height)]
        words = list(self.fonts)
        h = max(1, median(w.bottom - w.top for w in words))
        if self.scan:
            import numpy as np

            # The reader has already run. Reuse its words for tables in the scan too.
            sx, sy = self.width / self.image.width, self.height / self.image.height
            ink = np.asarray(self.image.convert("L")) < 165
            rules = ([(v * sy, a * sx, b * sx) for v, a, b in table_reader._strokes(ink, 3 * h / sx)],
                     [(v * sx, a * sy, b * sy) for v, a, b in table_reader._strokes(ink.T, 1.8 * h / sy)])
        else:
            rules = table_reader._rules(self.page, self.point)
        blocks = list(_tables(words, rules, h))
        blocks.extend(_lines(words, self.fonts, h))
        try:
            # A page-sized image behind the text layer is usually the original scan.
            blocks.extend(self.pictures([b for b in boxes if b not in large or number in report["unread"]]))
        except Exception:
            report["missing"].append(number)
        return _order(blocks, h)


def _png(image):
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()
