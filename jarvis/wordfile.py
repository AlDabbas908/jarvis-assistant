"""Rewording paragraphs of a Word file without touching anything else in it.

A draft is more than its words: equations, pictures, footnotes, linked citations, comments, superscripts. So the text
is swapped inside the file's own XML, paragraph by paragraph, and every byte that isn't being reworded is copied as it
is. Only ordinary paragraphs of prose can be reworded. Headings, captions, tables, lists, quotes, references and whatever
follows them, and paragraphs with tracked changes, stay as they are.

In a paragraph's text, something that isn't plain text stands as a marker: "falls as ⟦1: T=2π√(l/g)⟧ predicts⟦2⟧."
A new wording must hold each marker once. `problem` says what is wrong with a new wording, before it is used.
"""
from __future__ import annotations

import difflib
import re
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from xml.parsers import expat
from xml.sax.saxutils import escape

from .vault_index import word_part

MAX_BYTES = 40_000_000
MOST_ADDED = 150  # words an improvement may add to a short paragraph
MARK = re.compile(r"⟦(\d+)(?:: [^⟧]*)?⟧")
_TAG = re.compile(rb"<(?:[^>\"']|\"[^\"]*\"|'[^']*')*>")
_FIXED_STYLE = re.compile(r"head|title|caption|toc|contents|quot|bibliograph|references?|footnote|endnote|code|header|footer|abstract title", re.I)
_END_MATTER = re.compile(r"(?:\W|\d)*(?:references?(?: list)?|bibliography|works cited|sources|list of references|appendix|appendices)\b.{0,40}", re.I)
_CAPTION = re.compile(r"(?:figure|fig\.?|table|graph|diagram|equation|image|photo) ?\d+\b", re.I)
_LABEL = re.compile(r"(?:(?:investigation |working )?title|research question|rq|date|word count|number of pages|subject|candidate|session|unit|key concept|source)\b[^.:]{0,60}:", re.I)
_ARTICLE_ENDS, _COMMENTARY = re.compile(r"end of (?:the )?article\W*", re.I), re.compile(r"commentary (?:\d|one|two|three)\b.{0,40}", re.I)
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_QUOTED = re.compile(r"“([^”]{3,})”|\"([^\"]{3,})\"")
_CITED = re.compile(r"\([^()]*\b(?:1[89]|20)\d\d[a-z]?\b[^()]*\)|\[\d+(?:\s*[,–-]\s*\d+)*\]")
_START, _END = {"w:bookmarkStart", "w:commentRangeStart", "w:permStart"}, {"w:bookmarkEnd", "w:commentRangeEnd", "w:permEnd"}
_TRACKED = {"w:ins", "w:del", "w:moveFrom", "w:moveTo", "w:moveFromRangeStart", "w:moveToRangeStart"}


class NotEditable(ValueError):
    """This file can't be reworded safely."""


@dataclass(eq=False)
class _Node:
    tag: str
    attrs: dict
    start: int
    end: int = 0
    children: list = field(default_factory=list)
    text: str = ""

    def all(self, *tags):
        for c in self.children:
            if c.tag in tags:
                yield c
            yield from c.all(*tags)

    def child(self, tag):
        return next((c for c in self.children if c.tag == tag), None)


def _tree(raw: bytes) -> _Node:
    root = _Node("", {}, 0, len(raw))
    stack = [root]
    p = expat.ParserCreate()
    p.buffer_text = True

    def start(tag, attrs):
        node = _Node(tag, attrs, p.CurrentByteIndex)
        stack[-1].children.append(node)
        stack.append(node)

    def end(tag):
        node, at = stack.pop(), p.CurrentByteIndex
        opening = _TAG.match(raw, node.start)
        node.end = opening.end() if opening[0].endswith(b"/>") else raw.index(b">", at) + 1

    def chars(data):
        if stack[-1].tag in ("w:t", "m:t"):
            stack[-1].text += data
    p.StartElementHandler, p.EndElementHandler, p.CharacterDataHandler = start, end, chars

    def doctype(*_):
        raise NotEditable("it isn't an ordinary Word file")
    p.StartDoctypeDeclHandler = doctype
    p.Parse(raw, True)
    return root


def _shown(node: _Node) -> str:
    """What a reader sees of it, as text."""
    if node.tag in ("w:t", "m:t"):
        return node.text
    if node.tag in ("w:tab", "w:br", "w:cr"):
        return " "
    if node.tag in ("w:drawing", "w:pict", "w:object"):
        return "[chart]" if next(node.all("c:chart"), None) else "[picture]"
    if node.tag in ("w:instrText", "w:delText", "mc:Fallback", "w:pPr", "w:rPr", "w:sdtPr"):
        return ""
    if node.tag == "m:f":  # a fraction
        return "/".join(f"({_shown(c)})" for c in node.children if c.tag in ("m:num", "m:den"))
    if node.tag in ("m:sup", "m:sub"):
        return ("^" if node.tag == "m:sup" else "_") + "".join(map(_shown, node.children))
    return "".join(map(_shown, node.children))


@dataclass
class Passage:
    id: int                  # its place among the paragraphs of the body
    text: str                # with markers
    fixed: str = ""          # why it stays as it is; "" if it can be reworded
    items: list = field(default_factory=list, repr=False)  # ("text", style, text) or ("mark", number, raw)
    node: _Node | None = field(default=None, repr=False)
    head: bytes = field(default=b"", repr=False)  # goes before the text: the paragraph's own tag, format, bookmarks
    tail: bytes = field(default=b"", repr=False)

    @property
    def plain(self) -> str:
        return MARK.sub(lambda m: m[0].partition(": ")[2][:-1], self.text)


def words(text: str) -> int:
    return len(MARK.sub("", text).split())


def _tokens(text: str) -> list[str]:
    return re.findall(r"⟦[^⟧]*⟧|\s+|[^\s⟦]+", text)


def _core(token: str) -> str:
    return re.sub(r"^[^\w]+|[^\w]+$", "", token)


class WordFile:
    def __init__(self, path: Path):
        self.path = Path(path)
        if self.path.suffix.lower() != ".docx":
            raise NotEditable("it isn't a Word file")
        try:
            with zipfile.ZipFile(self.path) as z:
                self.part = word_part(z)
                if z.getinfo(self.part).file_size > MAX_BYTES:
                    raise NotEditable("it's too large")
                self.raw = z.read(self.part)
                styles = z.read("word/styles.xml") if "word/styles.xml" in z.namelist() else b""
            root = _tree(self.raw)
            self._styles = {s.attrs.get("w:styleId", ""): (s.child("w:name").attrs.get("w:val", "") if s.child("w:name") else "")
                            for s in _tree(styles).all("w:style")} if styles else {}
        except (zipfile.BadZipFile, KeyError, expat.ExpatError) as e:
            raise NotEditable("it's damaged, or locked with a password") from e
        doc = root.child("w:document")
        self.body = doc.child("w:body") if doc else None
        if self.body is None or self.raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
            raise NotEditable("it isn't laid out like an ordinary Word file")
        self.passages: list[Passage] = []
        ended = False
        for node in self.body.children:
            if node.tag != "w:p":
                continue
            p = self._passage(node, len(self.passages) + 1)
            said = p.plain.strip()
            if _COMMENTARY.fullmatch(said):
                ended = False  # an economics portfolio may have references after each one
            if _ARTICLE_ENDS.fullmatch(said):  # the newspaper's words, back to where the user's own came before them
                for q in reversed(self.passages):
                    if _LABEL.match(q.plain.strip()) or _COMMENTARY.fullmatch(q.plain.strip()):
                        break
                    q.fixed = "an article"
            if len(p.plain.split()) < 9 and _END_MATTER.fullmatch(said):
                ended = True
            if ended:
                p.fixed = "references"
            self.passages.append(p)

    # ---------- reading ----------
    def _passage(self, node: _Node, number: int) -> Passage:
        items, heads, tails, why = [], b"", b"", ""
        ppr, marks = node.child("w:pPr"), 0

        def mark(raw: bytes, shown: str):
            nonlocal marks
            marks += 1
            items.append(("mark", marks, raw, re.sub(r"\s+", " ", shown.replace("⟦", "[").replace("⟧", "]")).strip()))
        inside, depth, seen, shows = b"", 0, "", False  # of a field, such as a citation or a page number
        for c in node.children:
            raw = self.raw[c.start:c.end]
            chars = [x.attrs.get("w:fldCharType") for x in c.children if x.tag == "w:fldChar"] if c.tag == "w:r" else []
            if depth or "begin" in chars:
                inside += raw
                for kind in chars:
                    depth += {"begin": 1, "end": -1}.get(kind, 0)
                    shows = shows or kind == "separate"
                seen += _shown(c) if shows else ""
                if depth == 0:
                    mark(inside, seen)
                    inside, seen, shows = b"", "", False
            elif c.tag == "w:pPr" or c.tag == "w:proofErr":
                continue
            elif c.tag in _START:
                heads += raw
            elif c.tag in _END:
                tails += raw
            elif c.tag in _TRACKED:
                why = "tracked changes"
                items.append(("text", b"", _shown(c)))
            elif c.tag == "w:r":
                if chars:
                    why = "a field that runs over several paragraphs"
                rpr = c.child("w:rPr")
                style = self.raw[rpr.start:rpr.end] if rpr else b""
                for x in c.children:
                    if x.tag == "w:t":
                        items.append(("text", style, x.text.replace("⟦", "[").replace("⟧", "]")))
                    elif x.tag == "w:commentReference":
                        tails += b"<w:r>" + style + self.raw[x.start:x.end] + b"</w:r>"
                    elif x.tag not in ("w:rPr", "w:lastRenderedPageBreak"):
                        mark(b"<w:r>" + style + self.raw[x.start:x.end] + b"</w:r>", _shown(x))
            else:  # an equation, a link, a citation in a box of its own
                mark(raw, _shown(c))
        if depth:
            why = "a field that runs over several paragraphs"
            items.append(("text", b"", seen))
        text = "".join(i[2] if i[0] == "text" else f"⟦{i[1]}{': ' + i[3] if i[3] else ''}⟧" for i in items)
        opening = _TAG.match(self.raw, node.start).end()
        head = self.raw[node.start:opening] + (self.raw[ppr.start:ppr.end] if ppr else b"") + heads
        return Passage(number, text, why or self._fixed(node, ppr, text, items), items, node, head, tails)

    def _fixed(self, node, ppr, text: str, items) -> str:
        style = ppr.child("w:pStyle") if ppr else None
        name = self._styles.get(style.attrs.get("w:val", ""), style.attrs.get("w:val", "")) if style else ""
        said = MARK.sub("", text).strip()
        if _FIXED_STYLE.search(name) or (ppr and ppr.child("w:outlineLvl")):
            return "a heading, caption or quote"
        if (ppr and ppr.child("w:numPr")) or re.match(r"list (?:bullet|number)", name, re.I):
            return "a list"
        if _LABEL.match(said):
            return "a title or label"
        if _CAPTION.match(said) and len(said.split()) < 40 and not re.search(r"^\S+ \S+ (?:shows?|is|are|was|gives?|has|illustrates?|displays?|presents?|suggests?|above|below)\b", said):
            return "a caption"
        if len(said.split()) < 8 or not re.search(r"[.!?:;]", said):
            return "too short to be a paragraph"
        return ""

    @property
    def editable(self) -> list[Passage]:
        return [p for p in self.passages if not p.fixed]

    def count(self, new: dict[int, str] | None = None) -> int:
        """Words of prose, with these paragraphs reworded: no tables, headings, captions or references."""
        return sum(words((new or {}).get(p.id, p.text)) for p in self.passages if p.fixed in ("", "a list", "tracked changes"))

    def pictures(self) -> list[str]:
        """The names inside the file of pictures that can be looked at."""
        with zipfile.ZipFile(self.path) as z:
            return [n for n in z.namelist() if re.fullmatch(r"word/media/[^/]+\.(?:png|jpe?g)", n, re.I)]

    def whole(self, new: dict[int, str] | None = None) -> str:
        """All of it as text, tables too, for somebody to read."""
        new, out, at = new or {}, [], {id(p.node): p for p in self.passages}
        for node in self.body.children:
            if id(node) in at:
                p = at[id(node)]
                out.append(Passage(p.id, new.get(p.id, p.text)).plain.strip())
            elif node.tag == "w:tbl":
                rows = [" | ".join(" ".join(_shown(p) for p in cell.all("w:p")).strip() for cell in row.children if cell.tag == "w:tc")
                        for row in node.all("w:tr")]
                out.append("[table]\n" + "\n".join(rows) + "\n[end of table]")
            elif node.tag == "w:sdt":
                out.append("\n".join(_shown(p) for p in node.all("w:p")))
        return "\n\n".join(t for t in out if t.strip())

    # ---------- checking ----------
    def problem(self, p: Passage, new: str, *, was: str = "", known: str | None = None) -> str:
        """Why `new` can't stand in for this paragraph, or "". It must keep every figure, quotation and citation. With `known`,
        the paragraph may say more than it did, but no figure or citation that isn't in that text. was: its wording by now, if
        it has been reworded before."""
        was = was or p.text
        if p.fixed:
            return "it isn't one to reword"
        if not new.strip() or "\n" in new.strip():
            return "it isn't one paragraph"
        if Counter(MARK.findall(new)) != Counter(MARK.findall(was)):
            return "an equation, picture or citation went missing"
        if "⟦" in MARK.sub("", new) or "⟧" in MARK.sub("", new):
            return "a marker is broken"
        old, said = MARK.sub(" ", was), MARK.sub(" ", new)
        size = words(new) / max(1, words(was))
        if size < 0.5:
            return "its length is far off: it lost more than half"
        if size > 1.5 and (known is None or size > 3 and words(new) - words(was) > MOST_ADDED):
            return "its length is far off: it is much longer than before"
        if known is None:
            if Counter(_NUMBER.findall(old)) != Counter(_NUMBER.findall(said)):
                return "a figure changed"
            if Counter(_CITED.findall(old)) != Counter(_CITED.findall(said)):
                return "a citation changed"
        else:
            if set(_NUMBER.findall(said)) - set(_NUMBER.findall(known)):
                return "a figure that isn't in the draft"
            if set(_CITED.findall(said)) - set(_CITED.findall(known)):
                return "a citation that isn't in the draft"
            if set(_CITED.findall(old)) - set(_CITED.findall(said)):
                return "a citation went missing"
        flat = re.sub(r"\s+", " ", said)
        for a, b in _QUOTED.findall(old):
            if re.sub(r"\s+", " ", a or b) not in flat:
                return "a quotation changed"
        raised = [w for w, styles in self._styled(p) if any(b"vertAlign" in s for s in styles)]
        had, have = (Counter(_core(t) for t in _tokens(said)) for said in (was, new))
        if any(have[w] < min(n, had[w]) for w, n in Counter(raised).items()):
            return "something with a superscript or subscript changed"
        return ""

    @staticmethod
    def _styled(p: Passage) -> list[tuple[str, list[bytes]]]:
        """Each word without the punctuation round it, with the style of each of its letters."""
        out = []
        for token, styles in WordFile._pairs(p):
            core = _core(token)
            if core and not token.startswith("⟦"):
                at = token.index(core)
                out.append((core, styles[at:at + len(core)]))
        return out

    @staticmethod
    def _pairs(p: Passage) -> list[tuple[str, list[bytes]]]:
        styles = [i[1] if i[0] == "text" else b"" for i in p.items for _ in (i[2] if i[0] == "text" else f"⟦{i[1]}{': ' + i[3] if i[3] else ''}⟧")]
        out, at = [], 0
        for token in _tokens(p.text):
            out.append((token, styles[at:at + len(token)]))
            at += len(token)
        return out

    # ---------- writing ----------
    def _reworded(self, p: Passage, new: str) -> bytes:
        """The paragraph's XML with this wording. A word that was there before keeps how it looked."""
        old = self._pairs(p)
        count = Counter(s for i in p.items if i[0] == "text" for s in [i[1]] * len(i[2]))
        base = count.most_common(1)[0][0] if count else b""
        tokens, styles = _tokens(new.strip()), []
        same = {}
        for a, b, n in difflib.SequenceMatcher(None, [t for t, _ in old], tokens, autojunk=False).get_matching_blocks():
            same |= {b + k: a + k for k in range(n)}
        spare: dict[str, list] = {}
        used = set(same.values())
        for k, (token, look) in enumerate(old):
            if k not in used and _core(token) and any(s != base for s in look):
                at = token.index(_core(token))
                spare.setdefault(_core(token), []).append(look[at:at + len(_core(token))])
        for k, token in enumerate(tokens):
            look = [base] * len(token)
            if k in same:
                look = old[same[k]][1]
            elif spare.get(_core(token)):
                at, core = token.index(_core(token)), spare[_core(token)].pop(0)
                look[at:at + len(core)] = core
            styles += look
        marks = {i[1]: i[2] for i in p.items if i[0] == "mark"}
        out, at, joined = [p.head], 0, "".join(tokens)
        for m in [*MARK.finditer(joined), None]:
            end = m.start() if m else len(joined)
            while at < end:
                stop = at + 1
                while stop < end and styles[stop] == styles[at]:
                    stop += 1
                out.append(b"<w:r>" + styles[at] + b'<w:t xml:space="preserve">' + escape(joined[at:stop]).encode() + b"</w:t></w:r>")
                at = stop
            if m:
                out.append(marks[int(m[1])])
                at = m.end()
        return b"".join([*out, p.tail, b"</w:p>"])

    def save(self, to: Path, new: dict[int, str]) -> Path:
        """A copy at `to`, which must not exist, with these paragraphs reworded."""
        pieces, at = [], 0
        for p in self.passages:
            if p.id in new and new[p.id].strip() != p.text.strip():
                pieces += [self.raw[at:p.node.start], self._reworded(p, new[p.id])]
                at = p.node.end
        raw = b"".join([*pieces, self.raw[at:]])
        _tree(raw)  # it must still be sound XML before anything is written
        with zipfile.ZipFile(self.path) as z:
            return copy_with(z, Path(to), {self.part: raw})


def copy_with(z: zipfile.ZipFile, to: Path, parts: dict[str, bytes]) -> Path:
    """Replace or add just these parts of an Office file, copying everything else unchanged."""
    with open(to, "xb") as f:
        try:
            with zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED) as out:
                for info in z.infolist():
                    out.writestr(info, parts[info.filename] if info.filename in parts else z.read(info), info.compress_type)
                for name in parts.keys() - set(z.namelist()):
                    out.writestr(name, parts[name])
        except BaseException:
            f.close()
            to.unlink(missing_ok=True)
            raise
    return to
