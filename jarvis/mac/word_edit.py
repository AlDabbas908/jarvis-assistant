"""Word's main story, without launching it, using the selection to type, or going through the clipboard."""
from __future__ import annotations

import hashlib
import json
import re

from ..actions.pc import ActionError
from ..word_edit import _CHANGED, _MIXED_LOOK, _MOVED, _indices, _length, _sentence_span
from . import native, osa

_OPEN = "Open a document in Microsoft Word and bring it to the front. I can't edit Pages."
_DIALOG = "Close the dialog in Word first, then try again."
_RISK = "Word couldn't put everything back. Check the document before you go on."
_ERRORS = {
    "open": _OPEN, "changed": _CHANGED, "moved": _MOVED, "mixed": _MIXED_LOOK,
    "dialog": _DIALOG, "check": _RISK,
    "many": "I need just one document open in Microsoft Word. Close the others first.",
    "locked": "I need an editable Word document. This one is read-only or protected.",
    "tracking": "I need a document with Track Changes off and no outstanding revisions.",
    "stopped": "Word changed more than I meant. I stopped the edit and put it back.",
    "format": "I can't safely keep the formatting of that passage. I've left it alone.",
}
for _thing in ("tables", "footnotes", "endnotes", "comments", "pictures", "fields"):
    _ERRORS[_thing] = f"I can't edit this document safely because it contains {_thing}."


def _window():
    w = next(iter(native.on_screen()), None)
    if not w or native.exe_of(w["app"]) != "winword.exe":
        raise ActionError(_OPEN)
    element = native.ax_windows(w["pid"]).get(w["id"])
    if (element is None or not native.described(element)["standard"] or native.get(element, "AXModal")
            or native.get(element, "AXSheets") or native.get(element, "AXFocused") is False):
        raise ActionError(_DIALOG)
    return w["pid"], w["id"]


# JSON protects paragraph marks from subprocess's newline conversion. NSString and Word both
# address UTF-16 code units. No text, filename or formatting from the document is script source.
_SCRIPT = '''
use framework "Foundation"
use scripting additions

on packed(xs)
    set buf to current application's NSJSONSerialization's dataWithJSONObject:xs options:0 |error|:(missing value)
    return (current application's NSString's alloc()'s initWithData:buf encoding:4) as text
end packed

on exact(x, y)
    return ((current application's NSString's stringWithString:x)'s isEqualToString:y) as boolean
end exact

on checkedDoc()
    if application "Microsoft Word" is not running then error "open"
    tell application "Microsoft Word"
        if not frontmost or (count documents) is 0 then error "open"
        if (count documents) is not 1 then error "many"
        set d to active document
        if (read only of d) or (protection type of d is not no protection) then error "locked"
        if (track revisions of d) or (count revisions of d) > 0 then error "tracking"
        if (count tables of d) > 0 then error "tables"
        if (count footnotes of d) > 0 then error "footnotes"
        if (count endnotes of d) > 0 then error "endnotes"
        if (count comments of d) > 0 then error "comments"
        if (count inline shapes of d) > 0 or (count shapes of d) > 0 then error "pictures"
        if (count fields of d) > 0 then error "fields"
        return d
    end tell
end checkedDoc

on chosenRange(d, pair)
    tell application "Microsoft Word"
        set lo to item 1 of pair
        set hi to item 2 of pair
        set r to create range d start lo end hi
        if (start of content of r) is not lo or (end of content of r) is not hi then error "changed"
        return r
    end tell
end chosenRange

on checkSelection(pair)
    if pair is {} then return
    tell application "Microsoft Word"
        set r to text object of selection
        if (story type of r) is not main text story or (start of content of r) is not item 1 of pair or (end of content of r) is not item 2 of pair then error "moved"
    end tell
end checkSelection

on fontLook(r)
    tell application "Microsoft Word"
        set f to font object of r
        set u to underline of f
        if u is underline none then
            set ul to 0
        else if u is underline single then
            set ul to 1
        else
            error "mixed"
        end if
        set b to bold of f
        set i to italic of f
        if b is missing value or i is missing value or b is 9999999 or i is 9999999 then error "mixed"
        set nm to name of f
        set sz to font size of f
        if nm is missing value or nm is "" or sz is 9999999 then error "format"
        return {nm, sz, b as integer, i as integer, ul}
    end tell
end fontLook

on paraLook(r)
    tell application "Microsoft Word"
        set f to paragraph format of r
        set kinds to {align paragraph left, align paragraph right, align paragraph center, align paragraph justify}
        repeat with k from 1 to count kinds
            if alignment of f is item k of kinds then return {name local of style of r, k as integer, left indent of f, right indent of f, first line indent of f, space before of f, space after of f}
        end repeat
        error "format"
    end tell
end paraLook

on lookAt(d, spans)
    set looks to {}
    repeat with span in spans
        set r to my chosenRange(d, span)
        if item 3 of span is "p" then
            set end of looks to my paraLook(r)
        else
            set end of looks to my fontLook(r)
        end if
    end repeat
    return looks
end lookAt

on putLook(d, span, vals)
    set r to my chosenRange(d, span)
    tell application "Microsoft Word"
        if item 3 of span is "p" then
            set kinds to {align paragraph left, align paragraph right, align paragraph center, align paragraph justify}
            if (name local of style of r) is not (item 1 of vals) then set style of r to style (item 1 of vals) of d
            set f to paragraph format of r
            set alignment of f to item (item 2 of vals) of kinds
            set left indent of f to item 3 of vals
            set right indent of f to item 4 of vals
            set first line indent of f to item 5 of vals
            set space before of f to item 6 of vals
            set space after of f to item 7 of vals
        else
            set f to font object of r
            set name of f to item 1 of vals
            set font size of f to item 2 of vals
            set bold of f to ((item 3 of vals) is not 0)
            set italic of f to ((item 4 of vals) is not 0)
            if item 5 of vals is 0 then
                set underline of f to underline none
            else
                set underline of f to underline single
            end if
        end if
    end tell
end putLook

-- A paragraph move has a one-to-one mapping in both directions. Keep Word's
-- native records inside this script as well, including reading order, which
-- cannot be inferred from alignment, or from the language of the characters.
on wordFormat(d, span)
    set r to my chosenRange(d, span)
    tell application "Microsoft Word"
        if item 3 of span is "p" then return (get properties of paragraph format of r)
        return (get properties of font object of r)
    end tell
end wordFormat

on carryFormat(d, span, originalFormat)
    if my wordFormat(d, span) is originalFormat then return
    set r to my chosenRange(d, span)
    tell application "Microsoft Word"
        if item 3 of span is "p" then
            set properties of paragraph format of r to originalFormat
        else
            set properties of font object of r to originalFormat
        end if
    end tell
    if my wordFormat(d, span) is not originalFormat then error "stopped"
end carryFormat

on run argv
    set stepCount to 0
    try
        set op to item 1 of argv
        set buf to current application's NSFileHandle's fileHandleWithStandardInput()'s readDataToEndOfFile()
        set args to (current application's NSJSONSerialization's JSONObjectWithData:buf options:0 |error|:(missing value)) as list
        set d to my checkedDoc()
        tell application "Microsoft Word"
            set nm to full name of d
            set bodyText to content of text object of d
            set lastPos to end of content of text object of d
        end tell
        if op is "open" then return my packed({nm, bodyText, lastPos})
        if not my exact(nm, item 1 of args) then error "changed"
        if not my exact(bodyText, item 2 of args) then error "changed"
        set info to item 3 of args
        if op is "sentences" then
            set rows to {}
            tell application "Microsoft Word"
                set n to count sentences of d
                if info is {} then
                    repeat with k from 1 to n
                        set end of info to k
                    end repeat
                end if
                repeat with k in info
                    if k > 0 and k ≤ n then
                        set r to sentence k of d
                        set end of rows to {k as integer, start of content of r, end of content of r}
                    end if
                end repeat
            end tell
            return my packed(rows)
        end if
        if op is "select" then
            set r to my chosenRange(d, info)
            tell application "Microsoft Word" to select r
            return "[]"
        end if
        set {spans, sel} to info
        my checkSelection(sel)
        set wasLook to my lookAt(d, spans)
        if op is "inspect" then return my packed(wasLook)
        if op is not "apply" then error "changed"
        set was to bodyText
        set {looks, changes, restoreSpans, restoreLooks, showRange, watchSpans, moving} to item 4 of args
        set wanted to item 5 of args
        if not my exact(my packed(wasLook), my packed(looks)) then error "changed"
        set originals to {}
        if moving then
            try
                repeat with span in spans
                    set end of originals to my wordFormat(d, span)
                end repeat
            on error
                error "format"
            end try
        end if
        set d to my checkedDoc()
        my checkSelection(sel)
        set expected to current application's NSString's stringWithString:was
        tell application "Microsoft Word"
            repeat with w in changes
                set r to my chosenRange(d, w)
                set lo to item 1 of w
                set hi to item 2 of w
                set replacementText to item 3 of w
                if not frontmost or (count documents) is not 1 or not my exact(full name of active document, nm) or not my exact(content of text object of d, expected) then
                    if stepCount > 0 then return "check"
                    error "changed"
                end if
                set expected to expected's stringByReplacingCharactersInRange:{lo, hi - lo} withString:replacementText
                set stepCount to stepCount + 1
                set content of r to replacementText
                if not my exact(content of text object of d, expected) then error "stopped"
            end repeat
        end tell
        tell application "Microsoft Word"
            if not frontmost or not my exact(full name of active document, nm) then return "check"
        end tell
        repeat with k from 1 to count restoreSpans
            set span to item k of restoreSpans
            set vals to item k of restoreLooks
            if not my exact(my packed(my lookAt(d, {span})), my packed({vals})) then
                tell application "Microsoft Word"
                    if not frontmost or not my exact(full name of active document, nm) or not my exact(content of text object of d, expected) then return "check"
                end tell
                set stepCount to stepCount + 7
                my putLook(d, span, vals)
            end if
            if moving then
                set stepCount to stepCount + 1
                my carryFormat(d, span, item k of originals)
            end if
            tell application "Microsoft Word"
                if not my exact(content of text object of d, expected) then error "stopped"
            end tell
        end repeat
        set checkedLooks to my lookAt(d, restoreSpans)
        if not my exact(my packed(checkedLooks), my packed(restoreLooks)) then error "stopped"
        set r to my chosenRange(d, showRange)
        tell application "Microsoft Word"
            select r
            set actualText to content of text object of d
        end tell
        if not my exact(actualText, expected) or not my exact(actualText, wanted) then error "stopped"
        if watchSpans is not restoreSpans then set checkedLooks to my lookAt(d, watchSpans)
        return my packed({actualText, checkedLooks})
    on error msg number errNo
        if errNo is -1743 then error "Not authorized to send Apple events to Microsoft Word." number -1743
        if stepCount > 0 then
            try
                tell application "Microsoft Word"
                    if not frontmost or not my exact(full name of active document, nm) then return "check"
                    repeat stepCount times
                        if my exact(content of text object of d, was) then exit repeat
                        undo d times 1
                    end repeat
                    if not my exact(content of text object of d, was) then return "check"
                end tell
                if not my exact(my packed(my lookAt(d, spans)), my packed(wasLook)) then return "check"
                return "stopped"
            end try
            return "check"
        end if
        if msg is in {"open", "many", "locked", "tracking", "tables", "footnotes", "endnotes", "comments", "pictures", "fields", "changed", "moved", "mixed", "format"} then return msg
        return "dialog"
    end try
end run
'''


def _ask_word(op, *args):
    try:
        reply = osa(_SCRIPT, op, own_handler=True, timeout=60, input_text=_pack(args))
    except ActionError as e:
        if "Automation" in str(e):
            raise ActionError("macOS won't let me control Microsoft Word. In System Settings, Privacy and Security, "
                              "Automation, allow Microsoft Word under Terminal, then restart me.") from None
        raise
    if reply in _ERRORS:
        raise ActionError(_ERRORS[reply])
    return json.loads(reply)


def _pack(values):
    return json.dumps(values, ensure_ascii=False, separators=(",", ":"))


def _stamp(window, name, text):
    return window, name, hashlib.sha256(text.encode()).hexdigest()


def front():
    window = _window()
    name, text, end = _ask_word("open")
    # Only for addressing and checking the rest. No copy of the story goes in a job or undo record.
    if not text.endswith("\r") or end != _length(text) or re.search(r"[\x01-\x08\x0c\x13-\x15]", text):
        raise ActionError("I can't safely match the text in this document to Word's ranges.")
    return MacWord(window, name, text, end)


def _reverse(text, changes):
    """An inverse for just the changed ranges, even if Word gives each write its own undo step."""
    data = bytearray(text.encode("utf-16-le"))
    back = []
    for a, b, value in changes:
        back.append([a, a + _length(value), data[2*a:2*b].decode("utf-16-le")])
        data[2*a:2*b] = value.encode("utf-16-le")
    return back[::-1], data.decode("utf-16-le")


def _paragraphs(text):
    a = 0
    for i, m in enumerate(re.finditer(r"[^\r]*\r", text), 1):
        b = a + _length(m[0])
        yield i, a, b, m[0]
        a = b


def _paragraph_move(doc, job):
    """Word keeps a paragraph's look on its mark. Moving the last paragraph leaves its mark
    behind, so keep the marks on both sides of the cut and at the destination as well."""
    rows = list(_paragraphs(doc.text))
    source = job.part.number - 1
    order = list(range(len(rows)))
    order.pop(source)
    dest = len(rows) - 1 if job.edit.end else 0
    if job.edit.kind == "move":
        order.insert(dest, source)
    affected = {source, source - 1, source + 1}
    if job.edit.kind == "move":
        affected.add(dest)
    offsets, at = {}, 0
    for i in order:
        _, a, b, _ = rows[i]
        offsets[i] = at - a
        at += b - a
    for i in sorted(affected & set(range(len(rows)))):
        _, a, b, _ = rows[i]
        # Include the leading and trailing spaces without mistaking them for mixed emphasis.
        areas = [(a, a, "p"), (b - 1, b, "f")]
        if i == source:
            bounds = (a, job.part.start, job.part.stop, b - 1)
            areas.extend((lo, hi, "f") for lo, hi in zip(bounds, bounds[1:]) if lo < hi)
        for lo, hi, kind in areas:
            yield [lo, hi, kind], [lo + offsets[i], hi + offsets[i], kind] if i in offsets else None


def _layout(doc, job, writes=(), show=None):
    """Pairs of ranges before and after. None means only restore this on undo."""
    edit, p, q = job.edit, job.part, job.other
    if edit.unit == "paragraph" and edit.kind in ("move", "cut"):
        yield from _paragraph_move(doc, job)
    elif edit.kind == "replace":
        by_start = {w.start: w for w in writes}
        shift = 0
        for part in job.matches:
            a = part.start + shift
            if w := by_start.get(part.start):
                shift += _length(w.value) - (part.stop - part.start)
            yield [part.start, part.stop, "f"], [a, part.stop + shift, "f"]
    elif edit.kind == "join":
        right = show[1] - (q.stop - q.start) if show else q.start
        yield [p.start, p.start, "p"], [p.start, p.start, "p"]
        if edit.unit == "paragraph":
            yield [q.start, q.start, "p"], None
            mark = doc.bounds("paragraph", p.number)[1] - 1
            bounds = (p.stop, mark, mark + 1, q.start)
        else:
            bounds = (p.stop, q.start)
        for lo, hi in zip(bounds, bounds[1:]):
            if lo < hi:
                yield [lo, hi, "f"], None
        yield [p.start, p.stop, "f"], [p.start, right - 1, "f"]
        yield [q.start, q.stop, "f"], [right, right + q.stop - q.start, "f"]
    else:
        a, b = show or (p.start, p.stop)
        if edit.kind == "rewrite":
            yield [p.start, p.start, "p"], [a, a, "p"]
        else:
            start, stop = _sentence_span(doc, p)
            if start < p.start:
                yield [start, p.start, "f"], None
            if stop > p.stop:
                yield [p.stop, stop, "f"], None
        yield [p.start, p.stop, "f"], None if edit.kind == "cut" else [a, b, "f"]


class MacWord:
    def __init__(self, window, name, text, end):
        self.window, self.name, self.text, self.end = window, name, text, end
        self.stamp = _stamp(window, name, text)
        self.data = text.encode("utf-16-le")
        self.sentences = {}
        self.looks = []

    def _call(self, op, *args):
        if _window() != self.window:
            raise ActionError(_CHANGED)
        return _ask_word(op, self.name, self.text, *args)

    def read(self, a, b):
        return self.data[2*a:2*b].decode("utf-16-le")

    def units(self, edit):
        if edit.unit == "paragraph":
            wanted = _indices(edit)
            for row in _paragraphs(self.text):
                if not wanted or row[0] in wanted:
                    yield row
                if wanted and row[0] >= wanted[-1]:
                    break
        else:
            # Let Word decide where sentences end. Do not guess from full stops or the display order.
            for i, a, b in self._call("sentences", _indices(edit)):
                self.sentences[i] = a, b
                yield i, a, b, self.read(a, b)

    def bounds(self, unit, number):
        if unit == "paragraph":
            return next((a, b, t) for i, a, b, t in _paragraphs(self.text) if i == number)
        if number not in self.sentences:
            ((i, a, b),) = self._call("sentences", [number])
            self.sentences[i] = a, b
        a, b = self.sentences[number]
        return a, b, self.read(a, b)

    def select(self, a, b):
        self._call("select", [a, b])

    def check(self, job):
        self.selection = [job.part.start, job.part.stop] if job.selected else []
        self.spans = [span for span, _ in _layout(self, job)]
        self.looks = self._call("inspect", [self.spans, self.selection])
        if job.looks is not None and job.looks != self.looks:
            raise ActionError(_CHANGED)
        job.looks = self.looks

    def _write(self, spans, selection, looks, changes, restore, values, show, watch, expected, moving):
        args = [looks, changes, restore, values, show, watch, moving]
        actual, now = self._call("apply", [spans, selection], args, expected)
        if actual != expected:
            raise ActionError(_RISK)
        return now

    def apply(self, job, writes, show, expected):
        changes = [[w.start, w.stop, w.value] for w in writes]
        back, _ = _reverse(self.text, changes)
        restore, values = [], []
        for (_, result), look in zip(_layout(self, job, writes, show), self.looks, strict=True):
            if result is not None:
                restore.append(result)
                values.append(look)
        watch = restore or [[show[0], show[0], "p"], [show[0], show[0], "f"]]
        moving = job.edit.kind == "move" and job.edit.unit == "paragraph"
        now = self._write(self.spans, self.selection, self.looks, changes, restore, values, show, watch, expected, moving)
        return {"stamp": _stamp(self.window, self.name, expected), "watch": watch, "now": now, "moving": moving,
                "original": self.stamp, "back": back, "spans": self.spans, "looks": self.looks,
                "show": [job.part.start, job.part.stop]}

    def undo(self, how):
        try:
            current = self._call("inspect", [how["watch"], []])
        except ActionError as e:
            if str(e) in (_MIXED_LOOK, _ERRORS["format"]):
                raise ActionError(_CHANGED) from None
            raise
        if current != how["now"]:
            raise ActionError(_CHANGED)
        _, expected = _reverse(self.text, how["back"])
        if _stamp(self.window, self.name, expected) != how["original"]:
            raise ActionError(_CHANGED)
        self._write(how["watch"], [], how["now"], how["back"], how["spans"], how["looks"],
                    how["show"], how["spans"], expected, how["moving"])
        return True
