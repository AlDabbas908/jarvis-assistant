"""Excel is a stand-in, including during the confirmation and undo turns."""
import json
from contextlib import contextmanager
from types import SimpleNamespace as Box

import pytest
import together

from jarvis.actions.pc import ActionError
from jarvis.excel_com import Excel, Copy
from jarvis.spreadsheet import plan, prompt, request, SCHEMA
from jarvis.making.formulas import Wrong

ROWS = (("Date", "Cost"), ("2026-01-02", 10), ("2026-01-12", 6), ("2026-02-02", 12), ("2026-03-03", 1),
        ("2026-04-10", 10), ("2026-04-10", 10))


def params(**kw):
    return json.dumps({**dict.fromkeys(SCHEMA["required"], ""), **kw})


def test_spending_includes_the_rows_not_in_the_prompt():
    sent = prompt("Which month?", "answer", ROWS)
    assert "2026-04" not in sent and '"totals": [0.0, 49.0]' in sent
    assert plan("answer", params(formula="SUM({Cost})", group="Date", pick="month-max"), ROWS, 1, 1) == "April 2026 with 20"


def test_month_numbers_and_column_charts():
    rows = (("Month", "Cost"), (1, 10), (4, 6), (4, 7))
    assert plan("answer", params(formula="SUM({Cost})", group="Month", pick="month-max"), rows, 1, 1) == "April with 13"
    assert request("Make a column chart of this", lambda: True) == "chart"


def test_excel_uses_the_actual_offset_and_all_rows():
    assert plan("column", params(name="Mean", formula="AVERAGE({all Cost})"), ROWS, 6, 7) == (2, "=AVERAGE(R7C8:R12C8)", "Mean")
    assert plan("column", params(name="Tax", formula="{Cost}*0.2"), ROWS, 6, 7)[1] == "=RC8*0.2"
    assert plan("total", params(column="Cost", formula="SUM({Cost})"), ROWS, 6, 7) == (1, "=SUM(R7C8:R12C8)")
    assert plan("sort", params(column="Cost", option="desc"), ROWS, 1, 1)[1][0][1] == 12
    assert plan("dates", params(column="Date"), ROWS, 1, 1)[1][0][0] > 45000
    assert plan("format", params(column="Cost", option="percent"), ROWS, 1, 1)[1] == "0.00%"
    assert plan("filter", params(column="Cost", option=">3"), ROWS, 1, 1) == (1, ">3")
    assert plan("chart", params(option="line"), ROWS, 1, 1) == (4,)


@pytest.mark.parametrize("formula", ['CALL("x")', 'WEBSERVICE({Date})', 'SUM([book]A1)', "cmd|'stuff'!A0", "SUM({other!Cost})", "42", "A1", "ROUND({Cost},999999999)"])
def test_no_invented_answers_code_or_external_references(formula):
    with pytest.raises((ActionError, Wrong)):
        plan("column", params(name="Extra", formula=formula), ROWS, 1, 1)


def test_untrusted_data():
    with pytest.raises(ActionError):
        plan("column", params(name="=cmd", formula="{Cost}"), ROWS, 1, 1)
    with pytest.raises(ActionError):
        plan("answer", json.dumps({"do": "delete", "formula": "SUM({Cost})"}), ROWS, 1, 1)
    with pytest.raises(ActionError):
        plan("dates", params(column="Date"), (ROWS[0], ("01/02/2025", 13)), 1, 1)
    area = Box()
    from jarvis.excel_com import _write
    _write(area, (("=cmd", 2),))
    assert area.Value2 == (("'=cmd", 2),)


class Cells(Box):
    @property
    def Value2(self):
        return self.Formula

    @Value2.setter
    def Value2(self, rows):
        self.Formula = tuple(tuple(v.removeprefix("'") if isinstance(v, str) else v for v in row) for row in rows)


class Sheet:
    ProtectContents = ProtectScenarios = ProtectDrawingObjects = False
    ListObjects = Box(Count=0)
    Visible = -1
    Name = "Expenses"

    def __init__(self):
        self.data = Cells(Formula=ROWS[1:], MergeCells=False, HasFormula=False, Hyperlinks=Box(Count=0),
                        EntireRow=Box(Hidden=False), NumberFormat="General")

    @property
    def UsedRange(self):
        return Box(Value2=ROWS, Formula=ROWS, Row=1, Column=1, Rows=Box(Count=len(ROWS)), Columns=Box(Count=2),
                   MergeCells=False, CountLarge=len(ROWS)*2)

    def PivotTables(self):
        return Box(Count=0)

    def Cells(self, r, c):
        return r, c

    def Range(self, a, b):
        assert a == (2, 1) and b == (len(ROWS), 2)
        self.data.Formula = self.data.Value2
        return self.data


class Sheets(list):
    def __call__(self, name):
        return next(s for s in self if s.Name == name)


class Office(Excel):
    def __init__(self):
        super().__init__(None)
        self.sheet = Sheet()
        self.book = Box(FullName="Budget.xlsx", ActiveSheet=self.sheet, Worksheets=Sheets([self.sheet]))
        self.app = Box(Hwnd=4, ActiveCell=Box(CurrentRegion=self.sheet.UsedRange))

    def front(self):
        return 4

    @contextmanager
    def session(self, editing=False):
        yield self.app, self.book


def test_changed_protected_or_later_edited():
    excel = Office()
    t = excel.read(False)
    changes = [plan("duplicates", params(), ROWS, 1, 1)]
    excel.sheet.ProtectContents = True
    with pytest.raises(ActionError, match="protected"):
        excel.change(t, "duplicates", changes, False)
    excel.sheet.ProtectContents = False
    excel.book.FullName = "Other.xlsx"
    with pytest.raises(ActionError, match="changed"):
        excel.change(t, "duplicates", changes, False)
    excel.book.FullName = "Budget.xlsx"
    ticket = excel.change(t, "duplicates", changes, False)
    excel.sheet.data.Value2 = (("new", 4),)
    with pytest.raises(ActionError, match="changed"):
        excel.undo(ticket)
    assert excel.sheet.data.Value2 == (("new", 4),)


def test_rolls_back_partial_edits(monkeypatch):
    excel = Office()
    second = Sheet()
    second.Name = "Travel"
    excel.book.Worksheets.append(second)
    tables = excel.read(True)
    original = Copy.apply

    def fail(self, sheet):
        original(self, sheet)
        if sheet is second:
            raise RuntimeError()

    monkeypatch.setattr(Copy, "apply", fail)
    with pytest.raises(ActionError, match="put the table back"):
        excel.change(tables, "duplicates", [plan("duplicates", params(), ROWS, 1, 1)]*2, True)
    assert second.data.Value2 == excel.sheet.data.Value2 == ROWS[1:]


def test_everything_together(tmp_path, monkeypatch):
    b, _ = together.everything(tmp_path, monkeypatch)
    excel = b.spreadsheet.excel = Office()
    for text in ("which month did I spend most?", "add a column with the average", "make a chart of this", "fix dates", "sort by cost"):
        assert together.owner(b, text).startswith("-> spreadsheet")
    for text in ("sort my screenshots", "make me a spreadsheet", "undo that", "show me a graph of x squared", "sort my inbox"):
        assert not request(text, excel.front)
    for text in ("which month did I spend most?", "make a chart of this"):
        assert not request(text, lambda: False)

    def ask(route, chosen, prompt, **kw):
        assert kw["no_tools"] and kw["sandbox"] == "read-only" and "2026-04" not in prompt
        return Box(text=params(formula="SUM({Cost})", group="Date", pick="month-max"))
    b.services.ask = ask
    assert "April 2026" in b.answer("Which month did I spend most?").text
    text = "remove doubles on all sheets"
    second = Sheet()
    second.Name = "Travel"
    excel.book.Worksheets.append(second)
    assert "all 2 sheets" in b.answer(text).text
    assert excel.sheet.data.Value2 == ROWS[1:]
    assert b.instant("no")
    assert excel.sheet.data.Value2 == ROWS[1:]
    assert together.owner(b, text).startswith("-> spreadsheet")
    assert "remove 2 duplicate" in b.answer(text).text
    assert "Done in Excel" in b.instant("yes").text
    assert excel.sheet.data.Value2[-1] == (None, None)
    assert "put Excel back" in b.instant("undo that").text
    assert excel.sheet.data.Value2[-1] == ("2026-04-10", 10)


class Charts(list):
    def __call__(self, name=None):
        return self if name is None else next(ch for ch in self if ch.Name == name)

    def Add(self, *bounds):
        chart = Box(Name="Example", Index=1, Chart=Box(SetSourceData=lambda a: setattr(self, "source", a)))
        chart.Delete = lambda: self.remove(chart)
        self.append(chart)
        return chart


@pytest.mark.parametrize("op,fields", [
    ("chart", dict(option="line")),
    ("sort", dict(column="Cost", option="asc")),
    ("format", dict(column="Cost", option="integer")),
    ("dates", dict(column="Date")),
    ("column", dict(name="Mean", formula="AVERAGE({all Cost})")),
    ("total", dict(column="Cost", formula="SUM({Cost})")),
    ("filter", dict(column="Cost", option=">8")),
])
def test_write_and_undo_each_operation(op, fields):
    excel = Office()
    sheet = excel.sheet
    charts = sheet.ChartObjects = Charts()
    sheet.AutoFilterMode = False
    tables = excel.read(False)
    area = sheet.data
    area.Left, area.Width, area.Top = 20, 240, 60
    if op in ("column", "total"):
        area.Formula = ((None,),)
    if op in ("dates", "format"):
        area.Formula = tuple((r[0 if op == "dates" else 1],) for r in ROWS[1:])
    old = area.Value2
    called = []
    sheet.Range = lambda a, b: called.append((a, b)) or area
    header = Box()
    area.Cells = lambda a, b: header
    area.ClearContents = lambda: setattr(area, "FormulaR1C1", None)

    def filter_by(Field, Criteria1):
        assert Field == 2 and Criteria1 == ">8"
        sheet.AutoFilterMode = True
        sheet.AutoFilter = Box(Range=Box(Address="A1:B7"), Filters=[Box(On=True, Criteria1=Criteria1, Operator=0)])
    area.AutoFilter = filter_by
    ticket = excel.change(tables, op, [plan(op, params(**fields), ROWS, 1, 1)], False)
    if op == "chart":
        assert charts[0].Chart.ChartType == 4 and charts.source is area
    elif op == "column":
        assert header.Value2 == "Mean" and area.FormulaR1C1 == "=AVERAGE(R2C2:R7C2)"
        assert ((2, 3), (7, 3)) in called
    elif op == "total":
        assert area.FormulaR1C1 == "=SUM(R2C2:R7C2)" and ((8, 2), (8, 2)) in called
    elif op == "filter":
        assert sheet.AutoFilterMode
    elif op == "format":
        assert area.NumberFormat == "#,##0"
    elif op == "dates":
        assert area.NumberFormat == "yyyy-mm-dd" and area.Value2[0][0] > 45000
    else:
        assert area.Value2[0][1] == 1
    excel.undo(ticket)
    assert not charts and not sheet.AutoFilterMode and not excel.copies
    assert area.Value2 == old and area.NumberFormat == "General" and getattr(area, "FormulaR1C1", None) is None


def test_before_writing_check_the_space_and_all_the_sheets():
    excel = Office()
    excel.sheet.Range = lambda a, b: excel.sheet.data
    with pytest.raises(ActionError, match="won't write over"):
        excel.change(excel.read(False), "column", [(2, "=RC2", "Cost twice")], False)
    other = Sheet()
    other.ProtectContents = True
    excel.book.Worksheets.append(other)
    with pytest.raises(ActionError, match="protected"):
        excel.read(True)
    assert not excel.copies and excel.sheet.data.Value2 == ROWS[1:]


def test_samples_keep_personal_text_local_and_skip_credentials():
    assert "person@example.org" not in prompt("sum", "answer", (("Cost", "Name"), (1, "person@example.org")))
    with pytest.raises(ActionError):
        prompt("sum", "answer", (("Cost", "Passwords"), (1, "secret")))


def test_open_excel_does_not_claim_general_superlatives():
    assert not request("What is the highest mountain?", lambda: True)


def test_sheet_confirmation_is_local_and_explicit(tmp_path, monkeypatch):
    b, _ = together.everything(tmp_path, monkeypatch)
    excel = b.spreadsheet.excel = Office()
    b.spreadsheet.handle("remove duplicates", None)
    b.actions.answer_pending("send it")
    assert not excel.copies and excel.sheet.data.Value2 == ROWS[1:]
    monkeypatch.setattr(b.actions, "_locked", lambda: True)
    assert "computer" in b.actions.pending.run()
    assert not excel.copies


def test_one_failed_restore_does_not_skip_earlier_sheets(monkeypatch):
    excel = Office()
    second = Sheet()
    second.Name = "Travel"
    excel.book.Worksheets.append(second)
    apply, restore = Copy.apply, Copy.restore

    def change(c, sheet):
        apply(c, sheet)
        if sheet is second:
            raise RuntimeError()

    def back(c, sheet):
        if sheet is second:
            raise RuntimeError()
        restore(c, sheet)

    monkeypatch.setattr(Copy, "apply", change)
    monkeypatch.setattr(Copy, "restore", back)
    with pytest.raises(ActionError, match="restore every sheet"):
        excel.change(excel.read(True), "duplicates", [plan("duplicates", params(), ROWS, 1, 1)] * 2, True)
    assert excel.sheet.data.Value2 == ROWS[1:]


def test_a_sort_leaves_comments_and_hand_made_colours_alone():
    for change in (lambda s: setattr(s, "Comments", Box(Count=1)), lambda s: setattr(s.data, "Interior", Box(Color=None))):
        o = Office()
        change(o.sheet)
        tables = o.read(False)
        with pytest.raises(ActionError, match="wrong rows|colours"):
            o.change(tables, "sort", [plan("sort", params(column="Cost", option="desc"), ROWS, 1, 1)], False)
        assert o.sheet.data.Formula == ROWS[1:]


def test_a_yes_already_waiting_cannot_remove_rows(tmp_path, monkeypatch):
    b, _ = together.everything(tmp_path, monkeypatch)
    excel = b.spreadsheet.excel = Office()
    b.spreadsheet.handle("remove duplicates", None)
    b.actions.received_at = 0
    b.actions.answer_pending("yes")
    assert not excel.copies and excel.sheet.data.Value2 == ROWS[1:]
