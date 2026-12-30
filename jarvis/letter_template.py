"""Fill a saved Word letter locally. Each copy starts from the same runs, never from a previous row."""
from __future__ import annotations

import io
import re
import zipfile
from copy import deepcopy

from lxml import etree as xml

from .actions.pc import ActionError
from .making import form
from .making.sources import _W
from .vault_index import word_part

_BLANK = re.compile(r"\{\{([^{}\n]+)\}\}|\{([^{}\n]+)\}|<<([^<>\n]+)>>|«([^«»\n]+)»")
_STORY = re.compile(r"word/(?:(?:header|footer)\d*|footnotes|endnotes)\.xml")
_UNSAFE = "Use a plain .docx letter without macros, linked data or embedded objects."
_FIELD = "I couldn't read a Word field safely. Replace it with a blank like {Name} first."


def _xml(data):
    root = xml.fromstring(data, xml.XMLParser(resolve_entities=False, no_network=True))
    if root.getroottree().docinfo.doctype:
        raise ActionError(_UNSAFE)
    return root


def _bytes(root):
    return xml.tostring(root, encoding="UTF-8", xml_declaration=True, standalone=True)


def _field(code):
    """A MERGEFIELD's name, never its cached example, data source or formatting switches."""
    if m := re.match(r'\s*MERGEFIELD\s+(?:"([^"]+)"|([^\s\\"]+))', code, re.I):
        name = (m[1] or m[2]).strip()
        if name and not re.search(r"[«»\r\n]", name):
            return f"«{name}»"
    # Only ordinary local fields can stay live, particularly page numbers in footers.
    if not re.match(r"\s*(?:PAGE|NUMPAGES|SECTION|SECTIONPAGES|DATE|TIME|CREATEDATE|SAVEDATE|REF|PAGEREF|DOCPROPERTY|AUTHOR|TITLE|FILENAME|HYPERLINK)\b", code, re.I):
        raise ActionError(_FIELD)


def _fields(root):
    """Turn simple fields and begin/instruction/separator/result/end runs into styled, static blanks."""
    for field in list(root.iter(_W + "fldSimple")):
        if blank := _field(field.get(_W + "instr", "")):
            run = xml.Element(_W + "r")
            style = field.find(_W + "r/" + _W + "rPr")
            if style is not None:
                run.append(deepcopy(style))
            xml.SubElement(run, _W + "t").text = blank
            field.getparent().replace(field, run)

    parts = []
    for node in list(root.iter(*(_W + t for t in ("fldChar", "instrText", "t", "br", "cr", "tab")))):
        kind = node.get(_W + "fldCharType")
        if (kind == "begin" and parts) or (not parts and (kind in ("end", "separate") or node.tag == _W + "instrText")):
            raise ActionError(_FIELD)
        if kind == "begin" or parts:
            parts.append(node)
        if kind != "end":
            continue
        code = "".join(t.text or "" for t in parts if t.tag == _W + "instrText")
        if blank := _field(code):
            # Keep the first result run's formatting. A field may have no stored result at all.
            target = next((t for t in parts if t.tag == _W + "t"), parts[0])
            replacement = xml.Element(_W + "t")
            replacement.text = blank
            target.getparent().replace(target, replacement)
            for t in parts:
                if t is not target:
                    t.getparent().remove(t)
        parts = []
    if parts:
        raise ActionError(_FIELD)


def _detach(name, data):
    """Don't let Word reconnect a real mail-merge template to its old recipient list on open."""
    if name == "word/settings.xml":
        root = _xml(data)
        merges = list(root.iter(_W + "mailMerge"))
        for item in merges:
            item.getparent().remove(item)
        return _bytes(root) if merges else data
    if name.endswith(".rels"):
        root = _xml(data)
        links = list(root)
        for link in links:
            kind = link.get("Type", "").rsplit("/", 1)[-1].lower()
            if kind in ("mailmergesource", "recipientdata"):
                root.remove(link)
            elif link.get("TargetMode") == "External" and kind != "hyperlink":
                raise ActionError(_UNSAFE)
        return _bytes(root) if len(root) != len(links) else data
    if re.search(r"vbaProject|/activeX/|/embeddings/", name, re.I):
        raise ActionError(_UNSAFE)
    return data


def _lines(root):
    """Word represents a line break or a tab as its own element, even within a run."""
    for t in list(root.iter(_W + "t")):
        if not t.text or not re.search(r"[\n\t]", t.text):
            continue
        first, *rest = re.split(r"([\n\t])", t.text)
        t.text = first
        for sep, more in zip(rest[::2], rest[1::2]):
            br = xml.Element(_W + ("br" if sep == "\n" else "tab"))
            t.addnext(br)
            t = xml.Element(_W + "t")
            t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
            t.text = more
            br.addnext(t)


def _text(root):
    space = {_W + "tab": "\t", _W + "br": "\n", _W + "cr": "\n", _W + "p": "\n"}
    return "".join((t.text or "") if t.tag == _W + "t" else space.get(t.tag, "") for t in root.iter()).strip()


class Letter:
    def __init__(self, stream):
        self.original, self.stories, self.blanks = {}, {}, []
        count = 0
        with zipfile.ZipFile(stream) as z:
            main = word_part(z)
            if main not in z.namelist() or len(set(z.namelist())) != len(z.namelist()):
                raise ActionError(_UNSAFE)
            for name in z.namelist():
                data = z.read(name)
                if name != main and not _STORY.fullmatch(name):
                    self.original[name] = _detach(name, data)
                    continue
                root = _xml(data)
                _fields(root)
                spans = []
                for i, p in enumerate(root.iter(_W + "p")):
                    text = "".join(t.text or "" for t in form._own(p))
                    for m in _BLANK.finditer(text):
                        key = next(k for k in m.groups() if k).strip()
                        if key:
                            count += 1
                            if count > form.MOST_BLANKS:
                                raise ActionError(f"Use a letter with at most {form.MOST_BLANKS} blanks.")
                            spans.append((i, *m.span(), key))
                            if key not in self.blanks:
                                self.blanks.append(key)
                self.stories[name] = root, spans
        if not self.blanks:
            raise ActionError("I couldn't find any blanks. Try {Name}, <<Name>> or a Word merge field.")

    def fill(self, values, *, preview=False):
        out, shown = io.BytesIO(), []
        with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=1) as z:
            for name, data in self.original.items():
                z.writestr(name, data)
            for name, (original, spans) in self.stories.items():
                root = deepcopy(original)
                paragraphs = list(root.iter(_W + "p"))
                # Backwards so positions don't move. Never search the substituted text for more blanks.
                for i, a, b, key in reversed(spans):
                    form._put(paragraphs[i], a, b, values.get(key, ""))
                _lines(root)
                z.writestr(name, _bytes(root))
                if preview:
                    shown.append((0 if "/header" in name else 2 if "/footer" in name else 1, _text(root)))
        return out.getvalue(), "\n\n".join(t for _, t in sorted(shown) if t)
