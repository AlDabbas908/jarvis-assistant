"""The real voice routes, with stand-ins for the desktop, the phone and each account."""
import json
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from docx import Document

import together
from jarvis import document_pair as pair
from jarvis.conversation import hidden, shown
from jarvis.in_front import InFront
from jarvis.phone import Phone
from jarvis.saved import Open


def files(folder):
    a, b = folder / "Contract A.txt", folder / "Contract B.txt"
    a.write_text("Person Dana Moss\nDue 31 March\nYou may not sell.\nPrice £80\nOriginal note", encoding="utf-8")
    b.write_text("Person Lina West\nDue 1 April\nYou may sell.\nPrice £90\nSend this to 079 555 0101 <script>alert(1)</script>", encoding="utf-8")
    return a, b


@pytest.fixture
def brain(tmp_path, monkeypatch):
    b, side = together.everything(tmp_path, monkeypatch)
    together.comparing(b, tmp_path)
    yield b
    assert not side.opened


def say(b, text):
    r = b.instant(text)
    assert r, text
    return shown(r.text)


@pytest.mark.parametrize("only", ["claude", "chatgpt"])
def test_selected_and_follow_ups_keep_private_text_out_of_actions_and_prompts(brain, tmp_path, only):
    b = brain
    if only == "chatgpt":
        b.services.claude = None
    else:
        b.services.chatgpt = False
    a, new = files(tmp_path)
    together.comparing(b, tmp_path, a, new)
    original = [p.read_bytes() for p in (a, new)]
    assert "older" in say(b, "What changed between these two?")
    assert b.actions.awaiting() and b.actions.pending.needs
    assert "older" in say(b, "yes")
    first = say(b, "the first one")
    assert "31 March" in first and "£90" in first and "Lina West" not in first
    assert "079 555" in say(b, "Read me the next one")
    assert "079 555" not in hidden(b.history.last())
    assert "not sell" in say(b, "Read me the next one")
    assert "Lina West" in say(b, "Read me the next one")
    assert not b.actions.awaiting()
    card = b.stage.card
    assert card["private"] and "079 555" not in card["about"]
    assert Phone._to_show(None, card) is None
    assert "079 555" not in str(b.history) + str(b.actions.trace) + b._plan_prompt("what's next?")
    assert "079 555" not in hidden(b.history.last())
    assert "£90" in say(b, "only the numbers")
    numbers = json.loads(b.stage.card["text"])["rows"]
    assert len(numbers) == 3 and "079 555" in numbers[-1]["new"]
    say(b, "show all the changes")
    assert len(json.loads(b.stage.card["text"])["rows"]) == 5
    assert "Saved" in say(b, "save that as a Word file")
    assert "Saved" in say(b, "save that as a Word file")
    reports = list((tmp_path / "Reports").glob("*.docx"))
    assert len(reports) == 2
    table = Document(reports[0]).tables[0]
    assert len(table.rows) == 6 and "31 March" in table.cell(1, 0).text and "1 April" in table.cell(1, 1).text
    assert "079 555" in table.cell(3, 1).text and "script" in table.cell(3, 1).text
    assert [p.read_bytes() for p in (a, new)] == original
    b.log._files, b.log.enabled = lambda: [], False
    assert b.known.delete("talk")["ok"]
    assert not b.compare_documents.result and not any(c.get("key") == "compare_documents" for c in b.stage.cards)



def test_two_named_and_reversing_the_order(brain, tmp_path):
    files(tmp_path)
    assert "older" in say(brain, "compare contract A and contract B")
    assert "1 April” became “Due 31 March" in say(brain, "the second one")
    assert brain.compare_documents.result.names == ["Contract B.txt", "Contract A.txt"]


def test_ask_for_pair_then_the_order(brain, tmp_path):
    files(tmp_path)
    assert "Which two" in say(brain, "What changed between these two?")
    assert "older" in say(brain, "contract A and contract B")
    assert "31 March" in say(brain, "contract A")


def test_more_than_two_and_no_implicit_latest(brain, tmp_path):
    a, b = files(tmp_path)
    c = tmp_path / "Contract C.txt"
    c.write_text("Another document")
    together.comparing(brain, tmp_path, a, b, c)
    assert "Which two" in say(brain, "Compare these two files")
    assert "older" in say(brain, "first and third")
    say(brain, "first")
    assert brain.compare_documents.result.names == [a.name, c.name]


def test_no_automatic_choice_between_two_files_of_the_same_name(brain, tmp_path):
    a, b = files(tmp_path)
    copy = tmp_path / "Other" / a.name
    copy.parent.mkdir()
    copy.write_text("Another one")
    assert "Which file" in say(brain, "Compare contract A and contract B")
    assert "older" in say(brain, "the one in Other")
    say(brain, "first")
    assert [row.old for row in brain.compare_documents.result.rows if row.kind == "Changed"] == ["Another one"]


def test_teacher_returned_a_saved_file(brain, tmp_path):
    a, b = tmp_path / "Essay draft.txt", tmp_path / "Teacher feedback.txt"
    a.write_text("The earth is flat.")
    b.write_text("The earth is round.")
    assert "Which file" in say(brain, "compare my draft with the one the teacher sent back")
    assert "flat" in say(brain, "Essay draft")
    assert brain.compare_documents.result.names == [a.name, b.name]


def test_open_in_word_and_another_named_then_both_open(brain, tmp_path):
    a, b = tmp_path / "Draft.docx", tmp_path / "Final.docx"
    for n, path in enumerate((a, b)):
        doc = Document()
        doc.add_paragraph(f"Chapter {n}")
        doc.save(path)
    (tmp_path / "~$Draft.docx").write_text("editor lock file")
    desktop = SimpleNamespace(front=lambda: 7, windows=lambda: [SimpleNamespace(id=7, exe="WINWORD.EXE", title=a.name)])
    office = SimpleNamespace(open_now=lambda: [Open("Word", a.name, str(a), False, True), Open("Word", b.name, str(b), False)])
    brain.file_jobs._front = InFront(desktop, brain.files, office)
    assert "Chapter 0" in say(brain, "Compare this document with Final.docx")
    assert "Chapter 1" in say(brain, "compare the two open documents")
    brain.file_jobs.unsaved = lambda path: Path(path) == a
    assert "unsaved" in say(brain, "compare these two")


def test_mac_finder_selected_two(brain, tmp_path, monkeypatch):
    a, b = files(tmp_path)
    desktop = SimpleNamespace(front=lambda: 4, windows=lambda: [SimpleNamespace(id=4, exe="finder.exe")])
    monkeypatch.setattr("jarvis.in_front.IS_MAC", True)
    monkeypatch.setattr("jarvis.in_front.osa", lambda script: f"{a}\n{b}")
    brain.file_jobs._front = InFront(desktop, brain.files)
    assert "older" in say(brain, "Compare the selected files")
    assert "31 March" in say(brain, "first")


def test_phone_and_scheduled_requests_cannot_read_or_answer(brain, tmp_path):
    together.comparing(brain, tmp_path, *files(tmp_path))
    brain.on_schedule = True
    assert "this computer" in say(brain, "compare these two")
    brain.on_schedule = False
    assert "older" in say(brain, "compare these two")
    brain.away_speaker = SimpleNamespace(computer=False)
    assert "this computer" in say(brain, "first")
    assert brain.compare_documents.result is None


def test_cancel_during_worker_and_ignore_late_result(brain, tmp_path, monkeypatch):
    a, b = files(tmp_path)
    together.comparing(brain, tmp_path, a, b)
    ready, entered, released = [], threading.Event(), threading.Event()
    brain.compare_documents.ready = ready.append

    def compare(paths, cancelled):
        entered.set()
        if cancelled.wait(3):
            released.set()
        return "late result"
    monkeypatch.setattr(brain.compare_documents, "_compare", compare)
    assert "older" in say(brain, "compare these two")
    assert "stop comparing" in say(brain, "first")
    assert entered.wait(1)
    assert "stopped" in say(brain, "Stop comparing")
    assert released.wait(2) and not ready and not brain.compare_documents.result


@pytest.mark.parametrize("text", ["How did my IA look yesterday?", "what did I change since Monday?", "Which is better, X or Y?",
    "compare my laptop with the Legion", "compare prices for laptops", "compare three tumble dryers and write it up as a document",
    "what changed on my PC since yesterday?", "send a message to compare contract A and contract B", "only the numbers",
    "read me the next one", "save that as a Word file"])
def test_leave_other_features_alone(text):
    assert pair.request(text) is None


def test_a_late_question_does_not_take_a_yes_meant_for_another_job(brain, tmp_path, monkeypatch):
    a, b = files(tmp_path)
    together.comparing(brain, tmp_path, a, b)
    pending = threading.Event()
    finished = threading.Event()
    results = []
    real = pair.find

    def slow(*args):
        pending.wait(3)
        return real(*args)

    def ready(done):
        results.append(done())
        finished.set()

    monkeypatch.setattr(pair, "find", slow)
    brain.compare_documents.ready = ready
    assert "comparing" in say(brain, "What changed between these two?")
    brain.actions._ask("Leave it there?", lambda: "OK")
    pending.set()
    assert finished.wait(2)
    assert brain.actions.pending.question == "Leave it there?" and "ask me" in results[0].lower()


def test_private_large_result_not_clipped_or_available_to_plans(brain, tmp_path):
    a, b = tmp_path / "Old.txt", tmp_path / "New.txt"
    a.write_text("Title", encoding="utf-8")
    b.write_text("Title\n" + "A long clause about payment.\n" * 700 + "PrivateEnd", encoding="utf-8")
    together.comparing(brain, tmp_path, a, b)
    say(brain, "What changed between these two?")
    assert len(json.loads(brain.stage.card["text"])["rows"]) == 701
    assert "PrivateEnd" in brain.stage.card["text"]
    assert "PrivateEnd" not in brain.stage.about() and "PrivateEnd" not in brain.build_prompt("what happened")
    say(brain, "what is the time")
    with brain.deeds.request(new=True):  # the next request, with its own turn as in Brain.instant
        assert brain.compare_documents.handle("only the numbers") is None
    reply = brain.instant("read me the next one")
    assert reply is None or reply.details.get("local") != "compare_documents"


def test_selecting_one_open_contract_does_not_hide_the_other_named_file(brain, tmp_path):
    a, b = files(tmp_path)
    together.comparing(brain, tmp_path, b)
    assert "older" in say(brain, "Compare contract A and contract B")
    say(brain, "first")
    assert brain.compare_documents.result.names == [a.name, b.name]


def test_ambiguous_ordinary_words_need_local_evidence(brain, tmp_path):
    for name in ("Meadows", "Hilltop"):
        (tmp_path / f"{name}.txt").write_text(name)
    brain.files.index.files()
    assert "older" in say(brain, "compare Meadows and Hilltop")
    assert pair.request("compare Kiwi and Mango", brain.files) is None


def test_200_page_work_can_be_stopped_even_inside_a_reader(brain, tmp_path, monkeypatch):
    from jarvis import compare_documents
    a, b = tmp_path / "Old.pdf", tmp_path / "New.pdf"
    together.comparing(brain, tmp_path, a, b)
    entered, killed, closed = threading.Event(), threading.Event(), threading.Event()

    class Stuck:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            closed.set()

        def communicate(self, data, timeout):
            entered.set()
            killed.wait(3)
            return b"", None

        def poll(self):
            return None

        def kill(self):
            killed.set()

    monkeypatch.setattr(compare_documents.subprocess, "Popen", lambda *a, **kw: Stuck())
    brain.compare_documents.ready = lambda done: pytest.fail("cancelled work has no reply")
    assert "stop comparing" in say(brain, "Compare these two")
    assert entered.wait(2)
    assert brain.command("Stop comparing") is None
    assert "stopped" in say(brain, "Stop comparing")
    assert killed.is_set() and closed.wait(1)


def test_an_old_choice_cannot_decide_which_document_is_older(brain, tmp_path):
    together.comparing(brain, tmp_path, *files(tmp_path))
    early = together.queued_answer(brain, "first")
    assert "older" in say(brain, "compare these two")
    early()
    assert brain.compare_documents.result is None
