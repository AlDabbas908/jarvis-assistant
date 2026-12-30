"""Removable annotations, including their appearance for viewers that don't supply one."""
from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from pypdf import PdfWriter
from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, FloatObject, NameObject as N, NumberObject, TextStringObject as T

from .file_work import CantDo
from .pdf_text import bounds, read
from .pdf_work import save

COLOURS = {"yellow": (1, .92, .15), "green": (.3, .9, .4), "pink": (1, .5, .75), "red": (1, .24, .22),
           "orange": (1, .62, .1), "blue": (.25, .65, 1), "purple": (.75, .45, 1), "cyan": (0, 1, 1)}


def _nums(numbers):
    return ArrayObject(FloatObject(x) for x in numbers)


def form(writer, width, height, resources, paint):
    """A drawing with its own fonts and graphics state, for an annotation or a page stamp."""
    stream = DecodedStreamObject()
    stream.set_data(("\n".join(paint) + "\n").encode())
    stream.update({N("/Type"): N("/XObject"), N("/Subtype"): N("/Form"), N("/Resources"): resources,
                   N("/BBox"): _nums((0, 0, width, height))})
    return writer._add_object(stream)


def _appearance(writer, kind, rect, boxes, colour):
    l, b, r, t = rect
    resources = DictionaryObject()
    paint = [" ".join(map(str, colour)) + " rg"]
    if kind == "highlight":
        state = DictionaryObject({N("/BM"): N("/Multiply"), N("/ca"): FloatObject(.55)})
        resources[N("/ExtGState")] = DictionaryObject({N("/Ink"): state})
        paint.append("/Ink gs")
    for x0, y0, x1, y1 in boxes:
        height = 1 if kind == "underline" else y1 - y0
        paint.append(f"{x0-l:.3f} {y0-b:.3f} {x1-x0:.3f} {height:.3f} re f")
    if kind == "note":
        paint.append("0 G 1 w 1 1 16 16 re S 4 12 m 14 12 l 4 9 m 14 9 l 4 6 m 11 6 l S")
    return DictionaryObject({N("/N"): form(writer, r-l, t-b, resources, paint)})


def _add(writer, page, boxes, job, batch):
    kind = job["kind"]
    colour = COLOURS[job["colour"]]
    rect = bounds(boxes)
    a = DictionaryObject({
        N("/Type"): N("/Annot"), N("/Subtype"): N("/Text" if kind == "note" else "/" + kind.title()),
        N("/Rect"): _nums(rect), N("/C"): _nums(colour), N("/F"): NumberObject(4),
        N("/T"): T("Jarvis"), N("/NM"): T(f"Jarvis-{batch}-{uuid4().hex}"),
        N("/AP"): _appearance(writer, kind, rect, boxes, colour), N("/P"): page.indirect_reference,
    })
    if kind == "note":
        a[N("/Name")], a[N("/Contents")] = N("/Note"), T(job["words"])
    else:
        a[N("/QuadPoints")] = _nums(v for l, b, r, t in boxes for v in (l, t, r, t, l, b, r, b))
    if page.annotations is None:
        page[N("/Annots")] = ArrayObject()
    page.annotations.append(writer._add_object(a))


def _remove(page, batch):
    keep = ArrayObject()
    removed = 0
    for ref in page.annotations or []:
        a = ref.get_object()
        if (batch or a.get("/Subtype") == "/Highlight") and str(a.get("/NM", "")).startswith("Jarvis-" + batch):
            removed += 1
        else:
            keep.append(ref)
    if removed:
        page[N("/Annots")] = keep
    return removed


def _hits(words, job, number, report):
    if "quotes" not in job:
        yield from words.find(job["words"], job["forms"])
        return
    seen = set()
    for quote in job["quotes"]:
        if quote["page"] != number:
            continue
        boxes = next(words.find(quote["quote"]), None)
        if not boxes:
            report["missed"] += 1
        elif tuple(boxes) not in seen:
            seen.add(tuple(boxes))
            yield boxes


def mark(reader, src, job, report):
    import pypdfium2 as pdfium

    kind, only = job["kind"], job.get("page")
    n = len(reader.pages)
    if only is not None and not 1 <= only <= n:
        raise CantDo(f"There are {n} pages, counting from 1. There's no page {only}")
    pages = [only] if only is not None and kind != "narrow" else range(1, n + 1)
    if kind == "note":
        if only is None and n > 1:
            return {"choose": True}
        pages = [only or 1]
    batch = uuid4().hex
    counts = {}
    writer = None if kind == "read" else PdfWriter(clone_from=reader)
    report.update(batch=batch, counts=counts, missed=sum(q["page"] not in pages for q in job.get("quotes", [])))
    pdf = pdfium.PdfDocument(reader.stream) if kind in ("read", "highlight", "underline") else None
    try:
        for number in pages:
            page = writer.pages[number-1] if writer else None
            if kind == "note":
                x, y = float(page.cropbox.left) + 12, float(page.cropbox.top) - 12
                _add(writer, page, [(x, y-18, x+18, y)], job, batch)
                counts[number] = 1
            elif kind in ("remove", "narrow"):
                if kind == "narrow" and number == only:
                    continue
                removed = _remove(page, job["batch"] if kind == "narrow" else "")
                if removed:
                    counts[number] = removed
            else:
                sheet = pdf[number-1]
                try:
                    words = read(sheet, report)
                finally:
                    sheet.close()
                if kind == "read":
                    if words.text:
                        report.setdefault("text", []).append((number, words.text))
                    continue
                for boxes in _hits(words, job, number, report):
                    _add(writer, page, boxes, job, batch)
                    counts[number] = counts.get(number, 0) + 1
    finally:
        if pdf:
            pdf.close()
    if counts:
        dst = Path(job["to"])
        save(dst, writer.write, job["expected"] if dst == src else "")
    return report
