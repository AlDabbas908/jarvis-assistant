"""Two saved documents. Run in a disposable process so even a stuck PDF reader can be stopped.

Only the text that differs comes back through the pipe. No model, document automation or scratch copies.
"""
from __future__ import annotations

import io
import json
import re
import sys
import zipfile
from bisect import bisect_left
from collections import Counter, defaultdict, deque
from dataclasses import asdict, dataclass
from difflib import SequenceMatcher
from itertools import zip_longest
from pathlib import Path
from xml.etree import ElementTree as ET

from . import version_diff as versions, version_fs as fs
from .making import sources
from .wordfile import MAX_BYTES, word_part

KINDS = versions.TEXT | {".pdf"}
W = sources._W
_TRACKED = {W + t for t in ("ins", "del", "moveFrom", "moveTo", "rPrChange", "pPrChange", "tblPrChange", "cellDel", "cellIns")}
_SKIP = {W + t for t in ("del", "moveFrom", "instrText", "delText", "pPr", "rPr", "sdtPr")} | {"{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"}


class CannotRead(Exception):
    """Safe to say, with no path or error text."""


@dataclass(frozen=True)
class Passage:
    place: str
    text: str


@dataclass
class Document:
    parts: list[Passage]
    tracked: bool = False
    blank_pages: bool = False


def _word(data):
    """Read the accepted view. Don't put heading marks or made-up table separators in a quote."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        part = word_part(z)
        if z.getinfo(part).file_size > MAX_BYTES:
            raise CannotRead("That Word file is too large to compare.")
        root = ET.fromstring(z.read(part))
    body = root.find(W + "body")
    if body is None:
        raise CannotRead("I couldn't find the text in that Word file.")
    doc = Document([], tracked=any(e.tag in _TRACKED for e in body.iter()))
    # A deletion can surround whole paragraphs or be attached to a table row or a paragraph mark.
    join = {p for p in body.iter(W + "p") if p.find(f"{W}pPr/{W}rPr/{W}del") is not None}
    for parent in body.iter():
        for e in list(parent):
            removed_row = e.tag == W + "tr" and e.find(f"{W}trPr/{W}del") is not None
            removed_cell = e.tag == W + "tc" and e.find(f"{W}tcPr/{W}cellDel") is not None
            if e.tag in _SKIP or removed_row or removed_cell:
                parent.remove(e)

    def words(node):
        if node.tag in (W + "t", "{http://schemas.openxmlformats.org/officeDocument/2006/math}t"):
            return node.text or ""
        if node.tag in (W + "br", W + "cr", W + "tab"):
            return "\t" if node.tag == W + "tab" else "\n"
        return "".join(map(words, node))

    tables = {}
    for t, table in enumerate(body.iter(W + "tbl"), 1):
        for r, row in enumerate(table.findall(W + "tr"), 1):
            for c, cell in enumerate(row.findall(W + "tc"), 1):
                for p in cell.iter(W + "p"):
                    tables[p] = f"Table {t}, row {r}, column {c}"
    pending = ""
    for n, p in enumerate(body.iter(W + "p"), 1):
        if not pending:
            place = tables.get(p, f"Paragraph {n}")
        pending += words(p)
        if p not in join:
            if pending.strip():
                doc.parts.append(Passage(place, pending.strip()))
            pending = ""
    if pending.strip():
        doc.parts.append(Passage(place, pending.strip()))
    return doc


def _read(path, data):
    suffix = path.suffix.lower()
    if suffix in versions.WORD:
        return _word(data)
    if suffix == ".pdf":
        s = sources.Source(path)
        sources._pdf(s, None, 0, data=data)
        if s.cut:
            raise CannotRead("I can compare PDFs up to 600 pages. I didn't compare just part of one.")
        if not any(text.strip() for _, text in s.parts):
            raise CannotRead("That PDF looks like pictures only. I need a copy with selectable text.")
        return Document([Passage(f"{page.capitalize()}, line {n}", line.strip())
                         for page, text in s.parts for n, line in enumerate(text.splitlines(), 1) if line.strip()],
                        blank_pages=any(not text.strip() for _, text in s.parts))
    if suffix not in versions.TEXT:
        raise CannotRead("I can compare Word documents, PDFs and text files.")
    text = sources.decode(data)
    if "\x00" in text:
        raise CannotRead("That doesn't look like plain text.")
    return Document([Passage(f"Line {n}", line.strip()) for n, line in enumerate(text.splitlines(), 1) if line.strip()])


def _load(path):
    mark = fs.mark(path)
    if mark.size > sources.MAX_DOCUMENT or path.suffix.lower() not in versions.WORD | {".pdf"} and mark.size > versions.MAX:
        raise CannotRead("That file is too large to compare.")
    with fs.reading(path, mark, editing=True) as f:
        data = f.read(mark.size + 1)
        if len(data) != mark.size:
            raise CannotRead("A file changed as I read it. Please ask me again.")
    try:
        doc = _read(path, data)
    except CannotRead:
        raise
    except Exception:
        raise CannotRead("I couldn't read that file. It may be locked with a password or damaged.") from None
    if len(doc.parts) > 100_000 or sum(len(p.text) for p in doc.parts) > versions.MAX:
        raise CannotRead("There's too much text to compare safely.")
    return doc, data


# A date, amount, sign or currency can change even if all the digits stay the same.
_FIGURES = re.compile(r"[-+−]?\d+(?:[.,٫٬:/-]\d+)*|[%٪$£€¥]|\b(?:JD|JOD|USD|EUR|GBP|AED|dinars?|dollars?|pounds?|euros?)\b", re.I)
_DATES = re.compile(r"\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?|Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday|يناير|فبراير|مارس|أبريل|مايو|يونيو|يوليو|أغسطس|سبتمبر|أكتوبر|نوفمبر|ديسمبر)\b")
_NEGATIVE = re.compile(r"\b(?:not|never|no|cannot|without|except|unless|لا|لن|لم|ليس|غير)\b|n['’]t\b", re.I)
_TOKEN = re.compile(r"\d+(?:[.,٫٬:/-]\d+)*|[^\W\d]+|[^\s]", re.UNICODE)


@dataclass(frozen=True)
class Change:
    kind: str
    old_at: str
    new_at: str
    old: str
    new: str
    priority: int

    def checked(self, before, after):
        """Check each quote in its own source passage, including one-sided additions and removals."""
        return all((quote and quote in part.text) if part else not quote for quote, part in ((self.old, before), (self.new, after)))


def _priority(a, b):
    if any(pattern.findall(a) != pattern.findall(b) for pattern in (_FIGURES, _DATES)):
        return 0
    if _NEGATIVE.findall(a) != _NEGATIVE.findall(b):
        return 1
    return 2


def _key(text):
    return "".join(text.split())


def _spans(a, b):
    """Group neighbouring word edits. Always trim equal ends, even for thousands of identical words."""
    left, right = [list(_TOKEN.finditer(x)) for x in (a, b)]
    x, y = [[m[0] for m in side] for side in (left, right)]
    start, n, m = 0, len(x), len(y)
    while start < min(n, m) and x[start] == y[start]:
        start += 1
    while min(n, m) > start and x[n - 1] == y[m - 1]:
        n, m = n - 1, m - 1
    if start == n == m:
        return
    # Bound quadratic work on repetitive passages. A coarse block still includes every changed word.
    if (n - start) * (m - start) > 4_000_000:
        blocks = []
        if n == m:
            # Sparse number edits can be pages apart in a single paragraph.
            for i in range(start, n):
                if x[i] == y[i]:
                    continue
                first = blocks.pop()[0] if blocks and i - blocks[-1][1] <= 6 else i
                blocks.append((first, i + 1, first, i + 1))
        else:
            blocks = [(start, n, start, m)]
    else:
        blocks = []
        for op, i, j, k, l in SequenceMatcher(None, x[start:n], y[start:m], autojunk=False).get_opcodes():
            if op == "equal":
                continue
            if blocks and i + start - blocks[-1][1] <= 6:
                first, _, second, _ = blocks.pop()
                blocks.append((first, j + start, second, l + start))
            else:
                blocks.append((i + start, j + start, k + start, l + start))

    def excerpt(text, tokens, i, j):
        if len(text) <= 150 and len(blocks) == 1:
            return text
        return text[tokens[max(0, i - 5)].start():tokens[min(len(tokens), j + 5) - 1].end()]

    for i, j, k, l in blocks:
        old, new = excerpt(a, left, i, j), excerpt(b, right, k, l)
        if _key(old) == _key(new):
            # An extra copy of a repeated word can have exactly the same neighbours.
            old, new = a, b
        yield old, new, _priority(" ".join(x[i:j]), " ".join(y[k:l]))


def _anchors(pairs):
    """Longest increasing subsequence of exact matches. Insertions don't make everything below them a move."""
    ends, at, previous = [], [], []
    for i, (_, new) in enumerate(pairs):
        pos = bisect_left(ends, new)
        previous.append(at[pos - 1] if pos else -1)
        ends[pos:pos + 1] = [new]
        at[pos:pos + 1] = [i]
    found = []
    i = at[-1] if at else -1
    while i >= 0:
        found.append(pairs[i])
        i = previous[i]
    return found[::-1]


def _align(old, new):
    """An insertion beside a rewrite shouldn't shift all the subsequent changes by one paragraph.

    Use distinctive shared words as anchors within an unequal gap. If there are none, pair in order.
    """
    if len(old) == len(new) or not old or not new:
        yield from zip_longest(old, new)
        return

    def unique(parts):
        seen = {}
        for i, p in enumerate(parts):
            for word in set(re.findall(r"[^\W\d_]{3,}", p.text.casefold())):
                seen[word] = None if word in seen else i
        return seen

    left, right = unique(old), unique(new)
    votes = Counter((i, right[word]) for word, i in left.items() if i is not None and right.get(word) is not None)
    paired, used = {}, set()
    for i, j in sorted(votes, key=lambda k: (-votes[k], k)):
        if i not in paired and j not in used:
            paired[i] = j
            used.add(j)
    u = v = 0
    for i, j in _anchors(sorted(paired.items())):
        yield from zip_longest(old[u:i], new[v:j])
        yield old[i], new[j]
        u, v = i + 1, j + 1
    yield from zip_longest(old[u:], new[v:])


def differences(before, after):
    """Match repeated paragraphs once each, then align edits in the gaps between stationary ones."""
    a, b = before.parts, after.parts
    x, y = [[_key(p.text) for p in side] for side in (a, b)]
    if "".join(x) == "".join(y) and not any(p.place.startswith("Table") for side in (a, b) for p in side):
        return []
    locations = defaultdict(deque)
    for j, key in enumerate(y):
        locations[key].append(j)
    pairs = [(i, locations[key].popleft()) for i, key in enumerate(x) if locations[key]]
    anchors = _anchors(pairs)
    fixed = set(anchors)
    paired_a, paired_b = {i for i, _ in pairs}, {j for _, j in pairs}
    changes = []

    def add(kind, old, new, left, right, priority):
        row = Change(kind, old.place if old else "", new.place if new else "", left, right, priority)
        if row.checked(old, new):
            changes.append(row)

    for i, j in pairs:
        # Moving a value between columns can leave the sequence of non-empty cells unchanged.
        different_column = (a[i].place.startswith("Table") and b[j].place.startswith("Table")
                            and a[i].place.split("column ")[-1] != b[j].place.split("column ")[-1])
        if (i, j) not in fixed or different_column:
            add("Moved", a[i], b[j], a[i].text, b[j].text, 3)
    u = v = 0
    for i, j in anchors + [(len(a), len(b))]:
        old = [a[k] for k in range(u, i) if k not in paired_a]
        new = [b[k] for k in range(v, j) if k not in paired_b]
        u, v = i + 1, j + 1
        if len(old) != len(new) and old and new and not any(p.place.startswith("Table") for p in old + new):
            # Rewrapping a PDF often changes several line breaks after a single edit.
            if _key(" ".join(p.text for p in old)) == _key(" ".join(p.text for p in new)):
                continue
        for left, right in _align(old, new):
            if not left:
                add("Added", None, right, "", right.text, _priority("", right.text))
            elif not right:
                add("Removed", left, None, left.text, "", _priority(left.text, ""))
            else:
                for was, now, priority in _spans(left.text, right.text):
                    add("Changed", left, right, was, now, priority)
    return sorted(changes, key=lambda c: c.priority)


def compare(older, newer):
    old, a = _load(older)
    new, b = _load(newer)
    rows = differences(old, new)
    note = ""
    if old.tracked or new.tracked:
        note += " There are tracked changes. I compared the text as if they'd been accepted."
    if old.blank_pages or new.blank_pages:
        note += " Some PDF pages had no selectable text. I couldn't compare their pictures."
    if rows:
        summary = versions._part(len(rows), "change") + "."
    elif a == b:
        summary = "The files are identical."
    else:
        summary = "The text is the same. Only the look changed."
    return summary + note, rows


if __name__ == "__main__":
    try:
        summary, rows = compare(*map(Path, json.load(sys.stdin.buffer)))
        result = {"summary": summary, "rows": [asdict(c) for c in rows]}
    except CannotRead as e:
        result = {"error": str(e)}
    except (OSError, fs.Unsafe):
        result = {"error": "I couldn't read both saved files safely. Check they're local, unlocked and finished saving."}
    sys.stdout.buffer.write(json.dumps(result).encode())
