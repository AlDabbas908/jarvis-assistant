"""Real on-disk workbooks. Finder, Explorer, Excel, both sign-ins and the phone are stand-ins."""
import io
import zipfile
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace as Box

import pytest
import xlsxwriter
import together

from jarvis.actions.pc import ActionError
from jarvis.conversation import hidden, shown, unkept
from jarvis.join_tables import Columns, JoinTables
from jarvis.workbook_tables import Number, Selection, Sheet, _workbook


def read(path):
    for name, rows, _ in _workbook(path.read_bytes()):
        return [values for _, values, _ in rows]


def local(*paths):
    jobs = Box(in_front_now=lambda: paths, unsaved=lambda p: False)
    return Box(file_jobs=jobs, at_unlocked_computer=lambda: True)


def pair(folder):
    a, b = folder / "East.xlsx", folder / "West.xlsx"
    with xlsxwriter.Workbook(a, {"date_1904": True}) as book:
        sheet = book.add_worksheet("Alpha")
        sheet.write_row(0, 0, ["Item ID", "الإسم", "Cost", "Date", "Code", "Note"])
        sheet.write_row(1, 0, ["0007", "Lumi", 10])
        sheet.write_datetime(1, 3, datetime(2026, 4, 2, 12, 30), book.add_format({"num_format": "d mmm yyyy hh:mm"}))
        sheet.write_number(1, 4, 42, book.add_format({"num_format": "00000"}))
        sheet.write_string(1, 5, "=1+2")
        sheet.write(3, 0, "Subtotal")
        sheet.write_formula(3, 2, "=SUM(C2:C3)", None, 10)
        other = book.add_worksheet("Beta")
        other.write_row(0, 0, ["الاسـم", "ItemID", "Cost"])
        other.write_row(1, 0, ["Zuno", "1234567890123456789", "23.00"])
        other.write_row(2, 0, ["الإجمالي", None, "23.00"])
        hidden_sheet = book.add_worksheet("Hidden")
        hidden_sheet.hide()
        hidden_sheet.write(0, 0, "secret")
    with xlsxwriter.Workbook(b) as book:
        sheet = book.add_worksheet("South")
        sheet.write_row(0, 0, ["  COST ", "الاِسم", "item_id", "Note"])
        sheet.write_formula(1, 0, "=7*6", None, 42)
        sheet.write_row(1, 1, ["Milo", "079 555 0187"])
        sheet.write_string(1, 3, "https://example.invalid/")
        sheet.write_formula(2, 0, "=SUM(A2:A2)", None, 42)
    return a, b


@pytest.mark.parametrize("only,mac", [("claude", False), ("chatgpt", True)])
def test_join_with_everything_listening(tmp_path, monkeypatch, only, mac):
    a, b = pair(tmp_path)
    original = [p.read_bytes() for p in (a, b)]
    existing = tmp_path / "Joined tables.xlsx"
    existing.write_bytes(b"already there")
    brain = together.selected_tables(tmp_path, monkeypatch, a, b, only=only, mac=mac)
    for said in ("Sort by cost in Excel", "add a total in Excel", "how many rows are there in Excel?"):
        assert together.owner(brain, said).startswith("-> spreadsheet")
    reply = together.owner(brain, "Put these spreadsheets together")
    assert reply.startswith("join_tables: I joined 3 rows"), reply
    assert "3 total rows and 1 empty" in reply and "as text" in reply and "saved values" in reply
    assert [p.read_bytes() for p in (a, b)] == original and existing.read_bytes() == b"already there"
    out = tmp_path / "Joined tables 2.xlsx"
    heads, first, second, third = read(out)
    assert heads == ["Item ID", "الإسم", "Cost", "Date", "Code", "Note", "Source"]
    assert first[:3] == ["0007", "Lumi", 10] and first[4:] == [Number(42, "00000"), "=1+2", "East.xlsx / Alpha"]
    assert first[3].format == "yyyy-mm-dd hh:mm:ss"
    assert first[3].value == pytest.approx((datetime(2026, 4, 2, 12, 30) - datetime(1899, 12, 30)).total_seconds()/86400)
    assert second == ["1234567890123456789", "Zuno", "23.00", None, None, None, "East.xlsx / Beta"]
    assert third == ["079 555 0187", "Milo", 42, None, None, "https://example.invalid/", "West.xlsx / South"]
    with zipfile.ZipFile(out) as z:
        xml = z.read("xl/worksheets/sheet1.xml")
        assert b"<f>" not in xml and b"<hyperlink" not in xml and b"secret" not in xml


def uncertain(folder):
    a, b = folder / "Left.csv", folder / "Right.tsv"
    a.write_text("Quantity,Customer Name,Source\n12,Lumi,A\n\nTotal,,12\n")
    b.write_text("Custmer Name\tQty\tOther\nMilo\t16\t=run()\n")
    return a, b


@pytest.mark.parametrize("answer,width", [("yes", 5), ("no", 7), ("only 2", 6)])
def test_one_question_for_all_uncertain_headings(tmp_path, monkeypatch, answer, width):
    brain = together.selected_tables(tmp_path, monkeypatch, *uncertain(tmp_path))
    q = brain.instant("Merge these spreadsheets").text
    assert q.count("?") == 1 and "Qty" in shown(q) and "Custmer" in shown(q)
    assert "Qty" not in hidden(q) and brain.actions.pending.themselves
    out = tmp_path / "Joined tables.xlsx"
    assert not out.exists()
    assert "I joined" in brain.instant(answer).text
    assert not brain.actions.awaiting()
    heads, first, last = read(out)
    assert len(heads) == width and heads[-1] == "Source file"
    assert first[:3] == ["12", "Lumi", "A"] and "=run()" in last
    if answer == "yes":
        assert last == ["16", "Milo", None, "=run()", "Right.tsv / TSV"]


def test_question_is_bound_to_owner_and_snapshot(tmp_path, monkeypatch):
    a, b = uncertain(tmp_path)
    brain = together.selected_tables(tmp_path, monkeypatch, a, b)
    ask = "Combine these spreadsheets"
    brain.away_speaker = Box(computer=False)
    assert "at the computer" in brain.join_tables.handle(ask)
    brain.away_speaker = None
    assert "Qty" in brain.instant(ask).text
    assert "own answer" in brain.actions.answer_pending(unkept("yes"))
    a.write_text("Quantity\n27\n")
    assert "changed" in brain.instant("yes").text
    assert not (tmp_path / "Joined tables.xlsx").exists()


def test_no_collision_or_inference_from_a_cell():
    def sheet(*heads):
        return Sheet(Path("table.xlsx"), "Sheet", heads)
    columns = Columns([sheet("Cost", "Costs"), sheet("Coste")])
    with pytest.raises(ActionError, match="two cells"):
        columns.layout({1, 2})
    with pytest.raises(ActionError, match="identical"):
        Columns([sheet("Item ID", "ItemID")])
    assert not JoinTables.request("don't join these spreadsheets")
    assert not JoinTables.request("combine these spreadsheets then send them")
    assert not JoinTables.request("put these invoices in a spreadsheet")
    assert not JoinTables.request("put this table in Excel")


def test_size_limit_inclusive_and_no_partial_output(tmp_path):
    paths = [tmp_path / f"List{i}.csv" for i in range(51)]
    for p in paths:
        p.write_text("Code\n" + "001\n" * 2000)
    with pytest.raises(ActionError, match="50 files"):
        Selection(local(*paths), 2, 50)
    job = JoinTables(local(*paths[:50]))
    assert "100,000 rows" in job.start()
    assert (tmp_path / "Joined tables.xlsx").is_file()
    paths[0].write_text("Code\n" + "001\n" * 2001)
    with pytest.raises(ActionError, match="100,000"):
        job.start()
    assert len(list(tmp_path.glob("*.xlsx"))) == 1


def test_formula_without_cache_and_damaged_file(tmp_path):
    a, b = pair(tmp_path)
    old = io.BytesIO(b.read_bytes())
    with zipfile.ZipFile(old) as original, zipfile.ZipFile(b, "w") as out:
        for part in original.namelist():
            out.writestr(part, original.read(part).replace(b"<v>42</v>", b"<v/>"))
    with pytest.raises(ActionError, match="no saved result"):
        Selection(local(a, b), 2, 50).read()
    b.write_text("not a workbook")
    assert "couldn't read" in JoinTables.checked(JoinTables(local(a, b)).start)
    assert not (tmp_path / "Joined tables.xlsx").exists()


def test_totals_above_the_headings_and_excel_tables_own_total(tmp_path):
    a, b = tmp_path / "Early.xlsx", tmp_path / "Later.xlsx"
    with xlsxwriter.Workbook(a) as book:
        s = book.add_worksheet("First")
        s.write_formula("B1", "=SUM(B3:B4)", None, 5)
        s.write_row(1, 0, ["Item", "Cost"])
        s.write_row(2, 0, ["Peach", 3])
        s.write_row(3, 0, ["Plum", 2])
    with xlsxwriter.Workbook(b) as book:
        s = book.add_worksheet("Second")
        s.add_table("A1:B3", {"total_row": True, "data": [["Pear", 6]],
                             "columns": [{"header": "Item", "total_string": "All fruit"}, {"header": "Cost"}]})
    report = JoinTables(local(a, b)).start()
    assert "2 total rows and 0 empty rows" in report
    assert [r[0] for r in read(tmp_path / "Joined tables.xlsx")] == ["Item", "Peach", "Plum", "Pear"]


def test_untrusted_words_never_start_a_join_or_enter_a_confirmation_trace(tmp_path, monkeypatch):
    a, b = uncertain(tmp_path)
    brain = together.selected_tables(tmp_path, monkeypatch, a, b)
    assert not JoinTables.request(unkept("join these tables"))
    assert "Qty" in brain.instant("join these tables").text
    assert "Qty" not in brain.actions.pending.question
    assert "Qty" in brain.actions.answer_pending("are you sure?")
    assert "Qty" not in str(brain.instant("cancel").details)
    assert not (tmp_path / "Joined tables.xlsx").exists()


def test_disjoint_columns_stay_separate_and_unselected_or_unsaved_files_stop_the_copy(tmp_path):
    a, b = pair(tmp_path)
    brain = local(a, b)
    files = Selection(brain, 2, 50)
    files.read()
    brain.file_jobs.in_front_now = lambda: (b,)
    with pytest.raises(ActionError, match="changed"):
        files.save("Joined tables", ["Name"], [])
    brain.file_jobs.in_front_now = lambda: (a, b)
    brain.file_jobs.unsaved = lambda p: p == str(a)
    with pytest.raises(ActionError, match="changed"):
        files.save("Joined tables", ["Name"], [])
    assert not (tmp_path / "Joined tables.xlsx").exists()
    assert not Columns([Sheet(a, "West", ("Cost 2025",)), Sheet(b, "East", ("Cost 2026",))]).pairs


def test_unsaved_changes_while_the_copy_is_written(tmp_path, monkeypatch):
    from jarvis import workbook_tables

    paths = pair(tmp_path)
    brain = local(*paths)
    files = Selection(brain, 2, 50)
    write = workbook_tables.write

    def edit(*args, **kw):
        write(*args, **kw)
        brain.file_jobs.unsaved = lambda p: p == str(paths[0])

    monkeypatch.setattr(workbook_tables, "write", edit)
    with pytest.raises(ActionError, match="changed"):
        files.save("Joined tables", ["Name"], [["Mira Quill"]])
    assert not list(tmp_path.glob("Joined tables*"))


def test_never_truncate_an_oversized_heading(tmp_path):
    paths = pair(tmp_path)
    files = Selection(local(*paths), 2, 50)
    with pytest.raises(ActionError, match="too long"):
        files.save("Joined tables", ["a" * 32768], [["Mira Quill"]])
    assert not list(tmp_path.glob("Joined tables*"))
