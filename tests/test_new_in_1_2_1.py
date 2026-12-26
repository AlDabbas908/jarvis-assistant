"""What came with 1.2.1, all on at once: a yes, a no, an "undo that" and a phone each reach the one they are meant for."""
import types

import pytest
import test_app_manager
import test_changed
import test_new_pc
import test_privacy_sweep
from together import everything, owner

from jarvis import main, pc_state
from jarvis.actions.power import DOES, KIND
from jarvis.app_running import Look
from jarvis.changed_back import Back
from jarvis.privacy_sweep import PrivacySweep
from jarvis.privacy_switches import WindowsSwitches
from jarvis.reminders import Reminder


@pytest.fixture
def brain(tmp_path, monkeypatch):
    b, _ = everything(tmp_path, monkeypatch)
    b.apps.installer = test_app_manager.Fake(tmp_path, test_app_manager.UPS)
    b.actions.pc.refresh_apps = lambda: []
    b.apps.look = lambda: Look([], [])
    c, screens = b.changed, {test_changed.SCREEN: "2560 by 1440 at 165 hertz"}
    monkeypatch.setattr(pc_state, "screen_modes", lambda: dict(screens))
    c.state, c.clock, c.now = test_changed.pc(tmp_path), test_changed.NOW, lambda: c.clock
    c.back = Back(c.state.registry, run=None, screens=lambda: dict(screens))
    test_changed.watched(b)
    c.state.registry.set("HKCU", test_changed._CV + r"\Run", Steam="x", Discord="y", Overlay="z")  # it starts with the PC since a day
    b.registry = test_privacy_sweep.Registry()
    pc = types.SimpleNamespace(apps=lambda: [], _start=lambda page: None)
    me = {test_privacy_sweep.ME.casefold()}
    b.privacy = PrivacySweep(b, WindowsSwitches(pc, b.registry, running=lambda: me, mine=me, version=(19045, 7943), describe=lambda p: ""), now=lambda: test_privacy_sweep.NOW)
    test_new_pc.knows(b.new_pc)
    return b


def say(b, text):
    d = b.local_route(text) if (told := b.instant(text)) is None else None
    return told.text if told else b.answer(text, d).text


def did(b) -> tuple:
    """What was really done: installed, repaired, switched off, kept from starting, set up."""
    starts = b.changed.state.starts()
    return (len(b.apps.installer.did), len(b.actions.repairs.side.did), len(b.registry.writes), sum(v[0] == "Overlay" and v[1] == "off" for v in starts.values()), len(b.new_pc.jobs))


ASKS = {"install OBS": 0, "I have no sound": 1, "do a privacy sweep": 2, "my PC was fine yesterday": 3, "set this computer up like my old PC": 4}


@pytest.mark.parametrize("first", ASKS)
@pytest.mark.parametrize("then", ASKS)
def test_a_yes_does_only_what_was_asked_last(brain, first, then):
    if first == then:
        pytest.skip("one question")
    brain.actions.repairs.side.vol[1] = True
    say(brain, first), say(brain, then)
    assert did(brain) == (0, 0, 0, 0, 0)
    say(brain, "yes")
    assert [bool(n) for n in did(brain)] == [i == ASKS[then] for i in range(5)]


@pytest.mark.parametrize("ask", ASKS)
def test_nothing_is_done_after_asking_whether_it_can_be_trusted(brain, ask):
    brain.actions.repairs.side.vol[1] = True
    say(brain, ask)
    assert "isn't proof" in say(brain, "is it legit?")
    assert brain.instant("yes") is None and did(brain) == (0, 0, 0, 0, 0)


@pytest.mark.parametrize("ask", ["install OBS", "set this computer up like my old PC"])
def test_a_yes_from_the_phone_installs_nothing(brain, ask):
    say(brain, ask)
    brain.away_speaker = object()
    assert "when you're at" in say(brain, "yes") and did(brain) == (0, 0, 0, 0, 0)
    brain.away_speaker = None
    say(brain, ask), say(brain, "yes")
    assert any(did(brain))


def test_which_one_is_not_answered_from_the_phone(brain):
    assert "Which one" in say(brain, "install sketchpad")
    brain.away_speaker = object()
    assert "when you're at" in say(brain, "the first one") and brain.apps.installer.did == []


def test_undo_that_goes_no_further_back_than_the_last_thing(brain):
    brain.actions.repairs.side.vol[1] = True
    say(brain, "I have no sound"), say(brain, "yes")
    say(brain, "install OBS"), say(brain, "yes")
    assert "can't take back" in say(brain, "undo that") and brain.actions.repairs.side.vol[1] is False


def test_how_the_install_is_going_is_also_the_setup(brain):
    say(brain, "set this computer up like my old PC"), say(brain, "yes")
    assert "apps are done" in say(brain, "how's the install going?")
    assert "Stopped" in say(brain, "stop installing")


@pytest.mark.parametrize("off", ["shut down my PC", "restart my PC"])
def test_a_shutdown_owns_up_to_what_is_going_in(brain, off):
    assert "halfway" not in say(brain, off)
    brain.apps.busy, brain.apps.at = "installing", (1, 1, "OBS Studio")
    assert "I'm still installing OBS Studio, and stopping that halfway can break it" in say(brain, off)
    assert "halfway" not in say(brain, "put my PC to sleep")
    brain.apps.busy = ""
    say(brain, "set this computer up like my old PC"), say(brain, "yes")
    brain.new_pc.jobs[-1].update(state="running", at="Obsidian")
    assert "I'm still installing Obsidian" in say(brain, off)


def always(b):
    b.always_allow._since, b.always_allow._until = b.always_allow.now(), None
    b.always_allow.ask = lambda prompt, **k: '{"asked_for": true, "why": "said so"}'
    b.actions.last_moment.source = "voice"


def test_always_allow_does_not_break_off_an_install(brain, monkeypatch):
    went = []
    monkeypatch.setattr(brain.actions.power, "_go", lambda what: went.append(what) or "Off.")
    always(brain)
    brain.apps.busy, brain.apps.at = "installing", (1, 1, "OBS Studio")
    assert "halfway" in say(brain, "shut down my PC") and not went and brain.actions.awaiting()
    brain.actions._drop_pending()
    brain.apps.busy = ""
    say(brain, "shut down my PC")
    assert went == ["shutdown"]


def test_a_shutdown_set_earlier_waits_for_an_install(brain, monkeypatch):
    power, went = brain.actions.power, []
    monkeypatch.setattr(brain.actions.pc, "power", lambda *a: went.append(a), raising=False)
    r = Reminder(power.now().isoformat(), KIND, DOES["shutdown"])
    brain.apps.busy, brain.apps.at = "updating", (1, 1, "OBS Studio")
    assert "still updating OBS Studio" in power.due(r) and not went
    brain.apps.busy = ""
    assert "in one minute" in power.due(r) and went


def test_always_allow_does_not_update_what_may_be_open(brain):
    always(brain)
    brain.apps.look = lambda: None
    assert "save your work" in say(brain, "update all my apps") and brain.apps.installer.did == [] and brain.actions.awaiting()


@pytest.mark.parametrize("who", ["away_speaker", "on_schedule", "perhaps_not_me"])
def test_he_asks_first_when_it_may_not_be_the_user_who_said_it(brain, who):
    setattr(brain, who, object())
    assert brain.changed._stop("stop overlay starting with my pc") == "Shall I stop Overlay starting with your PC?" and did(brain)[3] == 0


def test_the_failed_ones_are_not_tried_again_from_the_phone(brain):
    say(brain, "set this computer up like my old PC"), say(brain, "yes")
    job = brain.new_pc.jobs[-1]
    job.update(state="done", ended=brain.new_pc.now().isoformat())
    for a in job["apps"]:
        a["state"] = "failed"
    brain.away_speaker = object()
    assert "when you're at it" in say(brain, "try the failed ones again") and len(brain.new_pc.jobs) == 1


def test_leaving_in_the_middle_of_an_install_says_so(brain):
    from test_typed_commands import Speaker

    brain.apps.busy, brain.apps.at = "installing", (1, 1, "OBS Studio")
    speaker, log = Speaker(), types.SimpleNamespace(write=lambda *a, **k: None)
    bus = types.SimpleNamespace(publish=lambda *a, **k: None, state="idle")
    try:
        main.handle_command("quit", "goodbye Jarvis", brain, speaker, bus, log)
    except Exception as e:  # what closes him needs more of him than there is here
        print(e)
    assert "I was still installing OBS Studio" in " ".join(speaker.said)


@pytest.mark.parametrize("said, whose", [
    ("Discord won't open", "fix_pc"), ("Windows Update won't work", "fix_pc"), ("is OBS legit?", "-> scam_check"), ("back up my IAs", "backups"), ("save my setup to a USB stick", "new_pc"), ("use my USB stick for backups", "backups"),
    ("help Mum fix her printer", "friend_help"), ("stop Discord starting with my PC", "what_changed"), ("stop Zoom using my camera", "privacy_sweep"), ("stop the backup", "backups"), ("put my game settings back", "game_tuner"),
    ("is there a way to change your voice?", "style"), ("which apps need updating?", "apps"), ("what was installed yesterday?", "what_changed"), ("my game is lagging", "quick_command pc_health"), ("make this game run smoother", "game_tuner")])
def test_who_takes_it(brain, said, whose):
    got = owner(brain, said)
    assert got.startswith(whose), got
