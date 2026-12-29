"""Real files with invented contents. No editor, account or model."""
from dataclasses import replace

import pytest
from docx import Document
from docx.oxml import OxmlElement
from pypdf import PdfWriter
from test_vault_maker import pdf

from jarvis.document_diff import CannotRead, Passage, compare


def text_pair(folder, a, b):
    old, new = folder / "Essay draft.txt", folder / "Returned essay.md"
    old.write_text(a, encoding="utf-8")
    new.write_text(b, encoding="utf-8")
    return old, new


def test_essay_moves_duplicates_and_both_kinds_of_absence(tmp_path):
    old = "Introduction\nOne idea\nExample\nExample\nA discarded argument\nEvidence\nConclusion"
    new = "Introduction\nConclusion\nOne idea\nExample\nExample\nEvidence\nA new reference"
    summary, rows = compare(*text_pair(tmp_path, old, new))
    assert "3 changes" in summary
    assert [(r.kind, r.old, r.new) for r in rows] == [
        ("Removed", "A discarded argument", ""), ("Added", "", "A new reference"), ("Moved", "Conclusion", "Conclusion")]
    assert rows[-1].old_at == "Line 7" and rows[-1].new_at == "Line 2"


def test_figures_then_a_reversal_then_names_with_no_invented_quotes(tmp_path):
    old = "Signed by Dana Reed\nYou may not sublet.\nDue on 12 March 2026.\nالراتب ١٥٠ دينار"
    new = "Signed by Robin Cloud\nYou may sublet.\nDue on 12 April 2026.\nالراتب ٢٥٠ دينار"
    _, rows = compare(*text_pair(tmp_path, old, new))
    assert [r.priority for r in rows] == [0, 0, 1, 2]
    assert all(r.old in old and r.new in new for r in rows)
    assert rows[1].new == "الراتب ٢٥٠ دينار" and rows[2].old == "You may not sublet."
    left, right = Passage("1", rows[0].old), Passage("1", rows[0].new)
    assert rows[0].checked(left, right)
    assert not replace(rows[0], old="Due on 12 May").checked(left, right)
    assert not replace(rows[0], new=left.text).checked(left, right)


def test_two_small_changes_on_a_long_page(tmp_path):
    same = "The same words again. " * 5000
    a = same + "It costs £850.50. " + "Bank transfer only. " * 20 + "Payment is not optional. " + same
    b = a.replace("850.50", "850.51").replace("not ", "")
    _, rows = compare(*text_pair(tmp_path, a, b))
    assert len(rows) == 2 and "£850.51" in rows[0].new and "not" in rows[1].old
    assert all(len(r.old) < 150 and r.old in a and r.new in b for r in rows)


def test_equal_and_appearance_alone(tmp_path):
    for a, b, answer in [("A", "A", "identical"), ("A B\nC", "A  \nB C", "look"), ("", "", "identical")]:
        summary, rows = compare(*text_pair(tmp_path, a, b))
        assert answer in summary and not rows
    doc = Document()
    p = doc.add_paragraph("Hello")
    a, b = tmp_path / "a.docx", tmp_path / "b.docx"
    doc.save(a)
    p.runs[0].bold = True
    p.style = "Heading 1"
    doc.save(b)
    summary, rows = compare(a, b)
    assert "look" in summary and not rows


def test_word_tables_and_accepted_view_ignore_deleted_and_moved_from(tmp_path):
    a, b = tmp_path / "a.docx", tmp_path / "b.docx"
    doc = Document()
    p = doc.add_paragraph("The author is ")
    p.add_run("Lina Glen")
    table = doc.add_table(1, 2)
    table.cell(0, 0).text = "Rent"
    table.cell(0, 1).text = "400 JD"
    doc.save(a)
    p.clear().add_run("The author is ")
    for kind, word in [("del", "Lina Glen"), ("moveFrom", "Secret"), ("ins", "Jana Moss")]:
        change = OxmlElement("w:" + kind)
        change.append(p.add_run(word)._r)
        p._p.append(change)
    table.cell(0, 1).text = "450 JD"
    doc.save(b)
    summary, rows = compare(a, b)
    assert "tracked changes" in summary and "accepted" in summary
    assert len(rows) == 2 and rows[0].old_at == "Table 1, row 1, column 2"
    assert rows[0].new == "450 JD" and rows[1].new == "The author is Jana Moss"


def test_real_pdf_200_pages_and_last_page_counts(tmp_path):
    pages = [f"Argument {n} from the first essay. " + "More evidence. " * 8 for n in range(200)]
    a, b = tmp_path / "a.pdf", tmp_path / "b.pdf"
    pdf(a, pages)
    pages[-1] = pages[-1].replace("199", "999")
    pdf(b, pages)
    _, rows = compare(a, b)
    assert len(rows) == 1 and "Page 200" in rows[0].old_at and "999" in rows[0].new


def test_locked_and_picture_only_pdf(tmp_path):
    a, b = text_pair(tmp_path, "old", "new")
    scan = tmp_path / "scan.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=300, height=400)
    writer.write(scan)
    with pytest.raises(CannotRead, match="pictures"):
        compare(a, scan)
    writer.encrypt("pretend")
    writer.write(scan)
    with pytest.raises(CannotRead, match="locked"):
        compare(scan, b)


def test_extra_clause_next_to_changed_clauses(tmp_path):
    old = "Rent is 300 JD\nThey shall not renew\nFire insurance"
    new = "Pets allowed\nRent is 350 JD\nThey shall renew\nFire insurance"
    _, changes = compare(*text_pair(tmp_path, old, new))
    assert [(r.kind, r.new) for r in changes] == [("Changed", "Rent is 350 JD"), ("Changed", "They shall renew"), ("Added", "Pets allowed")]


def test_a_table_value_in_a_different_column(tmp_path):
    a, b = tmp_path / "a.docx", tmp_path / "b.docx"
    for i, path in enumerate((a, b)):
        doc = Document()
        doc.add_table(1, 2).cell(0, i).text = "Refundable"
        doc.save(path)
    _, rows = compare(a, b)
    assert len(rows) == 1 and rows[0].kind == "Moved"
    assert rows[0].old_at.endswith("column 1") and rows[0].new_at.endswith("column 2")


def test_revisions_deleting_a_paragraph_mark_and_a_row(tmp_path):
    a, b = tmp_path / "a.docx", tmp_path / "b.docx"
    doc = Document()
    doc.add_paragraph("No pets")
    doc.save(a)
    doc = Document()
    p = doc.add_paragraph("No ")
    props = OxmlElement("w:rPr")
    props.append(OxmlElement("w:del"))
    p._p.get_or_add_pPr().append(props)
    doc.add_paragraph("pets")
    table = doc.add_table(1, 1)
    table.cell(0, 0).text = "Dogs accepted"
    table.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:del"))
    doc.save(b)
    summary, rows = compare(a, b)
    assert "tracked" in summary and not rows


def test_an_unchanged_number_near_a_changed_name_is_not_a_numeric_change(tmp_path):
    _, rows = compare(*text_pair(tmp_path, "Send 50 to Dana Reed.", "Send 50 to Eris Wood."))
    assert len(rows) == 1 and rows[0].priority > 0


def test_when_a_quote_does_not_check_the_whole_point_is_dropped(tmp_path, monkeypatch):
    monkeypatch.setattr("jarvis.document_diff._spans", lambda *a: [("old", "invented", 0), ("fake", "new", 0), ("old", "new", 1)])
    _, rows = compare(*text_pair(tmp_path, "old", "new"))
    assert [(r.old, r.new) for r in rows] == [("old", "new")]


def test_several_figures_far_apart_in_the_same_paragraph(tmp_path):
    a = "Rent £50 " + "quiet " * 6000 + " Fee £70"
    b = a.replace("50", "51").replace("70", "71")
    _, rows = compare(*text_pair(tmp_path, a, b))
    assert len(rows) == 2 and "£51" in rows[0].new and "£71" in rows[1].new
    assert all(len(r.old) < 100 and r.old in a and r.new in b for r in rows)
