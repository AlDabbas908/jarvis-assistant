"""Weekly steps for the IAs and the TOK essay, worked back from real due dates (ia_plan.py)."""
import json
from datetime import date, datetime, timedelta

import pytest
import test_ia
from test_ia import put
from test_together import everything, owner

from jarvis.ia_plan import day_said, spread, usual, weeks

WEDNESDAY = datetime(2026, 12, 23, 12)
COURSES = ["DP2-B1-English A SL", "DP2 - B4 - Physics HL/SL", "DP2-B6-Economics HL/SL", "DP2-TOK 1", "DP2-B3-Maths AA SL"]
STEPS = ["Redo the uncertainties in table 2", "Explain the outlier in the graph", "Tighten the research question", "Weigh the systematic errors"]
READ = json.dumps({"say": "Good.", "stage": "Full draft", "steps": [{"do": s, "minutes": 30} for s in STEPS]})


def item(title, subject, *day, state=""):
    return {"title": title, "subject": subject, "when": datetime(*day), "state": state}


SCHOOL = [item("Physics IA Final", "Physics", 2027, 3, 4), item("TOK Essay Draft", "TOK", 2027, 1, 8), item("TOK Essay Final", "TOK", 2027, 2, 21)]


class School(list):
    def __call__(self):
        return self

    def find(self, name):
        return [x for x in self if name.lower() in x["title"].lower()]


class Clock:
    def __init__(self, at=WEDNESDAY):
        self.at = at

    def __call__(self):
        return self.at


@pytest.fixture
def his(tmp_path, monkeypatch):
    """(ias, clock): a physics draft with his name on it, a TOK essay, a nameless economics one and no maths."""
    monkeypatch.setattr(test_ia, "NOW", WEDNESDAY)
    pc = tmp_path / "pc"
    put(pc, "Mhd - Physics IA V5.docx", 2)
    put(pc, "Mohammed TOK essay draft.docx", 9)
    put(pc, "IA econ portfolio.docx", 4)
    return again(tmp_path)


def again(tmp_path, clock=None, school=SCHOOL):
    ias, _ = test_ia.helper(tmp_path, courses=COURSES)
    clock = clock or Clock()
    ias.dates, ias.now = School(school), clock
    return ias, clock


def say(ias, text, answer=READ):
    said = ias.handle(text)
    return ias.look(lambda prompt, schema: answer) if ias.job else said


# ---------- the weeks ----------
def test_weeks_end_on_saturday_and_the_last_before_it_is_due():
    assert weeks(date(2026, 12, 23), date(2027, 1, 8)) == [(date(2026, 12, 23), date(2026, 12, 26)), (date(2026, 12, 27), date(2027, 1, 2)), (date(2027, 1, 3), date(2027, 1, 7))]
    assert weeks(date(2026, 12, 25), date(2027, 1, 4))[0] == (date(2026, 12, 25), date(2027, 1, 2))  # begun on a Friday


@pytest.mark.parametrize("first", [date(2026, 12, 20) + timedelta(days=n) for n in range(7)])
@pytest.mark.parametrize("left", [0, 1, 2, 3, 6, 7, 8, 15, 40, 71])
@pytest.mark.parametrize("n", [1, 2, 5, 11])
def test_every_step_fits_before_it_is_due(first, left, n):
    due = first + timedelta(days=left)
    steps = [{} for _ in range(n)]
    spread(steps, first, due)
    assert all(first.isoformat() <= s["start"] <= s["by"] <= due.isoformat() for s in steps)
    assert left < 2 or steps[-1]["by"] < due.isoformat()
    assert steps == sorted(steps, key=lambda s: (s["start"], s["by"])) and steps[0]["start"] == first.isoformat()


def test_the_usual_steps_suit_where_it_has_got_to():
    assert usual("Physics", False, "Physics IA Final")[0].startswith("Settle the research question")
    assert "margin" in usual("Physics", True, "Physics IA Final")[0]
    assert usual("TOK essay", True, "TOK Essay Draft")[-1].endswith("hand the draft in")


@pytest.mark.parametrize("said, day", [("5 march", date(2027, 3, 5)), ("friday the 5th of march", date(2027, 3, 5)), ("march 5th 2027", date(2027, 3, 5)), ("in three weeks", date(2027, 1, 13)),
                                       ("tomorrow", date(2026, 12, 24)), ("sometime in march", None), ("next month", None), ("the end of january", None)])
def test_days(said, day):
    assert day_said(said, WEDNESDAY.date()) == day


# ---------- this week ----------
@pytest.mark.parametrize("said", ["What are my IA steps this week?", "what should I do on my IAs this week", "what do I need to do this week for my IAs?", "plan my IAs", "show me my IA plan",
                                  "What's my IA plan for this week?", "help me plan my IAs back from their deadlines", "this week's IA steps", "make a plan for my IAs", "tell me this week's I.A. steps"])
def test_this_week(his, said):
    ias, _ = his
    got = ias.handle(said)
    assert got.startswith("This week, sir. TOK essay, due on 8 January. Fill in") and "Physics IA, due on 4 March." in got
    assert "English" not in got and "exhibition" not in got  # orals and the exhibition are never brought up
    assert got.endswith("I have no date for your Economics IA and Maths IA in the school calendar. When is the Economics one due?")
    assert ias.card["title"] == "Your IAs this week" and "- [ ] Fill in any section" in ias.card["text"]


def test_dates_are_asked_for_one_at_a_time_and_never_made_up(his, tmp_path):
    ias, _ = his
    ias.handle("what are my IA steps this week?")
    assert not {"Economics", "Maths"} & set(ias.kept["plan"])
    assert ias.handle("around the end of March").startswith("Which day exactly")
    said = ias.handle("the 25th of March")
    assert "Economics IA is due on 25 March" in said and said.endswith("And when is your Maths IA due?")
    assert ias.handle("I don't know yet").startswith("Then I'll leave your Maths IA unplanned")
    said = ias.handle("what are my IA steps this week?")
    assert said.endswith("I have no date for your Maths IA in the school calendar.") and "Maths" not in ias.kept["plan"]
    ias, _ = again(tmp_path)  # after a restart
    assert ias.handle("when is my economics IA due?").startswith("Economics IA is due on 25 March")


def test_without_the_schools_dates(his, tmp_path):
    ias, _ = his
    ias.dates = lambda: (_ for _ in ()).throw(LookupError("not read"))
    said = ias.handle("what are my IA steps this week?")
    assert "haven't been able to read the school's" in said and not ias.kept["plan"]


def test_the_essay_stays_without_toddle(his):
    ias, _ = his
    ias.dates, ias.courses = School(), lambda: []
    ias.handle("my TOK essay is due on 20 February")
    assert "TOK essay, due on 20 February." in ias.handle("what are my IA steps this week?") and "TOK essay is due on 20 February" in ias.tonight()


# ---------- the plan for one ----------
def test_a_plan_from_the_draft(his):
    ias, _ = his
    prompts = []
    assert ias.handle("Plan my physics IA") is None
    said = ias.look(lambda prompt, schema: prompts.append(prompt) or READ)
    assert "the next 8 steps" in prompts[0] and "Never write, rewrite" in prompts[0]
    assert said.startswith("I've read your draft and planned from there. Your Physics IA is due on 4 March. This week: redo the uncertainties in table 2, about 30 minutes, by ")
    assert [s["do"] for s in ias.kept["plan"]["Physics"]["steps"]] == [*STEPS, "Check the references, the figures and the length", "Read it aloud once, then hand it in"]
    assert "- [ ] Weigh the systematic errors (30 min" in ias.card["text"]
    assert ias.handle("plan my physics IA").startswith("Your Physics IA is due") and not ias.job  # not read twice


@pytest.mark.parametrize("answer", ["nonsense", None])
def test_the_usual_steps_when_the_draft_cannot_be_read(his, answer):
    ias, _ = his
    ias.handle("make a plan for my TOK essay")

    def ask(prompt, schema):
        if answer is None:
            raise RuntimeError("no model")
        return answer
    said = ias.look(ask)
    assert said.startswith("Your TOK essay draft is due on 8 January.") and said.endswith("Those are the usual steps, as I couldn't read your draft just now.")


def test_whose_draft_is_asked_first(his):
    ias, _ = his
    ias.handle("my economics IA is due on 25 March")
    assert "Economics" not in ias.kept["plan"]
    assert ias.handle("plan my economics IA").startswith("Is this your Economics IA, sir: IA econ portfolio")
    assert "Your Economics IA is due on 25 March" in say(ias, "yes")


def test_a_new_reading_gives_the_steps_not_done(his):
    ias, clock = his
    ias.handle("what are my IA steps this week?")
    ias.handle("I've done this week's physics step")
    clock.at += timedelta(hours=1)
    say(ias, "what's next for my physics IA?")
    ias.handle("what's the plan for my physics IA?")
    steps = ias.kept["plan"]["Physics"]["steps"]
    assert steps[0]["done"] and [s["do"] for s in steps[1:5]] == STEPS


# ---------- done and missed ----------
@pytest.mark.parametrize("said", ["I've done this week's physics step", "I finished the step for my physics IA", "mark the physics step as done", "this week's physics IA step is done", "I've done the uncertainties"])
def test_done(his, said):
    ias, _ = his
    say(ias, "plan my physics IA")
    assert ias.handle(said).startswith("Ticked off: redo the uncertainties in table 2. Next, after this week: explain the outlier")
    assert ias.kept["plan"]["Physics"]["steps"][0]["done"] and "- [x] Redo" in ias.card["text"]


def test_which_one_was_done(his):
    ias, _ = his
    ias.handle("what are my IA steps this week?")
    assert ias.handle("I've done this week's step") == "Which one, sir? Physics IA and TOK essay."
    assert ias.handle("the TOK one").startswith("Ticked off: fill in any section")
    assert ias.handle("I've done that").startswith("Ticked off: list what to fix")
    assert "is done" in ias.handle("what are my IA steps this week?")


def test_all_of_this_weeks(his):
    ias, _ = his
    ias.handle("what are my IA steps this week?")
    assert ias.handle("I've done both of this week's steps").startswith("Well done, sir.")
    assert all(p["steps"][0]["done"] and not p["steps"][1]["done"] for p in ias.kept["plan"].values())


@pytest.mark.parametrize("said", ["I missed this week's physics step", "I didn't get to the physics step", "move the physics step to next week", "I won't have time for the physics IA step this week"])
def test_missed(his, said):
    ias, _ = his
    say(ias, "plan my physics IA")
    got = ias.handle(said)
    assert got.startswith("No matter, sir. Redo the uncertainties") and "The 6 steps left still fit before it's due on 4 March" in got
    steps = ias.kept["plan"]["Physics"]["steps"]
    assert steps[0]["start"] == "2026-12-27" and steps[-1]["by"] < "2027-03-04"
    assert "Nothing this week for your Physics IA" in ias.handle("what are my IA steps this week?")


def test_no_week_left_to_move_it_to(his):
    ias, _ = his
    ias.dates = School([item("Physics IA Final", "Physics", 2026, 12, 26)])
    say(ias, "plan my physics IA")
    assert ias.handle("I missed this week's physics step").startswith("There's no week left to move it to: your Physics IA is due on Saturday.")


def test_a_week_gone_by_moves_what_was_not_done(his, tmp_path):
    ias, clock = his
    ias.handle("what are my IA steps this week?")
    clock.at = datetime(2027, 1, 3, 9)
    ias, _ = again(tmp_path, clock)
    said = ias.handle("what are my IA steps this week?")
    assert "TOK essay, due on Friday. Left over from before: Fill in any section" in said
    left = [s for s in ias.kept["plan"]["Physics"]["steps"] if not s["done"]]
    assert left[0]["start"] == "2027-01-03" and left[-1]["by"] < "2027-03-04"


def test_a_date_that_moves_spreads_the_rest_again(his):
    ias, _ = his
    say(ias, "plan my physics IA")
    ias.handle("I've done this week's physics step")
    said = ias.handle("my physics IA is due on 20 January")
    assert said.startswith("Noted, though the school calendar says 4 March. I'll go by yours. Your Physics IA is due on 20 January.")
    steps = ias.kept["plan"]["Physics"]["steps"]
    assert steps[0]["done"] and steps[-1]["by"] < "2027-01-20"
    assert "due on 4 March" in ias.handle("use the school's date for my physics IA")


def test_a_draft_handed_in_moves_on_to_the_final(his):
    ias, _ = his
    ias.handle("what are my IA steps this week?")
    assert ias.handle("I've handed in my TOK essay draft").startswith("Good, that's the draft handed in. Your TOK essay is due on 21 February.")
    assert ias.handle("my TOK essay is done").startswith("Good. I'll leave your TOK essay out")
    assert "TOK" not in ias.handle("what are my IA steps this week?") and "TOK" not in ias.tonight()


def test_the_date_goes_by_and_the_next_one_is_planned_for(his):
    ias, clock = his
    ias.handle("what are my IA steps this week?")
    clock.at = datetime(2027, 1, 9, 9)
    ias.handle("what are my IA steps this week?")
    assert ias.kept["plan"]["TOK essay"]["due"] == "2027-02-21" and not any(s.get("late") for s in ias.kept["plan"]["TOK essay"]["steps"])


def test_a_finished_ia_is_not_planned(his):
    ias, _ = his
    ias.handle("I've finished my physics IA")
    assert "Physics" not in ias.handle("what are my IA steps this week?")


# ---------- what else says a next step ----------
def test_the_wrap_up_and_the_list_say_the_same_step(his):
    ias, _ = his
    ias.kept["done"].update({"TOK essay": "x"})
    say(ias, "plan my physics IA")
    assert ias.tonight() == "Physics IA Final is due on 4 March. This week's step on your Physics IA: Redo the uncertainties in table 2."
    ias.handle("I've done this week's physics step")
    assert "Redo" not in ias.tonight()
    ias.handle("how are my IAs going?")
    assert "- Next: Explain the outlier in the graph" in ias.card["text"]
    assert "The next step was: Explain the outlier" in ias.handle("let's work on my physics IA")


def test_the_wrap_up_once_the_nearest_is_done(his):
    ias, _ = his
    ias.handle("what are my IA steps this week?")
    assert ias.tonight() == "Your TOK essay is due on 8 January. This week's step: Fill in any section that is still missing."
    ias.handle("I've done the TOK step")
    assert "This week's step on your Physics IA: List what to fix" in ias.tonight()


def test_ticked_on_the_display(his):
    ias, _ = his
    say(ias, "plan my physics IA")
    card = {**ias.card, "text": ias.card["text"].replace("- [ ] Redo", "- [x] Redo")}
    ias.plan.ticked({**card, "key": "trip-1"})
    assert not ias.kept["plan"]["Physics"]["steps"][0]["done"]
    ias.plan.ticked(card)
    assert [bool(s["done"]) for s in ias.kept["plan"]["Physics"]["steps"]] == [True, *[False] * 5]


def test_as_a_planned_step(his):
    ias, _ = his
    ias.ask = lambda prompt, schema: READ
    assert ias.act("plan", "").startswith("This week, sir.")
    assert ias.act("step done", "physics").startswith("Ticked off: list what to fix")
    assert "due on 5 March" in ias.act("date", "maths 2027-03-05") and ias.act("date", "maths") == "I didn't catch the day it's due."
    assert "handed in" in ias.act("handed in", "TOK essay draft") and "21 February" in ias.act("plan", "TOK essay")


# ---------- among everything else ----------
@pytest.mark.parametrize("said", [
    "I've finished the steps", "I missed the bus", "I've done that", "that's done", "I did my homework", "plan my day", "plan my trip to Petra", "make a plan for my essay", "plan my history essay",
    "my rent is due on Friday", "what's the plan for tonight?", "I've finished my history essay", "move the meeting to next week", "what are the steps to make pasta?", "what are the steps?",
    "I've done the dishes", "in March", "5 March", "plan my friend's physics IA", "I've finished my physics IA draft"])
def test_what_is_about_something_else(his, said):
    ias, _ = his
    assert ias.handle(said) is None and not ias.job and not ias.kept["plan"]


@pytest.mark.parametrize("said, whose", [
    ("what are my IA steps this week?", "ia"), ("I missed this week's physics step", "ia"), ("my physics IA is due on 5 March", "ia"), ("I've done this week's physics step", "ia"), ("plan my physics IA", "ia: I have no date"),
    ("move the physics step to next week", "ia"), ("when is my physics IA due?", "ia"), ("what's next for my physics IA?", "-> ia"), ("I've finished my physics IA", "ia: Good")])
def test_who_takes_it(tmp_path, monkeypatch, said, whose):
    brain, _ = everything(tmp_path, monkeypatch)
    assert owner(brain, said).startswith(whose)


def test_taken_back(tmp_path, monkeypatch):
    brain, _ = everything(tmp_path, monkeypatch)
    ias = brain.ias
    assert "is due on" in owner(brain, "my physics IA is due on 5 March")
    assert "Ticked off" in owner(brain, "I've done this week's physics step")
    assert ias.kept["plan"]["Physics"]["steps"][0]["done"]
    assert "ticked off a step on your Physics IA" in owner(brain, "what did you do today?")
    assert "back to do on your Physics IA" in owner(brain, "undo that")
    assert not ias.kept["plan"]["Physics"]["steps"][0]["done"]
    owner(brain, "my physics IA is due on 5 April")
    assert "back to 5 March" in owner(brain, "undo that") and ias.kept["due"]["Physics"]["when"].endswith("-03-05")
