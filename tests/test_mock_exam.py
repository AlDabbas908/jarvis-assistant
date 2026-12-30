"""Practice papers, with made-up notes, a stand-in for the model and a test phone."""
import json
from datetime import timedelta

import pytest
from docx import Document
from test_claude import CHATGPT, CLAUDE, alone
from test_past_papers import card, him, jarvis, picture, read, words  # noqa: F401

from jarvis.mock_exam import HOW, OWN, MockExam, _typed, request
from jarvis.revision_notes import RevisionNotes

START = "Give me a mock exam on forces, 45 minutes"
NOTES = "A resultant force equals mass times acceleration. Equal and opposite forces on one object balance."
PAPER = [{"topic": "Newton's second law", "question": "What force accelerates 3 kg at 4 m/s²?", "points": ["Multiply mass by acceleration", "12 N"]},
         {"topic": "balanced forces", "question": "What is the resultant of two opposite forces of 4 N?", "points": ["Zero resultant force"]}]
SET = json.dumps(dict(questions=PAPER))


def row(n, *quotes):
    return dict(question=str(n), points=[dict(point=i, earned=bool(s), written=s, why="" if s else "Check the unit.") for i, s in enumerate(quotes, 1)])


def graded(*rows):
    return json.dumps(dict(questions=rows))


@pytest.fixture
def exam(him, tmp_path):  # noqa: F811
    notes = tmp_path / "notes"
    notes.mkdir()
    (notes / "forces.md").write_text(NOTES, encoding="utf-8")
    him.brain.quiz.notes = RevisionNotes([notes])
    him.model.replies = [SET]
    assert him.brain.mock_exam.folder.is_relative_to(tmp_path)
    return him


def doc(path):
    return "\n".join(p.text for p in Document(path).paragraphs)


def test_real_word_files_and_uninterrupted_timer(exam):
    got = exam.send(START)
    b = exam.brain
    assert OWN in words(got)[-1] and "45 minutes" in words(got)[-1]
    assert NOTES in exam.model.asked[0][1]
    assert "12 N" not in card(got)["text"] and "2 marks" in card(got)["text"]
    folder = b.mock_exam.folder
    paper = doc(folder / "Mock exam on forces.docx")
    scheme = doc(folder / "Mock exam on forces - mark scheme.docx")
    assert "45 minutes" in paper and "3 marks" in paper and OWN in paper and "12 N" not in paper
    assert "Question 1" in paper and "2 marks" in paper and "Question 2" in scheme and "12 N" in scheme
    assert b.focus.current["stages"] == [["work", 2700]]
    reminder = next(r for r in b.focus.reminders.items if r.due == b.focus.current["ends"])
    assert "time" in b.focus._due(reminder) and not b.focus.current


def test_typed_after_restart_and_feedback(exam):
    b = exam.brain
    exam.send(START)
    b.mock_exam = MockExam(b.quiz, b.focus, b.photos, b.mock_exam.path.parent)
    exam.model.replies = [graded(row(1, "3 x 4", ""), row(2, "zero"))]
    got = exam.send("Mock answers: 1) 3 x 4 = 12\n2) zero")
    assert "2 out of 3" in words(got)[-1] and "Revise Newton's second law" in words(got)[-1]
    assert "Check the unit" in card(got)["text"] and "12 N" in card(got)["text"]
    assert not b.focus.current and "3 x 4" not in b.mock_exam.path.read_text(encoding="utf-8")
    assert "12 N" in exam.model.asked[-1][1] and "3 x 4" in exam.model.asked[-1][1]
    assert not b.past_papers.kept


def test_photos_use_own_scheme_and_skip_unclear_answers(exam):
    exam.send(START)
    exam.model.replies = [read(("1", 1, "12[?]", "smudged"), ("2", 2, "zero", "")), graded(row(2, "zero"))]
    got = exam.send("Could you mark my mock exam please?", picture(), picture())
    assert len(exam.model.images[1]) == 2 and not exam.brain.photos.new
    assert "1 out of 1" in words(got)[-1] and "left out 1" in words(got)[-1]
    assert "Zero resultant force" in exam.model.asked[-1][1] and "12[?]" not in exam.model.asked[-1][1]
    assert "unreadable" in card(got)["text"] and not exam.brain.past_papers.kept


def test_no_guessing_at_a_mark_or_stopping_another_session(exam):
    exam.send(START)
    b = exam.brain
    b.focus.act("stop")
    b.focus.act("start", "chemistry", 20)
    exam.model.replies = [graded(row(1, "invented", "12 N"), row(2, "zero", "bonus"))]
    got = exam.send("Mark my mock exam: 1. 12 N 2. zero")
    assert "couldn't verify" in words(got)[-1]
    assert b.focus.current["subject"].lower() == "chemistry"


def test_no_notes_or_unrelated_photos(exam):
    assert "couldn't find" in words(exam.send("Give me a mock paper on algebra"))[-1]
    assert not exam.model.asked
    exam.send(START)
    assert HOW in words(exam.send("Mark my mock exam"))[-1]
    b = exam.brain
    other = b.local_route("Mark my past paper")
    assert b.focus.current and (not other or other.route != "mock_exam")
    assert not b.mock_exam.wants("quiz me on my physics mock")


@pytest.mark.parametrize("bad", ["invalid", '{"questions":[]}', json.dumps(dict(questions=[dict(PAPER[0], points=[])])), json.dumps(dict(questions=PAPER * 2))])
def test_incomplete_scheme_never_starts_timer(exam, bad):
    exam.model.replies = [bad]
    assert "complete mark scheme" in words(exam.send(START))[-1]
    assert not exam.brain.focus.current and not exam.brain.mock_exam.path.exists()


def test_not_replacing_a_session_or_an_earlier_paper(exam):
    exam.send(START)
    assert "already" in words(exam.send(START))[-1]
    exam.brain.focus.act("stop")
    exam.model.replies = [SET, json.dumps(dict(questions=[dict(PAPER[1], question="Do these forces balance?")]))]
    assert "fresh" in words(exam.send(START))[-1]
    exam.send(START)
    assert len(list(exam.brain.mock_exam.folder.glob("*.docx"))) == 4


@pytest.mark.parametrize("service", [CHATGPT, CLAUDE])
def test_either_account_alone(exam, service):
    b = exam.brain
    _, model, b.services = alone(service)
    model.without_tools = model
    model.answer = SET
    assert OWN in b.answer(START).text
    model.answer = graded(row(2, "zero"))
    assert "1 out of 1" in b.answer("Mock answers: 2) zero").text
    assert all(c["sandbox"] == "read-only" and c["output_schema"] for c in model.calls)
    assert all(c["model"].startswith("gpt-" if service == CHATGPT else "claude-") for c in model.calls)


def test_failed_save_keeps_timer_off(exam):
    folder = exam.brain.mock_exam.folder
    folder.write_text("Already a file", encoding="utf-8")
    assert "couldn't save" in words(exam.send(START))[-1]
    assert not exam.brain.focus.current and folder.read_text(encoding="utf-8") == "Already a file"


def test_numbers_at_the_end_of_a_sentence_belong_to_the_answer():
    assert _typed("1. F = 12. 2. 4.2 N. 3. The resultant is 0.") == {"1": "F = 12.", "2": "4.2 N.", "3": "The resultant is 0."}
    assert _typed("1) 12. 2) zero.") == {"1": "12.", "2": "zero."}
    assert _typed("1. 12. 2. 0.") == {"1": "12.", "2": "0."}
    assert not _typed("1) first 1) second")


def test_forgetting_the_mock_leaves_the_documents(exam):
    exam.send(START)
    b = exam.brain
    assert b.known.rows("mock_exam")["rows"][0]["text"] == "Mock exam on forces"
    assert b.known.delete("mock_exam")["ok"]
    assert not b.mock_exam.paper and not b.mock_exam.path.exists() and not b.mock_exam.card
    assert len(list(b.mock_exam.folder.glob("*.docx"))) == 2


def test_no_previous_topic_in_another_subjects_prompt(exam):
    exam.send(START)
    exam.brain.focus.act("stop")
    assert not exam.brain.mock_exam.wants("Answers: 1) a different assignment")
    exam.model.replies = [SET]
    exam.send("Give me a mock exam on acceleration")
    assert PAPER[0]["question"] not in exam.model.asked[-1][1]


def test_duration_and_topic():
    assert request(START) == ("forces", timedelta(minutes=45))
    assert request("Please set me a one hour mock test on motion") == ("motion", timedelta(hours=1))
    assert request("Make a mock exam on forces for twenty five minutes") == ("forces", timedelta(minutes=25))
    assert request("Give me a mock exam on forces") == ("forces", timedelta(minutes=45))
    assert not request("email my mock paper to my teacher")


def test_private_notes_and_typed_answers_stay_local(exam, tmp_path):
    notes = tmp_path / "notes" / "forces.md"
    notes.write_text(NOTES + " My password is mars-abc", encoding="utf-8")
    assert "secret" in words(exam.send(START))[-1]
    assert not exam.model.asked
    notes.write_text(NOTES, encoding="utf-8")
    exam.send(START)
    assert "secret" in words(exam.send("Mock answers: 1) my password is mars-abc"))[-1]
    assert len(exam.model.asked) == 1 and exam.brain.focus.current


def test_mock_preserves_an_unreadable_state_and_an_existing_document(exam):
    mock = exam.brain.mock_exam
    mock.path.write_bytes(b"broken")
    assert "couldn't save" in words(exam.send(START))[-1]
    assert mock.path.read_bytes() == b"broken" and not mock.folder.exists()


def test_dangling_link_cannot_redirect_scheme(exam, tmp_path):
    mock = exam.brain.mock_exam
    mock.folder.mkdir()
    target = tmp_path / "private"
    (mock.folder / "Mock exam on forces - mark scheme.docx").symlink_to(target)
    assert "couldn't save" in words(exam.send(START))[-1]
    assert not target.exists() and not exam.brain.focus.current


def test_mock_exam_results_are_not_a_request_for_a_new_exam():
    assert not request("Mock exam results for last year")


def test_exam_includes_the_scheme_timer_and_study_state(exam, monkeypatch):
    import copy
    from test_undo_everything import undo
    from test_undo_exports import snapshot

    b = exam.brain
    m = b.mock_exam

    def state():
        return snapshot(m.folder), m.paper, m.path.exists(), b.focus.current, b.focus.log, b.reminders.items

    before = copy.deepcopy(state())
    exam.send(START)
    assert len(snapshot(m.folder)) == 2 and b.focus.current
    monkeypatch.setattr(b, "at_unlocked_computer", lambda: True)  # in person at the desktop stand-in
    answer = undo(b)
    assert state() == before, answer
