"""Real files, a fake desktop, and the real question/answer and undo paths."""
from datetime import date
from pathlib import Path
from types import SimpleNamespace as Box

import pytest
import together
import xlsxwriter
from test_excel_totals import office
from test_join_tables import read
from test_mac_excel import Mac, cells

from jarvis.clean_table import CleanTable, Column, Changes, _date, _number, prepare
from jarvis.conversation import hidden, unkept
from jarvis.making.formulas import serial
from jarvis.workbook_tables import Number, Sheet, _workbook

HEADS = ("Name", "Date", "Amount", "Phone", "Account ID")
FIRST = ("Lumi Venn", "2026-01-13", "12.50", "079 555 0113", "00007")
DATA = (FIRST, FIRST, ("  lumi   venn ", "13 Jan 2026", "12.50", FIRST[3], FIRST[4]),
        ("Lumi Venn", "05/12/2026", "12.50", FIRST[3], FIRST[4]),
        ("Lumi Ven", "05/12/2026", "12.50", FIRST[3], FIRST[4]),
        ("Zuni", "05/12", "12345678901234567", "079 555 0192", "9931"),
        ("Total", None, 62.5, None, None))


def workbook(folder, rows=DATA, heads=HEADS):
    path = folder / "Source.xlsx"
    with xlsxwriter.Workbook(path, {"strings_to_formulas": False}) as book:
        s = book.add_worksheet("Expenses")
        for i, row in enumerate([heads, *rows]):
            s.write_row(i, 0, row)
    return path


@pytest.mark.parametrize("only,mac,order,month,day,partial", [
    ("claude", False, "day first", 12, 5, "5 Dec"), ("chatgpt", True, "month first", 5, 12, "12 May")])
def test_one_date_answer_preview_explicit_yes_copy_and_undo(tmp_path, monkeypatch, only, mac, order, month, day, partial):
    p = workbook(tmp_path)
    before = p.read_bytes()
    b = together.selected_tables(tmp_path, monkeypatch, p, only=only, mac=mac)
    b.deeds.path = tmp_path / "deeds.json"
    out = tmp_path / "Cleaned table.xlsx"
    q = b.instant("Clean up this table")
    assert q.details["local"] == "clean_table" and "day first" in q.text and "05/12" in q.text
    assert "05/12" not in hidden(q.text) and not out.exists()
    preview = b.instant(order)
    assert preview and "Shall I" in preview.text and b.actions.pending.themselves
    for expected in ("Exact repeat rows to remove (1)", "Cells with stray spaces (1)", "Dates to standardize (5)",
                     "Text to numbers (4)", "Name variants to match (1)", "Possible matches to keep", "rows 2 and 4",
                     "1 saved total", "12.50", "Lumi", "row 3 repeats row 2"):
        assert expected in preview.text, preview.text
    assert "Lumi" not in hidden(preview.text) and "Lumi" not in b.actions.pending.question
    assert not out.exists() and p.read_bytes() == before
    assert "own answer" in b.actions.answer_pending(unkept("yes"))
    assert not out.exists()
    result = b.instant("yes")
    assert "Cleaned table.xlsx" in result.text and "Lumi" not in str(result.details)
    assert p.read_bytes() == before
    heads, first, similar, local, near, yearless, total = read(out)
    assert heads == list(HEADS)
    assert first == similar == [FIRST[0], Number(serial(date(2026, 1, 13)), "yyyy-mm-dd"), 12.5, *FIRST[3:]]
    assert local[1] == near[1] == Number(serial(date(2026, month, day)), "yyyy-mm-dd")
    assert local[0] == "Lumi Venn" and near[0] == "Lumi Ven"
    assert yearless == ["Zuni", partial, "12345678901234567", "079 555 0192", "9931"]
    assert total == ["Total", None, 62.5]
    sheets = {name: [v for _, v, _ in rows] for name, rows, _ in _workbook(out.read_bytes())}
    assert any(r[:2] == [2, 4] for r in sheets["Review"][1:])
    assert any(r[:2] == [5, 6] for r in sheets["Review"][1:])
    assert "Lumi" not in b.deeds.path.read_text() and str(out) not in b.deeds.path.read_text()
    cleaned = out.read_bytes()
    assert "Shall I undo" in b.instant("undo that").text and out.exists()
    assert "moved the cleaned copy" in b.instant("yes").text
    assert not out.exists() and p.read_bytes() == before
    archived, = (tmp_path / "workspace" / "undone").rglob(out.name)
    assert archived.read_bytes() == cleaned


def test_independent_columns_no_means_no_and_changed_file_is_not_used(tmp_path, monkeypatch):
    p = workbook(tmp_path, [("05/12", "05/12/2024"), ("07/03", "05/12/2025")], ("Due date", "Start date"))
    b = together.selected_tables(tmp_path, monkeypatch, p)
    out = tmp_path / "Cleaned table.xlsx"
    for answer in ("no", "yes"):
        assert "Due date" in b.instant("Tidy up this spreadsheet").text
        assert "Start date" in b.instant("month first").text
        preview = b.instant("leave them").text
        assert "12 May" in preview and "Dates to standardize (2)" in preview
        if answer == "yes":
            p.write_bytes(b"a fresh selection")
            assert "changed" in b.instant(answer).text
        else:
            b.instant(answer)
        assert not out.exists()


def test_no_overwrite_and_no_undo_of_a_later_edit(tmp_path, monkeypatch):
    p = tmp_path / "Rows.csv"
    p.write_text('Name,Value\n" Lumi ",18\nMilo,=run()\n')
    original = tmp_path / "Cleaned table.xlsx"
    original.write_bytes(b"not mine")
    b = together.selected_tables(tmp_path, monkeypatch, p)
    assert "Shall I" in b.instant("Clean this table up in Excel").text
    out = tmp_path / "Cleaned table 2.xlsx"
    assert out.name in b.instant("yes").text
    assert original.read_bytes() == b"not mine" and read(out)[2][1] == "=run()"
    out.write_bytes(b"edited")
    assert "undo" in b.instant("undo that").text
    assert "changed" in b.instant("yes").text and out.read_bytes() == b"edited"


def test_phone_lock_and_reworded_yes_never_approve(tmp_path, monkeypatch):
    p = workbook(tmp_path, (FIRST, FIRST))
    b = together.selected_tables(tmp_path, monkeypatch, p)
    out = tmp_path / "Cleaned table.xlsx"
    b.away_speaker = Box(computer=False)
    assert "at the computer" in b.clean_table.handle("Clean up this table")
    b.away_speaker = None
    for reply in ("yes but change the filename", "yes"):
        assert "Shall I" in b.instant("Clean up this table").text
        if reply == "yes":
            monkeypatch.setattr(b.actions, "_locked", lambda: True)
        b.actions.answer_pending(reply)
        assert not out.exists()


@pytest.mark.parametrize("mac", [False, True])
def test_active_saved_table_uses_existing_excel_reader(tmp_path, monkeypatch, mac):
    rows = (("Item", "Price"), ("  Pear ", 11), ("Plum", 6), ("Total", 17))
    p = workbook(tmp_path, rows[1:], rows[0])
    b = together.selected_tables(tmp_path, monkeypatch, p)
    front = b.file_jobs.in_front
    front._window = lambda: Box(exe="Excel.exe", id=1)
    if mac:
        host = Mac(monkeypatch)
        host.path, host.active = str(p), "Expenses"
        host.height = len(rows)
        host.rows = host.formulas = cells(rows)
        adapter = host.excel
    else:
        adapter = office(rows)
        adapter.book.FullName = str(p)
        host = adapter.sheet
    together.excel_in_front(b, adapter)
    assert "Cells with stray spaces (1)" in b.instant("Clean this table up in Excel").text
    assert "Cleaned table.xlsx" in b.instant("yes").text
    assert read(tmp_path / "Cleaned table.xlsx")[1] == ["Pear", 11]
    assert not host.writes


def test_no_other_request_is_taken(tmp_path, monkeypatch):
    b = together.selected_tables(tmp_path, monkeypatch, workbook(tmp_path))
    for said, owner in together.TABLE_REQUESTS:
        result = together.owner(b, said)
        assert result.startswith(owner), (said, result)
        b.actions.moved_on()
    for said in ("Clean up the dates", "Remove doubles", "Clean up my recordings", "Don't clean up this table",
                 "Clean up my table and submit it", "How do I clean up this spreadsheet?", "Clean my inbox"):
        assert not CleanTable.request(said)


def test_conservative_values_arabic_and_invalid_dates():
    for value in ("079 555 0113", "00017", "001.90", "1234567890123456", "1,234", "+1234", "=1+1"):
        assert _number(value, set()) == value
    assert _number("١٢٫٥", set()) == 12.5
    assert _date("05/12", True, "") == "05/12"
    assert _date("31/02/2026", True, "day") == "31/02/2026"
    assert _date("12/31/2026", True, "") == Number(serial(date(2026, 12, 31)), "yyyy-mm-dd")
    values = ["مُنى", "منى", "منى"]
    column = Column("الاسم", values)
    assert column.clean(values[0], Changes()) == "منى"


def test_totals_group_boundaries_and_equal_results_of_different_formulas_are_kept():
    rows = [(2, ("Pear", 1)), (3, ("Pear", 1)), (4, ("Total", 2)), (5, ("Pear", 1)), (6, ("Pear", 1))]
    sheet = Sheet(Path("Prices.xlsx"), "Data", ("Item", "Qty"), rows, {4}, formula_rows={2, 3})
    result = prepare(sheet, [Column(h, []) for h in sheet.heads])
    assert result.rows == [r for _, r in rows[:4]] and result.counts["duplicates"] == 1
    assert result.review == [(2, 3, "Same after cleanup")]


def test_a_different_first_row_does_not_hide_near_names_or_normalized_matches():
    names = ["Zuno", "Lumi Venn", "Lumi Ven", " lumi   venn "]
    sheet = Sheet(Path("List.csv"), "CSV", ("Name",), [(n, (v,)) for n, v in enumerate(names, 2)])
    plan = prepare(sheet, [Column("Name", names)])
    assert len(plan.rows) == 4 and not plan.counts["duplicates"]
    assert {(a, b) for a, b, _ in plan.review} == {(3, 4), (3, 5)}


def test_partial_date_before_a_full_date_in_a_column_and_camel_case_ids():
    column = Column("Collected", ["05/12", "2026-03-17"])
    assert column.unclear == "05/12"
    assert column.clean("05/12", Changes()) == "05/12"
    column.order = "month"
    assert column.clean("05/12", Changes()) == "12 May"
    assert Column("CustomerID", ["1234"]).clean("1234", Changes()) == "1234"


def test_saved_active_excel_file_can_have_its_own_office_lock(tmp_path, monkeypatch):
    rows = (("Item", "Price"), ("  Pear ", 11), ("Plum", 6))
    p = workbook(tmp_path, rows[1:], rows[0])
    b = together.selected_tables(tmp_path, monkeypatch, p)
    owner = p.with_name("~$" + p.name)
    owner.write_bytes(b"Excel owner")
    assert "unlocked" in b.clean_table.handle("Clean up this table")
    b.file_jobs.in_front._window = lambda: Box(exe="Excel.exe", id=1)
    adapter = office(rows)
    adapter.book.FullName = str(p)
    together.excel_in_front(b, adapter)
    assert "Cells with stray spaces (1)" in b.instant("Clean this table up in Excel").text
    assert "Cleaned table.xlsx" in b.instant("yes").text
    assert owner.read_bytes() == b"Excel owner" and not adapter.sheet.writes
