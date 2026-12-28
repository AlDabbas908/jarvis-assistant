"""The diary he keeps (jarvis/diary.py)."""
import json
import types
from datetime import date, datetime, timedelta

import pytest

import together
from jarvis.convlog import ConversationLog
from jarvis.conversation import hidden, shown
from jarvis.deeds import Deed
from jarvis.diary import Diary, sound, when
from jarvis.shared import DiaryDays
from jarvis.week import Diary as Played
from jarvis.week import Week

NIGHT = datetime(2026, 12, 25, 23, 30)
TODAY = date(2026, 12, 25)


class Days:
    """A diary with a clock to move, a log to write in and a model that answers what it is told to."""

    def __init__(self, folder):
        self.time, self.prompts, self.answer = NIGHT, [], ["You worked on your economics essay.", "You beat Omar at padel."]
        self.log = ConversationLog(folder / "logs")
        now = lambda: self.time
        self.deeds = types.SimpleNamespace(items=[])
        self.brain = types.SimpleNamespace(log=self.log, memory=None, deeds=self.deeds, actions=None, trips=None)
        self.played = Played(now=now)
        self.brain.week = Week(self.brain, self.played, now=now)
        self.file = folder / "diary.json"
        self.diary = self.open()

    def open(self):
        return Diary(self.brain, self.file, now=lambda: self.time, ask=self.ask)

    def ask(self, prompt, output_schema=None):
        self.prompts.append(prompt)
        if isinstance(self.answer, Exception):
            raise self.answer
        return json.dumps({"lines": self.answer})

    def said(self, at: datetime, text: str, **more):
        path = self.log.folder / f"jarvis-{at.date()}.jsonl"
        path.parent.mkdir(exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": at.isoformat(), "event": "exchange", "source": "voice", "text": text, "reply": "Very good.", **more}) + "\n")

    def tell(self, text):
        said = self.diary.handle(text)
        return said and shown(said)


@pytest.fixture
def days(tmp_path):
    d = Days(tmp_path)
    d.said(datetime(2026, 12, 25, 17), "help me with my economics essay on tariffs")
    d.said(datetime(2026, 12, 25, 20), "I beat Omar at padel today")
    return d


def _written(days):
    """Every day there is to write, as the thread would."""
    done = []
    while (day := days.diary.due(99999)) and len(done) < 30:
        days.diary.write(day)
        done.append(day)
    return done


# ---------- writing ----------
def test_the_day_is_written_late_and_only_once_it_is_quiet(days):
    d = days.diary
    assert d.due(60) is None and d.due(3600) == TODAY
    days.time = datetime(2026, 12, 25, 21)
    assert d.due(3600) != TODAY
    days.time = NIGHT
    assert d.write(TODAY) and days.tell("read me my diary") == "Friday 25 December. You worked on your economics essay. You beat Omar at padel."
    assert "tariffs" in days.prompts[0] and "8 PM: I beat Omar" in days.prompts[0]


def test_a_day_that_went_on_is_written_again_and_one_that_did_not_is_left(days):
    days.diary.write(TODAY)
    days.time = datetime(2026, 12, 26, 9)
    assert days.diary.due(9999) == TODAY
    days.diary.write(TODAY)
    assert len(days.prompts) == 1  # nothing new, so no second call
    assert days.diary.due(9999) != TODAY

    days.time = datetime(2026, 12, 26, 23, 30)
    days.said(datetime(2026, 12, 26, 12), "I went to Petra with Sara")
    days.answer = ["You went to Petra with Sara."]
    days.diary.write(date(2026, 12, 26))
    days.said(datetime(2026, 12, 27, 1), "we just got home from the wedding")  # still the 26th
    days.time = datetime(2026, 12, 27, 9)
    days.diary.write(days.diary.due(9999))
    assert len(days.prompts) == 3 and "wedding" in days.prompts[-1]


def test_he_catches_up_and_empty_days_are_not_asked_about(days):
    days.said(datetime(2026, 12, 20, 12), "help me plan my physics IA on the beam")
    assert len(_written(days)) == 14 and len(days.prompts) == 2
    assert days.diary.due(99999) is None
    assert [d for d, _, _ in days.diary.days()] == [date(2026, 12, 20), TODAY]
    assert days.open().due(99999) is None  # and that is kept


def test_without_a_model_what_is_certain_is_written(days):
    days.played.kept["games"] = [{"game": "Rocket League", "start": "2026-12-25T18:00:00", "seconds": 3600}, {"game": "FIFA", "start": "2026-12-25T02:00:00", "seconds": 3600}]
    days.answer = OSError("offline")
    for _ in range(3):
        days.diary.write(TODAY)
        assert days.diary.due(9999) != TODAY  # not again at once
        days.time += timedelta(minutes=95)
    assert days.diary.kept[f"2026-12-25|{days.diary.me}"]["lines"] == ["You played Rocket League for 1 hour."]  # at 2 AM it was still the day before


def test_what_is_private_or_no_story_never_reaches_the_model(days):
    for text, more in (("my password is hunter two", {}), ("I have a doctor's appointment about my medication", {}), ("turn the volume up a bit", {"local": "quick_command"}),
                       ("paste the thing I copied from Lina", {"local": "copied"}), ("dear diary I am in love", {"local": "diary"}), ("check my Gmail now please", {"source": "schedule"})):
        days.said(datetime(2026, 12, 25, 19), text, **more)
    days.deeds.items = [Deed("2026-12-25T18:00:00", "sent an email to Omar about the surprise party", "a"), Deed("2026-12-25T18:00:00", "opened Spotify", "b", small=True)]
    days.diary.write(TODAY)
    p = days.prompts[0]
    assert "sent an email to Omar" in p
    assert not any(w in p for w in ("hunter", "medication", "volume up", "Lina", "in love", "Gmail", "surprise", "Spotify"))


def test_learning_switched_off_goes_for_the_diary(days):
    days.brain.memory = types.SimpleNamespace(paused=True)
    days.diary.write(TODAY)
    assert not days.prompts and not days.diary.days()


def test_the_calendar_is_only_what_was_planned_and_outlook_is_never_started(days):
    asked = []

    def events(start, end, launch=True):
        asked.append((start.hour, launch))
        return [{"subject": "Dinner with Sara", "start": datetime(2026, 12, 25, 19), "all_day": False}]
    days.brain.actions = types.SimpleNamespace(outlook=types.SimpleNamespace(events=events))
    days.diary.write(TODAY)
    assert asked == [(4, False)] and "7 PM: Dinner with Sara" in days.prompts[0]


@pytest.mark.parametrize("line, fine", [
    ("You worked on your economics essay for 2 hours.", True), ("You beat Omar at padel, and Omar's friend too.", True), ("You worked with Lina.", False),
    ("You worked for 3 hours.", False), ("You prayed at the mosque.", False), ("Omar won.", True), ("", False), ("You read https://example.com today.", False)])
def test_a_sentence_with_something_he_was_not_told_goes(line, fine):
    assert sound(line, "economics essay, 2 hours. beat omar at padel") is fine


def test_made_up_sentences_are_thrown_out(days):
    days.answer = ["You worked on your economics essay.", "Then you flew to Paris."]
    days.diary.write(TODAY)
    assert days.diary.days()[0][1] == ["You worked on your economics essay."]


def test_a_day_deleted_while_it_is_written_stays_deleted(days):
    def ask(prompt, output_schema=None):
        days.diary.leave_out(TODAY)
        return json.dumps({"lines": ["You worked on your economics essay."]})
    days.diary.ask = ask
    assert not days.diary.write(TODAY) and not days.diary.days() and days.diary.due(9999) != TODAY


# ---------- which day ----------
@pytest.mark.parametrize("said, first, last", [
    ("this time last year", "2025-12-25", "2025-12-25"), ("a year ago today", "2025-12-25", "2025-12-25"), ("on this day two years ago", "2024-12-25", "2024-12-25"), ("this day last month", "2026-11-25", "2026-11-25"),
    ("last year", "2025-01-01", "2025-12-31"), ("last month", "2026-11-01", "2026-11-30"), ("3 march", "2026-03-03", "2026-03-03"), ("on the 3rd of march 2024", "2024-03-03", "2024-03-03"),
    ("december 30th", "2025-12-30", "2025-12-30"), ("march 3rd last year", "2025-03-03", "2025-03-03"), ("in march", "2026-03-01", "2026-03-31"), ("in 2025", "2025-01-01", "2025-12-31"),
    ("yesterday", "2026-12-24", "2026-12-24"), ("last friday", "2026-12-18", "2026-12-18"), ("on tuesday", "2026-12-22", "2026-12-22"), ("two weeks ago", "2026-12-11", "2026-12-11"), ("last week", "2026-12-12", "2026-12-18")])
def test_when(said, first, last):
    assert tuple(map(str, when(said, TODAY)[:2])) == (first, last)


def test_what_is_no_day_gone_by():
    assert all(when(s, TODAY) is None for s in ("tomorrow", "31 february", "march 3rd 2027", "in 2027", "padel", "next year"))
    assert when("this time last year", date(2028, 2, 29))[0] == date(2027, 2, 28)
    assert when("this day last month", date(2026, 3, 31))[0] == date(2026, 2, 28)


# ---------- asking ----------
def _old(days):
    for day, line in (("2025-12-25", "You played padel with Omar."), ("2026-03-03", "You went to Petra."), ("2026-12-24", "You studied for 1 hour.")):
        days.diary.put(f"{day}|aa", {"lines": [line], "at": "x"})


def test_a_year_ago(days):
    _old(days)
    assert days.tell("What was I up to this time last year?") == "Thursday 25 December 2025. You played padel with Omar."
    assert days.diary.card["private"] and hidden(days.diary.card["text"]) != days.diary.card["text"]
    days.time = datetime(2026, 12, 27, 12)
    assert days.tell("This time last year, what was I doing?").startswith("I have nothing for Saturday 27 December 2025, but close to it there's Thursday 25 December 2025.")
    assert days.tell("what did I do on 3 March?") == "Tuesday 3 March. You went to Petra."
    assert days.tell("what was I doing on 4 March 2025?").startswith("That's before my time, sir. Your diary begins on Thursday 25 December 2025")
    assert days.tell("what did I do on 5 May?") == "There's nothing in your diary for Tuesday 5 May, sir."


def test_what_he_reads_is_kept_out_of_the_log(days):
    _old(days)
    assert "padel" not in hidden(days.diary.handle("what was I up to this time last year?"))


def test_other_questions_are_left_alone(days):
    _old(days)
    for text in ("what did I do last week?", "what was I doing last night?", "what's in my diary?", "what's in my diary tomorrow?", "what's in my diary for Tuesday?", "when did I last play chess?", "what happened on 3 March?",
                 "what did you do yesterday?", "what did I do last Monday?", "put the dentist in my diary for Friday", "add dentist to my diary at 4", "put in my diary that I have the dentist on Friday", "yes", "stop", "delete my diary entry about it"):
        assert days.tell(text) is None, text


def test_looking_for_something(days):
    _old(days)
    assert days.tell("what does my diary say about padel?").startswith("Thursday 25 December 2025, going by your diary.")
    assert days.tell("when did I last go to Petra?") is None or "3 March" in days.tell("when did I last go to Petra?")
    assert days.tell("when did I last play padel?").endswith("You played padel with Omar.")
    assert "can't find" in days.tell("what does my diary say about chess?")


def test_an_empty_diary_says_when_it_begins(days):
    assert days.tell("read me my diary") == "There's nothing in your diary yet, sir. I write a few lines each night."


# ---------- their own words, and taking things out ----------
def test_dear_diary(days):
    assert days.tell("Dear diary, we won the final") == "It's in your diary, sir."
    assert days.tell("write in my diary that today was a good day") == "It's in your diary, sir."
    days.diary.write(TODAY)
    assert days.tell("read me today's diary").endswith("And in your own words: We won the final. Today was a good day.")
    assert "won the final" not in days.prompts[0]


def test_deleting_asks_first_and_only_a_yes_does_it(days):
    _old(days)
    ask = "All 3 days of your diary can't be brought back, sir. Shall I delete them?"
    for other in ("no", "stop keeping my diary", "read me my diary", "what's the weather?"):
        assert days.tell("delete my diary") == ask
        days.tell(other)
        assert days.tell("yes") is None and len(days.diary.days()) == 3, other
    days.diary.set_off(False)
    days.tell("delete my diary")
    days.time += timedelta(minutes=2)
    assert days.tell("yes") is None  # too late
    assert days.tell("delete yesterday's diary") == "Your diary of Thursday 24 December can't be brought back, sir. Shall I delete it?"
    assert days.tell("yes").startswith("Done") and len(days.open().days()) == 2
    assert date(2026, 12, 24) not in _written(days)  # nor is it written again


def test_leaving_a_day_out_and_stopping(days):
    days.diary.write(TODAY)
    assert "today" in days.tell("leave today out of my diary") and not days.diary.days()
    days.time = datetime(2026, 12, 26, 12)
    assert TODAY not in _written(days)
    days.tell("stop keeping my diary")
    assert days.open().off and days.diary.due(99999) is None
    days.time = datetime(2026, 12, 29, 12)
    days.tell("start keeping my diary again")
    assert days.diary.due(99999) is None  # the days in between stay unwritten


def test_write_it_now(days):
    days.time = datetime(2026, 12, 25, 21)
    assert "in a minute" in days.tell("write my diary now")
    assert days.diary.due(5) == TODAY and days.diary.write(TODAY)
    days.time = datetime(2026, 12, 25, 22)
    days.said(datetime(2026, 12, 25, 21, 30), "I finished the whole economics essay")
    days.time = NIGHT + timedelta(hours=8)
    assert days.diary.due(9999) == TODAY  # and again once the day is over


def test_forgetting_reaches_it(days):
    days.diary.write(TODAY)
    days.diary.forget(lambda line: "padel" in line)
    assert days.diary.days()[0][1] == ["You worked on your economics essay."]
    days.time = datetime(2026, 12, 26, 12)
    assert TODAY not in _written(days)
    days.diary.forget_days(datetime(2026, 12, 25, 4), datetime(2026, 12, 26, 4))
    assert not days.diary.days()


def test_a_file_he_cannot_read_is_put_aside(days):
    days.file.write_text("{half", encoding="utf-8")
    assert not days.open().days() and [p.read_text(encoding="utf-8") for p in days.file.parent.glob("diary.json.*.bad")] == ["{half"]


# ---------- two computers ----------
def test_both_computers_write_and_a_delete_goes_for_both(days, tmp_path):
    (tmp_path / "mac").mkdir()
    mac = Days(tmp_path / "mac")
    mac.answer = ["You read about Petra on the Mac."]
    mac.said(datetime(2026, 12, 25, 10), "tell me all about Petra please")
    mac.answer = ["You read about Petra."]
    days.diary.write(TODAY), mac.diary.write(TODAY)
    here, there = DiaryDays(days.diary), DiaryDays(mac.diary)
    here.write(there.read()), there.write(here.read())
    assert here.read() == there.read() and len(days.diary.days()[0][1]) == 3
    gone = list(here.read())
    days.diary.remove(gone)
    there.write(dict.fromkeys(gone))
    assert not mac.diary.days() and TODAY not in _written(mac)


# ---------- with the rest of him ----------
def test_together(tmp_path, monkeypatch):
    brain, _ = together.everything(tmp_path, monkeypatch)
    today = brain.diary.today()
    brain.diary.put(f"{(today - timedelta(days=1)).isoformat()}|aa", {"lines": ["You went to Petra."], "at": "x"})
    assert "Petra" in together.owner(brain, "read me yesterday's diary")
    assert "Petra" not in str(list(brain.history))
    assert together.owner(brain, "delete my diary").startswith("diary:")
    assert together.owner(brain, "yes").startswith("diary: Done") and not brain.diary.days()


def test_a_line_of_their_own_can_be_undone(tmp_path, monkeypatch):
    brain, _ = together.everything(tmp_path, monkeypatch)
    with brain.deeds.request(new=True):
        brain.instant("dear diary, we won the final")
    assert brain.diary.own()
    with brain.deeds.request(new=True):
        said = brain.instant("undo that")
    assert "gone from your diary" in said.text and not brain.diary.own()


# ---------- what must not be lost, and must not come back ----------
def _linked(days, folder):
    """The part, with a shared memory that has no other computer in sight."""
    from jarvis.shared import Shared

    it = Shared(folder / "shared.json", folder / "sync", clock=lambda: 1000.0)
    it.link, it.parts = {"folder": "x", "other": "y", "name": "Mac"}, [DiaryDays(days.diary)]
    return it


def test_a_lost_file_is_given_back_and_not_taken_for_deleting(days, tmp_path):
    _old(days)
    here = _linked(days, tmp_path)
    here._look_here(1000.0)
    days.file.unlink()
    days.diary = Diary(days.brain, days.file, now=lambda: days.time, write=False)  # switched off in config.yaml too
    here.parts, here._first = [DiaryDays(days.diary)], True
    here._look_here(1001.0)
    assert len(days.diary.days()) == 3


def test_what_was_deleted_years_ago_stays_deleted(days, tmp_path):
    from jarvis.shared import Shared

    assert not Shared._over("diary", {"t": 0.0, "v": None, "by": "a"}, 1e9) and Shared._over("facts", {"t": 0.0, "v": None, "by": "a"}, 1e9)


def test_leaving_a_day_out_goes_for_both_computers(days, tmp_path):
    (tmp_path / "mac").mkdir()
    mac = Days(tmp_path / "mac")
    mac.said(datetime(2026, 12, 25, 10), "tell me all about Petra please")
    days.tell("leave today out of my diary")
    DiaryDays(mac.diary).write(DiaryDays(days.diary).read())
    assert TODAY not in _written(mac)


def test_taking_back_a_line_does_not_stop_the_other_from_writing(days):
    days.diary.take_in({"2026-12-25|own|1": {"lines": ["We won."], "at": "x"}})
    days.diary.take_in({"2026-12-25|own|1": None})
    assert days.diary.due(9999) == TODAY


def test_deleting_a_day_that_is_not_written_yet(days):
    days.said(datetime(2026, 12, 24, 12), "help me plan my physics IA on the beam")
    assert "now nothing will be" in days.tell("delete yesterday's diary")
    assert date(2026, 12, 24) not in _written(days)


def test_a_model_that_is_away_never_costs_an_entry(days):
    days.diary.write(TODAY)
    good = days.diary.days()
    days.said(datetime(2026, 12, 26, 1), "that was a long day with the essay")
    days.time, days.answer = datetime(2026, 12, 26, 9), OSError("limit")
    for _ in range(5):
        days.diary.write(TODAY)
        days.time += timedelta(days=1)
    assert days.diary.days() == good
    days.answer = ["You had a long day with the essay."]
    days.diary.write(TODAY)
    assert days.diary.days()[0][1] == ["You had a long day with the essay."]


def test_forgetting_today_while_it_is_written(days):
    def ask(prompt, output_schema=None):
        days.diary.forget_days(datetime(2026, 12, 25, 4), datetime(2026, 12, 26, 4))
        return json.dumps({"lines": ["You worked on your economics essay."]})
    days.diary.ask = ask
    assert not days.diary.write(TODAY) and not days.diary.days()


def test_the_calendar_keeps_what_is_the_calendars(days):
    _old(days)
    for text in ("put in my diary that my exam is on the 14th of January", "add to my diary that I have padel tonight", "write in my diary that I'm booked at 6", "show me my diary for Friday", "show me my diary for today"):
        assert days.tell(text) is None, text
    assert days.tell("write in my diary that we won tonight") == "It's in your diary, sir."
    assert days.tell("read me my diary from Thursday").startswith("Thursday 24 December.")


def test_health_in_the_calendar_or_a_deed_stays_out(days):
    days.deeds.items = [Deed("2026-12-25T18:00:00", "added Dentist to your calendar, Tuesday at 4 PM", "a"), Deed("2026-12-25T18:00:00", "added Padel to your calendar, Tuesday at 4 PM", "b")]
    days.diary.write(TODAY)
    assert "Dentist" not in days.prompts[0] and "Padel to your calendar, Tuesday at 4 PM (said on Friday 25 December)" in days.prompts[0]


def test_forget_everything_leaves_the_diary_as_he_says(tmp_path, monkeypatch):
    brain, _ = together.everything(tmp_path, monkeypatch)
    brain.memory.kept_too = " and your diary"
    today = brain.diary.today()
    for day in (today - timedelta(days=1), today - timedelta(days=400)):
        brain.diary.put(f"{day.isoformat()}|aa", {"lines": ["You played padel on Sunday."], "at": "x"})
    assert "your notes and your diary would stay" in together.owner(brain, "forget everything you know about me")
    together.owner(brain, "yes")
    assert not brain.memory.facts and len(brain.diary.days()) == 2


def test_forgetting_one_thing_leaves_the_old_years(tmp_path, monkeypatch):
    brain, _ = together.everything(tmp_path, monkeypatch)
    told = []
    brain.shared = types.SimpleNamespace(forgot=told.append, handle=lambda text: None)
    today = brain.diary.today()
    for day in (today - timedelta(days=1), today - timedelta(days=400)):
        brain.diary.put(f"{day.isoformat()}|aa", {"lines": ["You played padel on Sunday."], "at": "x"})
    together.owner(brain, "forget that I play padel on Sundays")
    assert [d for d, _, _ in brain.diary.days()] == [today - timedelta(days=400)] and told == ["diary"]


def test_two_damaged_diaries_are_both_put_aside(days):
    for contents in ("{first", "{second"):
        days.file.write_text(contents)
        days.open()
    assert {p.read_text() for p in days.file.parent.glob("diary.json.*.bad")} == {"{first", "{second"}


def test_a_yes_after_another_request_cannot_delete_the_diary(tmp_path, monkeypatch):
    brain, _ = together.everything(tmp_path, monkeypatch)
    brain.diary.put(f"{brain.diary.today()}|aa", {"lines": ["You won the match."], "at": "x"})
    assert "Shall I delete" in together.owner(brain, "delete my diary")
    assert together.owner(brain, "what have you learned from my changes?").startswith("taste:")
    brain.instant("yes")
    assert brain.diary.days()


def test_send_it_cannot_delete_entries(days):
    _old(days)
    days.tell("delete my diary")
    days.tell("send it")
    assert len(days.diary.days()) == 3


def test_no_diary_approval_after_lock(tmp_path, monkeypatch):
    brain, _ = together.everything(tmp_path, monkeypatch)
    brain.diary.put(f"{brain.diary.today()}|aa", {"lines": ["A walk."], "at": "x"})
    assert "Shall I delete" in together.owner(brain, "delete my diary")
    monkeypatch.setattr(brain.actions, "_locked", lambda: True)
    brain.instant("yes")
    assert brain.diary.days()
