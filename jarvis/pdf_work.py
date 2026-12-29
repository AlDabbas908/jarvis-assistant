"""PDF work in the file worker. Paths come from FileJobs, never from a PDF or a model."""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path

from .downloads_fs import stamp
from .file_work import CantDo, publish


def identity(path):
    """Recognise only the very same file at the same location, without keeping its name in the history."""
    return hashlib.sha256(json.dumps([os.path.normcase(str(path)), stamp(path)]).encode()).hexdigest()


def signed(reader):
    if reader.root_object.get("/Perms"):
        return True
    # get_fields indexes by name, but a signed field can be nameless.
    form = reader.root_object.get("/AcroForm")
    stack = list(form.get_object().get("/Fields") or []) if form else []
    seen = set()
    while stack:
        field = stack.pop().get_object()
        if id(field) in seen:
            continue
        seen.add(id(field))
        if field.get("/FT") == "/Sig" and field.get("/V"):
            return True
        stack.extend(field.get("/Kids") or [])
    return False


def save(dst, write, expected=""):
    """Publish complete files only. Only a known, unchanged working copy can be replaced."""
    part = None
    try:
        with tempfile.NamedTemporaryFile(dir=dst.parent, prefix=".jarvis-", suffix=".pdf", delete=False) as out:
            part = Path(out.name)
            write(out)
            out.flush()
            os.fsync(out.fileno())
        if expected:
            if identity(dst) != expected:
                raise CantDo("The copy changed while I was working, so I left it alone")
            part.replace(dst)
        else:
            publish(part, dst)
    finally:
        if part:
            part.unlink(missing_ok=True)


def work(job):
    from pypdf import PdfReader

    try:
        src = Path(job["src"])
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
    except PermissionError:
        return {"error": "I can't read or save that PDF. Close it if it's open and check the folder's permissions"}
    except OSError as e:
        return {"error": "The disk is full" if e.errno == 28 else "I couldn't read or save that PDF"}
    except Exception:
        return {"error": "I couldn't read that PDF. It may be damaged"}
