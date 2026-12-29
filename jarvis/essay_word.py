"""Apply the checked layout to a foreground Word window on Windows. Never save, replace or select its contents."""
from __future__ import annotations

from collections import Counter
from pathlib import Path

from docx.oxml import parse_xml
from docx.oxml.ns import qn

from . import word_edit
from .actions.pc import ActionError
from .essay_layout import _TOC, _field, _story, _text, _words

_PKG = "{http://schemas.microsoft.com/office/2006/xmlPackage}"
_CHANGED = "The Word document or window changed, so I left it alone."


def current(brain, path, *, saved=True):
    if not brain.essay._here():
        raise ActionError(_CHANGED)
    try:
        hwnd, doc, record = brain.word_edit.front()
    except ImportError:
        raise ActionError("One-step undo needs Word for Windows. I can set out a saved copy here.")
    if Path(str(doc.FullName)) != path or saved and not doc.Saved:
        raise ActionError(_CHANGED)
    if doc.ReadOnly or doc.ProtectionType != -1 or doc.TrackRevisions or record.IsRecordingCustomRecord:
        raise ActionError("I need an editable Word document with Track Changes off.")
    return doc, record, _stamp(hwnd, doc)


def _stamp(hwnd, doc):
    # Range.WordOpenXML can omit a header or a note outside the selection.
    import hashlib

    whole = word_edit._OWN_MARKS.sub("", doc.WordOpenXML)
    return (*word_edit._stamp(hwnd, doc), hashlib.sha256(whole.encode()).hexdigest())


def _stories(doc):
    """The entire live document in Word's flat package, including footnotes, comments, headers and deleted text."""
    root = parse_xml(doc.WordOpenXML.encode("utf-8"))
    found = {}
    for part in root.iter(_PKG + "part"):
        name = part.get(_PKG + "name", "").lstrip("/")
        if _story(name):
            found[name] = part.find(_PKG + "xmlData")[0]
    if "word/document.xml" not in found:
        raise ValueError("Word did not supply the document")
    return found


def _positions(job):
    """Indexes into Document.Paragraphs, counting the paragraphs inside tables but not text boxes."""
    starts, pos = [], 1
    for block in job.blocks:
        starts.append(pos)
        pos += sum(next(p.iterancestors(qn("w:txbxContent")), None) is None for p in block.iter(qn("w:p")))
    return starts, pos - 1


def _style(r, rules):
    r.Font.Name = r.Font.NameBi = rules.font
    r.Font.Size = r.Font.SizeBi = rules.size
    r.ParagraphFormat.LineSpacingRule = {1: 0, 1.5: 1, 2: 2}[rules.spacing]


def _insert(doc, pos, text, code, rules, *, table=False, title=""):
    """Work from the bottom upwards, so positions above this one remain valid."""
    target = doc.Paragraphs.Item(pos).Range
    if table and target.Tables.Count:
        target = target.Tables.Item(1).Range
    target.InsertParagraphBefore()
    line = doc.Paragraphs.Item(pos).Range
    line.Style = -35 if text else -1  # wdStyleCaption or wdStyleNormal
    if text:
        line.InsertBefore(text)
        line.ParagraphFormat.KeepWithNext = True
    if title:
        doc.Paragraphs.Item(pos + 1).Range.ParagraphFormat.PageBreakBefore = True
        line.InsertParagraphBefore()
        heading = doc.Paragraphs.Item(pos).Range
        heading.Style = -1
        heading.InsertBefore(title)
        _style(heading, rules)
        heading.Font.Bold = True
        line = doc.Paragraphs.Item(pos + 1).Range
    _style(line, rules)
    end = line.End - 1
    doc.Fields.Add(doc.Range(end, end), -1, code, False)


def _apply(doc, job):
    positions, count = _positions(job)
    if doc.Paragraphs.Count != count or doc.Sections.Count != len(job.doc.sections):
        raise ActionError("I can't safely match the paragraphs in this window.")
    for i, level, hanging in job.changed:
        r = doc.Paragraphs.Item(positions[i]).Range
        if level:
            r.Style = -1 - level  # built-in Heading 1, 2, 3, including in localised Word
        if job.kind == "all":
            _style(r, job.rules)
            if hanging:
                r.ParagraphFormat.LeftIndent = 36
                r.ParagraphFormat.FirstLineIndent = -36
    for i in job.margins:
        page = doc.Sections.Item(i + 1).PageSetup
        page.TopMargin = page.BottomMargin = page.LeftMargin = page.RightMargin = 72 * job.rules.margin
    for i, even, name in job.stories:
        section = doc.Sections.Item(i + 1)
        area = (section.Headers if name else section.Footers).Item(3 if even else 1)
        r = area.Range
        if r.Text != "\r":
            r.InsertAfter("\r")
            r = area.Range.Paragraphs.Last.Range
        r.End -= 1
        r.ParagraphFormat.Alignment = 2 if name else 1
        if name:
            r.InsertBefore(name)
        else:
            area.Range.Fields.Add(r, -1, "PAGE", False)
        _style(area.Range.Paragraphs.Last.Range, job.rules)
    for i, kind, _ in reversed(job.captions):
        _insert(doc, positions[i], kind + " ", f"SEQ {kind} \\* ARABIC", job.rules, table=kind == "Table")
    if job.toc:
        _insert(doc, positions[job.start], "", _TOC, job.rules, table=job.blocks[job.start].tag == qn("w:tbl"),
                title="المحتويات" if job.rtl else "Contents")


def _check(before, after, job):
    """Account for just the additions we requested. A TOC field's result can span many paragraphs in live Word."""
    extra = Counter(name or "PAGE" for _, _, name in job.stories)
    for n in before.keys() | after.keys():
        old = _words(before[n]) if n in before else []
        if n not in after:
            raise ValueError("lost story")
        root = after[n]
        ps, now = list(root.iter(qn("w:p"))), _words(root)
        if n == "word/document.xml":
            if job.toc:
                i = sum(len(list(b.iter(qn("w:p")))) for b in job.blocks[:job.start])
                if _text(ps[i]) != ("المحتويات" if job.rtl else "Contents") or not _field(ps[i+1], "TOC"):
                    raise ValueError("missing contents")
                depth = 0
                for end in range(i+1, len(ps)):
                    for field in ps[end].iter(qn("w:fldChar")):
                        depth += {"begin": 1, "end": -1}.get(field.get(qn("w:fldCharType")), 0)
                    if depth == 0:
                        break
                if depth:
                    raise ValueError("incomplete contents")
                del ps[i:end+1], now[i:end+1]
            for block, kind, _ in job.captions:
                i = sum(len(list(b.iter(qn("w:p")))) for b in job.blocks[:block])
                if not _field(ps[i], "SEQ") or not _text(ps[i]).startswith(kind + " "):
                    raise ValueError("missing caption")
                del ps[i], now[i]
        elif n.startswith(("word/header", "word/footer")) and old != now:
            value = "PAGE" if _field(ps[-1], "PAGE") else _text(ps[-1])
            extra[value] -= 1
            now.pop()
            if old and not old[-1] and len(now) + 1 == len(old):
                old.pop()  # the blank paragraph of an empty footer
        if old != now:
            raise ValueError("changed text")
    if any(extra.values()):
        raise ValueError("unexpected header or footer")


def change(brain, job, expected):
    doc, record, stamp = current(brain, job.path)
    if stamp != expected:
        raise ActionError(_CHANGED)
    before = _stories(doc)
    record.StartCustomRecord("Jarvis essay layout")
    try:
        try:
            _apply(doc, job)
        finally:
            record.EndCustomRecord()
        _check(before, _stories(doc), job)
        after = _stamp(stamp[0], doc)
    except Exception:
        # A failed first write must never undo the user's preceding edit.
        try:
            if record.IsRecordingCustomRecord:
                raise ValueError
            try:
                changed = _stamp(stamp[0], doc) != stamp
            except Exception:
                changed = not doc.Saved  # it was saved before the record began
                if not changed:
                    raise
            if changed and (not doc.Undo(1) or _stamp(stamp[0], doc) != stamp):
                raise ValueError
        except Exception:
            raise ActionError("Word couldn't confirm the rollback. Check the open document before saving.")
        raise ActionError("I couldn't verify the layout, so I left the document as it was.")
    if after != stamp:
        brain.deeds.did("set out the open Word document", {"do": "essay", "stamp": after, "was": stamp}, kept=False)


def undo(brain, how):
    stamp = how["stamp"]
    doc, _, here = current(brain, Path(stamp[1]), saved=False)
    if here != stamp or not doc.Undo(1):
        raise ActionError(_CHANGED)
    if _stamp(stamp[0], doc)[-1] != how["was"][-1]:  # something of theirs was on top, though it left the same words
        doc.Redo(1)
        raise ActionError("I couldn't put just my layout back. Use Undo in Word.")
    return "Back as it was."
