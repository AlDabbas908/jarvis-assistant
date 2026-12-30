"""No wall-clock sleeps, device interaction or accounts. All times come from the test."""
import time
from datetime import date, datetime, timedelta

import pytest

from jarvis import clock
from jarvis.reminders import Reminders
from jarvis.shared import Once


@pytest.fixture
def zone(monkeypatch):
    """Only this worker changes zone. Put the process setting back even on failure."""
    with monkeypatch.context() as patch:
        def change(name):
            patch.setenv("TZ", name)
            time.tzset()

        change("Europe/London")
        yield change
    time.tzset()


def test_the_flight_moves_the_clock_but_not_a_wait(zone, tmp_path):
    now = datetime(2027, 1, 1, 0, 30)
    path = tmp_path / "bells"
    r = Reminders(path, now=lambda: now)
    assert "1 January" in r.handle("wake me at 7 tomorrow")
    r.handle("set a timer for two hours")
    r.handle("remind me in two hours to stretch")
    r.handle("wake me up in two hours")
    there = Once(r).read()
    zone("Asia/Amman")
    now = datetime(2027, 1, 1, 5, 29)
    home = Reminders(path, now=lambda: now)
    other = Reminders(now=lambda: now)
    Once(other).write(there)
    for bells in (home, other):
        assert not bells.take_due()
        assert "1 minute left" in bells.handle("how long left on my timer")
    now += timedelta(minutes=1)
    for bells in (home, other):
        assert sorted(b.kind for b in bells.take_due()) == ["alarm", "reminder", "timer"]
        assert [b.at for b in bells.coming()] == [datetime(2027, 1, 1, 7)]


@pytest.mark.parametrize("start,end", [
    (datetime(2027, 3, 28, 0, 50), datetime(2027, 3, 28, 2, 10)),
    (datetime(2027, 10, 31, 1, 50), datetime(2027, 10, 31, 1, 10, fold=1)),
])
def test_waits_ring_after_real_minutes_even_in_the_same_hour_twice(zone, start, end):
    now = start
    r = Reminders(now=lambda: now)
    r.handle("remind me in twenty minutes to stretch")
    r.handle("wake me up in twenty minutes")
    r.handle("set a timer for fifteen minutes")
    assert "20 minutes left" in r.handle("add five minutes")
    r.add_at("", "toast", "timer", 1200)
    r.snooze(r.items[0], timedelta(minutes=20))
    assert not r.take_due()
    now = datetime.fromtimestamp(end.timestamp() - 60)
    assert not r.take_due()
    now = end
    due = r.take_due()
    assert len(due) == 5 and all(b.at.timestamp() == now.timestamp() for b in due)
    assert not r.take_due()
    assert all("away" not in r.announcement(b) for b in due)


def test_local_bells_sleep_and_the_month_end(zone):
    now = datetime(2027, 1, 31, 22, 10)
    r = Reminders(now=lambda: now)
    r.handle("remind me on the 31st to stretch")
    r.handle("wake me on 29 February at 7")
    assert [x.at for x in r.coming()] == [datetime(2027, 3, 31, 9), datetime(2028, 2, 29, 7)]
    now = datetime(2027, 4, 1, 8)
    missed, = r.take_due()
    assert missed.at.date() == date(2027, 3, 31)
    assert "yesterday at 9 AM" in r.announcement(missed)
    assert not r.take_due()
    assert clock.next_date(date(2097, 1, 1), 29, 2) == date(2104, 2, 29)


def test_weekly_alarm_after_sleep_travel_and_a_restart(zone, tmp_path):
    from jarvis.repeats import Repeats

    now = datetime(2026, 12, 24, 22)
    path = tmp_path / "jobs"
    r = Repeats(path, now=lambda: now)
    r.handle("wake me every Friday at 7")
    zone("America/New_York")
    now = datetime(2027, 1, 1, 7, 1)
    r = Repeats(path, now=lambda: now)
    heard = []
    r.say = lambda text, alarm: heard.append(alarm)
    r.step()
    assert heard == [True]
    now = now.replace(hour=6)
    r.step()
    now = now.replace(hour=7)
    r.step()
    assert heard == [True] and r.items[0].at == datetime(2027, 1, 8, 7)


@pytest.mark.parametrize("month,day,hour,minute", [(3, 28, 2, 0), (10, 31, 1, 30)])
def test_daily_alarm_in_a_gap_or_fold(zone, month, day, hour, minute):
    from jarvis.repeats import Repeats

    now = datetime(2027, month, day)
    r = Repeats(now=lambda: now)
    heard = []
    r.say = lambda text, alarm: heard.append((text, alarm))
    r.handle("wake me every day at 1:30 AM")
    at = now.replace(hour=hour, minute=minute)
    assert r.coming()[0].at == at
    now = datetime.fromtimestamp(at.timestamp() - 1)
    r.step()
    assert not heard
    now = at
    r.step()
    now = at.replace(fold=1)
    r.step()
    assert len(heard) == 1 and heard[0][1]
    assert r.items[0].at == at.replace(hour=1, minute=30) + timedelta(days=1)


def test_midnight_means_the_end_of_friday(zone):
    from jarvis.repeats import Repeats

    now = datetime(2027, 1, 1, 23, 58)
    r = Repeats(now=lambda: now)
    heard = []
    r.remind = heard.append
    r.handle("remind me every Friday at midnight to stretch")
    now += timedelta(minutes=1)
    r.step()
    assert not heard
    now += timedelta(minutes=1)
    r.step()
    assert len(heard) == 1 and r.items[0].at == datetime(2027, 1, 9)


def test_intervals_keep_their_phase_and_habits_keep_local_hours(zone, tmp_path):
    from jarvis.habits import Habits
    from jarvis.repeats import Repeats

    now = datetime(2027, 1, 1, 8, 15, 51)
    r = Repeats(now=lambda: now)
    r.handle("remind me every two hours to stretch")
    heard = []
    r.remind = heard.append
    h = Habits(r, tmp_path / "habits", now=lambda: now)
    h._use("app:music", now, "Music", "app")
    zone("Asia/Amman")
    now = datetime(2027, 1, 1, 13, 15, 50)
    r.step()
    assert not heard
    now += timedelta(seconds=5)
    r.step()
    assert len(heard) == 1 and r.items[0].at == datetime(2027, 1, 1, 15, 15, 51)
    h._use("app:music", now, "Music", "app")
    h._save()
    times = Habits(r, h.path, now=lambda: now).things["app:music"]["at"]
    assert [datetime.fromisoformat(t).hour for t in times] == [8, 13]


def test_send_later_is_confirmed_and_a_missed_wait_needs_a_new_yes(zone, tmp_path):
    from test_later import Desk

    d = Desk(tmp_path, known="- Nila Vale: 0795550142\n")
    d.t = datetime(2027, 10, 31, 1, 50)
    d.start()
    question = d.tell("In twenty minutes, message Nila on WhatsApp that the gate is open")
    assert "31 October" in question and "Shall I send it then?" in question
    assert not d.sent and not d.later.items
    d.tell("yes")
    assert d.later.items[0].at == datetime(2027, 10, 31, 1, 10)
    assert d.later.items[0].at.fold == 1
    d.t = datetime(2027, 10, 31, 1, 9, fold=1)
    d.later.step()
    assert not d.sent and not d.said
    zone("Asia/Amman")
    d.t = datetime(2027, 10, 31, 4, 11)
    d.later.step()
    assert not d.sent and d.said[-1].endswith("Shall I send it now?")
    assert d.runner.pending
    d.tell("no")
    assert not d.sent


def test_the_new_year_in_one_night(zone, monkeypatch):
    from test_common_tasks import Event, calendar
    from test_briefing import Outlook, event
    from jarvis.actions import diary
    from jarvis.briefing import Briefing
    from jarvis.later import read_when
    from jarvis.reckon import answer
    from jarvis.run_out import RunOut

    now = datetime(2026, 12, 31, 23, 59)
    monkeypatch.setattr(clock, "now", lambda: now)
    assert answer("How many days until New Year?") == "One day, sir."
    assert answer("How long until midnight?") == "1 minute, sir."
    assert read_when("tomorrow at 7", now) == datetime(2027, 1, 1, 7)
    now = datetime(2027, 1, 1, 1)
    start = now.replace(hour=9)
    assert "1st of January" in answer("What's tomorrow's date?")
    assert diary.asked("When am I free tomorrow?", now).target == "2027-01-01"
    office = calendar(Event("Flight", start))
    assert "1 January" in office.calendar("tomorrow") and "Flight" in office.calendar("tomorrow")
    b = Briefing(include=["calendar"], outlook=Outlook([event("Flight", start)]), now=lambda: now)
    line, _, card = b.give("tomorrow")
    assert "1 January" in line and "Flight" in line and card["title"] == "Friday 1 January"
    dates = RunOut(now=lambda: now)
    assert "1 January" in dates.handle("My trip form is due tomorrow")
    assert read_when("tomorrow at 7", now) == now.replace(hour=7)
    assert read_when("tomorrow at 12:30 AM", now) == datetime(2027, 1, 2, 0, 30)
    now = now.replace(hour=5)
    assert read_when("tomorrow at 7", now) == datetime(2027, 1, 2, 7)
    assert "2nd of January" in answer("What's tomorrow's date?")


def test_expiry_and_countdowns_use_calendar_days(zone):
    from jarvis.reckon import answer
    from jarvis.run_out import later, the_day

    today = date(2025, 3, 1)
    assert the_day("29 February", today) == (date(2028, 2, 29), False)
    assert the_day("29 February 2027", today) is None
    assert the_day("the 31st", date(2027, 4, 1)) == (date(2027, 5, 31), False)
    assert later(date(2028, 2, 29), 12) == date(2029, 2, 28)
    assert answer("How many days until 29 February?", now=datetime(2028, 2, 28, 23, 59)) == "One day, sir."
    assert answer("How long until 3 AM?", now=datetime(2027, 3, 28)) == "2 hours, sir."
    assert answer("How long until 3 AM?", now=datetime(2027, 10, 31)) == "4 hours, sir."


def test_a_cached_appointment_keeps_its_moment_and_an_all_day_entry_keeps_its_date(zone, tmp_path):
    from test_headsup import Calendar, event
    from jarvis.briefing import Briefing, _fit
    from jarvis.headsup import HeadsUp

    now = datetime(2027, 1, 1, 6)
    at = now.replace(hour=8)
    rows = [event("Boarding", at), event("Holiday", now.replace(hour=0), all_day=True, end=datetime(2027, 1, 2))]
    h = HeadsUp(Calendar(*rows), path=tmp_path / "events", now=lambda: now)
    assert not h.event_line()
    b = Briefing(now=lambda: now)
    b._keep("calendar", rows)
    zone("America/New_York")
    now = datetime(2027, 1, 1, 2, 51)
    found = _fit("calendar", b._kept["calendar"][0], now, now.date(), now)
    assert found[0]["start"] == now.replace(hour=3, minute=0)
    assert h.events[1]["start"] == datetime(2027, 1, 1)
    h = HeadsUp(path=h.path, now=lambda: now)
    assert "Boarding starts in 9 minutes" in h.event_line()
    zone("Europe/London")
    now = now.replace(hour=7)
    assert not h.event_line()


def test_calendar_elapsed_minutes_in_the_repeated_hour(zone):
    from types import SimpleNamespace
    from test_mac import EKEvent
    from jarvis.actions.diary import found_said, new_start
    from jarvis.mac.calendar import _Event

    start = datetime(2027, 10, 31, 1, 50)
    end = datetime(2027, 10, 31, 1, 10, fold=1)
    event = _Event(SimpleNamespace(date=lambda when: when), EKEvent("Flight", start))
    event.Duration = 20
    assert event.End.timestamp() == end.timestamp() and event.Duration == 20
    assert new_start("+20", start, start).timestamp() == end.timestamp()
    assert new_start("2027-10-31T01:10Z", start, start).timestamp() == end.timestamp()
    found = [{"start": end, "end": end.replace(minute=50), "subject": "Flight", "location": "", "all_day": False}]
    assert "20 minutes from now" in found_said(found, start, how_long=True)


def test_the_clock_does_not_take_over_other_requests(tmp_path, monkeypatch):
    from together import CLOCK_NEIGHBOURS, everything, owner

    b, _ = everything(tmp_path, monkeypatch)
    for phrase, expected in CLOCK_NEIGHBOURS:
        got = owner(b, phrase)
        assert got.startswith(expected), (phrase, got)


def test_skipping_over_a_local_send_time_on_landing_needs_a_fresh_yes(zone, tmp_path):
    from test_later import Desk

    d = Desk(tmp_path, known="- Nila Vale: 0795550142\n")
    d.t = datetime(2027, 1, 1, 8)
    d.start()
    d.set("Message Nila on WhatsApp at 11 AM that the gate is open")
    zone("Asia/Amman")
    d.t = datetime(2027, 1, 1, 11, 0, 15)
    d.later.step()
    assert not d.sent and d.said[-1].endswith("Shall I send it now?")
    assert d.runner.pending


def test_setting_a_new_alarm_in_the_second_hour(zone, tmp_path):
    from jarvis.later import read_when

    now = datetime(2027, 10, 31, 1, 10, fold=1)
    at = now.replace(minute=30)
    r = Reminders(tmp_path / "bells", now=lambda: now)
    r.handle("wake me at 1:30 AM")
    assert read_when("at 1:30 AM", now).timestamp() == at.timestamp()
    r = Reminders(r.path, now=lambda: now)
    assert r.items[0].at.timestamp() == at.timestamp()
    assert not r.take_due()
    now = at
    assert len(r.take_due()) == 1


def test_monthly_repeat_returns_to_the_31st_after_february(zone):
    from jarvis.schedule import following, read

    now = datetime(2028, 1, 1)
    rule = read("on the 31st of every month at 9 am", now)
    for month, day in [(1, 31), (2, 29), (3, 31), (4, 30), (5, 31)]:
        now = following(rule, now)
        assert now == datetime(2028, month, day, 9)


def test_backup_keeps_a_fixed_wait_private_across_travel_and_snooze(zone, tmp_path):
    from jarvis import backup_data, backup_restore
    from jarvis.conversation import hidden
    from test_self_backup import computer

    now = datetime(2031, 2, 3, 10)
    a, b = computer(tmp_path / "one"), computer(tmp_path / "two")
    a.reminders.now = b.reminders.now = lambda: now
    a.reminders.handle("Remind me in two hours to bring the lantern")
    saved = backup_data.collect(a, now)
    zone("Asia/Amman")
    now = datetime(2031, 2, 3, 13)
    _, safe = backup_data.inspect(b, saved)
    backup_restore.apply(backup_restore.plan(b, safe))
    r, = b.reminders.items
    assert r.at == datetime(2031, 2, 3, 15) and r.restored
    assert "lantern" not in hidden(b.reminders.handle("List my reminders"))
    b.reminders.snooze(r)
    assert all(item.restored and item.instant for item in b.reminders.items)
    assert "lantern" not in b.reminders.about()


def test_travel_never_gives_a_whatsapp_chat_more_time(zone):
    from types import SimpleNamespace
    from jarvis.hands_free import HandsFree

    now = datetime(2027, 1, 1, 10)
    h = SimpleNamespace(now=lambda: now)
    until = HandsFree._until(h, "for two hours")
    person = HandsFree._new("Nila Vale", "123@lid", "Jarvis", now, until)
    h.people = [person]
    assert HandsFree._on(h, person)
    zone("Asia/Amman")
    now = datetime(2027, 1, 1, 13)
    assert not HandsFree._on(h, person)  # past the original local limit
    zone("America/New_York")
    now = datetime(2027, 1, 1, 7)
    assert not HandsFree._on(h, person)  # noon back home
    person["until"] = "2027-01-01T07:00:00"
    assert not HandsFree._on(h, person)  # legacy local limit


def test_private_wait_in_the_repeated_hour_stays_local_on_restart_and_snooze(zone, tmp_path):
    from jarvis.reminders import parse

    now = datetime(2027, 10, 31, 1, 50)
    path = tmp_path / "bells"
    bells = Reminders(path, now=lambda: now)
    wait = parse("set a lantern timer for twenty minutes", now)
    wait.private = True
    bells.add(wait)
    again = Reminders(path, now=lambda: now)
    item, = again.items
    assert item.at.fold == 1 and clock.elapsed(item.at, now) == timedelta(minutes=20)
    again.snooze(item)
    assert all(r.private and r.instant for r in again.items)
    assert not Once(again).read() and not again.about() and not again.once("timer")


def test_a_private_wait_stays_private_through_the_repeated_hour_and_restart(zone, tmp_path):
    from jarvis.reminders import parse

    now = datetime(2027, 10, 31, 1, 50)
    bells = Reminders(tmp_path / "bells", now=lambda: now)
    r = parse("remind me in twenty minutes to call Nila", now)
    r.private = True  # as in OffRecord._private
    bells._set(r, now)
    reloaded = Reminders(bells.path, now=lambda: now)
    assert not reloaded.coming() and not Once(reloaded).read()
    now = datetime(2027, 10, 31, 1, 10, fold=1)
    due, = reloaded.take_due()
    assert due.private and "Nila" in due.what


def test_undo_several_keeps_a_live_timer_during_the_repeated_hour(zone):
    from dataclasses import asdict
    from jarvis.deeds import Deed, Deeds

    now = datetime(2027, 10, 31, 1, 50)
    bells = Reminders(now=lambda: now)
    bells.handle("set a timer for twenty minutes")
    deeds = Deeds(None, now=lambda: now)
    timer = Deed(now.isoformat(), "set a timer", "one",
                 {"do": "reminders", "off": [asdict(bells.items[0])], "on": []})
    assert not deeds._over(timer)
    now = datetime(2027, 10, 31, 1, 10, fold=1)
    assert deeds._over(timer)
