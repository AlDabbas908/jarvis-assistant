"""Through the ordinary file and confirmation routes, with no real desktop, account or keyboard."""
import json
from types import SimpleNamespace

import pytest

import live_tasks
import together
from test_file_jobs import Front, here, in_process, jarvis, pick, say
from test_pdf_pages import booklet, no_dialog, order
from jarvis import pdf_pages
from jarvis.actions.runner import Action, Plan
from jarvis.conversation import hidden, shown
from jarvis.file_jobs import FileJobs, understand


@pytest.mark.parametrize("said,want", [
    ("take page 3 out of this PDF", "take 3"), ("split this every 10 pages", "split 10"), ("just pages 4 to 7", "keep 4 7"),
    ("turn page 2", "turn 2 90"), ("put page 5 first", "first 5"), ("put a password on it", "lock"), ("take the password off", "unlock"),
    ("the last page", "keep last"), ("odd pages", "odd"), ("give me page three", "keep 3"), ("leave out page 3", "omit 3"),
    ("remove pages four through seven", "omit 4 7"), ("turn the last page left", "turn last -90"), ("keep pages 4-7", "keep 4 7"),
    ("split this PDF every ten pages", "split 10"), ("put the last page first", "first last"), ("password protect this PDF", "lock"),
    ("take the password off this pdf", "unlock"), ("rotate page ninety nine", "turn 99 90"),
])
def test_words(said, want):
    action, _ = understand(said)
    assert action.tool == "file_job" and action.text == f"pages {want}"


@pytest.mark.parametrize("said,want", [
    ("split this every 10 pages", [10, 10, 3]), ("just pages 4 to 7", [4]), ("turn page 2", [23]),
    ("put page 5 first", [23]), ("the last page", [1]), ("odd pages", [12]), ("give me page 3", [1]), ("leave out page 3", [22]),
])
def test_by_voice(jarvis, here, said, want):
    src = booklet(here / "Topic.pdf", 23)
    pick(jarvis, src, folder_window=False)
    answer = say(jarvis, said)
    assert [len(order(path)) for path in jarvis.file_jobs.made] == want, answer
    assert "printed" in answer and "kilobyte" in answer and "Topic" in shown(answer)
    assert "Topic" not in hidden(answer) and "Topic" not in str(list(jarvis.history))


@pytest.mark.parametrize("reply,expected", [("give me page 3", [3]), ("keep", [3]), ("leave it out", [1, 2, 4]), ("remove it", [1, 2, 4])])
def test_which_meaning(jarvis, here, reply, expected):
    src = booklet(here / "First.pdf", 4)
    pick(jarvis, src)
    question = say(jarvis, "take page 3 out of this PDF")
    assert "just page 3" in question and "left out" in question and jarvis.actions.awaiting()
    assert not jarvis.file_jobs.made
    pick(jarvis, booklet(here / "Second.pdf"))
    answer = say(jarvis, reply)
    assert "First" in answer and ("left out" if len(expected) > 1 else "kept just") in answer
    assert order(jarvis.file_jobs.made[0]) == expected


def test_signed(jarvis, here):
    src = booklet(here / "Signed.pdf", signed=True)
    pick(jarvis, src)
    question = say(jarvis, "turn page 2")
    assert "lose the signature" in question and jarvis.actions.awaiting()
    assert list(here.iterdir()) == [src]
    assert "cancel" in say(jarvis, "no")
    assert not jarvis.file_jobs.made
    say(jarvis, "turn page 2")
    assert "signature" in say(jarvis, "yes")
    assert len(jarvis.file_jobs.made) == 1


def test_private_box_after_confirmation(jarvis, here, monkeypatch):
    src = booklet(here / "Recipe.pdf")
    pick(jarvis, src)
    prompts, requests = [], []
    secret = "Lemon test 412"
    monkeypatch.setattr(pdf_pages, "_box", lambda prompt: prompts.append(prompt) or secret)
    jarvis.file_jobs.work = lambda job, wait: requests.append(job) or in_process(job, wait)
    question = say(jarvis, "put a password on it")
    assert "recover" in question and "type" in question and not prompts and jarvis.actions.awaiting()
    assert "AES-256" in say(jarvis, "yes")
    assert len(prompts) == 2 and len(requests) == 1
    assert "without a password" in say(jarvis, "take the password off")
    assert "took the password off" in say(jarvis, "yes")
    assert len(prompts) == 3
    assert secret not in str((requests, list(jarvis.history), jarvis.actions.trace, jarvis.deeds.items))
    assert order(jarvis.file_jobs.made[0]) == list(range(1, 11))


def test_yes_alone_does_not_choose_or_run_the_wrong_job(jarvis, here):
    src = booklet(here / "First.pdf")
    pick(jarvis, src)
    say(jarvis, "take page 3 out")
    assert "leave out" in say(jarvis, "yes")
    assert list(here.iterdir()) == [src]
    src.write_bytes(b"changed")
    assert "changed" in say(jarvis, "keep")
    assert list(here.iterdir()) == [src]


def test_not_a_follow_up_step_in_a_plan(jarvis, here):
    pick(jarvis, booklet(here / "Notes.pdf"))
    assert "directly" in jarvis.actions.run(Plan(actions=[Action("file_job", "it", "pages unlock")]))
    assert not jarvis.actions.awaiting() and not jarvis.file_jobs.made


def test_other_phrases_keep_their_meaning(tmp_path, monkeypatch):
    brain, _ = together.everything(tmp_path, monkeypatch)
    for text in ("turn page 2", "the last page", "odd pages", "put a password on it", "lock it", "unlock it"):
        assert not brain.file_jobs.understand(text)
    together.selected_pdf(brain)
    for text in ("read this page to me", "turn the page", "turn to page 2", "highlight page 2", "what's on page 2",
                 "take a screenshot", "delete the PDF", "open the last page", "send page 3 to Mira", "put the PDF first"):
        assert not brain.file_jobs.understand(text)
    for text, how in (("Join these PDFs", "join"), ("Make this PDF smaller", "shrink"), ("Turn these pictures into one PDF", "join")):
        assert brain.file_jobs.understand(text).text == how
    assert "a job on your files" in together.owner(brain, "split this every 10 pages")
    assert "I split it" in say(brain, "split this every 10 pages")
    assert "kept just" in say(brain, "just pages 4 to 7")
    assert "left out" in say(brain, "take page 3 out of this PDF")
    assert "kept just" in together.owner(brain, "keep")


@pytest.mark.parametrize("only", ["chatgpt", "claude"])
def test_models_not_used(tmp_path, only):
    brain, _ = live_tasks.make(tmp_path, only, ask=lambda *a, **k: pytest.fail("no model"))
    src = booklet(tmp_path / "Test.pdf")
    brain.file_jobs = brain.actions.file_jobs = FileJobs(in_front=Front(src), work=in_process)
    assert "kept just" in say(brain, "just pages 4 to 7")
    assert order(brain.file_jobs.made[0]) == [4, 5, 6, 7]


def test_iphone_can_never_answer_with_a_password(jarvis, here):
    pick(jarvis, booklet(here / "Test.pdf"))
    jarvis.away_speaker = SimpleNamespace(computer=False)
    assert "unlocked computer" in say(jarvis, "put a password on it")
    assert not jarvis.actions.awaiting()
    jarvis.away_speaker = None
    say(jarvis, "put a password on it")
    jarvis.away_speaker = SimpleNamespace(computer=False)
    assert "type the password privately" in say(jarvis, "yes")
    assert not jarvis.file_jobs.made


@pytest.mark.parametrize("source", ["typed", "voice"])
def test_no_password_in_conversation_log_requests_or_speech(tmp_path, source):
    from jarvis.main import respond

    brain, log = live_tasks.make(tmp_path, "chatgpt", ask=lambda *a, **k: pytest.fail("no model"))
    src = booklet(tmp_path / "Test.pdf")
    brain.file_jobs = brain.actions.file_jobs = FileJobs(in_front=Front(src), work=in_process)
    voice, secret = live_tasks.Speaker(), "violetSpring909"
    for text in (f"put the password {secret} on this PDF", f"unlock this PDF with {secret}", f"put a password on it, use {secret}"):
        entry = respond(brain, voice, text, source=source, misheard=text)
        assert "private box" in entry["reply"] and secret not in json.dumps(entry)
    respond(brain, voice, "put a password on it", source=source)
    assert brain.actions.awaiting()
    entry = respond(brain, voice, secret, source=source)
    assert secret not in str((entry, log, voice.said, list(brain.history), brain.actions.trace))
    assert not brain.file_jobs.made


def test_open_and_undo_only_the_copies(jarvis, here):
    src = booklet(here / "Secret filename.pdf", 11)
    before = src.read_bytes()
    pick(jarvis, src)
    say(jarvis, "split this every 5 pages")
    assert len(jarvis.file_jobs.made) == 3
    say(jarvis, "open it")
    assert jarvis.opened == [str(here)]
    assert "Shall I undo" in say(jarvis, "undo that")
    assert len(list(here.iterdir())) == 4
    assert "Undone" in say(jarvis, "yes")
    assert list(here.iterdir()) == [src] and src.read_bytes() == before
    say(jarvis, "take page 4 out")
    say(jarvis, "keep")
    path, = jarvis.file_jobs.made
    assert "Secret filename" not in hidden(say(jarvis, "open it"))
    assert jarvis.opened[-1] == str(path)
    assert "Secret filename" not in str(list(jarvis.history))


def test_off_and_multiple_files(jarvis, here):
    pick(jarvis, booklet(here / "A.pdf"), booklet(here / "B.pdf"))
    assert "just one" in say(jarvis, "split this PDF every 5 pages")
    assert len(list(here.iterdir())) == 2
    jarvis.file_jobs.pdf_pages = False
    assert jarvis.file_jobs.understand("split this PDF every 5 pages") is None


def test_page_labels_are_not_positions(jarvis, here):
    from pypdf import PdfReader, PdfWriter
    from pypdf.constants import PageLabelStyle

    src = here / "Preface.pdf"
    writer = PdfWriter()
    for n in range(1, 6):
        writer.add_blank_page(300 + n, 420)
    writer.set_page_label(0, 4, style=PageLabelStyle.LOWERCASE_ROMAN, start=1)
    writer.write(src)
    assert PdfReader(src).page_labels[2] == "iii"
    pick(jarvis, src)
    answer = say(jarvis, "leave page 3 out of this PDF")
    assert "from the front" in answer and "printed" in answer and order(jarvis.file_jobs.made[0]) == [1, 2, 4, 5]


def test_no_leak_from_worker_diagnostics(monkeypatch, capsys):
    from jarvis import file_jobs

    monkeypatch.setattr(file_jobs.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=b"", stderr=b"private details"))
    assert file_jobs.run_work({"job": "pages"}, 1).get("error")
    assert "private details" not in str(capsys.readouterr())


def test_a_linked_computer_cannot_open_the_private_password_box(jarvis, here, monkeypatch):
    pick(jarvis, booklet(here / "Test.pdf"))
    prompts = []
    monkeypatch.setattr(pdf_pages, "_box", lambda prompt: prompts.append(prompt) or "Example")
    assert "privat" in say(jarvis, "put a password on it")
    jarvis.actions.last_moment.source = "computer"
    say(jarvis, "yes")
    assert not prompts and not jarvis.file_jobs.made
    assert "unlocked computer" in say(jarvis, "put a password on it")
    assert not jarvis.actions.awaiting()


def test_no_queued_yes_to_losing_a_signature(jarvis, here):
    src = booklet(here / "Signed.pdf", signed=True)
    pick(jarvis, src)
    yes = together.queued_answer(jarvis)
    assert "lose the signature" in say(jarvis, "turn page 2")
    yes()
    assert list(here.iterdir()) == [src]


def test_no_queued_yes_to_the_private_password_box(jarvis, here, monkeypatch):
    pick(jarvis, booklet(here / "Notes.pdf"))
    prompts = []
    monkeypatch.setattr(pdf_pages, "_box", lambda prompt: prompts.append(prompt) or "")
    yes = together.queued_answer(jarvis)
    assert "private box" in say(jarvis, "put a password on it")
    yes()
    assert not prompts


def test_no_queued_choice_to_keep_or_omit_a_page(jarvis, here):
    src = booklet(here / "Notes.pdf")
    pick(jarvis, src)
    keep = together.queued_answer(jarvis, "keep")
    assert "leave out" in say(jarvis, "take page 3 out")
    keep()
    assert list(here.iterdir()) == [src]
