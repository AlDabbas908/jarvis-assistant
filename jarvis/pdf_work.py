"""PDF work in the file worker. Paths come from FileJobs, never from a PDF or a model."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from . import file_io
from .downloads_fs import stamp
from .file_work import CantDo


def identity(path):
    """Recognise only the very same file at the same location, without keeping its name in the history."""
    return hashlib.sha256(json.dumps([os.path.normcase(str(path)), stamp(path)]).encode()).hexdigest()


def signed(reader, *, check_widgets=False):
    if reader.root_object.get("/Perms"):
        return True
    # get_fields indexes by name, but a signed field can be nameless.
    form = reader.root_object.get("/AcroForm")
    stack = list(form.get_object().get("/Fields") or []) if form else []
    if check_widgets:
        # A widget can survive a damaged or missing field index. Check every page, even unstamped ones.
        stack.extend(ref for page in reader.pages for ref in page.annotations or ())
    seen = set()
    while stack:
        field = stack.pop().get_object()
        if id(field) in seen:
            continue
        seen.add(id(field))
        if field.get("/FT") == "/Sig" and field.get("/V"):
            return True
        if check_widgets:
            value = field.get("/V")
            if value is not None:
                value = value.get_object()
                if isinstance(value, dict) and (value.get("/Type") in ("/Sig", "/DocTimeStamp") or "/ByteRange" in value):
                    return True
            if field.get("/Parent"):
                stack.append(field.get("/Parent"))
        stack.extend(field.get("/Kids") or [])
    return False


def save(dst, write, expected=""):
    """Publish complete files only. Only a known, unchanged working copy can be replaced."""
    with file_io.staged(dst, replace=bool(expected)) as part:
        with part.open("wb") as out:
            write(out)
        if expected and identity(dst) != expected:
            raise CantDo("The copy changed while I was working, so I left it alone")


def work(job):
    from pypdf import PdfReader

    try:
        src = file_io.ready(job["src"])
        if identity(src) != job["expected"]:
            raise CantDo("That PDF changed, so I left it alone")
        reader = PdfReader(src)
        if reader.is_encrypted:
            raise CantDo("That PDF is locked. I've left it alone")
        if not len(reader.pages):
            raise CantDo("That PDF has no pages")
        from .pdf_marks import mark

        return mark(reader, src, job, {"signed": signed(reader)})
    except CantDo as e:
        return {"error": str(e)}
    except OSError as e:
        return {"error": file_io.message(e)}
    except Exception:
        return {"error": "I couldn't read that PDF. It may be damaged"}
