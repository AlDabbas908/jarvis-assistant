"""A rectangular Excel stand-in with independent values and formulas, including recalculation."""
from types import SimpleNamespace as Box

import pytest
import together
from test_spreadsheet import Charts, Office, Sheet, Sheets, params

from jarvis.actions.pc import ActionError
from jarvis.conversation import hidden
from jarvis.spreadsheet import plan

HEAD = ("Item", "Price")
DATA = (("Plum", 8), ("Pear", 3), ("Lime", 2))
ROWS = (HEAD, *DATA, ("Total", 13))
FORMULAS = (*ROWS[:-1], ("Total", "=SUM($B$2:$B$4)"))


class Area:
    MergeCells = False
    Hyperlinks = Box(Count=0)
    NumberFormat = "General"
    Left = Width = Top = 10

    def __init__(self, sheet, a, b):
        self.sheet = sheet
        self.Row, self.Column = a
        self.Rows = Box(Count=b[0] - a[0] + 1)
        self.Columns = Box(Count=b[1] - a[1] + 1)
        self.CountLarge = self.Rows.Count * self.Columns.Count
        self.Address = (a, b)
        self.EntireRow = Box(Hidden=sheet.hidden)
        self.MergeCells = sheet.merged

    def block(self, grid):
        return tuple(tuple(r[self.Column-1:self.Address[1][1]]) for r in grid[self.Row-1:self.Address[1][0]])

    @property
    def Value2(self):
        return self.block(self.sheet.values)

    @property
    def Formula(self):
        return self.block(self.sheet.formulas)

    @property
    def HasFormula(self):
        return self.Formula != self.Value2

    @Value2.setter
    def Value2(self, rows):
        assert (len(rows), len(rows[0])) == (self.Rows.Count, self.Columns.Count)
        self.sheet.writes.append(self.Address)
        for i, row in enumerate(rows, self.Row - 1):
            for j, v in enumerate(row, self.Column - 1):
                assert not isinstance(v, str) or v.startswith("'")
                self.sheet.values[i][j] = self.sheet.formulas[i][j] = v[1:] if isinstance(v, str) else v

    def AutoFilter(self, Field, Criteria1):
        self.sheet.AutoFilterMode = True
        self.sheet.AutoFilter = Box(Range=self, Filters=[Box(On=True, Criteria1=Criteria1, Operator=0)])


class Grid(Sheet):
    AutoFilterMode = FilterMode = hidden = merged = False

    def __init__(self, rows, formulas):
        self.values, self.formulas = list(map(list, rows)), list(map(list, formulas))
        self.writes = []
        self.ChartObjects = Charts()
        self.Range = lambda a, b: Area(self, a, b)

    @property
    def UsedRange(self):
        return self.Range((1, 1), (len(self.values), len(self.values[0])))

    def Calculate(self):
        pass


def office(rows=ROWS, formulas=None, region=None):
    excel = Office()
    sheet = excel.sheet = Grid(rows, formulas or (FORMULAS if rows == ROWS else rows))
    excel.book.ActiveSheet = sheet
    excel.book.Worksheets = Sheets([sheet])
    excel.app.ActiveCell.CurrentRegion = sheet.Range((1, 1), (region or len(rows), len(rows[0])))
    return excel


def change(o, op="sort", **kw):
    tables = o.read(False)
    t = tables[0]
    raw = params(**(kw or dict(column="Price", option="asc")))
    return o.change(tables, op, [plan(op, raw, t.records, t.first - 1, t.left)], False)


@pytest.mark.parametrize("label", [
    "Total", "SUM", "Average", "Grand Total:", "Summe", "Gesamt", "Gesamtsumme", "Durchschnitt", "Suma", "Promedio",
    "Media", "Total general", "Totale", "Somma", "Totale generale", "Soma", "MÉDIA", "Total geral",
    "Somme", "Moyenne", "Total général", "المجموع", "إجمالي", "المتوسط", "المجموع الكلي",
])
def test_labels(label):
    t = office((*ROWS[:-1], (label, 13))).read(False)[0]
    assert t.records == ROWS[:-1]


@pytest.mark.parametrize("formula", ["=SUM(B2:B4)", "=SUBTOTAL(109,$B$2:$B$4)", "=average(B2:B4)", "=COUNT(B2:B4)"])
def test_unlabelled_formulas_and_a_row_formula(formula):
    rows = (*ROWS[:-1], (None, 13))
    formulas = (HEAD, ("Plum", "=SUM(C2:D2)"), *DATA[1:], (None, formula))
    assert office(rows, formulas).read(False)[0].records == ROWS[:-1]


def test_5000_rows_blank_outside_region_multiple_totals_sort_and_undo():
    rows = (HEAD, *((f"Item {i}", i) for i in range(5000, 0, -1)), (None, None), (None, 12502500), ("Average", 2500.5))
    formulas = (*rows[:-2], (None, "=SUM(B2:B5001)"), ("Average", "=AVERAGE(B2:B5001)"))
    o = office(rows, formulas, region=5001)
    assert o.read(False)[0].totals == (5002, 5003)
    ticket = change(o)
    assert o.sheet.values[1] == ["Item 1", 1] and o.sheet.writes == [((2, 1), (5001, 2))]
    assert o.sheet.UsedRange.Formula[-3:] == formulas[-3:]
    o.undo(ticket)
    assert o.sheet.UsedRange.Value2 == rows and o.sheet.UsedRange.Formula == formulas


@pytest.mark.parametrize("above", [True, False])
def test_a_total_above_data(above):
    total, formula = ("Total", 13), ("Total", "=SUM(B3:B5)")
    rows = (total, HEAD, *DATA) if above else (HEAD, total, *DATA)
    o = office(rows, (formula, HEAD, *DATA) if above else (HEAD, formula, *DATA))
    ticket = change(o)
    assert o.sheet.writes == [((3, 1), (5, 2))]
    assert o.sheet.UsedRange.Value2[:2] == rows[:2]
    o.undo(ticket)
    assert o.sheet.UsedRange.Value2 == rows


def test_tables_own_totals_row_is_authoritative():
    o = office((*ROWS[:-1], ("Whatever", 42)))
    class Objects:
        Count = 1

        def __call__(self, i):
            return Box(Name="Fruit", Range=o.sheet.UsedRange, ShowHeaders=True, ShowTotals=True, TotalsRowRange=Box(Row=5))

    o.sheet.ListObjects = Objects()
    o.sheet.AutoFilterMode = True  # the built-in arrows, no criteria or hidden rows
    ticket = change(o)
    assert o.sheet.UsedRange.Value2 == (HEAD, *reversed(DATA), ("Whatever", 42))
    o.undo(ticket)


@pytest.mark.parametrize("op", ["filter", "chart"])
def test_header_and_records_only(op):
    o = office()
    ticket = change(o, op, column="Price", option="bar" if op == "chart" else ">4")
    source = o.sheet.ChartObjects.source if op == "chart" else o.sheet.AutoFilter.Range
    assert source.Address == ((1, 1), (4, 2))
    o.undo(ticket)
    assert not o.sheet.ChartObjects and not o.sheet.AutoFilterMode


def test_duplicates_leave_room_for_the_formula_to_recalculate():
    rows = (HEAD, *DATA, DATA[-1], ("Total", 15))
    formulas = (*rows[:-1], ("Total", "=SUM(B2:B5)"))
    o = office(rows, formulas)
    def recalc():
        o.sheet.values[-1][1] = sum(r[1] or 0 for r in o.sheet.values[1:-1])
    o.sheet.Calculate = recalc
    ticket = change(o, "duplicates")
    assert o.sheet.UsedRange.Value2 == (HEAD, *DATA, (None, None), ("Total", 13))
    assert o.sheet.UsedRange.Formula[-1] == formulas[-1]
    o.undo(ticket)
    assert o.sheet.UsedRange.Formula == formulas and o.sheet.UsedRange.Value2 == rows


@pytest.mark.parametrize("op", ["sort", "filter"])
def test_wrong_total_rolls_back_even_when_formula_text_is_identical(op):
    o = office()
    def recalc():
        changed = o.sheet.values[1][1] != 8 or o.sheet.AutoFilterMode
        o.sheet.values[-1][1] = 4 if changed else 13
    o.sheet.Calculate = recalc
    with pytest.raises(ActionError, match="put the table back"):
        change(o, op, column="Price", option="asc" if op == "sort" else ">4")
    assert o.sheet.UsedRange.Value2 == ROWS and not o.copies and not o.sheet.AutoFilterMode


@pytest.mark.parametrize("flag", ["hidden", "merged", "AutoFilterMode", "FilterMode"])
def test_never_move_hidden_filtered_or_merged_rows(flag):
    o = office()
    setattr(o.sheet, flag, True)
    o.app.ActiveCell.CurrentRegion = o.sheet.UsedRange
    with pytest.raises(ActionError, match="visible|filter|merged"):
        change(o)
    assert not o.sheet.writes


def test_answer_about_groups_but_no_mixing_them(tmp_path, monkeypatch):
    brain, _ = together.everything(tmp_path, monkeypatch)
    s = brain.spreadsheet
    rows = (HEAD, *DATA[:2], ("Subtotal", 11), DATA[-1], ("Grand total", 13))
    o = s.excel = office(rows)
    assert "groups" in s.handle("Sort this by price", None)
    assert not o.sheet.writes and not brain.actions.pending
    assert "3 data rows" in s.handle("How many rows are there?", None)
    for func, result in [("MAX", "8"), ("AVERAGE", "4.33333333333"), ("COUNT", "3")]:
        def ask(prompt, schema):
            assert '"rows": 3' in prompt and '"totals": [0.0, 13.0]' in prompt
            return params(formula=f"{func}({{Price}})")
        reply = s.handle("What's the highest price?", ask)
        assert result in reply and "total rows" in reply
    label = s.handle("Which item in Excel?", lambda *args: params(formula="SUM({Price})", group="Item", pick="max"))
    assert "Plum" in label and "Plum" not in hidden(label)


@pytest.mark.parametrize("rows", [(("Customer", "Price"), *DATA, ("Total", 10)), (*ROWS[:-1], ("Dill", 13))])
@pytest.mark.parametrize("answer", ["yes", "no"])
def test_ambiguous_rows_need_a_separate_answer_before_confirmation(tmp_path, monkeypatch, rows, answer):
    b, _ = together.everything(tmp_path, monkeypatch)
    o = b.spreadsheet.excel = office(rows)
    def ask(prompt, schema):
        assert f'"rows": {3 if answer == "yes" else 4}' in prompt
        return params(column="Price", option="asc")
    assert "row 5" in b.spreadsheet.handle("sort this by price", ask)
    assert not o.sheet.writes
    assert "Shall I" in b.instant(answer).text and not o.sheet.writes
    assert "Price" not in hidden(b.actions.pending.question)
    assert "Done in Excel" in b.instant("yes").text
    assert o.sheet.writes == [((2, 1), (4 if answer == "yes" else 5, 2))]
    assert "put Excel back" in b.instant("undo that").text
    assert o.sheet.UsedRange.Value2 == rows


def test_explicit_excel_and_other_owners(tmp_path, monkeypatch):
    b, _ = together.everything(tmp_path, monkeypatch)
    b.spreadsheet.excel = office()
    for text in ("Sort this by price", "What's the average price?", "How many rows are there?"):
        assert together.owner(b, text).startswith("-> spreadsheet")
    for text in ("Sort my inbox", "Make a spreadsheet for my trip", "What's the highest mountain?", "Sort my screenshots"):
        assert not together.owner(b, text).startswith("-> spreadsheet")


def test_two_heading_rows_refused_before_moving_anything():
    o = office((("Fruit", "Sale"), HEAD, *DATA))
    with pytest.raises(ActionError, match="two lines"):
        change(o)
    assert not o.sheet.writes


def test_subtotal_can_change_when_a_filter_hides_rows():
    o = office(ROWS, (*ROWS[:-1], ("Total", "=SUBTOTAL(9,B2:B4)")))
    o.sheet.Calculate = lambda: o.sheet.values[-1].__setitem__(1, 8 if o.sheet.AutoFilterMode else 13)
    ticket = change(o, "filter", column="Price", option=">4")
    assert o.sheet.values[-1][1] == 8
    o.undo(ticket)
    assert o.sheet.UsedRange.Value2 == ROWS


def test_unchanged_total_checked_before_the_first_write():
    o = office()
    o.sheet.Calculate = lambda: o.sheet.values[-1].__setitem__(1, 999)
    with pytest.raises(ActionError, match="total changed"):
        change(o)
    assert not o.sheet.writes


def test_stale_sum_after_removing_duplicates_rolls_back():
    rows = (HEAD, *DATA, DATA[-1], ("Total", 15))
    o = office(rows, (*rows[:-1], ("Total", "=SUM(B2:B5)")))
    with pytest.raises(ActionError, match="put the table back"):
        change(o, "duplicates")
    assert o.sheet.UsedRange.Value2 == rows and not o.copies
