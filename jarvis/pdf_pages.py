"""Make new PDFs in file_work's process. Only this process sees the password or the contents."""
from __future__ import annotations

import sys
import tempfile
import unicodedata
from pathlib import Path

from . import file_io
from .file_work import CantDo, publish
from .pdf_work import identity, signed
from .other_computer import _free, safe_name


def _box(prompt: str) -> str:
    """A masked local field. No command line, clipboard, conversation or worker message for its contents."""
    try:
        if sys.platform == "darwin":
            import AppKit as K

            app = K.NSApplication.sharedApplication()
            app.setActivationPolicy_(K.NSApplicationActivationPolicyAccessory)
            alert = K.NSAlert.alloc().init()
            alert.setMessageText_("Jarvis – PDF password")
            alert.setInformativeText_(prompt)
            field = K.NSSecureTextField.alloc().initWithFrame_(((0, 0), (320, 26)))
            alert.setAccessoryView_(field)
            alert.window().setInitialFirstResponder_(field)
            alert.addButtonWithTitle_("OK")
            alert.addButtonWithTitle_("Cancel")
            app.activateIgnoringOtherApps_(True)
            return str(field.stringValue()) if alert.runModal() == K.NSAlertFirstButtonReturn else ""

        from tkinter import Tk, simpledialog

        root = Tk()
        try:
            root.withdraw()
            return simpledialog.askstring("Jarvis – PDF password", prompt, parent=root, show="*") or ""
        finally:
            root.destroy()
    except Exception:
        raise CantDo("I couldn't open a private password box on this computer") from None


def _password(new: bool) -> str:
    value = _box("Type a new password for the copy. I can't recover it if you lose it." if new else "Type the current password to unlock the copy.")
    if not value or not value.strip():
        raise CantDo("No password entered, so I've left it")
    if new:
        # PDF AES-256 would silently truncate a longer password.
        normal = unicodedata.normalize("NFKC", value)
        if not normal.isprintable() or len(normal.encode("utf-8")) > 127:
            raise CantDo("Use a password of at most 127 bytes with printable characters")
        if value != _box("Type the new password again."):
            raise CantDo("Those passwords didn't match, so I've left it")
    return value


def _signed(reader) -> bool:
    root = reader.root_object
    form = root.get("/AcroForm")
    if root.get("/Perms") or form and int(form.get_object().get("/SigFlags", 0)) & 1:
        return True
    return signed(reader)


def _parts(change: str, count: int):
    """(name, zero-based page positions, what to say). Page numbers always count from the front."""
    if not count:
        raise CantDo("There are no pages in that PDF")

    def position(word):
        n = count if word == "last" else int(word)
        if not 1 <= n <= count:
            raise CantDo(f"That PDF has {count} page{'s' * (count != 1)}. Count from 1. There isn't a page {n}")
        return n

    action, *words = change.split()
    pages = range(count)
    if action == "split":
        step = int(words[0])
        if step < 1:
            raise CantDo("I need at least one page per file")
        for start in range(0, count, step):
            group = pages[start:start + step]
            yield _label(start + 1, group.stop), group, f"I split it every {step} page{'s' * (step != 1)}"
        return
    if action == "stamp":
        kind, which = words[:2]
        if kind not in ("draft", "draft-ar", "footer", "numbers", "numbers-ar"):
            raise CantDo("I didn't understand that PDF stamp")
        if which in ("odd", "even"):
            pages = pages[int(which == "even")::2]
        else:
            selected = set()
            for group in which.split(","):
                start, _, stop = group.partition("-")
                first = position(start)
                last = position(stop) if stop else first
                if first > last:
                    raise CantDo("Give me the lower page number first")
                selected.update(range(first - 1, last))
            pages = sorted(selected)
        if not pages:
            raise CantDo("There are no matching pages in that PDF")
        name = "numbered" if kind.startswith("numbers") else "stamped"
        said = f"I {name} {len(pages)} page{'s' * (len(pages) != 1)}"
    elif action in ("lock", "unlock"):
        name, said = ("protected", "I put an AES-256 password on the copy") if action == "lock" else ("unlocked", "I took the password off the copy")
    elif action in ("odd", "even"):
        pages = pages[int(action == "even")::2]
        name, said = f"{action} pages", f"I kept just the {action} pages"
    else:
        n = position(words[0])
        if action in ("keep", "omit"):
            end = position(words[-1])
            if n > end:
                raise CantDo("Give me the lower page number first")
            label = _label(n, end)
            if action == "keep":
                pages, name, said = pages[n - 1:end], label, f"I kept just {label}"
            else:
                pages = [*pages[:n - 1], *pages[end:]]
                name, said = f"without {label}", f"I left out {label}"
        elif action == "first":
            pages = [n - 1, *pages[:n - 1], *pages[n:]]
            name, said = f"page {n} first", f"I put page {n} first"
        elif action == "turn":
            way = {"90": "90 degrees clockwise", "-90": "90 degrees anticlockwise", "180": "180 degrees"}[words[1]]
            name, said = f"page {n} turned", f"I turned page {n} {way}"
        else:
            raise CantDo("I didn't understand that change to the PDF")
    if not pages:
        raise CantDo("That would leave no pages, so I haven't made a copy")
    yield name, pages, said


def _label(first, last):
    return f"page {first}" if first == last else f"pages {first} to {last}"


def _write(reader, change, pages, part):
    from pypdf import PdfWriter

    if change in ("lock", "unlock") or change.startswith(("turn ", "stamp ")):
        writer = PdfWriter(clone_from=reader)
        if change.startswith("stamp "):
            from .pdf_stamps import stamp

            stamp(reader, writer, change, pages)
        elif change == "lock":
            writer.encrypt(_password(True), algorithm="AES-256")
        elif change.startswith("turn "):
            _, page, degrees = change.split()
            writer.pages[-1 if page == "last" else int(page) - 1].rotate(int(degrees))
    else:
        writer = PdfWriter()
        # append remaps bookmarks, links and form widgets to their new page positions.
        writer.append(reader, pages=list(pages))
    with part.open("xb") as f:
        writer.write(f)


def make(src: Path, change: str, agreed: bool, expected=None) -> dict:
    """Stage the whole split first. Publish only complete files, without replacing any name."""
    from pypdf import PdfReader

    try:
        before = identity(file_io.ready(src))
        if expected is not None and before != expected:
            raise file_io.Problem("changed")
        reader = PdfReader(src)
        stamping = change.startswith("stamp ")
        if reader.is_encrypted:
            if stamping:
                raise CantDo("That PDF is locked, so I've left it alone")
            if change != "unlock":
                raise CantDo("That PDF is locked. Ask me to take the password off a copy first")
            if not reader.decrypt(_password(False)):
                raise CantDo("That password didn't open the PDF. I can't recover a lost password")
        elif change == "unlock":
            raise CantDo("That PDF has no password to take off")
        signed = _signed(reader)
        if stamping:
            from .pdf_work import signed as has_signature

            if signed or has_signature(reader, check_widgets=True):
                raise CantDo("That PDF is signed. A stamp would break the signature, so I've left it alone")
        if signed and not agreed:
            return {"confirm_signature": True}
        count = len(reader.pages)
        copies, ready, trouble = [], [], ""
        with tempfile.TemporaryDirectory(dir=src.parent, prefix=".jarvis-") as folder:
            for label, pages, said in _parts(change, count):
                if change.startswith("stamp footer ") and len(change.split()) == 3:
                    return {"need_name": True}
                part = Path(folder) / f"{len(ready)}.pdf"
                _write(reader, change, pages, part)
                name = safe_name(f"{src.stem[:100]} ({label}).pdf")
                ready.append((part, name, count if stamping else len(pages), part.stat().st_size))
            if identity(src) != before:
                raise file_io.Problem("changed")
            for part, name, n, size in ready:
                try:
                    dst = _free(src.parent, name)
                    publish(part, dst)
                except (OSError, CantDo) as e:
                    if isinstance(e, CantDo):
                        trouble = "Someone saved a file with the same name."
                    else:
                        trouble = file_io.message(e, "I couldn't save the next file in that folder.")
                    if not copies:
                        raise CantDo(trouble) from None
                    break
                copies.append({"name": dst.name, "pages": n, "size": size})
        return {"copies": copies, "total": len(ready), "did": said, "signed": signed, "trouble": trouble}
    except (CantDo, MemoryError):
        raise
    except OSError as e:
        if file_io.reason(e) == "locked":
            raise CantDo("The PDF is locked, so close it in Acrobat.") from None
        raise CantDo(file_io.message(e)) from None
    except Exception:
        # Neither PDF strings nor details of a password error belong in the log.
        raise CantDo("I couldn't read or save that PDF. It may be damaged or use an unsupported format") from None
