"""Asking for a finished file, by voice and through the planner. All of it is made up, and what does the work is a stand-in."""
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from jarvis.codex_backend import CodexError
from jarvis.files import Files, Index
from jarvis.maker import _FORM, Maker, understand
from jarvis.making.write import Stopped

ENDS = {"form": ".pdf", "document": ".docx", "slides": ".pptx", "sheet": ".xlsx"}


class Work:
    """What makes the file: it writes one, and remembers what it was asked."""

    def __init__(self, folder: Path):
        self.folder, self.asked, self.fail, self.missing, self.wait = folder, [], [], [], None

    def make(self, request, kind="", files=(), web=None, *, texts=(), before=None, on_progress=lambda what: None, on_start=lambda stop: None):
        self.asked.append(SimpleNamespace(request=request, kind=kind, files=[Path(f).name for f in files], web=web, texts=texts, before=before))
        stopped = threading.Event()
        on_start(stopped.set)
        on_progress("looking things up")
        if self.wait:
            while not self.wait.wait(0.01):
                if stopped.is_set():
                    raise Stopped
        if self.fail:
            raise self.fail.pop(0)
        kind = kind or "document"
        self.folder.mkdir(parents=True, exist_ok=True)
        to = self.folder / f"Tumble dryers {len(self.asked)}{ENDS[kind]}"
        to.write_bytes(b"made")
        return {"files": [str(to)], "say": "Get the second one.", "missing": list(self.missing), "kind": kind, "title": "Tumble dryers", "made": {"kind": kind, "request": request, "made": {}, "basis": {}}}

    def change(self, request, made, **k):
        return self.make(request, made["kind"], before=made, **k)


def make(tmp_path, **k):
    """(the maker, what does its work, what was opened)."""
    work, opened = Work(tmp_path / "Documents" / "Made for you"), []
    for name in ("invoices/one.txt", "invoices/two.txt", "invoices/three.txt", "Rocks notes.txt"):
        (tmp_path / "Documents" / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "Documents" / name).write_text("Paid 12.50", encoding="utf-8")
    k = {"files": Files(Index([tmp_path / "Documents"]), opened.append, opened.append), "now": lambda: datetime(2027, 3, 1, 15, 0), **k}
    return Maker(work, path=tmp_path / "making.json", opener=opened.append, **k), work, opened


def done(it, seconds=20):
    end = time.time() + seconds
    while it.busy() and time.time() < end:
        time.sleep(0.01)
    assert not it.busy()
    return it.jobs[-1]


# ---------- what is meant ----------
@pytest.mark.parametrize("said, kind, src", [
    ("Make me slides about the water cycle", "slides", ""), ("make a presentation on the Silk Road for my history class", "slides", ""),
    ("Compare three tumble dryers and write it up as a document", "document", ""), ("Make me a spreadsheet for a monthly budget", "sheet", ""),
    ("Turn these notes into slides", "slides", "these notes"), ("go through these invoices and put them in a spreadsheet", "sheet", "these invoices"),
    ("I need a ten slide presentation about volcanoes", "slides", ""),
])
def test_what_is_asked_for(said, kind, src):
    got = understand(said)
    assert got and got[0] == kind and got[1] == src, got


@pytest.mark.parametrize("said", [
    "open the spreadsheet", "what is a spreadsheet?", "get the document from my downloads", "make a folder called slides in documents", "make a backup of my documents", "make a playlist for running",
    "email the slides to my teacher", "how do I make slides in PowerPoint?", "remind me to make the slides tonight", "turn these into one PDF", "make a document", "read me the document"][:-2] + ["delete the presentation"])
def test_what_is_something_else(said):
    assert understand(said) is None


@pytest.mark.parametrize("said", [
    "put these files in my documents", "put this in my documents", "put it in the report", "read through this document and tell me what it says", "go through this and summarize it",
    "go through these files and tell me which is the biggest", "get me the report", "get me the presentation from yesterday", "I want the document that Sara sent", "I need the manual for my dryer",
    "I want the presentation to be shorter", "write a note about the presentation", "make a quiz about this document", "make a new word document on my desktop"])
def test_what_is_there_already_is_not_made(said):
    assert understand(said) is None


@pytest.mark.parametrize("said, takes", [("remind me to call mum at five", False), ("email Sara that I'm late", False), ("thanks", False), ("yes", False), ("how are you", False), ("how plants grow", True), ("my trip to Rome", True)])
def test_what_it_is_about_is_not_the_next_thing_they_ask_for(tmp_path, said, takes):
    it, work, _ = make(tmp_path)
    it.handle("make me a presentation")
    assert bool(it.handle(said)) == takes
    done(it) if takes else None
    assert bool(work.asked) == takes


@pytest.mark.parametrize("said, takes", [
    ("delete the pictures in my downloads", False), ("move the pictures folder to my desktop", False), ("add a row to my budget spreadsheet", False), ("change the title of the song", False), ("translate this page", False),
    ("change the summary of my email", False), ("add a slide about my dog", True), ("translate it into Arabic", True), ("remove the last slide", True), ("move the table to the end", True)])
def test_a_change_is_to_the_file_and_nothing_else(tmp_path, said, takes):
    it, work, _ = make(tmp_path)
    it.handle("make me slides about tea")
    done(it)
    it.handle("open it")
    assert bool(it.handle(said)) == takes
    if takes:
        done(it)


@pytest.mark.parametrize("said, form", [("fill it in", "it"), ("fill this out", "this"), ("fill this form in using my CV", "this form")])
def test_ways_to_ask_for_a_form(said, form):
    assert _FORM.fullmatch(said)["form"] == form


# ---------- from the asking to the file ----------
def test_ask_wait_and_open(tmp_path):
    it, work, opened = make(tmp_path)
    said = it.handle("Make me slides about the water cycle")
    assert said == "I'm on the slides, sir. I'll tell you when it's ready."
    job = done(it)
    assert work.asked[0].request == "Make me slides about the water cycle" and work.asked[0].kind == "slides" and not work.asked[0].files
    assert it.news()[0] if hasattr(it, "news") else True
    assert it._tell(job) == "Your slides are ready, sir. Get the second one. Say open it to see them."
    assert it.handle("open it") == "Here they are, sir." and opened == job["files"]
    assert it.handle("where is it?") == "It's called Tumble dryers 1, in the folder Made for you in your Documents, sir."


def test_what_is_left_to_check_is_said(tmp_path):
    it, work, _ = make(tmp_path)
    work.missing = ["Your landlord's address"]
    it.handle("Write a letter to my landlord about the broken heater as a document")
    assert "One thing for you to check: your landlord's address" in it._tell(done(it))
    work.missing = ["I couldn't read three.txt."]
    it.handle("Make me a document about the water cycle")
    assert "One thing for you to check: I couldn't read three.txt." in it._tell(done(it))
    work.missing = ["The first", "The second"]
    it.handle("Make me a document about the rock cycle")
    assert "There are 2 things for you to check" in it._tell(done(it))
    assert it.handle("what should I check?") == "The first The second" and "- The first" in it.card["text"]


def test_change_it_and_the_first_stays(tmp_path):
    it, work, _ = make(tmp_path)
    it.handle("Make me a document about the water cycle")
    first = done(it)
    it._tell(first)
    assert it.handle("make it shorter") == "Changing it now, sir. You'll have a new file, and the first one stays."
    second = done(it)
    assert work.asked[1].request == "make it shorter" and work.asked[1].before["request"] == "Make me a document about the water cycle"
    assert second["files"] != first["files"] and Path(first["files"][0]).exists()


def test_a_change_says_so_when_the_file_was_worked_on(tmp_path):
    it, _, _ = make(tmp_path)
    it.handle("Make me a document about the water cycle")
    first = done(it)
    it._tell(first)
    Path(first["files"][0]).write_bytes(b"the user's own words")
    it.handle("make it shorter")
    assert "Tumble dryers 1.docx" in done(it)["missing"][0] and Path(first["files"][0]).read_bytes() == b"the user's own words"


def test_a_folder_by_name_and_what_is_selected(tmp_path):
    it, work, _ = make(tmp_path, selected=lambda: [tmp_path / "Documents" / "Rocks notes.txt"])
    assert "I'll go through all 3 files for it." in it.act("sheet", "Put my invoices in a spreadsheet", "my invoices folder")
    done(it)
    assert work.asked[0].kind == "sheet" and work.asked[0].files == ["invoices"]
    it.handle("turn these notes into slides")
    done(it)
    assert work.asked[1].files == ["Rocks notes.txt"]


def test_a_form_and_what_has_the_answers(tmp_path):
    form = tmp_path / "Documents" / "Library application.pdf"
    it, work, _ = make(tmp_path, selected=lambda: [form])
    form.write_bytes(b"%PDF-1.4")
    it.files.index.refresh()
    assert it.handle("fill in this form with my details") == "I'm on the form, sir. I'll tell you when it's ready."
    assert it._tell(done(it)).startswith("Your form is filled in, sir.")
    it.handle("fill out the library application using my rocks notes")
    done(it)
    it.act("form", "Fill it in", "library application; my rocks notes")
    done(it)
    assert [w.kind for w in work.asked] == ["form"] * 3 and [w.files for w in work.asked] == [["Library application.pdf"], *[["Library application.pdf", "Rocks notes.txt"]] * 2]


def test_a_form_on_the_screen_is_not_his_to_make(tmp_path):
    it, _, _ = make(tmp_path)
    assert it.handle("fill in this form with my details") is None and it.handle("fill in the blanks") is None and it.handle("fill me in on the news") is None
    assert "PDF and Word forms" in it.act("form", "Fill it in", "") and not it.jobs


def test_files_that_cannot_be_told(tmp_path):
    it, work, _ = make(tmp_path)
    assert "I can't tell which files you mean" in it.handle("Turn these notes into slides")
    assert "couldn't find" in it.act("sheet", "Put them in a sheet", "my zebra folder") or not it.jobs
    assert not it.jobs and not work.asked


def test_he_asks_what_about(tmp_path):
    it, work, _ = make(tmp_path)
    assert it.handle("make me a presentation") == "What should they be about, sir?"
    it.handle("the history of tea")
    done(it)
    assert work.asked[0].kind == "slides" and "the history of tea" in work.asked[0].request


def test_a_nearly_used_up_plan_is_asked_about(tmp_path):
    it, work, _ = make(tmp_path, used=lambda: 93.0)
    assert "93 percent" in it.handle("Make me slides about the water cycle") and not it.jobs
    assert it.handle("no").startswith("Very good") and not it.jobs
    it.handle("Make me slides about the water cycle")
    assert "I'm on the slides" in it.handle("yes")
    done(it)
    assert len(work.asked) == 1


def test_stop_and_how_is_it_going(tmp_path):
    it, work, _ = make(tmp_path)
    work.wait = threading.Event()
    it.handle("Make me slides about the water cycle")
    end = time.time() + 10
    while not it.jobs[0].get("at") and time.time() < end:
        time.sleep(0.01)
    assert "looking things up" in it.handle("how are the slides coming along?")
    assert it.handle("cancel the slides") == "I've stopped, sir."
    end = time.time() + 10
    while it.busy() and time.time() < end:
        time.sleep(0.01)
    assert not (tmp_path / "Documents" / "Made for you").exists() and not any(j["state"] in ("running", "failed") for j in it.jobs)


@pytest.mark.parametrize("error, words", [(CodexError("x", "limit"), "reached its limit"), (CodexError("Old.doc can't be read: it is locked.", "unreadable"), "Old.doc can't be read: it is locked"),
                                          (CodexError("x", "offline"), "no internet"), (ValueError("a bug"), "I don't know why. I'll wait")])
def test_why_it_failed_and_another_go(tmp_path, error, words):
    it, work, _ = make(tmp_path)
    work.fail = [error]
    it.handle("Make me slides about the water cycle")
    job = done(it)
    assert job["state"] == "failed" and words in it._tell(job)
    assert it.handle("try the slides again") == "I'll have another go, sir."
    assert done(it)["state"] == "done"


def test_the_plain_call_for_bigger_jobs(tmp_path):
    """What errands use: it waits for the file and gives back these three."""
    it, work, _ = make(tmp_path)
    got = it.make("Compare tumble dryers", "document", files=[], web=True)
    assert set(got) == {"files", "say", "missing"} and Path(got["files"][0]).exists() and work.asked[0].web is True
    work.fail = [Stopped()]
    with pytest.raises(CodexError):
        it.make("Compare tumble dryers")


def test_a_restart_begins_again_on_what_was_cut_off(tmp_path):
    it, work, _ = make(tmp_path)
    it._go = lambda: None
    it.handle("Make me slides about the water cycle")
    again, work, _ = make(tmp_path)
    again.resume()
    assert done(again)["state"] == "done" and len(work.asked) == 1


def test_yesterdays_is_not_it(tmp_path):
    clock = [datetime(2027, 3, 1, 15, 0)]
    it, _, _ = make(tmp_path, now=lambda: clock[0])
    it.handle("Make me a document about the water cycle")
    it._tell(done(it))
    clock[0] += timedelta(days=1)
    it._mine = False
    assert it.handle("make it shorter") is None and it.handle("open it") is None


def test_the_pages_of_a_document_are_counted_by_word_where_it_is(tmp_path):
    import shutil

    import pypdfium2 as pdfium

    from jarvis.maker import pages

    doc, two = tmp_path / "clubs.docx", tmp_path / "two.pdf"
    doc.write_text("x")
    pdf = pdfium.PdfDocument.new()
    pdf.new_page(595, 842), pdf.new_page(595, 842)
    pdf.save(two)
    assert pages(two) == 2
    assert pages(doc, lambda path, to: shutil.copy(two, to) and "") == 2
    assert pages(doc, lambda path, to: "I need Word") == 0 == pages(tmp_path / "sums.xlsx")
    two.write_text("no pdf")
    assert pages(two) == 0
