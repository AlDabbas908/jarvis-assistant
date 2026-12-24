"""Shutting down, restarting, sleeping and signing out: now, later, called off. Nothing here touches the real PC."""
import types
from datetime import datetime, timedelta

import pytest
from test_actions import FakePC, runner
from test_typed_commands import Speaker
from together import everything, owner

import jarvis.actions.pc as real_pc
import jarvis.main as jmain
from jarvis.actions import Action, ActionError, Plan
from jarvis.actions import power
from jarvis.commands import classify
from jarvis.reminders import Reminders

NOW = datetime(2026, 12, 22, 17, 0)


def asked(text):
    a = power.asked(text, NOW)
    return (a.target, a.text) if a else None


@pytest.mark.parametrize("said, what", [
    ("shut down my PC", "shutdown"), ("Shut the computer down, please.", "shutdown"), ("turn my laptop off", "shutdown"), ("power off the PC", "shutdown"),
    ("restart the computer", "restart"), ("Jarvis, can you reboot my PC", "restart"), ("put the PC to sleep", "sleep"), ("hibernate the PC", "hibernate"),
    ("hibernate", "hibernate"), ("sign me out", "sign out"), ("sign out of Windows", "sign out"), ("log me out of the PC", "sign out"), ("log off my computer", "sign out"),
])
def test_now(said, what):
    assert asked(said) == (what, "")


@pytest.mark.parametrize("said, what, due", [
    ("shut down my PC in 30 minutes", "shutdown", "2026-12-22T17:30"), ("shut down in half an hour", "shutdown", "2026-12-22T17:30"),
    ("In an hour, shut down the computer", "shutdown", "2026-12-22T18:00"), ("turn my PC off at eleven", "shutdown", "2026-12-22T23:00"),
    ("shut down the PC at midnight", "shutdown", "2026-12-23T00:00"), ("restart my PC tomorrow at 9 am", "restart", "2026-12-23T09:00"),
    ("put my PC to sleep after 20 minutes", "sleep", "2026-12-22T17:20"), ("go to sleep in 20 minutes", "sleep", "2026-12-22T17:20"),
    ("set a shutdown timer for 45 minutes", "shutdown", "2026-12-22T17:45"), ("schedule a shutdown for 11 pm", "shutdown", "2026-12-22T23:00"),
    ("schedule a restart in 2 hours", "restart", "2026-12-22T19:00"), ("sign me out in 10 minutes", "sign out", "2026-12-22T17:10"),
])
def test_later(said, what, due):
    assert asked(said) == (what, due)


@pytest.mark.parametrize("said, what", [
    ("cancel the shutdown", "cancel"), ("cancel shutdown", "cancel"), ("call off the restart", "cancel"), ("don't shut down my PC", "cancel"),
    ("stop the shutdown", "cancel"), ("cancel the shutdown timer", "cancel"), ("actually don't restart", "cancel"),
    ("when is my PC shutting down?", "when"), ("how long until the shutdown?", "when"), ("is my PC going to shut down?", "when"),
])
def test_called_off_or_asked_about(said, what):
    assert asked(said) == (what, "")


@pytest.mark.parametrize("said", ["shut down my PC when the download finishes", "turn off the computer once this is done", "restart my PC after the update"])
def test_after_something_else(said):
    assert asked(said)[1] == "after"


@pytest.mark.parametrize("said", [
    "shut down", "shut it down", "goodbye", "go to sleep", "restart", "why does my PC shut down by itself?", "how do I restart my PC", "my PC shut down at 5",
    "what if my laptop won't shut down", "the government shut down in 2018", "did the PC restart?", "they want to shut down the power station",
    "shut down Chrome", "turn off the lights in 10 minutes", "turn it off in 10 minutes", "sign out of Gmail", "sign in", "I want to go to sleep at 11",
    "remind me to shut down my PC at 11", "tell Omar to restart his PC", "restart the session", "restart this song", "turn off my PC speakers",
    "don't shut down the conversation", "message Abbas that I'll shut down my PC at 9", "set a timer for 30 minutes", "set a sleep timer for 30 minutes",
    "shut down the PC tonight", "write a script to shut down my PC in 30 minutes", "I had to shut down my PC", "sleep in on Friday at 9",
])
def test_not_about_it(said):
    assert asked(said) is None


# ---------- doing it ----------
def hands(at=NOW):
    r = runner()
    clock = [at]
    r.reminders = Reminders(now=lambda: clock[0])
    r.power.now = lambda: clock[0]
    r.power.listen(r.reminders)
    return r, clock


def tell(r, text):
    r.heard = text
    return r.run(Plan(actions=[power.asked(text, r.power.now())]))


def done(r):
    return [c for c in r.pc.calls if c[0] == "power"]


@pytest.mark.parametrize("what", ["shutdown", "restart", "sleep", "hibernate", "sign out"])
def test_nothing_happens_without_a_yes(what):
    r, _ = hands()
    assert r.run(Plan(actions=[Action("power", what)])).endswith("?") or "Save anything" in r.pending.question
    assert not done(r) and r.awaiting()
    r.answer_pending("no")
    assert not done(r) and not r.reminders.items
    r.run(Plan(actions=[Action("power", what)]))
    r.heard = f"{what} the PC"
    r.pending or pytest.fail("no question")
    while r.awaiting():
        r.answer_pending("yes")
    assert done(r) == [("power", what)]


def test_yes_to_the_pc_or_me_does_not_shut_the_pc_down():
    r, _ = hands()
    r.heard = "right, shut it all down would you"
    assert r.run(Plan(actions=[Action("power", "shutdown")])) == "Do you mean the whole PC, or just me?"
    assert r.answer_pending("yes").startswith("Shut down the PC?") and not done(r)
    assert r.asking_to_shut_down()
    r.answer_pending("yes")
    assert done(r) == [("power", "shutdown")]


def test_later_waits_for_a_yes_then_for_its_time_then_gives_a_minute():
    r, clock = hands()
    said = tell(r, "shut down my PC in 30 minutes")
    assert said.startswith("Shut down the PC at 5:30 PM, in 30 minutes?") and not r.reminders.items
    assert "5:30 PM" in r.answer_pending("yes") and not done(r)
    assert [x.what for x in r.reminders.items] == ["Shut down the PC"]
    clock[0] += timedelta(minutes=29)
    assert not r.reminders.take_due()
    clock[0] += timedelta(minutes=1)
    [due] = r.reminders.take_due()
    assert "one minute" in r.reminders.announcement(due) and done(r) == [("power", "shutdown", 60)]


def test_a_time_missed_is_left_alone():
    r, clock = hands()
    tell(r, "shut down my PC in 30 minutes"), r.answer_pending("yes")
    clock[0] += timedelta(hours=9)
    said = r.reminders.announcement(r.reminders.take_due()[0])
    assert "5:30 PM" in said and not done(r)


def test_it_is_called_off():
    r, clock = hands()
    assert "Nothing" in tell(r, "cancel the shutdown")
    tell(r, "shut down my PC in 30 minutes"), r.answer_pending("yes")
    assert "5:30 PM" in tell(r, "when is my PC shutting down?")
    assert "stays on" in tell(r, "cancel the shutdown") and not r.reminders.items
    assert "Nothing" in tell(r, "when is my PC shutting down?")


def test_called_off_in_the_last_minute():
    r, _ = hands()
    tell(r, "shut down my PC"), r.answer_pending("yes")
    assert "stays on" in tell(r, "cancel the shutdown") and ("cancel_power",) in r.pc.calls


def test_a_second_time_takes_the_place_of_the_first():
    r, _ = hands()
    tell(r, "shut down my PC in 30 minutes"), r.answer_pending("yes")
    assert "instead of" in tell(r, "restart my PC in an hour")
    r.answer_pending("yes")
    assert [(x.what, x.due[11:16]) for x in r.reminders.items] == [("Restart the PC", "18:00")]


def test_after_something_else_is_owned_up_to():
    r, _ = hands()
    said = tell(r, "shut down my PC when the download finishes")
    assert "can't tell" in said and not r.awaiting() and not done(r)


def test_a_time_from_a_model():
    r, _ = hands()
    assert "5:45 PM" in r.run(Plan(actions=[Action("power", "Shut down", text="2026-12-22T17:45")]))
    for bad in ("2026-12-22T09:00", "soonish"):
        r, _ = hands()
        r.run(Plan(actions=[Action("power", "shutdown", text=bad)]))
        assert not r.awaiting() and not done(r)
    r, _ = hands()
    r.run(Plan(actions=[Action("power", "explode")]))
    assert not r.awaiting()


# ---------- what is asked of Windows ----------
@pytest.fixture
def windows(monkeypatch):
    """The real PC class with stand-ins for Windows itself and for waiting."""
    ran, waits = [], []

    class Later:
        def __init__(self, seconds, fn):
            self.seconds, self.fn, self.off = seconds, fn, False
            waits.append(self)

        def start(self): pass
        def cancel(self): self.off = True
        def is_alive(self): return not self.off
    pc = real_pc.WindowsPC.__new__(real_pc.WindowsPC)
    pc._leaving = None
    monkeypatch.setattr(pc, "_need_windows", lambda: None, raising=False)
    monkeypatch.setattr(pc, "_can_rest", lambda what: what != "hibernate", raising=False)
    monkeypatch.setattr(pc, "_sleep_now", lambda: ran.append(["sleep"]), raising=False)
    monkeypatch.setattr(real_pc.threading, "Timer", Later)
    monkeypatch.setattr(real_pc.subprocess, "Popen", lambda cmd, **k: ran.append(cmd))
    return types.SimpleNamespace(pc=pc, ran=ran, waits=waits)


@pytest.mark.parametrize("what", ["shutdown", "restart", "sign out", "sleep"])
def test_programs_are_never_forced_closed(windows, what):
    windows.pc.power(what)
    assert not windows.ran and windows.waits[0].seconds >= 5  # time to say so, and to say no
    windows.waits[0].fn()
    [cmd] = windows.ran
    assert "/f" not in cmd
    if "/t" in cmd:  # Windows takes any wait above 0 to mean /f
        assert cmd[cmd.index("/t") + 1] == "0"
    assert ("/t" in cmd) == (what in ("shutdown", "restart"))


def test_windows_is_not_told_once_called_off(windows):
    windows.pc.power("shutdown", 60)
    assert windows.waits[0].seconds == 60
    assert windows.pc.cancel_power() is True and windows.waits[0].off
    assert windows.pc.cancel_power() is False


def test_a_pc_that_cannot_hibernate_says_so(windows):
    with pytest.raises(ActionError):
        windows.pc.power("hibernate")
    assert not windows.waits


# ---------- among everything else ----------
@pytest.mark.parametrize("talk, calls", [
    ([("shut down my PC", "quick_command power: Shut down the PC?"), ("yes", "confirmation")], [("power", "shutdown")]),
    ([("shut down my PC", "quick_command power"), ("cancel the shutdown", "quick_command power: "), ("yes", "->")], []),
    ([("shut down my PC", "quick_command power"), ("play some Drake", "quick_command play_music"), ("yes", "->")], []),
    ([("set a shutdown timer for 30 minutes", "quick_command power: Shut down the PC at"), ("yes", "confirmation"), ("cancel the shutdown timer", "quick_command power: ")], []),
    ([("remind me to shut down my PC at 11", "reminder")], []), ([("cancel padel", "quick_command calendar_delete")], []),
])
def test_among_everything_else(tmp_path, monkeypatch, talk, calls):
    brain, did = everything(tmp_path, monkeypatch)
    for said, whose in talk:
        assert owner(brain, said).startswith(whose), said
    assert [c for c in did.calls if c[0] == "power"] == calls


def test_stop_in_the_last_seconds_keeps_the_pc_on(tmp_path, monkeypatch):
    brain, did = everything(tmp_path, monkeypatch)
    owner(brain, "shut down my PC"), owner(brain, "yes")
    sp = Speaker()
    assert jmain.handle_command("stop", "stop", brain, sp)
    assert ("cancel_power",) in did.calls and "stays on" in " ".join(sp.said)


def test_leaving_with_a_shutdown_set_says_it_will_not_happen(tmp_path, monkeypatch):
    brain, _ = everything(tmp_path, monkeypatch)
    owner(brain, "shut down my PC in 30 minutes"), owner(brain, "yes")
    sp = Speaker()
    jmain.handle_command("quit", "goodbye", brain, sp)
    assert "won't shut down" in " ".join(sp.said)


# ---------- closing just him ----------
@pytest.mark.parametrize("said", ["close yourself", "Close Jarvis.", "quit Jarvis", "Jarvis, close yourself down", "exit Jarvis please", "put yourself to sleep",
                                  "switch yourself off", "shut yourself off", "close Javis", "go to sleep"])
def test_closing_just_jarvis(said):
    assert classify(said) == "quit"


@pytest.mark.parametrize("said", ["close", "close it", "close Java", "close this", "Jarvis, close Chrome", "stop shutdown", "stop the shutdown", "shut down in 30 minutes",
                                  "go to sleep in 20 minutes", "don't close yourself", "cancel the shutdown", "close the Jarvis project"])
def test_not_closing_jarvis(said):
    assert classify(said) != "quit"
