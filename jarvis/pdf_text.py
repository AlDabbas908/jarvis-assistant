"""A search string with a way back to the ink. PDFium gives unrotated PDF coordinates, as annotations require."""
from __future__ import annotations

import io
import re
import unicodedata
from dataclasses import dataclass

from . import arabic_names

Box = tuple[float, float, float, float]
BREAK = re.compile(r"(?<=\w)[-\u2010\u00ad]\s*\n\s*(?=\w)")
FORMS = r"(?:s|es|ed|ing|al|ary|ist|ists|ism|ic|er|ers|ly|y|ies)?"


def fold(text):
    plain = arabic_names.spelling(unicodedata.normalize("NFKC", text).casefold())
    return "".join(c for c in plain if c != "\u00ad" and unicodedata.category(c) != "Cf")


def bounds(boxes):
    left, bottom, right, top = zip(*boxes)
    return min(left), min(bottom), max(right), max(top)


@dataclass
class Line:
    chars: list
    box: Box


def _lines(chars, grouped=False):
    """Split widely separated runs even if PDFium put two columns in one line."""
    run, previous = [], None
    for c, box in chars:
        if box and previous and not grouped:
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
    def __init__(self, chars, *, grouped=False):
        self.grouped = grouped
        letters, positions = [], []
        for col in _columns(_lines(chars, grouped)):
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
        # Expand the query, never the page. The match offsets must still point at the original ink.
        def term(word):
            forms = dict.fromkeys(map(fold, arabic_names.spellings(word)))
            return "(?:" + "|".join(map(re.escape, forms)) + ")"

        parts = re.split(r"([^\W\d_]+)", needle)
        query = "".join(term(w) if w.isalpha() else re.escape(w) for w in parts)
        # Older untagged PDFs sometimes store the glyphs in visual order.
        # Latin words and numbers in such a line still run left to right.
        if not self.grouped and arabic_names.arabic(logical := arabic_names.key(needle)):
            pieces = re.findall(r"[a-z]+|\d+(?:[.,]\d+)*|.", logical)
            visual = "".join(reversed(pieces)).translate(str.maketrans("()[]", ")(]["))
            query = "(?:" + query + "|" + re.escape(visual) + ")"
        pattern = r"(?<!\w)" + query + (FORMS if forms else "") + r"(?!\w)"
        for match in re.finditer(pattern, self.text):
            rows = {}
            for point in self.where[slice(*match.span())]:
                if point:
                    rows.setdefault(point[0], []).append(point[1])
            if rows:
                yield [bounds(boxes) for boxes in rows.values()]


def _reversed(obj):
    """PDF's ReversedChars explicitly marks glyphs drawn in reverse reading order."""
    import ctypes
    from pypdfium2 import raw

    tag = "ReversedChars\0".encode("utf-16-le")
    for i in range(raw.FPDFPageObj_CountMarks(obj)):
        mark = raw.FPDFPageObj_GetMark(obj, i)
        buf = (raw.FPDF_WCHAR * (len(tag) // 2))()
        n = ctypes.c_ulong()
        if raw.FPDFPageObjMark_GetName(mark, buf, len(tag), n) and n.value == len(tag) and bytes(buf) == tag:
            return True
    return False


def _reading_order(row):
    """Reverse marked clusters, preserving joined marks, Latin runs and the digits within a number."""
    from itertools import groupby

    if row[-1][2]:  # a right-to-left line, with embedded left-to-right runs
        runs = []
        for back, group in groupby(row, lambda r: r[2] or r[0].isspace() or r[0] in ")]}"):
            runs.append(list(group)[::-1] if back else list(group))
        for run in reversed(runs):
            yield from run
    else:
        for back, group in groupby(row, lambda r: r[2]):
            yield from reversed(list(group)) if back else group


def _marked(page, text, plain):
    """Some PDFium versions scramble marked Arabic text in get_text_bounded.
    Read horizontal drawing objects only for explicitly tagged PDFs, and only
    accept a reconstruction if it accounts for every printed character."""
    from collections import Counter
    from pypdfium2 import raw

    if not arabic_names.arabic(plain) or len(plain) > 16000:
        return
    try:
        rows, row, last, marked = [], [], None, False
        for i, obj in enumerate(page.get_objects(filter=[raw.FPDF_PAGEOBJ_TEXT], textpage=text)):
            matrix = obj.get_matrix()
            if i >= 16000 or matrix.b or matrix.c:
                return
            piece, box = obj.extract(), obj.get_bounds()
            if not piece.strip():
                if not piece and box[2] > box[0]:  # a mark included in its base character
                    continue
                piece = " "
            elif arabic_names.arabic(piece):
                piece = piece.strip()  # PDFium inserts synthetic spaces after some glyphs
            # Split columns before reordering. Within a mixed line successive
            # letters in reading order can be a whole English phrase apart.
            if row and (abs(last - matrix.f) > 2 or box[0] - row[-1][1][2] > 2 * max(box[3] - box[1], row[-1][1][3] - row[-1][1][1], 4)):
                rows.append(row)
                row = []
            last = matrix.f
            back = _reversed(obj)
            marked |= back
            row.append((piece, box, back))
        if not marked:
            return
        rows.append(row)
        chars = []
        for row in rows:
            if chars:
                chars.append(("\n", None))
            for piece, box, _ in _reading_order(row):
                chars.extend((c, None if c.isspace() else box) for c in piece)
        if Counter(c for c, _ in chars if not c.isspace()) == Counter(c for c in plain if not c.isspace()):
            return chars
    except (AttributeError, TypeError, RuntimeError, ValueError):
        return  # older PDFium without access to individual text objects


def page_text(page, text):
    plain = text.get_text_bounded().replace("\r\n", "\n")
    chars = _marked(page, text, plain)
    return "".join(c for c, _ in chars) if chars else plain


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
        chars = _marked(page, text, text.get_text_bounded())
        words = Words(chars, grouped=True) if chars else Words(_characters(text))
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
