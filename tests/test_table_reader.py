import io
import subprocess
from types import SimpleNamespace as Box

from PIL import Image, ImageDraw
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from jarvis import screenshot_reader as reader, table_reader
from jarvis.table_layout import Word
from jarvis.table_layout import layout, combine
from jarvis.table_values import typed


def grid(rows, top=10, left=10, slope=0):
    return [Word(text, x, y, x + 6 * len(text), y + 10)
            for i, row in enumerate(rows) for j, text in enumerate(row) if text
            for x in [left + 100 * j] for y in [top + 25 * i + slope * x]]


DATA = [["Name", "May", "June"], ["Nilo", "2", "5"], ["Tima", None, "3"]]


def seen(words):
    """As the local text reader says it."""
    return [reader.Word(w.text, w.left, w.top, w.right - w.left, w.bottom - w.top, w.confidence) for w in words]


def test_sloped_without_rules_and_low_confidence():
    words = grid(DATA, slope=.12)
    words[-1] = words[-1]._replace(confidence=.25)
    g, = layout(words)
    assert [[c.text or None for c in row] for row in g.rows] == DATA
    assert g.rows[2][1].check and g.rows[2][2].check
    assert not layout(grid([["one line"], ["another line"], ["more ordinary text"]]))


def test_two_on_a_page_and_right_to_left():
    rtl = [["سعر", "اسم"], ["٢", "باب"], ["٣", "قلم"]]
    for extra in (grid(rtl, top=180), grid(rtl, left=600)):
        a, b = layout(grid(DATA) + extra)
        assert not a.rtl and b.rtl and b.rows[0][0].text == "اسم"
        assert typed(b.rows, b.rtl).rows[2][1].value == 3


def pdf(*streams):
    writer = PdfWriter()
    for commands in streams:
        page = writer.add_blank_page(400, 300)
        font = DictionaryObject({NameObject(k): NameObject(v) for k, v in
                                 [("/Type", "/Font"), ("/Subtype", "/Type1"), ("/BaseFont", "/Helvetica")]})
        page["/Resources"][NameObject("/Font")] = DictionaryObject({NameObject("/F1"): font})
        stream = DecodedStreamObject()
        stream.set_data(commands.encode())
        page[NameObject("/Contents")] = writer._add_object(stream)
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def ruled(rows):
    commands = ["10 100 300 160 re S", "10 140 m 310 140 l S 10 180 m 310 180 l S 10 220 m 310 220 l S",
                "110 100 m 110 220 l S 210 100 m 210 220 l S", "BT /F1 12 Tf 95 230 Td (Spring sales) Tj ET"]
    for i, row in enumerate(rows):
        for j, value in enumerate(row):
            if value:
                commands.append(f"BT /F1 12 Tf {22 + j * 100} {193 - i * 40} Td ({value}) Tj ET")
    return " ".join(commands)


def test_real_pdf_uses_paths_and_characters_and_continues_on_next_page(monkeypatch):
    def never(*args):
        raise AssertionError("real text shouldn't be rendered")
    monkeypatch.setattr(table_reader, "image_tables", never)
    data = pdf(ruled(DATA), ruled([DATA[0], ["Dima", "4", "1"], ["Total", "6", "9"]]))
    g, = combine(table_reader._pdf(data))
    assert g.rows[0][0].text == "Spring sales" and g.rows[0][0].span == 3
    assert g.rows[0][1].span == 0
    assert len(g.rows) == 6 and g.rows[4][0].text == "Dima"
    assert g.rows[3][1].check and not g.rows[3][1].text
    assert combine(table_reader.pdf_pages(data)) == [g]


def test_scan_uses_local_reader_only_on_the_scanned_page(monkeypatch):
    calls = []
    monkeypatch.setattr(reader, "words", lambda data, size: calls.append(size) or seen(grid(DATA)))
    first, second = table_reader._pdf(pdf(ruled(DATA), ""))
    assert len(first) == len(second) == len(calls) == 1


def test_photo_rules_with_merged_title_and_missing_middle_cell(monkeypatch):
    image = Image.new("RGB", (330, 135), "white")
    draw = ImageDraw.Draw(image)
    for y in [0, 25, 50, 75, 100]:
        draw.line((0, y, 300, y), fill="black", width=2)
    for x in [0, 100, 200, 300]:
        draw.line((x, 25 if x in (100, 200) else 0, x, 100), fill="black", width=2)
    words = [Word("Spring", 130, 5, 165, 19), *grid(DATA, top=32)]
    monkeypatch.setattr(reader, "words", lambda data, size: seen(words))
    g, = table_reader.image_tables(image)
    assert g.rows[0][0].span == 3 and g.rows[-1][1].check
    # A rotated photo is straightened before OCR.
    import numpy as np
    straight = table_reader._straight(image.rotate(12, expand=True, fillcolor="white"))
    assert (np.asarray(straight.convert("L")) < 150).sum(axis=1).max() > 240


def test_windows_positions_from_bytes(monkeypatch):
    def run(cmd, **kw):
        assert "BoundingRect" in cmd[-1] and kw["input"] == b"pixels"
        return Box(stdout=b"10\t5\t12\t13\tTima\n")
    monkeypatch.setattr(reader, "sys", Box(platform="win32"))
    monkeypatch.setattr(subprocess, "CREATE_NO_WINDOW", 1, raising=False)
    monkeypatch.setattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 2, raising=False)
    monkeypatch.setattr(subprocess, "run", run)
    assert table_reader.corners(reader.words(b"pixels", (100, 100))) == [Word("Tima", 10, 5, 22, 18)]


def test_mac_positions_per_word():
    def rectangle(where, error):
        return Box(boundingBox=lambda: Box(origin=Box(x=where[0] / 10, y=.25), size=Box(width=.25, height=.5))), None
    candidate = Box(string=lambda: "May June", confidence=lambda: .7, boundingBoxForRange_error_=rectangle)
    words = reader._vision_words([Box(topCandidates_=lambda count: [candidate])], 100, 80)
    assert table_reader.corners(words) == [Word("May", 0, 20, 25, 60, .7), Word("June", 40, 20, 65, 60, .7)]


def test_converging_borders_are_corrected_before_local_recognition():
    import numpy as np

    photo = Image.new("RGB", (430, 320), "white")
    draw = ImageDraw.Draw(photo)
    draw.polygon([(60, 20), (370, 20), (410, 300), (20, 300)], outline="black", width=3)
    draw.line((215, 20, 215, 300), fill="black", width=3)
    draw.line((40, 160, 390, 160), fill="black", width=3)
    corrected = np.asarray(table_reader._square_up(photo).convert("L")) < 160
    # The two sloping sides are now vertical and alongside the centre line.
    assert (corrected.sum(axis=0) > 240).sum() >= 6


def test_two_distinct_pages_and_a_continuation_with_no_new_heading():
    a, b, c = [layout(grid(rows)) for rows in (DATA, [["Dima", "3", "6"], ["Nima", "7", "1"]],
                                               [["Book", "Author", "Edition"], ["Blue", "Tima", "3"]])]
    first, other = combine([a, b, c])
    assert len(first.rows) == 5 and first.rows[-1][0].text == "Nima"
    assert other.page == 3 and other.rows[0][0].text == "Book"
