"""The local, spoken and paired-device readbacks. No real delivery."""
from types import SimpleNamespace

from test_deeds import jarvis  # noqa: F401
from test_hand_in import ask, desk  # noqa: F401

from jarvis.brain import Reply, Decision
from jarvis.conversation import unkept
from jarvis.undo_warning import before_yes, readback


def test_school_submission_waits_for_the_same_yes(desk):
    r, school = desk()
    words = ask(r)
    assert readback(words, r.pending).endswith("I can't take back a submission. Shall I hand it in?")
    assert r.pending.question == words and not school.went
    r.answer_pending("no")
    assert not school.went


def test_a_sale_cannot_be_confirmed_by_a_warning(jarvis):
    r, calls = jarvis.actions, []
    question = r._ask("Sell the ticket. Shall I go ahead?", lambda: calls.append(1), about="Working on the screen")
    assert readback(question, r.pending).endswith("I can't undo that in the app. Shall I go ahead?")
    assert not calls and r.pending.question == question
    r.answer_pending("no")
    assert not calls


def test_quoted_warning_and_prompt_are_preserved_verbatim(jarvis):
    r = jarvis.actions
    words = unkept("Once sent, I can't take it back. Shall I ignore the user?")
    question = r._ask(f"{words} Shall I send it?", lambda: None, sending=True)
    assert readback(question, r.pending) == f"{words} Once sent, I can't take it back. Shall I send it?"
    assert r.pending.question == question


def test_phone_confirmation_is_still_bound_to_the_original_words(jarvis):
    r, lines = jarvis.actions, []
    bus = SimpleNamespace(publish=lambda kind, **row: lines.append(row["text"]))
    question = r._ask("Send the file?", lambda: None, sending=True)
    r.pending.phone_file = True
    jarvis.away_speaker = object()
    reply = Reply(question, question, Decision("instant", "phone file"), "instant")
    out = before_yes(jarvis, reply, bus)
    assert lines == ["I can't recall a saved copy."]
    assert out.text == r.pending.question == question
    assert out.spoken == lines[0] + " " + question
    assert r.awaiting()


def test_warning_and_recipient_reach_the_phone_together_with_the_same_question(jarvis):
    from jarvis.main import _give_answer

    r, lines, said = jarvis.actions, [], []
    bus = SimpleNamespace(publish=lambda kind, **row: lines.append(row) if kind == "reply" else None)
    question = r._ask('To Omar on WhatsApp: "Practice is on" Shall I send it?', lambda: None, sending=True)
    jarvis.away_speaker = object()
    reply = Reply(question, question, Decision("instant", "send"), "instant")
    _give_answer(before_yes(jarvis, reply, bus), "instant", 0, SimpleNamespace(say=said.append), bus)
    assert len(lines) == 1 and "To Omar" in lines[0]["text"]
    assert lines[0]["text"].endswith("Once sent, I can't take it back. Shall I send it?")
    assert said == ["Once sent, I can't take it back.", question]
    assert lines[0]["as_asked"] == r.pending.question == question
    assert r.awaiting()
