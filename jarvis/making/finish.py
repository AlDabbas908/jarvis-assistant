"""Finishing a PowerPoint or Word file somebody else began: what is in it with its gaps numbered, and a copy with the gaps filled in.

Unlike the rest of this folder it doesn't make a file of its own design. The user's file is copied, and into the copy go only additions, in the
layouts, fonts and list marks that are already there: the rest of a half-written line, lines under it, what an empty box was for, new slides and
new paragraphs. Afterwards the copy is read again, and unless every word of theirs is still in it, in the same order, it is thrown away.
"""
from __future__ import annotations

import copy
import re
from collections import Counter
from pathlib import Path

from .. import file_io

SLIDES, WORD = ".pptx", ".docx"
MOST_SLIDES, MOST_LETTERS = 80, 120_000
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class Lost(Exception):
    """Something the user wrote isn't in the copy as it was."""


def _tidy(lines) -> list[str]:
    return [t for t in (re.sub(r"\s+", " ", str(x or "")).strip() for x in lines or []) if t]


def join(had: str, rest: str) -> str:
    """`rest` as it follows on from `had`: never the same words twice, and with a space where a sentence ended."""
    rest, tail = rest.replace("\r\n", "\n"), had.rstrip()
    if len(tail) > 3 and rest.lstrip().startswith(tail):  # the whole of it again
        rest = rest.lstrip()[len(tail):]
    else:
        last = tail.split("\n")[-1]
        if len(last) > 12 and rest.lstrip().startswith(last):
            rest = rest.lstrip()[len(last):]
    if had[-1:].isspace():
        return rest.lstrip(" ")
    return f" {rest}" if had and had[-1] in ".!?,;:" and rest[:1].isalnum() else rest


# ---------- slides ----------
def _frames(slide):
    return [(n, s) for n, s in enumerate(slide.shapes, 1) if s.has_text_frame]


def _slide_texts(deck) -> list[list[tuple[int, list[str]]]]:
    return [[(n, [p.text for p in s.text_frame.paragraphs]) for n, s in _frames(slide)] for slide in deck.slides]


_WRITTEN_IN = {"TITLE", "CENTER_TITLE", "SUBTITLE", "BODY", "OBJECT", "VERTICAL_BODY", "VERTICAL_TITLE"}


def _role(shape) -> str:
    return shape.placeholder_format.type.name if shape.is_placeholder and shape.placeholder_format.type is not None else "OBJECT" if shape.is_placeholder else ""


def read_slides(path: Path) -> str:
    """The deck in words, every box with its number: [2.1] is the first thing on slide 2."""
    from pptx import Presentation

    out = []
    for n, slide in enumerate(Presentation(str(file_io.ready(path))).slides, 1):
        out.append(f"--- Slide {n}")
        for k, s in enumerate(slide.shapes, 1):
            role = _role(s)
            if s.has_text_frame:
                text = s.text_frame.text.replace("\v", "\n").strip()
                if text:
                    out.append(f"[{n}.{k}] {'title' if 'TITLE' in role and role != 'SUBTITLE' else 'text'}:\n{text}")
                elif role in _WRITTEN_IN:
                    out.append(f"[{n}.{k}] EMPTY box for {'the title' if 'TITLE' in role and role != 'SUBTITLE' else 'a subtitle' if role == 'SUBTITLE' else 'text'}")
            elif getattr(s, "has_table", False) and s.has_table:
                out.append("(a table)\n" + "\n".join(" | ".join(c.text for c in r.cells) for r in s.table.rows))
            elif getattr(s, "has_chart", False) and s.has_chart:
                out.append("(a chart)")
            elif s.shape_type is not None and "PICTURE" in str(s.shape_type):
                out.append("(a picture)")
        if slide.has_notes_slide and (notes := slide.notes_slide.notes_text_frame) is not None and notes.text.strip():
            out.append(f"Speaker's notes: {notes.text.strip()}")
    return "\n".join(out)


def _add_line(frame, text: str):
    """Another line, like the last one."""
    last = frame.paragraphs[-1]
    new = copy.deepcopy(last._p)
    last._p.addnext(new)
    p = frame.paragraphs[-1]
    for r in p.runs[1:]:
        r._r.getparent().remove(r._r)
    for br in [e for e in p._p if e.tag.endswith(("}br", "}fld"))]:
        p._p.remove(br)
    if p.runs:
        p.runs[0].text = text
    else:
        p.add_run().text = text


def _fill_frame(frame, lines: list[str]):
    first = frame.paragraphs[0]
    (first.runs[0] if first.runs else first.add_run()).text = lines[0]
    for line in lines[1:]:
        _add_line(frame, line)


def _layout(deck):
    """The one most of the user's own slides with a title and text have, else any that has both."""
    def fits(layout):
        roles = {p.placeholder_format.type.name for p in layout.placeholders if p.placeholder_format.type is not None}
        return "TITLE" in roles and roles & {"BODY", "OBJECT"}
    used = Counter(s.slide_layout.part.partname for s in deck.slides if fits(s.slide_layout))
    every = [x for m in deck.slide_masters for x in m.slide_layouts if fits(x)]
    if used:
        return next(x for x in every if x.part.partname == used.most_common(1)[0][0])
    return min(every, key=lambda x: len(x.placeholders), default=None)


def finish_slides(path: Path, to: Path, got: dict) -> dict:
    """The copy with these in it. got: "boxes" [{box, rest, lines}], "slides" [{after, title, points, notes}]. Returns how much went in:
    {"boxes", "slides", "added": [text]}."""
    from pptx import Presentation

    deck = Presentation(str(file_io.ready(path)))
    before, slides = _slide_texts(deck), list(deck.slides)
    done = {"boxes": 0, "slides": 0, "added": []}
    for b in got.get("boxes") or []:
        m = re.fullmatch(r"\[?(\d+)\.(\d+)\]?", str(b.get("box", "")).strip())
        if not m or not 1 <= int(m[1]) <= len(slides):
            continue
        shape = dict(_frames(slides[int(m[1]) - 1])).get(int(m[2]))
        lines, rest = _tidy(b.get("lines")), re.sub(r"\s+", " ", str(b.get("rest") or ""))
        if shape is None or not (lines or rest.strip()):
            continue
        frame = shape.text_frame
        if not frame.text.strip():
            if _role(shape) not in _WRITTEN_IN:
                continue  # a coloured bar isn't waiting for words
            _fill_frame(frame, lines := [*_tidy([rest]), *lines])
            done["added"] += lines
        else:
            last = frame.paragraphs[-1]
            if rest.strip() and last.text.strip() and last.runs:
                rest = join(last.text, rest)
                last.runs[-1].text += rest
                done["added"].append(f"…{rest.strip()}")
            for line in lines:
                _add_line(frame, line)
            done["added"] += lines
        done["boxes"] += 1
    layout, order = _layout(deck), deck.slides._sldIdLst
    ids = list(order)
    behind = {n: ids[n - 1] for n in range(1, len(ids) + 1)}
    for s in (got.get("slides") or [])[:40]:
        title, points = " ".join(_tidy([s.get("title")])), _tidy(s.get("points"))
        if layout is None or not title:
            continue
        new = deck.slides.add_slide(layout)
        body = next((p for p in new.placeholders if p.placeholder_format.type is not None and p.placeholder_format.type.name in ("BODY", "OBJECT")), None)
        if new.shapes.title is not None:
            new.shapes.title.text_frame.text = title
        if body is not None and points:
            _fill_frame(body.text_frame, points)
        for p in list(new.placeholders):  # an empty box would say "Click to add text"
            if p.has_text_frame and not p.text_frame.text.strip():
                p._element.getparent().remove(p._element)
        if notes := str(s.get("notes") or "").strip():
            new.notes_slide.notes_text_frame.text = notes
        try:
            after = max(0, min(int(s.get("after") or 0), len(ids)))
        except (TypeError, ValueError):
            after = len(ids)
        it = order[-1]
        order.remove(it)
        if after in behind:
            behind[after].addnext(it)
        else:
            order.insert(0, it)
        behind[after] = it  # the next one for the same place goes behind this one
        done["slides"] += 1
        done["added"] += [title, *points]
    with file_io.staged(to, replace=True) as part:
        deck.save(str(part))
        now, at = _slide_texts(Presentation(str(part))), 0
        for was in before:  # the user's slides, with others in between
            while at < len(now) and not _holds(was, dict(now[at])):
                at += 1
            if at == len(now):
                raise Lost
            at += 1
    return done


def _holds(was: list[tuple[int, list[str]]], now: dict[int, list[str]]) -> bool:
    return all(n in now and _follows(lines, now[n]) for n, lines in was)


def _follows(was: list[str], now: list[str]) -> bool:
    """Whether every line is still there, in order, with at most something added to its end."""
    at = 0
    for line in was:
        if not line.strip():
            continue
        while at < len(now) and not now[at].startswith(line.rstrip()):
            at += 1
        if at == len(now):
            return False
        at += 1
    return True


# ---------- Word ----------
_HEADING = re.compile(r"(?:heading|titre|überschrift|título|titolo|عنوان)\s*(\d)", re.I)


def _kind(p) -> str:
    """heading 1 to 9, title, list or text."""
    name = p.style.name if p.style is not None else ""
    if m := _HEADING.match(name):
        return f"heading {m[1]}"
    if name in ("Title", "Subtitle"):
        return "title"
    return "list" if "list" in name.lower() and "paragraph" not in name.lower() or p._p.pPr is not None and p._p.pPr.numPr is not None else "text"


def read_word(path: Path) -> str:
    """The document in words, every paragraph with its number. Tables stand where they are, and can't be written in."""
    from docx import Document
    from docx.table import Table

    doc, out, n = Document(str(file_io.ready(path))), [], 0
    for item in doc.iter_inner_content():
        if isinstance(item, Table):
            out.append("(a table)\n" + "\n".join(" | ".join(c.text for c in r.cells) for r in item.rows))
            continue
        n += 1
        kind, text = _kind(item), item.text.strip("\n")
        if not text.strip():
            out.append(f"[{n}] ({'a picture' if item._p.xpath('.//w:drawing | .//w:pict') else 'empty'})")
        else:
            out.append(f"[{n}]{'' if kind == 'text' else f' ({kind})'} {text}")
    return "\n".join(out)


def _like(model, text: str):
    """A new paragraph that looks like `model`, with these words."""
    p = copy.deepcopy(model._p)
    for e in list(p):
        if e.tag != f"{_W}pPr":
            p.remove(e)
    if p.pPr is not None:
        for e in p.pPr.findall(f"{_W}sectPr") + p.pPr.findall(f"{_W}pageBreakBefore"):  # or a new section would begin at every line
            p.pPr.remove(e)
    from docx.text.paragraph import Paragraph

    new = Paragraph(p, model._parent)
    run = new.add_run(text)
    was = next((r for r in model.runs if r.text.strip()), None)
    if was is not None and was._r.rPr is not None:
        run._r.insert(0, copy.deepcopy(was._r.rPr))
    return new


def finish_word(path: Path, to: Path, got: dict) -> dict:
    """The copy with these in it. got: "parts" [{after, kind, join, text}]: after is a paragraph's number, 0 for the very start, kind is text,
    heading 1 to 3, bullet or numbered, join means the text goes on from the end of that paragraph. Returns {"parts", "added"}."""
    from docx import Document

    doc = Document(str(file_io.ready(path)))
    mine = list(doc.paragraphs)
    before = [p.text for p in mine]
    kinds = [_kind(p) for p in mine]
    done, end = {"parts": 0, "added": []}, {}
    plain = [p for p, k in zip(mine, kinds) if k == "text" and len(p.text) > 20]
    looks = Counter((p.style.name if p.style is not None else "", str(p.alignment)) for p in plain)
    usual = next((p for p in plain if looks and (p.style.name if p.style is not None else "", str(p.alignment)) == looks.most_common(1)[0][0]), None)

    def styled(name: str, text: str):
        if name not in [s.name for s in doc.styles]:
            return None
        from docx.oxml import OxmlElement
        from docx.text.paragraph import Paragraph

        new = Paragraph(OxmlElement("w:p"), mine[0]._parent if mine else doc._body)
        new.style = doc.styles[name]
        new.add_run(text)
        return new

    def made(kind: str, text: str, at: int):
        near = lambda want: next((mine[i] for i in sorted(range(len(mine)), key=lambda i: abs(i - at)) if kinds[i] == want and mine[i].text.strip()), None)
        if kind.startswith("heading"):
            level = (re.findall(r"\d", kind) or ["2"])[0]
            like = near(f"heading {level}")
            new = _like(like, text) if like is not None else styled(f"Heading {level}", text)
            if new is None:
                new = plainly(text)
                new.runs[0].bold = True
            return new
        if kind in ("bullet", "numbered"):
            like = near("list")
            new = _like(like, text) if like is not None else styled("List Bullet" if kind == "bullet" else "List Number", text)
            return new if new is not None else plainly(f"• {text}" if kind == "bullet" else text)
        return plainly(text)

    def plainly(text: str):
        if usual is not None:
            return _like(usual, text)
        new = styled("Normal", text)
        return new if new is not None else doc.add_paragraph(text)  # with a Word in another language: it is moved to its place

    for part in (got.get("parts") or [])[:200]:
        text = str(part.get("text") or "").replace("\r\n", "\n")
        try:
            after = int(part.get("after"))
        except (TypeError, ValueError):
            continue
        if not text.strip() or not 0 <= after <= len(mine):
            continue
        kind = str(part.get("kind") or "text")
        lines = [t for t in text.split("\n") if t.strip()]
        if part.get("join") and after and after not in end:
            p = mine[after - 1]
            if p.text.strip():
                rest = join(p.text, lines.pop(0))
                run = p.add_run(rest)
                was = next((r for r in reversed(p.runs[:-1]) if r.text.strip()), None)
                if was is not None and was._r.rPr is not None:
                    run._r.insert(0, copy.deepcopy(was._r.rPr))
                done["added"].append(f"…{rest.strip()}")
        for line in lines:
            line = re.sub(r"\s+", " ", line).strip()
            new = made(kind, line, after - 1)
            if after in end:
                end[after].addnext(new._p)
            elif after:
                mine[after - 1]._p.addnext(new._p)
            elif mine:
                mine[0]._p.addprevious(new._p)
            else:
                doc._body._body.insert(0, new._p)
            end[after] = new._p
            done["added"].append(line)
        done["parts"] += 1
    with file_io.staged(to, replace=True) as part:
        doc.save(str(part))
        if not _follows(before, [p.text for p in Document(str(part)).paragraphs]):
            raise Lost
    return done


# ---------- what is open and not saved yet ----------
_PKG = "{http://schemas.microsoft.com/office/2006/xmlPackage}"


def unflat(xml: str, to: Path):
    """A .docx from what Word gives as WordOpenXML: the same parts, in one piece of XML instead of in a zip."""
    import base64
    import zipfile

    from lxml import etree

    parts = etree.fromstring(xml.encode("utf-8") if not xml.lstrip().startswith("<?xml") else re.sub(r"^\s*<\?xml.*?\?>", "", xml, count=1, flags=re.S).encode("utf-8"),
                             etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True)).findall(f"{_PKG}part")
    ns = "http://schemas.openxmlformats.org/package/2006/content-types"
    kinds = etree.Element(f"{{{ns}}}Types", nsmap={None: ns})
    with file_io.writing(to, replace=True) as out, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for p in parts:
            name, inside = p.get(f"{_PKG}name"), p.find(f"{_PKG}xmlData")
            etree.SubElement(kinds, f"{{{ns}}}Override", PartName=name, ContentType=p.get(f"{_PKG}contentType"))
            data = etree.tostring(inside[0], xml_declaration=True, encoding="UTF-8", standalone=True) if inside is not None else base64.b64decode(p.findtext(f"{_PKG}binaryData") or "")
            z.writestr(name.lstrip("/"), data)
        z.writestr("[Content_Types].xml", etree.tostring(kinds, xml_declaration=True, encoding="UTF-8", standalone=True))
