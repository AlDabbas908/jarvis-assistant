""" "Finish this" (finish_this.py, actions/boxes.py, making/finish.py): what is asked, that only new words are ever added, and that nothing is sent."""
import base64
import json
import threading
import types
import zipfile
from pathlib import Path

import pytest
import together
from docx import Document
from pptx import Presentation

from jarvis.actions.boxes import Box, Boxes, Typing, blank, cut_at, typed
from jarvis.actions.pc import ActionError
from jarvis.config import Route
from jarvis.finish_this import Copies, Finisher, understand
from jarvis.making.finish import Lost, _follows, finish_slides, join, read_word, unflat
from jarvis.saved import Open

HALF = "hey Omar, about Friday, I was thinking we could"


class Screen(Boxes):
    """A window with a box the cursor is in, and boxes of a form. Whatever is pressed or pasted is kept."""

    def __init__(self, exe="whatsapp.exe", title="Omar", before="", after="", boxes=(), url="", hidden=0):
        self.window, self.exe, self.title, self.before, self.after, self.boxes, self.url, self.hidden = 7, exe, title, before, after, list(boxes), url, hidden
        self.pressed, self.pasted, self.first, self.meanwhile, self.around = [], [], "", lambda: None, "Omar: are we on for Friday?"
        self.desktop = types.SimpleNamespace(front=lambda: self.window, windows=lambda: [types.SimpleNamespace(id=self.window, exe=self.exe, title=self.title)], pc=types.SimpleNamespace(press=self.pressed.append))

    def _read(self, seen, boxes=True):
        seen.typing = Typing(self.before, self.after, self.first) if (self.before + self.after).strip() else None
        if boxes:
            seen.boxes, seen.hidden = [Box(b.name, b.value, b.choice, b.options, b.needed, b.nth, b) for b in self.boxes], self.hidden

    def _on_top(self, window):
        return self.window == window

    def words(self):
        return self.around

    def address(self, seen):
        return self.url

    def _value(self, box):
        return box.ref.value

    def _set(self, box, text):
        box.ref.value = text

    def paste(self, text):
        self.pasted.append(text)
        self.before += text


def make(folder, screen=None, gives=None, docs=(), copies=None):
    screen = screen or Screen(before=HALF)
    prompts, opened = [], []

    def ask(prompt, schema):
        prompts.append(prompt)
        it.meanwhile()
        return json.dumps(it.gives)
    it = Finisher(screen, ask, types.SimpleNamespace(open_now=lambda: list(docs)), copies or Copies(False), Path(folder), user="sir", name="Sam Haddad", open_file=opened.append)
    it.gives = gives or {"what": "a message to Omar about Friday", "ask": "", "whole": False, "rest": " play padel at six. Does that work?"}
    it.route = Route("finish_this", "", "m", "low")
    it.desk = types.SimpleNamespace(busy=threading.RLock(), paste=screen.paste, left=[], put_on_clipboard=lambda t: it.desk.left.append(t))
    it.prompts, it.opened, it.screen, it.meanwhile = prompts, opened, screen, lambda: None
    return it


def say(it, text):
    return it.do(understand(text))


# ---------- what is asked ----------
@pytest.mark.parametrize("said, kind, about", [
    ("Finish this for me", "", ""), ("Hey Jarvis, can you finish this please?", "", ""), ("finish what I started", "", ""), ("finish it off for me", "", ""), ("finish writing this", "", ""),
    ("carry on writing this", "", ""), ("finish this and make it polite", "", ""), ("Finish this message", "message", ""), ("finish this email to my teacher", "message", "to my teacher"),
    ("finish my reply", "message", ""), ("Finish this form", "form", ""), ("finish filling in this form", "form", ""), ("fill in the rest of this form", "form", ""), ("finish this job application", "form", "job"),
    ("Finish my slides", "slides", ""), ("finish my volcano slides", "slides", "volcano"), ("finish the presentation about volcanoes for me", "slides", "about volcanoes"), ("complete this essay", "document", ""),
    ("finish this document", "document", "")])
def test_understood(said, kind, about):
    a = understand(said)
    assert a and (a.kind, a.about) == (kind, about)


@pytest.mark.parametrize("said", [
    "finish the song", "finish it", "I need to finish this", "remind me to finish this essay", "finish my essay by Friday", "finish this tomorrow", "when does this finish?", "finish my IA", "finish the quiz",
    "finish what you were saying", "did you finish the slides?", "finish the job", "finish my homework", "how do I finish this level?", "finish the rest", "stop", "finish my slides on Friday", "complete the sentence with me later"])
def test_not_this(said):
    assert understand(said) is None


# ---------- where the cursor is ----------
def test_the_cursor_is_found_when_a_browser_tells_of_the_whole_page():
    assert cut_at("see you at", "Omar: hi\nsee you at", "\nSend") == 10
    assert cut_at("see you at", "Omar: hi\nsee", " you at\nSend") == 3
    assert cut_at("see you at", "elsewhere", "entirely") is None


def test_words_go_behind_what_is_there():
    assert typed("see you at", "", "", False, "ctrl+end").first == "ctrl+end"          # nobody knows where the cursor is
    assert typed("see you at", "see you at", "", False, "ctrl+end").first == ""
    assert typed("see you at", "see you at", "", True, "ctrl+end").first == "right"    # highlighted words would be typed over
    assert typed("  ", "", "", False, "ctrl+end") is None


@pytest.mark.parametrize("had, rest, whole", [
    ("I'll be", " late.", "I'll be late."), ("see you tomor", "row at six", "see you tomorrow at six"), ("I'm sorry.", "The bus is late.", "I'm sorry. The bus is late."),
    ("I'll be", "I'll be late.", "I'll be late."), ("I'll be ", " late.", "I'll be late.")])
def test_joined(had, rest, whole):
    assert had + join(had, rest) == whole


# ---------- a message ----------
def test_a_message_goes_on_where_it_stopped(tmp_path):
    it = make(tmp_path)
    said = say(it, "finish this")
    assert it.screen.before == f"{HALF} play padel at six. Does that work?" and not it.screen.pressed
    assert "a message to Omar about Friday" in said and "nothing is sent" in said
    assert "are we on for Friday?" in it.prompts[0] and HALF in it.prompts[0]
    assert it.done[1] == {"do": "ctrl_z", "title": "Omar"}


def test_the_signature_stays_behind_it(tmp_path):
    it = make(tmp_path, Screen("outlook.exe", "Trip - Message", before="Dear Ms Rand,\n\nI am writing to ask", after="\n\nSam Haddad"))
    say(it, "finish this email")
    assert it.screen.after == "\n\nSam Haddad" and "Sam Haddad" in it.prompts[0]


def test_an_empty_reply_isnt_half_written(tmp_path):
    it = make(tmp_path, Screen("outlook.exe", "RE: Trip", after="From: Ms Rand\nAre you coming?"))
    assert "nothing written there yet" in say(it, "finish this") and not it.prompts


def test_nothing_goes_in_once_the_user_has_moved_on(tmp_path):
    for change in (lambda s: setattr(s, "window", 8), lambda s: setattr(s, "before", s.before + " go")):
        it = make(tmp_path)
        it.meanwhile = lambda: change(it.screen)
        assert "clipboard" in say(it, "finish this")
        assert not it.screen.pasted and it.desk.left == ["play padel at six. Does that work?"] and not it.done


def test_finished_already_or_not_clear(tmp_path):
    it = make(tmp_path, gives={"what": "a message to Omar", "ask": "", "whole": True, "rest": " more"})
    assert "finished to me" in say(it, "finish this") and not it.screen.pasted
    it.gives = {"what": "", "ask": "Is it for Friday or Saturday", "whole": False, "rest": "x"}
    assert "Friday or Saturday?" in say(it, "finish this") and not it.screen.pasted


def test_it_is_never_sent(tmp_path):
    a = understand("finish this message and send it")
    it = make(tmp_path)
    said = it.do(a)
    assert a.sends and "nothing is sent" in said and "Sending it is yours" in said and not it.screen.pressed


def test_what_cant_be_seen_is_said(tmp_path):
    assert "Click where you stopped" in say(make(tmp_path, Screen()), "finish this")
    assert "Google's own editor" in say(make(tmp_path, Screen("chrome.exe", url="docs.google.com/document/d/1", before="x")), "finish this")
    assert "hands off" in say(make(tmp_path, Screen("powershell.exe", before="rm -r")), "finish this")


# ---------- a form ----------
def form():
    return [Box("Full name", "Sam Haddad"), Box("City"), Box("Country", "Select...", True, ["Jordan", "Spain"]), Box("Why do you want to join?"), Box("I agree to the terms (type yes)"), Box("Phone", "079")]


ANSWERS = {"what": "the application for the robotics club", "ask": "", "missing": ["your student number"],
           "answers": [{"box": 1, "answer": "Someone Else"}, {"box": 2, "answer": "Amman"}, {"box": 3, "answer": "jordan"}, {"box": 5, "answer": "yes"}, {"box": 99, "answer": "x"}]}


def test_a_form_gets_only_what_is_empty(tmp_path):
    it = make(tmp_path, Screen("chrome.exe", "Robotics club", boxes=form(), hidden=1), ANSWERS)
    it.facts = lambda about: "- They live in Amman" if "City" in about else ""
    said = say(it, "finish this")
    assert [b.value for b in it.screen.boxes] == ["Sam Haddad", "Amman", "Jordan", "", "", "079"]
    assert "2 boxes" in said and "student number" in said and "password" in said and "yours to do" in said
    assert "They live in Amman" in it.prompts[0] and "[2] City: EMPTY" in it.prompts[0]


def test_a_form_can_be_emptied_again(tmp_path):
    it = make(tmp_path, Screen("chrome.exe", "Robotics club", boxes=form()), ANSWERS)
    say(it, "finish this form")
    how = json.loads(json.dumps(it.done[1]))
    it.screen.boxes[1].value = "Irbid"  # they have changed it since
    assert "empty again" in it.undo_form(how)
    assert [b.value for b in it.screen.boxes][:3] == ["Sam Haddad", "Irbid", ""]
    it.screen.window = 8
    with pytest.raises(ActionError):
        it.undo_form(how)


def test_a_box_filled_meanwhile_is_left(tmp_path):
    it = make(tmp_path, Screen("chrome.exe", "Robotics club", boxes=form()), ANSWERS)
    it.meanwhile = lambda: setattr(it.screen.boxes[1], "value", "Zarqa")
    assert "City" in say(it, "finish this form") and it.screen.boxes[1].value == "Zarqa"


def test_an_email_in_a_browser_isnt_a_form(tmp_path):
    it = make(tmp_path, Screen("chrome.exe", "Compose", before="Hi Ms Rand, I wanted to ask whether", boxes=[Box("To", "rand@school.example"), Box("Cc"), Box("Subject"), Box("Message Body", "Hi")]))
    say(it, "finish this")
    assert it.screen.pasted


def test_a_list_nobody_picked_from_is_empty():
    assert blank(Box("Country", "Please select", True)) and not blank(Box("Country", "Jordan", True)) and not blank(Box("Motto", "Select the best"))


# ---------- slides ----------
def deck(path):
    d = Presentation()
    for title, points in (("Volcanoes", None), ("How they form", ["Plates move", "Magma ri"]), ("Famous eruptions", [])):
        s = d.slides.add_slide(d.slide_layouts[0 if points is None else 1])
        s.shapes.title.text = title
        for n, p in enumerate(points or []):
            f = s.placeholders[1].text_frame
            (f.paragraphs[0] if not n else f.add_paragraph()).text = p
    d.save(path)
    return path


MORE = {"what": "a talk on volcanoes", "ask": "", "missing": ["a picture of your own model"],
        "boxes": [{"box": "2.2", "rest": "ses through the cracks", "lines": ["It cools into rock"]}, {"box": "3.2", "rest": "", "lines": ["Vesuvius, 79", "Krakatoa, 1883"]}],
        "slides": [{"after": 3, "title": "Living beside one", "points": ["Rich soil", "Early warnings"], "notes": ""}, {"after": 3, "title": "What to remember", "points": ["Plates, magma, pressure"], "notes": ""}]}


def test_slides_are_finished_in_a_copy(tmp_path):
    path = deck(tmp_path / "Volcanoes.pptx")
    was = path.read_bytes()
    it = make(tmp_path / "made", Screen("powerpnt.exe", "Volcanoes"), MORE, [Open("PowerPoint", "Volcanoes.pptx", str(path), False, True)])
    said = say(it, "finish this")
    assert path.read_bytes() == was and it.opened == [tmp_path / "made" / "Volcanoes, finished.pptx"]
    slides = list(Presentation(it.opened[0]).slides)
    assert [s.shapes.title.text for s in slides] == ["Volcanoes", "How they form", "Famous eruptions", "Living beside one", "What to remember"]
    assert slides[1].placeholders[1].text_frame.text == "Plates move\nMagma rises through the cracks\nIt cools into rock"
    assert slides[2].placeholders[1].text_frame.text == "Vesuvius, 79\nKrakatoa, 1883"
    assert "2 new slides" in said and "Yours are as you left them" in said and "picture of your own model" in said and "[3.2] EMPTY box for text" in it.prompts[0]


def test_slides_by_name(tmp_path):
    path = deck(tmp_path / "Volcanoes.pptx")
    it = make(tmp_path / "made", Screen("chrome.exe", "News"), MORE)
    it.named = lambda about, kinds: str(path) if about == "volcano" and kinds == (".pptx",) else None
    assert "finished copy is open" in say(it, "finish my volcano slides")
    assert "can't see any slides" in say(it, "finish my slides")


def test_words_that_went_missing_are_noticed(tmp_path, monkeypatch):
    assert _follows(["a", "b"], ["new", "a and more", "b"]) and not _follows(["a", "b"], ["b", "a"]) and not _follows(["a"], ["A"])
    import jarvis.making.finish as f

    path = deck(tmp_path / "v.pptx")
    monkeypatch.setattr(f, "_add_line", lambda frame, text: setattr(frame, "text", text))
    with pytest.raises(Lost):
        finish_slides(path, tmp_path / "out.pptx", MORE)


def test_a_deck_without_changes_in_reach_isnt_guessed_at(tmp_path):
    path = deck(tmp_path / "Volcanoes.pptx")
    it = make(tmp_path / "made", Screen("powerpnt.exe"), MORE, [Open("PowerPoint", "Volcanoes.pptx", str(path), True, True)])
    assert "Save it, then ask me again" in say(it, "finish this") and not it.opened and not it.prompts


# ---------- Word ----------
def paper(path):
    d = Document()
    d.add_heading("Beams", 0)
    d.add_heading("Introduction", 1)
    d.add_paragraph("A beam bends when a load is put on it, and this report measures how far.")
    d.add_table(1, 2).rows[0].cells[0].text = "Load"
    d.add_heading("Method", 1)
    p = d.add_paragraph("A ruler was clamped to the table and ")
    p.add_run("weights were").bold = True
    d.add_heading("Conclusion", 1)
    d.save(path)
    return path


PARTS = {"what": "a lab report on beams", "ask": "", "missing": [], "parts": [
    {"after": 5, "join": True, "kind": "text", "text": " hung from its end."}, {"after": 5, "join": False, "kind": "bullet", "text": "Five loads\nThree readings each"},
    {"after": 6, "join": False, "kind": "text", "text": "The beam bent further with every load."}, {"after": 6, "join": False, "kind": "heading 1", "text": "Sources"}]}


def test_a_document_is_finished_in_a_copy(tmp_path):
    path = paper(tmp_path / "Beams.docx")
    assert "[5] A ruler was clamped to the table and weights were" in read_word(path) and "(a table)" in read_word(path)
    it = make(tmp_path / "made", Screen("winword.exe", "Beams"), PARTS, [Open("Word", "Beams.docx", str(path), False, True)])
    said = say(it, "finish this essay")
    got = Document(it.opened[0])
    assert [(p.style.name, p.text) for p in got.paragraphs] == [
        ("Title", "Beams"), ("Heading 1", "Introduction"), ("Normal", "A beam bends when a load is put on it, and this report measures how far."), ("Heading 1", "Method"),
        ("Normal", "A ruler was clamped to the table and weights were hung from its end."), ("List Bullet", "Five loads"), ("List Bullet", "Three readings each"), ("Heading 1", "Conclusion"),
        ("Normal", "The beam bent further with every load."), ("Heading 1", "Sources")]
    assert len(got.tables) == 1 and "Yours is as you left it" in said


def test_an_empty_document(tmp_path):
    Document().save(tmp_path / "New.docx")
    it = make(tmp_path, Screen("winword.exe"), PARTS, [Open("Word", "New.docx", str(tmp_path / "New.docx"), False, True)])
    assert "nothing in it yet" in say(it, "finish this") and not it.prompts


def test_what_word_holds_unsaved_becomes_a_file(tmp_path):
    """The way Word tells of a document that isn't saved: every part of the .docx in one piece of XML."""
    path, kinds, parts = paper(tmp_path / "Beams.docx"), {}, []
    from lxml import etree

    with zipfile.ZipFile(path) as z:
        for e in etree.fromstring(z.read("[Content_Types].xml")):
            kinds[e.get("PartName") or e.get("Extension")] = e.get("ContentType")
        for name in z.namelist():
            if name == "[Content_Types].xml":
                continue
            kind, data = kinds.get(f"/{name}") or kinds.get(name.rsplit(".", 1)[-1]), z.read(name)
            xml = etree.tostring(etree.fromstring(data)).decode() if name.endswith((".xml", ".rels")) else None
            parts.append(f'<pkg:part pkg:name="/{name}" pkg:contentType="{kind}">' + (f"<pkg:xmlData>{xml}</pkg:xmlData>" if xml else f"<pkg:binaryData>{base64.b64encode(data).decode()}</pkg:binaryData>") + "</pkg:part>")
    unflat('<?xml version="1.0" standalone="yes"?><pkg:package xmlns:pkg="http://schemas.microsoft.com/office/2006/xmlPackage">' + "".join(parts) + "</pkg:package>", tmp_path / "back.docx")
    assert read_word(tmp_path / "back.docx") == read_word(path)


# ---------- in Jarvis ----------
def test_in_jarvis(tmp_path, monkeypatch):
    brain, _ = together.everything(tmp_path, monkeypatch)
    assert brain.instant("finish this for me") is None
    d = brain.route("finish this for me")
    assert d.route == "finish_this"
    r = brain.answer("finish this for me", d)
    assert "nothing is sent" in r.text and brain.finisher.screen.pasted and r.details["local"] == "finish_this"
    assert brain.deeds.items[-1].did.startswith("finished what you were writing") and brain.deeds.items[-1].how["do"] == "ctrl_z"
    brain.finisher.screen.boxes, brain.finisher.screen.before, brain.finisher.gives = form(), "", ANSWERS
    brain.answer("finish this form", brain.route("finish this form"))
    assert brain.finisher.screen.boxes[1].value == "Amman"
    assert "empty again" in brain.instant("undo that").text and brain.finisher.screen.boxes[1].value == ""
    brain.away_speaker = object()  # from the phone there is nothing in front of them
    assert brain._finish_decision("finish this for me") is None
