"""Comment threads in a saved .docx. Only a new, checked copy ever gets written.

A comment id, never a search for the quoted words, identifies the range. Keep its
markers and references in place, including other comments on those same words.
"""
from __future__ import annotations

import copy
import os
import tempfile
import zipfile
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from lxml import etree as xml

from . import word_edit, wordfile
from .actions.pc import ActionError
from .file_work import publish
from .making.finish import WORD, _W
from .making.translate import source_stamp
from .making.write import free
from .selection import MAX_CHANGE

_PARA = "{http://schemas.microsoft.com/office/word/2010/wordml}paraId"
_EX = "{http://schemas.microsoft.com/office/word/2012/wordml}"
_EXTENDED = "word/commentsExtended.xml"
_COMMENTS = "word/comments.xml"
_ID = _W + "id"
_START, _END, _REF = (_W + tag for tag in ("commentRangeStart", "commentRangeEnd", "commentReference"))
_SAVE = "Save the document in Word first, then ask me again."
_LOCKED = "That document is read-only or protected. Save an editable Word copy first."
_MISSING = "The words aren't there any more."
_RICH = "I can't change that safely. Please edit it yourself in Word."
_ONLY = "I can only go through comments in Word documents so far."
_CHANGED = word_edit._CHANGED + " Start the comments again to read the new version."


@dataclass(frozen=True)
class Comment:
    key: int
    author: str
    words: str
    text: str
    replies: tuple[tuple[str, str], ...] = ()
    resolved: bool = False
    problem: str = ""


@dataclass(frozen=True)
class Change:
    key: int
    text: str = ""
    resolve: bool = False
    reply: str = ""
    date: str = field(default_factory=lambda: datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))


def problem(words):
    if not words.strip():
        return _MISSING
    if len(words) > MAX_CHANGE or wordfile._CITED.search(words) or any(ord(c) < 32 for c in words):
        return _RICH
    return ""


def _read(z, part):
    if z.getinfo(part).file_size > wordfile.MAX_BYTES:
        raise ActionError("That Word document is too large.")
    root = xml.fromstring(z.read(part), xml.XMLParser(resolve_entities=False, no_network=True))
    if root.getroottree().docinfo.doctype:
        raise ActionError(_RICH)
    return root


def _said(node):
    return (node.get(_W + "author") or "Someone",
            " ".join("".join(t.text or "" for t in p.iter(_W + "t")) for p in node.iter(_W + "p")).strip())


def _para(node):
    return list(node.iter(_W + "p"))[-1]


def _on(value):
    return value in ("true", "on", "1")


def _anchors(body):
    """Walk once, including tables and ranges crossing paragraphs. Only whole runs directly in one body paragraph can change."""
    places, opened, starts, ends, refs = {}, {}, {}, {}, defaultdict(int)
    parts = []
    for node in body.iter():
        tag = node.tag
        if tag in (_START, _END, _REF):
            key = int(node.get(_ID))
            if tag == _REF:
                refs[key] += 1
            elif tag == _START:
                starts[key] = node if key not in starts else None
                opened[key] = len(parts)
            else:
                ends[key] = node if key not in ends else None
                if key in opened:
                    places[key] = "".join(parts[opened.pop(key):])
        elif tag == _W + "t":
            parts.append(node.text or "")
        elif tag in (_W + "p", _W + "tab", _W + "br", _W + "cr"):
            parts.append("\n")
        elif tag in (_W + "drawing", _W + "pict", _W + "object"):
            parts.append("[picture]")
    return {k: (places[k], starts[k], ends[k], refs[k]) for k in starts if k in places}


def _runs(start, end, refs, body):
    if start is None or end is None or refs != 1:
        return []
    p = start.getparent()
    if p.tag != _W + "p" or p is not end.getparent() or p.getparent() is not body:
        return []
    runs, boundary = [], False
    for node in p[p.index(start) + 1:p.index(end)]:
        if node.tag == _W + "proofErr":
            continue
        if node.tag in (_START, _END) or node.tag == _W + "r" and node.find(_REF) is not None:
            # Coextensive ranges are fine. A marker inside the words would move across text.
            boundary = bool(runs)
            continue
        if boundary or node.tag != _W + "r" or any(c.tag not in (_W + "rPr", _W + "t") for c in node):
            return []
        runs.append(node)
    if not runs:
        return []
    styles = {xml.tostring(s, with_tail=False) if (s := r.find(_W + "rPr")) is not None else b"" for r in runs}
    if len(styles) != 1 or any(t in next(iter(styles)) for t in (b"vertAlign", b"vanish", b"rPrChange")):
        return []
    return runs


class Package:
    def __init__(self, z):
        names = z.namelist()
        if len(set(names)) != len(names) or sum(i.file_size for i in z.infolist()) > 4 * wordfile.MAX_BYTES:
            raise ActionError(_RICH)
        self.main = wordfile.word_part(z)
        self.doc = _read(z, self.main)
        self.body = self.doc.find(_W + "body")
        self.parts = {}
        self.nodes = {}
        self.ext = _read(z, _EXTENDED) if _EXTENDED in names else None
        if _COMMENTS in names:
            self.comments = _read(z, _COMMENTS)
            for c in self.comments.findall(_W + "comment"):
                key = int(c.get(_ID))
                if key in self.nodes:
                    raise ActionError(_RICH)
                self.nodes[key] = c
        if "word/settings.xml" in names:
            settings = _read(z, "word/settings.xml")
            if any(_on(p.get(_W + "enforcement", "1")) for p in settings.findall(_W + "documentProtection")):
                raise ActionError(_LOCKED)
        # A field may begin outside a marked range and end inside or beyond it.
        self.fields = next(self.body.iter(_W + "fldChar"), None) is not None
        self.z = z

    def threads(self):
        ids = {}
        for key, c in self.nodes.items():
            pid = _para(c).get(_PARA)
            if pid:
                if pid in ids:
                    raise ActionError(_RICH)
                ids[pid] = key
        parents, done, replies = {}, set(), defaultdict(list)
        if self.ext is not None:
            for e in self.ext.findall(_EX + "commentEx"):
                key = ids.get(e.get(_EX + "paraId"))
                parent = e.get(_EX + "paraIdParent")
                if key is not None and parent:
                    parents[key] = ids.get(parent)
                if key is not None and _on(e.get(_EX + "done")):
                    done.add(key)
        for key, parent in parents.items():
            seen = {key}
            while parent in parents and parent not in seen:
                seen.add(parent)
                parent = parents[parent]
            replies[parent].append(_said(self.nodes[key]))
        anchors = _anchors(self.body)
        for key in dict.fromkeys([*anchors, *self.nodes]):
            if key in parents or key not in self.nodes:
                continue
            author, text = _said(self.nodes[key])
            words = anchors[key][0] if key in anchors else ""
            why = problem(words)
            if not why and (self.fields or not self._at(anchors[key])):
                why = _RICH
            yield Comment(key, author, words, text, tuple(replies[key]), key in done, why)

    def _at(self, anchor):
        words, start, end, refs = anchor
        runs = _runs(start, end, refs, self.body)
        return runs if "".join(t.text or "" for r in runs for t in r.iter(_W + "t")) == words else []

    def apply(self, change):
        if change.text:
            anchor = _anchors(self.body)[change.key]
            runs = self._at(anchor)
            if not runs or self.fields or problem(anchor[0]):
                raise ActionError(_RICH)
            last = max((int(n.get(_ID)) for n in self.doc.iter() if n.get(_ID)), default=0)
            where = runs[0].getparent()
            at = where.index(runs[0])
            deleted, added = (xml.Element(_W + tag, {_ID: str(last + i), _W + "date": change.date, _W + "author": "Jarvis"})
                              for i, tag in enumerate(("del", "ins"), 1))
            run = xml.SubElement(added, _W + "r")
            style = runs[0].find(_W + "rPr")
            if style is not None:
                run.append(copy.deepcopy(style))
            xml.SubElement(run, _W + "t", {"{http://www.w3.org/XML/1998/namespace}space": "preserve"}).text = change.text
            for old in runs:
                deleted.append(old)
                for t in old.findall(_W + "t"):
                    t.tag = _W + "delText"
            where.insert(at, deleted)
            where.insert(at + 1, added)
            self.parts[self.main] = self.doc
        if change.resolve:
            self._status(self.nodes[change.key]).set(_EX + "done", "1")
        if change.reply:
            self._reply(change)

    def _reply(self, change):
        """A local reply in a copy only. Link it by paragraph id, with the same anchors as its parent."""
        parent = self._status(self.nodes[change.key])
        _, start, end, count = _anchors(self.body).get(change.key, (None, None, None, 0))
        if start is None or end is None or count != 1:
            raise ActionError(_RICH)
        ref = next(n for n in self.body.iter(_REF) if int(n.get(_ID)) == change.key).getparent()
        if ref.tag != _W + "r" or ref.getparent().tag != _W + "p":
            raise ActionError(_RICH)
        key = max(self.nodes) + 1
        node = xml.SubElement(self.comments, _W + "comment", {_ID: str(key), _W + "author": "Jarvis", _W + "date": change.date})
        self.nodes[key] = node
        para = xml.SubElement(node, _W + "p")
        xml.SubElement(xml.SubElement(para, _W + "r"), _W + "annotationRef")
        xml.SubElement(xml.SubElement(para, _W + "r"), _W + "t").text = change.reply
        self._status(node).set(_EX + "paraIdParent", parent.get(_EX + "paraId"))
        start.addnext(xml.Element(_START, {_ID: str(key)}))
        end.addprevious(xml.Element(_END, {_ID: str(key)}))
        marker = xml.Element(_W + "r")
        xml.SubElement(marker, _REF, {_ID: str(key)})
        ref.addnext(marker)
        self.parts[self.main] = self.doc

    def _status(self, node):
        # Older files have comments.xml alone. Word 2013 and later link the status by the last paragraph's id.
        if self.ext is None:
            self.ext = xml.Element(_EX + "commentsEx", nsmap={"w15": _EX[1:-1]})
            rel = "word/_rels/" + Path(self.main).name + ".rels"
            types = "[Content_Types].xml"
            links, kinds = _read(self.z, rel), _read(self.z, types)
            link = "http://schemas.microsoft.com/office/2011/relationships/commentsExtended"
            rid = "rIdJarvisComments"
            if any(r.get("Type") == link or r.get("Id") == rid for r in links):
                raise ActionError(_RICH)
            xml.SubElement(links, links.tag.removesuffix("s"), Id=rid, Type=link, Target="commentsExtended.xml")
            xml.SubElement(kinds, kinds.tag.replace("}Types", "}Override"), PartName="/" + _EXTENDED,
                           ContentType="application/vnd.ms-word.commentsExtended+xml")
            self.parts.update({rel: links, types: kinds})
        para = _para(node)
        pid = para.get(_PARA)
        if not pid:
            taken = {p.get(_PARA) for p in self.comments.iter(_W + "p")}
            pid = next(f"{i:08X}" for i in range(1, len(taken) + 2) if f"{i:08X}" not in taken)
            para.set(_PARA, pid)
            self.parts[_COMMENTS] = self.comments
        entry = next((e for e in self.ext.findall(_EX + "commentEx") if e.get(_EX + "paraId") == pid), None)
        if entry is None:
            entry = xml.SubElement(self.ext, _EX + "commentEx", {_EX + "paraId": pid})
        self.parts[_EXTENDED] = self.ext
        return entry

    def write(self, to):
        parts = {n: xml.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True) for n, root in self.parts.items()}
        wordfile.copy_with(self.z, to, parts)
        if _EXTENDED in parts and _EXTENDED not in self.z.namelist():
            with zipfile.ZipFile(to, "a", zipfile.ZIP_DEFLATED) as out:
                out.writestr(_EXTENDED, parts[_EXTENDED])


class File:
    """The source and the working copy must both still match. Undo replays only this round's remaining fixes."""
    def __init__(self, path):
        self.source = self.path = Path(path)
        if self.path.suffix.lower() != WORD:
            raise ActionError(_ONLY)
        self.original = self.stamp = source_stamp(self.path)
        if not self.stamp or not self.path.stat().st_mode & 0o222:
            raise ActionError(_LOCKED)
        self.changes = []
        with zipfile.ZipFile(self.path) as z:
            self.comments = list(Package(z).threads())
        self.check()

    def check(self):
        if not self.stamp or source_stamp(self.source) != self.original or self.path != self.source and source_stamp(self.path) != self.stamp:
            raise ActionError(_CHANGED)

    def change(self, change):
        self._write([*self.changes, change], change)

    def undo(self, n):
        self._write(self.changes[:-n])

    def _write(self, changes, new=None):
        self.check()
        first = self.source == self.path
        to = free(self.source.parent, self.source.stem + " - reviewed", WORD) if first else self.path
        with tempfile.TemporaryDirectory(dir=to.parent, prefix=".jarvis-") as tmp:
            part = Path(tmp) / "review.docx"
            with zipfile.ZipFile(self.path if new else self.source) as z:
                doc = Package(z)
                for change in [new] if new else changes:
                    doc.apply(change)
                doc.write(part)
            with zipfile.ZipFile(part) as z:
                comments = list(Package(z).threads())
            if [c.key for c in comments] != [c.key for c in self.comments]:
                raise ActionError(_RICH)
            if new:
                before = next(c for c in self.comments if c.key == new.key)
                after = next(c for c in comments if c.key == new.key)
                replies = before.replies + ((("Jarvis", new.reply),) if new.reply else ())
                if after.words != (new.text or before.words) or after.replies != replies or after.resolved != (before.resolved or new.resolve):
                    raise ActionError(_RICH)
            self.check()
            if first:
                publish(part, to)
            else:
                os.replace(part, to)
        self.path, self.stamp = to, source_stamp(to)
        self.comments, self.changes = comments, changes


def _items(collection):
    return (collection.Item(i) for i in range(1, collection.Count + 1))


def _scope_problem(r):
    if why := problem(r.Text or ""):
        return why
    if r.StoryType != 1 or r.Paragraphs.Count != 1 or r.Information(12):  # wdWithInTable
        return _RICH
    if any(getattr(r, kind).Count for kind in ("OMaths", "InlineShapes", "Footnotes", "Endnotes", "Fields",
                                               "ContentControls", "Tables", "Revisions", "Hyperlinks")):
        return _RICH
    if any(getattr(r.Font, how) == word_edit._MIXED for how in ("Bold", "Italic", "Underline")):
        return _RICH
    return ""


def _thread(index, c, blocked):
    replies = tuple((str(r.Author), str(r.Range.Text)) for r in _items(c.Replies))
    words = ""
    try:
        scope = c.Scope
        words = scope.Text or ""
        why = _RICH if blocked else _scope_problem(scope)
    except Exception:  # an orphan can still have a readable note
        why = _RICH if words else _MISSING
    return Comment(index, str(c.Author), words, str(c.Range.Text), replies, bool(c.Done), why)


def _threads(doc):
    # A field can cross the boundary. A floating picture can be anchored outside its visible position.
    blocked = doc.Fields.Count or doc.Shapes.Count
    return [_thread(i, c, blocked) for i, c in enumerate(_items(doc.Comments), 1) if c.Ancestor is None]


class Window:
    """Reacquire Word on each turn. A COM proxy must never cross threads."""
    def __init__(self, front):
        self.front = front
        self.before = []
        _, _, self.stamp, self.comments = self._open(first=True)

    def _open(self, first=False):
        hwnd, doc, record = self.front()
        if doc.ReadOnly or doc.ProtectionType != -1:
            raise ActionError(_LOCKED)
        if not doc.Path or first and not doc.Saved:
            raise ActionError(_SAVE)
        if record.IsRecordingCustomRecord:
            raise ActionError("Word is in the middle of another change.")
        comments = _threads(doc)
        return doc, record, word_edit._stamp(hwnd, doc), comments

    def check(self):
        doc, record, stamp, comments = self._open()
        if stamp != self.stamp or comments != self.comments:
            raise ActionError(_CHANGED)
        return doc, record

    def change(self, change):
        doc, record = self.check()
        if change.reply:
            raise ActionError("Save and select the file to add a reply in a private copy.")
        item = next(c for c in self.comments if c.key == change.key)
        thread = doc.Comments.Item(change.key)
        if change.text and (item.problem or thread.Scope.Text != item.words):
            raise ActionError(_RICH)
        original = doc.Content.Text
        revisions, tracking = doc.Revisions.Count, doc.TrackRevisions
        record.StartCustomRecord("Jarvis Word comment")
        try:
            try:
                if change.text:
                    r = thread.Scope
                    before, after = doc.Range(0, r.Start).Text, doc.Range(r.End, doc.Content.End).Text
                    doc.TrackRevisions = True
                    if not doc.TrackRevisions:
                        raise ActionError(_RICH)
                    part = word_edit.Part(r.Start, r.End, item.words, 0)
                    word_edit._apply(doc, word_edit.Edit("rewrite", "passage"), part, None, change.text)
                    # In a view showing deletions, the deleted text can still be present in Range.Text.
                    if doc.Revisions.Count <= revisions or doc.Content.Text not in (
                            before + change.text + after, before + item.words + change.text + after,
                            before + change.text + item.words + after):
                        raise ActionError(_RICH)
                if change.resolve:
                    thread.Done = True
            finally:
                try:
                    if doc.TrackRevisions != tracking:
                        doc.TrackRevisions = tracking
                finally:
                    record.EndCustomRecord()
            comments = _threads(doc)
            if len(comments) != len(self.comments):
                raise ActionError(_RICH)
            for was, now in zip(self.comments, comments):
                if (was.author, was.text, was.replies) != (now.author, now.text, now.replies) or \
                        now.resolved != (was.resolved or was.key == change.key and change.resolve):
                    raise ActionError(_RICH)
                if now.key == change.key and change.text and change.text not in now.words:
                    raise ActionError(_RICH)
        except Exception:
            # A failed write must never undo the user's preceding edit.
            if not record.IsRecordingCustomRecord and (doc.Content.Text != original or doc.Revisions.Count != revisions
                                                       or change.resolve and thread.Done != item.resolved):
                if not doc.Undo(1) or word_edit._stamp(self.stamp[0], doc) != self.stamp:
                    raise ActionError("Word couldn't roll back that edit. Check it before going on.")
            raise
        self.before.append((self.stamp, self.comments))
        self.stamp, self.comments = word_edit._stamp(self.stamp[0], doc), comments

    def undo(self, n):
        for _ in range(n):
            doc, _ = self.check()
            if not self.before or not doc.Undo(1):
                raise ActionError("Word couldn't undo that change. Check the document before going on.")
            self.stamp, self.comments = self.before.pop()
            if word_edit._stamp(self.stamp[0], doc) != self.stamp:
                raise ActionError("Word didn't undo just that change. Check the document before going on.")
