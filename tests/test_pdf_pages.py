"""Real PDFs, with made-up contents. No password dialog, desktop or account in these tests."""
import errno
import sys
from pathlib import Path

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.annotations import Link
from pypdf.generic import ArrayObject, DictionaryObject, NameObject as N, NumberObject, TextStringObject as T

from jarvis import pdf_pages
from jarvis.pdf_pages import _box as private_box
from jarvis.file_jobs import run_work
from jarvis.file_work import CantDo


@pytest.fixture(autouse=True)
def no_dialog(monkeypatch):
    monkeypatch.setattr(pdf_pages, "_box", lambda prompt: pytest.fail("Use a stand-in for the private field"))


def booklet(path, count=10, *, decorated=False, signed=False):
    writer = PdfWriter()
    for n in range(1, count + 1):
        page = writer.add_blank_page(300 + n, 400 + n % 2)
        if n == 2:
            page.rotate(90)
    if decorated:
        writer.add_outline_item(title="Chapter", page_number=2)
        writer.add_outline_item(title="Appendix", page_number=9)
        writer.add_annotation(1, Link(rect=(1, 2, 30, 40), target_page_index=2))
        writer.add_annotation(1, Link(rect=(1, 40, 30, 60), url="https://example.invalid/notes"))
        field = writer._add_object(DictionaryObject({
            N("/Type"): N("/Annot"), N("/Subtype"): N("/Widget"), N("/FT"): N("/Tx"),
            N("/T"): T("contact"), N("/V"): T("Mira Vale 079 555 0123"),
            N("/Rect"): ArrayObject(map(NumberObject, (20, 30, 120, 70))),
        }))
        writer.pages[2][N("/Annots")] = ArrayObject([field])
        writer.root_object[N("/AcroForm")] = DictionaryObject({N("/Fields"): ArrayObject([field])})
    if signed:
        writer.root_object[N("/AcroForm")] = DictionaryObject({N("/SigFlags"): NumberObject(3), N("/Fields"): ArrayObject()})
    writer.write(path)
    return path


def order(path):
    return [int(page.mediabox.width) - 300 for page in PdfReader(path).pages]


def made(src, change):
    result = pdf_pages.make(src, change, False)
    return [src.parent / c["name"] for c in result["copies"]]


@pytest.mark.parametrize("change,expected", [
    ("keep 4 7", [4, 5, 6, 7]), ("keep last", [10]), ("omit 3", [1, 2, 4, 5, 6, 7, 8, 9, 10]),
    ("odd", [1, 3, 5, 7, 9]), ("even", [2, 4, 6, 8, 10]), ("first 5", [5, 1, 2, 3, 4, 6, 7, 8, 9, 10]),
])
def test_order_and_never_overwrite(tmp_path, change, expected):
    src = booklet(tmp_path / "Mixed.PDF")
    original = src.read_bytes()
    one, = made(src, change)
    before = one.read_bytes()
    two, = made(src, change)
    assert one != two and one.parent == two.parent == src.parent
    assert order(one) == order(two) == expected
    assert src.read_bytes() == original and one.read_bytes() == before


def test_kept_links_bookmarks_and_editable_form(tmp_path):
    src = booklet(tmp_path / "Form.pdf", decorated=True)
    path, = made(src, "keep 2 4")
    result = PdfReader(path)
    assert len(result.outline) == 1 and result.get_destination_page_number(result.outline[0]) == 1
    assert result.outline[0].title == "Chapter"
    inside, outside = [a.get_object() for a in result.pages[0]["/Annots"]]
    assert inside["/Dest"][0] == result.pages[1].indirect_reference
    assert outside["/A"]["/URI"] == "https://example.invalid/notes"
    assert result.get_fields()["contact"]["/V"] == "Mira Vale 079 555 0123"
    assert result.pages[1]["/Annots"][0].get_object()["/Subtype"] == "/Widget"
    assert result.pages[0].rotation == 90


def test_rotation_is_relative_and_sizes_stay(tmp_path):
    src = booklet(tmp_path / "Landscape.pdf")
    path, = made(src, "turn 2 90")
    a, b = PdfReader(src), PdfReader(path)
    assert [p.mediabox for p in a.pages] == [p.mediabox for p in b.pages]
    assert a.pages[1].rotation == 90 and b.pages[1].rotation == 180
    assert sum(p.rotation for p in b.pages) == 180


def test_single_page(tmp_path):
    src = booklet(tmp_path / "Solo.pdf", 1)
    for change in ("omit 1", "even"):
        with pytest.raises(CantDo, match="no pages"):
            made(src, change)
    assert list(tmp_path.iterdir()) == [src]
    path, = made(src, "split 10")
    assert order(path) == [1]


@pytest.mark.parametrize("change", ["keep 0", "turn 99 90", "keep 9 2", "split 0", "omit 1 10", "first 11"])
def test_bad_counts_leave_nothing(tmp_path, change):
    src = booklet(tmp_path / "Ten.pdf")
    with pytest.raises(CantDo, match="page"):
        made(src, change)
    assert list(tmp_path.iterdir()) == [src]


def test_two_thousand_in_one_worker(tmp_path):
    src = booklet(tmp_path / "Book.pdf", 2000)
    done = run_work({"job": "pages", "files": [str(src)], "change": "split 10"}, 60)
    assert len(done["copies"]) == done["total"] == 200
    numbers = []
    for copy in done["copies"]:
        path = tmp_path / copy["name"]
        assert copy["pages"] == 10 and copy["size"] == path.stat().st_size
        numbers.extend(order(path))
    assert numbers == list(range(1, 2001))


def test_disk_full_during_second_piece(tmp_path, monkeypatch):
    src = booklet(tmp_path / "Book.pdf")
    before, write = src.read_bytes(), PdfWriter.write

    def full(self, stream):
        if Path(stream.name).name == "1.pdf":
            raise OSError(errno.ENOSPC, "full")
        return write(self, stream)

    monkeypatch.setattr(PdfWriter, "write", full)
    with pytest.raises(CantDo, match="disk is full"):
        made(src, "split 4")
    assert list(tmp_path.iterdir()) == [src] and src.read_bytes() == before


def test_acrobat_exclusive_lock_or_damaged(tmp_path, monkeypatch):
    src = tmp_path / "Notes.pdf"
    src.write_bytes(b"%PDF-1.4\ninvalid")
    with pytest.raises(CantDo, match="damaged"):
        made(src, "odd")
    src = booklet(src)
    before = src.read_bytes()
    with monkeypatch.context() as m:
        def busy(*args):
            raise PermissionError("sharing violation")

        m.setattr("pypdf.PdfReader", busy)
        with pytest.raises(CantDo, match="Acrobat"):
            made(src, "odd")
    assert list(tmp_path.iterdir()) == [src] and src.read_bytes() == before


def test_a_race_does_not_overwrite_someone_elses_file(tmp_path, monkeypatch):
    src = booklet(tmp_path / "Book.pdf")
    save = pdf_pages.publish

    def race(part, dst):
        if "5 to 8" in dst.name:
            dst.write_bytes(b"someone else")
        save(part, dst)

    monkeypatch.setattr(pdf_pages, "publish", race)
    done = pdf_pages.make(src, "split 4", False)
    assert len(done["copies"]) == 1 and done["total"] == 3
    assert order(tmp_path / done["copies"][0]["name"]) == [1, 2, 3, 4]
    assert (tmp_path / "Book (pages 5 to 8).pdf").read_bytes() == b"someone else"
    assert len(list(tmp_path.iterdir())) == 3


def test_only_the_supplied_password_and_aes_256(tmp_path, monkeypatch):
    src = booklet(tmp_path / "Form.pdf", decorated=True)
    before, secret = src.read_bytes(), "Long test phrase 079 555 0123"
    monkeypatch.setattr(pdf_pages, "_box", lambda prompt: secret)
    done = pdf_pages.make(src, "lock", True)
    assert secret not in str(done)
    locked = tmp_path / done["copies"][0]["name"]
    protected = locked.read_bytes()
    assert secret.encode() not in protected and b"Mira Vale" not in protected
    reader = PdfReader(locked)
    assert reader.is_encrypted and reader.trailer["/Encrypt"]["/Length"] == 256
    assert reader.trailer["/Encrypt"]["/R"] == 6
    assert reader.decrypt(secret) and len(reader.pages) == 10
    with pytest.raises(CantDo, match="locked"):
        made(locked, "odd")
    calls = []
    with monkeypatch.context() as m:
        m.setattr(pdf_pages, "_box", lambda prompt: calls.append(prompt) or "incorrect")
        with pytest.raises(CantDo, match="didn't open"):
            pdf_pages.make(locked, "unlock", True)
    assert len(calls) == 1 and len(list(tmp_path.iterdir())) == 2
    done = pdf_pages.make(locked, "unlock", True)
    copy = PdfReader(tmp_path / done["copies"][0]["name"])
    assert not copy.is_encrypted and copy.get_fields()["contact"]["/V"] == "Mira Vale 079 555 0123"
    assert secret not in str(done) and locked.read_bytes() == protected and src.read_bytes() == before


@pytest.mark.parametrize("answers", [("",), ("  ",), ("a", "b"), ("a" * 128,)])
def test_cancel_mismatch_or_silent_truncation(tmp_path, answers, monkeypatch):
    src = booklet(tmp_path / "Ten.pdf")
    values = iter(answers)
    monkeypatch.setattr(pdf_pages, "_box", lambda prompt: next(values))
    with pytest.raises(CantDo, match="password"):
        pdf_pages.make(src, "lock", True)
    assert list(tmp_path.iterdir()) == [src]


def test_windows_masked_box(monkeypatch):
    from types import SimpleNamespace

    calls = []
    root = SimpleNamespace(withdraw=lambda: None, destroy=lambda: calls.append("closed"))
    dialog = SimpleNamespace(askstring=lambda *a, **kw: calls.append(kw) or "made up")
    monkeypatch.setitem(sys.modules, "tkinter", SimpleNamespace(Tk=lambda: root, simpledialog=dialog))
    monkeypatch.setattr(pdf_pages, "sys", SimpleNamespace(platform="win32"))
    assert private_box("Type here") == "made up"
    assert calls == [{"parent": root, "show": "*"}, "closed"]


def test_mac_secure_box(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock

    app, alert, field = Mock(), Mock(), Mock()
    kit = Mock(NSAlertFirstButtonReturn=1000)
    kit.NSApplication.sharedApplication.return_value = app
    kit.NSAlert.alloc().init.return_value = alert
    kit.NSSecureTextField.alloc().initWithFrame_.return_value = field
    field.stringValue.return_value = "made up"
    monkeypatch.setitem(sys.modules, "AppKit", kit)
    monkeypatch.setattr(pdf_pages, "sys", SimpleNamespace(platform="darwin"))
    alert.runModal.return_value = 1000
    assert private_box("Type here") == "made up"
    alert.setAccessoryView_.assert_called_once_with(field)
    alert.runModal.return_value = 1001
    assert not private_box("Type here")
    field.stringValue.assert_called_once()


@pytest.mark.parametrize("said", ["lock the selected pdf using tiger", "open the locked pdf with hunter2", "unlock it, the password is hunter2",
                                  "encrypt my open pdf with tiger", "protect this file, password is tiger"])
def test_a_password_said_in_the_request_is_left_out(said):
    from types import SimpleNamespace

    from jarvis.pdf_page_jobs import WITHHELD, safe_request

    assert safe_request(SimpleNamespace(actions=None), said) == WITHHELD


def test_a_password_said_while_the_box_is_open_is_left_out():
    import time
    from types import SimpleNamespace

    from jarvis.pdf_page_jobs import WITHHELD, safe_request

    hands = SimpleNamespace(pending=None, awaiting=lambda: False, pdf_box_until=time.monotonic() + 60)
    brain = SimpleNamespace(actions=hands)
    for said in ("the password is hunter2", "set the password to hunter2", "use hunter2 as the password", "lock it with hunter2"):
        assert safe_request(brain, said) == WITHHELD
        hands.pdf_box_until, was = 0, hands.pdf_box_until
        assert safe_request(brain, said) == said
        hands.pdf_box_until = was
    for said in ("what's the weather", "lock this pdf", "unlock the selected pdf", "take the password off this pdf"):
        assert safe_request(brain, said) == said


def test_a_nameless_signature_still_needs_permission_to_make_a_copy(tmp_path):
    src = booklet(tmp_path / "Contract.pdf")
    writer = PdfWriter(clone_from=src)
    value = writer._add_object(DictionaryObject({N("/Type"): N("/Sig"), N("/Contents"): T("example")}))
    field = writer._add_object(DictionaryObject({N("/FT"): N("/Sig"), N("/V"): value}))
    writer.root_object[N("/AcroForm")] = DictionaryObject({N("/Fields"): ArrayObject([field])})
    writer.write(src)
    assert pdf_pages.make(src, "first 2", False) == {"confirm_signature": True}
    assert list(tmp_path.iterdir()) == [src]
