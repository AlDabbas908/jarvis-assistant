"""Draw only the new ink. PDFium sees the visible page, pypdf keeps the complete document."""
from __future__ import annotations

import math
import sys
from contextlib import closing

from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, FloatObject, NameObject as N, NumberObject

from .file_work import CantDo
from .pdf_marks import form
from .sign_work import Ink, Page

DIGITS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")


def _windows_mask(words, size, bold):
    """Some Windows Pillow wheels lack FriBidi. Let Windows shape the text in a memory bitmap."""
    import win32con as c
    import win32gui
    import win32ui
    from PIL import Image

    # Get the pixel format only. All drawing is to the new, off-screen bitmap.
    handle = win32gui.GetDC(0)
    try:
        screen = win32ui.CreateDCFromHandle(handle)
        dc, bmp = screen.CreateCompatibleDC(), win32ui.CreateBitmap()
        try:
            font = win32ui.CreateFont({"name": "Tahoma", "height": -size, "weight": 700 if bold else 400})
            dc.SelectObject(font)
            extent = (len(words) + 2) * size, 2 * size
            bmp.CreateCompatibleBitmap(screen, *extent)
            dc.SelectObject(bmp)
            rect = (0, 0, *extent)
            dc.FillSolidRect(rect, 0)
            dc.SetBkMode(c.TRANSPARENT)
            dc.SetTextColor(0xffffff)
            dc.DrawText(words, rect, c.DT_SINGLELINE | c.DT_VCENTER | c.DT_CENTER | c.DT_NOPREFIX | c.DT_RTLREADING)
            mask = Image.frombytes("RGB", extent, bmp.GetBitmapBits(True), "raw", "BGRX").convert("L")
            if not mask.getbbox():
                raise CantDo("Windows couldn't draw that name or date. Try a shorter stamp")
            return mask.crop(mask.getbbox())
        finally:
            dc.DeleteDC()
            if bmp.GetHandle():
                win32gui.DeleteObject(bmp.GetHandle())
    finally:
        win32gui.ReleaseDC(0, handle)


def _mask(words, size, bold):
    from PIL import Image, ImageDraw, ImageFont, features

    if not features.check("raqm"):
        if sys.platform == "win32":
            return _windows_mask(words, size, bold)
        raise CantDo("I can't draw Arabic letters here. Try a date in numbers")
    for name in ("tahomabd.ttf" if bold else "tahoma.ttf", "Arial Bold.ttf" if bold else "Arial.ttf",
                 "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"):
        try:
            font = ImageFont.truetype(name, size)
            break
        except OSError:
            continue
    else:
        raise CantDo("I couldn't find a font for that stamp. Check the fonts on this computer")
    l, t, r, b = font.getbbox(words)
    mask = Image.new("L", (r - l + 2, b - t + 2))
    ImageDraw.Draw(mask).text((1 - l, 1 - t), words, font=font, fill=255)
    return mask


def _shaped(writer, words, bold, resources):
    """Render joined, bidirectional text once with the local font. Only glyphs get an alpha mask."""
    size = 384 if bold else 72
    mask = _mask(words, size, bold)

    def image(data):
        obj = DecodedStreamObject()
        obj.set_data(data)
        obj.update({N("/Type"): N("/XObject"), N("/Subtype"): N("/Image"), N("/ColorSpace"): N("/DeviceGray"),
                    N("/Width"): NumberObject(mask.width), N("/Height"): NumberObject(mask.height), N("/BitsPerComponent"): NumberObject(8)})
        return obj.flate_encode()

    ink = image(bytes(mask.width * mask.height))
    ink[N("/SMask")] = writer._add_object(image(mask.tobytes()))
    resources[N("/XObject")] = DictionaryObject({N("/Letters"): writer._add_object(ink)})
    w, h = mask.width / size, mask.height / size
    actual = ("\ufeff" + words).encode("utf-16-be").hex()
    return w, h, f"/Span << /ActualText <{actual}> >> BDC {w} 0 0 {h} 0 0 cm /Letters Do EMC"


def _drawing(writer, words, draft):
    """The form's unit is one em. Hex strings keep punctuation out of PDF operators."""
    resources = DictionaryObject()
    paint = []
    if draft:
        state = DictionaryObject({N("/BM"): N("/Multiply"), N("/ca"): FloatObject(.14)})
        resources[N("/ExtGState")] = DictionaryObject({N("/Light"): state})
        paint.append("/Light gs")
    try:
        data = words.encode("cp1252")
    except UnicodeEncodeError:
        w, h, draw = _shaped(writer, words, draft, resources)
    else:
        from pypdf._codecs.core_font_metrics import CORE_FONT_METRICS

        family = "Helvetica-Bold" if draft else "Helvetica"
        font = DictionaryObject({N("/Type"): N("/Font"), N("/Subtype"): N("/Type1"),
                                 N("/BaseFont"): N("/" + family), N("/Encoding"): N("/WinAnsiEncoding")})
        resources[N("/Font")] = DictionaryObject({N("/Label"): font})
        widths = CORE_FONT_METRICS[family].character_widths
        w = sum(widths.get(c, 1000) for c in words) / 1000 + .1
        h, baseline = (.8, .04) if draft else (1.25, .3)
        draw = f"BT /Label 1 Tf .05 {baseline} Td <{data.hex()}> Tj ET"
    paint.extend(["0 g", draw])
    return form(writer, w, h, resources, paint), w, h


def _foot(view, page, width, height):
    """Search from the foot up for a gap, including on scans. Reserve empty form fields too."""
    if not page.get("/Contents") and not page.annotations:
        return (view.w - width) / 2, view.h - height - min(height * 1.2, .04 * view.h)
    ink = Ink(view)
    np, k = ink.np, ink.scale
    for ref in page.annotations or ():
        item = ref.get_object()
        if item.get("/Rect") and item.get("/Subtype") in ("/Widget", "/Text", "/FreeText", "/Stamp"):
            x, y, r, b = view.box(*map(float, item["/Rect"]))
            ink.dark[max(0, int(y*k)):max(0, math.ceil(b*k)), max(0, int(x*k)):max(0, math.ceil(r*k))] = True

    # Slide a padded rectangle across a strip at a time. Prefer the middle, then the nearest gap.
    side, pad = min(height, (view.w - width) / 4), height * .2
    wide = math.ceil((width + 2 * side) * k)
    high = math.ceil((height + 2 * pad) * k)
    rows, cols = ink.dark.shape
    bottom = max(0, rows - high)
    start = max(0, bottom - round(min(height, .035 * view.h) * k))
    step = max(1, high // 4)
    best = None
    for y in (*range(start, bottom + 1, step), bottom, *range(start - step, -1, -step), 0):
        total = np.pad(ink.dark[y:y+high].sum(axis=0), (1, 0)).cumsum()
        counts = total[wide:] - total[:-wide]
        low = counts.min()
        gaps = np.flatnonzero(counts == low)
        x = int(gaps[np.abs(gaps - (cols - wide) / 2).argmin()])
        if best is None or low < best[0]:
            best = low, x, y
        if not low:
            break
    _, x, y = best
    return min(x / k + side, view.w - width), min(y / k + pad, view.h - height)


def _place(view, page, w, h, draft):
    """Map a centre-aligned drawing to the unrotated PDF, including the crop's offset."""
    if draft:
        angle = math.atan2(view.h, view.w)
        c, s = math.cos(angle), math.sin(angle)
        size = .82 * min(view.w / (w*c + h*s), view.h / (w*s + h*c))
        x, y = view.w / 2, view.h / 2
    else:
        c, s = 1, 0
        size = min(11 / page.user_unit, .8 * view.w / w, .05 * view.h / h)
        l, t = _foot(view, page, w * size, h * size)
        x, y = l + w * size / 2, t + h * size / 2
    a, b = (size * (c*r - s*d) for r, d in zip(view.right, view.down))
    u, v = (size * (-s*r - c*d) for r, d in zip(view.right, view.down))
    px, py = view.inside(x, y)
    return a, b, u, v, px - (a*w + u*h) / 2, py - (b*w + v*h) / 2


def _overlay(writer, page, drawing, matrix):
    """Resources and even content arrays can be shared by several pages. Change neither in place."""
    resources = DictionaryObject(page["/Resources"]) if "/Resources" in page else DictionaryObject()
    objects = DictionaryObject(resources["/XObject"]) if "/XObject" in resources else DictionaryObject()
    key = N("/JarvisStamp")
    while key in objects:
        key = N(key + "_")
    objects[key] = drawing
    resources[N("/XObject")] = objects
    page[N("/Resources")] = resources

    def stream(data):
        obj = DecodedStreamObject()
        obj.set_data(data.encode("ascii"))
        return writer._add_object(obj)

    contents = ArrayObject()
    if page.get("/Contents"):
        old = page["/Contents"]
        contents.append(stream("q\n"))
        contents.extend(old if isinstance(old, ArrayObject) else [page.raw_get("/Contents")])
        contents.append(stream("\nQ\n"))
    transform = " ".join(f"{v:.8f}" for v in matrix)
    contents.append(stream(f"q {transform} cm {key} Do Q\n"))
    page[N("/Contents")] = contents


def stamp(reader, writer, change, pages):
    import pypdfium2 as pdfium

    _, kind, _, *value = change.split(maxsplit=3)
    draft = kind in ("draft", "draft-ar")
    label = {"draft": "DRAFT", "draft-ar": "مسودة", "footer": value[0] if value else ""}.get(kind)
    if label is not None and (not label.strip() or len(label) > 100 or not label.isprintable()):
        raise CantDo("Use a short name or date on one line")
    writer.pdf_header = max(writer.pdf_header, "%PDF-1.4")  # transparency
    fixed = _drawing(writer, label, draft) if label else None
    with closing(pdfium.PdfDocument(reader.stream)) as pdf:
        if len(pdf) != len(reader.pages):
            raise CantDo("I couldn't check the page count. Open the PDF and check the pages")
        for i in pages:
            view = Page(pdf, i)
            with closing(view.page):
                page = writer.pages[i]
                words = f"page {i + 1} of {len(pdf)}"
                if kind == "numbers-ar":
                    words = f"صفحة {i + 1} من {len(pdf)}".translate(DIGITS)
                drawing, w, h = fixed or _drawing(writer, words, False)
                _overlay(writer, page, drawing, _place(view, page, w, h, draft))
