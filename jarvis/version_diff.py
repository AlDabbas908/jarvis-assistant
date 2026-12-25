"""Count what changed on this computer. Only the card contains passages from the document."""
from __future__ import annotations

import difflib
import io
import re
import zipfile
from dataclasses import dataclass

from . import version_fs as fs
from .conversation import unkept
from .wordfile import _shown, _tree, word_part

WORD = {".docx", ".docm"}
TEXT = WORD | {".txt", ".md", ".markdown"}
MAX = 12 * 1024 * 1024
_SECTIONS = {"introduction", "method", "methodology", "results", "analysis", "evaluation", "discussion", "conclusion", "references", "appendix"}


def size(n):
    if n < 1024:
        return f"{n:,} byte" + ("" if n == 1 else "s")
    if n < 1024**2:
        return f"{n / 1024:.1f} KB"
    return f"{n / 1024**2:.1f} MB"


def _paragraphs(data, suffix):
    if isinstance(data, bytes):
        data = io.BytesIO(data)
    data.seek(0)
    if suffix in WORD:
        with zipfile.ZipFile(data) as z:
            part = word_part(z)
            if z.getinfo(part).file_size > MAX:
                raise ValueError("too large")
            for p in _tree(z.read(part)).all("w:p"):
                style = next(p.all("w:pStyle"), None)
                yield _shown(p).strip(), bool(style and "heading" in style.attrs.get("w:val", "").lower())
    else:
        data = data.read(MAX + 1)
        if len(data) > MAX:
            raise ValueError("too large")
        text = data.decode("utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig")
        if "\0" in text:
            raise ValueError("not plain text")
        for line in text.splitlines():
            yield line.strip(), bool(re.match(r"^#{1,6}\s", line))


def _read(data, suffix):
    lines, under, heading = [], [], ""
    for line, title in _paragraphs(data, suffix):
        if not line:
            continue
        if title or line.casefold().rstrip(":") in _SECTIONS:
            heading = line.lstrip("# ").rstrip(":")[:65]
        lines.append(line)
        under.append(heading)
        if len(lines) > 40_000:
            raise ValueError("too long")
    return lines, under


def _part(count, what):
    return f"{count:,} {what}" + ("" if count == 1 else "s")


def _excerpt(lines):
    text = "\n\n".join(lines)
    return text[:5200] + ("\n\n… (first part shown)" if len(text) > 5200 else "")


def changes(before, after, suffix):
    a, was = _read(before, suffix)
    b, now = _read(after, suffix)
    added, removed, under = [], [], set()
    changed = 0
    for op, i, j, k, m in difflib.SequenceMatcher(None, a, b).get_opcodes():
        if op == "equal":
            continue
        changed += min(j - i, m - k)
        added.extend(b[k:m])
        removed.extend(a[i:j])
        under.update(was[i:j] + now[k:m])
    if not added and not removed:
        return "The text is the same, though the files differ.", ""
    parts = [f"{_part(n, 'paragraph')} {what}" for n, what in
             ((len(added) - changed, "added"), (len(removed) - changed, "removed"), (changed, "changed")) if n]
    section = next(iter(under)) if len(under) == 1 else ""
    # Only familiar labels can be said in a confirmation. A heading can contain anything, including a command.
    if section.casefold() in _SECTIONS:
        parts[-1] += " under " + section
    plus, minus = (sum(len(re.findall(r"\b\w+\b", p)) for p in side) for side in (added, removed))
    if plus != minus:
        parts.append(_part(abs(plus - minus), "word") + (" more" if plus > minus else " fewer"))
    body = [section] if section else []
    for label, lines in (("Added", added), ("Removed", removed)):
        if lines:
            body.extend((label, _excerpt(lines)))
    return ", ".join(parts) + ".", "\n\n".join(body)


@dataclass(frozen=True)
class Comparison:
    summary: str
    current: str
    card: dict | None = None


def compare(saved, copy, path, stamp, *, restoring=False):
    """Read the live file with the same sharing and change checks as for a snapshot."""
    suffix = path.suffix.lower()
    with fs.reading(path, stamp) as live:
        current = fs.fingerprint(live, stamp.size)
        if current == copy.hash:
            return Comparison("The files are identical.", current)
        if suffix in WORD or suffix in TEXT and max(stamp.size, copy.size) <= MAX:
            with fs.reading(saved, fs.mark(saved, inside=True)) as old:
                if fs.fingerprint(old, copy.size) != copy.hash:
                    raise fs.Damaged()
                try:
                    summary, body = changes(live, old, suffix) if restoring else changes(old, live, suffix)
                except Exception:  # malformed XML, a protected document or an encoding not understood here
                    summary, body = "", ""
            if summary:
                title = "What putting it back would change" if restoring else f"Changes since {copy.when:%d %b %Y, %H:%M}"
                card = {"title": title, "text": unkept(summary + "\n\n" + body), "key": "versions"} if body else None
                return Comparison(summary, current, card)
    why = "I couldn't compare the text." if suffix in TEXT or suffix in (".doc", ".rtf") else "I can't compare its text."
    return Comparison(f"The files differ. The current one is {size(stamp.size)}. {why}", current)
