"""Rules of his that went wrong for someone who was only a little slow, or had a lot to say. None of these may come back."""
import json
import time

import numpy as np
import pytest
from test_actions import runner
from test_guide import everything  # noqa: F401
from test_job_answers import waiting
from test_voice_loop import ListMic

from jarvis import voice_in
from jarvis.actions import steps
from jarvis.actions.runner import MAX_STEPS, Action, parse_plan
from jarvis.conversation import cut, hidden, shown, unkept
from jarvis.hud.stage import MAX_CARD, split_card
from jarvis.notes import Notes
from jarvis.voice_in import record_utterance


# ---------- an answer after its question has stopped waiting ----------
def later(monkeypatch, seconds):
    t, m = time.time, time.monotonic
    monkeypatch.setattr(time, "time", lambda: t() + seconds)
    monkeypatch.setattr(time, "monotonic", lambda: m() + seconds)


def ask(b, question="Shall I close Word?", **how):
    done = []
    b.actions._ask(question, lambda: done.append("yes") or "Closed.", **how)
    b.history.append(("Close Word", question))
    return done


def test_a_late_yes_has_him_ask_again_and_only_the_next_one_does_it(everything, monkeypatch):  # noqa: F811
    done = ask(everything)
    later(monkeypatch, 300)
    said = everything.instant("yes").text
    assert "isn't done yet" in said and said.endswith("Shall I close Word?") and not done
    assert everything.instant("yes").text == "Closed." and done == ["yes"]


def test_a_late_no_is_a_no(everything, monkeypatch):  # noqa: F811
    done = ask(everything)
    later(monkeypatch, 300)
    assert "hadn't done it" in everything.instant("no").text and not done
    everything.history.append(("no", "Very well."))
    assert not everything.actions.awaiting() and everything.actions.answer_late("yes", "Very well.") is None and not done


def test_a_late_choice_still_counts(everything, monkeypatch):  # noqa: F811
    picked = []
    everything.actions._ask("Which one, the red or the blue?", None)
    p = everything.actions.pending
    p.needs, p.answer = True, lambda text: (lambda: picked.append(text) or "Taken.") if "red" in text else None
    everything.history.append(("Take one", "Which one, the red or the blue?"))
    later(monkeypatch, 300)
    assert everything.instant("the red one").text == "Taken." and picked


@pytest.mark.parametrize("since, seconds", [("It's ten past four, sir.", 300), ("", 3700)])
def test_a_yes_to_something_else_or_an_hour_on_is_about_nothing(everything, monkeypatch, since, seconds):  # noqa: F811
    done = ask(everything)
    later(monkeypatch, seconds)
    if since:
        everything.history.append(("What's the time?", since))
    assert everything.actions.answer_late("yes", everything.history.last()) is None and not done


def test_what_they_say_in_between_ends_it(everything, monkeypatch):  # noqa: F811
    done = ask(everything)
    later(monkeypatch, 300)
    everything.instant("What time is it?")
    assert everything.actions.late is None and not everything.actions.awaiting() and not done


def test_a_message_that_was_to_go_is_asked_about_again_and_never_sent_by_a_late_yes(everything, monkeypatch):  # noqa: F811
    done = ask(everything, "To Omar: “I'm late.” Shall I send it?", sending=True)
    later(monkeypatch, 300)
    assert "Shall I send it?" in everything.instant("yes, send it").text and not done


def test_a_question_that_only_its_own_page_may_answer_isnt_asked_again(everything, monkeypatch):  # noqa: F811
    done = ask(everything)
    everything.actions.pending.quick_id = "x"
    later(monkeypatch, 300)
    assert "nothing was done" in everything.actions.answer_late("yes", everything.history.last()) and not everything.actions.awaiting() and not done


def test_a_skills_question_can_be_answered_after_a_quarter_of_an_hour(tmp_path):
    s, _ = waiting(tmp_path)
    s._asked = (s.jobs[0], time.monotonic() - 900)
    for said in ("yes", "the second one", "send them as text messages"):
        assert s.answers(said) is None and s.for_a_model(said), said  # a model tells whether it is one
    for said in ("what's the weather", "play some Drake", "I'm hungry"):
        assert s.answers(said) is None and not s.for_a_model(said), said
    assert "Shall I send Omar" in s._question()
    assert "pass that on" in s.act("answer", "yes", words="yes")


def test_a_permission_isnt_given_minutes_later(tmp_path):
    s, _ = waiting(tmp_path)
    s.jobs[0]["permit"] = {"what": "send"}
    s._asked = (s.jobs[0], time.monotonic() - 900)
    assert "Shall I send Omar" in s.answers("yes") and s.jobs[0]["state"] == "asking"


# ---------- someone who talks for longer than twenty seconds ----------
WORDS, QUIET = [0.1] * 9 + [0.001] * 2, [0.0005] * 40


def heard(levels, **how):
    audio = record_utterance(ListMic(levels), silence_seconds=0.8, start_timeout=1, **how)
    return round(len(audio) / voice_in.FRAME * 0.08)


def test_someone_still_talking_after_twenty_seconds_is_heard_out():
    levels = WORDS * 57 + QUIET  # 50 seconds
    assert heard(levels) == 20 and 50 <= heard(levels, longest=voice_in.LONGEST) <= 52


def test_not_for_ever():
    assert heard(WORDS * 300, longest=voice_in.LONGEST) == voice_in.LONGEST


@pytest.mark.parametrize("noise", [[0.1], [0.03] * 9 + [0.001] * 2])
def test_a_fan_or_a_television_doesnt_keep_him_listening(noise):
    assert heard((WORDS * 5 + noise * 1500)[:1500], longest=voice_in.LONGEST) <= 21


# ---------- long texts ----------
def test_what_is_cut_says_so():
    assert cut("short", 10) == "short"
    said = cut("word " * 100, 52)
    assert said.startswith("word word") and said.endswith("[cut short here: there is more of it]") and "wor [" not in said
    assert len(cut("x" * 100, 50)) < 100
    theirs = cut("Omar: " + unkept("hello there " * 20), 60)
    assert "hello" not in hidden(theirs)  # still marked as someone else's words


def test_a_long_result_reaches_the_next_step_whole_or_says_it_isnt():
    a = Action("email_read")
    assert "the very end" in steps.found([(a, "word " * 2000 + "the very end")], [])
    assert "cut short here" in steps.found([(a, "word " * 5000)], [])


def test_a_long_essay_fits_on_the_display():
    text = "word " * 4000
    assert split_card(f"Here it is.\n[[screen: Essay]]\n{text}the end")[1]["text"].endswith("the end")
    assert "cut short here" in split_card(f"Here it is.\n[[screen: Essay]]\n{'word ' * MAX_CARD}")[1]["text"]


def test_a_signature_far_down_in_the_notes_is_found(tmp_path):
    file = tmp_path / "notes.md"
    file.write_text("# Notes\n" + "- Omar: a friend from school\n" * 2000 + "I sign my emails as Sam Smith.\n", encoding="utf-8")
    notes = Notes(file)
    assert notes.signature() == "Sam Smith" and "the notes go on" in notes.text()


def test_steps_over_the_most_are_told_of():
    plan = parse_plan(json.dumps({"say": "", "actions": [{"tool": "open", "target": f"app {n}"} for n in range(MAX_STEPS + 2)]}))
    assert len(plan.actions) == MAX_STEPS and [m.a.target for m in plan.missed] == [f"app {MAX_STEPS}", f"app {MAX_STEPS + 1}"]
    r = runner()
    said = r.run(plan)
    assert "say carry on" in said.lower() and {f"app {MAX_STEPS}", f"app {MAX_STEPS + 1}"} <= {a.target for a in r.undone()}


def test_always_allow_doesnt_take_a_late_yes_for_the_answer(everything, monkeypatch):  # noqa: F811
    done = ask(everything, allow="close")
    everything.actions.pending.plain = True
    everything.always_allow._begin(__import__("datetime").timedelta(hours=1))
    later(monkeypatch, 300)
    assert "isn't done yet" in everything.instant("yes").text and not done


def test_a_late_yes_to_an_email_reads_the_open_one_again(everything, monkeypatch):  # noqa: F811
    r = runner()
    r.outlook.has_draft = True
    r.outlook.open_draft = lambda: setattr(r.outlook, "has_draft", True) or {"to": "Sara", "subject": "Lab", "body": "Changed since."}
    sent = []
    r._ask("The draft is open on screen. Shall I send it?", lambda: sent.append(1) or "Sent.", sending=True)
    later(monkeypatch, 300)
    said = r.answer_late("yes, send it", "The draft is open on screen. Shall I send it?")
    assert "The email to Sara, subject Lab" in said and "Shall I send it?" in said and not sent and r.pending.allow == ""


def test_names_in_a_late_question_stay_private(everything, monkeypatch):  # noqa: F811
    ask(everything, "Shall I ask Omar Haddad?")
    everything.actions.pending.private_names = True
    later(monkeypatch, 300)
    said = everything.instant("yes").text
    assert "Omar" in shown(said) and "Omar" not in hidden(said) and "Omar" not in str(everything.actions.trace)
