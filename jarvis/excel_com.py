"""Excel through the running instance only. No COM objects live past the call or cross threads."""
from __future__ import annotations

import uuid
from contextlib import contextmanager
from dataclasses import dataclass

from .actions.pc import ActionError

OPEN = "Put the table in front of you in the Windows desktop version of Excel and select a cell in it."
CHANGED = "The workbook, selection or data changed. I left it alone."
SIMPLE = "Select a plain rectangular table with unique headings and no merged cells."


def _check(sheet):
    if sheet.ProtectContents or sheet.ProtectDrawingObjects or sheet.ProtectScenarios:
        raise ActionError("That sheet is protected. I left it alone.")


def _range(sheet, top, left, height, width):
    return sheet.Range(sheet.Cells(top, left), sheet.Cells(top + height - 1, left + width - 1))


def _matrix(area):
    value = area.Value2
    return value if isinstance(value, tuple) else ((value,),)


def _write(area, rows):
    # Even a literal '=...' or '+...' from an imported file stays text when put back.
    area.Value2 = tuple(tuple("'" + v if isinstance(v, str) else v for v in row) for row in rows)


@dataclass(frozen=True)
class Table:
    book: tuple
    sheet: str
    top: int
    left: int
    rows: tuple
    formulas: tuple

    def area(self, sheet, op, plan):
        r, c = self.top, self.left
        h, w = len(self.rows), len(self.rows[0])
        if op == "column":
            return _range(sheet, r, c + w, h, 1)
        if op == "total":
            return _range(sheet, r + h, c + plan[0], 1, 1)
        if op in ("format", "dates"):
            return _range(sheet, r + 1, c + plan[0], h - 1, 1)
        if op in ("sort", "duplicates"):
            return _range(sheet, r + 1, c, h - 1, w)
        return _range(sheet, r, c, h, w)


@dataclass
class Copy:
    table: Table
    op: str
    plan: tuple
    before: object = None
    after: object = None
    chart: str = ""

    def state(self, sheet, area):
        if self.op == "chart":
            return tuple((ch.Name, ch.Index) for ch in sheet.ChartObjects())
        if self.op == "filter":
            if not sheet.AutoFilterMode:
                return None
            f = sheet.AutoFilter
            return f.Range.Address, tuple((i, item.Criteria1, item.Operator) for i, item in enumerate(f.Filters) if item.On)
        return area.Formula, area.NumberFormat, area.HasFormula

    def check(self, sheet):
        _check(sheet)
        area = self.table.area(sheet, self.op, self.plan)
        if area.MergeCells is not False or sheet.ListObjects.Count or sheet.PivotTables().Count:
            raise ActionError(SIMPLE + " I leave Excel tables and pivot tables alone.")
        if self.op in ("sort", "duplicates", "dates"):
            if area.HasFormula is not False or area.Hyperlinks.Count or area.EntireRow.Hidden is not False:
                raise ActionError("I can only move visible plain values, without formulas or links.")
        if self.op in ("sort", "duplicates") and getattr(getattr(sheet, "Comments", None), "Count", 0):
            raise ActionError("There are comments on that sheet, and they'd end up beside the wrong rows. I left it alone.")
        if self.op in ("sort", "duplicates") and any(getattr(getattr(area, part, None), "Color", 0) is None for part in ("Interior", "Font")):
            raise ActionError("Some of those rows are coloured by hand, and the colours wouldn't move with them. I left it alone.")
        if self.op == "filter" and (sheet.AutoFilterMode or area.EntireRow.Hidden is not False):
            raise ActionError("Clear the existing filter and show all rows first.")
        if self.op in ("column", "total") and (area.HasFormula is not False or any(v is not None for row in _matrix(area) for v in row)):
            raise ActionError("There's something where that would go. I won't write over it.")
        if self.op in ("format", "dates") and area.NumberFormat is None:
            raise ActionError("That column has mixed formats. I left it alone.")
        self.before = self.state(sheet, area)

    def apply(self, sheet):
        area = self.table.area(sheet, self.op, self.plan)
        p = self.plan
        if self.op == "chart":
            chart = sheet.ChartObjects().Add(area.Left + area.Width + 15, area.Top, 420, 260)
            self.chart = chart.Name
            chart.Chart.ChartType = p[0]
            chart.Chart.SetSourceData(area)
        elif self.op == "filter":
            area.AutoFilter(Field=p[0] + 1, Criteria1=p[1])
        elif self.op == "format":
            area.NumberFormat = p[1]
        elif self.op == "total":
            area.FormulaR1C1 = p[1]
        elif self.op == "column":
            area.Cells(1, 1).Value2 = p[2]
            data = _range(sheet, self.table.top + 1, self.table.left + p[0], len(self.table.rows) - 1, 1)
            data.FormulaR1C1 = p[1]
        else:
            rows = p[1]
            if self.op == "dates":
                area.NumberFormat = "yyyy-mm-dd"
            if self.op == "duplicates":
                rows += ((None,) * len(rows[0]),) * p[0]
            _write(area, rows)
            if _matrix(area) != rows:
                raise ActionError("Excel converted some of the values unexpectedly.")
        self.after = self.state(sheet, area)

    def restore(self, sheet):
        area = self.table.area(sheet, self.op, self.plan)
        if self.op == "chart":
            if self.chart:
                sheet.ChartObjects(self.chart).Delete()
        elif self.op == "filter":
            if sheet.AutoFilterMode:
                sheet.AutoFilterMode = False
        elif self.op in ("column", "total"):
            area.ClearContents()
        else:
            rows = self.table.rows[1:]
            if self.op in ("dates", "format"):
                area.NumberFormat = self.before[1]
                rows = tuple((row[self.plan[0]],) for row in rows)
            if self.op != "format":
                _write(area, rows)


class Excel:
    def __init__(self, pc):
        self.pc = pc
        self.copies = {}

    def front(self):
        from .in_front import make_in_front
        desk = make_in_front(self.pc)
        try:
            w = desk._window() if desk else None
        except (ActionError, AttributeError, ImportError, OSError):
            return 0
        return w.id if w and w.exe.lower() == "excel.exe" else 0

    @contextmanager
    def session(self, editing=False):
        try:
            import pythoncom
            from win32com.client import GetActiveObject
            pythoncom.CoInitialize()
            try:
                window = self.front()
                if not window:
                    raise ActionError(OPEN)
                app = GetActiveObject("Excel.Application")
                book = app.ActiveWorkbook
                if not book or int(app.Hwnd) != window or app.ActiveWindow.SelectedSheets.Count != 1:
                    raise ActionError(OPEN + " Select just one sheet tab.")
                if book.Date1904:
                    raise ActionError("I can't work with the 1904 date system yet.")
                if editing and (book.ReadOnly or getattr(book, "AutoSaveOn", False)):
                    raise ActionError("Use a writable workbook with AutoSave off. I haven't changed anything.")
                events = app.EnableEvents
                if editing:
                    app.EnableEvents = False
                try:
                    yield app, book
                finally:
                    if editing:
                        app.EnableEvents = events
            finally:
                pythoncom.CoUninitialize()
        except ActionError:
            raise
        except Exception as e:
            raise ActionError(OPEN + " I couldn't complete that operation.") from e

    @staticmethod
    def key(app, book):
        return app.Hwnd, book.FullName, book.ActiveSheet.Name

    def tables(self, app, book, many):
        sheets = list(book.Worksheets) if many else [book.ActiveSheet]
        if not sheets or len(sheets) > 20:
            raise ActionError("Choose up to twenty sheets.")
        out = []
        for sheet in sheets:
            _check(sheet)
            if sheet.Visible != -1:
                raise ActionError("There are hidden sheets. Choose one visible sheet instead.")
            area = sheet.UsedRange if many else app.ActiveCell.CurrentRegion
            if area.Rows.Count < 2 or area.Columns.Count > 100 or area.CountLarge > 500000 or area.MergeCells is not False:
                raise ActionError(SIMPLE + " I can check up to 500,000 cells in 100 columns.")
            rows = _matrix(area)
            if any(type(v) is int and -2146826300 <= v <= -2146826200 for row in rows for v in row):
                raise ActionError("There's an Excel error in the table. Fix it before I calculate with those values.")
            heads = rows[0]
            if not all(isinstance(v, str) and 0 < len(v.strip()) <= 100 for v in heads) or len(set(h.casefold() for h in heads)) != len(heads):
                raise ActionError(SIMPLE)
            if out and out[0].rows[0] != heads:
                raise ActionError("Choose one sheet. The headings don't match across sheets.")
            out.append(Table(self.key(app, book), sheet.Name, area.Row, area.Column, rows, area.Formula))
        return out

    def read(self, many):
        with self.session() as (app, book):
            return self.tables(app, book, many)

    def change(self, tables, op, plans, many):
        with self.session(True) as (app, book):
            if self.tables(app, book, many) != tables:
                raise ActionError(CHANGED)
            copies = [Copy(t, op, p) for t, p in zip(tables, plans)]
            for c in copies:
                c.check(book.Worksheets(c.table.sheet))
            started = []
            try:
                for c in copies:
                    started.append(c)
                    c.apply(book.Worksheets(c.table.sheet))
            except Exception as e:
                incomplete = False
                for c in reversed(started):
                    try:
                        c.restore(book.Worksheets(c.table.sheet))
                    except Exception:
                        incomplete = True
                if incomplete:
                    raise ActionError("Excel couldn't restore every sheet. Check the workbook before saving.") from e
                raise ActionError("Excel couldn't do that. I put the table back.") from e
            ticket = uuid.uuid4().hex
            self.copies[ticket] = copies
            return ticket

    def undo(self, ticket):
        copies = self.copies[ticket]
        with self.session(True) as (app, book):
            if self.key(app, book) != copies[0].table.book:
                raise ActionError("Go back to the same workbook and sheet first.")
            for c in copies:
                sheet = book.Worksheets(c.table.sheet)
                _check(sheet)
                if c.after != c.state(sheet, c.table.area(sheet, c.op, c.plan)):
                    raise ActionError(CHANGED)
            for c in reversed(copies):
                c.restore(book.Worksheets(c.table.sheet))
            del self.copies[ticket]
        return "I've put Excel back as it was."
