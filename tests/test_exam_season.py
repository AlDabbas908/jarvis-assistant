"""A revision plan from exam dates, shifting with marks (exam_season.py). Every exam, paper and mark here is made up."""
import types
from datetime import date, datetime, timedelta

import pytest
from together import everything, owner

from jarvis.exam_season import ExamSeason, exams_said, share_out
from jarvis.quiz import Record

NOW = datetime(2027, 4, 11, 16, 0)  # a Sunday
DAY = NOW.date()


def paper(subject, got, of, *lost, at="2027-04-10T10:00:00", n="1"):
    return {"id": f"{subject}{n}", "at": at, "name": f"{subject} paper", "subject": subject, "got": got, "of": of, "lost": [{"topic": t, "marks": m} for t, m in lost]}


class Toddle:
    connected = True

    def __init__(self, *tests, holidays=()):
        self.list, self.holidays = [{"title": t, "subject": s, "when": datetime.fromisoformat(w)} for t, s, w in tests], holidays

    def tests(self, days, wait=True):
        assert not wait  # what he says is not to wait for Chrome
        return self.list

    def holiday(self, day):
        return "Break" if day.isoformat() in self.holidays else ""


@pytest.fixture
def season(tmp_path):
    papers, clock = [], [NOW]
    s = ExamSeason(tmp_path / "s.json", papers=lambda: papers, record=lambda: s.quizzes, now=lambda: clock[0],
                   focus=types.SimpleNamespace(log=[], current=None, start=lambda subject, length, breaks: f"{subject} for {length}, starting now."))
    s.quizzes, s.marked, s.clock = Record(today=lambda: clock[0].date()), papers, clock
    return s


def going(season, said="physics on 5 May, chemistry on 8 May and maths on 12 May"):
    assert "exam dates" in season.handle("plan my exam season")
    assert season.handle(said).startswith("Noted: ")
    return season


def count(season, days=14):
    out = {}
    for b in [*season.today(), *(b for _, bs in season.ahead(days) for b in bs)]:
        out[b["subject"]] = out.get(b["subject"], 0) + 1
    return out


@pytest.mark.parametrize("said, bare, want", [
    ("physics paper 1 is on 5 May and paper 2 on the 6th", False, [("Physics", "Paper 1", 5), ("Physics", "Paper 2", 6)]),
    ("I have a chemistry exam on May 12th", False, [("Chemistry", "", 12)]),
    ("my business management paper one is on 5 May", False, [("Business Management", "Paper 1", 5)]),
    ("physics on 5 May, chem on the 8th and maths on 12 May", True, [("Physics", "", 5), ("Chemistry", "", 8), ("Maths", "", 12)]),
    ("physics on 5 May", False, []), ("remind me my physics exam is on 5 May", False, []), ("open my physics exam on 5 May", True, []),
    ("my physics exam on 5 May went badly", False, []), ("my exam is on 5 May", False, []), ("is there a physics exam", False, [])])
def test_dates_as_they_are_said(said, bare, want):
    assert exams_said(said, DAY, bare) == [(s, p, date(2027, 5, d)) for s, p, d in want]


def test_he_asks_for_dates_and_never_makes_one_up(season):
    assert season.handle("what should I revise today?") is None and season.handle("my physics exam is on 5 May") is None  # nobody asked for a plan
    assert "Tell me when they are" in season.handle("Plan my exam season") and not season.exams() and season.card is None
    said = season.handle("physics on 5 May")
    assert "Noted: Physics exam on 5 May" in said and "in 24 days" in said and "2 blocks of 45 minutes" in said
    assert "Physics exam: Wednesday 5 May" in season.card["text"]
    season.handle("chemistry is on the 8th of May")  # there may be more, so this is still an answer
    assert len(season.exams()) == 2
    season.handle("actually my physics exam is on 6 May")
    assert [e["when"] for e in season.exams()] == ["2027-05-06", "2027-05-08"]


def test_the_school_calendar_gives_exams_but_not_every_test(season):
    season.tests = types.SimpleNamespace(toddle=Toddle(("Physics Mock Exam", "Physics", "2027-04-20T08:00"), ("Unit 3 quiz", "Chemistry", "2027-04-19"), ("Maths exam revision", "Maths", "2027-04-19")), far=None)
    season.outlook = types.SimpleNamespace(look_up=lambda word, launch, days: [{"subject": "Chemistry Paper 2", "start": datetime(2027, 5, 8, 9)}, {"subject": "Physics exam", "start": datetime(2027, 4, 20, 8)}] if word == "paper" else [])
    said = season.handle("make me a revision timetable")
    assert "exam dates for Physics and Chemistry" in said and [e["from"] for e in season.exams()] == ["school", "calendar"]
    assert "out of the plan" in season.handle("I don't have a chemistry exam") and [e["subject"] for e in season.exams()] == ["Physics"]
    season.handle("what should I revise today")
    assert [e["subject"] for e in season.exams()] == ["Physics"]  # and it stays out
    season.tests.toddle.list[0]["when"] = datetime(2027, 4, 22)
    season.handle("what should I revise today")
    assert season.exams()[0]["when"] == "2027-04-22"  # the school moved it


def test_a_bad_paper_shifts_the_plan_and_says_so(season):
    going(season)
    before = count(season)
    assert season.after_paper() == ""
    season.marked.append(paper("Physics", 9, 40, ("Induction", 6), ("Waves", 2)))
    said = season.after_paper()
    assert said == "I've moved more time to Physics, after 9 out of 40 in your last past paper." and season.after_paper() == ""
    after = count(season)
    assert after["Physics"] > before["Physics"] and sum(after.values()) == sum(before.values()) and min(after.values()) > 0
    first = next(b for b in season.today() if b["subject"] == "Physics")
    assert first["topic"] == "Induction" and "6 marks" in first["why"]
    assert "9 out of 40" in season.handle("why so much physics?") and "Induction" in season.handle("why so much physics?")
    season.marked.append(paper("Physics", 39, 40, n="2", at="2027-04-11T10:00:00"))
    assert season.after_paper() == "I've eased off Physics, after 39 out of 40 in your last past paper."


def test_quiz_results_shift_the_days_after_and_leave_today_alone(season):
    going(season)
    today, before = season.today(), count(season)
    for n in range(9):
        season.quizzes.add({"subject": "Maths", "topic": f"Vectors {n % 3}", "question": str(n)}, 0.0)
    assert season.today() == today and count(season)["Maths"] > before["Maths"]
    assert "0% in your quizzes" in season.handle("what changed in my revision plan")


def test_one_wrong_answer_changes_little(season):
    going(season)
    season.quizzes.add({"subject": "Maths", "topic": "Vectors", "question": "1"}, 0.0)
    assert season.shifted() == ""


def test_the_day_before_an_exam_is_for_that_exam():
    exams = [{"subject": s, "paper": "", "when": w} for s, w in (("Physics", "2027-04-14"), ("Maths", "2027-04-30"))]
    days = share_out([(DAY + timedelta(days=i), 4) for i in range(6)], exams, {"Physics": 0.5, "Maths": 2.0}, {})
    assert days[2][1] == ["Physics"] * 4 and "Physics" in days[0][1] + days[1][1]
    assert all("Physics" not in names for _, names in days[3:])  # nor on the day itself, nor after


def test_ticking_off_and_what_is_missed_is_owed(season):
    going(season)
    a, b = season.today()
    assert "Next is" in season.handle(f"I've done my {a['subject'].lower()} revision")
    assert season.handle("that's done").endswith("That's today's revision finished.") and all(x["done"] for x in season.today())
    assert "no revision left" in season.handle("I've done my revision")
    season.clock[0] += timedelta(days=1)
    assert not any(x["done"] for x in season.today()) and len(season.today()) == 2
    third = ({"Physics", "Chemistry", "Maths"} - {a["subject"], b["subject"]}).pop()
    assert third in {x["subject"] for x in season.today()}


def test_ticking_on_the_display(season):
    going(season)
    season.ticked({"key": "exam-season", "text": season.card["text"].replace("- [ ]", "- [x]", 1)})
    assert [b["done"] for b in season.today()] == [True, False]
    season.ticked({"key": "exam-season", "text": season.card["text"]})
    assert [b["done"] for b in season.today()] == [False, False]


def test_a_study_session_does_for_a_block(season):
    going(season)
    first = season.today()[0]
    assert f"{first['subject']} for 0:45:00" in season.handle("start my revision")
    season.focus.log.append({"subject": first["subject"], "start": NOW.isoformat(), "seconds": 44 * 60})
    assert [b["done"] for b in season.today()] == [True, False] == [b["done"] for b in season.today()]


def test_hours_and_days_off(season):
    going(season)
    season.handle("I can revise three hours a day")
    assert len(season.today()) == 4
    season.handle("I've done the first one")
    season.handle("I can revise an hour and a half on school days") or season.handle("90 minutes of revision on school days")
    assert [b["done"] for b in season.today()] == [True, False]
    assert "Nothing tomorrow" in season.handle("I can't revise tomorrow") and not season.ahead()[0][1]
    assert season.handle("what should I revise tomorrow?") == "No revision tomorrow."
    season.handle("no revision on Fridays")
    assert all(bool(bs) == (d.weekday() != 4) for d, bs in season.ahead(13)[1:])
    season.handle("I can't revise today")
    assert [b["done"] for b in season.today()] == [True]


def test_holidays_are_days_off(season):
    season.tests = types.SimpleNamespace(toddle=Toddle(holidays=["2027-04-13"]), far=None)
    going(season)
    assert [len(bs) for _, bs in season.ahead(2)] == [2, 4]


def test_an_exam_today_and_none_left(season):
    going(season, "physics on 12 April")
    assert "tomorrow" in season.today()[0]["do"]
    season.clock[0] += timedelta(days=1)
    assert "is today" in season.handle("show me my revision plan") and not season.today()
    season.clock[0] += timedelta(days=1)
    assert "no exams ahead" in season.handle("show me my revision plan")


def test_it_is_kept_and_a_broken_file_is_no_trouble(season):
    going(season)
    season.handle("I've done the first one")
    again = ExamSeason(season.file, now=season.now)
    assert again.on and again.today() == season.today() and again.exams() == season.exams()
    season.file.write_text('{"exams": {"x": {"when": "soon"}}}', encoding="utf-8")
    assert not ExamSeason(season.file).on
    assert "is off" in season.handle("stop my revision plan") and season.handle("what should I revise today") is None


def test_among_everything_else(tmp_path, monkeypatch):
    brain, _ = everything(tmp_path, monkeypatch)
    brain.exam_season.now = lambda: NOW
    for said in ("plan my exam season", "physics paper 1 on 5 May and chemistry on 8 May", "what should I revise today?", "I've done my physics revision", "when are my exams?", "I can revise two hours a day",
                 "what's my revision for tomorrow?", "what should I revise this week?", "why so much physics?", "no revision on Fridays", "start my revision"):
        assert owner(brain, said).startswith("exam_season"), said
    for said, whose in (("how's my revision going?", "quiz"), ("quiz me on physics", "-> quiz"), ("help me get ready for my physics test", "-> quiz"), ("what are my IA steps this week?", "ia"),
                        ("remind me to revise physics at 8 tonight", "reminder"), ("start a revision session for physics", "study"), ("how long did I study today?", "study"),
                        ("what's due this week?", "-> pc (your school site)"), ("message Abbas on WhatsApp that my physics exam is on 5 May", "a message")):
        assert owner(brain, said).startswith(whose), said


def test_taking_it_back(tmp_path, monkeypatch):
    brain, _ = everything(tmp_path, monkeypatch)
    season = brain.exam_season
    season.now = lambda: NOW
    brain.instant("plan my exam season")
    brain.instant("physics on 5 May")
    brain.instant("I've done my physics revision")
    assert any(b["done"] for b in season.today())
    assert "back to do" in brain.instant("undo that").text and not any(b["done"] for b in season.today())
