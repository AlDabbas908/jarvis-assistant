"""Excel for Mac. The workbook stays open and unsaved by Jarvis.

Keep the same in-memory undo tickets as the Windows adapter. A ticket is for
specific ranges in one workbook, never for Excel's global Undo command.
"""
from __future__ import annotations

import json
import uuid
from dataclasses import dataclass

from ..actions.pc import ActionError
from ..excel_table import CHANGED, LIMIT, SIMPLE, Table, changed_rows, check_move, literal, summary, transaction
from ..making.sheet import _letters
from . import native, osa
from .excel_script import script
from .office import disk_path

OPEN = "Open a saved workbook in Microsoft Excel for Mac and select a cell in the table. I can't edit Numbers."
BUSY = "Excel couldn't answer. Finish editing the cell or close the dialog and try again."
_ERRORS = {
    "closed": OPEN, "busy": BUSY, "changed": CHANGED, "merged": SIMPLE, "large": SIMPLE + LIMIT,
    "many": "Choose up to twenty sheets.", "grouped": "Select just one sheet tab in Excel.",
    "readonly": "Use a writable workbook with AutoSave off.", "protected": "That sheet is protected. I left it alone.",
    "hidden": "Choose a visible sheet and show all rows first.", "pivot": "I leave pivot tables alone.",
    "mixed": "Those cells have mixed formats. I left them alone.", "epoch": "I can't work with the 1904 date system yet.",
}


class Interrupted(ActionError):
    """The bridge may have written something but supplied no verifiable state."""


def _address(r, c, h, w):
    first = f"{_letters(c - 1)}{r}"
    return first if h == w == 1 else f"{first}:{_letters(c + w - 2)}{r + h - 1}"


def _matrix(rows):
    # Excel for Mac returns an empty string for a blank cell.
    return tuple(tuple(None if v == "" else v for v in row) for row in rows)


def _payload(rows):
    return [[v if v is not None else "" for v in row] for row in literal(rows)]


def _table(key, item):
    name, top, left, height, start, values, formulas, structured, total_at, objects = item
    if objects and not structured:
        raise ActionError("Choose a single Excel table without neighbouring data.")
    rows, formulas = _matrix(values), _matrix(formulas)
    lo = top - start
    end = lo + height
    if lo == 2 and summary(rows[0], formulas[0], start):
        lo = 0
    for i in range(end + 1, len(rows)):
        if not summary(rows[i], formulas[i], start + i):
            break
        end = i + 1
    return Table(key, name, start + lo, left, rows[lo:end], formulas[lo:end], structured, total_at)


class MacExcel:
    def __init__(self, pc):
        self.copies = {}

    def front(self):
        try:
            w = next(iter(native.on_screen()), None)
            if w and native.exe_of(w["app"]) in ("excel.exe", "numbers.exe"):
                return w["pid"], w["id"], w["app"]
        except (ActionError, ImportError, OSError):
            pass
        return None

    def call(self, op, verb, args, expected=None):
        window = self.front()
        if not window or native.exe_of(window[2]) != "excel.exe":
            raise ActionError(OPEN)
        if expected and window != expected:
            raise ActionError(CHANGED)
        try:
            result = osa(script(op), verb, op, own_handler=True, timeout=90, input_text=json.dumps(args, allow_nan=False))
        except ActionError as e:
            if "Automation" in str(e):
                raise ActionError("Allow Microsoft Excel under Terminal in System Settings, Privacy and Security, Automation. Then restart Jarvis.") from e
            raise Interrupted(BUSY) from e
        if result in _ERRORS:
            raise ActionError(_ERRORS[result])
        if result in ("filtered", "formulas", "comments", "colours"):
            check_move(op, filtered=result == "filtered", hidden=False, formulas=result == "formulas",
                       comments=result == "comments", colours=result == "colours")
            raise ActionError(SIMPLE)
        if result == "unknown":
            raise Interrupted("Excel stopped before I could verify the changed cells.")
        try:
            value = json.loads(result)
            if not isinstance(value, list):
                raise ValueError
            if verb in ("apply", "restore") and (len(value) != 2 or value[0] not in ("done", "partial") or not isinstance(value[1], list)):
                raise ValueError
            return value
        except ValueError as e:
            raise Interrupted(BUSY) from e

    def read(self, many):
        window = self.front()
        try:
            path, active, tabs = self.call("read", "read", ["", "", many], window)
            local = disk_path(path)
            if not local or not local.startswith("/") or "://" in path:
                raise ActionError(OPEN)
            if not tabs or len(tabs) > (20 if many else 1):
                raise ActionError(SIMPLE)
            tables = [_table((window, path, active), tab) for tab in tabs]
            if not many and tables[0].sheet != active:
                raise ActionError(CHANGED)
            if any(t.heads != tables[0].heads for t in tables):
                raise ActionError("Choose one sheet. The headings don't match across sheets.")
            return tables
        except (ValueError, TypeError, IndexError, AttributeError) as e:
            raise ActionError(SIMPLE) from e

    def change(self, tables, op, plans, many):
        if self.read(many) != tables:
            raise ActionError(CHANGED)
        copies = [MacCopy(t, op, p) for t, p in zip(tables, plans, strict=True)]
        return transaction(self.copies, copies, lambda name: self)

    def undo(self, ticket):
        copies = self.copies[ticket]
        for c in copies:
            if c.inspect(self) != c.after:
                raise ActionError(CHANGED)
        for c in reversed(copies):
            c.restore(self)
        del self.copies[ticket]
        return "I've put Excel back as it was."


@dataclass
class MacCopy:
    table: Table
    op: str
    plan: tuple
    before: object = None
    after: object = None
    chart: str = ""
    uncertain: bool = False

    def send(self, excel, verb, arg="", expected=()):
        t = self.table
        window, path, active = t.book
        if any(word in path.casefold() for word in ("onedrive", "icloud", "mobile documents", "cloudstorage", "dropbox")):
            raise ActionError("Use a local workbook with AutoSave off.")
        checking = verb == "verify"
        bounds = (t.top, t.left, len(t.rows), len(t.heads)) if checking else t.bounds(self.op, self.plan)
        args = [path, active, t.sheet, _address(*bounds), arg, expected, t.structured]
        return excel.call("verify" if checking else self.op, verb, args, window)

    def inspect(self, excel):
        return self.send(excel, "inspect")

    def check(self, excel):
        t = self.table
        t.allow(self.op)
        self.before = state = self.inspect(excel)
        if self.op == "filter" and state:
            raise ActionError("Clear the existing filter and show all rows first.")
        if self.op in ("column", "total") and any(v not in ("", None) for grid in state for row in grid for v in row):
            raise ActionError("There's something where that would go. I won't write over it.")
        if self.op == "bold" and (len(state) != 1 or type(state[0]) is not bool):
            raise ActionError("The headings have mixed bold styles. I left them alone.")
        if self.op in ("sort", "duplicates", "dates"):
            expected = t.records[1:]
            if self.op == "dates":
                expected = tuple((row[self.plan[0]],) for row in expected)
            if _matrix(state[0]) != expected:
                raise ActionError(CHANGED)
        if self.op == "chart":
            self.chart = "Jarvis" + uuid.uuid4().hex
        self.verify(excel, original=True)

    def verify(self, excel, original=False):
        if self.table.totals:
            rows, formulas = self.send(excel, "verify")
            self.table.verify("original" if original else self.op, _matrix(rows), _matrix(formulas))

    def argument(self, undo=False):
        t, p = self.table, self.plan
        if self.op in ("sort", "duplicates", "dates"):
            rows = _matrix(self.before[0]) if undo else changed_rows(self.op, p)
            if self.op == "dates":
                return [_payload(rows), self.before[2] if undo else "yyyy-mm-dd"]
            return _payload(rows)
        if self.op == "chart":
            return [self.chart, p[0]]
        if self.op == "filter":
            return [p[0] + 1, p[1]]
        if undo:
            return self.before[0] if self.op in ("bold", "format") else ""
        if self.op == "column":
            r, c, h, _ = t.bounds(self.op, p)
            return [_address(r, c, 1, 1), _address(r + 1, c, h - 1, 1), "'" + p[2], p[1]]
        if self.op == "bold":
            return True
        return p[1]  # validated formula or number format

    def apply(self, excel):
        try:
            status, self.after = self.send(excel, "apply", self.argument(), self.before)
        except Interrupted:
            self.uncertain = True
            raise
        if status != "done":
            raise ActionError("Excel stopped partway through the change.")
        if self.op in ("sort", "duplicates", "dates"):
            if _matrix(self.after[0]) != changed_rows(self.op, self.plan):
                raise ActionError("Excel converted some of the values unexpectedly.")
        if self.op in ("column", "total"):
            start = int(self.op == "column")
            if not all(isinstance(r[0], str) and r[0].startswith("=") for r in self.after[1][start:]):
                raise ActionError("Excel didn't accept the formula.")
        if self.op == "chart" and not any(ch[0] == self.chart for ch in self.after):
            raise ActionError("Excel didn't create the chart.")
        if (self.op == "filter" and not self.after) or (self.op in ("bold", "format") and self.after != [self.argument()]):
            raise ActionError("Excel didn't apply the change.")

    def restore(self, excel):
        if self.uncertain:
            raise Interrupted("Excel stopped before I could verify the changed cells.")
        if self.after is None or self.after == self.before:
            return
        status, state = self.send(excel, "restore", self.argument(undo=True), self.after)
        if status != "done":
            raise ActionError("Excel couldn't restore the original cells. Check the workbook before saving.")
        if state != self.before:
            raise ActionError("Excel couldn't verify the restored cells.")
