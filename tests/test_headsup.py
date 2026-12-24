"""Heads-ups before events and deadlines: said at the right time, once, and not when they'd be a nuisance."""
import sys
import time
import types
from datetime import datetime, timedelta

import pytest

from jarvis import headsup, main as jmain
from jarvis.actions.outlook import Outlook
from jarvis.brain import Brain
from jarvis.config import Config, load_config
from jarvis.headsup import HeadsUp, make_headsup

from test_actions import runner
from test_convlog import Ask, Speaker

CFG = load_config()
NOON = datetime(2026, 12, 22, 12, 0)  # a Tuesday
EVENING = NOON.replace(hour=19)


class Clock:
    def __init__(self, at): self.at = at
    def __call__(self): return self.at
    def go(self, **kw): self.at += timedelta(**kw)


class Calendar:
    def __init__(self, *events, is_open=True, can_start=False):
        self.all, self.is_open, self.can_start, self.reads, self.starts = list(events), is_open, can_start, 0, 0
    def events(self, start, end, launch=True):
        self.reads += 1
        if launch and not self.is_open:
            self.starts += 1
            self.is_open = self.can_start
        return [dict(e) for e in self.all if e["start"] < end and e["end"] > start] if self.is_open else None


def event(subject, start, **kw):
    return {"id": subject, "subject": subject, "start": start, "end": start + timedelta(hours=1), "location": "",
            "all_day": False, **kw}


def work(title, due, subject="Chemistry", **kw):
    return {"id": title, "title": title, "subject": subject, "due": due, "overdue": False, **kw}


def school(*items, clock=None, **kw):
    clock, items = clock or Clock(EVENING), list(items)
    return HeadsUp(due_items=lambda: list(items), now=clock, **kw), clock, items


# ---------- events ----------
def test_event_is_mentioned_once_ten_minutes_before():
    clock = Clock(NOON)
    h = HeadsUp(Calendar(event("Padel", NOON + timedelta(minutes=30), location="Abdoun courts")), now=clock)
    said = []
    for _ in range(120):
        said.append((clock(), h.event_line()))
        clock.go(seconds=20)
    [(at, line)] = [s for s in said if s[1]]
    assert at == NOON + timedelta(minutes=20)
    assert line == "A heads-up, sir: Padel at Abdoun courts starts in 10 minutes."


def test_started_late_says_the_real_time_and_skips_what_has_begun():
    h = HeadsUp(Calendar(event("Padel", NOON + timedelta(minutes=4)), event("Over", NOON - timedelta(minutes=1))), now=Clock(NOON))
    assert h.event_line() == "A heads-up, sir: Padel starts in 4 minutes."


@pytest.mark.parametrize("kw", [{"all_day": True}, {"subject": "Canceled: Padel"}])
def test_events_not_worth_mentioning(kw):
    h = HeadsUp(Calendar(event(**{"subject": "X", "start": NOON + timedelta(minutes=8), **kw})), now=Clock(NOON))
    assert h.event_line() is None


def test_moved_event_is_mentioned_at_its_new_time():
    clock, padel = Clock(NOON), event("Padel", NOON + timedelta(minutes=5))
    h = HeadsUp(Calendar(padel), now=clock)
    assert h.event_line()
    padel.update(start=NOON + timedelta(hours=2), end=NOON + timedelta(hours=3))
    clock.go(minutes=60)
    assert h.event_line() is None
    clock.go(minutes=52)
    assert "Padel starts in 8 minutes" in h.event_line()


def test_two_at_once_and_links_are_not_read_out():
    at = NOON + timedelta(minutes=10)
    h = HeadsUp(Calendar(event("Maths", at, location="https://zoom.us/j/1"), event("Call", at, location="Microsoft Teams Meeting")),
                now=Clock(NOON))
    assert h.event_line() == "A heads-up, sir: Maths and Call on Teams start in 10 minutes."


def test_remembers_the_calendar_when_outlook_closes_but_not_for_ever(tmp_path):
    clock, cal = Clock(NOON), Calendar(event("Padel", NOON + timedelta(hours=3)), event("Gym", NOON + timedelta(hours=30)))
    HeadsUp(cal, path=tmp_path / "h.json", now=clock).event_line()
    cal.is_open = False
    h = HeadsUp(cal, path=tmp_path / "h.json", now=clock)  # restarted, too
    clock.go(hours=2, minutes=55)
    assert "Padel" in h.event_line()
    assert HeadsUp(cal, path=tmp_path / "h.json", now=clock).event_line() is None  # already said
    clock.go(hours=27)
    assert h.event_line() is None


def test_one_just_added_or_moved_is_no_news():
    clock, cal = Clock(NOON), Calendar(event("Padel", NOON + timedelta(hours=5)))
    h = HeadsUp(cal, now=clock)
    h.event_line()
    clock.go(minutes=4)
    cal.all.append(event("Dentist", clock() + timedelta(minutes=8)))
    cal.all[0].update(start=clock() + timedelta(minutes=9), end=clock() + timedelta(hours=1))
    for _ in range(12):
        assert h.event_line() is None
        clock.go(minutes=1)


def test_starts_outlook_in_the_background_only_when_needed(monkeypatch):
    state, clock = {"hold": True}, Clock(NOON)
    cal = Calendar(event("Padel", NOON + timedelta(minutes=30)), is_open=False, can_start=True)
    h = HeadsUp(cal, now=clock, hold=lambda: state["hold"])
    h.event_line()
    assert cal.starts == 0  # not during a game
    state["hold"] = False
    monkeypatch.setattr(headsup, "_new_outlook", lambda: True)
    clock.go(minutes=4); h.event_line()
    assert cal.starts == 0  # that would open the new Outlook's window
    monkeypatch.setattr(headsup, "_new_outlook", lambda: False)
    clock.go(minutes=17); line = h.event_line()
    assert cal.starts == 1 and "Padel starts in 9 minutes" in line
    cal.is_open = False
    clock.go(hours=3); h.event_line()
    assert cal.starts == 1
    clock.go(hours=2); h.event_line()
    assert cal.starts == 2


def test_outlook_trouble_is_quiet_and_not_hammered():
    clock, calls = Clock(NOON), []
    def events(start, end, launch):
        calls.append(1)
        raise RuntimeError("busy")
    h = HeadsUp(types.SimpleNamespace(events=events), now=clock)
    for _ in range(9):
        assert h.event_line() is None
        clock.go(minutes=1)
    assert len(calls) == 1


# ---------- schoolwork ----------
def test_schoolwork_once_in_the_evening_then_a_last_call():
    h, clock, items = school(work("Lab report", EVENING.replace(hour=23, minute=59)), work("Essay", EVENING + timedelta(days=1), "English"),
                             work("Far off", EVENING + timedelta(days=4)), clock=Clock(NOON))
    said = []
    while clock() < NOON + timedelta(days=1):
        line = h.school_line()
        if line:
            said.append((clock().strftime("%H:%M"), line))
        clock.go(minutes=1)
    assert [s[0] for s in said] == ["19:00", "21:59"]
    assert said[0][1] == ("A heads-up, sir: 2 things are due soon and not handed in. Chemistry, Lab report, tonight at 11:59 PM; "
                          "English, Essay, tomorrow at 7 PM.")
    assert said[1][1] == "A heads-up, sir: Chemistry, Lab report is due tonight at 11:59 PM, and it isn't handed in yet."


def test_a_test_tomorrow_comes_up_the_evening_before():
    tests = [{"title": "Unit 4", "subject": "Chemistry", "when": (EVENING + timedelta(days=1)).date()},
             {"title": "Paper 1", "subject": "English", "when": EVENING + timedelta(days=2)}]
    h, clock, items = school(tests=lambda: tests)
    assert h.school_line() == "A heads-up, sir: you have a test tomorrow: Chemistry, Unit 4."
    assert h.school_line() is None
    h, *_ = school(work("Essay", EVENING + timedelta(hours=3), "English"), tests=lambda: tests)
    assert h.school_line().endswith("isn't handed in yet. You have a test tomorrow: Chemistry, Unit 4.")
    h, *_ = school(work("Essay", EVENING + timedelta(hours=3)), tests=lambda: 1 / 0)
    assert "Essay" in h.school_line()


def test_no_last_call_once_it_is_handed_in():
    h, clock, items = school(work("Lab report", EVENING.replace(hour=23)))
    assert h.school_line()
    items.clear()
    clock.go(hours=2, minutes=5)
    assert h.school_line() is None


def test_overdue_undated_and_nothing_due_say_nothing():
    h, *_ = school(work("Old", EVENING - timedelta(days=9), overdue=True), work("Undated", None))
    assert h.school_line() is None


@pytest.mark.parametrize("why", ["away", "muted", "hold"])
def test_waits_while_away_muted_or_in_a_game(why):
    state = {why: True}
    h, clock, _ = school(work("Lab report", EVENING + timedelta(hours=12)), **{why: lambda: state[why]})
    asked = []
    inner, h.due_items = h.due_items, lambda: asked.append(1) or inner()
    assert h.school_line() is None and not asked  # Toddle's browser isn't started either
    state[why] = False
    clock.go(minutes=40)
    assert "Lab report" in h.school_line()


def test_game_started_while_toddle_was_asked():
    state = {"on": False}
    h, clock, items = school(work("Lab report", EVENING + timedelta(hours=12)), hold=lambda: state["on"])
    inner = h.due_items
    h.due_items = lambda: state.update(on=True) or inner()
    assert h.school_line() is None
    h.due_items = inner
    state["on"] = False
    assert "Lab report" in h.school_line()


def test_never_late_at_night():
    for hour in (23, 2, 6):
        h, *_ = school(work("Lab report", EVENING.replace(hour=hour) + timedelta(hours=1)), clock=Clock(EVENING.replace(hour=hour)))
        assert h.school_line() is None


def test_not_right_after_a_briefing():
    h, clock, _ = school(work("Lab report", EVENING + timedelta(hours=12)), briefed=lambda: EVENING - timedelta(hours=1))
    assert h.school_line() is None
    clock.go(hours=2, minutes=1)
    assert h.school_line()


def test_signed_out_of_toddle_is_silent_and_gives_up_for_the_day():
    clock, calls = Clock(EVENING), []
    def due():
        calls.append(1)
        raise RuntimeError("not signed in")
    h = HeadsUp(due_items=due, now=clock)
    while clock() < EVENING + timedelta(hours=5):
        assert h.school_line() is None
        clock.go(minutes=5)
    assert len(calls) == 3
    clock.at = EVENING + timedelta(days=1)
    h.school_line()
    assert len(calls) == 4


# ---------- by voice ----------
def test_changed_by_voice_and_kept(tmp_path):
    h = HeadsUp(due_items=list, path=tmp_path / "h.json", now=Clock(NOON))
    assert "20 minutes before each event" in h.handle("Warn me 20 minutes before my meetings.")
    assert "schoolwork" in h.handle("stop the homework heads-ups")
    again = HeadsUp(due_items=list, path=tmp_path / "h.json", now=Clock(NOON), quiet_from="22:00")
    assert again.settings == {"events": True, "school": False, "minutes": 20}
    assert again.handle("what heads-ups do you have?") == "I speak up 20 minutes before each calendar event, sir."
    again.handle("turn off heads-ups")
    assert again.handle("are heads-ups on?") == "Heads-ups are off, sir."
    again.handle("turn heads-ups back on")
    assert again.settings["events"] and again.settings["school"]


def test_dont_remind_me_about_that_again():
    h, clock, _ = school(work("Lab report", EVENING.replace(hour=23)))
    assert h.handle("don't remind me about that again") is None  # about what?
    assert h.school_line()
    assert "won't bring it up" in h.handle("Don't remind me about that again.")
    clock.go(hours=2, minutes=5)
    assert h.school_line() is None


@pytest.mark.parametrize("said", [
    "remind me 20 minutes before my meeting", "give me a heads up", "what's a heads-up?", "tell me about events", "stop",
    "stop telling me about school trips", "give me a heads-up when the build finishes", "remind me to email Ms Dina at 6",
    "what's on my calendar", "turn on the lights", "warn me before I run out of storage",
])
def test_left_alone(said):
    assert HeadsUp(due_items=list, now=Clock(NOON)).handle(said) is None


def test_brain_answers_without_a_model():
    brain = Brain(CFG, ask=None, actions=runner())
    brain.headsup = HeadsUp(due_items=list, now=Clock(NOON))
    assert "15 minutes" in brain.instant("remind me 15 minutes before every event").text


# ---------- in Jarvis ----------
def test_config_defaults_and_off(tmp_path):
    brain = Brain(CFG, ask=Ask(), actions=runner())
    raw = {k: v for k, v in CFG.raw.items() if k != "headsup"}
    raw["codex"] = {**CFG.codex, "workspace": str(tmp_path)}
    h = make_headsup(Config(raw=raw, routes=CFG.routes), brain)
    assert h.settings == {"events": True, "school": True, "minutes": 10} and h.school_time.hour == 19
    unquoted = Config(raw={**raw, "headsup": {"schoolwork_at": 1110}}, routes=CFG.routes)  # YAML's idea of 18:30
    assert make_headsup(unquoted, brain).school_time.strftime("%H:%M") == "18:30"
    assert make_headsup(Config(raw={**raw, "headsup": {"enabled": False}}, routes=CFG.routes), brain) is None


def test_mute_button_and_game_mode_hold_schoolwork(tmp_path, monkeypatch):
    raw = {**CFG.raw, "codex": {**CFG.codex, "workspace": str(tmp_path)}}
    state = {"muted": True, "game": False}
    h = make_headsup(Config(raw=raw, routes=CFG.routes), Brain(CFG, ask=Ask(), actions=runner()), muted=lambda: state["muted"])
    monkeypatch.setitem(sys.modules, "jarvis.gaming", types.SimpleNamespace(holding=lambda: state["game"]))
    h.away = lambda: False
    assert h._not_now()
    state.update(muted=False)
    assert not h._not_now()
    state.update(game=True)
    assert h._not_now()


def test_spoken_through_the_announcer_and_in_the_conversation():
    speaker, brain = Speaker(), Brain(CFG, ask=Ask(), actions=None)
    h = HeadsUp(Calendar(event("Padel", datetime.now() + timedelta(minutes=5))))
    h.run(jmain.announcer(brain, speaker), every=0.05)
    deadline = time.time() + 5
    while not speaker.said and time.time() < deadline:
        time.sleep(0.02)
    time.sleep(0.2)
    assert len(speaker.said) == 1 and "Padel starts in 5 minutes" in speaker.said[0]
    assert "Padel" in brain.history[-1][1]


def test_reads_outlook_without_starting_it():
    o = Outlook()
    o._call = lambda fn, *a: fn(*a)
    o._events = lambda start, end: [types.SimpleNamespace(EntryID="1", Subject="Padel", Start=NOON + timedelta(minutes=9), End=NOON + timedelta(hours=1),
                                                          Location="Abdoun", AllDayEvent=False)]
    o._running = lambda: None
    assert o.events(NOON, NOON, launch=False) is None
    o._running = lambda: object()
    assert HeadsUp(o, now=Clock(NOON)).event_line() == "A heads-up, sir: Padel at Abdoun starts in 9 minutes."
