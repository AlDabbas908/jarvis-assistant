"""Real copies and rendered pages. All people, accounts and desktops are made up."""
from contextlib import closing

import numpy as np
import pypdfium2 as pdfium
import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, DictionaryObject, NameObject as N, StreamObject

from jarvis.file_jobs import run_work
from jarvis.file_work import CantDo
from jarvis.pdf_pages import make
from test_pdf_marks import paper
from test_pdf_pages import booklet


def copy(src, change):
    result = make(src, "stamp " + change, False)
    item, = result["copies"]
    assert item["pages"] == len(PdfReader(src).pages)
    return src.with_name(item["name"])


def pixels(path, index=0, scale=1):
    with closing(pdfium.PdfDocument(path)) as doc, closing(doc[index]) as sheet, closing(sheet.render(scale=scale)) as image:
        return np.asarray(image.to_pil().convert("L"))


def mixed(path):
    writer = PdfWriter()
    for w, h in [(64, 92), (600, 820), (3600, 2400)]:
        for turn in (0, 90, 180, 270):
            page = writer.add_blank_page(w + 160, h + 320)
            page.mediabox.lower_left = (-50, -80)
            page.cropbox.lower_left = (27, 73)
            page.cropbox.upper_right = (27 + w, 73 + h)
            page.rotate(turn)
    writer.write(path)
    return path


def test_visible_foot_and_direction_on_every_rotation_and_size(tmp_path):
    src = mixed(tmp_path / "Atlas.pdf")
    result = copy(src, "footer 1-last Mira Vale")
    for n, (before, after) in enumerate(zip(PdfReader(src).pages, PdfReader(result).pages)):
        assert after.rotation == before.rotation and after.cropbox == before.cropbox and after.mediabox == before.mediabox
        scale = [5, 1, .5][n // 4]
        image = pixels(result, n, scale)
        h, w = image.shape
        y, x = np.where(image < 200)
        assert .85 * h < y.min() < y.max() < h - 1
        assert 0 < x.min() < w / 2 < x.max() < w - 1
        assert np.ptp(x) > 3 * np.ptp(y)
        if n % 4 >= 2:  # 180 apart, exactly the same visible text, including which way up
            assert np.array_equal(image, pixels(result, n-2, scale))


@pytest.mark.parametrize("kind", ["draft", "draft-ar"])
def test_diagonal_light_and_large(tmp_path, kind):
    src = mixed(tmp_path / "Atlas.pdf")
    result = copy(src, kind + " 1-last")
    for n in range(12):
        image = pixels(result, n, [4, 1, .25][n // 4])
        h, w = image.shape
        assert 195 < image.min() < 235
        y, x = np.where(image < 245)
        assert np.corrcoef(x, y)[0, 1] < -.7
        assert np.ptp(x) > w * .45 and np.ptp(y) > h * .45
        assert x.min() > 0 and x.max() < w-1 and y.min() > 0 and y.max() < h-1


def test_numbers_count_unstamped_pages_and_keep_links_forms_and_bookmarks(tmp_path):
    src = booklet(tmp_path / "Form.pdf", 12, decorated=True)
    before = src.read_bytes()
    result = copy(src, "numbers 2-4,4,7,last")
    old = result.read_bytes()
    again = copy(src, "numbers 2-last")
    assert again != result and src.read_bytes() == before and result.read_bytes() == old
    reader = PdfReader(result)
    assert len(reader.pages) == 12
    for n, page in enumerate(reader.pages, 1):
        assert page.extract_text().strip() == (f"page {n} of 12" if n in (2, 3, 4, 7, 12) else "")
    assert reader.get_destination_page_number(reader.outline[0]) == 2
    inside, outside = [a.get_object() for a in reader.pages[1].annotations]
    assert inside["/Dest"][0] == reader.pages[2].indirect_reference
    assert outside["/A"]["/URI"] == "https://example.invalid/notes"
    assert reader.get_fields()["contact"]["/V"] == "Mira Vale 079 555 0123"
    assert reader.pages[2].annotations[0].get_object()["/Subtype"] == "/Widget"


def test_avoid_existing_footer_and_keep_shared_content_and_marks(tmp_path):
    src = paper(tmp_path / "Book.pdf", [(198, 16, "Mira Vale " * 5)], pages=2, earlier=True)
    stamped = copy(src, "numbers 2")
    before, after = pixels(src, 1), pixels(stamped, 1)
    assert np.array_equal(pixels(stamped), before)
    assert np.array_equal(after[:, 190:410], before[:, 190:410])
    y, x = np.where(before != after)
    assert y.min() > 730 and (x.max() < 190 or x.min() > 410)
    page = PdfReader(stamped).pages[1]
    assert "Mira Vale" in page.extract_text() and page.annotations[0].get_object()["/NM"] == "mine"
    # A second stamp mustn't replace the first form or inherit a previous transform.
    again = copy(stamped, "draft 1-last")
    text = PdfReader(again).pages[1].extract_text()
    assert "DRAFT" in text and "page 2 of 2" in text and "Mira Vale" in text
    assert np.all(pixels(again, 1) <= after)


def test_scan_with_a_full_width_footer_and_a_nondefault_transform(tmp_path):
    src = tmp_path / "Sheet.pdf"
    writer = PdfWriter()
    page = writer.add_blank_page(400, 600)
    stream = StreamObject()
    stream.set_data(b"0 g 0 0 400 36 re f 1 0 0 1 300 500 cm")
    page[N("/Contents")] = ArrayObject([writer._add_object(stream)])
    writer.write(src)
    stamped = copy(src, "footer 1-last Mira Vale")
    y, x = np.where(pixels(src) != pixels(stamped))
    assert 520 < y.min() < y.max() < 564
    assert x.min() < 200 < x.max()


@pytest.mark.parametrize("change", ["draft 0", "footer 2-1 Mira", "numbers 1,13", "numbers 2-20"])
def test_bad_selection_publishes_nothing(tmp_path, change):
    src = booklet(tmp_path / "Book.pdf", 12)
    with pytest.raises(CantDo, match="page"):
        copy(src, change)
    assert list(tmp_path.iterdir()) == [src]


@pytest.mark.parametrize("kind", ["locked", "flags", "perms", "unnamed"])
def test_even_a_previous_yes_cannot_stamp_a_signed_or_locked_pdf(tmp_path, kind):
    src = tmp_path / "Book.pdf"
    if kind == "flags":
        booklet(src, signed=True)
    elif kind == "perms":
        paper(src, signed=True)
    else:
        writer = PdfWriter()
        writer.add_blank_page(300, 400)
        if kind == "locked":
            writer.encrypt("made up")
        else:
            field = DictionaryObject({N("/FT"): N("/Sig"), N("/V"): DictionaryObject({N("/Type"): N("/Sig")})})
            writer.root_object[N("/AcroForm")] = DictionaryObject({N("/Fields"): ArrayObject([writer._add_object(field)])})
        writer.write(src)
    before = src.read_bytes()
    done = run_work({"job": "pages", "files": [str(src)], "change": "stamp draft 1-last", "agreed": True}, 30)
    assert ("locked" if kind == "locked" else "break the signature") in done["error"]
    assert list(tmp_path.iterdir()) == [src] and src.read_bytes() == before


def test_signed_widget_outside_the_form_index_on_an_unselected_page(tmp_path):
    src = tmp_path / "Signed.pdf"
    writer = PdfWriter()
    writer.add_blank_page(300, 400)
    page = writer.add_blank_page(300, 400)
    field = writer._add_object(DictionaryObject({N("/FT"): N("/Sig"), N("/V"): DictionaryObject({N("/Type"): N("/Sig")})}))
    widget = DictionaryObject({N("/Subtype"): N("/Widget"), N("/Parent"): field})
    page[N("/Annots")] = ArrayObject([writer._add_object(widget)])
    writer.write(src)
    with pytest.raises(CantDo, match="break the signature"):
        copy(src, "numbers 1")
    assert list(tmp_path.iterdir()) == [src]


@pytest.mark.parametrize("change,words", [("numbers-ar 2-last", "صفحة ٢ من ١٢"), ("footer 2 ميرا فالح", "ميرا فالح")])
def test_arabic_footer_has_joined_ink_and_logical_text(tmp_path, change, words):
    src = booklet(tmp_path / "Book.pdf", 12)
    stamped = copy(src, change)
    assert np.array_equal(pixels(src), pixels(stamped))
    y, x = np.where(pixels(stamped, 1, 3) < 200)
    assert y.min() > 3 * 260 and x.min() < 600 < x.max()
    form = PdfReader(stamped).pages[1]["/Resources"]["/XObject"]["/JarvisStamp"]
    assert ("\ufeff" + words).encode("utf-16-be").hex().encode() in form.get_data()
    mask = form["/Resources"]["/XObject"]["/Letters"]["/SMask"]
    assert min(mask.get_data()) == 0 and max(mask.get_data()) == 255


def test_windows_native_text_when_pillow_lacks_shaping(monkeypatch):
    import sys
    from types import SimpleNamespace
    from unittest.mock import Mock
    from PIL import features
    from jarvis import pdf_stamps

    gui, ui = Mock(), Mock()
    dc = ui.CreateDCFromHandle.return_value.CreateCompatibleDC.return_value
    bitmap = ui.CreateBitmap.return_value
    words = "مسودة"
    size = 20
    # The stand-in supplies white ink over black, as a 32-bit Windows bitmap.
    bitmap.GetBitmapBits.return_value = b"\xff" * (4 * (len(words) + 2) * size * 2 * size)
    monkeypatch.setattr(pdf_stamps, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(features, "check", lambda feature: False)
    monkeypatch.setitem(sys.modules, "win32gui", gui)
    monkeypatch.setitem(sys.modules, "win32ui", ui)
    monkeypatch.setitem(sys.modules, "win32con", SimpleNamespace(TRANSPARENT=1, DT_SINGLELINE=2, DT_VCENTER=4, DT_CENTER=8, DT_NOPREFIX=16, DT_RTLREADING=32))
    assert pdf_stamps._mask(words, size, True).getextrema() == (255, 255)
    assert dc.DrawText.call_args.args[0] == words and dc.DrawText.call_args.args[2] & 32
    dc.DeleteDC.assert_called_once()
    gui.ReleaseDC.assert_called_once()
