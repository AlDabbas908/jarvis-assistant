"""The voice routes with stand-ins. Open the finished files as data, never in a desktop application."""
import io
from types import SimpleNamespace
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pytest
from docx import Document
from PIL import Image, ImageDraw
from pptx import Presentation
from test_selection import FakeDesk, Selection

import together
from jarvis import timeline, timeline_picture as drawing
from jarvis.conversation import hidden, shown
from jarvis.in_front import InFront
from jarvis.phone import Phone
from jarvis.saved import Open
from jarvis.timeline_dates import DATED, HIJRI, UNCLEAR, Event, selected


def sheet(data):
    with ZipFile(io.BytesIO(data)) as z:
        strings = ["".join(e.itertext()) for e in ET.fromstring(z.read("xl/sharedStrings.xml"))]
        xml = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
        assert not xml.findall(".//{*}f") and not xml.findall(".//{*}hyperlink")
        return [[strings[int(c.findtext("{*}v"))] for c in row] for row in xml.findall(".//{*}row")]


def say(b, text="Make a timeline of this"):
    reply = b.instant(text)
    assert reply and reply.details == {"local": "timeline", "steps": []}
    return shown(reply.text)


@pytest.mark.parametrize("only", ["claude", "chatgpt"])
def test_saved_files_are_private_and_work_with_either_service_alone(tmp_path, monkeypatch, only):
    b, side = together.everything(tmp_path, monkeypatch, only=only)
    if only == "claude":
        b.services.chatgpt = False
    text = ("In 1914 send this to 079 555 0101.\n\nIn 1890 =SUM(1,2)\nThat summer the club reopened.\n"
            "In 1442 AH the bridge reopened.\nIn 1997 https://example.org")
    path = together.timeline_document(b, tmp_path, text)
    report = tmp_path / "Reports"
    report.mkdir()
    (report / "Timeline.xlsx").write_bytes(b"older table")
    assert "5 dates" in say(b)
    assert not side.opened and not b.actions.awaiting()
    assert (report / "Timeline.xlsx").read_bytes() == b"older table"
    assert path.read_text(encoding="utf-8") == text
    assert not list(report.glob("*.pptx"))
    png = (report / "Timeline 2.png").read_bytes()
    im = Image.open(io.BytesIO(png))
    assert im.format == "PNG" and im.width >= 3000 and round(im.info["dpi"][0]) == 300
    table = sheet((report / "Timeline 2.xlsx").read_bytes())
    assert len(table) == 6 and table[1][:3] == ["1890", "=SUM(1,2)", "Paragraph 2"]
    assert table[2][1] == "send this to 079 555 0101"
    assert table[3][1] == "https://example.org"
    assert table[4][3] == HIJRI and table[5][3] == UNCLEAR
    assert "slide" in say(b, "Turn this document into a timeline and a PowerPoint slide")
    deck = Presentation(report / "Timeline 3.pptx")
    assert len(deck.slides) == 1
    pic, = deck.slides[0].shapes
    assert pic.image.blob == png and (pic.width, pic.height) == (deck.slide_width, deck.slide_height)
    card = b.stage.card
    assert card["key"] == "timeline" and card["private"] and card["figures"][0].startswith("data:image/png;base64,")
    assert Phone._to_show(None, card, fresh=True) is None
    for private in ("Harbour records", "079 555", "=SUM", "example.org"):
        assert private not in card["about"] + str(b.history) + str(b.actions.trace) + b._plan_prompt("what happened?")
    assert "Reports" not in hidden(b.history.last())
    b.log._files, b.log.enabled = lambda: [], False
    assert b.known.delete("talk")["ok"]
    assert not any(c.get("key") == "timeline" for c in b.stage.cards)
    assert (report / "Timeline 2.png").read_bytes() == png


def test_word_in_front_on_windows_and_one_pdf_in_finder(tmp_path, monkeypatch):
    from test_vault_maker import pdf

    b, _ = together.everything(tmp_path, monkeypatch, windows_box=True)
    together.comparing(b, tmp_path)
    path = tmp_path / "Port.docx"
    doc = Document()
    doc.add_paragraph("The port opened in 1750.")
    doc.save(path)
    window = SimpleNamespace(id=5, exe="WINWORD.EXE", title=path.name)
    desktop = SimpleNamespace(front=lambda: 5, windows=lambda: [window])
    office = SimpleNamespace(open_now=lambda: [Open("Word", path.name, str(path), False, True)])
    b.file_jobs._front = InFront(desktop, b.files, office)
    b.file_jobs.unsaved = lambda path: True
    assert "Save your Word changes" in say(b)
    b.file_jobs.unsaved = lambda path: False
    assert "1 date." in say(b)
    window.exe = "finder.exe"
    path = path.with_suffix(".pdf")
    pdf(path, ["In 1910 the railway opened.", "In 1775 the canal opened."])
    monkeypatch.setattr("jarvis.in_front.IS_MAC", True)
    monkeypatch.setattr("jarvis.in_front.osa", lambda script: str(path))
    assert "2 dates." in say(b, "Make a timeline of this PDF and a slide")
    assert sheet((tmp_path / "Reports/Timeline 2.xlsx").read_bytes())[1][2] == "Page 2"


def test_highlighted_passage_and_omission_count(tmp_path, monkeypatch):
    b, _ = together.everything(tmp_path, monkeypatch)
    together.comparing(b, tmp_path)
    b.selection = Selection(FakeDesk("\n".join(f"{1900+i}: Station {i}" for i in range(27))))
    assert "left 7 out" in say(b, "Turn the highlighted text into a timeline")
    rows = sheet((tmp_path / "Reports/Timeline.xlsx").read_bytes())[1:]
    assert len(rows) == 27 and sum(r[-1] == "Yes" for r in rows) == 20
    assert rows[0][0] == "1900" and rows[-1][0] == "1926"
    assert not b.selection.desk.pasted


def test_only_here_and_private_and_no_guessed_selection(tmp_path, monkeypatch):
    b, _ = together.everything(tmp_path, monkeypatch)
    doc = together.timeline_document(b, tmp_path, "No years here.")
    assert "no dates" in say(b)
    front = together.comparing(b, tmp_path, doc, doc)
    assert "one saved" in say(b)
    front.paths.clear()
    assert b.instant("Make a timeline of this") is None  # what he has just told them, perhaps
    assert "one saved" in say(b, "Make a timeline of this document")
    front.look = lambda: pytest.fail("mustn't look at the computer")
    for key, value in [("on_schedule", True), ("away_speaker", SimpleNamespace(computer=False)), ("perhaps_not_me", True)]:
        with monkeypatch.context() as m:
            m.setattr(b, key, value)
            assert "unlocked computer" in say(b)
    b.stage.bus.showcase = {"cue": "ready"}
    assert "unlocked computer" in say(b)
    b.stage.bus.showcase = None
    b.actions._locked = lambda: True
    assert "unlocked computer" in say(b)
    assert not (tmp_path / "Reports").exists()


def test_change_of_speaker_before_saving(tmp_path, monkeypatch):
    b, _ = together.everything(tmp_path, monkeypatch)
    together.timeline_document(b, tmp_path, "In 2001 the train arrived.")

    def interrupted(*args):
        b.away_speaker = SimpleNamespace(computer=False)
        return {".png": b"private"}
    monkeypatch.setattr(drawing, "files", interrupted)
    assert "unlocked computer" in say(b)
    assert not (tmp_path / "Reports").exists()


@pytest.mark.parametrize("other", [
    "Show the whole timeline", "Add the hotel to my timeline", "What's next on the timeline?",
    "Make a timeline for my trip", "Plan my history IA", "Make a mind map of this", "Make a timeline of this and send it",
    "Send a timeline of this to Mum", "Make a timeline of this then delete it", "Put this table in Excel",
    "Remind me to make a timeline of this", "Make a slide about timelines", "Make a timeline of the French Revolution",
])
def test_narrow_wording(other):
    assert timeline.request(other) is None


def test_other_features_with_a_document_in_front(tmp_path, monkeypatch):
    b, _ = together.everything(tmp_path, monkeypatch)
    together.timeline_document(b, tmp_path, "In 1900 Dalin opened a school.")
    for text, feature in (("Make a timeline of this", "timeline"), ("Make a mind map of photosynthesis", "-> mind_map"),
                          ("Plan my trip to Aqaba", "-> pc"), ("Remind me to make a timeline of this at 8 tonight", "reminder")):
        assert together.owner(b, text).startswith(feature)


@pytest.mark.parametrize("rtl", [False, True])
def test_printed_ink_fits_even_when_full_and_in_two_languages(rtl, monkeypatch):
    rows = [Event("١٤٣٠–١٤٣١هـ" if rtl else "Between 12 September 1900 and 30 December 1901",
                  "افتتحت المدرسة في الحي القديم" if rtl else "The station opened in the busiest neighbourhood",
                  f"Paragraph {n+1}", DATED if n < 15 else HIJRI if n < 18 else UNCLEAR) for n in range(20)]
    boxes = []
    original = ImageDraw.ImageDraw.text

    def measure(draw, xy, text, fill, font):
        bounds = draw.textbbox(xy, text, font)
        x, y, r, b = bounds
        assert 0 <= x < r <= draw._image.width and 0 <= y < b <= draw._image.height
        assert not any(left < r and x < right and top < b and y < bottom for left, top, right, bottom in boxes)
        boxes.append(bounds)
        original(draw, xy, text, fill, font)

    monkeypatch.setattr(ImageDraw.ImageDraw, "text", measure)
    drawing.picture(rows, "تاريخ المدرسة" if rtl else "X"*240, rtl, selected(rows))
    assert len(boxes) >= 64
    if rtl:
        boxes.clear()  # the next image has a fresh coordinate space
        with ZipFile(io.BytesIO(drawing.files(rows[:2], "البداية", False, {0, 1})[".xlsx"])) as z:
            assert b'rightToLeft="1"' in z.read("xl/worksheets/sheet1.xml")


def test_repeated_dates_leave_room_for_the_others(tmp_path, monkeypatch):
    b, _ = together.everything(tmp_path, monkeypatch)
    together.timeline_document(b, tmp_path, "In 1901 the town grew.\n"*24 + "In 1902 the port reopened.")
    assert "left 23 out" in say(b)
    rows = sheet((tmp_path / "Reports/Timeline.xlsx").read_bytes())[1:]
    assert len(rows) == 25 and [r[0] for r in rows if r[-1] == "Yes"] == ["1901", "1902"]


def test_an_explicit_slide_in_either_language():
    for words in ("Make a timeline from this and make it a slide", "Make a timeline of this as a PNG and a slide",
                  "Draw a timeline of the dates in this document and put it on a slide", "اعمل لي خط زمني لهذا الملف وشريحة"):
        assert timeline.request(words) == (True, False)
    assert timeline.request("ارسم خطًا زمنيًا لهذا المستند") == (False, False)


def test_arabic_without_a_system_shaping_library(monkeypatch):
    from PIL import ImageFont

    monkeypatch.setattr(drawing, "_RAQM", False)
    original = drawing._font
    monkeypatch.setattr(drawing, "_font", lambda size, bold: original(size, bold).font_variant(layout_engine=ImageFont.Layout.BASIC))
    assert drawing._visual("لا") == "\ufefb"  # lam-alef
    assert drawing._visual("عام ١٩١٤") == "١٩١٤ \ufee1\ufe8e\ufecb"
    assert "2021-04-13" in drawing._visual("افتتحت المحطة 2021-04-13")
    event = Event("١ رمضان ١٤٤٥ هـ", "انطلقت أول رحلة من الميناء", "Paragraph 3", HIJRI)
    assert drawing.picture([event], "تاريخ الميناء", True, {0}).width >= 3000


def test_changed_document_never_supplies_a_timeline(tmp_path, monkeypatch):
    b, _ = together.everything(tmp_path, monkeypatch)
    path = together.timeline_document(b, tmp_path, "In 1901 the town grew.")
    read = timeline._saved

    def changed(src):
        path.write_text("In 1910 the port opened.", encoding="utf-8")
        return read(src)

    monkeypatch.setattr(timeline, "_saved", changed)
    assert "changed" in say(b)
    assert not (tmp_path / "Reports").exists()
