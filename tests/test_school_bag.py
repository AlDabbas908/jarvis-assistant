"""What to pack for school (school_bag.py)."""
from datetime import date, datetime, time, timedelta

import pytest

import together
from jarvis.school_bag import SchoolBag

EVENING = datetime(2026, 12, 22, 18)  # a Tuesday
WEEK = {6: ["Maths", "Physics", "PE"], 0: ["Economics"], 1: ["Maths"], 2: ["English", "Maths"], 3: ["Arabic B"]}


class Timetable:
    connected = True

    def __init__(self, week=WEEK, lately=True):
        self.week, self.lately, self.asked = week, lately, 0

    def refresh_soon(self):
        pass

    def lessons_lately(self, day):
        return self.lessons(day) if self.lately else None

    def lessons(self, day):
        self.asked += 1
        at = datetime.combine(day, time(8))
        return [{"subject": s, "start": at, "end": at.replace(hour=9)} for s in self.week.get(day.weekday(), [])]


def bag(now=EVENING, toddle=None, file=None, *said):
    b = SchoolBag(toddle or Timetable(), file, now=lambda: now, wait=0.2)
    for s in said:
        assert b.handle(s), s
    return b


FULL = ("I need to bring my calculator for maths", "I need my PE kit on Sundays", "for physics I need my lab coat", "I always need my laptop charger every day")


def test_what_goes_with_tomorrows_lessons():
    b = bag(EVENING, None, None, *FULL)
    assert b.handle("What do I need for school tomorrow?") == "Tomorrow, sir: your calculator for Maths and your laptop charger."
    assert b.card["title"] == "In your bag tomorrow" and "- Calculator, for Maths" in b.card["text"] and "Lessons: English, Maths" in b.card["text"]
    assert b.handle("what should I put in my bag for Sunday") == "On Sunday, sir: your calculator for Maths, your lab coat for Physics, your PE kit and your laptop charger."


@pytest.mark.parametrize("said", ["what do I need to bring to school tomorrow", "What should I take to school?", "what do I need to pack for tomorrow?", "help me pack my bag", "what's in my school bag?", "what goes in my bag tomorrow",
                                  "Hey Jarvis, what do I need tomorrow?".removeprefix("Hey "), "what do I have to bring tomorrow"])
def test_ways_of_asking(said):
    assert "calculator" in bag(EVENING, None, None, *FULL).handle(said)


@pytest.mark.parametrize("said, what, when", [
    ("I need my calculator for maths", "calculator", "for Maths"), ("Remember that I need to bring my lab coat for chemistry lessons", "lab coat", "for Chemistry"), ("I need my trainers for P.E.", "trainers", "for PE"),
    ("I have to bring my racket on Mondays", "racket", "on Mondays"), ("I need to bring a cake on Friday", "cake", "for Friday"), ("put the poster board in my bag for tomorrow", "poster board", "for tomorrow"),
    ("put my charger in my bag", "charger", "for tomorrow"), ("I need to take my sketchbook to school every Monday", "sketchbook", "on Mondays"), ("add my hoodie to my bag every day", "hoodie", "every day")])
def test_ways_of_telling(said, what, when):
    b = bag()
    assert b.handle(said) == f"Noted, sir: your {what} {when}."
    assert [v["what"] for v in b.items.values()] == [what]


@pytest.mark.parametrize("said", [
    "I need help for maths", "I need my notes for physics", "I need a new laptop for tomorrow", "I need to take my medicine every day", "I need to bring my sister to school tomorrow", "I need to have a meeting tomorrow",
    "I always need coffee on Sundays", "what should I pack?", "what do I need to do for tomorrow", "what do I need for maths", "what do I need to know for physics", "I need to pack up tomorrow", "pack my bags for Petra", "I need a 7 in maths",
    "I need to take a break tomorrow", "I don't need help for maths", "add milk to my shopping list", "what's in my inbox", "I need to bring up my grade for maths", "take the bins out", "what do I have tomorrow"])
def test_what_is_not_about_it(said):
    b = bag()
    assert b.handle(said) is None and not b.items


def test_several_at_once_and_taking_one_out():
    b = bag(EVENING, None, None, "I need my lab coat and goggles for physics")
    assert len(b.items) == 2
    assert b.handle("I don't need my goggles for physics any more").startswith("Your goggles are off your list")
    assert b.handle("take the lab coat out of my bag").startswith("Your lab coat is off") and not b.items
    assert b.handle("take the lab coat out of my bag") == "I didn't have your lab coat down for your bag, sir."
    b.handle(FULL[0])
    assert "undo that" in b.handle("clear my school bag list") and not b.items


def test_which_day_without_one_named():
    ask = lambda now: bag(now, None, None, *FULL).handle("what's in my bag?")
    assert ask(datetime(2026, 12, 23, 7)).startswith("Today, sir")
    assert ask(datetime(2026, 12, 23, 12)).startswith("Tomorrow, sir")
    assert ask(datetime(2026, 12, 24, 18)).startswith("On Sunday, sir")  # Friday and Saturday are off


def test_a_day_without_lessons():
    b = bag(EVENING, None, None, *FULL)
    assert b.handle("what do I need for school on Friday") == "You have no lessons on Friday, sir, and nothing to bring."
    b.handle("I need to bring a cake on Friday")
    assert b.handle("what do I need for school on Friday") == "On Friday, sir: your cake."


def test_nothing_told_yet():
    said = bag().handle("what do I need for school tomorrow?")
    assert said.startswith("You have English and Maths tomorrow, sir, but you haven't told me") and "for maths" in said


def test_without_the_timetable():
    t = Timetable(lately=False)
    t.lessons = lambda day: (_ for _ in ()).throw(OSError("offline"))
    b = bag(EVENING, t, None, *FULL)
    assert b.handle("what do I need for school tomorrow?") == "Tomorrow, sir: your laptop charger. I can't see your timetable just now, so that leaves out what goes with a lesson."
    t.connected = False
    assert "can't see your timetable" in b.handle("what's in my bag?")


def test_it_is_kept_and_old_days_go(tmp_path):
    file = tmp_path / "bag.json"
    bag(EVENING, None, file, *FULL, "put my poster in my bag for tomorrow")
    assert len(bag(EVENING, None, file).items) == 5
    later = bag(datetime(2026, 12, 27, 18), None, file, "I need my ruler for maths")
    assert not any(v["on"] for v in later.items.values())
    file.write_text('{"items": {"x": {"what": "a"}, "y": 3, "z": {"what": "b", "weekday": 9}}}')
    assert list(bag(EVENING, None, file).items) == ["x"]


def test_the_timetable_of_the_last_days_is_used_without_asking_toddle():
    from jarvis.toddle import Toddle

    t = Toddle.__new__(Toddle)
    now = datetime.now()
    lesson = {"date": now.date().isoformat(), "start": "08:00", "end": "08:45", "period": "1", "course": "Mathematics", "room": ""}
    t._data = {"at": now.timestamp(), "lessons": [lesson]}
    assert [x["start"].hour for x in t.lessons_lately(now.date())] == [8]
    assert t.lessons_lately(date(2030, 1, 1)) is None  # further off than was read
    t._data["at"] -= 80 * 3600
    assert t.lessons_lately(now.date()) is None


def test_in_the_briefings():
    import test_briefing

    b = bag(EVENING, None, None, "I need my calculator for chemistry", "I need my hoodie every day")
    day = test_briefing.NOW
    lessons = [{"subject": "Chemistry", "start": day.replace(hour=23, minute=0), "end": day.replace(hour=23, minute=40), "room": "", "period": "1"}]
    assert b.to_pack(day.date(), lessons) == "your calculator and your hoodie" and b.to_pack(day.date(), []) == ""
    morning = test_briefing.briefing(school=test_briefing.School(lessons=lessons))
    assert "Take " not in morning.give()[0]
    morning.bag = b
    assert "Take your calculator and your hoodie." in morning.give()[0]
    morning.now = lambda: day.replace(hour=23, minute=10)
    assert "Take " not in morning.give("today")[0]  # he is there already
    lessons[0] = {**lessons[0], "start": day.replace(hour=8) + timedelta(days=1), "end": day.replace(hour=9) + timedelta(days=1)}
    morning.now = lambda: day.replace(hour=22)
    assert "Pack your calculator and your hoodie." in morning.give("wrap up")[0]


def test_undo_and_the_other_computer(tmp_path, monkeypatch):
    brain, _ = together.everything(tmp_path, monkeypatch)
    say = lambda s: brain.instant(s).text
    assert say("I need to bring my calculator for maths").startswith("Noted")
    assert "calculator" in say("undo that") and not brain.bag.items
    say("I need to bring my calculator for maths")
    say("take the calculator out of my bag")
    assert "back in the bag" in say("undo that") and len(brain.bag.items) == 1
    assert "calculator" in say("what did you do today?")
    other = bag()
    other.take_in(brain.bag.shareable())
    assert other.items == brain.bag.items


def test_a_trip_that_starts_that_day_comes_first(tmp_path, monkeypatch):
    brain, _ = together.everything(tmp_path, monkeypatch)
    brain.bag.now = brain.trips.now
    brain.instant("I'm going to Petra tomorrow")
    r = brain.instant("what should I pack for tomorrow?")
    assert r is None or r.details["local"] != "school_bag"
    assert brain.instant("what do I need for school tomorrow?").details["local"] == "school_bag"


def test_next_tuesday_said_on_a_tuesday():
    from jarvis.toddle import day_named

    today = EVENING.date()
    assert [(day_named(s, today) - today).days for s in ("next Tuesday", "Tuesday", "this tuesday", "next wednesday", "today")] == [7, 0, 0, 1, 0]
