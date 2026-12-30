"""Made-up names and paths. No real app, input device or account."""
from datetime import datetime
from pathlib import Path

import pytest

import together
from test_guide import understood
from test_mac_contacts import mac, whatsapp  # noqa: F401
from test_outlook import mailer, office  # noqa: F401
from test_messages import FakeWhatsApp, make, say

from jarvis import arabic_names, whatsapp_files
from jarvis.arabic import Arabic
from jarvis.conversation import hidden, shown
from jarvis.document_index import Documents
from jarvis.files import Files, Index
from jarvis.messages import Contacts, Person, named, understand
from jarvis.reminders import Reminders


@pytest.mark.parametrize("left,right", [
    ("آ إ أ ٱ ا", "ا ا ا ا ا"), ("هُدَى", "هدي"), ("مَـدْرَسَة", "مدرسه"),
    ("v٢٣ (۴۵)", "V23 (45)"), ("مُحَمَّد Lab ١", "Mohammed Lab 1"),
    ("Muhammad", "محمـد"), ("فاطِمة", "Fatimah"), ("أحمد", "ا\u0654حمد"),
])
def test_keys(left, right):
    assert arabic_names.key(left) == arabic_names.key(right)
    assert arabic_names.key(left) != arabic_names.key(right + "3")


def test_actual_path_and_spelling(tmp_path):
    path = tmp_path / "تقريرُ الفـيزياء (Lab ٢).txt"
    path.write_text("مُحمّد", encoding="utf8")
    opened = []
    files = Files(Index([tmp_path]), opened.append, opened.append)
    for command in ["open تقرير الفيزياء (Lab 2)", "find تقرير الفيزياء Lab ۲"]:
        assert files.handle(command)
        assert opened.pop() == str(path)
    assert files.to_read("تقرير الفيزياء Lab 2", lambda f: Path(f.path).read_text(encoding="utf8")) == "مُحمّد"
    assert not files.handle("open تقرير الفيزياء Lab 3")


def test_index_searches_but_quotes_the_original(tmp_path):
    folder = tmp_path / "Documents"
    folder.mkdir()
    file = folder / "مَدرَسة (Lab ٣).txt"
    text = "مُحَمّد كتب تقرير الفـيزياء (Lab ٢)."
    file.write_text(text, encoding="utf-8")
    lib = Documents(tmp_path / "local.db", [folder])
    lib.update()
    for name in ["Mohammed", "Muhammad", "محمد"]:
        assert lib.matching(name + " الفيزياء 2", "مدرسه Lab 3") == [(file, text)]
    assert not lib.matching("مدرسه")  # a title alone isn't evidence
    msg = dict(id="x", file=file.name, mine=False)
    assert whatsapp_files.choose([msg], "مدرسه Lab 3")[0] == [msg]


def test_contacts_are_distinct_and_keep_their_spelling(tmp_path):
    people = Contacts(tmp_path / "contacts.md", country="962")
    people.save(Person("مُحمّد Lab ٢", phone="962795550112"))
    people.save(Person("محمد Lab 2", phone="962795550113"))
    assert len(people.find("Muhammad Lab 2")) == 2
    assert [p.phone for p in people.find("محمد Lab 2")] == ["962795550113"]
    assert not people.find("محمد Lab 3")
    assert named("محمد Lab ٢", "Mohammed Lab 2") and not named("محمدون", "محمد")
    assert not named("محمد Lab", "علي Lab")
    assert understand("Message مُحمّد on WhatsApp that Lab ٢ starts now").to == "مُحمّد"


@pytest.mark.parametrize("contact", [True, False])
def test_a_possible_match_needs_a_choice_then_a_yes(tmp_path, contact):
    wa = FakeWhatsApp(people=["مُحَمّد"])
    runner = make(tmp_path, whatsapp=wa, known="- مُحَمّد: ٠٧٩ ٥٥٥ ٠١١٢" if contact else "")
    first = say(runner, "whatsapp", "Muhammad", "Lab (٢)")
    assert "Did you mean" in first and "مُحَمّد" in shown(first) and "مُحَمّد" not in hidden(first)
    assert not runner.pending.allow and not wa.sent
    second = runner.answer_pending("yes")
    assert "مُحَمّد" in shown(second) and "Shall I send" in second
    assert not runner.pending.allow and not wa.sent
    runner.answer_pending("no")
    assert not wa.sent and not runner.awaiting()


def test_ambiguous_name_never_picks_the_first(tmp_path):
    wa = FakeWhatsApp()
    runner = make(tmp_path, whatsapp=wa, known="- مُحَمّد: 079 555 0112\n- محمد: 079 555 0113")
    assert "Which" in say(runner, "whatsapp", "Mohammed")
    assert runner.pending.needs and not wa.sent
    runner.answer_pending("yes")
    assert not wa.sent


def test_mac_contact_lookup_is_private(mac):
    book = mac.mac_contacts.reader
    book.people.append(("d", "مُحمّد", "", "سَما", "", "", ""))
    book.data["d", "number"] = [("mobile", "٠٧٩ ٥٥٥ ٠١١٢")]
    for who in ("Muhammad", "محمد", "مُحمّد"):
        answer = mac.instant(f"What's {who}'s number?").text
        assert "079 555 0112" in shown(answer) and "مُحمّد سما" not in hidden(answer)
        assert "079 555" not in hidden(answer)


def test_reminder_keeps_marks_brackets_and_digits(tmp_path):
    reminders = Reminders(tmp_path / "r.json", now=lambda: datetime(2026, 12, 22, 12))
    task = "call مُحمّد (Lab ٢)"
    reminders.handle(f"remind me to {task} at ٦")
    assert reminders.items[0].what == task and reminders.items[0].at.hour == 18
    reminders.change("change", "Muhammad Lab 2", "2026-12-23T16:00")
    assert reminders.items[0].what == task


@pytest.mark.parametrize("only", ["chatgpt", "claude"])
def test_open_then_send_with_everything_on(tmp_path, monkeypatch, only):
    b, done = together.everything(tmp_path, monkeypatch, only=only)
    path, app = together.arabic_file(b, tmp_path)
    language = Arabic({}, lambda *a, **k: pytest.fail("never translate the name"))
    words = "open تقرير الفيزياء"
    assert language.english(words) == words
    assert understood(b, words)["local"] == "file"
    assert done.opened == [str(path)]
    assert path.name not in str((b.history, b.actions.trace))
    assert understood(b, "send it to محمد")["local"] == "whatsapp_file"
    pending = b.actions.pending
    assert "محمد" in pending.whole and path.name in pending.whole and not pending.allow
    assert path.name not in hidden(pending.whole)
    b.instant("no")
    assert not app.sent and not b.actions.awaiting()


def test_mixed_word_paragraphs(tmp_path):
    from docx import Document
    from jarvis.making import document, sources

    name = "مُحمّد (Lab ٢)"
    path = tmp_path / "الفيزياء ٢.docx"
    document.build({"title": "A long English title", "body": f"Test (1)\n\n{name}\n\nLab 12 (سَما)"}, path)
    paras = {p.text: p for p in Document(path).paragraphs}
    assert "<w:bidi" in paras[name]._p.xml
    assert "<w:bidi" not in paras["Lab 12 (سَما)"]._p.xml
    assert [r.text for r in paras[name].runs if r.font.rtl] == ["مُحمّد"]
    assert name in sources.one(path, None).text


def test_mixed_powerpoint_and_notes(tmp_path):
    from pptx import Presentation
    from test_making import one
    from jarvis.making import slides, sources

    name = "مُحمّد (Lab ٢)"
    path = tmp_path / "الفيزياء ٢.pptx"
    slide = one("points", title=name, points=[{"text": "Test (12)", "detail": ""}], notes=name)
    slides.build({"title": "Physics", "subtitle": "", "notes": "", "picture": "", "slides": [slide]}, path)
    page = Presentation(path).slides[1]
    title = page.shapes.title
    assert title.text == name and 'rtl="1"' in title._element.xml and 'a:cs typeface="Arial"' in title._element.xml
    notes = page.notes_slide.notes_text_frame
    assert notes.text == name and 'rtl="1"' in notes.paragraphs[0]._p.xml
    assert name in sources.one(path, None).text


def test_sheet_keeps_text_literal_and_numbers_numeric(tmp_path):
    from zipfile import ZipFile
    from test_making import col
    from jarvis.making import sheet, sources

    path = tmp_path / "الفيزياء ٢.xlsx"
    name = "مُحمّد (Lab ٢)"
    sheet.build({"title": "سجل الصف", "sheets": [{"name": "الدرجات", "columns": [col("الاسم"), col("الدرجة", "number")],
                 "rows": [[name, "١٢٫٥"], ["Lab 2", "۳"], ["=سما", "١٬٢٣٤"]]}]}, path)
    with ZipFile(path) as z:
        table = z.read("xl/worksheets/sheet1.xml").decode()
        styles = z.read("xl/styles.xml").decode()
        strings = z.read("xl/sharedStrings.xml").decode()
    assert 'rightToLeft="1"' in table and 'readingOrder="2"' in styles and 'readingOrder="1"' in styles
    assert name in strings and "=سما" in strings and "<f>" not in table
    assert "<v>12.5</v>" in table and "<v>1234</v>" in table
    assert name in sources.one(path, None).text


def test_pdf_keeps_text_escaped_and_label_together(tmp_path, monkeypatch):
    from jarvis import paper, print_pages

    pages = []
    monkeypatch.setattr(paper, "make_pdf", lambda src, dst: pages.append(src.read_text(encoding="utf-8")))
    print_pages.clean_page("مُحمّد (Lab ٢)\n<script>bad()</script>", "تقرير ٣", tmp_path / "فيزياء.pdf")
    assert '<h1 dir="auto">تقرير ٣</h1>' in pages[0] and 'unicode-bidi:plaintext' in pages[0]
    assert 'مُحمّد (<bdi dir="ltr">Lab ٢</bdi>)' in pages[0] and "<script>" not in pages[0]


@pytest.mark.parametrize("ink,query", [("مُحَمّد", "Muhammad"), ("Mohammed", "محمد"), ("هُدَى ٢", "هدي 2"), ("12 دمحم", "Muhammad ١٢")])
def test_pdf_find_points_at_original_letters(ink, query):
    from jarvis.pdf_text import Words

    words = Words((c, (i, 5, i + 1, 10)) for i, c in enumerate(ink))
    assert list(words.find(query)) == [[(0, 5, len(ink), 10)]]


def test_search_is_not_permission_to_change_an_identity():
    from jarvis.messages import same_contact
    from jarvis.web_mail import fits

    row = dict(who="مُحمّد", subject="فـيزياء (Lab ٢)", address="test@example.invalid")
    assert fits(row, "Muhammad فيزياء Lab 2") and not fits(row, "Muhammad Lab 3")
    assert not same_contact("مُحمّد", "محمد") and not same_contact("محمد", "Muhammad")
    assert same_contact("مُحمّد", "مُحمّد")


def test_desktop_and_phone_isolate_mixed_text():
    static = Path(__file__).parents[1] / "jarvis/hud/static"
    desktop = (static / "index.html").read_text(encoding="utf-8")
    phone = (static / "phone/index.html").read_text(encoding="utf-8")
    render = (static / "phone/phone.js").read_text(encoding="utf-8")
    assert all(f'id="{key}" dir="auto"' in desktop for key in ["ask-input", "heard", "answer", "gt-what"])
    assert 'id="text" type="text" dir="auto"' in phone and 'p.dir = "auto"' in render
    assert '<h2 dir="auto">${esc(f.name)}</h2>' in render


def test_outlook_reads_a_mixed_sender_on_the_stand_in(office, mailer):
    from test_outlook import Mail, ol

    letter = Mail(office, "Me", "تقرير (Lab ٢)")
    letter.SenderName = "مُحمّد"
    office.folders[ol.INBOX].mails.append(letter)
    assert "مُحمّد" in mailer.search("Muhammad", where="inbox")
    assert "مُحمّد" not in mailer.search("Muhammad Lab 3", where="inbox")


def test_whatsapp_preview_is_unkept_and_stays_unread(tmp_path):
    from test_chats import chat, reader
    from jarvis.actions import Action, Plan

    runner, app = reader(tmp_path, chat("مُحمّد", "تقرير (Lab ٢)", 1))
    answer = runner.run(Plan(actions=[Action("whatsapp_read", "Muhammad", text="last")]))
    assert "تقرير (Lab ٢)" in shown(answer) and "تقرير" not in hidden(answer)
    assert not app.opened and not app.sent


def test_mac_contacts_cannot_resolve_a_different_spelling_silently(mac, whatsapp):
    book = mac.mac_contacts.reader
    book.people.append(("d", "مُحمّد", "", "سَما", "", "", ""))
    book.data["d", "number"] = [("mobile", "٠٧٩ ٥٥٥ ٠١١٢")]
    question = say(mac.actions, "whatsapp", "Muhammad")
    assert "مُحمّد" in shown(question) and "مُحمّد" not in hidden(question) and mac.actions.pending.needs
    mac.instant("no")
    assert not whatsapp.sent


def test_reminder_match_needs_confirmation_before_cancellation(tmp_path):
    reminders = Reminders(tmp_path / "r.json", now=lambda: datetime(2026, 12, 22, 12))
    reminders.runner = make(tmp_path)
    reminders.handle("remind me to call مُحمّد at ٦")
    assert "Cancel this reminder?" in reminders.handle("cancel my Muhammad reminder")
    assert reminders.items and not reminders.runner.pending.allow
    reminders.runner.answer_pending("no")
    assert reminders.items


def test_tagged_pdf_reads_in_order_and_finds_the_same_ink(monkeypatch):
    from types import SimpleNamespace
    from jarvis import pdf_text

    def obj(i, part):
        return SimpleNamespace(get_matrix=lambda: SimpleNamespace(b=0, c=0, f=10),
                               get_bounds=lambda: (i, 0, i + 1, 10), extract=lambda: part, back=i >= 3)
    # Chromium emits individually positioned text objects. Combining marks belong to their base.
    parts = [")", "Lab ", "٢", "(", " ", "د", "مّ", "ح", "مُ"]
    monkeypatch.setattr(pdf_text, "_reversed", lambda o: o.back)
    text = SimpleNamespace(get_text_bounded=lambda: "".join(parts), close=lambda: None)
    page = SimpleNamespace(get_textpage=lambda: text, get_objects=lambda **k: (obj(i, part) for i, part in enumerate(parts)))
    assert pdf_text.page_text(page, text) == "مُحمّد (Lab ٢)"
    assert list(pdf_text.read(page, {}).find("Mohammed (Lab 2)")) == [[(0, 0, 9, 10)]]
    text.get_text_bounded = lambda: "محتوى مختلف"
    assert pdf_text.page_text(page, text) == "محتوى مختلف"


def test_spelling_search_never_extends_hands_free_access(tmp_path):
    from test_hands_free import Setup, chat
    from jarvis.actions.pc import ActionError

    stand = Setup(tmp_path, on="")
    stand.app.chats = [chat("مُحمّد", "Lab ٢")]
    stand.r.messages.contacts.save(Person("مُحمّد", whatsapp="مُحمّد"))
    for other in ["Muhammad", "محمد"]:
        with pytest.raises(ActionError):
            stand.h._pick(other, None)
        assert not stand.r.awaiting() and not stand.app.sent and not stand.h.active()


def test_mixed_contact_label_keeps_the_number(mac):
    book = mac.mac_contacts.reader
    book.people.append(("k", "سَما", "", "(Lab ٢)", "", "", ""))
    book.data["k", "number"] = [("mobile", "079 555 0114")]
    answer = mac.instant("What's سما Lab 2's number?").text
    assert "079 555 0114" in shown(answer) and "سَما (Lab ٢)" in shown(answer)
    assert "سَما" not in hidden(answer)
    assert understand("Message سَما (Lab ٢) on WhatsApp that I'll be late").to == "سَما (Lab ٢)"
