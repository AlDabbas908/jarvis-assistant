"""PowerPoint slides from a plain description of each: what it says, and which of a few ways to show it suits that.

A model picks a slide's kind and writes its words. Where everything goes, and how large, is worked out here from how wide the words really
are: they shrink a little to fit, and what still doesn't fit goes on a slide of its own rather than off the edge. Titles and points are in
PowerPoint's own places for them, so the outline, screen readers and the user's own changes work. Tables and charts are PowerPoint's own too.
"""
from __future__ import annotations

import io
import re
from pathlib import Path

from .. import file_io
from .common import BODY, HEAD, Look, clean, lines, look, number, plain, right_to_left, starts_rtl, width

WIDE, HIGH = 13.333, 7.5          # inches
LEFT, RIGHT = 0.8, 12.533
TOP, BOTTOM = 1.75, 6.72          # what a slide's own words have, under its title
KINDS = ("points", "columns", "table", "chart", "numbers", "steps", "quote", "section", "picture")
MOST_ROWS = 11
_PT = 1 / 72


def chart_files(kind: str, names: list[str], series: list[tuple[str, list[float]]], c: Look, *, unit: str = "", size: float = 14) -> tuple[str, bytes]:
    """A chart as Office keeps it: its XML, and the workbook with its numbers. kind: bar (lying down), column, line or pie."""
    from pptx.chart.data import CategoryChartData
    from pptx.chart.xmlwriter import ChartXmlWriter
    from pptx.enum.chart import XL_CHART_TYPE as T

    data = CategoryChartData(number_format="General")
    lying = kind == "bar"
    data.categories = [clean(n) for n in (reversed(names) if lying else names)]  # Excel draws the first bar at the bottom
    for name, values in series:
        data.add_series(clean(name) or " ", list(reversed(values)) if lying else list(values))
    how = {"bar": T.BAR_CLUSTERED, "column": T.COLUMN_CLUSTERED, "line": T.LINE_MARKERS if len(names) <= 14 else T.LINE, "pie": T.DOUGHNUT}[kind]
    xml = ChartXmlWriter(how, data).xml
    from pptx.chart.xlsx import CategoryWorkbookWriter

    return _dressed(xml, kind, len(series), len(names), c, _format(unit, [v for _, vs in series for v in vs]), _format(unit), size), CategoryWorkbookWriter(data).xlsx_blob


def _format(unit: str, values=()) -> str:
    """How Office writes a number with its unit, with as many decimals as the numbers have (two at most)."""
    places = max((len(f"{v:.2f}".rstrip("0").split(".")[1]) for v in values), default=0)
    shape = "#,##0" + ("." + "0" * places if places else "")
    if unit in ("$", "£", "€"):
        return f'"{unit}"{shape}'
    return shape if not unit else f'{shape}"{"" if unit in ("%", "°") else " "}{unit.replace(chr(34), "")}"'


def _dressed(xml: str, kind: str, many: int, points: int, c: Look, exact: str, whole: str, size: float) -> str:
    """The chart in our colours, its numbers written on it, and nothing on it that says nothing."""
    from lxml import etree

    C, A = "http://schemas.openxmlformats.org/drawingml/2006/chart", "http://schemas.openxmlformats.org/drawingml/2006/main"
    q = lambda t: f"{{{C}}}{t}"
    root = etree.fromstring(xml.encode("utf-8"))
    new = lambda s: etree.fromstring(f'<x xmlns:c="{C}" xmlns:a="{A}">{s}</x>')[0]
    colours = c.series()
    fmt, whole = (f.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;") for f in (exact, whole))
    text = lambda pt, colour, bold=0: (f'<c:txPr><a:bodyPr/><a:lstStyle/><a:p><a:pPr><a:defRPr sz="{int(pt * 100)}" b="{bold}"><a:solidFill><a:srgbClr val="{colour}"/></a:solidFill>'
                                       f'<a:latin typeface="{BODY}"/></a:defRPr></a:pPr><a:endParaRPr lang="en-US"/></a:p></c:txPr>')
    chart = root.find(q("chart"))
    for old in chart.findall(q("autoTitleDeleted")):
        chart.remove(old)
    chart.insert(0, new('<c:autoTitleDeleted val="1"/>'))
    labels = many == 1 and points <= (16 if kind == "bar" else 8) or kind == "pie"
    for n, ser in enumerate(root.iter(q("ser"))):
        for old in [*ser.findall(q("spPr")), *ser.findall(q("marker")), *ser.findall(q("dLbls")), *ser.findall(q("invertIfNegative")), *ser.findall(q("smooth"))]:
            ser.remove(old)
        colour, at = colours[n % len(colours)], ser.find(q("tx"))
        at = ser.index(at) + 1 if at is not None else 2
        fill = f'<a:solidFill><a:srgbClr val="{colour}"/></a:solidFill>'
        if kind == "line":
            ser.insert(at, new(f'<c:spPr><a:ln w="31750" cap="rnd">{fill}<a:round/></a:ln></c:spPr>'))
            ser.insert(at + 1, new(f'<c:marker><c:symbol val="{"circle" if points <= 14 else "none"}"/>' + (f'<c:size val="6"/><c:spPr>{fill}<a:ln>{fill}</a:ln></c:spPr>' if points <= 14 else "") + '</c:marker>'))
        elif kind == "pie":
            for p in range(points):
                ser.insert(at + p, new(f'<c:dPt><c:idx val="{p}"/><c:bubble3D val="0"/><c:spPr><a:solidFill><a:srgbClr val="{colours[p % len(colours)]}"/></a:solidFill><a:ln w="19050"><a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill></a:ln></c:spPr></c:dPt>'))
        else:
            ser.insert(at, new(f'<c:spPr>{fill}</c:spPr>'))
            ser.insert(at + 1, new('<c:invertIfNegative val="0"/>'))
        if kind == "line":
            ser.append(new('<c:smooth val="0"/>'))
        if labels:
            cat = ser.find(q("cat"))
            show = "".join(f'<c:show{k} val="{v}"/>' for k, v in (("LegendKey", 0), ("Val", int(kind != "pie")), ("CatName", 0), ("SerName", 0), ("Percent", int(kind == "pie")), ("BubbleSize", 0)))
            place = "" if kind == "pie" else f'<c:dLblPos val="{"t" if kind == "line" else "outEnd"}"/>'
            shape = "0%" if kind == "pie" else fmt
            ser.insert(ser.index(cat), new(f'<c:dLbls><c:numFmt formatCode="{shape}" sourceLinked="0"/><c:spPr><a:noFill/><a:ln><a:noFill/></a:ln></c:spPr>{text(size, "FFFFFF" if kind == "pie" else c.ink, 1)}{place}{show}</c:dLbls>'))
    plot = chart.find(q("plotArea"))
    for gap in plot.iter(q("gapWidth")):
        gap.set("val", "45" if many == 1 else "70")
    for hole in plot.iter(q("holeSize")):
        hole.set("val", "55")
    for lap in plot.iter(q("overlap")):
        lap.set("val", "-5")
    for ax in [*plot.findall(q("catAx")), *plot.findall(q("dateAx"))]:
        _axis(ax, new, q, f'<c:spPr><a:ln w="9525"><a:solidFill><a:srgbClr val="{c.line}"/></a:solidFill></a:ln></c:spPr>', text(size, c.ink), hide=False)
        for low in ax.findall(q("tickLblPos")):
            low.set("val", "low")
    for ax in plot.findall(q("valAx")):
        for old in ax.findall(q("majorGridlines")):
            ax.remove(old)
        if not labels:
            ax.insert(list(ax).index(ax.find(q("axPos"))) + 1, new(f'<c:majorGridlines><c:spPr><a:ln w="6350"><a:solidFill><a:srgbClr val="{c.line}"/></a:solidFill></a:ln></c:spPr></c:majorGridlines>'))
        for old in ax.findall(q("numFmt")):
            ax.remove(old)
        ax.insert(list(ax).index(ax.find(q("majorTickMark"))), new(f'<c:numFmt formatCode="{whole}" sourceLinked="0"/>'))
        _axis(ax, new, q, '<c:spPr><a:ln><a:noFill/></a:ln></c:spPr>', text(size * 0.9, c.grey), hide=labels)
    for old in chart.findall(q("legend")):
        chart.remove(old)
    if many > 1 or kind == "pie":
        chart.insert(chart.index(plot) + 1, new(f'<c:legend><c:legendPos val="{"r" if kind == "pie" else "t"}"/><c:overlay val="0"/>{text(size, c.ink)}</c:legend>'))
    return etree.tostring(root, encoding="unicode")


def _axis(ax, new, q, line: str, words: str, hide: bool):
    for old in [*ax.findall(q("spPr")), *ax.findall(q("txPr"))]:
        ax.remove(old)
    at = ax.index(ax.find(q("crossAx")))
    ax.insert(at, new(line))
    ax.insert(at + 1, new(words))
    for d in ax.findall(q("delete")):
        d.set("val", "1" if hide else "0")
    for t in [*ax.findall(q("majorTickMark")), *ax.findall(q("minorTickMark"))]:
        t.set("val", "none")


class _Deck:
    def __init__(self, colours: Look, rtl: bool):
        from pptx import Presentation
        from pptx.util import Inches

        self.p, self.c, self.rtl = Presentation(), colours, rtl
        self.p.slide_width, self.p.slide_height = Inches(WIDE), Inches(HIGH)
        self._theme()
        self._layouts()

    # ---------- the template ----------
    def _theme(self):
        """Our colours and fonts as the deck's own theme, so that what the user adds matches."""
        from pptx.opc.constants import RELATIONSHIP_TYPE as RT

        c, part = self.c, self.p.slide_master.part.part_related_by(RT.THEME)
        xml = part.blob.decode("utf-8")
        for tag, colour in (("dk1", c.ink), ("lt1", "FFFFFF"), ("dk2", c.deep), ("lt2", c.soft), *((f"accent{n}", x) for n, x in enumerate(c.series(), 1)), ("hlink", c.accent), ("folHlink", c.grey)):
            xml = re.sub(rf"<a:{tag}>.*?</a:{tag}>", f'<a:{tag}><a:srgbClr val="{colour}"/></a:{tag}>', xml, flags=re.S)
        xml = re.sub(r'(<a:majorFont>\s*<a:latin typeface=")[^"]*', rf"\g<1>{HEAD}", xml)
        xml = re.sub(r'(<a:minorFont>\s*<a:latin typeface=")[^"]*', rf"\g<1>{BODY}", xml)
        part._blob = xml.encode("utf-8")

    def _layouts(self):
        """The four layouts he uses, laid out for a wide screen. The rest of PowerPoint's old ones are taken out."""
        from pptx.dml.color import RGBColor
        from pptx.enum.text import MSO_ANCHOR

        all_ = list(self.p.slide_layouts)
        self.cover, self.words, self.section, self.bare = all_[0], all_[1], all_[2], all_[5]
        for one in all_:
            if one not in (self.cover, self.words, self.section, self.bare):
                self.p.slide_layouts.remove(one)
        self.cover.name, self.words.name, self.section.name, self.bare.name = "Title slide", "Title and points", "Section", "Title only"
        for where in (self.p.slide_master, self.cover, self.words, self.section, self.bare):
            for shape in where.placeholders:
                kind = shape.placeholder_format.type
                name = str(kind)
                if "DATE" in name or "FOOTER" in name:
                    if where is not self.p.slide_master:
                        shape._element.getparent().remove(shape._element)
                elif "SLIDE_NUMBER" in name:
                    self._put(shape, 11.7, 6.98, 0.833, 0.3)
                elif "TITLE" in name and "SUBTITLE" not in name:
                    if where in (self.cover, self.section):
                        self._put(shape, LEFT, 2.0 if where is self.cover else 2.5, 10.4, 2.1 if where is self.cover else 1.6)
                    else:
                        self._put(shape, LEFT, 0.55, RIGHT - LEFT, 1.0)
                    shape.text_frame.vertical_anchor = MSO_ANCHOR.BOTTOM if where in (self.cover, self.section) else MSO_ANCHOR.MIDDLE
                elif "SUBTITLE" in name or where is self.section:
                    self._put(shape, LEFT, 4.3 if where is self.cover else 4.25, 10.4, 1.2)
                    shape.text_frame.vertical_anchor = MSO_ANCHOR.TOP
                else:
                    self._put(shape, LEFT, TOP, RIGHT - LEFT, BOTTOM - TOP)
            for words in where._element.iter("{http://schemas.openxmlformats.org/drawingml/2006/main}defRPr"):
                words.attrib.pop("cap", None)
                if where is self.section:
                    words.attrib.pop("b", None)
            if where in (self.cover, self.section):
                where.background.fill.solid()
                where.background.fill.fore_color.rgb = RGBColor.from_string(self.c.deep)
        self._master_words()

    def _master_words(self):
        """The master's own styles: what a new slide's title and points look like before anyone touches them."""
        from lxml import etree

        A = "http://schemas.openxmlformats.org/drawingml/2006/main"
        styles = self.p.slide_master._element.find("{http://schemas.openxmlformats.org/presentationml/2006/main}txStyles")
        title, body = styles[0], styles[1]
        fill = lambda t: f'<a:solidFill xmlns:a="{A}"><a:schemeClr val="{t}"/></a:solidFill>'
        for style, sizes, colour in ((title, [28], "tx2"), (body, [20, 18, 16, 16, 16], "tx1")):
            for n, size in enumerate(sizes, 1):
                ppr = style.find(f"{{{A}}}lvl{n}pPr")
                ppr.set("algn", "r" if self.rtl else "l")
                if self.rtl:
                    ppr.set("rtl", "1")
                rpr = ppr.find(f"{{{A}}}defRPr")
                rpr.set("sz", str(size * 100))
                for old in rpr.findall(f"{{{A}}}solidFill"):
                    rpr.remove(old)
                rpr.insert(0, etree.fromstring(fill(colour)))
                if style is body:
                    ppr.set("marL", str(int(914400 * (0.28 + 0.3 * (n - 1)))))
                    ppr.set("indent", str(int(-914400 * 0.28)))
                    for tag in ("buFont", "buChar", "spcBef", "buClr"):
                        for old in ppr.findall(f"{{{A}}}{tag}"):
                            ppr.remove(old)
                    new = [f'<a:spcBef xmlns:a="{A}"><a:spcPts val="{900 if n == 1 else 300}"/></a:spcBef>', f'<a:buClr xmlns:a="{A}"><a:schemeClr val="accent1"/></a:buClr>',
                           f'<a:buFont xmlns:a="{A}" typeface="Arial"/>', f'<a:buChar xmlns:a="{A}" char="{"•" if n == 1 else "–"}"/>']
                    for at, x in enumerate(new):
                        ppr.insert(at, etree.fromstring(x))

    # ---------- pieces ----------
    @staticmethod
    def _put(shape, x, y, w, h):
        from pptx.util import Inches

        shape.left, shape.top, shape.width, shape.height = (Inches(v) for v in (x, y, w, h))

    def _x(self, x: float, w: float) -> float:
        """From the left, or from the right in a language read that way."""
        return WIDE - x - w if self.rtl else x

    def _box(self, s, x, y, w, h, fill: str = "", line: str = "", shape=1):
        from pptx.dml.color import RGBColor
        from pptx.util import Inches

        b = s.shapes.add_shape(shape, Inches(self._x(x, w)), Inches(y), Inches(w), Inches(h))
        style = b._element.find("{http://schemas.openxmlformats.org/presentationml/2006/main}style")
        b._element.remove(style)  # it is what gives a shape its shadow and outline
        b.fill.solid() if fill else b.fill.background()
        if fill:
            b.fill.fore_color.rgb = RGBColor.from_string(fill)
        if line:
            b.line.color.rgb = RGBColor.from_string(line)
        else:
            b.line.fill.background()
        return b

    def _text(self, s, x, y, w, h, paras, *, anchor="top", align="", within=None):
        """paras: (words, size, colour, bold, font, space before) each. A box with no edges of its own, so that things line up."""
        from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE
        from pptx.util import Inches

        t = within or s.shapes.add_textbox(Inches(self._x(x, w)), Inches(y), Inches(w), Inches(h))
        f = t.text_frame
        f.word_wrap, f.auto_size = True, MSO_AUTO_SIZE.NONE
        f.vertical_anchor = {"top": MSO_ANCHOR.TOP, "middle": MSO_ANCHOR.MIDDLE, "bottom": MSO_ANCHOR.BOTTOM}[anchor]
        f.margin_left = f.margin_right = f.margin_top = f.margin_bottom = 0 if within is None else Inches(0.12)
        for n, (words, size, colour, bold, font, before) in enumerate(paras):
            p = f.paragraphs[0] if n == 0 else f.add_paragraph()
            self._line(p, words, size, colour, bold, font, before if n else 0, align)
        return t

    def _line(self, p, words, size, colour="", bold=False, font=BODY, before=0.0, align=""):
        from pptx.dml.color import RGBColor
        from pptx.enum.text import PP_ALIGN
        from pptx.util import Pt

        from ..hud.blocks import runs

        p.space_before, p.line_spacing = Pt(before), 1.0
        rtl = starts_rtl(str(words), self.rtl)
        p.alignment = {"middle": PP_ALIGN.CENTER, "end": PP_ALIGN.LEFT if self.rtl else PP_ALIGN.RIGHT}.get(align, PP_ALIGN.RIGHT if rtl else PP_ALIGN.LEFT)
        if rtl or self.rtl:
            p._p.get_or_add_pPr().set("rtl", str(int(rtl)))
        for piece, how in runs(clean(re.sub(r"\s+", " ", str(words)))):
            if not piece:
                continue
            r = p.add_run()
            r.text = piece
            r.font.size, r.font.name = Pt(size), font
            if re.search(r"[\u0600-\u06ff]", piece):
                from pptx.oxml.xmlchemy import OxmlElement

                cs = OxmlElement("a:cs")
                cs.set("typeface", "Arial")
                r._r.get_or_add_rPr().append(cs)
            r.font.bold, r.font.italic = bool(bold or how == "b"), True if how == "i" else None
            if colour:
                r.font.color.rgb = RGBColor.from_string(colour)

    def slide(self, layout, title: str, notes: str = "", *, size: float = 0, colour: str = "", room: float = RIGHT - LEFT, source: str = ""):
        s = self.p.slides.add_slide(layout)
        if s.shapes.title is not None:
            t = s.shapes.title
            f = t.text_frame
            f.word_wrap = True
            f.margin_left = f.margin_right = f.margin_top = f.margin_bottom = 0
            title = plain(title)
            size = size or next((z for z in (28, 26, 24, 22, 20) if lines(title, z * _PT, room, HEAD) <= (1 if z == 28 else 2)), 18)
            if room != RIGHT - LEFT:
                self._put(t, self._x(LEFT, room), 0.55, room, 1.0)
            self._line(f.paragraphs[0], title, size, colour, False, HEAD)
        if layout not in (self.cover, self.section):
            self._page_number(s)
        if source.strip():
            w = min(room, 10.6)
            self._text(s, LEFT, 6.98, w, 0.3, [(plain(source), 10.5, self.c.grey, False, BODY, 0)], anchor="middle")
        if notes.strip():
            frame = s.notes_slide.notes_text_frame
            frame.text = clean(notes).strip()
            for p in frame.paragraphs:
                if starts_rtl(p.text):
                    props = p._p.get_or_add_pPr()
                    props.set("rtl", "1")
                    props.set("algn", "r")
        return s

    def _page_number(self, s):
        """PowerPoint only shows a slide's number where the slide has the place for it too."""
        import copy

        from pptx.util import Pt

        for shape in s.slide_layout.placeholders:
            if "SLIDE_NUMBER" in str(shape.placeholder_format.type):
                e = copy.deepcopy(shape._element)
                s.shapes._spTree.append(e)
                made = s.shapes[-1]
                for words in made._element.iter("{http://schemas.openxmlformats.org/drawingml/2006/main}t"):
                    words.text = str(len(self.p.slides))
                for p in made.text_frame.paragraphs:
                    for r in p._p.iter("{http://schemas.openxmlformats.org/drawingml/2006/main}rPr"):
                        r.set("sz", str(Pt(10.5).pt * 100).split(".")[0])
                    p.alignment = 1 if self.rtl else 3

    # ---------- each kind ----------
    def title_slide(self, title: str, subtitle: str, notes: str = "", picture: bytes = b"", credit: str = "", shows: str = ""):
        room = 6.2 if picture else 10.4
        size = next((z for z in (48, 44, 40, 36, 32, 28) if lines(plain(title), z * _PT, room, HEAD) <= 3), 26)
        s = self.slide(self.cover, title, notes, size=size, colour="FFFFFF", room=RIGHT - LEFT)
        high = lines(plain(title), size * _PT, room, HEAD) * size * _PT * 1.2
        self._put(s.shapes.title, self._x(LEFT, room), 4.1 - max(high, 1.2), room, max(high, 1.2))
        sub = s.placeholders[1]
        self._put(sub, self._x(LEFT, room), 4.35, room, 1.4)
        f = sub.text_frame
        f.margin_left = f.margin_right = f.margin_top = 0
        self._line(f.paragraphs[0], plain(subtitle), 20, "DDE5EA", False, BODY)
        if picture:
            self._picture(s, picture, 7.6, 0, WIDE - 7.6, HIGH, credit, shows=shows)

    def points(self, d: dict, picture: bytes = b""):
        """Up to a handful of points, each perhaps with a line under it."""
        points = [(plain(p.get("text")), plain(p.get("detail"))) for p in d["points"] if plain(p.get("text"))]
        room = (7.3 if picture else RIGHT - LEFT) - LEFT if picture else RIGHT - LEFT
        parts = self._fit(points, room - 0.28)
        for n, (some, size) in enumerate(parts):
            title = d["title"] if n == 0 else f"{plain(d['title'])} (continued)"
            s = self.slide(self.words, title, d.get("notes", "") if n == 0 else "", room=room if picture else RIGHT - LEFT, source=d.get("source", ""))
            body = s.placeholders[1]
            self._put(body, self._x(LEFT, room), TOP, room, BOTTOM - TOP)
            f = body.text_frame
            f.word_wrap = True
            f.margin_left = f.margin_right = f.margin_top = f.margin_bottom = 0
            first, heavy, high = True, any(b for _, b in points), sum(self._high(a, b, size, room - 0.28) for a, b in some)
            gap = min(22.0, max(8.0, (BOTTOM - TOP - 0.3 - high) / max(1, len(some)) * 72 * 0.5))
            for text, detail in some:
                p = f.paragraphs[0] if first else f.add_paragraph()
                self._line(p, text, size, "", heavy, BODY, 0 if first else gap)
                if detail:
                    q = f.add_paragraph()
                    self._line(q, detail, size - 2, self.c.grey, False, BODY, 2)
                    ppr = q._p.get_or_add_pPr()
                    ppr.set("marL", str(int(914400 * 0.28)))
                    ppr.set("indent", "0")
                    from lxml import etree
                    for old in list(ppr):
                        if etree.QName(old).localname.startswith("bu"):
                            ppr.remove(old)
                    ppr.append(etree.fromstring('<a:buNone xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"/>'))
                first = False
            if picture:
                self._picture(s, picture, 7.75, 0, WIDE - 7.75, HIGH, d.get("credit", ""), shows=d.get("picture", ""))

    @staticmethod
    def _high(text: str, detail: str, size: float, room: float) -> float:
        return (lines(text, size * _PT, room, BODY, bool(detail)) * size + (lines(detail, (size - 2) * _PT, room) * (size - 2) + 2 if detail else 0)) * 1.2 * _PT

    def _fit(self, points: list, room: float) -> list[tuple[list, float]]:
        """The points in one slide's worth or more, and the size of each."""
        for size in (24, 22, 20, 18):
            if sum(self._high(a, b, size, room) + 8 * _PT for a, b in points) <= BOTTOM - TOP:
                return [(points, size)]
        out, now, used, size = [], [], 0.0, 18
        for a, b in points:
            h = self._high(a, b, size, room) + 8 * _PT
            if now and used + h > BOTTOM - TOP:
                out.append((now, size))
                now, used = [], 0.0
            now.append((a, b))
            used += h
        return [*out, (now, size)]

    def columns(self, d: dict):
        """Two or three things side by side: each a heading and a few points."""
        cols = [c for c in d["columns"] if plain(c.get("heading")) or c.get("points")][:3]
        s = self.slide(self.bare, d["title"], d.get("notes", ""), source=d.get("source", ""))
        gap = 0.35
        w = (RIGHT - LEFT - gap * (len(cols) - 1)) / len(cols)
        inside = w - 0.6
        heads = [plain(c.get("heading")) for c in cols]
        said = [[plain(p) for p in c.get("points") or [] if plain(p)] for c in cols]
        top = max(lines(h, 22 * _PT, inside, HEAD) for h in heads) * 22 * 1.2 * _PT
        size = next((z for z in (22, 20, 18, 17, 16, 15, 14, 13) if max(sum(lines(p, z * _PT, inside - 0.22) * z * 1.2 * _PT + 9 * _PT for p in ps) for ps in said) + top + 0.95 <= BOTTOM - TOP), 12)
        need = max(sum(lines(p, size * _PT, inside - 0.22) * size * 1.2 * _PT + 9 * _PT for p in ps) for ps in said) + top + 0.95
        high = min(BOTTOM - TOP, max(need, 3.4))
        for n, c in enumerate(cols):
            x = LEFT + n * (w + gap)
            self._box(s, x, TOP, w, high, self.c.soft)
            self._text(s, x + 0.3, TOP + 0.3, inside, top, [(heads[n], 22, self.c.deep, False, HEAD, 0)])
            t = self._text(s, x + 0.3, TOP + 0.3 + top + 0.2, inside, high - top - 0.7, [(p, size, self.c.ink, False, BODY, 9) for p in said[n]] or [("", size, "", False, BODY, 0)])
            for p in t.text_frame.paragraphs:
                self._bullet(p)

    def _bullet(self, p):
        from lxml import etree

        A = "http://schemas.openxmlformats.org/drawingml/2006/main"
        ppr = p._p.get_or_add_pPr()
        ppr.set("marL", str(int(914400 * 0.22)))
        ppr.set("indent", str(int(-914400 * 0.22)))
        for x in (f'<a:buClr xmlns:a="{A}"><a:srgbClr val="{self.c.accent}"/></a:buClr>', f'<a:buFont xmlns:a="{A}" typeface="Arial"/>', f'<a:buChar xmlns:a="{A}" char="•"/>'):
            ppr.append(etree.fromstring(x))

    def table(self, d: dict):
        from pptx.dml.color import RGBColor
        from pptx.enum.text import MSO_ANCHOR
        from pptx.util import Inches, Pt

        head, rows = [plain(x) for x in d["table"]["head"]], [[plain(x) for x in r] for r in d["table"]["rows"]]
        many = len(head)
        rows = [(r + [""] * many)[:many] for r in rows]
        room = RIGHT - LEFT
        for size in (18, 17, 16, 15, 14, 13, 12, 11):
            widths = self._widths(head, rows, size, room)
            tall = [max(lines(x, size * _PT, w - 0.47, BODY, y == 0) for x, w in zip(r, widths)) * size * 1.2 * _PT + 0.16 for y, r in enumerate([head, *rows])]
            if sum(tall) <= BOTTOM - TOP:
                break
        left, n = rows, 0
        while left:
            use, high = [], tall[0]
            for r, h in zip(left, tall[1 + len(rows) - len(left):]):
                if use and (high + h > BOTTOM - TOP):
                    break
                use.append(r)
                high += h
            left = left[len(use):]
            s = self.slide(self.bare, d["title"] if n == 0 else f"{plain(d['title'])} (continued)", d.get("notes", "") if n == 0 else "", source=d.get("source", ""))
            heights = [tall[0], *tall[1 + len(rows) - len(left) - len(use):][:len(use)]]
            spare = min(0.26, (BOTTOM - TOP - sum(heights)) / len(heights))
            shape = s.shapes.add_table(1 + len(use), many, Inches(LEFT), Inches(TOP), Inches(room), Inches(sum(heights) + spare * len(heights)))
            t = shape.table
            pr = t._tbl.tblPr
            pr.set("bandRow", "0")
            if self.rtl or right_to_left(" ".join(head)):
                pr.set("rtl", "1")
            style = pr.find("{http://schemas.openxmlformats.org/drawingml/2006/main}tableStyleId")
            style.text = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"  # no style of its own
            for i, w in enumerate(widths):
                t.columns[i].width = Inches(w)
            figures = [sum(number(r[i]) is not None for r in rows) >= max(1, 0.7 * sum(bool(r[i].strip(" -–—")) for r in rows)) for i in range(many)]
            for y, r in enumerate([head, *use]):
                t.rows[y].height = Inches(heights[y] + spare)
                for i, x in enumerate(r):
                    cell = t.cell(y, i)
                    cell.vertical_anchor = MSO_ANCHOR.MIDDLE
                    cell.margin_left = cell.margin_right = Inches(0.12)
                    if i and figures[i - 1] and not figures[i]:  # words right after a figure need a little air
                        cell.margin_left = Inches(0.35)
                    cell.margin_top = cell.margin_bottom = Pt(3)
                    cell.fill.solid()
                    cell.fill.fore_color.rgb = RGBColor.from_string(self.c.deep if y == 0 else "FFFFFF")
                    self._line(cell.text_frame.paragraphs[0], x, size, "FFFFFF" if y == 0 else self.c.ink, y == 0 or (i == 0 and many > 2), BODY, 0, "end" if figures[i] else "")
                    if y:
                        self._under(cell)
            n += 1

    def _under(self, cell):
        from lxml import etree

        A = "http://schemas.openxmlformats.org/drawingml/2006/main"
        pr = cell._tc.get_or_add_tcPr()
        pr.insert(0, etree.fromstring(f'<a:lnB xmlns:a="{A}" w="9525"><a:solidFill><a:srgbClr val="{self.c.line}"/></a:solidFill></a:lnB>'))

    @staticmethod
    def _widths(head, rows, size, room) -> list[float]:
        inch = size * _PT
        many = range(len(head))
        whole = [max(width(x, inch, BODY, True) for x in [head[i], *(r[i] for r in rows)]) + 0.5 for i in many]
        if sum(whole) <= room:
            return [w * room / sum(whole) for w in whole]
        need = [max([width(w, inch, BODY, True) for x in [head[i], *(r[i] for r in rows)] for w in x.split()] or [0]) + 0.5 for i in many]
        if sum(need) >= room:
            return [n * room / sum(need) for n in need]
        weigh = [max(w - n, 0) ** 0.6 for w, n in zip(whole, need)]
        return [n + (room - sum(need)) * w / (sum(weigh) or 1) for n, w in zip(need, weigh)]

    def chart(self, d: dict):
        """The chart, and beside it what to see in it."""
        from pptx.enum.chart import XL_CHART_TYPE as T
        from pptx.chart.data import CategoryChartData
        from pptx.util import Inches

        g = d["chart"]
        said = [plain(p.get("text")) for p in d.get("points") or [] if plain(p.get("text"))][:4]
        s = self.slide(self.bare, d["title"], d.get("notes", ""), source=d.get("source", ""))
        w = 7.7 if said else RIGHT - LEFT
        kind, unit, top = g["kind"], plain(g.get("unit")), TOP
        if len(unit) > 6:  # too long to be written at every number, so it is said once, above
            self._text(s, LEFT, TOP - 0.1, w, 0.35, [(unit if re.match(r"(?:[mckµn]?m|[mk]?g|[mc]?l|[km]?wh?|kj|s|h|min)[²³23]?\b", unit, re.I) else unit[:1].upper() + unit[1:], 14, self.c.grey, False, BODY, 0)])
            unit, top = "", TOP + 0.3
        if kind == "bar" and len(g["names"]) <= 6 and max(map(len, g["names"])) <= 12:
            kind = "column"
        xml, book = chart_files(kind, g["names"], [(x["name"], x["values"]) for x in g["series"]], self.c, unit=unit, size=14 if len(g["names"]) <= 10 else 12)
        blank = CategoryChartData()
        blank.categories = ["a"]
        blank.add_series("a", [1])
        frame = s.shapes.add_chart(T.BAR_CLUSTERED, Inches(self._x(LEFT, w)), Inches(top), Inches(w), Inches(BOTTOM - top), blank)
        part = frame.chart.part
        part.chart_workbook.xlsx_part._blob = book
        inside = part._element.find("{http://schemas.openxmlformats.org/drawingml/2006/chart}externalData")
        from pptx.oxml import parse_xml
        new = parse_xml(xml)
        for old in new.findall("{http://schemas.openxmlformats.org/drawingml/2006/chart}externalData"):
            new.remove(old)
        new.append(inside)
        part._element = new
        frame._element.nvGraphicFramePr.cNvPr.set("descr", plain(g.get("about") or d["title"]))
        if said:
            size = next((z for z in (20, 18, 16, 14) if sum(lines(p, z * _PT, 3.5) * z * 1.2 * _PT + 14 * _PT for p in said) <= BOTTOM - TOP - 0.2), 13)
            self._text(s, LEFT + w + 0.5, TOP, RIGHT - LEFT - w - 0.5, BOTTOM - TOP, [(p, size, self.c.ink, n == 0, BODY, 14) for n, p in enumerate(said)], anchor="middle")

    def numbers(self, d: dict):
        """One to four figures, large, each with what it is."""
        got = [(plain(n.get("figure")), plain(n.get("label")), plain(n.get("detail"))) for n in d["numbers"] if plain(n.get("figure"))][:4]
        s = self.slide(self.bare, d["title"], d.get("notes", ""), source=d.get("source", ""))
        gap = 0.5
        w = (RIGHT - LEFT - gap * (len(got) - 1)) / len(got)
        size = next((z for z in (72, 64, 56, 48, 42, 36, 30) if all(width(f, z * _PT, HEAD) <= w - 0.3 for f, _, _ in got)), 24)
        label = next((z for z in (20, 18, 16) if all(lines(x, z * _PT, w, BODY, True) <= 2 for _, x, _ in got)), 15)
        under = max(lines(x, label * _PT, w, BODY, True) for _, x, _ in got) * label * 1.2 * _PT
        for n, (figure, what, detail) in enumerate(got):
            x = LEFT + n * (w + gap)
            self._text(s, x, 2.35, w, size * 1.2 * _PT, [(figure, size, self.c.accent, False, HEAD, 0)], anchor="bottom")
            y = 2.35 + size * 1.2 * _PT + 0.12
            self._text(s, x, y, w, under, [(what, label, self.c.ink, True, BODY, 0)])
            if detail:
                self._text(s, x, y + under + 0.1, w, BOTTOM - y - under - 0.1, [(detail, 18, self.c.grey, False, BODY, 0)])

    def steps(self, d: dict):
        """Three to six things that happen one after another."""
        got = [(plain(p.get("text")), plain(p.get("detail"))) for p in d["points"] if plain(p.get("text"))][:6]
        s = self.slide(self.bare, d["title"], d.get("notes", ""), source=d.get("source", ""))
        if len(got) > 4 or any(len(b) > 130 for _, b in got):  # under each other, as side by side there is no room for the words
            row = min(1.1, (BOTTOM - TOP) / len(got))
            size = next((z for z in (18, 17, 16, 15, 14) if all(lines(b, (z - 2) * _PT, 7.6) * (z - 2) * 1.2 * _PT <= row - 0.1 and lines(a, z * _PT, 3.0, BODY, True) * z * 1.2 * _PT <= row - 0.1 for a, b in got)), 13)
            for n, (a, b) in enumerate(got):
                y = TOP + n * row
                self._dot(s, LEFT, y + 0.05, n + 1)
                self._text(s, LEFT + 0.75, y, 3.0, row - 0.1, [(a, size, self.c.deep, True, BODY, 0)], anchor="middle" if lines(a, size * _PT, 3.0, BODY, True) == 1 and not b else "top").top += int(914400 * 0.09)
                if b:
                    self._text(s, LEFT + 4.05, y, 7.6, row - 0.1, [(b, size - 2, self.c.ink, False, BODY, 0)]).top += int(914400 * 0.1)
            return
        gap = 0.45
        w = (RIGHT - LEFT - gap * (len(got) - 1)) / len(got)
        size = next((z for z in (24, 22, 20, 18, 16) if all(lines(a, z * _PT, w, BODY, True) <= 2 for a, _ in got)), 15)
        small = min(20, max(16, size - 2))
        top = max(lines(a, size * _PT, w, BODY, True) for a, _ in got) * size * 1.2 * _PT
        line = self._box(s, LEFT + 0.25, 2.5, RIGHT - LEFT - w, 0.02, self.c.line)
        s.shapes._spTree.remove(line._element)
        s.shapes._spTree.insert(2, line._element)
        for n, (a, b) in enumerate(got):
            x = LEFT + n * (w + gap)
            self._dot(s, x, 2.26, n + 1)
            self._text(s, x, 3.05, w, top, [(a, size, self.c.deep, True, BODY, 0)])
            if b:
                self._text(s, x, 3.05 + top + 0.12, w, BOTTOM - 3.2 - top, [(b, small, self.c.ink, False, BODY, 0)])

    def _dot(self, s, x, y, n: int):
        from pptx.util import Inches

        d = self._box(s, x, y, 0.5, 0.5, self.c.accent, shape=9)
        self._text(s, x, y, 0.5, 0.5, [(str(n), 16, "FFFFFF", True, BODY, 0)], anchor="middle", align="middle", within=d)
        d.text_frame.margin_left = d.text_frame.margin_right = d.text_frame.margin_top = d.text_frame.margin_bottom = Inches(0)

    def quote(self, d: dict):
        q, by = plain(d.get("quote")), plain(d.get("by"))
        s = self.slide(self.bare, d["title"], d.get("notes", ""), source=d.get("source", ""))
        size = next((z for z in (32, 28, 26, 24, 22, 20) if lines(q, z * _PT, 10.2, HEAD) * z * 1.25 * _PT <= 3.6), 18)
        self._box(s, LEFT, 2.15, 0.07, 3.6, self.c.accent)
        self._text(s, LEFT + 0.55, 2.15, 10.6, 3.6, [(q, size, self.c.deep, False, HEAD, 0), *([(by, 18, self.c.grey, False, BODY, 18)] if by else [])], anchor="middle")

    def divider(self, d: dict):
        s = self.slide(self.section, d["title"], d.get("notes", ""), size=next((z for z in (40, 36, 32, 28) if lines(plain(d["title"]), z * _PT, 10.4, HEAD) <= 2), 26), colour="FFFFFF")
        f = s.placeholders[1].text_frame
        f.margin_left = f.margin_right = f.margin_top = f.margin_bottom = 0
        said = next((plain(p.get("text")) for p in d.get("points") or []), "")
        if said:
            self._line(f.paragraphs[0], said, 20, "DDE5EA", False, BODY)
        else:
            s.placeholders[1]._element.getparent().remove(s.placeholders[1]._element)

    def big_picture(self, d: dict, picture: bytes):
        """One picture, whole, with a line of words under the title."""
        s = self.slide(self.bare, d["title"], d.get("notes", ""), source=d.get("source", ""))
        from PIL import Image

        w, h = Image.open(io.BytesIO(picture)).size
        said = next((plain(p.get("text")) for p in d.get("points") or [] if plain(p.get("text"))), "")
        room_w, room_h = RIGHT - LEFT, BOTTOM - TOP - (0.45 if said else 0)
        k = min(room_w / w, room_h / h)
        self._picture(s, picture, LEFT + (room_w - w * k) / 2, TOP, w * k, h * k, d.get("credit", ""), over=False)
        if said:
            self._text(s, LEFT, TOP + room_h + 0.1, room_w, 0.35, [(said, 16, self.c.ink, False, BODY, 0)], anchor="middle", align="middle")

    def sources(self, sources: list):
        """The last slides: where it all came from, with links that work."""
        from pptx.util import Pt

        left, n = list(sources), 0
        while left:
            s = self.slide(self.bare, "المصادر" if self.rtl else "Sources")
            t = self._text(s, LEFT, TOP, RIGHT - LEFT, BOTTOM - TOP, [("", 14, "", False, BODY, 0)])
            for i, one in enumerate(left[:12]):
                p = t.text_frame.paragraphs[0] if i == 0 else t.text_frame.add_paragraph()
                name = plain(one["title"])
                name = name if len(name) <= 100 else name[:100].rsplit(" ", 1)[0] + "…"
                self._line(p, f"{n + i + 1}. {name}", 14, self.c.ink, False, BODY, 5 if i else 0)
                if re.match(r"https?://", str(one.get("url"))):
                    p.add_run().text = "   "
                    r = p.add_run()
                    r.text = re.sub(r"^https?://(?:www[.])?|[/?#:].*$", "", one["url"])
                    r.font.size, r.font.name = Pt(12), BODY
                    r.hyperlink.address = one["url"]
            left, n = left[12:], n + 12

    def _picture(self, s, data: bytes, x, y, w, h, credit: str = "", over: bool = True, shows: str = ""):
        """A picture that fills this space, trimmed rather than stretched."""
        from PIL import Image
        from pptx.util import Inches

        iw, ih = Image.open(io.BytesIO(data)).size
        pic = s.shapes.add_picture(io.BytesIO(data), Inches(self._x(x, w)), Inches(y), Inches(w), Inches(h))
        shape, room = iw / ih, w / h
        if shape > room:
            pic.crop_left = pic.crop_right = (1 - room / shape) / 2
        else:
            pic.crop_top, pic.crop_bottom = (1 - shape / room) * 0.4, (1 - shape / room) * 0.6
        pic._element.nvPicPr.cNvPr.set("descr", plain(shows) or "Picture")
        if credit and over:
            tag = plain(credit).replace(" | ", ", ")
            size = next((z for z in (9, 8) if width(tag, z * _PT) + 0.24 <= w), 7)
            wide = min(w, width(tag, size * _PT) + 0.24)
            b = self._box(s, x + w - wide, y + h - 0.26, wide, 0.26, self.c.deep)
            self._text(s, 0, 0, 0, 0, [(tag, size, "FFFFFF", False, BODY, 0)], anchor="middle", within=b)
            b.text_frame.word_wrap = False


def check(d: dict) -> dict | None:
    """One slide's description, made fit to be drawn: of a kind it has the makings for. None if there is nothing on it."""
    d = {"title": "", "notes": "", "source": "", "points": [], "columns": [], "numbers": [], **d}
    kind = d.get("kind") if d.get("kind") in KINDS else "points"
    d["points"] = [p if isinstance(p, dict) else {"text": p} for p in d["points"] or [] if p]
    has = [p for p in d["points"] if plain(p.get("text"))]
    t, g = d.get("table") or {}, d.get("chart") or {}
    if kind == "table" and not (t.get("head") and t.get("rows")):
        kind = "points"
    if kind == "chart":
        names = [plain(n) for n in g.get("names") or []]
        series = []
        for x in g.get("series") or []:
            values = [number(v) for v in x.get("values") or []]
            values = [v * 100 if v is not None and str(said).rstrip().endswith(("%", "٪")) else v for v, said in zip(values, x.get("values") or [])]
            if len(values) == len(names) and all(v is not None for v in values):
                series.append({"name": plain(x.get("name")), "values": values})
        if len(names) < 2 or not series:
            kind = "points"
        else:
            d["chart"] = {**g, "names": names, "series": series[:4], "kind": g.get("kind") if g.get("kind") in ("bar", "column", "line", "pie") else "bar"}
            if d["chart"]["kind"] == "pie" and (len(names) > 6 or len(series) > 1 or min(series[0]["values"]) < 0):
                d["chart"]["kind"] = "bar"
    if kind == "numbers" and not [n for n in d["numbers"] or [] if plain(n.get("figure"))]:
        kind = "points"
    if kind == "columns" and len([c for c in d["columns"] or [] if c.get("points")]) < 2:
        d["points"] = d["points"] or [{"text": c.get("heading"), "detail": ". ".join(c.get("points") or [])} for c in d["columns"] or []]
        kind = "points"
    if kind == "steps" and len(has) < 3:
        kind = "points"
    if kind == "quote" and not plain(d.get("quote")):
        kind = "points"
    d["kind"] = kind
    if kind == "points" and not [p for p in d["points"] if plain(p.get("text"))]:
        return {**d, "kind": "section"} if plain(d["title"]) and not d.get("picture") else {**d, "kind": "picture"} if d.get("picture") else None
    return d


def build(made: dict, to: Path, *, colours: str = "", pictures: dict | None = None, sources=()) -> dict:
    """Write the slides. made: {"title", "subtitle", "slides": [...]}. pictures: {what a slide calls its picture: (JPEG, whose it is)}.
    Returns {"slides": how many}."""
    pictures = pictures or {}
    slides = [d for d in map(check, made["slides"]) if d]
    text = f"{made['title']} " + " ".join(f"{d['title']} {' '.join(str(p.get('text')) for p in d['points'])}" for d in slides)
    deck = _Deck(look(colours), right_to_left(text))
    deck.title_slide(made["title"], made.get("subtitle", ""), made.get("notes", ""), *(pictures.get(str(made.get("picture") or "")) or (b"", "")), str(made.get("picture") or ""))
    for d in slides:
        data, d["credit"] = pictures.get(str(d.get("picture") or "")) or (b"", "")
        kind = d["kind"]
        if kind == "picture":
            if data:
                deck.big_picture(d, data)
            elif d["points"]:
                deck.points(d)
        elif kind == "points":
            deck.points(d, data)
        else:
            {"columns": deck.columns, "table": deck.table, "chart": deck.chart, "numbers": deck.numbers, "steps": deck.steps, "quote": deck.quote, "section": deck.divider}[kind](d)
    if sources:
        deck.sources([s for s in sources if s.get("title")])
    about = deck.p.core_properties
    about.title, about.author, about.last_modified_by = clean(made["title"])[:250], "", ""
    with file_io.staged(to, replace=True) as part:
        deck.p.save(str(part))
    return {"slides": len(deck.p.slides)}
