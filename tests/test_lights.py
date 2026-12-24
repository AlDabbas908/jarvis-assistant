"""The PC's lights: "turn off my lights". A stand-in switch each time, so no real light is ever touched."""
import subprocess
import sys
import threading
import time
import types

import pytest
import together

import jarvis.lights as lights_py
from jarvis.actions import Action, ActionError, Plan
from jarvis.actions.runner import planner_prompt
from jarvis.lights import Lights, Script, asked


class Switch:
    """on or off, and `slow`: it waits for go() before each one."""

    def __init__(self, now="on", slow=False, fails="", here=True):
        self.now, self.fails, self.here, self.asked = now, fails, here, []
        self.gate = threading.Event()
        if not slow:
            self.gate.set()

    def there(self):
        return self.here

    def state(self):
        return self.now

    def set(self, how):
        self.asked.append(how)
        assert self.gate.wait(10)
        if self.fails:
            raise ActionError(self.fails)
        self.now = how


def use(brain, switch, playing=None):
    brain.actions.lights = lights = Lights(switch)
    lights.said = []
    lights.announce, lights.playing = lights.said.append, lambda: playing
    lights.failed = lambda tag: brain.deeds.supersede(tag)
    return lights


@pytest.fixture
def brain(tmp_path, monkeypatch):
    return together.everything(tmp_path, monkeypatch)[0]


def say(brain, text):
    r = brain.instant(text)
    return r.text if r else None


# ---------- what is meant ----------
@pytest.mark.parametrize("said", [
    "turn off my lights", "Turn the lights off.", "Jarvis, can you turn off the PC lights please?", "switch my RGB off", "lights off", "kill the lights", "lights out",
    "turn off the RGB lights on my PC", "turn off my R G B", "shut off the lights", "turn off my computer's lights", "RGBs off", "turn all the lights off", "turn off the LEDs"])
def test_off(said):
    assert asked(said) == "off"


@pytest.mark.parametrize("said", ["lights back on", "turn my lights back on", "Turn on the lights", "lights on", "RGB back on", "bring the lights back", "switch the PC lights on again", "put the lights on"])
def test_on(said):
    assert asked(said) == "on"


def test_the_other_two():
    assert asked("toggle my lights") == asked("toggle the RGB") == "toggle"
    assert asked("are my lights on?") == asked("are the lights still on") == asked("did the lights go off?") == asked("is my RGB on or off?") == "status"


@pytest.mark.parametrize("said", [
    "turn on night light", "turn off the night light", "turn down the brightness", "turn the brightness down", "dim the screen", "turn on dark mode", "make your light violet", "turn off the light on my phone",
    "why are traffic lights red?", "play Blinding Lights", "play City Lights by Kanye", "turn off the screen", "light up the turbine", "how do lights work?", "show me the northern lights", "give me the green light",
    "turn off my Christmas lights", "turn off the lights in the living room", "turn off my PC", "turn it off", "what are the lights on my router", "turn off my lights in ten minutes", "highlight this"])
def test_not_about_them(said):
    assert asked(said) is None


@pytest.mark.parametrize("said", ["turn on night light", "turn the brightness down", "play Blinding Lights", "why are traffic lights red?", "turn off my PC", "turn it off", "make the display violet", "show me pictures of the northern lights"])
def test_none_of_those_reach_the_switch(brain, said):
    s = Switch()
    use(brain, s)
    brain.instant(said)
    assert not s.asked


# ---------- doing it ----------
def test_he_answers_at_once_and_stays_quiet_when_it_works(brain):
    s = Switch(slow=True)
    lights = use(brain, s)
    began = time.monotonic()
    assert say(brain, "Turn off my lights") == "Turning your lights off, sir."
    assert time.monotonic() - began < 2 and lights.busy() and s.now == "on"
    assert say(brain, "turn off the lights") == "I'm turning them off now, sir."
    s.gate.set()
    lights.settle(5)
    assert s.asked == ["off"] and s.now == "off" and not lights.said
    assert say(brain, "are my lights on?") == "They're off, sir, going by Armoury Crate."
    assert say(brain, "lights off") == "Your lights are off already, sir." and s.asked == ["off"]
    assert say(brain, "turn them back on") == "Turning your lights back on, sir."
    lights.settle(5)
    assert s.now == "on"


def test_them_only_means_the_lights_for_a_while(brain):
    s = Switch()
    lights = use(brain, s)
    assert lights.asked("turn them back on") is None
    say(brain, "lights off")
    lights.clock = lambda: time.monotonic() + 1000
    assert lights.asked("turn them back on") is None


def test_they_are_no_change_to_an_email_just_written(brain):
    from test_actions import FakeOutlook

    from jarvis.actions import Action, Plan

    brain.actions.outlook = FakeOutlook()
    brain.actions.run(Plan(actions=[Action("email_draft", to="Omar", subject="Padel", text="Padel is at six.")]))
    assert say(brain, "turn off my lights").startswith("Your lights are off")
    assert brain.actions.awaiting() and brain.actions.changing is None  # the email still waits for its yes
    assert "Sent" in say(brain, "send it")


def test_a_change_of_mind_halfway(brain):
    s = Switch(slow=True)
    lights = use(brain, s)
    say(brain, "lights off")
    while not s.asked:
        time.sleep(.01)
    assert say(brain, "lights back on") == "Turning your lights back on, sir."
    s.gate.set()
    lights.settle(5)
    assert s.asked == ["off", "on"] and s.now == "on" and not lights.said


def test_he_says_so_when_it_did_not_work(brain):
    s = Switch(slow=True, fails="Armoury Crate didn't open.")
    lights = use(brain, s)
    say(brain, "lights off")
    assert any("lights off" in d.did for d in brain.deeds.items)
    s.gate.set()
    lights.settle(5)
    for _ in range(100):
        if lights.said:
            break
        time.sleep(.02)
    assert lights.said == ["I couldn't turn your lights off, sir. Armoury Crate didn't open."]
    assert not any("lights" in d.did for d in brain.deeds.items)  # it isn't something he did


def test_it_failed_before_it_was_written_down(brain):
    s = Switch(fails="No.")
    lights = use(brain, s)
    real = lights.switch
    lights.switch = lambda how: (real(how), lights.settle(5))[0]
    say(brain, "lights off")
    assert not any("lights" in d.did for d in brain.deeds.items)


def test_undo(brain):
    s = Switch()
    lights = use(brain, s)
    say(brain, "lights off")
    lights.settle(5)
    assert "turned your PC's lights off" in say(brain, "what did you just do?")
    assert say(brain, "undo that") == "Turning your lights back on, sir."
    lights.settle(5)
    assert s.now == "on"
    say(brain, "lights off")
    lights.settle(5)
    s.now = "on"  # by hand
    assert "switched since" in say(brain, "undo that")
    say(brain, "lights on")  # they are: nothing done, so nothing to undo
    assert s.asked == ["off", "on", "off"]


def test_in_a_game_he_asks_first(brain):
    s = Switch()
    lights = use(brain, s, playing="Rocket League")
    assert say(brain, "lights off") == "That brings Armoury Crate up over Rocket League for a few seconds. Shall I turn the lights off anyway?"
    say(brain, "no")
    assert not s.asked
    say(brain, "lights off")
    assert say(brain, "yes") == "Turning your lights off, sir."
    lights.settle(5)
    assert s.now == "off" and any("lights off" in d.did for d in brain.deeds.items)
    assert "over your game" in say(brain, "undo that")
    assert say(brain, "lights off") == "Your lights are off already, sir."  # no window comes up for that


def test_not_behind_the_lock_screen(brain):
    s = Switch()
    use(brain, s)
    brain.actions._locked = lambda: True
    assert "locked" in say(brain, "lights off") and not s.asked


def test_locking_waits_until_they_are_done(brain):
    s = Switch(slow=True)
    use(brain, s)
    done = []
    brain.actions.pc.lock = lambda: done.append(s.now)
    threading.Timer(.3, s.gate.set).start()
    brain.actions.run(Plan(actions=[Action("lights", "off"), Action("lock_pc")]))
    assert done == ["off"]


def test_good_night_only_when_taught(brain):
    s = Switch()
    lights = use(brain, s)
    brain.instant("good night")
    assert not s.asked
    from jarvis.pipelines import Pipeline

    brain.pipelines.items.append(Pipeline("good night", "lights", [{"tool": "lights", "target": "off"}], ["good night"], [], True))
    assert "Turning your lights off" in say(brain, "good night")
    lights.settle(5)
    assert s.now == "off"


def test_where_there_is_no_switch_it_is_not_there(brain, monkeypatch):  # what a Mac says instead is in test_open_rgb.py
    monkeypatch.setattr(lights_py, "IS_MAC", False)
    monkeypatch.setattr("jarvis.actions.runner.IS_MAC", False)
    use(brain, Switch(here=False))
    assert say(brain, "turn off my lights") is None
    assert "lights" not in {f.key for f in brain.guide.features()}
    with pytest.raises(ActionError, match="don't have a switch"):
        brain.actions._do(Action("lights", "off"))
    kw = dict(user="sir", name="Jarvis")
    assert "- lights:" in planner_prompt("x", lights=True, **kw) and "- lights:" not in planner_prompt("x", **kw)


def test_the_setting(tmp_path):
    cfg = lambda **k: types.SimpleNamespace(raw={"lights": k})
    assert lights_py.make_lights(cfg(enabled=False)) is None
    assert not lights_py.make_lights(cfg(script=str(tmp_path / "none.ps1"))).ready()


# ---------- the script itself ----------
def script(tmp_path, monkeypatch, *answers):
    """A Script whose process gives `answers`, one a call: (exit code, what it prints) or an exception."""
    f = tmp_path / "rgb.ps1"
    f.write_text("")
    monkeypatch.setattr(lights_py.sys, "platform", "win32")
    monkeypatch.setattr(lights_py, "IS_MAC", False)
    calls, left = [], list(answers)

    def run(args, **k):
        calls.append(args[-1])
        got = left.pop(0)
        if isinstance(got, Exception):
            raise got
        return subprocess.CompletedProcess(args, got[0], got[1], "")
    return Script(f, run), calls


def test_what_it_prints(tmp_path, monkeypatch):
    s, calls = script(tmp_path, monkeypatch, (0, "RGB is on\n"), (0, "RGB is unknown\n"), (1, "RGB switch failed: x\n"), (0, "RGB is off\r\n"), (0, "RGB is already off\n"))
    assert s.there() and [s.state(), s.state(), s.state()] == ["on", "unknown", "unknown"]
    s.set("off")
    s.set("off")
    assert calls == ["status"] * 3 + ["off"] * 2


@pytest.mark.parametrize("printed, told", [
    ("Timed out waiting for Armoury Crate to open.", "didn't open"), ("Timed out waiting for the Aura Effects page (Armoury Crate may be updating itself).", "updating itself"),
    ("Timed out waiting for AURA to save the 'off' setting.", "didn't take"), ("Armoury Crate has no effect button called 'X'.", "effect they were on"), ("The RGB switch is already running.", "busy"),
    ("Access to the path 'C:\\Users\\someone' is denied.", "gave an error")])
def test_why_it_failed(tmp_path, monkeypatch, printed, told):
    s, _ = script(tmp_path, monkeypatch, (1, f"RGB switch failed: {printed}\n"), (0, "RGB is on\n"))
    with pytest.raises(ActionError, match=told):
        s.set("off")


def test_done_but_not_in_time(tmp_path, monkeypatch):
    s, calls = script(tmp_path, monkeypatch, subprocess.TimeoutExpired("x", 90), (0, "RGB is off\n"))
    s.set("off")
    assert calls == ["off", "status"]


def test_it_says_it_worked_but_they_are_as_they_were(tmp_path, monkeypatch):
    s, _ = script(tmp_path, monkeypatch, (0, "RGB is on\n"), (0, "RGB is on\n"))
    with pytest.raises(ActionError):
        s.set("off")


@pytest.mark.skipif(sys.platform != "win32", reason="needs Windows' own PowerShell")
def test_a_real_powershell_with_a_made_up_script(tmp_path):
    f = tmp_path / "with a space.ps1"
    f.write_text("param([ValidateSet('on','off','toggle','status')][string]$Action='status')\n"
                 "$kept = Join-Path $PSScriptRoot 'kept.txt'\nif ($Action -eq 'status') { \"RGB is $(Get-Content $kept)\"; exit 0 }\n"
                 "if ($Action -eq 'on') { 'RGB switch failed: Timed out waiting for Armoury Crate to open.'; exit 1 }\nSet-Content $kept $Action\n\"RGB is $Action\"; exit 0\n")
    (tmp_path / "kept.txt").write_text("on")
    s = Script(f)
    assert s.there()
    lights_wait, lights_py.LOOK = lights_py.LOOK, 60  # a slow computer
    try:
        assert s.state() == "on"
        s.set("off")
        assert s.state() == "off"
        with pytest.raises(ActionError, match="didn't open"):
            s.set("on")
    finally:
        lights_py.LOOK = lights_wait
