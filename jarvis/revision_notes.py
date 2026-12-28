"""Finding the passages on a topic in the user's own revision notes, for the quiz.

Reads Markdown, text and Word files under the folders set in config.yaml (an Obsidian vault works). Only
reads: nothing in there is ever changed. A folder or file name counts too, so "chemistry" finds everything
in Chemistry/ even where the word itself is never written.
"""
from __future__ import annotations

import os
import random
import re
import time
import zipfile
from pathlib import Path
from xml.etree import ElementTree

from .vault_index import plain, word_part

KINDS = {".md", ".txt", ".docx"}
MAX_FILES, MAX_BYTES, MAX_SECONDS = 5000, 3_000_000, 8.0
PASSAGE, PASSAGES = 1200, 9  # characters in each, and how many go to the model

_COMMON = set("""a an and are about ask at be can could couple do drill easy few fire five for from general get give hard harder have hey
i in is it jarvis just last let like long make me more my new now of on one our own please questions question quick quiz quizzes round same
short some start ten test that the them then this three throw time to topic topics two up us vault want weak what with would you your
another again notes note other hl sl ib level higher standard paper exam exams tomorrow today revision revise subject chapter unit
""".split())


def _words(request: str) -> list[str]:
    said = [w for w in re.findall(r"[^\W\d_]+", request.lower().replace("’", "'")) if len(w) > 2 and w not in _COMMON]
    return list(dict.fromkeys(w[:-1] if w.endswith("s") and len(w) > 4 else w for w in said))


def _read(path: Path) -> str:
    if path.suffix.lower() == ".docx":
        with zipfile.ZipFile(path) as z:
            info = z.getinfo(word_part(z))
            if info.file_size > 10 * MAX_BYTES:
                return ""
            root = ElementTree.fromstring(z.read(info))
        w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        return "\n".join("".join(t.text or "" for t in p.iter(f"{w}t")) for p in root.iter(f"{w}p"))
    text = plain(path)
    text = re.sub(r"\A---\n.*?\n---\n", "", text, flags=re.DOTALL)      # Obsidian's properties
    text = re.sub(r"!\[\[[^\]]*\]\]|!\[[^\]]*\]\([^)]*\)", "", text)     # pictures
    return re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", text)        # links


def _passages(text: str) -> list[str]:
    """Cut at blank lines and headings into pieces of about PASSAGE characters."""
    out, piece = [], ""
    for para in re.split(r"\n\s*\n|\n(?=#)", text):
        para = para.strip()
        if piece and len(piece) + len(para) > PASSAGE:
            out.append(piece)
            piece = ""
        piece = f"{piece}\n{para}".strip()
        while len(piece) > PASSAGE * 1.5:
            out.append(piece[:PASSAGE])
            piece = piece[PASSAGE:]
    return [p for p in [*out, piece] if len(p) > 60]


class RevisionNotes:
    def __init__(self, folders=(), library=None):
        """library is the index of the same notes (vault_index.py), used once it is complete: far quicker, and all of them."""
        self.folders = [Path(f) for f in folders]
        self.library = library
        self._read: dict[Path, tuple[float, list[str]]] = {}  # file -> when it was changed, its passages

    def _files(self):
        n = 0
        for folder in self.folders:
            for at, dirs, names in os.walk(folder):
                dirs[:] = sorted(d for d in dirs if not d.startswith((".", "_", "$")))
                for name in sorted(names):
                    p = Path(at, name)
                    if p.suffix.lower() in KINDS and not name.startswith((".", "~$")):
                        yield p, str(p.relative_to(folder))
                        n += 1
                        if n >= MAX_FILES:
                            return

    def _of(self, path: Path) -> list[str]:
        try:
            info = path.stat()
            if info.st_size > MAX_BYTES:
                return []
            kept = self._read.get(path)
            if not kept or kept[0] != info.st_mtime:
                kept = self._read[path] = (info.st_mtime, _passages(_read(path)))
            return kept[1]
        except (OSError, ValueError, KeyError, zipfile.BadZipFile, ElementTree.ParseError):
            return []

    def find_each(self, requests: list[str], n: int) -> str:
        """Up to n passages on each of several things. Without the index only the first is looked for, since each takes seconds."""
        if not (self.library and self.library.ready):
            return self.find(requests[0]) if requests else ""
        return "\n\n".join(dict.fromkeys(p for r in requests for p in self._indexed(r, n)))

    def _indexed(self, request: str, most: int = PASSAGES) -> list[str]:
        found = [p for p in self.library.search(request, n=PASSAGES * 3, per_file=5) if p.cover > 0.6]
        # The best matches, but not always the same ones: a different few each time.
        pool = [p for p in found if p.score >= found[0].score / 4]
        chosen = random.sample(pool, min(most, len(pool)))
        return [f"[{p.vault}: {p.title}]\n{p.text}" for p in chosen]

    def find(self, request: str) -> str:
        """Passages about what was asked for, each with its file's name. "" if there are none."""
        if self.library and self.library.ready:
            return "\n\n".join(self._indexed(request))
        return "\n\n".join(f"[{name}]\n{passage}" for name, passage in self.from_folders(request))

    def from_folders(self, request: str) -> list[tuple[str, str]]:
        """Keep file names apart from the text so a heading in a note can't become a source."""
        words = [re.compile(rf"(?<![^\W_]){re.escape(w)}", re.IGNORECASE) for w in _words(request)]
        if not words or not self.folders:
            return []
        found, stop = [], time.time() + MAX_SECONDS
        for path, name in self._files():
            if time.time() > stop:
                print("(your notes folder is large, so only part of it was read this time)")
                break
            named = [bool(w.search(name)) for w in words]
            for passage in self._of(path):
                inside = [bool(w.search(passage)) for w in words]
                hits = sum(a or b for a, b in zip(named, inside))
                if hits:
                    found.append((hits, sum(inside), name, passage))
        if not found:
            return []
        # The best matches, but not always the same ones: a different few each time.
        most = max(f[0] for f in found)
        best = [f for f in found if f[0] == most]
        random.shuffle(best)
        best.sort(key=lambda f: -f[1])
        pool = best[:PASSAGES * 3]
        chosen = random.sample(pool, min(PASSAGES, len(pool)))
        return [(name, passage) for _, _, name, passage in chosen]
