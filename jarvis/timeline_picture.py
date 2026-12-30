"""One equally spaced, printable picture. The PowerPoint slide uses those very pixels."""
from __future__ import annotations

import io
import re
import unicodedata
from functools import lru_cache
from itertools import groupby

from PIL import Image, ImageDraw, ImageFont, features

from .making.common import right_to_left
from .timeline_dates import DATED, HIJRI, UNCLEAR

WIDTH, MARGIN = 3360, 135
INK, MUTED = "#12344D", "#465E70"
COLOUR = {DATED: "#126A75", HIJRI: "#664A92", UNCLEAR: "#934019"}
ARABIC = {DATED: "حسب التاريخ", HIJRI: "التقويم الهجري", UNCLEAR: "الترتيب غير واضح"}
_RAQM = features.check("raqm")


@lru_cache(maxsize=1)
def _forms():
    """Unicode's Arabic presentation forms, including lam-alef, for Pillow without RAQM."""
    forms = {"ـ": {"initial": "ـ", "final": "ـ"}}
    for code in range(0xfe80, 0xfefd):
        position, *letters = unicodedata.decomposition(chr(code)).split()
        word = "".join(chr(int(n, 16)) for n in letters)
        forms.setdefault(word, {})[position.strip("<>")] = chr(code)
    return forms


def _joined(text):
    forms = _forms()
    letters = re.findall(r"(?:ل[اأإآ]|.)[\u064b-\u065f\u0670]*", text)
    shapes = [forms.get(c.rstrip(_MARKS), {}) for c in letters]
    out = []
    for i, (letter, shapes_here) in enumerate(zip(letters, shapes)):
        before = i and "initial" in shapes[i-1] and "final" in shapes_here
        after = i+1 < len(shapes) and "final" in shapes[i+1] and "initial" in shapes_here
        form = ("medial" if after else "final") if before else ("initial" if after else "isolated")
        base = letter.rstrip(_MARKS)
        out.append(shapes_here.get(form, base) + letter[len(base):])
    return out


_MARKS = "".join(map(chr, range(0x64b, 0x660))) + "\u0670"
_MIRROR = str.maketrans("()[]{}", ")(][}{")


def _visual(text):
    if _RAQM or not re.search(r"[\u0600-\u06ff]", text):
        return text
    # The basic Pillow renderer paints left to right. Reverse Arabic clusters only,
    # keeping numbers, Latin names and the order of their digits intact.
    if not right_to_left(text):
        return re.sub(r"[\u0621-\u065f\u0670]+(?: [\u0621-\u065f\u0670]+)*",
                      lambda m: "".join(reversed(_joined(m[0]))), text)
    parts = re.split(r"([a-zA-Z\d]+(?:[ ./,:-][a-zA-Z\d]+)*)", text)
    return "".join(part if i%2 else "".join(reversed(_joined(part))).translate(_MIRROR)
                   for i, part in reversed(list(enumerate(parts))))


@lru_cache(maxsize=64)
def _font(size, bold):
    for name in (("tahomabd.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf", "DejaVuSans-Bold.ttf")
                 if bold else ("tahoma.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf", "DejaVuSans.ttf")):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    raise OSError("No suitable local font")


def _lines(text, font, width):
    lines = []
    for word in text.split():
        if lines and font.getlength(_visual(lines[-1] + " " + word)) <= width:
            lines[-1] += " " + word
        else:
            lines.append(word)
    return lines


def _fit(text, width, height, size, bold):
    """Return only lines whose measured ink fits. Keep a readable minimum for long captions."""
    for fs in range(size, 33, -3):
        font = _font(fs, bold)
        lines = _lines(text, font, width)
        boxes = [font.getbbox(_visual(line)) for line in lines]
        if (all(x2-x1 <= width for x1, _, x2, _ in boxes)
                and sum(y2-y1 for _, y1, _, y2 in boxes) + (len(lines)-1)*10 <= height):
            return font, lines
    line = lines[0]
    while line:
        l, t, r, b = font.getbbox(_visual(line.rstrip() + "…"))
        if r-l <= width and b-t <= height:
            break
        line = line[:-1]
    return font, [line.rstrip() + "…"]


def _place(place, rtl):
    if not rtl:
        return place
    return (place.replace("Page", "الصفحة").replace("Paragraph", "الفقرة")
            .replace("Table", "الجدول").replace("row", "الصف").replace("column", "العمود").replace(",", "،"))


def picture(rows, title, rtl, keep):
    chosen = [r for i, r in enumerate(rows) if i in keep]
    count = len(chosen)
    two = count > 8
    split = (count + 1)//2
    columns = [chosen[:split], chosen[split:]] if two else [chosen]
    runs = [[(key, list(items)) for key, items in groupby(col, lambda r: r.section)] for col in columns]
    # Reserve a separate strip for every change of calendar or certainty, including within a column.
    bands = max(map(len, runs))
    n = len(columns[0])
    pitch = min(310, (1920 - 86*bands)//n)
    height = 440 + n*pitch + bands*86
    image = Image.new("RGB", (WIDTH, height), "white")
    draw = ImageDraw.Draw(image)

    def x(pos):
        return WIDTH-pos if rtl else pos

    def rule(start, end, y, fill, width=3):
        draw.line((x(start), y, x(end), y), fill, width)

    def write(text, left, right, top, bottom, size, ink, bold=False, end=False):
        if not text.strip():
            return
        font, lines = _fit(text, right-left, bottom-top, size, bold)
        words = [_visual(line) for line in lines]
        boxes = [font.getbbox(line) for line in words]
        y = (top+bottom-sum(b-a for _, a, _, b in boxes) - 10*(len(lines)-1))//2
        for line, (l, t, r, b) in zip(words, boxes):
            at = x(right if end else left)
            draw.text((at - (r if rtl != end else l), y-t), line, ink, font=font)
            y += b-t+10

    edge = WIDTH-MARGIN
    draw.rectangle((0, 0, WIDTH, 21), fill=INK)
    write("الخط الزمني" if rtl else "Timeline", MARGIN, 1450, 68, 193, 108, INK, True)
    write(title, MARGIN, edge-770, 206, 274, 52, MUTED)
    total = f"{count} من {len(rows)}" if rtl else f"{count} of {len(rows)} dates"
    if len(rows) == count:
        total = f"عدد التواريخ {count}" if rtl else f"{count} date{'s' if count != 1 else ''}"
    write(total, edge-740, edge, 110, 222, 57, INK, True, True)
    width = (WIDTH-2*MARGIN-130)//2 if two else WIDTH-2*MARGIN
    for column, groups in enumerate(runs):
        left = MARGIN + column*(width+130)
        right = left+width
        rail = left + (555 if two else 1000)
        y = 310
        for section, items in groups:
            ink = COLOUR[section]
            rule(left, right, y, ink, 5)
            name = ARABIC[section] if rtl else section.upper()
            if column and section == columns[0][-1].section:
                name += "  ·  تابع" if rtl else "  ·  CONTINUED"
            write(name, left, right, y+10, y+78, 40, ink, True)
            y += 86
            if section != UNCLEAR:
                draw.line((x(rail), y+pitch//2, x(rail), y+len(items)*pitch-pitch//2), ink, 6)
            for i, row in enumerate(items):
                mid = y+pitch//2
                if i:
                    rule(left, rail-50, y, "#DAE3E7")
                    rule(rail+50, right, y, "#DAE3E7")
                draw.ellipse((x(rail)-18, mid-18, x(rail)+18, mid+18), fill="white", outline=ink, width=7)
                write(row.date, left, rail-46, y+9, y+pitch-9, 50 if two else 65, ink, True, True)
                low = mid + min(75, pitch//2-16)
                write(row.words or "—", rail+50, right, y+8, low-47, 47 if two else 60, INK)
                write(_place(row.place, rtl), rail+50, right, low-42, low, 37 if two else 42, MUTED)
                y += pitch

    rule(MARGIN, edge, height-112, INK, 4)
    note = "مسافات متساوية  ·  الفترات مرتبة حسب بدايتها" if rtl else "Equal spacing  ·  Ranges ordered by start"
    write(note, MARGIN, 1880, height-102, height-17, 40, MUTED)
    if omitted := len(rows)-count:
        line = f"في الجدول فقط {omitted}" if rtl else f"{omitted} left out here, listed in the table"
        write(line, 1900, edge, height-102, height-17, 40, INK, True, True)
    return image


def _sheet(rows, rtl, keep):
    """Use the literal-cell writer. Even an equals sign or a URL is just part of an excerpt."""
    from .making.sheet import from_picture
    from .table_values import Cell, Table

    heads = ("التاريخ", "الحدث", "الموضع", "الترتيب", "في الصورة") if rtl else ("Date as written", "Event", "Where", "Order", "In picture")
    cells = [[Cell(h) for h in heads]]
    for i, r in enumerate(rows):
        shown = ("نعم" if i in keep else "لا") if rtl else ("Yes" if i in keep else "No")
        cells.append([Cell(r.date), Cell(r.words), Cell(_place(r.place, rtl)),
                      Cell(ARABIC[r.section] if rtl else r.section, check=r.section == UNCLEAR), Cell(shown)])
    out = io.BytesIO()
    from_picture(Table(cells, rtl, []), out)
    return out.getvalue()


def _slide(png, height):
    from pptx import Presentation
    from pptx.util import Inches
    from .making.slides import WIDE

    deck = Presentation()
    deck.slide_width, deck.slide_height = Inches(WIDE), Inches(WIDE*height/WIDTH)
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    slide.shapes.add_picture(io.BytesIO(png), 0, 0, deck.slide_width, deck.slide_height)
    out = io.BytesIO()
    deck.save(out)
    return out.getvalue()


def files(rows, title, slide, keep):
    rtl = right_to_left(" ".join(rows[i].words + " " + rows[i].date for i in sorted(keep)))
    image = picture(rows, title, rtl, keep)
    png = io.BytesIO()
    image.save(png, "PNG", dpi=(300, 300))
    output = {".png": png.getvalue(), ".xlsx": _sheet(rows, rtl, keep)}
    if slide:
        output[".pptx"] = _slide(png.getvalue(), image.height)
    return output
