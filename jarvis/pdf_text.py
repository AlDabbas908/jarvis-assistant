"""A search string with a way back to the ink. PDFium gives unrotated PDF coordinates, as annotations require."""
from __future__ import annotations

import io
import re
import unicodedata
from dataclasses import dataclass

Box = tuple[float, float, float, float]
BREAK = re.compile(r"(?<=\w)[-\u2010\u00ad]\s*\n\s*(?=\w)")
FORMS = r"(?:s|es|ed|ing|al|ary|ist|ists|ism|ic|er|ers|ly|y|ies)?"


def fold(text):
    return "".join(c for c in unicodedata.normalize("NFKC", text).casefold()
                   if c not in "\u0640\u00ad" and unicodedata.category(c) != "Cf" and not "\u064b" <= c <= "\u065f")


def bounds(boxes):
    left, bottom, right, top = zip(*boxes)
    return min(left), min(bottom), max(right), max(top)


@dataclass
class Line:
    chars: list
    box: Box


def _lines(chars):
    """Split widely separated runs even if PDFium put two columns in one line."""
    run, previous = [], None
    for c, box in chars:
        if box and previous:
            gap = max(box[0] - previous[2], previous[0] - box[2])
            height = max(previous[3] - previous[1], box[3] - box[1], 2)
            if gap > height * 2 or max(previous[1], box[1]) > min(previous[3], box[3]) + height * .5:
                yield Line(run, bounds([b for _, b in run if b]))
                run, previous = [], None
        if c in "\r\n":
            if previous:
                yield Line(run, bounds([b for _, b in run if b]))
            run, previous = [], None
        elif run or box:
            run.append((c, box))
            previous = box or previous
    if previous:
        yield Line(run, bounds([b for _, b in run if b]))


def _columns(lines):
    """Follow a column down, even when the source alternates between columns."""
    columns = []
    for line in sorted(lines, key=lambda row: -row.box[3]):
        l, b, r, t = line.box
        for column in reversed(columns):
            x, y, end, top = column[-1].box
            if min(r, end) > max(l, x) and t < top and y - t < 3 * max(top - y, t - b):
                column.append(line)
                break
        else:
            columns.append([line])
    return columns


class Words:
    def __init__(self, chars):
        letters, positions = [], []
        for col in _columns(_lines(chars)):
            if letters:
                letters.append("\f")  # a quote mustn't run into the next column
                positions.append(None)
            for row in col:
                if row is not col[0]:
                    letters.append("\n")
                    positions.append(None)
                for c, box in row.chars:
                    letters.append(c)
                    positions.append((id(row), box) if box else None)
        raw = "".join(letters)
        skips = {i for match in BREAK.finditer(raw) for i in range(*match.span())}
        text, self.where = [], []
        for i, c in enumerate(raw):
            if i in skips:
                continue
            for letter in fold(c):
                if letter.isspace() and letter != "\f":
                    if not text or text[-1].isspace():
                        continue
                    letter = " "
                text.append(letter)
                self.where.append(positions[i])
        self.text = "".join(text)

    def find(self, words, forms=False):
        needle = " ".join(fold(BREAK.sub("", words)).split())
        if not needle:
            return
        # Some producers store Arabic glyphs in visual order.
        choices = [re.escape(needle)]
        if any(unicodedata.bidirectional(c) == "AL" for c in needle):
            choices.append(re.escape(needle[::-1]))
        pattern = r"(?<!\w)(?:" + "|".join(choices) + ")" + (FORMS if forms else "") + r"(?!\w)"
        for match in re.finditer(pattern, self.text):
            rows = {}
            for point in self.where[slice(*match.span())]:
                if point:
                    rows.setdefault(point[0], []).append(point[1])
            if rows:
                yield [bounds(boxes) for boxes in rows.values()]


def _characters(text):
    from pypdfium2 import raw

    for i in range(text.count_chars()):
        c = chr(raw.FPDFText_GetUnicode(text, i))
        if c == "\x02":  # PDFium's discretionary hyphen
            c = "-"
        if c == "\x00":
            continue
        yield c, None if c.isspace() else text.get_charbox(i)


def _scan(page):
    """Read positions with the system reader only. Map the rendered image back through rotation and crop."""
    from .screenshot_reader import positions

    w, h = page.get_size()
    bitmap = page.render(scale=min(3, 2400 / max(w, h, 1)))
    try:
        with io.BytesIO() as buf:
            bitmap.to_pil().save(buf, "PNG")
            words = positions(buf.getvalue())
    finally:
        bitmap.close()
    l, b, r, t = page.get_bbox()
    rotation = page.get_rotation() // 90

    def point(u, v):
        x, y = ((u, v), (1 - v, u), (1 - u, 1 - v), (v, 1 - u))[rotation]
        return l + x * (r - l), b + y * (t - b)

    for word, (x0, y0, x1, y1) in words:
        a, c = point(x0, y0), point(x1, y1)
        box = min(a[0], c[0]), min(a[1], c[1]), max(a[0], c[0]), max(a[1], c[1])
        for letter in word:
            yield letter, box
        yield " ", None


def read(page, report):
    text = page.get_textpage()
    try:
        words = Words(_characters(text))
    finally:
        text.close()
    if not words.text.strip() and next(page.get_objects(), None) is not None:
        report["scan"] = True
        try:
            words = Words(_scan(page))
            report["ocr"] = True
        except Exception:
            report["unread"] = True
    return words
