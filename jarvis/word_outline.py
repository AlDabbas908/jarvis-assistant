"""A short-lived index of the main story. Never keep live Word objects or whole paragraphs."""
from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from .conversation import unkept
from .vault_index import word_part
from .wordfile import MAX_BYTES

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_PREFIX = 48


@dataclass(frozen=True)
class Line:
    first: str
    length: int
    heading: bool


@dataclass(frozen=True)
class Outline:
    lines: tuple[Line, ...]
    hits: dict[str, tuple[int, ...]] = field(default_factory=dict)

    def under(self, which):
        headings = [i for i, p in enumerate(self.lines, 1) if p.heading]
        if not which or not -len(headings) <= which <= len(headings):
            return []
        n = headings[which - 1 if which > 0 else which]
        for i in range(n, len(self.lines)):
            if self.lines[i].heading:
                break
            if self.lines[i].length:
                return [i + 1]
        return []

    def named(self, name):
        names = ("intro", "introduction") if name == "introduction" else ("conclusion",)
        nonempty = [i for i, p in enumerate(self.lines, 1) if p.length]
        headings = [j for j, i in enumerate(nonempty) if self.lines[i-1].first.rstrip(":").lower() in names]
        if headings:
            return [nonempty[j+1] for j in headings if j+1 < len(nonempty)]
        return nonempty[:1] if name == "introduction" else nonempty[-1:]


def saved_version(doc, name):
    """Saved alone isn't a version. A save between turns can change even just one letter."""
    if getattr(doc, "Saved", False) and name.lower().endswith(".docx") and Path(name).is_absolute():
        try:
            stat = Path(name).stat()
            return stat.st_ino, stat.st_mtime_ns, stat.st_size
        except OSError:
            pass


def _read(stream, topic, cached):
    from lxml import etree

    # Consume one paragraph at a time. A word anywhere in it counts, even beyond the preview.
    pattern = re.compile(rf"\b{re.escape(topic)}\b", re.I) if topic else None
    lines, hits, number = [], [], 0
    for _, p in etree.iterparse(stream, events=("end",), tag=_W+"p", resolve_entities=False, no_network=True):
        if p.getparent().tag != _W+"body":
            continue
        text = "".join((x.text or "") if x.tag == _W+"t" else "\t" if x.tag == _W+"tab" else "\n"
                       for x in p.iter(_W+"t", _W+"tab", _W+"br", _W+"cr")).strip()
        number += 1
        if not cached:
            style = p.find(f"{_W}pPr/{_W}pStyle")
            level = p.find(f"{_W}pPr/{_W}outlineLvl")
            heading = (style is not None and re.fullmatch(r"heading ?[1-9]", style.get(_W+"val", ""), re.I) is not None
                       or level is not None and level.get(_W+"val", "-") in "012345678")
            first = text if len(text) <= _PREFIX else text[:_PREFIX-1] + "…"
            lines.append(Line(first, len(text), heading))
        if pattern and pattern.search(text):
            hits.append(number)
        p.clear()
    index = cached or Outline(tuple(lines))
    if topic:
        if len(index.hits) >= 8:
            index.hits.pop(next(iter(index.hits)))
        index.hits[topic] = tuple(hits)
    return index


def read(name, xml, topic, cached=None):
    if cached and (not topic or topic in cached.hits):
        return cached
    if xml is not None:  # unsaved: reuse the live snapshot needed for the change guard
        return _read(io.BytesIO(xml.encode()), topic, cached)
    with zipfile.ZipFile(name) as z:
        part = word_part(z)
        if z.getinfo(part).file_size > MAX_BYTES:
            raise ValueError
        with z.open(part) as stream:
            return _read(stream, topic, cached)


def context(outline, number):
    """Only the nearest heading, not the start of somebody else's paragraph."""
    if outline:
        for index in range(number - 2, -1, -1):
            line = outline.lines[index]
            if line.heading or line.first.lower().rstrip(":") in ("introduction", "intro", "conclusion"):
                return unkept(line.first) if line.length <= _PREFIX else ""
    return ""
