"""The open chapter. Only the reader supplies page or slide numbers, including for a scan."""
from __future__ import annotations

import re
import tempfile
from pathlib import Path

from . import screenshot_reader
from .actions import ActionError
from .card_sources import open_page
from .in_front import FOLDERS
from .making import sources
from .phone_files import private, sensitive_text
from .screen_share import _PRIVATE_WINDOW
from .secrets_out import without_secrets
from .selection import off_limits


def _file(path):
    if path.suffix.lower() not in sources.TEXT | sources.PHOTOS | {sources.WORD, sources.SLIDES, sources.PDF}:
        raise ActionError("Choose a PDF, Word document, presentation, text file or a scan.")
    if (str(path).startswith(("//", "\\\\")) or private(path.name) or not path.is_file()
            or path.resolve() != path.absolute() or sensitive_text(path)):
        raise ActionError("Choose a local document without private details.")
    with tempfile.TemporaryDirectory(prefix="jarvis-words-") as folder:
        source = sources.read([path], Path(folder), all_scans=True)[0]
        if source.why:
            raise ActionError("I couldn't read that file. Try a saved copy with selectable text.")
        parts = dict(source.parts)
        partial = bool(source.cut)
        for shot in source.pictures:
            # The worker names each rendering by its actual page, even for mixed PDFs.
            page = re.fullmatch(r"\d+ (page \d+)\.jpg", shot.name)
            place = page[1] if page else "Scan"
            try:
                words = screenshot_reader.read(shot.read_bytes()).strip()
            except Exception:  # No system reader, missing language, or a damaged image.
                words = ""
            if words:
                parts[place] = (parts.get(place, "") + "\n" + words).strip()
            else:
                partial = True
        if not parts:
            raise ActionError("The text reader couldn't read that scan. Try a clearer copy.")
        if source.pictures and path.suffix.lower() == sources.PDF:
            parts = dict(sorted(parts.items(), key=lambda item: int(item[0].split()[-1])))
        return source.name, [(place or "Document", text) for place, text in parts.items()], partial


def _read(b, kind):
    if b.selection:
        desk = b.selection.desk
        _, title, program = desk.front()
        if off_limits(program) or _PRIVATE_WINDOW.search(title):
            raise ActionError("I leave that window alone.")
        if kind in ("auto", "selection") and program.lower() not in FOLDERS and (text := desk.selected().strip()):
            return "Highlighted text", [("Selection", text)], False
    if kind == "selection":
        raise ActionError("Highlight the text you want to use first.")
    if kind != "page":
        front = b.file_jobs.in_front if b.file_jobs else None
        if front:
            what, paths = front.look()
        else:
            what, paths = "files", b._picked()
        if what == "files" and paths:
            if len(paths) != 1:
                raise ActionError("Open or select just one chapter.")
            path = Path(paths[0])
            if path.suffix.lower() in (sources.WORD, sources.SLIDES) and b.file_jobs and b.file_jobs.unsaved(str(path)):
                raise ActionError("Save your changes first so I can use the current version.")
            return _file(path)
        if kind == "file":
            raise ActionError("Open or select the saved document first.")
    page = b.ask_page
    if not page or not page.browser_first():
        raise ActionError("Highlight some text, open a web page or select one document first.")
    found, problem, cut = open_page(page, whole=True)
    if problem or not page.browser_first():
        raise ActionError(problem or "Keep the same page in front and try again.")
    name, text = found[0]
    return name, [("Web page", text)], cut


def chapter(b, kind):
    name, parts, partial = _read(b, kind)
    if not any(words.strip() for _, words in parts):
        raise ActionError("I couldn't find any readable text there.")
    if without_secrets(name) != name or any(without_secrets(text) != text for _, text in parts):
        raise ActionError("That material may contain a secret. Choose another passage.")
    return " ".join(name.split())[:120], parts, partial
