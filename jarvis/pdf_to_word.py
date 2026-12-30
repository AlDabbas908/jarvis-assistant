"""An editable Word copy. Only page numbers and counts come back from the file worker."""
from __future__ import annotations

import io
import re
from contextlib import closing
from pathlib import Path

from .conversation import unkept
from .file_work import CantDo

_ITEM = re.compile(r"(?:(\d{1,6})[.)]|[-*•◦▪‣–●])\s+(.+)")
_LOCKED = "That PDF is locked"


def summary(dst, report):
    from .file_jobs import _and
    from .pdf_jobs import _pages

    issues = ["I couldn't keep formulas or forms editable", "unusual fonts may look different"]
    if report.get("signed"):
        issues.append("only the PDF keeps its signature")
    if report.get("ocr"):
        issues.append(f"the text reader may have missed words on {_pages(report['ocr'])}")
    for key, problem in (("pictures_only", "I could keep only a picture of"), ("unread", "I couldn't read the scan on"),
                         ("missing", "I lost pictures on"), ("empty", "I couldn't get anything from")):
        if report.get(key):
            issues.append(f"{problem} {_pages(report[key])}")
    return f"I saved {unkept(dst.name)} beside the PDF. {_and(issues)}."


def _fill(p, text):
    """Literal text only. Don't turn markup, file names or URLs in a PDF into links or instructions."""
    from docx.oxml import OxmlElement
    from .making.common import right_to_left

    run = p.add_run(text)
    if right_to_left(text):
        p._p.get_or_add_pPr().append(OxmlElement("w:bidi"))
        run.font.rtl = True


def _table(doc, grid):
    from docx.enum.table import WD_TABLE_DIRECTION

    table = doc.add_table(rows=len(grid.rows), cols=len(grid.rows[0]), style="Table Grid")
    if grid.rtl:
        table.table_direction = WD_TABLE_DIRECTION.RTL
    for row, values in zip(table.rows, grid.rows):
        cells = row.cells
        for i, value in enumerate(values):
            if value.span:
                cell = cells[i] if value.span == 1 else cells[i].merge(cells[i + value.span - 1])
                _fill(cell.paragraphs[0], value.text)


def _paragraphs(blocks):
    """Rejoin wrapped prose within one column. Keep short lines, headings and list items separate."""
    result, previous = [], None
    for block in blocks:
        prose = not block.heading and isinstance(block.content, str) and not _ITEM.fullmatch(block.content)
        if prose and previous:
            h = block.bottom - block.top
            gap = block.top - previous.bottom
            aligned = min(abs(previous.left - block.left), abs(previous.right - block.right)) < h * .6
            if (aligned and -.3 * h <= gap < .6 * h and previous.right - previous.left > 10 * h
                    and not re.search(r"[.!?:؟]$", previous.content)):
                sep = "" if previous.content.endswith("-") else " "
                result[-1].content += sep + block.content
                previous = block
                continue
        result.append(block)
        previous = block if prose else None
    return result


def _write(paper, blocks):
    from docx.shared import Pt
    from .table_layout import Grid

    doc = paper.doc
    last, next_number = "", None
    for block in _paragraphs(blocks):
        value = block.content
        if isinstance(value, Grid):
            _table(doc, value)
        elif isinstance(value, bytes):
            w, h = block.right - block.left, block.bottom - block.top
            scale = min(1, paper.room * 72 / 2.54 / w, 620 / h)
            doc.add_picture(io.BytesIO(value), width=Pt(w * scale), height=Pt(h * scale))
        elif match := _ITEM.fullmatch(value):
            kind = "Number" if match[1] else "Bullet"
            start = int(match[1]) if match[1] else None
            if last != kind or start != next_number:
                numbering = paper.numbering(kind, start or 1)
            p = doc.add_paragraph(style=f"List {kind}")
            paper._number(p, numbering, 0)
            _fill(p, match[2])
            last, next_number = kind, start + 1 if start is not None else None
            continue
        else:
            p = doc.add_paragraph(style=f"Heading {block.heading}" if block.heading else "Normal")
            _fill(p, value)
        last = ""


def convert(src: Path, part: Path):
    """Write to the worker's private temporary file. Only the worker can publish it."""
    import pypdfium2 as pdfium
    from pypdfium2 import raw

    from .making.common import look
    from .making.document import _Paper
    from .pdf_word_layout import Page

    try:
        with closing(pdfium.PdfDocument(src)) as pdf:
            if raw.FPDF_GetSecurityHandlerRevision(pdf) >= 0:
                raise CantDo(_LOCKED)
            if not len(pdf):
                raise CantDo("That PDF has no pages")
            report = dict(pages=len(pdf), signed=raw.FPDF_GetSignatureCount(pdf) > 0, ocr=[], pictures_only=[], unread=[], empty=[], missing=[])
            paper = _Paper(look("graphite"), False, "A4", [])
            for i in range(len(pdf)):
                if i:
                    paper.doc.add_page_break()
                with closing(pdf[i]) as page:
                    blocks = Page(page).blocks(i + 1, report)
                    _write(paper, blocks)
            if len(report["empty"]) == len(pdf):
                raise CantDo("Every page came out empty, so I didn't save a Word file")
            paper.doc.save(part)
            return report
    except pdfium.PdfiumError as e:
        if getattr(e, "err_code", None) == raw.FPDF_ERR_PASSWORD or "password" in str(e).lower():
            raise CantDo(_LOCKED) from None
        raise CantDo("I couldn't read that PDF. It may be damaged") from None
    except (CantDo, OSError, MemoryError):
        raise
    except Exception:
        # PDF diagnostics can contain private text.
        raise CantDo("I couldn't convert that PDF. It may be damaged or use an unsupported format") from None
