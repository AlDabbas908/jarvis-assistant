"""The saved list and the exact Word letter being reviewed. No model or spreadsheet automation."""
from __future__ import annotations

import csv
import io
import re
import tempfile
import unicodedata
from collections import defaultdict
from difflib import SequenceMatcher
from pathlib import Path

from . import arabic_names, downloads_fs, file_io, file_work, version_fs as fs
from .actions.pc import ActionError
from .closed_box import file_name, safe_to_read
from .letter_template import Letter
from .making import sources
from .making.common import clean
from .making.write import free

MAX_ROWS = 500
_CHANGED = "The letter or list changed. Ask again so I can show you the new first copy."


def _key(name):
    return re.sub(r"[\s_-]+", "", arabic_names.spelling(unicodedata.normalize("NFC", name)).casefold())


def _rows(stream, csv_file):
    if csv_file:
        text = sources.decode(stream.read())
        rows = csv.reader(io.StringIO(text, newline=""), delimiter=sources.delimiter(text), strict=True)
    else:
        try:
            _, rows = next(sources.workbook_rows(stream, readings=True))
        except (ValueError, StopIteration):
            raise ActionError("Use a visible Excel sheet with plain values. Save formula results as values first.") from None
        if len(rows) >= sources.MOST_ROWS:
            raise ActionError("The sheet is too long. Save the list separately first.")
    head, body = [], []
    for n, row in enumerate(rows, 1):
        if not row:
            continue  # a gap between records, not a record of empty cells
        if not head:
            head = [clean(h).strip() for h in row]
            if not any(head) or len(head) > 400:
                raise ActionError("Give the first row column headings, up to 400 columns.")
            continue
        if len(row) > len(head) and any(row[len(head):]):
            raise ActionError(f"Row {n} has more values than headings. Check the list first.")
        if len(body) >= MAX_ROWS:
            raise ActionError(f"Use up to {MAX_ROWS} rows at a time. I haven't left any out or made any copies.")
        cells = [clean(c.replace("\r\n", "\n").replace("\r", "\n")) if c.strip() else "" for c in row[:len(head)]]
        body.append((n, cells + [""] * (len(head) - len(cells))))
    if not body:
        raise ActionError("I need headings and at least one row under them.")
    return head, body


def _similar(a, b):
    # Only for deciding when to ask. A near match never supplies a value.
    return len(a) > 1 and len(b) > 1 and (a in b or b in a or SequenceMatcher(None, a[:100], b[:100]).ratio() >= .72)


def _write(folder, key, name, data):
    if fs.folder_key(folder) != key:
        raise OSError("folder changed")
    with downloads_fs.guard(folder, key) as fd:
        if fd is None:
            file_io.write(folder / name, data)
        else:
            file_io.write_in(fd, name, data)


def _pdf(data):
    # Only the approved bytes go to Office. A swapped output file cannot become the input.
    with tempfile.TemporaryDirectory() as scratch:
        src = Path(scratch) / "Letter.docx"
        dst = src.with_suffix(".pdf")
        file_io.write(src, data)
        file_work.office_pdf(src, dst, slides=False)
        return dst.read_bytes()


class Batch:
    def __init__(self, letter, table, pdf=False):
        self.path, self.pdf, self.first = letter, pdf, None
        self.stamps = {p: fs.mark(p) for p in (letter, table)}
        for p, mark in self.stamps.items():
            if safe_to_read(p):
                raise ActionError("Use a readable local letter and list, each under 40 MB.")
            with fs.reading(p, mark, editing=True) as f:
                if p == letter:
                    self.letter = Letter(f)
                else:
                    self.head, self.rows = _rows(f, p.suffix.lower() == ".csv")

        self.columns, self.unsure = {}, {}
        keys = [_key(h) for h in self.head]
        self.naming = next((i for i, h in enumerate(keys) if h in ("name", "fullname", "الاسم", "الاسمالكامل")), 0)
        for blank in self.letter.blanks:
            k = _key(blank)
            if k and keys.count(k) == 1:
                self.columns[blank] = keys.index(k)
            elif k and (k in keys or any(_similar(k, h) for h in keys)):
                self.unsure.setdefault(k, []).append(blank)
        if not self.columns and not self.unsure:
            # Even differently named headings may be what the user wants. Only they can say.
            for blank in self.letter.blanks:
                self.unsure.setdefault(_key(blank), []).append(blank)

    def issues(self):
        missing = [b for b in self.letter.blanks if b not in self.columns]
        empty, seen, duplicates = defaultdict(list), {}, []
        for n, cells in self.rows:
            for i, c in enumerate(cells):
                if not c:
                    empty[i].append(str(n))
            key = tuple(c.strip().casefold() for c in cells)
            if key in seen:
                duplicates.append(f"Row {n} repeats row {seen[key]}")
            else:
                seen[key] = n
        lines = ["No column for " + ", ".join(missing)] if missing else []
        lines += [f"Column {i + 1} has no heading" for i, h in enumerate(self.head) if not h]
        for i, ns in empty.items():
            heading = self.head[i] or f"column {i + 1}"
            lines.append(f"Empty {heading} in {'row' if len(ns) == 1 else 'rows'} " + ", ".join(ns))
        return lines + duplicates

    def _copy(self, cells, preview=False):
        return self.letter.fill({blank: cells[i] for blank, i in self.columns.items()}, preview=preview)

    def preview(self):
        self.first, text = self._copy(self.rows[0][1], preview=True)
        return text

    def save(self):
        if self.first is None or any(fs.mark(p) != stamp for p, stamp in self.stamps.items()):
            raise ActionError(_CHANGED)
        folder = free(self.path.parent, "Letters - " + file_name(self.path.stem, ""), "")
        folder.mkdir(mode=0o700)
        key = fs.folder_key(folder)
        made = pdfs = 0
        self.outputs = []
        for n, cells in self.rows:
            name = file_name(cells[self.naming] or cells[0], "")
            base = f"{n:03d} - {name}"
            try:
                data = self.first if not made else self._copy(cells)[0]
                _write(folder, key, base + ".docx", data)
                self.outputs.append(folder / (base + ".docx"))
            except Exception:
                break  # never overwrite or remove anything already there
            made += 1
            if self.pdf and pdfs == made - 1:
                try:
                    _write(folder, key, base + ".pdf", _pdf(data))
                    self.outputs.append(folder / (base + ".pdf"))
                    pdfs += 1
                except Exception:
                    pass  # don't keep launching a failing application for the rest of a long list
        return folder, made, pdfs
