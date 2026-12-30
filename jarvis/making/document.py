"""A Word document from simple markdown.

What a model may write: ## and ### headings, paragraphs, lists (nested by two spaces), numbered lists, "- [ ]" boxes to tick, > quotations,
tables, ```chart blocks as on the display (hud/blocks.py), **bold**, *italic*, and [1] for a source. Everything else is only text.
Headings, lists, tables and charts are Word's own, so the user can go on working in it like in any other document.
"""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from .. import file_io
from ..hud.blocks import chart as _chart
from ..hud.blocks import runs
from .common import BODY, HEAD, LINK, Look, clean, lines, look, number, plain, right_to_left, site, starts_rtl, width

PAPER = {"A4": (21.0, 29.7), "Letter": (21.59, 27.94)}  # centimetres
SIDE, TOP = 2.3, 2.2
_RULE = re.compile(r"\s*\|?\s*:?-{2,}")
_ITEM = re.compile(r"(\s*)([-*•]|\d+[.)])\s+(.*)")
_CITED = re.compile(r"\[(\d{1,2})((?:, ?\d{1,2})*)\]")
_MARKED = re.compile(rf"{_CITED.pattern}|\ue000(?P<link>\d+)\ue001")


_CODE = re.compile(r"(```.*?(?:```|\Z)|`[^`\n]+`)", re.S)
_HTML = re.compile(r"<(style|script)\b[^>]*>.*?(?:</\1\s*>|\Z)|<!--.*?(?:-->|\Z)|</?(?:div|span|p|br|hr|center|font|section|article|header|footer|body|html|head|u|b|i|em|strong|sub|sup|small|big|mark|col|colgroup)(?:\s[^<>]*)?/?>", re.S | re.I)


def _no_html(text: str) -> str:
    """A model may dress its markdown with a page's code, which would stand in the document as words. What is shown as code on purpose stays."""
    bare = lambda s: re.sub(r"\\([*_#~])", r"\1", _HTML.sub(lambda m: " " if re.match(r"<br", m[0], re.I) else "", s))
    return "".join(s if n % 2 else bare(s) for n, s in enumerate(_CODE.split(text)))


def parse(text: str, as_typed: bool = False) -> list[dict]:
    """The markdown as blocks: h (level), p, li (deep, n, on), quote, table, bars, line, code. as_typed: a line that ends stays ended, as in an address."""
    rows, out, i = _no_html(clean(text).replace("\r", "")).split("\n"), [], 0
    cells = lambda line: [c.strip().replace("\0", "|") for c in re.sub(r"^\||\|$", "", line.strip().replace("\\|", "\0")).split("|")]
    while i < len(rows):
        line, after = rows[i], rows[i + 1] if i + 1 < len(rows) else ""
        if line.lstrip().startswith("```"):
            drawn, code, i = re.match(r"\s*```\s*chart\b(.*)", line, re.I), [], i + 1
            while i < len(rows) and not rows[i].lstrip().startswith("```"):
                code.append(rows[i])
                i += 1
            i += 1
            title = drawn[1].strip(" :") if drawn else ""
            out.append(({**made, "title": title} if drawn and (made := _chart(code)) else {"t": "code", "text": "\n".join(code)}))
        elif "|" in line and "|" in after and _RULE.match(after):
            head, body, i = cells(line), [], i + 2
            while i < len(rows) and "|" in rows[i] and rows[i].strip():
                got = cells(rows[i])
                body.append([got[n] if n < len(got) else "" for n in range(len(head))])
                i += 1
            out.append({"t": "table", "head": head, "rows": body})
        elif m := re.match(r"\s*(#{1,6})\s+(.*)", line):
            out.append({"t": "h", "level": max(1, min(len(m[1]) - 1, 3)), "text": m[2].strip(" #")})
            i += 1
        elif m := _ITEM.match(line):
            item, rest = {"t": "li", "deep": min(len(m[1].expandtabs(4)) // 2, 2)}, m[3]
            if m[2][0].isdigit():
                item["n"] = int(m[2][:-1])
            if tick := re.match(r"\[([ xX])\]\s+", rest):
                item["on"], rest = tick[1] != " ", rest[tick.end():]
            i += 1
            while i < len(rows) and rows[i].startswith("  ") and rows[i].strip() and not _ITEM.match(rows[i]):  # it goes on, on the next line
                rest += " " + rows[i].strip()
                i += 1
            out.append({**item, "text": rest})
        elif line.lstrip().startswith(">"):
            said = []
            while i < len(rows) and rows[i].lstrip().startswith(">"):
                said.append(rows[i].lstrip()[1:].strip())
                i += 1
            out.append({"t": "quote", "text": "\n".join(said).strip()})
        elif not line.strip() or re.fullmatch(r"\s*([-*_])\1{2,}\s*", line):
            i += 1
        else:
            para = []
            while i < len(rows) and rows[i].strip() and not _ITEM.match(rows[i]) and not re.match(r"\s*(```|#{1,6}\s|>)", rows[i]):
                label = r"\s*\*\*[^*]{1,40}(?::\*\*|\*\*:)"  # "**Date:** ..." and "**Present:** ..." below it are two lines
                ends = as_typed or re.search(r"(?:  |\\)$", rows[i]) or i + 1 < len(rows) and re.match(label, rows[i]) and re.match(label, rows[i + 1])
                para.append(rows[i].strip().removesuffix("\\") + ("\n" if ends else " "))
                i += 1
            out.append({"t": "p", "text": "".join(para).strip()})
    return out


class _Paper:
    """One document on its way."""

    def __init__(self, colours: Look, rtl: bool, paper: str, sources: list, links: dict | None = None):
        from docx import Document
        from docx.shared import Cm

        self.doc, self.c, self.rtl, self.sources, self.links = Document(), colours, rtl, sources, links or {}
        s = self.doc.sections[0]
        s.page_width, s.page_height = (Cm(x) for x in PAPER.get(paper, PAPER["A4"]))
        s.left_margin = s.right_margin = Cm(SIDE)
        s.top_margin, s.bottom_margin, s.footer_distance = Cm(TOP), Cm(TOP), Cm(1.1)
        self.room = s.page_width.cm - 2 * SIDE
        self._charts = 0
        self._styles()

    # ---------- how it looks ----------
    def _styles(self):
        from docx.enum.text import WD_LINE_SPACING
        from docx.oxml.ns import qn
        from docx.shared import Cm, Pt, RGBColor

        def style(name, font, size, colour, before=0.0, after=0.0, bold=False, italic=False, line=1.0, keep=False):
            s = self.doc.styles[name]
            s.font.name, s.font.size, s.font.bold, s.font.italic, s.font.color.rgb = font, Pt(size), bold, italic, RGBColor.from_string(colour)
            fonts = s.element.get_or_add_rPr().get_or_add_rFonts()
            for a in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):  # Word's own theme would win over the name
                fonts.attrib.pop(qn(f"w:{a}"), None)
            fonts.set(qn("w:hAnsi"), font)
            fonts.set(qn("w:cs"), "Arial")
            p = s.paragraph_format
            p.space_before, p.space_after, p.keep_with_next = Pt(before), Pt(after), keep
            p.line_spacing_rule, p.line_spacing = WD_LINE_SPACING.MULTIPLE, line
            return s

        c = self.c
        style("Normal", BODY, 11, c.ink, after=7, line=1.14)
        style("Title", HEAD, 25, c.deep, after=4, line=1.0, keep=True)
        for border in self.doc.styles["Title"].element.findall(f".//{qn('w:pBdr')}"):
            border.getparent().remove(border)
        style("Subtitle", BODY, 11, c.grey, after=14, keep=True)
        style("Heading 1", HEAD, 16, c.deep, before=18, after=5, keep=True)
        style("Heading 2", HEAD, 12.5, c.accent, before=12, after=3, keep=True)
        style("Heading 3", BODY, 11, c.ink, before=8, after=2, bold=True, keep=True)
        style("Quote", BODY, 11, c.grey, before=3, after=9, italic=True, line=1.14)
        q = self.doc.styles["Quote"].paragraph_format
        q.left_indent = q.right_indent = Cm(0.9)
        style("Caption", BODY, 9.5, c.grey, before=8, after=3, bold=True, keep=True)
        style("Footer", BODY, 9, c.grey)
        for kind in ("Bullet", "Number"):
            for deep in ("", " 2", " 3"):
                s = style(f"List {kind}{deep}", BODY, 11, c.ink, after=3, line=1.12)
                s.element.get_or_add_pPr()

    def _shade(self, element, colour: str):
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn

        shd = OxmlElement("w:shd")
        for k, v in (("val", "clear"), ("color", "auto"), ("fill", colour)):
            shd.set(qn(f"w:{k}"), v)
        element.append(shd)

    def _borders(self, parent, tag: str, **sides):
        """sides: top=(size in eighths of a point, colour, space)."""
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn

        box = OxmlElement(tag)
        for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
            if side in sides:
                size, colour, space = sides[side]
                b = OxmlElement(f"w:{side}")
                for k, v in (("val", "single" if size else "nil"), ("sz", str(size)), ("space", str(space)), ("color", colour)):
                    b.set(qn(f"w:{k}"), v)
                box.append(b)
        parent.append(box)

    # ---------- words ----------
    def para(self, text: str, style: str | None = None, where=None):
        p = (where or self.doc).add_paragraph(style=style)
        return self.fill(p, text)

    def fill(self, p, text: str, bold: bool = False, colour: str = ""):
        from docx.oxml import OxmlElement

        kept: list[tuple[str, str]] = []  # the links in it: (name, address)

        def put_by(m):
            if m[2] not in self.links or not site(m[2]):
                return m[0]  # its name alone is left of it below
            kept.append((plain(m[1]), m[2]))
            return f"\ue000{len(kept) - 1}\ue001"
        text = LINK.sub(put_by, re.sub("[\ue000\ue001]", "", clean(text)))
        for piece, how in runs(text):
            at = 0
            for m in _MARKED.finditer(piece) if how != "c" else ():
                if m["link"]:
                    self._run(p, piece[at:m.start()], how, bold, colour)
                    name, url = kept[int(m["link"])]
                    self._link(p, name, url=url, colour=colour, bold=bold or how == "b")
                    if self.links[url] and site(url) not in name.lower():
                        self._run(p, f" ({site(url)})", "", bold, colour)
                    at = m.end()
                    continue
                numbers = [int(n) for n in re.findall(r"\d+", m[0])]
                if any(n < 1 or n > len(self.sources) for n in numbers):
                    continue
                self._run(p, piece[at:m.start()].rstrip(" ") if m.start() > at else "", how, bold, colour)
                for n in numbers:
                    self._to_source(p, n)
                at = m.end()
            self._run(p, piece[at:], how, bold, colour)
        if starts_rtl(p.text, self.rtl):
            from docx.enum.text import WD_ALIGN_PARAGRAPH

            p._p.get_or_add_pPr().insert_element_before(OxmlElement("w:bidi"), "w:spacing", "w:ind", "w:jc", "w:rPr")
            if p.alignment is None:
                p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        return p

    def _run(self, p, text: str, how: str, bold: bool, colour: str):
        from docx.shared import RGBColor

        # Word treats w:rtl as a directional override. Keep each joined word intact,
        # leaving parentheses, numbers and English to the paragraph's bidi algorithm.
        for piece in re.split(r"([\u0591-\u05f4\u0620-\u065f\u066e-\u06d3\u06fa-\u06ff\u200c\u200d]+)", text):
            if not piece:
                continue
            r = p.add_run(piece)
            r.bold, r.italic = True if bold or how == "b" else None, True if how == "i" else None
            if starts_rtl(piece):
                r.font.rtl = True
                r.font.cs_bold, r.font.cs_italic = r.bold, r.italic
            if how == "c":
                r.font.name = "Consolas"
            if colour:
                r.font.color.rgb = RGBColor.from_string(colour)

    def _link(self, p, text: str, *, url: str = "", anchor: str = "", raised: bool = False, colour: str = "", bold: bool = False):
        from docx.opc.constants import RELATIONSHIP_TYPE as RT
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        from docx.shared import RGBColor

        h = OxmlElement("w:hyperlink")
        if url:
            h.set(qn("r:id"), p.part.relate_to(url, RT.HYPERLINK, is_external=True))
        else:
            h.set(qn("w:anchor"), anchor)
        r = p.add_run(text)
        r.font.color.rgb = RGBColor.from_string(colour or self.c.accent)
        r.font.superscript, r.bold = True if raised else None, True if bold else None
        h.append(r._r)
        p._p.append(h)

    def _to_source(self, p, n: int):
        self._link(p, f"[{n}]", anchor=f"source{n}", raised=True)

    # ---------- blocks ----------
    def title(self, title: str, subtitle: str):
        self.para(title, "Title")
        if subtitle:
            self.para(subtitle, "Subtitle")

    def in_short(self, text: str):
        """What the reader needs first, on a tint of its own."""
        from docx.oxml.ns import qn
        from docx.shared import Cm, Pt

        parts = [x.strip() for x in re.split(r"\n+", text) if x.strip()]
        for n, part in enumerate(parts):
            p = self.para(re.sub(r"^[-*•] +", "", part))
            ppr = p._p.get_or_add_pPr()
            f = p.paragraph_format
            f.left_indent = f.right_indent = Cm(0.35)
            f.space_before, f.space_after = Pt(0), Pt(16 if n == len(parts) - 1 else 0)
            f.keep_with_next = True if n < len(parts) - 1 else None
            sides = {s: (4, self.c.soft, 7) for s in ("top", "left", "bottom", "right")}
            self._borders(ppr, "w:pBdr", **sides)
            self._shade(ppr, self.c.soft)
            for tag in ("w:pBdr", "w:shd"):  # in the order Word wants them
                e = ppr.find(qn(tag))
                ppr.remove(e)
                at = next((i for i, x in enumerate(ppr) if x.tag in {qn(f"w:{t}") for t in ("bidi", "spacing", "ind", "jc", "rPr")}), len(ppr))
                ppr.insert(at, e)

    def numbering(self, kind: str, start: int = 1) -> int:
        """A list of its own, so that a second numbered list starts at 1 again. Its number in the file."""
        from docx.oxml import parse_xml
        from docx.oxml.ns import nsdecls, qn

        part = self.doc.part.numbering_part.element
        ids = [int(a.get(qn("w:abstractNumId"))) for a in part.findall(qn("w:abstractNum"))]
        new = max(ids, default=0) + 1
        levels = ""
        for deep in range(3):
            sign, font = (["•", "–", "·"][deep], f'<w:rPr><w:rFonts w:ascii="{BODY}" w:hAnsi="{BODY}"/><w:color w:val="{self.c.accent}"/></w:rPr>') if kind == "Bullet" else \
                (f"%{deep + 1}.", f'<w:rPr><w:color w:val="{self.c.accent}"/></w:rPr>')
            how = "bullet" if kind == "Bullet" else ["decimal", "lowerLetter", "lowerRoman"][deep]
            left = 400 + 400 * deep
            levels += (f'<w:lvl w:ilvl="{deep}"><w:start w:val="{start}"/><w:numFmt w:val="{how}"/><w:lvlText w:val="{sign}"/><w:lvlJc w:val="left"/>'
                       f'<w:pPr><w:ind w:left="{left}" w:hanging="{340}"/></w:pPr>{font}</w:lvl>')
        abstract = parse_xml(f'<w:abstractNum {nsdecls("w")} w:abstractNumId="{new}"><w:multiLevelType w:val="hybridMultilevel"/>{levels}</w:abstractNum>')
        first = part.find(qn("w:num"))
        part.insert(list(part).index(first), abstract) if first is not None else part.append(abstract)
        num = part.add_num(new)
        return num.numId

    def item(self, b: dict, number_id: int):
        from docx.shared import Cm

        deep = b["deep"]
        if "on" in b:
            p = self.para(f"{'☑' if b['on'] else '☐'}\t{b['text']}", "List Bullet")
            p.paragraph_format.left_indent, p.paragraph_format.first_line_indent = Cm(0.7 + 0.7 * deep), Cm(-0.7)
            p.paragraph_format.tab_stops.add_tab_stop(Cm(0.7 + 0.7 * deep))
            self._number(p, 0, 0)
            return
        p = self.para(b["text"], f"List {'Number' if 'n' in b else 'Bullet'}{['', ' 2', ' 3'][deep]}")
        self._number(p, number_id, deep)

    @staticmethod
    def _number(p, number_id: int, deep: int):
        n = p._p.get_or_add_pPr().get_or_add_numPr()
        n.get_or_add_ilvl().val, n.get_or_add_numId().val = deep, number_id

    def table(self, head: list[str], rows: list[list[str]]):
        from docx.enum.table import WD_TABLE_ALIGNMENT
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        from docx.shared import Cm, Pt

        c, many = self.c, len(head)
        size = 10 if many <= 5 else 9 if many <= 7 else 8
        figures = [bool(rows) and sum(number(r[n]) is not None for r in rows if r[n].strip(" -–—")) >= max(1, 0.7 * sum(bool(r[n].strip(" -–—")) for r in rows)) for n in range(many)]
        t = self.doc.add_table(rows=1 + len(rows), cols=many)
        t.alignment, t.autofit = WD_TABLE_ALIGNMENT.CENTER, False
        pr = t._tbl.tblPr
        self._borders(pr, "w:tblBorders", top=(6, c.deep, 0), bottom=(6, c.deep, 0), insideH=(4, c.line, 0))
        if right_to_left(" ".join(head)) or self.rtl:
            pr.insert_element_before(OxmlElement("w:bidiVisual"), "w:tblW", "w:jc", "w:tblBorders")
        margins = OxmlElement("w:tblCellMar")
        for side, w in (("top", 50), ("left", 90), ("bottom", 50), ("right", 90)):
            m = OxmlElement(f"w:{side}")
            m.set(qn("w:w"), str(w))
            m.set(qn("w:type"), "dxa")
            margins.append(m)
        pr.append(margins)
        widths = self._widths(head, rows, size, figures)
        for n, w in enumerate(widths):
            t.columns[n].width = Cm(w)
        for y, row in enumerate([head, *rows]):
            tr = t.rows[y]
            trpr = tr._tr.get_or_add_trPr()
            trpr.append(OxmlElement("w:cantSplit"))
            if y == 0:
                trpr.append(OxmlElement("w:tblHeader"))
            last = y == len(rows) and rows and re.match(r"\**(?:total|sum|overall|المجموع)\b", row[0], re.I)
            cells = tr.cells
            for n, cell in enumerate(cells):
                cell.width = Cm(widths[n])
                p = cell.paragraphs[0]
                p.paragraph_format.space_after, p.paragraph_format.line_spacing = Pt(0), 1.0
                p.paragraph_format.keep_with_next = True if (y == 0 or y >= len(rows) - 1) and y < len(rows) else None
                self.fill(p, row[n].replace("<br>", "\n").replace("<br/>", "\n"), bold=y == 0 or bool(last), colour="FFFFFF" if y == 0 else "")
                if n and figures[n - 1] and not figures[n]:  # words right after a figure need a little air
                    p.paragraph_format.left_indent = Cm(0.35)
                if figures[n]:
                    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
                for r in [*p.runs, *(r for h in p.hyperlinks for r in h.runs)]:
                    r.font.size = Pt(size)
                if y == 0:
                    self._shade(cell._tc.get_or_add_tcPr(), c.deep)
        self.doc.add_paragraph().paragraph_format.space_after = Pt(2)

    def _widths(self, head, rows, size, figures) -> list[float]:
        """Centimetres for each column: enough for its longest word, and the rest shared by how much each has to say."""
        cm = size / 28.35
        said = lambda x: re.sub(r"\*\*|`", "", LINK.sub(lambda m: m[1] + (f" ({site(m[2])})" if self.links.get(m[2]) and site(m[2]) not in m[1].lower() else ""), x))
        need = [max([width(w, cm, BODY, True) for x in [head[n], *(r[n] for r in rows)] for w in said(x).split()] or [0]) + (0.8 if n and figures[n - 1] and not figures[n] else 0.42) for n in range(len(head))]
        whole = [max([width(said(x), cm, BODY, y == 0) for y, x in enumerate([head[n], *(r[n] for r in rows)])] or [0]) + (0.8 if n and figures[n - 1] and not figures[n] else 0.42) for n in range(len(head))]
        if sum(whole) <= self.room:
            spare = (self.room - sum(whole)) / len(whole)
            return [w + spare for w in whole]
        if sum(need) >= self.room:
            return [n * self.room / sum(need) for n in need]
        weigh = [max(w - n, 0) ** 0.6 for w, n in zip(whole, need)]
        spare = self.room - sum(need)
        return [n + spare * w / (sum(weigh) or 1) for n, w in zip(need, weigh)]

    def chart(self, b: dict):
        """A chart that Word can change, with its numbers inside."""
        from docx.opc.constants import RELATIONSHIP_TYPE as RT
        from docx.opc.packuri import PackURI
        from docx.opc.part import Part
        from docx.oxml import parse_xml
        from docx.oxml.ns import nsdecls
        from docx.shared import Cm

        from .slides import chart_files

        self._charts += 1
        if b.get("title"):
            self.para(b["title"], "Caption")
        xml, book = chart_files("line" if b["t"] == "line" else "bar", [r[0] for r in b["rows"]], [("", [r[1] for r in b["rows"]])], self.c,
                                unit=_unit(b["rows"]), size=10)
        package = self.doc.part.package
        n = self._charts
        inside = Part(PackURI(f"/word/embeddings/chart{n}.xlsx"), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", book, package)
        part = Part(PackURI(f"/word/charts/chart{n}.xml"), "application/vnd.openxmlformats-officedocument.drawingml.chart+xml", b"", package)
        rid = part.relate_to(inside, RT.PACKAGE)
        part._blob = xml.replace("</c:chartSpace>", f'<c:externalData r:id="{rid}"><c:autoUpdate val="0"/></c:externalData></c:chartSpace>').encode("utf-8")
        rid = self.doc.part.relate_to(part, RT.CHART)
        wide, high = Cm(self.room), Cm(7.0 if b["t"] == "line" else min(11.0, 1.6 + 0.85 * len(b["rows"])))
        p = self.doc.add_paragraph()
        p.add_run()._r.append(parse_xml(
            f'<w:drawing {nsdecls("w", "wp", "a", "r")}><wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="{int(wide)}" cy="{int(high)}"/>'
            f'<wp:docPr id="{1000 + n}" name="Chart {n}" descr="{_quoted(b.get("title") or "Chart")}"/><wp:cNvGraphicFramePr/>'
            f'<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/chart">'
            f'<c:chart xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" r:id="{rid}"/></a:graphicData></a:graphic></wp:inline></w:drawing>'))

    def sources_list(self, heading: str):
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        from docx.shared import Cm, Pt

        self.para(heading, "Heading 1")
        for n, s in enumerate(self.sources, 1):
            p = self.doc.add_paragraph()
            f = p.paragraph_format
            f.left_indent, f.first_line_indent, f.space_after = Cm(0.8), Cm(-0.8), Pt(4)
            f.tab_stops.add_tab_stop(Cm(0.8))
            for tag in ("w:bookmarkStart", "w:bookmarkEnd"):
                b = OxmlElement(tag)
                b.set(qn("w:id"), str(n))
                if tag.endswith("Start"):
                    b.set(qn("w:name"), f"source{n}")
                p._p.append(b)
            p.add_run(f"{n}.\t")
            if re.match(r"https?://", str(s.get("url"))):
                self._link(p, clean(s["title"]), url=s["url"])
                p.add_run(f", {re.sub(r'^https?://(?:www[.])?|[/?#:].*$', '', s['url'])}")
            else:
                p.add_run(clean(s["title"]))
            for r in p.runs:
                r.font.size = Pt(10)

    def footer(self, title: str):
        from docx.enum.text import WD_TAB_ALIGNMENT
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        from docx.shared import Cm

        p = self.doc.sections[0].footer.paragraphs[0]
        p.style = self.doc.styles["Footer"]
        p.style.paragraph_format.tab_stops.clear_all()
        p.paragraph_format.tab_stops.add_tab_stop(Cm(self.room), WD_TAB_ALIGNMENT.RIGHT)
        short = title if len(title) <= 70 else title[:70].rsplit(" ", 1)[0] + "…"
        self._run(p, f"{short}\t", "", False, "")
        for what in ("PAGE", None, "NUMPAGES"):
            if what is None:
                p.add_run(" / ")
                continue
            for kind in ("begin", what, "end"):
                r = p.add_run()._r
                if kind == what:
                    e = OxmlElement("w:instrText")
                    e.set(qn("xml:space"), "preserve")
                    e.text = f" {what} "
                else:
                    e = OxmlElement("w:fldChar")
                    e.set(qn("w:fldCharType"), kind)
                r.append(e)


def _unit(rows) -> str:
    """What the numbers of a chart block are in, from how hud/blocks.py wrote the first of them."""
    m = re.fullmatch(r"-?([$£€])?[\d,.]+ ?(\D*)", str(rows[0][2]))
    return (m[1] or m[2] or "").strip() if m else ""


def _quoted(text: str) -> str:
    import html

    return html.escape(clean(text), quote=True).replace("\n", " ")


def pages(made: dict) -> float:
    """About how many A4 pages it comes to, without its sources."""
    room, high, letter = (PAPER["A4"][0] - 2 * SIDE) / 2.54, 0.0, bool(made.get("letter"))
    words = lambda t, size, room=room, bold=False: sum(lines(plain(x), size / 72, room, BODY, bold) for x in t.split("\n")) * size * 1.4
    if not letter:
        high += 60 + (words(made["short"], 11) + 34 if made.get("short") else 0)
    for b in parse(made["body"], letter):
        if b["t"] == "table":
            wide = room / max(1, len(b["head"])) - 0.15
            high += 16 + sum(max((words(c, 10, wide) for c in r), default=0) + 5 for r in [b["head"], *b["rows"]])
        elif b["t"] in ("bars", "line"):
            high += 30 + 28.35 * (7.0 if b["t"] == "line" else min(11.0, 1.6 + 0.85 * len(b["rows"])))
        elif b["t"] == "h":
            high += 40 if b["level"] == 1 else 32
        else:
            high += words(b["text"], 11, room - (0.4 if b["t"] == "li" else 0)) + (4 if b["t"] == "li" else 8)
    return high / ((PAPER["A4"][1] - 2 * TOP) / 2.54 * 72)


def build(made: dict, to: Path, *, sources=(), links=None, colours: str = "", paper: str = "A4", today: date | None = None, replace: bool = True) -> dict:
    """Write the document. made: {"title", "subtitle", "short", "body", "letter"}. Returns {"words": how many}.
    links: the addresses that may be opened from its words, each with whether its site is to be shown beside it. Of any other link the name alone is left."""
    sources = [s for s in sources if s.get("title")]
    letter = bool(made.get("letter"))  # its title is the file's name, and not on the page
    blocks = parse(made["body"], letter)
    title = clean(made["title"]).strip()
    if blocks and blocks[0]["t"] == "h" and blocks[0]["text"].lower() == title.lower():
        blocks = blocks[1:]
    p = _Paper(look(colours), right_to_left(f"{title} {made['body']}"), paper, sources, links)
    if not letter:
        p.title(title, clean(made.get("subtitle", "")).strip())
    if not letter and made.get("short", "").strip():
        p.in_short(made["short"])
    lists: list[tuple[str, int]] = []  # the list each depth is in: (kind, its number in the file)
    for b in blocks:
        if b["t"] == "li":
            kind, deep = "Number" if "n" in b else "Bullet", min(b["deep"], len(lists))
            lists = lists[:deep + 1]
            if len(lists) <= deep or lists[deep][0] != kind or b.get("n") == 1:
                lists[deep:] = [(kind, p.numbering(kind, b.get("n", 1)))]
            p.item({**b, "deep": deep}, lists[deep][1])
            continue
        lists = []
        if b["t"] == "h":
            p.para(b["text"], f"Heading {b['level']}")
        elif b["t"] == "p":
            p.para(b["text"])
        elif b["t"] == "quote":
            p.para(b["text"], "Quote")
        elif b["t"] == "table":
            p.table(b["head"], b["rows"])
        elif b["t"] in ("bars", "line"):
            p.chart(b)
        elif b["t"] == "code":
            for line in b["text"].split("\n"):
                p.fill(p.doc.add_paragraph(), f"`{line}`" if line.strip() else "")
    if sources:
        p.sources_list("المصادر" if p.rtl else "Sources")
    if not letter:
        p.footer(title)
    about = p.doc.core_properties
    about.title, about.author, about.comments, about.last_modified_by = title[:250], "", "", ""
    with file_io.staged(to, replace=replace) as part:
        p.doc.save(str(part))
    return {"words": sum(len(x.text.split()) for x in p.doc.paragraphs) + sum(len(c.text.split()) for t in p.doc.tables for r in t.rows for c in r.cells)}
