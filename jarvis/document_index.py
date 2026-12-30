"""Searchable text of ordinary documents. The worker is only started after a yes."""
from __future__ import annotations

import json
import os
import re
import sqlite3
import stat
import sys
import time
from contextlib import closing
from pathlib import Path

from . import arabic_names, files, vault_index
from .downloads_fs import protected
from .making import sources
from .secrets_out import without_secrets

KINDS = sources.KINDS - sources.PHOTOS
CODE = files._CODE | {".svn", ".hg", "go.mod", "pom.xml", "setup.py", "requirements.txt", "composer.json", ".obsidian"}


def stamp(path):
    from .phone_files import private

    if private(path.name) or path.resolve() != path.absolute():
        return None
    st = path.lstat()
    if (path.suffix.lower() in KINDS and stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and 0 < st.st_size <= sources.MAX_DOCUMENT
            and not protected(path.name, st)):
        return st.st_size, st.st_mtime


def documents(roots, excluded):
    seen = set()
    for root in roots:
        if root.drive.startswith("\\\\"):
            continue
        try:
            if protected(root.name, root.lstat()):
                continue
        except OSError:
            continue
        for here, dirs, names in os.walk(root):
            at = Path(here)
            try:
                skip = at in seen or any(at.is_relative_to(folder) for folder in excluded) or protected(at.name, at.lstat())
                markers = CODE.intersection(n.lower() for n in dirs + names)
                if skip or markers and (at != root or markers & {".git", ".obsidian", ".svn", ".hg"}):
                    dirs.clear()
                    continue
                seen.add(at)
            except OSError:
                dirs.clear()
                continue
            children = []
            for name in dirs:
                if name.lower() in files._JUNK or name == files.BACKUP_FOLDER or files.IS_MAC and files._of_a_mac(str(at / name), name):
                    continue
                try:
                    if not protected(name, (at / name).lstat()):
                        children.append(name)
                except OSError:
                    pass
            dirs[:] = children
            for name in names:
                path = at / name
                if path.suffix.lower() not in KINDS or files._PASSING.search(name):
                    continue
                try:
                    if mark := stamp(path):
                        yield path, mark
                except OSError:
                    pass


class Documents(vault_index.Library):
    def __init__(self, path, folders, excluded=()):
        self.excluded = list(map(Path, excluded))
        super().__init__(path, folders, me=json.dumps(sorted(map(str, self.excluded))))

    def _identity(self):
        # Rebuild indexes made before plain text credential exports were excluded.
        return "documents-v2:" + super()._identity()

    def _command(self):
        return [sys.executable, "-m", "jarvis.document_index", str(self.path), self.me, *map(str, self.given)]

    def stop(self):
        with self._lock:
            self._closed = True
            if self._worker and self._worker.poll() is None:
                self._worker.terminate()
                self._worker.wait(10)

    def update(self):
        with closing(self._open(write=True)) as db:
            left = {p: (s, t) for p, s, t in db.execute("SELECT path, size, changed FROM files")}
            for path, mark in documents(self.given, self.excluded):
                if left.pop(str(path), None) == mark:
                    continue
                try:
                    if stamp(path) != mark:
                        continue
                    # A crashed PDF reader shouldn't stop every subsequent pass at the very same file.
                    if path.suffix.lower() == ".pdf":
                        self._put(db, path, *mark, "", "own", [])
                    from .phone_files import sensitive_text
                    if sensitive_text(path):
                        self._put(db, path, *mark, "", "own", [])
                        continue
                    source = sources.one(path, None)
                    parts = [(without_secrets(place), without_secrets(text)) for place, text in source.parts]
                    pieces = vault_index.passages(parts, minimum=1) if not source.why else []
                    if stamp(path) == mark:
                        self._put(db, path, *mark, "", "own", pieces, keep_copies=True)
                except OSError:
                    continue
            for gone in left:
                self._drop(db, gone)
            db.execute("INSERT OR REPLACE INTO about VALUES ('complete', ?)", (str(time.time()),))

    def matching(self, topic, title="", kinds=KINDS):
        # The topic must occur in the passage itself. A matching filename alone proves nothing.
        words = vault_index.words_of(topic)
        if not words:
            words = re.findall(r"[^\W_]+", arabic_names.spelling(topic).lower())
        if not words:
            return []
        query = [f'{{body variants}}:"{arabic_names.key(w)}"' for w in words] + [f'"{arabic_names.key(w)}"' for w in vault_index.words_of(title)]
        found = []
        try:
            with closing(self._open()) as db:
                if db.execute("SELECT value FROM about WHERE name='made for'").fetchone() != (self._identity(),):
                    return []
                rows = db.execute(
                    "SELECT path, size, changed, body FROM words JOIN spans ON spans.id=words.rowid "
                    "JOIN files ON files.id=spans.file WHERE words MATCH ? ORDER BY bm25(words, 5, 1, 1) LIMIT 30",
                    (" AND ".join(query),))
                for name, size, changed, body in rows:
                    path = Path(name)
                    if path.suffix.lower() not in kinds:
                        continue
                    try:
                        if stamp(path) == (size, changed) and any(path.is_relative_to(root) for root in self.given):
                            found.append((path, body))
                    except OSError:
                        continue
                    if len(found) == 6:
                        break
        except sqlite3.Error:
            return []
        return found


if __name__ == "__main__":
    if hasattr(os, "nice"):
        os.nice(10)
    Documents(Path(sys.argv[1]), sys.argv[3:], json.loads(sys.argv[2])).update()
