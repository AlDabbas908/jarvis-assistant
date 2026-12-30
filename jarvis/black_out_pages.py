"""Read a pinned snapshot in form's disposable process. Only flat RGB and positions come back.
No source object, colour profile, alpha channel, filename or PDF syntax goes to the writer.
"""
from __future__ import annotations

import base64
import ctypes
import io
import json
import math
import sys
import zlib
from dataclasses import dataclass

from . import screenshot_reader
from .making import form

LIMIT = 128 * 1024 * 1024
KINDS = screenshot_reader.EXTENSIONS | {".webp", form.PDF}


def png(image):
    buf = io.BytesIO()
    image.save(buf, "PNG", compress_level=2)
    return buf.getvalue()


def read_pixels(image):
    """Use overlapping tiles for photos larger than a native reader can take."""
    from .black_out_words import ocr
    if max(image.size) <= 3000:
        return ocr(screenshot_reader.locate(png(image), image.size))
    lines = []
    for y in range(0, image.height, 2200):
        for x in range(0, image.width, 2200):
            tile = image.crop((x, y, min(image.width, x+2600), min(image.height, y+2600)))
            for line in screenshot_reader.locate(png(tile), tile.size):
                lines.append([(s, (l+x, t+y, r+x, b+y)) for s, (l, t, r, b) in line])
    return ocr(lines)


@dataclass
class Page:
    size: tuple
    paper: tuple
    rgb: bytes

    def image(self):
        from PIL import Image

        return Image.frombytes("RGB", self.size, zlib.decompress(self.rgb))


def open_pages(data, pdf):
    got = form._apart({"pdf": pdf, "data": base64.b64encode(data).decode("ascii")}, module=__name__)
    if not got.get("pages"):
        return [], got.get("why", "unreadable")
    return [(Page(tuple(row["size"]), tuple(row["paper"]), base64.b64decode(row["rgb"])), row["letters"])
            for row in got["pages"]], ""


def _flat(image, paper=(), letters=()):
    return dict(size=image.size, paper=paper, letters=letters,
                rgb=base64.b64encode(zlib.compress(image.tobytes(), 2)).decode("ascii"))


def _picture(data):
    from PIL import Image, ImageOps

    with Image.open(io.BytesIO(data)) as src:
        if src.width * src.height > 24_000_000 or getattr(src, "n_frames", 1) != 1:
            return {"why": "large"}
        upright = ImageOps.exif_transpose(src).convert("RGBA")
        image = Image.new("RGB", upright.size, "white")
        image.paste(upright, mask=upright.getchannel("A"))
        return {"pages": [_flat(image)]}


def _letters(page, size):
    """Use the same PDFium transform as the renderer, including crop and page rotation.
    Text indices and extracted Python string indices need not agree (ligatures, inserted spaces, bidi).
    """
    import pypdfium2.raw as raw

    def pixel(x, y):
        i, j = ctypes.c_int(), ctypes.c_int()
        if not raw.FPDF_PageToDevice(page, 0, 0, *size, 0, x, y, i, j):
            raise ValueError
        return i.value, j.value

    text = page.get_textpage()
    try:
        if text.count_chars() > 100_000:
            raise ValueError
        for i in range(text.count_chars()):
            c = chr(raw.FPDFText_GetUnicode(text, i))
            if c.isspace() or not c.isprintable():
                yield ["\n" if c in "\r\n" else " ", None]
                continue
            l, b, r, t = text.get_charbox(i)
            x1, y1 = pixel(l, b)
            x2, y2 = pixel(r, t)
            yield [c, [min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)]]
    finally:
        text.close()


def _pdf(data):
    import pypdfium2 as pdfium
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        return {"why": "locked"}
    if not 1 <= len(reader.pages) <= 500:
        return {"why": "large"}
    pdf = pdfium.PdfDocument(data)
    try:
        if (pdfium.raw.FPDF_GetSignatureCount(pdf) or b"/ByteRange" in data or "/Perms" in reader.root_object or
                any(f.get("/FT") == "/Sig" for f in (reader.get_fields() or {}).values())):
            return {"why": "signed"}
        if len(pdf) != len(reader.pages):
            return {"why": "unreadable"}
        pages, total = [], 0
        for n in range(len(pdf)):
            page = pdf[n]
            try:
                w, h = page.get_size()
                if not (1 <= min(w, h) <= max(w, h) <= 14400 and math.isfinite(w + h)):
                    return {"why": "large"}
                bitmap = page.render(scale=min(2.5, 2600 / max(w, h)), draw_annots=False, may_draw_forms=False)
                try:
                    image = bitmap.to_pil().convert("RGB")
                finally:
                    bitmap.close()
                row = _flat(image, (w, h), list(_letters(page, image.size)))
                total += len(row["rgb"]) + 36 * len(row["letters"])
                if total > LIMIT:
                    return {"why": "large"}
                pages.append(row)
            finally:
                page.close()
        return {"pages": pages}
    finally:
        pdf.close()


def _main():
    try:
        job = json.load(sys.stdin.buffer)
        got = (_pdf if job["pdf"] else _picture)(base64.b64decode(job["data"]))
    except Exception:
        got = {}  # even a damaged file's exception can contain the words
    sys.stdout.buffer.write(json.dumps(got, separators=(",", ":")).encode() + b"\n")


if __name__ == "__main__":
    _main()
