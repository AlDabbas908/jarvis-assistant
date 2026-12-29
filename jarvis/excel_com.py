"""Excel through the running instance only. No COM objects live past the call or cross threads."""
from __future__ import annotations

import uuid
from contextlib import contextmanager
from dataclasses import dataclass

from .actions.pc import ActionError
from .excel_table import CHANGED, LIMIT, SIMPLE, Table, summary

OPEN = "Put the table in front of you in the Windows desktop version of Excel and select a cell in it."


def _check(sheet):
    if sheet.ProtectContents or sheet.ProtectDrawingObjects or sheet.ProtectScenarios:
        raise ActionError("That sheet is protected. I left it alone.")


def _range(sheet, top, left, height, width):
    return sheet.Range(sheet.Cells(top, left), sheet.Cells(top + height - 1, left + width - 1))


def _matrix(area, field="Value2"):
    value = getattr(area, field)
    return value if isinstance(value, tuple) else ((value,),)


def _write(area, rows):
    # Even a literal '=...' or '+...' from an imported file stays text when put back.
    area.Value2 = tuple(tuple("'" + v if isinstance(v, str) else v for v in row) for row in rows)


def _region(sheet, active):
    """CurrentRegion stops at an empty line. Check for a separate totals block
    just beyond it, without sweeping in another table from UsedRange."""
    area = active.CurrentRegion
    used = sheet.UsedRange
    top, left, width = area.Row, area.Column, area.Columns.Count
    if width > 100 or area.CountLarge > 500000:
        raise ActionError(SIMPLE + LIMIT)
    end = top + area.Rows.Count
    if used.Row + used.Rows.Count > end + 1:
        n = min(32, used.Row + used.Rows.Count - end - 1)
        extra = _range(sheet, end + 1, left, n, width)
        start = end + 1
        for i, (row, formulas) in enumerate(zip(_matrix(extra), _matrix(extra, "Formula")), start):
            if not summary(row, formulas, i):
                break
            end = i + 1
    if top >= used.Row + 2:
        extra = _range(sheet, top - 2, left, 1, width)
        if summary(_matrix(extra)[0], _matrix(extra, "Formula")[0], top - 2):
            top -= 2
    if top != area.Row or end != area.Row + area.Rows.Count:
        return _range(sheet, top, left, end - top, width)
    return area


def _structured(sheet, area):
    for i in range(1, sheet.ListObjects.Count + 1):
        obj = sheet.ListObjects(i)
        if obj.Range.Address == area.Address and obj.ShowHeaders:
            return obj.Name, obj.TotalsRowRange.Row if obj.ShowTotals else 0
    return "", 0


@dataclass
class Copy:
    table: Table
    op: str
    plan: tuple
    before: object = None
    after: object = None
    chart: str = ""

    def area(self, sheet):
        return _range(sheet, *self.table.bounds(self.op, self.plan))

    def verify(self, sheet, original=False):
        t = self.table
        if t.totals:
            sheet.Calculate()
            area = _range(sheet, t.top, t.left, len(t.rows), len(t.heads))
            t.verify("original" if original else self.op, _matrix(area), _matrix(area, "Formula"))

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
        area = self.area(sheet)
        if area.MergeCells is not False or (sheet.ListObjects.Count and not self.table.structured) or sheet.PivotTables().Count:
            raise ActionError(SIMPLE + " Select just one table without a pivot table.")
        if self.op in ("sort", "duplicates", "dates"):
            if getattr(sheet, "FilterMode", False) or (getattr(sheet, "AutoFilterMode", False) and not self.table.structured):
                raise ActionError("Clear the existing filter and show all rows first.")
            if area.HasFormula is not False or area.Hyperlinks.Count or area.EntireRow.Hidden is not False:
                raise ActionError("I can only move visible plain values, without formulas or links.")
        if self.op in ("sort", "duplicates") and any(getattr(getattr(sheet, k, None), "Count", 0) for k in ("Comments", "CommentsThreaded")):
            raise ActionError("There are comments on that sheet, and they'd end up beside the wrong rows. I left it alone.")
        if self.op in ("sort", "duplicates") and (any(getattr(getattr(area, part, None), "Color", 0) is None for part in ("Interior", "Font"))
                or getattr(getattr(area, "Interior", None), "ColorIndex", -4142) != -4142
                or getattr(getattr(area, "Font", None), "ColorIndex", -4105) != -4105):
            raise ActionError("Some of those rows are coloured by hand, and the colours wouldn't move with them. I left it alone.")
        if self.op == "filter" and (sheet.AutoFilterMode or area.EntireRow.Hidden is not False):
            raise ActionError("Clear the existing filter and show all rows first.")
        if self.op in ("column", "total") and (area.HasFormula is not False or any(v is not None for row in _matrix(area) for v in row)):
            raise ActionError("There's something where that would go. I won't write over it.")
        if self.op in ("format", "dates") and area.NumberFormat is None:
            raise ActionError("That column has mixed formats. I left it alone.")
        self.verify(sheet, original=True)
        self.before = self.state(sheet, area)

    def apply(self, sheet):
        area = self.area(sheet)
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
            data = _range(sheet, self.table.first, self.table.left + p[0], len(self.table.data), 1)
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
        area = self.area(sheet)
        if self.op == "chart":
            if self.chart:
                sheet.ChartObjects(self.chart).Delete()
        elif self.op == "filter":
            if sheet.AutoFilterMode:
                sheet.AutoFilterMode = False
        elif self.op in ("column", "total"):
            area.ClearContents()
        else:
            rows = self.table.records[1:]
            if self.op in ("dates", "format"):
                area.NumberFormat = self.before[1]
                rows = tuple((row[self.plan[0]],) for row in rows)
            if self.op != "format":
                _write(area, rows)


@dataclass(frozen=True)
class Destination:
    book: tuple
    top: int
    left: int
    height: int
    width: int
    reverse: bool

    @property
    def address(self):
        from .making.sheet import _letters
        return f"{_letters(self.left - 1)}{self.top}:{_letters(self.left + self.width - 2)}{self.top + self.height - 1}"


@dataclass(frozen=True)
class Placed:
    """What a new table would be written over. It has no formulas or total row to understand yet."""
    book: tuple
    sheet: str
    top: int
    left: int
    rows: tuple
    totals: tuple = ()

    def bounds(self, op, plan):
        return self.top, self.left, len(self.rows), len(self.rows[0])


class PictureCopy(Copy):
    """Only blank, plain cells. On undo, check values, formulas, merges, fills and formats too."""

    def state(self, sheet, area):
        if (sheet.ListObjects.Count or sheet.PivotTables().Count or area.Hyperlinks.Count
                or area.EntireRow.Hidden is not False or area.EntireColumn.Hidden is not False or area.HasFormula is not False):
            raise ActionError("Choose visible plain cells without formulas, tables or links.")
        styles = []
        for cell in area.Cells:
            styles.append((cell.NumberFormat, cell.Interior.ColorIndex, cell.Interior.Color,
                           cell.MergeArea.Address if cell.MergeCells else ""))
        return _matrix(area), styles

    @staticmethod
    def empty(area):
        if area.MergeCells is not False or area.HasFormula is not False or any(v is not None for row in _matrix(area) for v in row):
            raise ActionError("There's something where that would go. Select an empty area in Excel.")

    def check(self, sheet):
        _check(sheet)
        area = self.area(sheet)
        self.empty(area)
        self.before = self.state(sheet, area)
        if any(index != -4142 or fmt != "General" for fmt, index, _, _ in self.before[1]):
            raise ActionError("Select blank cells with General format and no fill in Excel.")

    def apply(self, sheet):
        area = self.area(sheet)
        _write(area, self.table.rows)  # escape every string, even an apparent formula
        if area.HasFormula is not False or _matrix(area) != self.table.rows:
            raise ActionError("Excel converted one of the readings.")
        for i, row in enumerate(self.plan):
            for j, (fmt, check, span) in enumerate(row):
                if span:
                    target = _range(sheet, self.table.top + i, self.table.left + j, 1, span)
                    if span > 1:
                        target.Merge()
                    target.NumberFormat = fmt
                    if check:
                        target.Interior.Color = 0x84EBFF
        self.after = self.state(sheet, area)

    def restore(self, sheet):
        area = self.area(sheet)
        if area.MergeCells is not False:
            area.UnMerge()
        area.ClearContents()
        area.NumberFormat = "General"
        area.Interior.ColorIndex = -4142  # xlColorIndexNone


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
            area = sheet.UsedRange if many else _region(sheet, app.ActiveCell)
            if area.Rows.Count < 2 or area.Columns.Count > 100 or area.CountLarge > 500000 or area.MergeCells is not False:
                raise ActionError(SIMPLE + LIMIT)
            table = Table(self.key(app, book), sheet.Name, area.Row, area.Column, _matrix(area), _matrix(area, "Formula"),
                          *_structured(sheet, area))
            if out and out[0].heads != table.heads:
                raise ActionError("Choose one sheet. The headings don't match across sheets.")
            out.append(table)
        return out

    def read(self, many):
        with self.session() as (app, book):
            return self.tables(app, book, many)

    def change(self, tables, op, plans, many):
        with self.session(True) as (app, book):
            if self.tables(app, book, many) != tables:
                raise ActionError(CHANGED)
            copies = [Copy(t, op, p) for t, p in zip(tables, plans)]
            return self._apply(book, copies)

    def _destination(self, app, book, table):
        sheet = book.ActiveSheet
        _check(sheet)
        top, left = int(app.ActiveCell.Row), int(app.ActiveCell.Column)
        h, w = len(table.rows), len(table.rows[0])
        if top + h - 1 > 1048576 or left + w - 1 > 16384 or h * w > 5000:
            raise ActionError("That won't fit there. Try a new workbook instead.")
        reverse = bool(sheet.DisplayRightToLeft) != table.rtl
        return Destination(self.key(app, book), top, left, h, w, reverse)

    def preview_picture(self, table):
        with self.session() as (app, book):
            dest = self._destination(app, book, table)
            PictureCopy.empty(_range(book.ActiveSheet, dest.top, dest.left, dest.height, dest.width))
            return dest

    def put_picture(self, table, destination):
        with self.session(True) as (app, book):
            if self._destination(app, book, table) != destination:
                raise ActionError(CHANGED)
            rows, formats = [], []
            for row in table.rows:
                parts = [c for c in row if c.span]
                if destination.reverse:
                    parts.reverse()
                values, styles = [], []
                for cell in parts:
                    values.append(cell.value)
                    styles.append((cell.format, cell.check, cell.span))
                    values.extend([None] * (cell.span - 1))
                    styles.extend([("", False, 0)] * (cell.span - 1))
                rows.append(tuple(values))
                formats.append(styles)
            data = Placed(destination.book, book.ActiveSheet.Name, destination.top, destination.left, tuple(rows))
            return self._apply(book, [PictureCopy(data, "picture", tuple(formats))])

    def _apply(self, book, copies):
        for c in copies:
            c.check(book.Worksheets(c.table.sheet))
        started = []
        try:
            for c in copies:
                started.append(c)
                c.apply(book.Worksheets(c.table.sheet))
            for c in copies:
                c.verify(book.Worksheets(c.table.sheet))
        except Exception as e:
            incomplete = False
            for c in reversed(started):
                try:
                    c.restore(book.Worksheets(c.table.sheet))
                except Exception:
                    incomplete = True
            for c in started:
                try:
                    c.verify(book.Worksheets(c.table.sheet), original=True)
                except Exception:
                    incomplete = True
            if incomplete:
                raise ActionError("Excel couldn't restore every sheet. Check the workbook before saving.") from e
            why = str(e) if isinstance(e, ActionError) else "Excel couldn't do that."
            raise ActionError(why + " I put the table back.") from e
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
                if c.after != c.state(sheet, c.area(sheet)):
                    raise ActionError(CHANGED)
            for c in reversed(copies):
                c.restore(book.Worksheets(c.table.sheet))
            for c in copies:
                if c.table.totals:
                    book.Worksheets(c.table.sheet).Calculate()
            del self.copies[ticket]
        return "I've put Excel back as it was."
