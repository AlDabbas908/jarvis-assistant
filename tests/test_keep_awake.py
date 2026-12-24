"""Keep awake (keep_awake.py), with stand-ins for macOS and Vorssaint."""
import plistlib
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from jarvis import keep_awake as mod
from jarvis.actions import quick_actions
from jarvis.actions.pc import ActionError
from jarvis.keep_awake import KeepAwake, asked


@pytest.mark.parametrize("said, want", [
    ("keep my computer awake", ("on", 0, False)), ("Keep the PC awake for 2 hours, please.", ("on", 120, False)), ("don't let my laptop go to sleep", ("on", 0, False)),
    ("turn on keep awake with Vorssaint", ("on", 0, True)), ("turn keep awake on with vor saint", ("on", 0, True)), ("turn off keep awake", ("off", 0, False)),
    ("turn keep awake off in Vorsaint", ("off", 0, True)), ("stop keeping it awake", ("off", 0, False)), ("let the computer sleep again", ("off", 0, False)),
    ("is keep awake on?", ("status", 0, False)), ("keep awake for 90 minutes", ("on", 90, False)),
])
def test_what_is_asked(said, want):
    assert asked(said) == want
    a, = quick_actions(said)
    assert (a.tool, a.target, a.count, a.text) == ("keep_awake", want[0], want[1], "vorssaint" if want[2] else "")


@pytest.mark.parametrize("said", ["keep me awake", "how do I stay awake in class", "put the computer to sleep", "why does my computer keep waking up", "turn off the computer",
                                  "let it go", "keep it on", "is it awake"])
def test_what_is_something_else(said):
    assert asked(said) is None


class Vorssaint:
    """The app and macOS, as far as they are asked."""

    def __init__(self, on=False, running=True, works=True, **settings):
        self.on, self.running, self.works, self.settings, self.did = on, running, works, settings, []

    def press(self, keys):
        self.did.append("+".join(keys))
        self.on ^= self.works

    def open(self, name):
        self.did.append(f"open {name}")
        self.running = True

    def run(self, args, **_):
        if args[0] == "pmset":
            held = '   pid 77(Vorssaint): [0x1] 01:00:00 PreventUserIdleSystemSleep named: "x"\n' if self.on else ""
            return SimpleNamespace(stdout='   pid 9(coreaudiod): [0x2] 00:01:00 PreventUserIdleSystemSleep named: "y"\n' + held)
        if args[0] == "defaults":
            return SimpleNamespace(stdout=plistlib.dumps(self.settings))
        return SimpleNamespace(returncode=0 if self.running else 1)


@pytest.fixture
def mac(monkeypatch):
    def make(installed=True, **how):
        v = Vorssaint(**how)
        v.held = []

        def popen(args, **_):
            v.held.append(args)
            return SimpleNamespace(terminate=lambda: v.held.append("ended"))
        monkeypatch.setattr(mod, "IS_MAC", True)
        monkeypatch.setattr(mod, "WAIT", 0)
        monkeypatch.setattr(mod, "subprocess", SimpleNamespace(run=v.run, Popen=popen, DEVNULL=None, TimeoutExpired=TimeoutError))
        v.awake = KeepAwake(v.press, v.open, lambda: installed)
        return v
    return make


def test_vorssaints_own_switch(mac):
    v = mac()
    assert v.awake.act("on") == "Keep awake is on in Vorssaint." and v.on
    assert v.awake.act("on") and v.did == ["ctrl+alt+cmd+k"]  # it was on: a second press would have switched it off
    assert v.awake.act("status") == "Keep awake is on in Vorssaint."
    assert v.awake.act("off").startswith("Keep awake is off.") and not v.on and len(v.did) == 2
    assert "wasn't on" in v.awake.act("off") and len(v.did) == 2 and v.held == []


def test_a_shortcut_of_the_users_own_and_when_it_ends(mac):
    end = datetime.now() + timedelta(hours=1)
    v = mac(keepAwakeShortcut="control+shift:40", keepAwakeSessionEnd={"end": end.timestamp() - 978307200, "minutes": 60})
    assert "until" in v.awake.act("on") and v.did == ["ctrl+shift+k"]


@pytest.mark.parametrize("how", [{"keepAwakeShortcut": "none"}, {"hotkeyEnabled": False}])
def test_a_shortcut_that_is_off_is_said(mac, how):
    v = mac(**how)
    with pytest.raises(ActionError, match="shortcut is switched off"):
        v.awake.act("on")
    assert not v.did


def test_it_never_says_it_worked_when_it_didnt(mac):
    with pytest.raises(ActionError, match="still off"):
        mac(works=False).awake.act("on")
    with pytest.raises(ActionError, match="still on"):
        mac(works=False, on=True).awake.act("off")


def test_vorssaint_is_opened_first(mac):
    v = mac(running=False)
    v.awake._wait = lambda true, seconds: true()
    v.awake.act("on")
    assert v.did == ["open Vorssaint", "ctrl+alt+cmd+k"] and v.on


def test_a_set_time_is_his_own(mac):
    v = mac()
    assert "until" in v.awake.act("on", 30)
    assert v.held == [["caffeinate", "-di", "-t", "1800"]] and not v.did
    assert v.awake.act("status").startswith("Yes, I'm keeping")
    v.awake.act("off")
    assert v.held[-1] == "ended" and v.awake.act("status") == "Keep awake is off."


def test_without_vorssaint(mac):
    v = mac(installed=False)
    assert "until you tell me to stop" in v.awake.act("on") and v.held[0][:3] == ["caffeinate", "-di", "-w"]
    with pytest.raises(ActionError, match="isn't on this Mac"):
        v.awake.act("on", vorssaint=True)


def test_on_windows(monkeypatch):
    monkeypatch.setattr(mod, "IS_MAC", False)
    with pytest.raises(ActionError, match="on my Mac"):
        KeepAwake().act("on", vorssaint=True)
