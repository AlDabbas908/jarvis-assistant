"""Set out a Word file without rebuilding paragraphs. The original never becomes a save target."""
from __future__ import annotations

import re
import tempfile
import zipfile
from copy import deepcopy
from pathlib import Path

from docx import Document
from docx.enum.text import WD_BREAK
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn
from docx.shared import Inches, Pt
from docx.text.paragraph import Paragraph
from lxml import etree

from . import cite, wordfile
from .file_work import publish
from .making.common import look, right_to_left
from .making.document import _Paper
from .making.write import free

_RICH = {qn("w:" + tag) for tag in ("ins", "del", "moveFrom", "moveTo", "pPrChange", "rPrChange", "sectPrChange",
         "drawing", "object", "pict", "sdt", "fldChar", "fldSimple", "commentReference", "commentRangeStart", "commentRangeEnd",
         "footnoteReference", "endnoteReference")} | {qn("m:oMath"), qn("m:oMathPara")}
_REF = re.compile(r"(?:[\d. ]+)?(?:(?:" + "|".join(cite.STYLES) + r") )?(?:references?(?: list)?|bibliography|works cited|sources|list of references|المراجع|المصادر)\s*:?$", re.I)
_SECTIONS = {"abstract", "introduction", "background", "methods", "methodology", "results", "discussion", "conclusion",
             "conclusions", "analysis", "evaluation", "appendix", "المقدمة", "النتائج", "الخاتمة", "التحليل"}
_CONTENTS = {"contents", "table of contents", "المحتويات", "الفهرس"}
_TOC = r'TOC \o "1-9" \h \z \u'


def _has(node, *names):
    return any(next(node.iter(qn("w:" + tag)), None) is not None for tag in names)


def _text(node):
    return "".join(t.text or "" for t in node.iter(qn("w:t")))


def _field(node, kind):
    instructions = [x.text or "" for x in node.iter(qn("w:instrText"))]
    instructions += [x.get(qn("w:instr"), "") for x in node.iter(qn("w:fldSimple"))]
    return any(re.match(rf"\s*{kind}\b", s, re.I) for s in instructions)


def _heading(p, text):
    """Existing style, likely level to assign, whether to ask. Bold alone isn't enough."""
    style = p.style.name if p.style else ""
    if re.fullmatch(r"heading [1-9]", style, re.I) or _has(p._p, "outlineLvl"):
        return True, 0, False
    if (style.lower().startswith(("title", "subtitle", "quote", "caption", "toc", "list")) or _has(p._p, "numPr")
            or not text or len(text) > 100 or len(text.split()) > 14 or wordfile._CAPTION.match(text)):
        return False, 0, False
    if _REF.fullmatch(text) or text.lower().rstrip(":") in _SECTIONS:
        return False, 1, False
    runs = [r for r in p.runs if r.text.strip()]
    bold = bool(runs) and all(r.bold or r.font.cs_bold for r in runs)
    big = bool(runs) and all(r.font.size and r.font.size.pt >= 14 for r in runs)
    number = re.match(r"^(\d+(?:\.\d+)*)[.)]?\s+\D", text)
    if not (bold or big or number):
        return False, 0, False
    level = min(3, number[1].count(".") + 1) if number else 1
    certain = (bold and big or number and (big or bold)) and not text.endswith((".", "!", "?", "؟"))
    return False, level, not certain


def _cover(blocks):
    """Where a contents page can begin, after a separate cover or a title and subtitle."""
    if not blocks or blocks[0].tag != qn("w:p"):
        return 0
    title = str(blocks[0].style).lower() == "title"
    if not title and (str(blocks[0].style).lower().startswith("heading") or _text(blocks[0]).lower() in _SECTIONS):
        return 0
    for i, node in enumerate(blocks[:12]):
        if node.tag != qn("w:p") or len(_text(node).split()) > 30:
            break
        if i and _has(node, "pageBreakBefore"):
            return i
        if _has(node, "sectPr") or any(br.get(qn("w:type")) == "page" for br in node.iter(qn("w:br"))):
            return i + 1
        if not title and i and _text(node).lower() in _SECTIONS:
            break
    return 1 + int(len(blocks) > 1 and blocks[1].tag == qn("w:p") and blocks[1].style == "Subtitle") if title else 0


def _font(run, rules):
    run.font.name, run.font.size = rules.font, Pt(rules.size)
    props = run._r.get_or_add_rPr()
    fonts = props.rFonts
    for attr in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
        fonts.attrib.pop(qn("w:" + attr), None)
    for attr in ("cs", "eastAsia"):
        fonts.set(qn("w:" + attr), rules.font)
    cs = props.find(qn("w:szCs"))
    if cs is None:
        cs = OxmlElement("w:szCs")
        props.sz.addnext(cs)
    cs.set(qn("w:val"), str(2 * rules.size))


def _inherits(style, group, key):
    seen = set()
    while style and style.style_id not in seen:
        seen.add(style.style_id)
        value = getattr(getattr(style, group), key)
        if value is not None:
            return value
        style = style.base_style


def _format(p, rules, hanging=False):
    fmt = p.paragraph_format
    if (fmt.line_spacing or _inherits(p.style, "paragraph_format", "line_spacing")) != rules.spacing:
        fmt.line_spacing = float(rules.spacing)
    if hanging:
        fmt.left_indent, fmt.first_line_indent = Inches(.5), Inches(-.5)
    for r in [*p.runs, *(r for link in p.hyperlinks for r in link.runs)]:
        if not r.text:
            continue
        face = r.font.name or _inherits(r.style, "font", "name") or _inherits(p.style, "font", "name")
        size = r.font.size or _inherits(r.style, "font", "size") or _inherits(p.style, "font", "size")
        if face != rules.font or size != Pt(rules.size) or right_to_left(r.text):
            _font(r, rules)


def _insert_field(p, code, rules, cached=""):
    """A dirty Word field, without asking Word to refresh unrelated (possibly external) fields."""
    def mark(kind):
        c = OxmlElement("w:fldChar")
        c.set(qn("w:fldCharType"), kind)
        if kind == "begin":
            c.set(qn("w:dirty"), "true")
        p.add_run()._r.append(c)
    mark("begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = f" {code} "
    p.add_run()._r.append(instr)
    mark("separate")
    _font(p.add_run(cached), rules)
    mark("end")


def _words(root):
    """Exact, ordered text and separators, including numbers, quotes, field codes, revisions, math and note anchors.
    """
    tags = {"t", "instrText", "delText", "delInstrText", "tab", "br", "cr", "noBreakHyphen", "softHyphen",
            "sym", "footnoteReference", "endnoteReference", "footnoteRef", "endnoteRef", "commentReference",
            "commentRangeStart", "commentRangeEnd", "fldChar", "fldSimple", "footnote", "endnote", "comment"}
    out = []
    for p in root.iter(qn("w:p")):
        out.append(tuple((x.tag, x.text, sorted(x.attrib.items())) for x in p.iter()
                         if isinstance(x.tag, str) and etree.QName(x).localname in tags))
    return out


def _story(name):
    return re.fullmatch(r"word/(?:document|header|footer|footnotes|endnotes|comments)\d*\.xml", name)


def _read(z, name):
    if z.getinfo(name).file_size > wordfile.MAX_BYTES:
        raise wordfile.NotEditable("too large")
    raw = z.read(name)
    if b"<!DOCTYPE" in raw:
        raise wordfile.NotEditable("not an ordinary document")
    return parse_xml(raw)


def _existing(area):
    while area is not None and area.is_linked_to_previous:
        area = area._prior_headerfooter
    return area._element if area is not None else None


class Layout:
    def __init__(self, path: Path, kind, rules, name=""):
        self.path, self.kind, self.rules, self.name = path, kind, rules, name
        with zipfile.ZipFile(path) as z:
            self.part = wordfile.word_part(z)
            if len(z.namelist()) != len(set(z.namelist())) or sum(i.file_size for i in z.infolist()) > 250_000_000:
                raise wordfile.NotEditable("not an ordinary document")
            self.before = {n: _words(_read(z, n)) for n in z.namelist() if _story(n)}
        self.doc = Document(path)
        if str(self.doc.part.partname) != "/" + self.part:
            raise wordfile.NotEditable("unrecognised main part")
        self.body = self.doc._element.body
        self.blocks = [x for x in self.body if x.tag != qn("w:sectPr")]
        self.rtl = right_to_left(_text(self.body))
        self.contents = _field(self.body, "TOC") or any(_text(x).strip().lower() in _CONTENTS for x in self.blocks)
        self.start = _cover(self.blocks)
        self.uncertain, self.lines, self.captions = [], [], []
        self.added, self.changed, self.margins, self.stories = {}, [], [], []
        self.toc = False
        self.headings = 0
        self._maker = None
        self._inspect()

    def _inspect(self):
        references, depth = False, 0
        for i, node in enumerate(self.blocks):
            if node.tag != qn("w:p"):
                continue
            inside = depth
            for c in node.iter(qn("w:fldChar")):
                depth += {"begin": 1, "end": -1}.get(c.get(qn("w:fldCharType")), 0)
            if inside or depth or i < self.start or any(x.tag in _RICH for x in node.iter()):
                continue
            p, text = Paragraph(node, self.doc), _text(node).strip()
            if not text or text.lower() in _CONTENTS or str(node.style).lower().startswith("toc"):
                continue
            heading, level, unsure = _heading(p, text)
            if heading or level and not unsure:
                references = bool(_REF.fullmatch(text))
            if references and unsure:
                level, unsure = 0, False
            if unsure and (self.kind == "all" or self.kind == "contents" and not self.contents):
                self.uncertain.append((i + 1, text))
            self.lines.append((i, p, heading, level, references and not (heading or level)))

    def _style(self, p, style):
        if style not in self.doc.styles:
            if self._maker is None:
                self._maker = _Paper(look("graphite"), self.rtl, "A4", []).doc
            self.doc.styles.element.append(deepcopy(self._maker.styles[style].element))
        p.style = style

    def _new(self, at, style=None, text=""):
        """Add a whole paragraph, never replace the text or runs of one in the essay."""
        node = OxmlElement("w:p")
        at.addprevious(node)
        p = Paragraph(node, self.doc)
        if style:
            self._style(p, style)
        if text:
            p.add_run(text)
        if self.rtl:
            node.get_or_add_pPr().append(OxmlElement("w:bidi"))
        _format(p, self.rules)
        self.added[node] = self.part
        return p

    def _contents(self):
        at = self.blocks[self.start]
        title = self._new(at, "TOC Heading" if "TOC Heading" in self.doc.styles else None,
                          "المحتويات" if self.rtl else "Contents")
        title.runs[0].bold = True
        if self.start and not (_has(self.blocks[self.start - 1], "br", "sectPr")):
            title.paragraph_format.page_break_before = True
        p = self._new(at)
        # A reader that doesn't recalculate Word fields still gets the approved headings, never guessed page numbers.
        entries = [_text(line._p) for _, line, heading, level, _ in self.lines if heading or level]
        _insert_field(p, _TOC, self.rules, "\n".join(entries))
        if not _has(at, "pageBreakBefore"):
            p.add_run().add_break(WD_BREAK.PAGE)
        self.toc = True

    def _captions(self):
        counts = {"Figure": 0, "Table": 0}
        for i, block in enumerate(self.blocks):
            if i < self.start:
                continue
            if block.tag == qn("w:tbl"):
                kind = "Table"
            elif block.tag == qn("w:p") and _has(block, "drawing", "pict") and not _has(block, "ins", "del", "moveFrom", "moveTo"):
                kind = "Figure"
            else:
                continue
            counts[kind] += 1
            nearby = [b for b in self.blocks[max(0, i-1):i+2] if b.tag == qn("w:p")]
            if any(b.style == "Caption" or wordfile._CAPTION.match(_text(b).strip()) or _field(b, "SEQ") for b in nearby):
                continue
            p = self._new(block, "Caption", kind + " ")
            p.paragraph_format.keep_with_next = True
            _insert_field(p, f"SEQ {kind} \\* ARABIC", self.rules, str(counts[kind]))
            self.captions.append((i, kind, counts[kind]))

    def _running(self):
        """Handle inherited headers/footers once. A PAGE in either suffices. Leave a special first page alone."""
        even = self.doc.settings.odd_and_even_pages_header_footer
        for i, section in enumerate(self.doc.sections):
            for prefix in (("", "even_page_") if even else ("",)):
                header, footer = (getattr(section, prefix + s) for s in ("header", "footer"))
                h, f = _existing(header), _existing(footer)
                if self.kind == "all" and self.rules.header and self.name and (h is None or self.name not in _text(h)):
                    self._add_running(header, i, prefix, self.name)
                if not any(root is not None and _field(root, "PAGE") for root in (h, f)):
                    self._add_running(footer, i, prefix, "")

    def _add_running(self, area, i, prefix, name):
        if area.is_linked_to_previous and _existing(area) is not None:
            raise wordfile.NotEditable("numbering would change another section")
        p = area.paragraphs[0] if area.is_linked_to_previous else area.add_paragraph()
        p.alignment = 2 if name else 1
        if name:
            _font(p.add_run(name), self.rules)
        else:
            _insert_field(p, "PAGE", self.rules, "1")
        self.added[p._p] = str(area.part.partname)[1:]
        self.stories.append((i, bool(prefix), name))

    def apply(self):
        if self.kind != "numbers":
            for i, p, heading, level, hanging in self.lines:
                if heading or level:
                    self.headings += 1
                if self.kind == "contents" and (self.contents or not level):
                    continue
                was = p._p.xml
                if level:
                    self._style(p, f"Heading {level}")
                if self.kind == "all":
                    _format(p, self.rules, hanging)
                if p._p.xml != was:
                    self.changed.append((i, level, hanging))
        if self.kind == "all":
            size = Inches(self.rules.margin)
            for i, s in enumerate(self.doc.sections):
                if any(m is None or m.twips != size.twips for m in (s.left_margin, s.right_margin, s.top_margin, s.bottom_margin)):
                    s.left_margin = s.right_margin = s.top_margin = s.bottom_margin = size
                    self.margins.append(i)
        if self.kind != "numbers" and self.headings and not self.contents and self.start < len(self.blocks):
            self._contents()
        if self.kind == "all":
            self._captions()
        if self.kind != "contents":
            self._running()
        return bool(self.changed or self.added or self.margins)

    def _parts(self, z):
        """Use Word's original package, including parts python-docx doesn't understand."""
        parts, new = {}, []
        for part in self.doc.part.package.parts:
            n = str(part.partname)[1:]
            if n not in z.namelist():
                if not _story(n):
                    raise wordfile.NotEditable("unexpected part")
                new.append(part)
                parts[n] = part.blob
            elif n == self.part or n in self.added.values() or n == "word/styles.xml" and self._maker:
                parts[n] = part.blob
        if new:
            types = _read(z, "[Content_Types].xml")
            for part in new:
                etree.SubElement(types, types.tag.replace("}Types", "}Override"),
                                 PartName=str(part.partname), ContentType=part.content_type)
            parts["[Content_Types].xml"] = etree.tostring(types, encoding="UTF-8", xml_declaration=True)
            parts[f"word/_rels/{Path(self.part).name}.rels"] = self.doc.part.rels.xml
        return parts

    def _verify(self, to, written):
        with zipfile.ZipFile(to) as z:
            for n in set(self.before) | {n for n in z.namelist() if _story(n)}:
                root = _read(z, n)
                original = self.before.get(n, [])
                generated = {}
                if n in self.added.values():
                    source = next(p for p in self.doc.part.package.parts if str(p.partname)[1:] == n)
                    generated = {i: _words(p)[0] for i, p in enumerate(source.element.iter(qn("w:p"))) if p in self.added}
                after = _words(root)
                if any(i >= len(after) or after[i] != value for i, value in generated.items()) or \
                        [s for i, s in enumerate(after) if i not in generated] != original:
                    raise wordfile.NotEditable("the words changed")
            # The other parts, including the complete note/comment XML and all media, must be byte-identical.
            with zipfile.ZipFile(self.path) as original:
                for n in original.namelist():
                    if n not in written and original.read(n) != z.read(n):
                        raise wordfile.NotEditable("an attachment changed")
            if z.testzip():
                raise wordfile.NotEditable("damaged copy")

    def save(self, unchanged):
        to = free(self.path.parent, self.path.stem[:74] + " - set out", ".docx")
        with tempfile.TemporaryDirectory(dir=self.path.parent, prefix=".jarvis-") as folder:
            tmp = Path(folder) / "copy.docx"
            with zipfile.ZipFile(self.path) as z:
                parts = self._parts(z)
                wordfile.copy_with(z, tmp, parts)
            self._verify(tmp, set(parts))
            if not unchanged():
                raise wordfile.NotEditable("the file changed")
            publish(tmp, to)
        return to
