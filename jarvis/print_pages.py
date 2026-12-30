"""Prepare exactly the pages to print, before asking or touching the queue.

The worker in file_work.py keeps PDFium away from the other threads. Only the PDF,
its length and a privacy flag come back. No document text reaches a prompt.
"""
from __future__ import annotations

import hashlib
import html
import re
import shutil
import tempfile
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from .file_work import PICTURES, SHEETS, SLIDES, WORD, CantDo
from .phone_files import private, stamp
from .tab_plan import sensitive_title

TEXT = {".txt", ".md", ".csv", ".tsv", ".log"}
KINDS = {".pdf"} | PICTURES | SHEETS | SLIDES | WORD | TEXT
_PRIVATE = re.compile(r"\b(?:private|confidential|medical|prescription|diagnosis|health|bank(?:ing)?|statements?|accounts?|payslips?|payroll|salary|tax|passport|id card|national id|credit card|passwords?|secrets?|diary|transcript|grades?|report card|personal|invoice|insurance)\b|[\w.+-]+@[\w.-]+\.\w+|(?:\d[ -]?){10,}", re.I)


def sensitive(text):
    return sensitive_title(text) or bool(_PRIVATE.search(text.replace("_", " ")))


def clean_page(text: str, title: str, out: Path):
    """Print only escaped text from the open tab or a text file. No active HTML, URLs, or new visit."""
    from .paper import make_pdf

    def label(line):
        # In an Arabic paragraph, keep a Latin label and its number together inside the brackets.
        return re.sub(r"(?<=[(\[])([A-Za-z][A-Za-z .#_-]*\d+)(?=[)\]])",
                      r'<bdi dir="ltr">\1</bdi>', html.escape(line))

    source = out.with_suffix(".html")
    source.write_text(
        '<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'">'
        '<style>@page{size:A4;margin:18mm}body{font:12pt/1.45 sans-serif;overflow-wrap:anywhere;white-space:pre-wrap;unicode-bidi:plaintext}'
        'h1{font-size:17pt}div{unicode-bidi:plaintext}</style><body>'
        + (f'<h1 dir="auto">{label(title)}</h1>' if title else "")
        + f'<div dir="auto">{label(text)}</div>', encoding="utf-8")
    try:
        make_pdf(source, out)
    except Exception as e:
        raise CantDo("I need Chrome or Edge to make a clean PDF, and couldn't make one here") from e


def for_print(src: Path, dst: Path, first: int, last: int | None):
    """In the isolated file worker. Check protection before extracting any page."""
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw
    from .file_work import _open, _picture_pdf, office_pdf

    ext, source = src.suffix.lower(), src
    if ext in WORD | SLIDES | SHEETS:
        if ext in {".docx", ".docm", ".pptx", ".pptm", ".xlsx", ".xlsm", ".xlsb"}:
            with src.open("rb") as f:
                if f.read(8) == bytes.fromhex("d0 cf 11 e0 a1 b1 1a e1"):  # encrypted OOXML is wrapped in an OLE container
                    raise CantDo("That Office file looks protected. I haven't printed it")
        source = src.with_suffix(".pdf")
        office_pdf(src, source, ext in SLIDES)
    elif ext in PICTURES:
        source = _picture_pdf(src)
    elif ext in TEXT:
        source = src.with_suffix(".pdf")
        try:
            data = src.read_bytes()
            text = data.decode("utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig")
        except UnicodeError as e:
            raise CantDo("I couldn't read that text file. Save it as UTF-8 first") from e
        clean_page(text, "", source)
    elif ext != ".pdf":
        raise CantDo("I can't print that kind of file")
    with closing(_open(source, "That PDF")) as doc:
        if raw.FPDF_GetSecurityHandlerRevision(doc) >= 0:
            raise CantDo("That PDF is protected. I haven't printed it")
        count = len(doc)
        if not count or first > count or (last or 0) > count:
            raise CantDo(f"That file has only {count} page{'s' if count != 1 else ''}. That range goes past the end")
        pages = range(first - 1, last or count)
        if doc.get_formtype():
            doc.init_forms()
        personal = False
        for i in pages:
            with closing(doc[i]) as page:
                if doc.get_formtype():
                    page.flatten()
                if not personal:
                    try:
                        with closing(page.get_textpage()) as content:
                            personal = sensitive(content.get_text_bounded())
                    except Exception:
                        personal = True
        with closing(pdfium.PdfDocument.new()) as out:
            out.import_pages(doc, list(pages))
            out.save(str(dst))
        return {"pages": len(pages), "private": personal}


def digest(path: Path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").digest()


@dataclass(frozen=True)
class Document:
    pdf: bytes
    pages: int
    personal: bool
    original: Path | None
    version: object
    fingerprint: bytes

    def unchanged(self):
        if not self.original:
            return True
        try:
            return stamp(self.original.stat()) == self.version and digest(self.original) == self.fingerprint
        except OSError:
            return False


def prepare(request, path: Path | None, *, web=None) -> Document:
    from .file_jobs import WAIT, run_work

    with tempfile.TemporaryDirectory() as folder:
        out, version = Path(folder, "ready.pdf"), None
        if path:
            if not path.is_file() or path.suffix.lower() not in KINDS:
                raise CantDo("I need a PDF, Office file, picture or text file")
            version = stamp(path.stat())
            src = Path(folder, "document" + path.suffix.lower())
            shutil.copyfile(path, src)
            personal = private(path.name) or sensitive(path.name)
        else:
            title, lines, cut = web
            if cut or not any(line.shown and line.text.strip() for line in lines):
                raise CantDo("I couldn't read the whole web page. Save it as a PDF first")
            src = Path(folder, "page.pdf")
            body = "\n\n".join(line.text for line in lines if line.shown)
            clean_page(body, title, src)
            personal = sensitive(title) or sensitive(body)
        # Browser-generated PDF metadata can change even on a second rendering of the same tab.
        fingerprint = digest(src) if path else hashlib.sha256(body.encode()).digest()
        result = run_work({"job": "for_print", "files": [str(src)], "to": str(out), "first": request.first, "last": request.last}, WAIT)
        if "error" in result:
            raise CantDo(result["error"])
        return Document(out.read_bytes(), result["pages"], personal or result["private"], path, version, fingerprint)
