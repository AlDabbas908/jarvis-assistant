"""Small real Word packages, synthetic essays and a stand-in for the foreground Word window."""
from pathlib import Path
from zipfile import ZipFile

import pytest
from docx import Document
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn

from jarvis import essay, wordfile
from jarvis.essay_layout import Layout, _field


def make(tmp_path, *lines):
    path = tmp_path / "Tides.docx"
    doc = Document()
    for line in lines:
        doc.add_paragraph(line)
    doc.save(path)
    return path


def layout(path, kind="all", rules=essay.Rules(), name=""):
    job = Layout(path, kind, rules, name)
    assert job.apply()
    return job.save(lambda: True)


def test_real_headings_references_and_a_cover(tmp_path):
    path = tmp_path / "Tides.docx"
    doc = Document()
    doc.add_heading("Tides", 0)
    doc.add_paragraph("Nia Dalen")
    doc.add_page_break()
    doc.add_paragraph("Introduction").runs[0].bold = True
    doc.add_paragraph('At 5.26, “green” meant “wait”.')
    doc.add_table(1, 1).cell(0, 0).text = "9.008"
    doc.add_paragraph("References")
    doc.add_paragraph("N. Dalen (2024). Shores.")
    doc.save(path)
    before = path.read_bytes()
    rules = essay.Rules("Times New Roman", 12, 2, 1, True)
    out = layout(path, rules=rules, name="Nia Dalen")
    made = Document(out)
    assert path.read_bytes() == before
    title, name, br, contents, field, intro, text, caption, refs, source = made.paragraphs
    assert title.style.name == "Title" and contents.text == "Contents" and _field(field._p, "TOC")
    assert intro.style.name == refs.style.name == "Heading 1"
    assert text.text == 'At 5.26, “green” meant “wait”.'
    assert text.runs[0].font.name == rules.font and text.runs[0].font.size.pt == 12
    assert text.paragraph_format.line_spacing == 2
    assert source.paragraph_format.first_line_indent.inches == -.5
    assert source.paragraph_format.left_indent.inches == .5
    assert _field(caption._p, "SEQ") and caption.text == "Table 1"
    assert made.tables[0].cell(0, 0).text == "9.008"
    s = made.sections[0]
    assert s.left_margin.inches == s.top_margin.inches == 1
    assert s.header.paragraphs[0].text == "Nia Dalen" and _field(s.footer._element, "PAGE")
    again = Layout(out, "all", rules, "Nia Dalen")
    assert not again.uncertain and not again.apply()


def test_no_heading_does_not_invent_one(tmp_path):
    path = make(tmp_path, "It was a long and very rainy week.", "It got worse.")
    assert not Layout(path, "contents", essay.Rules()).apply()
    made = Document(layout(path))
    assert not _field(made._element, "TOC")
    assert made.paragraphs[0].runs[0].font.name == essay.BODY


def test_arabic_in_two_columns_and_existing_fields(tmp_path):
    path = tmp_path / "بحر.docx"
    d = Document()
    d.add_paragraph("المقدمة")
    p = d.add_paragraph("كان البحر هادئًا عند الساعة ١١:٢٣.")
    p._p.get_or_add_pPr().append(OxmlElement("w:bidi"))
    p.runs[0].font.rtl = True
    d.sections[0]._sectPr.find(qn("w:cols")).set(qn("w:num"), "2")
    h = d.sections[0].header.paragraphs[0]
    h.add_run("صفحة ")
    f = OxmlElement("w:fldSimple")
    f.set(qn("w:instr"), " PAGE ")
    h._p.append(f)
    d.save(path)
    made = Document(layout(path))
    assert made.sections[0]._sectPr.find(qn("w:cols")).get(qn("w:num")) == "2"
    assert made.sections[0].footer.is_linked_to_previous
    assert made.paragraphs[0].text == "المحتويات"
    last = made.paragraphs[-1]
    assert last.text == p.text and last.runs[0].font.rtl
    assert last._p.pPr.find(qn("w:bidi")) is not None and last.runs[0]._r.rPr.rFonts.get(qn("w:cs")) == essay.BODY


def rich(tmp_path):
    import io
    from PIL import Image

    path = tmp_path / "Field notes.docx"
    d = Document()
    p = d.add_paragraph("Measurements")
    p.runs[0].font.bold = True
    d.add_paragraph("A total of 29 samples were taken at 4.05.")
    image = io.BytesIO()
    Image.new("RGB", (12, 12), "red").save(image, "PNG")
    d.add_picture(image)
    d.add_paragraph("Blue")._p.append(parse_xml(
        '<m:oMath xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"><m:r><m:t>x²=2</m:t></m:r></m:oMath>'))
    w = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    d.add_paragraph()._p.append(parse_xml(f'<w:ins {w} w:id="2" w:author="Nia"><w:r><w:t>5.9</w:t></w:r></w:ins>'))
    d.add_paragraph()._p.append(parse_xml(f'<w:del {w} w:id="4" w:author="Nia"><w:r><w:delText>5.8</w:delText></w:r></w:del>'))
    d.add_comment(d.add_paragraph("Margin note").runs, text="Keep “8”", author="Nia")
    d.add_paragraph("Shore").add_run()._r.append(parse_xml(f'<w:footnoteReference {w} w:id="3"/>'))
    d.save(path)
    with ZipFile(path, "a") as z:
        z.writestr("word/footnotes.xml", f'<w:footnotes {w}><w:footnote w:id="3"><w:p><w:r><w:t>Coast, 2024</w:t></w:r></w:p></w:footnote></w:footnotes>')
    return path


def test_illustrations_equations_notes_revisions_and_comments(tmp_path):
    path = rich(tmp_path)
    before = Document(path)
    out = layout(path)
    after = Document(out)
    assert any(p.text == "Figure 1" and p.style.name == "Caption" for p in after.paragraphs)
    assert [p._p.xml for p in before.paragraphs[2:]] == [p._p.xml for p in after.paragraphs[-6:]]
    with ZipFile(path) as a, ZipFile(out) as b:
        for part in ("word/comments.xml", "word/footnotes.xml", "word/media/image1.png"):
            assert a.read(part) == b.read(part)
    assert not Layout(out, "all", essay.Rules()).apply()


@pytest.mark.parametrize("part,old,new", [
    ("document", "samples", "sample"), ("document", "29 samples", "28 samples"),
    ("document", "5.8", "5.7"), ("comments", "“8”", '"8"'), ("footnotes", "2024", "2025"),
])
def test_reopen_and_compare_before_exposing_a_copy(tmp_path, monkeypatch, part, old, new):
    path = rich(tmp_path)
    original = path.read_bytes()
    copy = wordfile.copy_with

    def broken(z, out, parts):
        key = f"word/{part}.xml"
        raw = parts.get(key, z.read(key))
        assert old.encode() in raw
        parts[key] = raw.replace(old.encode(), new.encode())
        return copy(z, out, parts)

    monkeypatch.setattr(wordfile, "copy_with", broken)
    with pytest.raises(wordfile.NotEditable, match="words changed"):
        layout(path)
    assert list(tmp_path.iterdir()) == [path] and path.read_bytes() == original


def front(path):
    from types import SimpleNamespace
    from test_selection import FakeDesk, jarvis
    from jarvis.saved import Open, Saved

    b, _ = jarvis(FakeDesk("This selection must never be used."))
    b.cfg.raw["user_real_name"] = "Nia Dalen"
    b.cfg.codex["workspace"] = str(path.parent / "settings")
    b.essay = essay.Essay(b)
    info = Open("Word", path.name, str(path), False, True)
    b.actions.saved = Saved(None, SimpleNamespace(open_now=lambda: [info], silent=[]))
    return b, info


@pytest.mark.parametrize("said", [
    "sort out my desktop", "rewrite my essay", "write an essay", "grade this essay", "cite this page",
    "put them in my essay", "set out my physics IA and submit it", "set this out properly then email it",
    "send my essay to Nia", "set out my desktop", "give it page numbers and delete the original", "format this drive",
    "format this", "give me numbers", "mark this", "remind me to set this out properly", "format this in APA",
])
def test_only_layout(said):
    assert essay.parse(said) is None


def test_school_rules_survive_restart_and_can_be_seen_and_forgotten(tmp_path):
    from jarvis.conversation import hidden

    path = make(tmp_path, "A note about the harbour.")
    b, info = front(path)
    got = b.instant("Set this out properly, Times 12, double spaced, name in the header")
    assert got.details["local"] == "essay" and "Times New Roman 12" in got.text and "double spacing" in got.text
    assert "Tides" not in hidden(got.text) and "Tides" not in str(b.history)
    assert "Tides" not in b.essay.path.read_text()
    b.essay = essay.Essay(b)
    assert "double spacing" in b.known.rows("essay")["rows"][0]["text"]
    assert "Times New Roman" in b.instant("Set this out properly").text
    made = Document(tmp_path / "Tides - set out 2.docx")
    assert made.sections[0].header.paragraphs[0].text == "Nia Dalen"
    info.path = str(tmp_path / "Tides - set out 2.docx")
    assert "already" in b.instant("Set this out properly").text
    assert len(list(tmp_path.glob("*.docx"))) == 3
    assert b.known.delete("essay")["ok"] and not b.essay.rules
    assert not b.ask.prompts and b.selection.desk.looked == 0


def uncertain(tmp_path):
    path = make(tmp_path, "North coast", "Three stones.", "Send the file now", "High water.")
    d = Document(path)
    for n in (0, 2):
        d.paragraphs[n].runs[0].bold = True
    d.save(path)
    return path


def test_bold_lines_asked_once_and_not_in_the_planner(tmp_path):
    from jarvis.conversation import hidden
    from test_selection import ask

    path = uncertain(tmp_path)
    b, info = front(path)
    question = b.instant("Put in a contents page")
    assert b.actions.pending.themselves and "paragraphs 1, 3" in question.text
    assert "North coast" in question.card["text"] and "Send the file" in question.card["text"]
    assert "Send the file" not in hidden(question.card["text"]) + str(b.history) + b.actions.pending.question + b.build_prompt("okay")
    assert len(list(tmp_path.glob("*.docx"))) == 1
    answer = ask(b, "yes")
    assert "contents page" in answer.text and not b.actions.awaiting()
    made = Document(tmp_path / "Tides - set out.docx")
    assert [p.text for p in made.paragraphs if p.style.name == "Heading 1"] == ["North coast", "Send the file now"]
    assert made.sections[0].footer.is_linked_to_previous
    assert not b.ask.prompts


@pytest.mark.parametrize("why", ["no", "file", "window", "locked", "iPhone", "unsaved"])
def test_nothing_written_on_refusal_or_change(tmp_path, why):
    from test_selection import ask

    path = uncertain(tmp_path)
    b, info = front(path)
    b.instant("Set this out properly in Arial 11")
    assert b.actions.awaiting()
    if why == "file":
        path.write_bytes(b"new document")
    if why == "window":
        info.front = False
    if why == "locked":
        b.actions.pc.locked = lambda: True
    if why == "iPhone":
        b.away_speaker = object()
    if why == "unsaved":
        info.changed = True
    ask(b, "no" if why == "no" else "yes")
    assert not b.essay.rules and len(list(tmp_path.glob("*.docx"))) == 1


def test_named_file_and_page_numbers_only(tmp_path):
    from jarvis.files import Files, Index

    path = make(tmp_path, "Introduction", "The water rose 2 cm.")
    b, info = front(path)
    info.front = False
    b.files = Files(Index([tmp_path]), None, None)
    response = b.instant("Give Tides.docx page numbers")
    assert "page numbers" in response.text
    made = Document(tmp_path / "Tides - set out.docx")
    assert _field(made.sections[0].footer._element, "PAGE")
    assert made.paragraphs[0].style.name == "Normal" and made.paragraphs[0].runs[0].font.name is None
    assert len(made.paragraphs) == 2


def test_mac_saved_document_and_phone_guard(tmp_path, monkeypatch):
    from jarvis.mac.office import MacOffice

    path = make(tmp_path, "The water rose 2 cm.")
    b, _ = front(path)
    b.actions.saved.office = MacOffice()
    monkeypatch.setattr(b.actions.saved.office, "_running", lambda: ["Word"])
    monkeypatch.setattr("jarvis.mac.office.osa", lambda *a, **kw: f"Tides.docx\t{path}\ttrue\ttrue")
    b.away_speaker = object()
    assert "unlocked" in b.instant("Set this out properly").text
    assert not (tmp_path / "Tides - set out.docx").exists()
    b.away_speaker = None
    assert "copy" in b.instant("Set this out properly").text


@pytest.mark.parametrize("only", ["chatgpt", "claude"])
def test_either_sign_in_needs_no_model(tmp_path, only):
    import live_tasks
    from jarvis.saved import Open
    from types import SimpleNamespace

    def no_model(*a, **kw):
        pytest.fail("no model")

    path = make(tmp_path, "The high tide was at noon.")
    b, log = live_tasks.make(tmp_path, only, ask=no_model)
    b.services.ask = no_model
    b.actions.saved.office = SimpleNamespace(open_now=lambda: [Open("Word", path.name, str(path), False, True)], silent=[])
    assert "page numbers" in b.instant("Give it page numbers").text
    assert not log and not b.actions.pc.calls


class Word:
    """One live paragraph. Format changes and edits to the notes are visible in WordOpenXML."""
    ReadOnly = TrackRevisions = IsRecordingCustomRecord = False
    ProtectionType = -1
    fail = ""

    def __init__(self, path):
        from types import SimpleNamespace

        self.FullName, self.Content = str(path), self
        self.Sections = SimpleNamespace(Count=1)
        self.Paragraphs = SimpleNamespace(Count=1, Item=lambda n: SimpleNamespace(Range=self))
        self.Font = self.ParagraphFormat = self
        self.Name, self.note, self.records = "Georgia", "Coast 10.3", []
        self.Saved = True

    @property
    def WordOpenXML(self):
        return f'''<pkg:package xmlns:pkg="http://schemas.microsoft.com/office/2006/xmlPackage"
            xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
            <pkg:part pkg:name="/word/document.xml"><pkg:xmlData><w:document><w:body><w:p>
            <w:r><w:rPr><w:rFonts w:ascii="{self.Name}"/></w:rPr><w:t>The rain continued.</w:t></w:r>
            </w:p></w:body></w:document></pkg:xmlData></pkg:part>
            <pkg:part pkg:name="/word/footnotes.xml"><pkg:xmlData><w:footnotes><w:footnote w:id="1">
            <w:p><w:r><w:t>{self.note}</w:t></w:r></w:p></w:footnote></w:footnotes></pkg:xmlData></pkg:part>
            </pkg:package>'''

    def StartCustomRecord(self, label):
        assert not self.IsRecordingCustomRecord
        self.before = self.Name, self.note
        self.IsRecordingCustomRecord = True

    def EndCustomRecord(self):
        assert self.IsRecordingCustomRecord
        self.IsRecordingCustomRecord = False
        if self.before != (self.Name, self.note):
            self.records.append(self.before)
            self.Saved = False

    @property
    def LineSpacingRule(self):
        return 0

    @LineSpacingRule.setter
    def LineSpacingRule(self, value):
        assert self.IsRecordingCustomRecord
        if self.fail == "footnote":
            self.note = "Coast 10.4"
        if self.fail == "formatting":
            raise OSError

    def Undo(self, n):
        assert not self.IsRecordingCustomRecord and n == 1
        self.undone = self.Name, self.note
        self.Name, self.note = self.records.pop()
        return True

    def Redo(self, n):
        self.records.append((self.Name, self.note))
        self.Name, self.note = self.undone
        return True


def window(tmp_path):
    path = layout(make(tmp_path, "The rain continued."), rules=essay.Rules(font="Georgia"))
    b, info = front(path)
    w = Word(path)
    b.word_edit.front = lambda: (7, w, w)
    return b, w


def test_in_place_is_one_native_record_and_put_it_back(tmp_path):
    b, w = window(tmp_path)
    said = b.instant("Set this out properly in the open one")
    assert "one undo" in said.text and len(w.records) == 1 and w.Name == "Calibri"
    assert "Back as it was" in b.instant("put it back").text and w.Name == "Georgia"
    assert not w.records


def test_putting_it_back_never_undoes_an_edit_of_the_users_instead(tmp_path):
    b, w = window(tmp_path)
    b.instant("Set this out properly in the open one")
    for note in ("Coast 99", "Coast 10.3"):  # changed, and typed back
        w.records.append((w.Name, w.note))
        w.note = note
    said = b.instant("put it back").text
    assert "Use Undo in Word" in said and (w.Name, w.note) == ("Calibri", "Coast 10.3")


@pytest.mark.parametrize("why", ["footnote", "formatting", "protected", "first write", "tracking"])
def test_in_place_rolls_back_even_a_note_or_formatting_only_failure(tmp_path, why):
    b, w = window(tmp_path)
    w.records.append(("User's own change", "earlier"))
    w.fail = why
    w.ReadOnly, w.TrackRevisions = why == "protected", why == "tracking"
    if why == "first write":
        w.Paragraphs.Item = lambda n: 1 / 0
    b.instant("Set this out properly in place")
    assert (w.Name, w.note) == ("Georgia", "Coast 10.3")
    assert w.records == [("User's own change", "earlier")] and not w.IsRecordingCustomRecord


def test_native_comparison_accepts_only_expected_additions(tmp_path):
    from jarvis.essay_word import _check

    path = rich(tmp_path)
    job = Layout(path, "all", essay.Rules(header=True), "Nia Dalen")
    job.apply()
    out = job.save(lambda: True)

    def stories(file):
        with ZipFile(file) as z:
            return {n: parse_xml(z.read(n)) for n in z.namelist() if n.startswith(("word/document", "word/comments", "word/footer", "word/header", "word/footnotes"))}

    before, after = stories(path), stories(out)
    _check(before, after, job)
    next(after["word/document.xml"].iter(qn("w:delText"))).text = "5.92"
    with pytest.raises(ValueError, match="changed text"):
        _check(before, after, job)


def test_hand_set_essay_needs_no_change(tmp_path):
    from docx.shared import Inches, Pt

    path = make(tmp_path, "Contents", "Introduction", "The rain continued.")
    doc = Document(path)
    doc.paragraphs[1].style = "Heading 1"
    for style in ("Normal", "Heading 1"):
        doc.styles[style].font.name = "Calibri"
        doc.styles[style].font.size = Pt(12)
        doc.styles[style].paragraph_format.line_spacing = 1.5
    section = doc.sections[0]
    section.left_margin = section.right_margin = Inches(1)
    page = OxmlElement("w:fldSimple")
    page.set(qn("w:instr"), "PAGE")
    section.footer.paragraphs[0]._p.append(page)
    doc.save(path)
    b, info = front(path)
    before = path.read_bytes()
    assert "already" in b.instant("Set this out properly").text
    assert path.read_bytes() == before and list(tmp_path.iterdir()) == [path]


def test_odd_even_headers_and_linked_sections(tmp_path):
    path = make(tmp_path, "Introduction", "The rain continued.")
    doc = Document(path)
    doc.settings.odd_and_even_pages_header_footer = True
    doc.sections[0].footer.paragraphs[0].add_run("Class 9")
    doc.add_section()
    doc.add_paragraph("The clouds passed.")
    doc.save(path)
    out = layout(path)
    made = Document(out)
    assert made.sections[1].footer.is_linked_to_previous
    first = made.sections[0]
    assert first.footer.paragraphs[0].text == "Class 9"
    assert _field(first.footer._element, "PAGE") and _field(first.even_page_footer._element, "PAGE")
    assert not Layout(out, "all", essay.Rules()).apply()


def test_school_rules_alone_and_a_missing_name_use_one_question(tmp_path):
    from test_selection import ask

    path = uncertain(tmp_path)
    b, info = front(path)
    b.cfg.raw["user_real_name"] = ""
    saved = b.instant("My school's rules are Times 12, double spaced, name in the header")
    assert "Times New Roman" in saved.text and len(list(tmp_path.glob("*.docx"))) == 1
    got = b.instant("Set this out properly")
    assert b.actions.pending.needs and "header" in got.text and "paragraphs 1, 3" in got.text
    assert "copy" in ask(b, "use Nia Dalen").text
    assert Document(tmp_path / "Tides - set out.docx").sections[0].header.paragraphs[0].text == "Nia Dalen"
    assert "Nia" not in b.essay.path.read_text()


def test_existing_caption_and_existing_contents_are_left_alone(tmp_path):
    path = make(tmp_path, "Introduction")
    d = Document(path)
    d.add_paragraph("Table 1. Tidal range")
    d.add_table(2, 2)
    d.add_paragraph("Measurements")
    d.save(path)
    out = layout(path)
    made = Document(out)
    assert [p.text for p in made.paragraphs if p.text.startswith("Table")] == ["Table 1. Tidal range"]
    assert not Layout(out, "contents", essay.Rules()).apply()


def test_a_table_at_the_start_keeps_its_caption_with_it(tmp_path):
    path = tmp_path / "Weather.docx"
    doc = Document()
    doc.add_table(1, 2)
    doc.add_heading("The coast", 1)
    doc.save(path)
    made = Document(layout(path))
    assert [p.text for p in made.paragraphs][:3] == ["Contents", "The coast", "Table 1"]


def test_named_school_draft_and_default_rules(tmp_path):
    from test_ia import helper

    path = tmp_path / "pc" / "Nia - Physics IA draft.docx"
    path.parent.mkdir()
    d = Document()
    d.add_paragraph("Sea level rose 5 mm.")
    d.save(path)
    b, info = front(path)
    info.front = False
    b.ias, opened = helper(tmp_path)
    b.ias.names = ["Nia"]
    b.files = b.ias.files
    reply = b.instant("Set out my physics IA")
    assert "Calibri 12" in reply.text and "spacing" in reply.text and "margins" in reply.text
    assert len(list(path.parent.glob("*.docx"))) == 2 and not opened
    assert not b.essay.rules


@pytest.mark.parametrize("name,reply", [("Nia Dalen", "yes"), ("", "use Nia Dalen")])
def test_a_queued_answer_cannot_decide_headings_or_a_header(tmp_path, name, reply):
    from together import queued_answer

    path = uncertain(tmp_path)
    b, _ = front(path)
    b.cfg.raw["user_real_name"] = name
    answer = queued_answer(b, reply)
    b.instant("Set this out properly, name in the header")
    assert b.actions.awaiting()
    answer()
    assert list(tmp_path.glob("*.docx")) == [path]
