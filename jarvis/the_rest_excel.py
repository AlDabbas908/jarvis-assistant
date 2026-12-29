"""Single-cell edits in an open workbook. Same session and key as talk-to-spreadsheet."""
from __future__ import annotations

from contextlib import contextmanager

from .actions.pc import ActionError
from .the_rest import LIMIT, Mismatch, same

OPEN = "Put the table in front of you in the Windows desktop version of Excel and select a cell in it."
CHANGED = "The workbook, selection or data changed. I left it alone."
SIMPLE = "Select a plain rectangular table with unique headings and no merged cells."


def _check(sheet):
    if sheet.ProtectContents or sheet.ProtectDrawingObjects or sheet.ProtectScenarios:
        raise ActionError("That sheet is protected. I left it alone.")


def _plain(sheet, area):
    _check(sheet)
    if (sheet.Visible != -1 or sheet.ListObjects.Count or sheet.PivotTables().Count or
            area.MergeCells is not False or area.HasFormula is not False or area.Hyperlinks.Count or
            area.EntireRow.Hidden is not False or area.EntireColumn.Hidden is not False):
        raise ActionError("Use visible plain cells without formulas, links or merged cells.")


class Excel:
    def __init__(self, pc):
        self.pc = pc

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

    def read(self):
        with self.session() as (app, book):
            sheet, area = book.ActiveSheet, app.ActiveCell.CurrentRegion
            h, w = area.Rows.Count, area.Columns.Count
            if not 4 <= h <= LIMIT + 1 or w > 50:
                raise ActionError(f"Select a table with headings and 3 to {LIMIT} rows.")
            _plain(sheet, area)
            headings, *rows = area.Value2
            if (not all(isinstance(v, str) and v.strip() for v in headings) or len(set(headings)) != w or
                    any(type(v) is int and -2146826300 <= v <= -2146826200 for row in rows for v in row)):
                raise ActionError(SIMPLE)
            return dict(kind="excel", where=[*self.key(app, book), area.Row, area.Column, list(headings)],
                        headings=headings, top=area.Row, rows=rows)

    def write(self, run, job, undo=False):
        with self.session(True) as (app, book):
            sheet = book.ActiveSheet
            *key, top, left, headings = run["where"]
            if list(self.key(app, book)) != key:
                raise ActionError(CHANGED)

            def row_at(r):
                area = sheet.Range(sheet.Cells(r, left), sheet.Cells(r, left + len(headings) - 1))
                _plain(sheet, area)
                return list(area.Value2[0]) if len(headings) > 1 else [area.Value2]

            col = run["column"] - 1
            expected = job["values"].copy()
            value = job["after"]
            if undo:
                expected[col], value = value, job["before"]
            if row_at(top) != headings or not all(same(x, y) for x, y in zip(row_at(job["row"]), expected, strict=True)):
                raise ActionError(CHANGED)
            cell = sheet.Cells(job["row"], left + col)
            previous = cell.NumberFormat
            if undo:
                if previous != job["written_format"]:
                    raise ActionError(CHANGED)
                target = job["format"]
            else:
                target = "yyyy-mm-dd" if "date" in job else previous
                job.update(format=previous, written_format=target)
            try:
                if previous != target:
                    cell.NumberFormat = target
                _put(cell, value)
                if not same(cell.Value2, value) or cell.HasFormula or cell.NumberFormat != target:
                    raise ActionError(CHANGED)
            except Exception:
                cell.NumberFormat = previous
                _put(cell, expected[col])
                raise


def _put(cell, value):
    if value is None:
        cell.ClearContents()
    else:
        cell.Value2 = "'" + value if isinstance(value, str) else value


def evidence(before, now, steps):
    data = dict(now, observed={}, allowed=["column"])
    if not before:
        return data
    if len(before["rows"]) != len(now["rows"]):
        raise Mismatch
    changes = [(i, c, x, y) for i, (old, new) in enumerate(zip(before["rows"], now["rows"]), 1)
               for c, (x, y) in enumerate(zip(old, new, strict=True), 1) if not same(x, y)]
    if len(changes) < 2 or len({c for _, c, _, _ in changes}) != 1 or any(y in (None, "") for _, _, _, y in changes):
        raise Mismatch
    data.update(op="column", column=changes[0][1], observed={i: y for i, _, _, y in changes},
                rows=before["rows"], in_place=all(x is not None for _, _, x, _ in changes))
    return data
