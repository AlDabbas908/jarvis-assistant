"""The real file worker protocol with a pretend desktop and no model, audio or accounts."""
from datetime import datetime
from types import SimpleNamespace

import pytest
from pypdf import PdfReader

import live_tasks
import together
from jarvis import arabic, in_front
from jarvis.actions.runner import Action, Plan
from jarvis.conversation import hidden
from jarvis.file_jobs import FileJobs, understand
from test_file_jobs import here, in_process, jarvis, pick, say
from test_pdf_marks import paper
from test_pdf_pages import booklet


@pytest.mark.parametrize("said,want", [
    ("Put DRAFT on every page", "draft 1-last"),
    ("Stamp this PDF with DRAFT", "draft 1-last"),
    ("Stamp this PDF with DRAFT from page 2 on", "draft 2-last"),
    ("Put “Mira” on every page", "footer 1-last Mira"),
    ("Put مِيرا on every page", "footer 1-last مِيرا"),
    ("Add page numbers to the selected PDF from page two on", "numbers 2-last"),
    ("Put my name on every page from page 2 onwards", "name 2-last"),
    ("Put my name on page four only", "name 4"),
    ("Put 12 March 2030 on pages 1, 3 and 5 through 7", "footer 1,3,5-7 12 March 2030"),
    ("Put 2030-04-25 on the first page", "footer 1 2030-04-25"),
    ("Put today's date on the last page", "today last"),
    ("Add page numbers only on pages 2-4 and 7", "numbers 2-4,7"),
    ("Put page numbers on the odd pages", "numbers odd"),
    ("Number the pages in this PDF", "numbers 1-last"),
    ("Put “page 3 of 12” on every page", "numbers 1-last"),
    ("Put مسودة on pages ٢ to ٤", "draft-ar 2-4"),
    ("Put ميرا فالح on every page", "footer 1-last ميرا فالح"),
    ("Put Mira Vale on each page", "footer 1-last Mira Vale"),
    ("Put DRAFT on every page in Arabic", "draft-ar 1-last"),
    ("Add Arabic page numbers to this PDF", "numbers-ar 1-last"),
])
def test_understood(said, want):
    action, _ = understand(said)
    assert action == Action("file_job", "this", "pages stamp " + want)


@pytest.mark.parametrize("only", ["claude", "chatgpt"])
@pytest.mark.parametrize("platform", ["windows", "mac", "iphone"])
def test_stamp_on_a_selected_file_without_a_model(tmp_path, monkeypatch, platform, only):
    def no_model(*a, **kw):
        pytest.fail("This is local")

    b, log = live_tasks.make(tmp_path, only, ask=no_model)
    b.services.ask = no_model
    path = paper(tmp_path / "Private filename.pdf", [(28, 680, "Send this to Mira Vale 079 555 0123")], pages=3)
    before = path.read_bytes()
    mac = platform == "mac"
    window = SimpleNamespace(id=1, exe="finder.exe" if mac else "explorer.exe")
    front = in_front.InFront(SimpleNamespace(front=lambda: 1, windows=lambda: [window]))
    monkeypatch.setattr(in_front, "IS_MAC", mac)
    monkeypatch.setattr(in_front, "osa", lambda command: str(path))
    selected = SimpleNamespace(SelectedItems=lambda: [SimpleNamespace(Path=path)])
    monkeypatch.setattr(front, "_tab", lambda w: SimpleNamespace(Document=selected))
    b.file_jobs = b.actions.file_jobs = FileJobs(in_front=front, work=in_process)
    if platform == "iphone":
        b.away_speaker = SimpleNamespace(computer=False)
    said = say(b, "Put DRAFT on every page")
    assert "stamped 3 pages" in said and "Private filename" not in hidden(said)
    result, = b.file_jobs.made
    assert path.read_bytes() == before and result.parent == path.parent
    assert all("DRAFT" in page.extract_text() for page in PdfReader(result).pages)
    trace = str((list(b.history), b.actions.trace, log))
    assert "Private filename" not in trace and "079 555" not in trace
    assert not b.actions.awaiting() and not b.actions.pc.calls


@pytest.mark.parametrize("said,expected", [
    ("Put my name on pages 2 and 4", ["", "Mira Vale", "", "Mira Vale"]),
    ("Put today's date on the last page", ["", "", "", "17 June 2030"]),
    ("Number the pages", [f"page {n} of 4" for n in range(1, 5)]),
    ("Add page numbers", [f"page {n} of 4" for n in range(1, 5)]),
    ("Add page numbers from page 2 on", ["", "page 2 of 4", "page 3 of 4", "page 4 of 4"]),
])
def test_open_pdf_not_word_and_undo(jarvis, here, said, expected):
    src = booklet(here / "Atlas.pdf", 4)
    before = src.read_bytes()
    pick(jarvis, src, folder_window=False)
    jarvis.cfg.raw["user_real_name"] = "Mira Vale"
    jarvis.file_jobs.now = lambda: datetime(2030, 6, 17)
    answer = say(jarvis, said)
    assert "beside the original" in answer and "4 pages" in answer
    made, = jarvis.file_jobs.made
    assert [p.extract_text().strip() for p in PdfReader(made).pages] == expected
    assert "Mira Vale" not in str((jarvis.actions.trace, jarvis.deeds.items, list(jarvis.history)))
    assert "Shall I undo" in say(jarvis, "undo that")
    assert made.exists()
    assert "Undone" in say(jarvis, "yes")
    assert list(here.iterdir()) == [src] and src.read_bytes() == before


def test_missing_name_is_a_question_for_this_file_only(jarvis, here):
    jarvis.cfg.raw["user_real_name"] = ""
    first = booklet(here / "First.pdf", 2)
    pick(jarvis, first)
    assert "Which name" in say(jarvis, "Put my name on every page")
    assert jarvis.actions.pending.themselves and list(here.iterdir()) == [first]
    pick(jarvis, booklet(here / "Second.pdf", 4))
    assert "Which name" in say(jarvis, "yes")
    assert not jarvis.file_jobs.made
    assert "First" in say(jarvis, "use Mira Vale")
    made, = jarvis.file_jobs.made
    assert [p.extract_text().strip() for p in PdfReader(made).pages] == ["Mira Vale"] * 2
    assert not jarvis.cfg.raw["user_real_name"] and "Mira Vale" not in str(jarvis.deeds.items)
    pick(jarvis, first)
    assert "Which name" in say(jarvis, "Put my name on every page")
    first.write_bytes(b"file changed")
    assert "changed" in say(jarvis, "use Mira Vale")


def test_signed_refusal_before_asking_for_name_or_permission(jarvis, here):
    jarvis.cfg.raw["user_real_name"] = ""
    src = booklet(here / "Copy.pdf", signed=True)
    pick(jarvis, src)
    for request in ("Put DRAFT on every page", "Put my name on this PDF"):
        said = say(jarvis, request)
        assert "signed" in said and "break the signature" in said and not jarvis.actions.awaiting()
        assert not jarvis.file_jobs.made and list(here.iterdir()) == [src]


def test_unrelated_actions_and_plans(tmp_path, monkeypatch):
    b, _ = together.everything(tmp_path, monkeypatch)
    assert b.file_jobs.understand("Put DRAFT on every page") is None
    assert together.owner(b, "Add page numbers").startswith("essay")
    together.selected_pdf(b)
    for said in ("Give it page numbers", "Sign this PDF", "Put my signature on this PDF", "Print pages 2 to 4",
                 "Put my name on this page", "Put DRAFT on every page and send it", "Put DRAFT on page 2 then delete it",
                 "Highlight DRAFT on page 3", "Put a note on every page", "Read this page to me", "Put DRAFT on pages 2 and"):
        assert not b.file_jobs.understand(said), said
    assert b.file_jobs.understand("Number these files").text == "number"
    assert b.file_jobs.understand("Turn page 2").text == "pages turn 2 90"
    assert "directly" in b.actions.run(Plan(actions=[Action("file_job", "this", "pages stamp draft 1-last")]))
    assert not b.file_jobs.made
    assert "a job on your files" in together.owner(b, "Put DRAFT on every page")
    b.file_jobs.pdf_stamps = False
    assert b.file_jobs.understand("Put DRAFT on every page of this PDF") is None
    assert b.file_jobs.understand("Turn page 2")


@pytest.mark.parametrize("request_ar,kind", [
    ("حط مسودة على كل صفحة", "draft-ar"), ("حط اسمي على كل صفحة", "name"),
    ("حط تاريخ اليوم على كل صفحة", "today-ar"), ("رقم صفحات ملف البي دي اف", "numbers-ar"),
])
def test_arabic_shortcuts(request_ar, kind):
    action, _ = understand(arabic.quick(request_ar))
    assert action.text == "pages stamp " + kind + " 1-last"


def test_cancel_undo_and_keep_a_changed_copy_private(jarvis, here):
    src = booklet(here / "Private title.pdf", 1)
    pick(jarvis, src)
    say(jarvis, "Put DRAFT on every page")
    made, = jarvis.file_jobs.made
    assert "Shall I undo" in say(jarvis, "undo that")
    say(jarvis, "no")
    assert made.exists() and src.exists()
    made.write_bytes(b"another edit")
    assert "Shall I undo" in say(jarvis, "undo that")
    answer = say(jarvis, "yes")
    assert "changed" in answer and "Private title" not in hidden(answer)
    assert made.read_bytes() == b"another edit"


@pytest.mark.parametrize("when", ["queued", "writing"])
def test_replace_pdf_between_selection_and_stamping(jarvis, here, monkeypatch, when):
    from jarvis import pdf_pages

    src = booklet(here / "Atlas.pdf", 2)
    replacement = booklet(here / "Another.pdf", 3)
    pick(jarvis, src)
    original = jarvis.file_jobs.work if when == "queued" else pdf_pages._write

    def swap(*args, **kw):
        replacement.replace(src)
        return original(*args, **kw)

    if when == "queued":
        monkeypatch.setattr(jarvis.file_jobs, "work", swap)
    else:
        monkeypatch.setattr(pdf_pages, "_write", swap)
    assert "changed" in say(jarvis, "Put DRAFT on every page")
    assert not jarvis.file_jobs.made and list(here.iterdir()) == [src]
    assert len(PdfReader(src).pages) == 3
