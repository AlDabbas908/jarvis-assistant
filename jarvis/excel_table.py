"""The same view of an Excel table for questions, checked edits and undo.

Keep the original rectangle for the second read. Only data goes to the planner.
Offsets here are zero based, sheet addresses (including the bounds) start at one.
"""
from __future__ import annotations

import math
import re
import unicodedata
import uuid
from dataclasses import dataclass, field, replace
from functools import cached_property

from .actions.pc import ActionError
from .making import formulas as maths
from .making.sheet import _letters

CHANGED = "The workbook, selection or data changed. I left it alone."
SIMPLE = "Select a plain rectangular table with one row of unique headings and no merged cells."
LIMIT = " I can check up to 500,000 cells in 100 columns."
_LABELS = {
    "total", "totals", "sum", "average", "grand total", "subtotal", "sub total",
    "مجموع", "المجموع", "الاجمالي", "اجمالي", "متوسط", "المتوسط", "المعدل", "معدل",
    "المجموع الكلي", "المجموع الاجمالي", "الاجمالي الكلي", "المجموع الفرعي", "مجموع فرعي", "الاجمالي العام", "المجموع العام", "المجموع النهائي", "المتوسط الحسابي",
    "somme", "moyenne", "total general", "sous total",
    "suma", "promedio", "media", "total global", "gran total",
    "gesamt", "summe", "durchschnitt", "mittelwert", "gesamtsumme", "gesamtbetrag", "zwischensumme",
    "totale", "somma", "totale generale", "subtotale", "soma", "total geral",
}
_PERSON = re.compile(r"\b(?:customer|client|company|name|person|vendor|supplier|buyer|employee|nom|nombre|kunde|nome|العميل|الاسم)\b")
_AGGREGATE = re.compile(r"\b(SUM|SUBTOTAL|AVERAGE|COUNT)\s*\(([^()]*)\)", re.I)
_CELL = re.compile(r"(?<![\w.])\$?[a-z]{1,3}\$?(\d+)\b", re.I)


def _words(value):
    if not isinstance(value, str):
        return ""
    text = unicodedata.normalize("NFD", value.casefold())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(text.strip(" :.-").replace("-", " ").split())


def _summary_formula(formula, row):
    """Use Excel's invariant A1 spelling. SUM(A4:B4) in row 4 is ordinary data."""
    if not isinstance(formula, str) or not formula.startswith("="):
        return False
    for call in _AGGREGATE.finditer(formula):
        refs = [int(n) for n in _CELL.findall(call[2])]
        if refs and (max(refs) < row or min(refs) > row):
            return True
    return False


def summary(row, formulas, number):
    """Strong signals, also used to look across a blank line outside CurrentRegion."""
    return any(_words(v) in _LABELS or (v != f and _summary_formula(f, number)) for v, f in zip(row, formulas))


def _same(a, b):
    if type(a) in (int, float) and type(b) in (int, float):
        return math.isclose(a, b, rel_tol=1e-13, abs_tol=1e-10)
    return type(a) is type(b) and a == b


def _headings(row):
    return all(isinstance(v, str) and 0 < len(v.strip()) <= 100 for v in row) and len({v.strip().casefold() for v in row}) == len(row)


@dataclass(frozen=True)
class Table:
    book: tuple
    sheet: str
    top: int
    left: int
    rows: tuple
    formulas: tuple
    structured: str = ""
    totals_row: int = 0  # Excel's own TotalsRowRange, absolute sheet row
    decisions: tuple = field(default=(), compare=False)

    def __post_init__(self):
        if len(self.rows) < 2 or not self.rows[0] or len(self.rows[0]) > 100 or len(self.rows) * len(self.rows[0]) > 500000:
            raise ActionError(SIMPLE + LIMIT)
        if len(self.formulas) != len(self.rows) or any(len(r) != len(self.rows[0]) for r in (*self.rows, *self.formulas)):
            raise ActionError(SIMPLE)
        if any(type(v) is int and -2146826300 <= v <= -2146826200 for row in self.rows for v in row):
            raise ActionError("There's an Excel error in the table. Fix it before I calculate with those values.")
        h = self.header
        if h + 2 < len(self.rows) and _headings(self.rows[h + 1]) and any(
                type(v) in (int, float) for v in self.rows[h + 2]) and not summary(self.rows[h + 1], self.formulas[h + 1], self.top + h + 1):
            raise ActionError("That looks like two lines of headings. " + SIMPLE)

    @cached_property
    def header(self):
        # A summary may precede even the heading. Never infer a second heading
        # merely because the first record happens to contain text.
        for i, row in enumerate(self.rows):
            if _headings(row):
                return i
            if any(v not in (None, "") for v in row) and not summary(row, self.formulas[i], self.top + i):
                break
        raise ActionError(SIMPLE)

    @property
    def heads(self):
        return self.rows[self.header]

    @cached_property
    def layout(self):
        data, totals, unsure = [], [], []
        decisions = dict(self.decisions)
        for i, (row, formulas) in enumerate(zip(self.rows, self.formulas)):
            if i == self.header or all(v in (None, "") for v in row):
                continue
            number = self.top + i
            if i in decisions:
                (totals if decisions[i] else data).append(i)
            elif i < self.header or number == self.totals_row or any(
                    v != f and _summary_formula(f, number) for v, f in zip(row, formulas)):
                totals.append(i)
            else:
                labels = [j for j, v in enumerate(row) if _words(v) in _LABELS]
                if not labels:
                    data.append(i)
                elif (any(_PERSON.search(_words(self.heads[j])) for j in labels)
                      or any(isinstance(v, str) and v.strip() and j not in labels for j, v in enumerate(row))):
                    unsure.append(i)
                else:
                    totals.append(i)
        # A pasted value with no label could just be a coincidence. Only
        # consider the edge, never every running sum in a long series.
        if len(data) >= 3 and not unsure:
            last = data[-1]
            if last not in decisions and not any(i > last for i in totals):
                for j, v in enumerate(self.rows[last]):
                    if type(v) not in (int, float):
                        continue
                    numbers = [self.rows[i][j] for i in data[:-1] if type(self.rows[i][j]) in (float, int)]
                    if len(numbers) > 1 and any(numbers) and _same(math.fsum(numbers), v):
                        unsure.append(data.pop())
                        break
        return tuple(data), tuple(totals), tuple(unsure)

    @property
    def unsure(self):
        return self.layout[2]

    def decide(self, index, total):
        return replace(self, decisions=self.decisions + ((index, total),))

    @property
    def data(self):
        if self.unsure:
            raise ActionError("I need to know which rows are totals first.")
        if not self.layout[0]:
            raise ActionError("I couldn't find any data rows below the headings.")
        return self.layout[0]

    @property
    def totals(self):
        return self.layout[1]

    @cached_property
    def records(self):
        return (self.heads, *(self.rows[i] for i in self.data))

    @property
    def first(self):
        return self.top + self.data[0]

    def allow(self, op):
        if op in ("answer", "bold"):
            return
        if self.data[-1] - self.data[0] + 1 != len(self.data):
            raise ActionError("There are subtotals or gaps between groups. I won't mix the groups. Choose one group first.")
        if self.data[0] != self.header + 1 and op in ("filter", "chart", "column"):
            raise ActionError("There's a gap or total between the heading and the data. Choose a table with headings next to the data.")
        if op == "total" and self.totals:
            raise ActionError("There's already a total. I left it where it is.")
        if self.structured and op in ("column", "total", "filter"):
            raise ActionError("That would change the Excel table itself. Use a plain range for that change.")

    def bounds(self, op, plan):
        """Only this rectangle can be changed, checked and restored."""
        self.allow(op)
        r, c, h, w = self.first, self.left, len(self.data), len(self.heads)
        if op == "bold":
            return self.top + self.header, c, 1, w
        if op == "column":
            return r - 1, c + w, h + 1, 1
        if op == "total":
            return r + h, c + plan[0], 1, 1
        if op in ("format", "dates"):
            return r, c + plan[0], h, 1
        if op in ("sort", "duplicates"):
            return r, c, h, w
        return r - 1, c, h + 1, w

    def _recomputed(self, f, rows):
        """For a simple vertical aggregate, check the new inputs independently, even if Excel returns a stale value."""
        m = re.fullmatch(r"=(SUM|AVERAGE|COUNT|SUBTOTAL)\((?:(1?0?[129])[,;])?([A-Z]{1,3})(\d+):\3(\d+)\)", re.sub(r"[\s$]", "", f.upper()))
        if not m:
            return None
        func, code, column, start, end = m.groups()
        if func == "SUBTOTAL":
            if not code:
                return None
            func = {"1": "AVERAGE", "2": "COUNT", "9": "SUM"}[code[-1]]
        if int(start) != self.first or int(end) != self.top + self.data[-1]:
            return None
        for j in range(len(self.heads)):
            if _letters(self.left + j - 1) == column:
                try:
                    return maths.FUNCTIONS[func][2]([rows[i][j] for i in self.data])
                except maths.Wrong as e:
                    raise ActionError("The total no longer has a valid result.") from e

    def verify(self, op, rows, formulas):
        """Recalculated values may change for edits to inputs, or visible-row subtotals after filtering."""
        for i in self.totals:
            if formulas[i] != self.formulas[i]:
                raise ActionError("Excel changed a total formula.")
            for old, new, f in zip(self.rows[i], rows[i], formulas[i]):
                calculated = isinstance(f, str) and f.startswith("=") and old != f
                if calculated and op in ("duplicates", "dates"):
                    expected = self._recomputed(f, rows)
                    if expected is not None and not _same(expected, new):
                        raise ActionError("A total doesn't match the changed rows.")
                if _same(old, new):
                    continue
                if calculated and type(new) in (int, float) and not (type(new) is int and -2146826300 <= new <= -2146826200):
                    if op in ("duplicates", "dates") or op == "filter" and re.search(r"\bSUBTOTAL\s*\(", f, re.I):
                        continue
                raise ActionError("A total changed unexpectedly.")


def check_move(op, *, filtered, hidden, formulas=False, links=False, comments=False, colours=False):
    if op in ("sort", "duplicates", "dates", "filter") and (filtered or hidden):
        raise ActionError("Clear the existing filter and show all rows first.")
    if op in ("sort", "duplicates", "dates") and (formulas or links):
        raise ActionError("I can only move visible plain values, without formulas or links.")
    if op in ("sort", "duplicates"):
        if comments:
            raise ActionError("There are comments on that sheet, and they'd end up beside the wrong rows. I left it alone.")
        if colours:
            raise ActionError("Some of those rows are coloured by hand, and the colours wouldn't move with them. I left it alone.")


def literal(rows):
    """Never let Excel interpret text from a file as a command, date, number or formula."""
    return tuple(tuple("'" + v if isinstance(v, str) else v for v in row) for row in rows)


def changed_rows(op, plan):
    rows = plan[1]
    if op == "duplicates":
        rows += ((None,) * len(rows[0]),) * plan[0]
    return rows


def transaction(store, copies, sheet):
    """Preflight every target, retain one ticket for the whole operation, verify after recalculation."""
    for c in copies:
        c.check(sheet(c.table.sheet))
    ticket = uuid.uuid4().hex
    store[ticket] = copies
    started = []
    try:
        for c in copies:
            started.append(c)
            c.apply(sheet(c.table.sheet))
        for c in copies:
            c.verify(sheet(c.table.sheet))
    except Exception as e:
        incomplete = False
        for c in reversed(started):
            try:
                c.restore(sheet(c.table.sheet))
            except Exception:
                incomplete = True
        for c in started:
            try:
                c.verify(sheet(c.table.sheet), original=True)
            except Exception:
                incomplete = True
        del store[ticket]
        if incomplete:
            raise ActionError("Excel couldn't restore every sheet. Check the workbook before saving.") from e
        why = str(e) if isinstance(e, ActionError) else "Excel couldn't do that."
        raise ActionError(why + " I put the table back.") from e
    return ticket
