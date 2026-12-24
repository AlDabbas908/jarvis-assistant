import json
import threading
import time
from datetime import datetime, timedelta

import pytest

from jarvis import main as jmain
from jarvis.actions import Action, Plan
from jarvis.brain import Brain
from jarvis.config import load_config
from jarvis.reminders import Reminder, Reminders, parse

from test_actions import runner
from test_convlog import Ask, Speaker

CFG = load_config()
NOW = datetime(2026, 12, 22, 14, 20)  # a Tuesday


@pytest.mark.parametrize("said,kind,due,what", [
    ("Set a timer for ten minutes.", "timer", "22 14:30", ""),
    ("set a pasta timer for twenty five minutes", "timer", "22 14:45", "pasta"),
    ("Hey Jarvis, set a timer for half an hour please", "timer", "22 14:50", ""),
    ("timer for an hour and a half", "timer", "22 15:50", ""),
    ("Remind me at six to call mum.", "reminder", "22 18:00", "call mum"),
    ("remind me tomorrow to email Ms Dina", "reminder", "23 09:00", "email Ms Dina"),
    ("remind me to call my dad at 7:30 a.m.", "reminder", "23 07:30", "call your dad"),
    ("remind me to pay at quarter to five", "reminder", "22 16:45", "pay"),
    ("remind me to buy 2 pens at 5", "reminder", "22 17:00", "buy 2 pens"),
    ("remind me at 5 on my phone to call mum", "reminder", "22 17:00", "call mum"), ("remind me on my Mac to call mum at 5", "reminder", "22 17:00", "call mum"),
    ("remind me to call mum at 5 on my phone", "reminder", "22 17:00", "call mum"), ("remind me on my other computer at 5 about padel", "reminder", "22 17:00", "about padel"),
    ("remind me to put Word on my Mac at 5", "reminder", "22 17:00", "put Word on your Mac"), ("remind me at 5 about the photos on my phone", "reminder", "22 17:00", "about the photos on your phone"),
    ("wake me up at 7", "alarm", "23 07:00", ""), ("set an alarm for 6:30 tomorrow", "alarm", "23 06:30", ""),
    ("wake me up in two hours", "alarm", "22 16:20", ""),
])
def test_parse(said, kind, due, what):
    r = parse(said, NOW)
    assert (r.kind, r.at.strftime("%d %H:%M"), r.what) == (kind, due, what)


@pytest.mark.parametrize("said", [
    "remind me to call mum next friday at 6", "remind me every day at 5 to stretch", "remind me in two weeks to renew it",
    "tell me about timers in python", "what's a timer", "remind me what we said", "open the alarm app",
])
def test_left_to_the_model(said):
    assert parse(said, NOW) is None


def test_asks_when_then_sets_it():
    r = Reminders(now=lambda: NOW)
    assert "When" in r.handle("remind me to call my mum")
    assert r.handle("in ten minutes") == "I'll remind you to call your mum at 2:30 PM."
    assert "When" in r.handle("remind me to eat")
    assert r.handle("what's the weather") is None and r.handle("in ten minutes") is None


def test_cancel_and_status():
    r = Reminders(now=lambda: NOW)
    r.handle("set a timer for ten minutes"); r.handle("set a pasta timer for 8 minutes")
    assert "2 timers" in r.handle("cancel the timer") and len(r.items) == 2
    r.handle("cancel the pasta timer")
    assert r.handle("how long is left on the timer?") == "10 minutes left, sir."
    assert r.handle("cancel the timer") == "Timer cancelled." and not r.items


def test_saved_and_mentioned_if_missed(tmp_path):
    clock = [NOW]
    Reminders(tmp_path / "r.json", now=lambda: clock[0]).handle("remind me to eat in ten minutes")
    clock[0] = NOW + timedelta(hours=2)
    r = Reminders(tmp_path / "r.json", now=lambda: clock[0])
    [due] = r.take_due()
    assert r.announcement(due) == "While I was away, sir, I was to remind you: eat, at 2:30 PM."
    assert json.loads((tmp_path / "r.json").read_text()) == []


def test_spoken_when_due_and_alarm_stops_once_answered(monkeypatch):
    monkeypatch.setattr(jmain, "ALARM_GAP", 0.1)
    r, sp = Reminders(), Speaker()
    brain = Brain(CFG, ask=Ask(), actions=None, reminders=r)
    threading.Thread(target=r.run, args=(jmain.announcer(brain, sp),), daemon=True).start()
    time.sleep(0.05)
    r.add(Reminder((datetime.now() + timedelta(seconds=0.1)).isoformat(), "alarm"))
    until = time.monotonic() + 5
    while len(sp.said) < 2 and time.monotonic() < until:
        time.sleep(0.02)
    assert len(sp.said) >= 2 and "alarm" in sp.said[0]
    jmain.handle_command("stop", "stop", brain, sp)
    n = len(sp.said)
    time.sleep(0.3)
    assert len(sp.said) == n


def test_brain_sets_timers_without_a_model_and_the_model_can_set_reminders():
    brain = Brain(CFG, ask=None, actions=runner(), reminders=Reminders(now=lambda: NOW))
    assert "10 minutes" in brain.instant("set a timer for ten minutes").text
    said = brain.actions.run(Plan(actions=[Action("reminder", target="2026-12-25T10:00", text="call your aunt")]))
    assert said == "I'll remind you at 10 AM on Friday." and len(brain.reminders.items) == 2
    assert "didn't catch" in brain.actions.run(Plan(actions=[Action("reminder", target="soon", text="x")]))


def test_setting_a_reminder_does_not_let_a_later_yes_send_the_email():
    brain = Brain(CFG, ask=None, actions=runner(), reminders=Reminders(now=lambda: NOW))
    brain.actions.run(Plan(actions=[Action("email_draft", to="Ahmed", subject="x", text="y")]))
    brain.instant("remind me to eat at 6")
    assert brain.actions.answer_pending("yes") is None
    assert ("send",) not in brain.actions.outlook.calls
