"""The part of signing a PDF that opens the PDF, as a program of its own (`python -m jarvis.sign_work`), so that a damaged or hostile file
can't take Jarvis with it. sign_it.py asks it for two things:

- "find": where a signature may go. It reads the words for "Signature", "Signed by" and the like, and looks at the page for a line beside them.
- "sign": the PDF with the signature drawn at one place, and pictures of that page made from the very bytes that would be saved.

It writes no file and reaches nothing: the PDF and the signature come in, and what it made goes out. A line of JSON, then the bytes it counts.

Places are in points from the top left of the page as it is seen, so a page that is turned or cropped needs nothing special here.
"""
from __future__ import annotations

import ctypes
import io
import json
import re
import sys

MOST_PAGES = 60        # looked through for a place. The last ones, as that is where people sign
MOST_PLACES = 12
LOOK = 2.0             # dots a point when a page is looked at
SIZE = (170.0, 42.0)   # as wide and as high as a signature gets, in points
LEAST_HIGH = 11.0      # any less room above a line, and something stands on it already
WIDE = 1100            # dots across the picture of the page
SAID = 40              # letters of a label that are passed on

# "Signature", "Signed by", "Sign here", in the languages his users' forms come in.
_CUE = re.compile(r"\b(?:signature|sign(?:ed)?(?: by| here| below)?|firma(?: del?)?|unterschrift|assinatura|imzas?ı?)\b|(?:ال)?توقيع", re.I)
_NOT_HERE = re.compile(r"\bdate (?:of signature|signed)\b|\b(?:signature|signed) date\b|\bsign(?:ed)? (?:in|up|out|off)\b|\b(?:digital|electronic) signature\b|\bfor (?:office|official) use\b", re.I)
_LEADERS = re.compile(r"_{3,}|\.{6,}|…{2,}|(?:_ ){3,}|(?:\. ){5,}")


class CantDo(Exception):
    """Said to the user as it is."""


# ---------- the page as it is seen ----------
class Page:
    """A page in points from its top left corner, as it is shown: turned and cropped."""

    def __init__(self, pdf, n: int):
        import pypdfium2.raw as c

        self.n, self.page = n, pdf[n]
        self.w, self.h = self.page.get_size()
        big, at = 1 << 20, []
        for x, y in ((0, 0), (big, 0), (0, big)):
            px, py = ctypes.c_double(), ctypes.c_double()
            if not c.FPDF_DeviceToPage(self.page, 0, 0, big, big, 0, x, y, px, py):
                raise CantDo("I couldn't make out how a page in it lies")
            at.append((px.value, py.value))
        o, r, d = at
        self.o = o
        self.right = ((r[0] - o[0]) / self.w, (r[1] - o[1]) / self.w)  # what a point to the right is, on the page itself
        self.down = ((d[0] - o[0]) / self.h, (d[1] - o[1]) / self.h)

    def inside(self, x: float, y: float) -> tuple[float, float]:
        return self.o[0] + x * self.right[0] + y * self.down[0], self.o[1] + x * self.right[1] + y * self.down[1]

    def seen(self, px: float, py: float) -> tuple[float, float]:
        det = self.right[0] * self.down[1] - self.right[1] * self.down[0]
        dx, dy = px - self.o[0], py - self.o[1]
        return (dx * self.down[1] - dy * self.down[0]) / det, (dy * self.right[0] - dx * self.right[1]) / det

    def box(self, l, b, r, t) -> tuple[float, float, float, float]:
        """(left, top, right, bottom) as it is seen."""
        a, z = self.seen(l, b), self.seen(r, t)
        return min(a[0], z[0]), min(a[1], z[1]), max(a[0], z[0]), max(a[1], z[1])

    def picture(self, scale: float):
        return self.page.render(scale=scale).to_pil().convert("RGB")

    # ---------- its words ----------
    def pieces(self) -> list[tuple[str, tuple]]:
        """The words on it in short pieces, each with its box: a line is cut where there is a gap, and at a row of underscores or dots,
        which is a piece of its own. Words that run up or down the page are left out."""
        import pypdfium2.raw as c

        text = self.page.get_textpage()
        out, line = [], []  # line: (letter, its box, or None for a space)

        def cut(some):
            boxes = [b for _, b in some if b]
            said = " ".join("".join(ch for ch, _ in some).split())
            if boxes and said:
                box = min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)
                if len(boxes) < 4 or box[2] - box[0] > box[3] - box[1]:
                    out.append((said, box))

        def done():
            nonlocal line
            at = 0
            for m in _LEADERS.finditer("".join(ch for ch, _ in line)):
                cut(line[at:m.start()])
                cut(line[m.start():m.end()])
                at = m.end()
            cut(line[at:])
            line = []
        l, r, b, t = (ctypes.c_double() for _ in range(4))
        last = None
        for i in range(min(text.count_chars(), 40_000)):
            ch = chr(c.FPDFText_GetUnicode(text, i) or 32)
            if ch in "\r\n":
                done()
                last = None
            elif ch.isspace():
                line.append((" ", None))
            elif c.FPDFText_GetCharBox(text, i, l, r, b, t) and r.value > l.value:
                box = self.box(l.value, b.value, r.value, t.value)
                if last:
                    high = max(last[3] - last[1], box[3] - box[1], 6)
                    if max(box[0] - last[2], last[0] - box[2]) > 1.8 * high or min(abs(box[1] - last[1]), abs(box[3] - last[3])) > 0.8 * high and abs(box[3] - last[3]) > 0.8 * high:
                        done()
                line.append((ch, box))
                last = box
        done()
        text.close()
        return out


# ---------- what is on it already ----------
class Ink:
    """The page as light and dark, to find the lines people sign on and the room that is left."""

    def __init__(self, page: Page):
        import numpy as np

        self.np = np
        self.scale = min(LOOK, 3000 / max(page.w, page.h))
        self.dark = np.asarray(page.picture(self.scale).convert("L")) < 200
        self.w, self.h = page.w, page.h

    def rules(self, least: float = 50.0) -> list[tuple[float, float, float]]:
        """(left, right, height) of each thin line across, underscores in a row too."""
        np, need = self.np, int(least * self.scale)
        flat = np.zeros((self.dark.shape[0], self.dark.shape[1] + 2), dtype=np.int8)
        flat[:, 1:-1] = self.dark
        step = np.diff(flat, axis=1)
        rows, starts = np.nonzero(step == 1)
        _, ends = np.nonzero(step == -1)
        long = ends - starts >= need
        found: list[list] = []
        for y, a, z in zip(rows[long].tolist(), starts[long].tolist(), ends[long].tolist()):
            for f in found[-40:]:
                if y - f[3] <= 1 and min(z, f[1]) - max(a, f[0]) > 0.8 * need:
                    f[0], f[1], f[3] = min(a, f[0]), max(z, f[1]), y
                    break
            else:
                found.append([a, z, y, y])
        return [(a / self.scale, z / self.scale, y0 / self.scale) for a, z, y0, y1 in found if y1 - y0 <= 2.5 * self.scale]

    def _part(self, x0, y0, x1, y1):
        k = self.scale
        return self.dark[max(0, round(y0 * k)):max(0, round(y1 * k)), max(0, round(x0 * k)):max(0, round(x1 * k))]

    def empty(self, x0, y0, x1, y1) -> bool:
        part = self._part(x0, y0, x1, y1)
        return x0 >= 0 and y0 >= 0 and x1 <= self.w and y1 <= self.h and part.size > 0 and int(part.sum()) <= 2

    def above(self, x0, x1, y, most: float) -> float:
        """How far up from a line it is empty."""
        part = self._part(x0, y - most, x1, y)
        rows = self.np.nonzero(part.sum(axis=1) > 1)[0]
        return (part.shape[0] - 1 - int(rows[-1]) if len(rows) else part.shape[0]) / self.scale

    def beside(self, x, y0, y1, most: float) -> float:
        """How far to the right it is empty."""
        part = self._part(x, y0, min(x + most, self.w), y1)
        columns = self.np.nonzero(part.any(axis=0))[0]
        return (int(columns[0]) if len(columns) else part.shape[1]) / self.scale


# ---------- where to sign ----------
def _label(text: str) -> str:
    """A label as it may be said: letters only, short, and nothing that could pass for more than a label."""
    words = re.sub(r"[^\w /'()-]+", " ", text).replace("_", " ").split()
    said = ""
    for w in words:
        if len(said) + len(w) + 1 > SAID:
            break
        said = f"{said} {w}".strip()
    return said


def _place(page: Page, label: str, x0, y0, x1, y1, sure: bool) -> dict:
    return {"page": page.n, "label": label, "box": [round(v, 1) for v in (x0, y0, x1, y1)], "sure": sure}


def _on(rule, ink: Ink) -> tuple | None:
    """The room on a line, or None if something stands there already."""
    a, z, y = rule
    z = min(z, a + SIZE[0] + 8)
    room = ink.above(a + 3, z - 3, y - 1.5, SIZE[1] + 6)
    return (a + 3, y - min(room, SIZE[1]), z - 3, y - 1.5) if room >= LEAST_HIGH else None


def _near(piece, rules, ink: Ink, words) -> tuple[str, tuple | None]:
    """("line", room), ("taken", None) when its line has something on it, or ("", None) without a line."""
    text, (x0, y0, x1, y1) = piece
    beside = [r for r in rules if r[1] > x1 + 30 and x1 - 8 <= r[0] <= x1 + 160 and y0 - 6 <= r[2] <= y1 + 10]
    if beside:
        one = min(beside, key=lambda r: r[0])
        # Another label between them has that line.
        if not any(x1 < w[1][0] and w[1][2] <= one[0] + 2 and w[1][1] < y1 and w[1][3] > y0 for w in words if not _LEADERS.fullmatch(w[0])):
            room = _on(one, ink)
            return ("line", room) if room else ("taken", None)
    over = [r for r in rules if r[0] <= x0 + 25 and r[1] >= x0 + 40 and 0 <= y0 - r[2] <= 20 and r[1] - r[0] < 330]
    if over:
        room = _on(max(over, key=lambda r: r[2]), ink)
        if room:
            return "line", room
        # "Name" over the line above it is another box of a table, not a signature
        if not any(w[1][3] <= y0 and y0 - w[1][3] < 40 and w[1][0] < x1 + 60 and w[1][2] > x0 for w in words if not _LEADERS.fullmatch(w[0])):
            return "taken", None
    under = [r for r in rules if r[0] <= x0 + 25 and r[1] >= x0 + 40 and 14 <= r[2] - y1 <= 75 and r[1] - r[0] < 330]
    if under:
        one = min(under, key=lambda r: r[2])
        room = _on(one, ink)
        if room and one[2] - (room[3] - room[1]) >= y1 - 4:
            return "line", room
    return "", None


def _by(piece, ink: Ink) -> tuple | None:
    """Beside a label that has no line, or over it."""
    _, (x0, y0, x1, y1) = piece
    mid = (y0 + y1) / 2
    for high in (34.0, 26.0, 18.0):
        room = ink.beside(x1 + 5, mid - high / 2, mid + high / 2, SIZE[0])
        beyond = ink.beside(x1 + 5 + room + 3, mid - high / 2, mid + high / 2, SIZE[0])
        if beyond > max(room, 70) and x1 + 5 + room + 3 + beyond < ink.w - 5:  # only the side of a box stood between: the box beside it is the place
            return x1 + 8 + room, mid - high / 2, x1 + 5 + room + beyond, mid + high / 2
        if room >= 70:
            return x1 + 5, mid - high / 2, x1 + 5 + room, mid + high / 2
    room = ink.above(x0, min(x0 + 140, ink.w - 20), y0 - 2, SIZE[1])
    return (x0, y0 - 2 - room, min(x0 + 140, ink.w - 20), y0 - 2) if room >= 18 else None


def _fields(pdf, page: Page) -> list[tuple[str, tuple]]:
    """The boxes a form keeps for a signature."""
    import pypdfium2.raw as c

    env, out = pdf.formenv, []
    if not env:
        return out
    for i in range(min(c.FPDFPage_GetAnnotCount(page.page), 500)):
        a = c.FPDFPage_GetAnnot(page.page, i)
        if not a:
            continue
        try:
            if c.FPDFAnnot_GetSubtype(a) != c.FPDF_ANNOT_WIDGET or c.FPDFAnnot_GetFormFieldType(env, a) != c.FPDF_FORMFIELD_SIGNATURE:
                continue
            rect = c.FS_RECTF()
            if not c.FPDFAnnot_GetRect(a, rect):
                continue
            named = ""
            for ask in (c.FPDFAnnot_GetFormFieldAlternateName, c.FPDFAnnot_GetFormFieldName):
                n = ask(env, a, None, 0)
                if 2 < n < 400:
                    raw = ctypes.create_string_buffer(n)
                    ask(env, a, ctypes.cast(raw, ctypes.POINTER(c.FPDF_WCHAR)), n)
                    named = raw.raw[:n - 2].decode("utf-16-le", "replace")
                    break
            box = page.box(min(rect.left, rect.right), min(rect.top, rect.bottom), max(rect.left, rect.right), max(rect.top, rect.bottom))
            if box[2] - box[0] >= 20 and box[3] - box[1] >= 8:
                out.append((_label(named) or "Signature", box))
        finally:
            c.FPDFPage_CloseAnnot(a)
    return out


def _words(text: str) -> set[str]:
    return set(re.findall(r"[^\W_]+", text.lower())) - {"the", "a", "of", "it", "says", "line", "box", "signature", "sign", "signed", "here", "by"}


def on_page(pdf, page: Page, hint: str = "") -> tuple[list[dict], bool]:
    """The places on a page, and whether a line to sign on has something on it already."""
    words = page.pieces()
    fields = _fields(pdf, page)
    want = _words(hint)
    cues = [p for p in words if _CUE.search(p[0]) and not _NOT_HERE.search(p[0]) and len(p[0].split()) <= 9]
    named = [p for p in words if want and want <= _words(p[0]) and p not in cues and len(p[0].split()) <= 12]
    if not (cues or fields or named):
        return [], False
    ink = Ink(page)
    rows = [(x0, x1, y1) for text, (x0, y0, x1, y1) in words if _LEADERS.fullmatch(text) and x1 - x0 >= 40]  # too faint to be seen as a line, some of them
    rules = rows + [r for r in ink.rules() if not any(abs(r[2] - w[2]) < 4 and min(r[1], w[1]) > max(r[0], w[0]) for w in rows)]
    out, taken = [], False
    for label, (x0, y0, x1, y1) in fields:
        if ink.above(x0 + 3, x1 - 3, y1 - 3, y1 - y0 - 6) >= min(LEAST_HIGH, (y1 - y0) / 2):
            out.append(_place(page, label, x0 + 2, y0 + 2, x1 - 2, y1 - 2, True))
        else:
            taken = True
    for p in (*cues, *named):
        text, (x0, y0, x1, y1) = p
        if any(x0 < f[1][2] + 170 and x1 > f[1][0] - 170 and y0 < f[1][3] + 24 and y1 > f[1][1] - 24 for f in fields):
            continue  # that box is its place
        how, room = _near(p, rules, ink, words)
        short = len(_label(p[0]).split()) <= 6 and not re.search(r"[.,;]$", p[0])
        if how == "taken":
            taken = True
        elif how == "line":
            out.append(_place(page, _label(p[0]), *room, True))
        elif (short or p in named) and (room := _by(p, ink)):
            out.append(_place(page, _label(p[0]), *room, False))
    unique: list[dict] = []
    for one in sorted(out, key=lambda o: (not o["sure"], o["box"][1], o["box"][0])):
        a = one["box"]
        if not any(min(a[2], b[2]) - max(a[0], b[0]) > 10 and min(a[3], b[3]) - max(a[1], b[1]) > 4 for b in (u["box"] for u in unique)):
            unique.append(one)
    return unique, taken


def corner(page: Page, spot: str = "") -> dict:
    """Without any label: the lowest empty place at the right, or in the corner that was asked for."""
    ink = Ink(page)
    w, h = min(SIZE[0], page.w * 0.4), SIZE[1]
    edge = min(40.0, page.w * 0.07)
    left, mid, right = edge, (page.w - w) / 2, page.w - edge - w
    across = [left] if "left" in spot else [mid] if "middle" in spot or "centre" in spot else [right] if "right" in spot else [right, mid, left]
    top, bottom = edge, page.h - edge - h
    steps = [bottom - 8 * i for i in range(int(max(0, bottom - top) / 8) + 1)] or [max(0.0, bottom)]
    if "top" in spot:
        steps.reverse()
    for y in steps[:max(1, len(steps) // 2)]:
        for x in across:
            if ink.empty(x, y, x + w, y + h):
                return {**_place(page, "", x, y, x + w, y + h, False), "free": True}
    raise CantDo("I couldn't find enough empty space there")


def find(pdf, page: int | None = None, hint: str = "", spot: str = "") -> dict:
    """{"places", "pages", "taken", "note"}. page: counted from 1, or -1 for the last."""
    count = len(pdf)
    if page is not None and not (page == -1 or 1 <= page <= count):
        raise CantDo(f"It has only {count} page{'s' * (count != 1)}")
    only = None if page is None else count - 1 if page == -1 else page - 1
    asked = [only] if only is not None else range(max(0, count - MOST_PAGES), count)
    if spot:
        return {"places": [corner(Page(pdf, count - 1 if only is None else only), spot)], "pages": count, "taken": False, "note": ""}
    places, taken = [], False
    for n in asked:
        found, full = on_page(pdf, Page(pdf, n), hint)
        places += found
        taken = taken or full
    note = ""
    want = _words(hint)
    if want:
        fits = [p for p in places if want <= _words(p["label"])]
        if not fits:
            raise CantDo("I couldn't find a free place with those words by it")
        places = fits
    places = [p for p in places if p["sure"]] or places
    if len(places) > MOST_PLACES:
        places, note = places[-MOST_PLACES:], "more"
    if not places:
        note = "taken" if taken else "none"
        places = [corner(Page(pdf, count - 1 if only is None else only))]
    return {"places": places, "pages": count, "taken": taken, "note": note}


# ---------- signing ----------
def fitted(size: tuple[int, int], box, scale: float = 1.0) -> tuple[float, float, float, float]:
    """(left, top, width, height) of the signature in its place: standing on the line, never stretched."""
    x0, y0, x1, y1 = box
    k = min((x1 - x0) / size[0], (y1 - y0) / size[1], SIZE[0] / size[0], SIZE[1] / size[1])
    w, h = size[0] * k * scale, size[1] * k * scale
    return x0, y1 - h, w, h


def sign(pdf, picture, n: int, at) -> tuple[bytes, object, tuple]:
    """(the signed PDF, that page before, where on it). Only this page is touched."""
    import pypdfium2 as pdfium

    page = Page(pdf, n)
    x, y, w, h = at
    if not (w > 5 and h > 3 and x >= 0 and y >= 0 and x + w <= page.w + 0.5 and y + h <= page.h + 0.5):
        raise CantDo("That would be off the page")
    if not Ink(page).empty(x, y, x + w, y + h):
        raise CantDo("There isn't enough empty space there for your signature")
    before = page.picture(_steady(page))
    image = pdfium.PdfImage.new(pdf)
    image.set_bitmap(pdfium.PdfBitmap.from_pil(picture))
    (rx, ry), (dx, dy), (e, f) = page.right, page.down, page.inside(x, y + h)
    image.set_matrix(pdfium.PdfMatrix(w * rx, w * ry, -h * dx, -h * dy, e, f))
    page.page.insert_obj(image)
    page.page.gen_content()
    out = io.BytesIO()
    pdf.save(out)
    return out.getvalue(), before, (x, y, w, h)


def _steady(page: Page) -> float:
    """How finely a page is compared with itself: a sheet as big as a wall in fewer dots, or it takes all the memory there is."""
    return min(1.5, 2400 / max(page.w, page.h))


def _only_there(before, after, at, scale: float) -> bool:
    """Whether the page changed where the signature is, and nowhere else."""
    from PIL import ImageChops

    apart = ImageChops.difference(before, after).convert("L").point(lambda v: 255 if v > 24 else 0).getbbox()
    x, y, w, h = (v * scale for v in at)
    return before.size == after.size and bool(apart) and apart[0] >= x - 4 and apart[1] >= y - 4 and apart[2] <= x + w + 4 and apart[3] <= y + h + 4


def pictures(page: Page, at) -> tuple[bytes, bytes]:
    """The whole page, and the part round the signature."""
    scale = min(WIDE / page.w, 1800 / page.h)
    whole = page.picture(scale)
    x, y, w, h = at
    wide = min(page.w, max(300.0, w * 2))
    high = min(page.h, max(130.0, h * 2.6))
    left, top = max(0.0, min(page.w - wide, x + w / 2 - wide / 2)), max(0.0, min(page.h - high, y + h / 2 - high / 2))
    near = page.page.render(scale=min(3.0, 1200 / wide)).to_pil().convert("RGB") if max(page.w, page.h) < 2000 else whole
    k = near.width / page.w
    near = near.crop(tuple(int(v * k) for v in (left, top, left + wide, top + high)))
    out = []
    for im in (whole, near):
        f = io.BytesIO()
        im.save(f, "JPEG", quality=85)
        out.append(f.getvalue())
    return out[0], out[1]


def _check_form(data: bytes):
    """Look through the catalog before enabling forms. PDFium can preserve actions
    that do nothing in our preview but run when the copy is opened elsewhere."""
    from pypdf import PdfReader
    from pypdf.generic import IndirectObject

    try:
        root = PdfReader(io.BytesIO(data), strict=True).root_object
        first = root.get("/OpenAction")
        first = first.get_object() if first is not None else None
        if "/AA" in root or isinstance(first, dict) and first.get("/S") not in ("/GoTo", None):
            raise CantDo("There's a program inside it that can change what it shows, so what I show you may not be what you sign")
        todo = [root]
        seen = set()
        while todo:
            item = todo.pop()
            if isinstance(item, IndirectObject):
                if item in seen:
                    continue
                seen.add(item)
                item = item.get_object()
            if isinstance(item, dict):
                if item.get("/Type") in ("/Sig", "/DocTimeStamp") or item.get("/FT") == "/Sig" and "/V" in item:
                    raise CantDo("That PDF already has a signed field, so I've left it alone")
                # A local GoTo on open is navigation. Its /JS value is inert.
                # Still inspect every child, including any chained actions.
                navigation = item is first and item.get("/S") == "/GoTo"
                if (item.keys() & {"/AA", "/JavaScript", "/XFA"} or "/JS" in item and not navigation
                        or item.get("/S") in ("/JavaScript", "/Launch", "/SubmitForm", "/ImportData", "/ResetForm")):
                    raise CantDo("That PDF can run actions or change a form, so I've left it alone")
                todo.extend(item.values())
            elif isinstance(item, list):
                todo.extend(item)
    except CantDo:
        raise
    except Exception:
        raise CantDo("I couldn't check that PDF. It may be damaged") from None


def opened(data: bytes):
    import pypdfium2 as pdfium
    import pypdfium2.raw as c

    try:
        pdf = pdfium.PdfDocument(data)
    except pdfium.PdfiumError as e:
        raise CantDo("It has a password on it, so I can't add anything" if "password" in str(e).lower() else "I couldn't open it. It may be damaged") from e
    if not len(pdf):
        raise CantDo("There are no pages in it")
    if c.FPDF_GetSecurityHandlerRevision(pdf) != -1:
        raise CantDo("It's protected against changes, so I leave it as it is")
    for i in range(c.FPDF_GetSignatureCount(pdf)):
        s = c.FPDF_GetSignatureObject(pdf, i)
        if s and c.FPDFSignatureObj_GetContents(s, None, 0) > 0:
            raise CantDo("Somebody has signed it digitally already, and anything I add would break that signature")
    if pdf.get_formtype() == c.FORMTYPE_XFA_FULL:
        raise CantDo("It's a kind of form that only Adobe's own program shows, so I can't see where to sign")
    if c.FPDFDoc_GetJavaScriptActionCount(pdf) > 0:
        raise CantDo("There's a program inside it that can change what it shows, so what I show you may not be what you sign")
    _check_form(data)
    pdf.init_forms()  # before any page: what is filled in shows too
    return pdf


def work(asked: dict, blobs: list[bytes]) -> tuple[dict, list[bytes]]:
    pdf = opened(blobs[0])
    if asked["job"] == "find":
        return find(pdf, asked.get("page"), str(asked.get("hint") or ""), str(asked.get("spot") or "")), []
    from PIL import Image

    count = len(pdf)
    n = int(asked["page"])
    picture = Image.open(io.BytesIO(blobs[1])).convert("RGBA")
    if asked.get("at"):
        at = tuple(float(v) for v in asked["at"])
    else:
        at = fitted(picture.size, asked["box"])
    data, before, at = sign(pdf, picture, n, at)
    again = opened(data)
    page = Page(again, n)
    if len(again) != count or not _only_there(before, page.picture(_steady(page)), at, _steady(page)):
        raise CantDo("Something in it stops the signature from showing as it should, so I've left it alone")
    whole, near = pictures(page, at)
    return {"at": list(at), "size": [page.w, page.h], "pages": count}, [data, whole, near]


def main():
    said = sys.stdin.buffer
    asked = json.loads(said.readline())
    blobs = [said.read(n) for n in asked["sizes"]]
    try:
        done, out = work(asked, blobs)
    except CantDo as e:
        done, out = {"error": str(e)}, []
    sys.stdout.buffer.write(json.dumps({**done, "sizes": [len(b) for b in out]}).encode() + b"\n")
    for b in out:
        sys.stdout.buffer.write(b)
    sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
