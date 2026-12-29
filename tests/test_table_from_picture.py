import io
import zipfile
from contextlib import contextmanager
from types import SimpleNamespace as Box

import pytest
from PIL import Image

import together
from test_table_reader import DATA, grid, pdf, ruled

from jarvis.actions.pc import ActionError
from jarvis.conversation import hidden, shown
from jarvis.excel_com import Excel
from jarvis.table_from_picture import request
from jarvis.table_layout import layout
from jarvis.table_values import Reading, typed


@pytest.mark.parametrize("said", [
    "put these invoices in a spreadsheet", "make me a spreadsheet for my bills", "copy the text in this picture",
    "put these lab readings in Excel", "make this bank statement a spreadsheet", "sort this table in Excel",
    "make a chart of this in Excel", "put this table in Excel and email it to Nilo", "make the table bigger",
    "put this table from my lab in Excel", "add these to my calendar", "make that a spreadsheet",
])
def test_other_features_keep_their_phrases(said):
    assert not request(said)


@pytest.fixture
def brain(tmp_path, monkeypatch):
    monkeypatch.setattr("jarvis.table_from_picture.IS_MAC", False)  # Windows Excel stand-in
    b, _ = together.everything(tmp_path, monkeypatch)
    b.picture_tables.picture = lambda data: layout(grid(DATA))
    b.file_jobs.in_front_now = lambda: []
    return b


def test_selected_pdf_is_read_locally_and_file_never_overwritten(brain, tmp_path):
    path = tmp_path / "Nilo.pdf"
    path.write_bytes(pdf(ruled(DATA)))
    brain.file_jobs.in_front_now = lambda: [str(path)]
    folder = brain.picture_tables.folder
    folder.mkdir()
    existing = folder / "Table.xlsx"
    existing.write_bytes(b"mine")
    reply = brain.instant("Put this table from the PDF in Excel")
    assert reply.details["local"] == "table_from_picture"
    assert "Table 2.xlsx" in reply.text and "1 cell to check" in reply.text
    assert existing.read_bytes() == b"mine"
    assert "Nilo" not in str(brain.history) + str(reply.details)
    with zipfile.ZipFile(folder / "Table 2.xlsx") as book:
        assert b'Nilo' in book.read("xl/sharedStrings.xml")
        assert b'mergeCell ref="A1:C1"' in book.read("xl/worksheets/sheet1.xml")


def test_two_tables_ask_and_choose_without_saying_or_planning_any_reading(brain):
    brain.picture_tables.picture = lambda data: layout(grid(DATA) + grid([["Name", "Value"], ["=cmd", "1"]], top=250))
    said = brain.instant("Make this table a spreadsheet").text
    assert "Which table" in said and brain.actions.pending.themselves
    assert not brain.picture_tables.folder.exists()
    reply = brain.instant("the second one")
    assert "Table.xlsx" in reply.text
    assert "=cmd" not in str(brain.history) + str(reply.details) + brain._plan_prompt("hello")
    with zipfile.ZipFile(brain.picture_tables.folder / "Table.xlsx") as book:
        strings = book.read("xl/sharedStrings.xml")
        assert b"=cmd" in strings and b"Nilo" not in strings


def test_not_a_table_and_no_screen_when_locked(brain):
    brain.picture_tables.picture = lambda data: []
    assert "couldn't find a table" in brain.instant("Put this table in Excel").text
    brain.actions._locked = lambda: True
    brain.picture_tables.picture = lambda data: pytest.fail("mustn't look")
    assert "at the computer" in brain.instant("Put this table in Excel").text
    assert not brain.picture_tables.folder.exists()


def test_iphone_can_only_supply_its_own_picture(brain):
    brain.away_speaker = Box(computer=False, page_mark="test")
    brain.file_jobs.in_front_now = lambda: pytest.fail("no files from the phone")
    assert "at the computer" in brain.instant("Put this table on my screen in Excel").text
    assert "still photo" in brain.instant("Put this table in Excel").text
    buf = io.BytesIO()
    Image.new("RGB", (32, 32)).save(buf, "PNG")
    brain.photos.take(buf.getvalue())
    result = brain.instant("Make this table a spreadsheet")
    assert "Table.xlsx" in result.text and not brain.photos.new
    assert brain.picture_tables.folder.name in shown(result.text) and brain.picture_tables.folder.name not in hidden(result.text)
    assert "at the computer" in brain.instant("Put this table in the open workbook").text


def test_csv_and_no_action_when_selection_is_wrong(brain, tmp_path):
    assert "select" in brain.instant("Make this table from a PDF a spreadsheet").text
    selected = tmp_path / "Tima.png"
    selected.write_bytes(b"photo")
    brain.file_jobs.in_front_now = lambda: [str(selected)]
    reply = brain.instant("Save this table as CSV")
    assert "CSV can't keep colours" in reply.text
    assert "Tima" in (brain.picture_tables.folder / "Table.csv").read_text()


class Range:
    def __init__(self, a, b):
        self.a, self.b = a, b
        self.EntireRow = self.EntireColumn = Box(Hidden=False)
        self.Hyperlinks = Box(Count=0)

    @property
    def Cells(self):
        return [cell for row in self.rows for cell in row]

    @property
    def rows(self):
        return [[self.a.sheet.Cells(i, j) for j in range(self.a.Column, self.b.Column + 1)]
                for i in range(self.a.Row, self.b.Row + 1)]

    @property
    def Value2(self):
        return tuple(tuple(c.value for c in row) for row in self.rows)

    @Value2.setter
    def Value2(self, values):
        for row, got in zip(self.rows, values):
            for cell, v in zip(row, got):
                if isinstance(v, str):
                    assert v.startswith("'")
                    v = v[1:]
                cell.value = v

    @property
    def HasFormula(self):
        return any(c.formula for c in self.Cells)

    @property
    def MergeCells(self):
        return any(c.MergeCells for c in self.Cells)

    def Merge(self):
        for cell in self.Cells:
            cell.MergeCells = True
            cell.MergeArea = Box(Address="D5:F5")

    def UnMerge(self):
        for cell in self.Cells:
            cell.MergeCells = False

    def ClearContents(self):
        for cell in self.Cells:
            cell.value = None

    @property
    def Interior(self):
        return self

    def __setattr__(self, name, value):
        if name in ("NumberFormat", "Color", "ColorIndex"):
            for cell in self.Cells:
                if name == "NumberFormat":
                    cell.NumberFormat = value
                else:
                    setattr(cell.Interior, name, value)
        else:
            super().__setattr__(name, value)


class Office(Excel):
    def __init__(self):
        super().__init__(None)
        self.visible = True
        self.sheet = Box(Name="Sample", DisplayRightToLeft=False, ListObjects=Box(Count=0), PivotTables=lambda: Box(Count=0),
                         ProtectContents=False, ProtectDrawingObjects=False, ProtectScenarios=False, Range=Range)
        self.cells = {(i, j): Box(sheet=self.sheet, Row=i, Column=j, value=None, formula=False, MergeCells=False, NumberFormat="General",
                                  Interior=Box(ColorIndex=-4142, Color=0)) for i in range(5, 13) for j in range(4, 10)}
        self.sheet.Cells = lambda i, j: self.cells[i, j]
        self.book = Box(FullName="Test.xlsx", ActiveSheet=self.sheet, Worksheets=lambda name: self.sheet)
        self.app = Box(Hwnd=5, ActiveCell=self.cells[5, 4])

    def front(self):
        return self.visible

    @contextmanager
    def session(self, editing=False):
        yield self.app, self.book


def test_excel_requires_range_confirmation_and_supports_undo(brain):
    excel = brain.spreadsheet.excel = Office()
    excel.visible = False
    assert "select the first cell" in brain.instant("Put this table in Excel at the cell I'm on").text
    excel.visible = True
    preview = brain.instant("yes")
    assert "D5:F7" in preview.text and brain.actions.pending.themselves
    assert excel.cells[5, 4].value is None
    assert "D5:F7" in brain.instant("yes please do it").text
    assert excel.cells[5, 4].value is None
    assert "undo that" in brain.instant("yes").text
    assert excel.cells[5, 4].value == "Name" and excel.cells[6, 5].value == 2
    assert excel.cells[7, 5].Interior.Color == 0x84EBFF
    assert "put Excel back" in brain.instant("undo that").text
    assert all(c.value is None and c.NumberFormat == "General" for c in excel.cells.values())


def test_changed_selection_occupied_protected_and_modified_after_insert():
    excel = Office()
    t = typed([[Reading("=Header", span=2), Reading(span=0)], [Reading("+x"), Reading("35%")]])
    dest = excel.preview_picture(t)
    excel.app.ActiveCell = excel.cells[5, 5]
    with pytest.raises(ActionError, match="changed"):
        excel.put_picture(t, dest)
    excel.app.ActiveCell = excel.cells[5, 4]
    excel.sheet.ProtectContents = True
    with pytest.raises(ActionError, match="protected"):
        excel.put_picture(t, dest)
    excel.sheet.ProtectContents = False
    excel.cells[6, 5].value = "mine"
    with pytest.raises(ActionError, match="empty"):
        excel.put_picture(t, dest)
    excel.cells[6, 5].value = None
    ticket = excel.put_picture(t, dest)
    assert excel.cells[5, 4].MergeCells and excel.cells[5, 4].value == "=Header"
    assert excel.cells[6, 4].value == "+x" and excel.cells[6, 5].value == .35
    excel.cells[6, 4].value = "edited"
    with pytest.raises(ActionError, match="changed"):
        excel.undo(ticket)
    assert excel.cells[6, 4].value == "edited"


def test_no_excel_write_from_away_or_after_cancel(brain):
    excel = brain.spreadsheet.excel = Office()
    for reply in ("no", "yes"):
        assert "D5:F7" in brain.instant("Put this table in the open workbook").text
        if reply == "yes":
            brain.away_speaker = Box(computer=False)
        brain.instant(reply)
        assert not excel.copies and excel.cells[5, 4].value is None


@pytest.mark.parametrize("only", ["chatgpt", "claude"])
def test_screen_needs_no_service(tmp_path, only):
    import live_tasks

    def no_model(*args, **kw):
        pytest.fail("no picture or readings should go to a model")
    b, _ = live_tasks.make(tmp_path, only, ask=no_model)
    b.services.ask = no_model
    b.picture_tables.folder = tmp_path / "out"
    b.picture_tables.picture = lambda data: layout(grid(DATA))
    reply = b.instant("Put this table on my screen in Excel")
    assert "Table.xlsx" in reply.text
    assert (tmp_path / "out" / "Table.xlsx").is_file()


def test_failed_merge_rolls_back_and_rtl_respects_existing_sheet_direction(monkeypatch):
    excel = Office()
    t = typed([[Reading("عنوان", span=2), Reading(span=0)], [Reading("كرسي"), Reading("٥")]], rtl=True)
    dest = excel.preview_picture(t)

    def fail(area):
        raise OSError()

    with monkeypatch.context() as patch:
        patch.setattr(Range, "Merge", fail)
        with pytest.raises(ActionError, match="put the table back"):
            excel.put_picture(t, dest)
        assert all(c.value is None for c in excel.cells.values())
    ticket = excel.put_picture(t, dest)
    assert excel.cells[6, 5].value == "كرسي" and excel.cells[6, 4].value == 5
    excel.undo(ticket)
    assert all(not c.MergeCells and c.value is None for c in excel.cells.values())
    excel.sheet.DisplayRightToLeft = True
    excel.put_picture(t, excel.preview_picture(t))
    assert excel.cells[6, 4].value == "كرسي"


def test_choice_cannot_pass_between_phones(brain):
    buf = io.BytesIO()
    Image.new("RGB", (32, 32)).save(buf, "PNG")
    brain.away_speaker = Box(computer=False, page_mark="one")
    brain.photos.take(buf.getvalue())
    brain.picture_tables.picture = lambda data: layout(grid(DATA) + grid(DATA, top=250))
    assert "Which table" in brain.instant("Make this table a spreadsheet").text
    brain.away_speaker.page_mark = "two"
    brain.instant("the first one")
    assert not brain.picture_tables.folder.exists()
