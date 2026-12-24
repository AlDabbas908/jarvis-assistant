"""Weak topics coming back at growing gaps, progress by topic, and getting ready for a test."""
import json
from datetime import datetime, timedelta

import pytest
from test_quiz import a_round, jarvis, q, say

from jarvis.hud.blocks import blocks
from jarvis.quiz import Quiz, Record
from jarvis.revision import GAPS, TestDates, preparing, same_subject, subject_in

NOW = datetime(2026, 11, 2, 17, 0)  # a Monday


class Clock:
    def __init__(self):
        self.day = NOW.date()

    def __call__(self):
        return self.day

    def on(self, days):
        self.day += timedelta(days=days)


class Calendar:
    """Toddle, with these tests in it."""
    connected = True

    def __init__(self, *tests, fails=False):
        self.found, self.fails, self.asked = list(tests), fails, []

    def tests(self, days, wait=True):
        self.asked.append((days, wait))
        if self.fails:
            raise RuntimeError("no internet")
        return [t for t in self.found if t["when"] <= NOW + timedelta(days=days)]


def a_test(title, subject, days, hour=9):
    return {"title": title, "subject": subject, "when": (NOW + timedelta(days=days)).replace(hour=hour)}


def physics(n, topic="waves"):
    return q(n, topic, subject="Physics")


def revising(tmp_path, *replies, calendar=None, far=None):
    brain, model = jarvis(tmp_path, *replies)
    clock = Clock()
    brain.quiz.record = Record(tmp_path / "quiz.json", clock)
    brain.quiz.tests = TestDates(calendar, far, now=lambda: NOW)
    return brain, model, clock


# ---------- growing gaps ----------
def test_a_missed_topic_comes_back_after_longer_and_longer(tmp_path):
    clock = Clock()
    r = Record(tmp_path / "r.json", clock)
    r.add(q(1), 0)
    assert not r.back() and r.weak()
    for gap in GAPS:
        clock.on(gap - 1)
        assert not r.back(), gap
        clock.on(1)
        assert [t for _, t, _ in r.back()] == ["bonding"], gap
        r = Record(tmp_path / "r.json", clock)  # kept between runs
        r.add(q(2), 1)
    clock.on(1000)
    assert not r.back() and not r.weak()


def test_right_again_the_same_day_does_not_stretch_the_gap(tmp_path):
    clock = Clock()
    r = Record(None, clock)
    r.add(q(1), 0)
    r.add(q(2), 1)
    r.add(q(3), 1)
    assert not r.weak()
    clock.on(1)
    assert r.back()


def test_missing_it_again_starts_over_and_half_right_goes_back_a_step(tmp_path):
    clock = Clock()
    r = Record(None, clock)
    r.add(q(1), 0)
    for gap in GAPS[:3]:
        clock.on(gap)
        r.add(q(2), 1)
    topic = r.topics["Chemistry"]["bonding"]
    assert topic["step"] == 3
    r.add(q(3), 0.5)
    assert topic["step"] == 2 and topic["due"] == (clock.day + timedelta(days=1)).isoformat()
    r.add(q(3), 0)
    assert topic["step"] == 0


def test_a_mark_put_right_leaves_the_gap_as_it_would_have_been(tmp_path):
    clock = Clock()
    r = Record(None, clock)
    r.add(q(1), 0)
    r.put_right(q(1), 0)
    assert r.topics["Chemistry"]["bonding"]["due"] == ""
    r.add(q(1), 0)
    clock.on(1)
    r.add(q(2), 0)
    r.put_right(q(2), 0)
    assert r.topics["Chemistry"]["bonding"]["due"] == (clock.day + timedelta(days=3)).isoformat()


def test_results_from_before_there_were_gaps(tmp_path):
    def old(*last, **kw):
        return {"last": list(last), "asked": len(last), "points": sum(last), "missed": [], "when": "2026-10-20", **kw}
    path = tmp_path / "r.json"
    path.write_text(json.dumps({"topics": {"Chemistry": {"bonding": old(0), "acids": old(1), "odd": old(0, when=""), "bad": old(0, due="soon")}}, "recent": {}}))
    r = Record(path, Clock())
    assert r.topics["Chemistry"]["bonding"]["due"] == "2026-10-21" and r.topics["Chemistry"]["acids"]["due"] == ""
    assert r.topics["Chemistry"]["odd"]["due"] and r.topics["Chemistry"]["bad"]["due"]


def test_an_ordinary_quiz_waits_for_the_gap(tmp_path):
    brain, model, clock = revising(tmp_path, *[a_round(q(n)) for n in range(1, 4)])
    say(brain, "quiz me on chemistry")
    assert "from tomorrow" in say(brain, "no idea")
    say(brain, "quiz me on chemistry")
    assert "got wrong before" not in model.prompts[-1]
    clock.on(1)
    say(brain, "quiz me on chemistry")
    assert "- Chemistry: bonding (missed: Question 1?)" in model.prompts[-1]


# ---------- "quiz me on my weak spots" ----------
@pytest.mark.parametrize("said", [
    "Quiz me on my weak spots.", "Jarvis, let's go over my weak topics", "Can you help me with my weak spots in chemistry?", "work on my weaknesses",
    "I want to revise my weak areas", "Quiz me on what I keep getting wrong", "help me get ready for my physics test"])
def test_revising_is_recognised(said):
    assert Quiz.starts(said)


@pytest.mark.parametrize("said", [
    "I have a physics test tomorrow", "Remind me to revise for my physics test", "help me get ready for school", "help me prepare for my driving test",
    "help me write my physics essay", "when is my physics test?", "improve my essay", "open my physics notes", "work on my physics IA",
    "help me get ready for my physics test and play some music", "I need to study for my exams", "make me a revision plan for my physics test",
    "review my email", "help me prepare for my interview"])
def test_other_things_are_not_revising(said):
    assert not Quiz.starts(said)


def test_weak_spots_in_one_subject_only(tmp_path):
    brain, model, _ = revising(tmp_path, a_round(q(9)))
    for x in (q(1), physics(2)):
        brain.quiz.record.add(x, 0)
    say(brain, "Quiz me on my weak spots in chem")
    assert "ask only about these" in model.prompts[-1]
    assert "- Chemistry: bonding (" in model.prompts[-1] and "- Physics: waves (" not in model.prompts[-1]
    assert "no weak topics in Biology" in say(brain, "quiz me on my weak spots in biology")


def test_a_topic_due_back_counts_though_it_went_well_last_time(tmp_path):
    brain, model, clock = revising(tmp_path, a_round(q(9)))
    for points in (0, 1, 1):
        brain.quiz.record.add(q(1), points)
    assert "no weak topics on record just now" in say(brain, "quiz me on my weak spots")
    clock.on(1)
    say(brain, "quiz me on my weak spots")
    assert "- Chemistry: bonding" in model.prompts[-1]


# ---------- how it's going ----------
def test_what_am_i_weak_at_in_a_subject(tmp_path):
    brain, model, _ = revising(tmp_path)
    for x in (q(1), q(2, "energetics"), physics(3)):
        brain.quiz.record.add(x, 0)
    assert say(brain, "What am I weak at in chem?").startswith("Bonding and energetics.")
    assert "| Chemistry | bonding | 0% | tomorrow |" in brain.quiz.card["text"] and "waves" not in brain.quiz.card["text"]
    assert say(brain, "What should I revise for physics?").startswith("Waves.")
    assert say(brain, "what am I weak at in biology?").startswith("None on record in Biology")
    assert not model.prompts


def test_progress_by_topic(tmp_path):
    brain, model, _ = revising(tmp_path)
    assert "nothing on record" in say(brain, "How's my revision going?")
    for x, p in ((q(1), 0), (q(1), 1), (q(2, "acids: strong"), 1), (physics(3), 1)):
        brain.quiz.record.add(x, p)
    said = say(brain, "How am I doing in chemistry?")
    assert said == "In your quizzes, 67 percent lately, over 2 topics in Chemistry. The one to work on: bonding."
    kinds = blocks(brain.quiz.card["text"])
    assert next(b for b in kinds if b["t"] == "bars")["rows"] == [["Bonding", 50.0, "50%"], ["Acids strong", 100.0, "100%"]]
    assert "**Back tomorrow:** bonding" in brain.quiz.card["text"]
    say(brain, "show me my quiz progress")
    assert "### Physics" in brain.quiz.card["text"] and "Waves: 100%" in brain.quiz.card["text"]
    assert not model.prompts


def test_with_no_results_it_is_not_about_the_quizzes(tmp_path):
    brain, _, _ = revising(tmp_path)
    assert brain.quiz.handle("How am I doing in chemistry?") is None


def test_asked_in_the_middle_the_question_comes_again(tmp_path):
    brain, _, _ = revising(tmp_path, a_round(q(1), q(2)))
    say(brain, "quiz me on chemistry")
    say(brain, "no idea")
    said = say(brain, "what am I weak at in chemistry?")
    assert said.startswith("Bonding.") and said.endswith("Back to the quiz: Question 2?") and "Weak topics" in brain.quiz.card["title"]


# ---------- getting ready for a test ----------
@pytest.mark.parametrize("said,subject,day", [
    ("help me get ready for my physics test", "Physics", ""), ("prepare me for the chem exam on thursday", "Chemistry", "thursday"),
    ("quiz me for my math paper 1", "Maths", ""), ("i have a biology test tomorrow can you help me revise", "Biology", "tomorrow"),
    ("i've got an econ mock on sunday quiz me", "Economics", "sunday"), ("revise for tomorrow's english test", "English", "tomorrow"),
    ("help me study for my test on waves", "", ""), ("get me ready for my next exam", "", ""), ("quiz me on waves for my physics test", "Physics", "")])
def test_what_he_is_getting_ready_for(said, subject, day):
    assert preparing(said) == {"subject": subject, "day": day}


def test_subjects_by_any_name():
    assert subject_in("Mathematics: Analysis") == "Maths" and subject_in("eco") == "Economics" and subject_in("padel") == ""
    assert same_subject("Math AA SL", "maths") and same_subject("English A", "English") and not same_subject("Physics", "Chemistry")


def test_getting_ready_for_a_test(tmp_path):
    calendar = Calendar(a_test("Chemistry test", "Chemistry", 1), a_test("Paper 1: waves and optics", "Physics", 3))
    brain, model, _ = revising(tmp_path, a_round(physics(1), physics(2, "optics"), title="Physics"), a_round(physics(3), title="Physics"), calendar=calendar)
    for x in (physics(7), q(8)):
        brain.quiz.record.add(x, 0)
    said = say(brain, "Help me get ready for my physics test")
    assert said == ("The calendar has Paper 1: waves and optics for Physics on Thursday. Physics, 2 questions, with waves from what you've missed before. "
                    "First: Question 1?")
    p = model.prompts[-1]
    assert "Write exactly 8 questions" in p and "Paper 1: waves and optics" in p and "Thursday 05 November" in p
    assert "- Physics: waves (missed: Question 7?)" in p and "- Chemistry: bonding (" not in p
    say(brain, "answer 1")
    say(brain, "no idea")
    assert "Optics: 0\n" in brain.quiz.card["text"] and "| Question 2? |" in brain.quiz.card["text"]
    assert say(brain, "yes, another round") == "Physics, 1 question. Question 3?"
    assert "get ready for a school test" in model.prompts[-1]


def test_what_comes_back_before_the_test_is_done_now(tmp_path):
    brain, model, clock = revising(tmp_path, a_round(physics(9)), calendar=Calendar(a_test("Physics test", "Physics", 10)))
    brain.quiz.record.add(physics(1), 0)
    clock.on(1)
    for n in (2, 3):
        brain.quiz.record.add(physics(n), 1)
    assert not brain.quiz.record.to_go_over("Physics")
    say(brain, "help me get ready for my physics test")
    assert "- Physics: waves" in model.prompts[-1]


def test_the_soonest_test_when_none_is_named(tmp_path):
    brain, model, _ = revising(tmp_path, a_round(q(1)), calendar=Calendar(a_test("Unit 3", "Chemistry", 2), a_test("Paper 1", "Physics", 3)))
    assert say(brain, "get me ready for my next test").startswith("The calendar has Unit 3 for Chemistry on Wednesday.")


def test_with_no_test_to_be_found_he_asks_which(tmp_path):
    brain, model, _ = revising(tmp_path, a_round(physics(1)), calendar=Calendar())
    assert say(brain, "help me get ready for my test") == "Which subject is it in, sir?"
    assert not model.prompts
    assert "don't see that test in the school calendar, so I'll cover Physics broadly" in say(brain, "Physics")
    assert "in Physics" in model.prompts[-1] and "get ready for my test" in model.prompts[-1]


@pytest.mark.parametrize("calendar", [None, Calendar(fails=True)])
def test_without_toddle_it_goes_ahead(tmp_path, calendar):
    brain, _, _ = revising(tmp_path, a_round(physics(1)), calendar=calendar)
    assert say(brain, "help me get ready for my physics test") == "Chemistry, 1 question. Question 1?"


def test_a_test_months_away_is_found_in_what_is_saved():
    near, far = Calendar(), Calendar(a_test("Physics mock", "Physics", 60))
    dates = TestDates(near, far, now=lambda: NOW)
    assert dates.next("Physics")[0]["title"] == "Physics mock" and far.asked == [(150, False)]


def test_the_day_said_picks_the_test_and_one_already_over_is_left_out():
    dates = TestDates(Calendar(a_test("Quiz", "Physics", 0), a_test("Test", "Physics", 1), a_test("Mock", "Physics", 3)), now=lambda: NOW)
    assert dates.next("Physics")[0]["title"] == "Test" and dates.next("Physics", "thursday")[0]["title"] == "Mock"
    assert dates.next("Physics", "friday") == (None, True)


def test_a_failed_call_leaves_it_to_be_tried_again(tmp_path):
    from jarvis.codex_backend import CodexError

    brain, _, _ = revising(tmp_path, CodexError("no internet"), a_round(physics(1)), calendar=Calendar(a_test("Test", "Physics", 1)))
    with pytest.raises(CodexError):
        say(brain, "help me get ready for my physics test")
    assert not brain.quizzing()
    assert "Question 1?" in say(brain, "help me get ready for my physics test")


def test_the_passages_are_about_the_test_and_the_weak_topics(tmp_path):
    brain, model, _ = revising(tmp_path, a_round(physics(1)), a_round(physics(2)), calendar=Calendar(a_test("Paper 1", "Physics", 1)))
    asked = []

    class Notes:
        folders = ["x"]

        def find_each(self, requests, n):
            asked.append(requests)
            return "" if requests == ["Physics Paper 1"] else "[Physics: Waves]\nA wave carries energy."

        def find(self, request):
            raise AssertionError("not for these")
    brain.quiz.notes = Notes()
    brain.quiz.record.add(physics(9), 0)
    assert ", from your notes" in say(brain, "help me get ready for my physics test")
    assert asked[-1] == ["Physics", "Physics waves"] and "A wave carries energy" in model.prompts[-1]
    say(brain, "quiz me on my weak spots")
    assert asked[-1] == ["Physics waves"]

