"""What came with 1.2.2, all on at once: each question gets its own yes, and what is private stays so while the screen is shared."""
import threading
import time
import types
from contextlib import suppress

import numpy as np
import pytest
from test_new_in_1_2_1 import say
from together import everything

from jarvis import game_server, main, mods
from jarvis.walkie import Heard, Turn


@pytest.fixture
def brain(tmp_path, monkeypatch):
    b, _ = everything(tmp_path, monkeypatch)
    return b


def showing(b, share=True):
    """The curtain is up on his own screen, as it is while the user shares theirs."""
    b.stage.bus.share = types.SimpleNamespace() if share else None
    b.stage.bus.showcase = {"show": {"cue": "sharing" if share else "ready"}}


# ---------- while the screen is shared ----------
def test_the_curtain_takes_his_insides_away(brain):
    say(brain, "take yourself apart")
    assert brain.stage.opened
    sent = []
    brain.stage.bus = types.SimpleNamespace(project=sent.append, character="jarvis")
    brain.stage.sharing("You're sharing your screen.")
    assert "opened" in sent[0] and sent[0]["opened"] is None


def test_a_doorbell_is_told_at_once(brain):
    """Everything else he says by himself waits until they have stopped sharing. A doorbell can't."""
    heard, share = [], brain.screen_share
    share.on = True
    brain.room_ears = types.SimpleNamespace()
    main._hear_the_room(brain, types.SimpleNamespace(), types.SimpleNamespace(), lambda text, **k: heard.append(share.hold(text, "")))
    brain.room_ears.tell("The doorbell just rang, sir.")
    assert heard == ["The doorbell just rang, sir."]
    assert share.hold("Omar wants to come on your Minecraft server.", "") is None and share.news


@pytest.mark.parametrize("share, why", [(True, "sharing your screen"), (False, "the show")])
def test_no_clean_slate_behind_the_curtain(brain, share, why):
    showing(brain, share)
    assert why in brain.clean_slate._not_now()


# ---------- mods, and a Minecraft server ----------
@pytest.mark.parametrize("said", ["add this mod to our Minecraft server", "put Sodium on the Minecraft server", "install WorldEdit on my Minecraft server", "can the Minecraft server have mods?",
                                  "can we use mods on the Minecraft server?"])
def test_the_server_takes_no_mods_and_says_so(brain, said):
    assert "takes no mods" in say(brain, said) and "add Sodium to Minecraft" in say(brain, said)


@pytest.mark.parametrize("said, kind", [("add Omar to the Minecraft server", "invite"), ("host a Minecraft server for us", "host"), ("add Sodium to Minecraft", None)])
def test_a_friend_is_no_mod(said, kind):
    assert getattr(game_server.understand(said), "kind", None) == kind


def test_the_way_in_that_came_with_him_is_not_fetched_again(tmp_path, monkeypatch):
    monkeypatch.setattr(game_server, "_own_kit", lambda: tmp_path / "his")
    monkeypatch.setattr(game_server.urllib.request, "urlopen", lambda *a, **k: pytest.fail("fetched"))
    assert game_server.fetch_kit(tmp_path / "iroh") == tmp_path / "his"


def test_nothing_is_closed_or_switched_off_while_a_mod_goes_in(brain):
    brain.mods.busy = "Sodium"
    assert "adding a mod" in brain.clean_slate._not_now()
    assert "adding Sodium" in say(brain, "shut down my PC")


# ---------- who is asked what ----------
ASKS = {"clean slate protocol": "clean", "host a Minecraft server for us": "licence", "shut down my PC": "off"}


@pytest.mark.parametrize("first", ASKS)
@pytest.mark.parametrize("then", ASKS)
def test_a_yes_does_only_what_was_asked_last(brain, monkeypatch, first, then):
    if first == then:
        pytest.skip("one question")
    did = []
    monkeypatch.setattr(brain.clean_slate, "_go", lambda slate: did.append("clean") or "Done.")
    monkeypatch.setattr(brain.game_server, "_who_am_i", lambda w: did.append("licence") or "Done.")
    monkeypatch.setattr(brain.actions.power, "_go", lambda what: did.append("off") or "Done.")
    say(brain, first), say(brain, then)
    assert not did
    say(brain, "yes")
    assert did == [ASKS[then]]


@pytest.mark.parametrize("said", ["Start typing", "Stop", "Play music", "Dictation"])
def test_an_order_is_nobody_in_a_group(brain, said):
    say(brain, "start a geography group project, due 15 January")
    brain.instant(said)
    assert all(p["people"] == [] or "Start Typing" not in p["people"] for p in brain.group_projects.kept.values())
    assert not any(said.split()[0].lower() in str(p["people"]).lower() for p in brain.group_projects.kept.values())


# ---------- a voice the user records ----------
def ready_to_record(b):
    b.voice_recording.hears = b.voice_recording.able = lambda: True
    b.voice_recording.voice.fetch = lambda: None


@pytest.fixture
def reader(brain, monkeypatch):
    monkeypatch.setattr("jarvis.voice_recording.cannot", lambda folder: "")
    ready_to_record(brain)
    assert "Shall I begin?" in say(brain, "record a voice for you")
    return brain.voice_recording


@pytest.mark.parametrize("between", ["what time is it", "I'm sharing my screen", "tell me about the French Revolution"])
def test_a_late_yes_starts_no_download(brain, reader, between):
    brain.instant(between)
    assert not reader.state
    brain.instant("ok")
    assert not reader.state


def test_a_yes_straight_after_starts_it(brain, reader):
    brain.instant("yes")
    assert reader.reading
    reader.stop()


def test_nothing_is_read_from_behind_the_curtain(brain, reader):
    showing(brain)
    assert "covered" in say(brain, "yes") and not reader.state
    assert "covered" in reader.handle("record a voice for you") and not reader.state


def test_no_recorded_voice_while_he_guards_or_there_is_a_show():
    from jarvis.voice_out import StreamingSpeaker

    s = StreamingSpeaker.__new__(StreamingSpeaker)
    s.recorded = types.SimpleNamespace(ready=True, say=lambda *a: "recorded", start=lambda: None)
    s.in_recorded, s.sample_rate = True, 24000
    assert s._in_recorded("Hello.", 1.0) == "recorded"
    s.not_recorded = lambda: True
    assert s._in_recorded("Hello.", 1.0) is None


def test_the_recorded_voice_makes_room_for_the_server(tmp_path, monkeypatch):
    import psutil

    from jarvis.recorded_voice import RecordedVoice

    v, free = RecordedVoice(tmp_path, None), [20 << 30]
    monkeypatch.setattr(psutil, "virtual_memory", lambda: types.SimpleNamespace(available=free[0]))
    v.start()
    v.aside(2048)
    assert v.wanted
    free[0] = 3 << 30
    v.aside(2048)
    assert not v.wanted
    v.back()
    assert v.wanted
    v.aside(2048), v.rest(), v.back()  # they chose another voice meanwhile
    assert not v.wanted


# ---------- what the second look found ----------
def test_install_it_is_about_the_mod_only_straight_away(brain):
    m = brain.mods
    m.agreed, m._just = (m.now() + mods.AGREED, object()), True
    assert m.understand("install it")[0] == "go"
    brain.instant("what time is it")
    assert (m.understand("ok install it") or ("",))[0] != "go" and m.understand("the game is closed")[0] == "go"


@pytest.mark.parametrize("said, job", [
    ("watch this with Omar and Sara", False), ("beam this clip to Omar and Sara", False), ("answer Omar and Sara for me when I'm gaming", False),
    ("take yourself apart and show me your memory", False), ("the research, the slides and the script", True), ("record the video and write the intro", True)])
def test_what_is_for_friends_is_no_job(brain, said, job):
    g = brain.group_projects
    say(brain, "start a geography group project, due 15 January")
    g._asked = ("jobs", next(iter(g.kept)), g.clock())
    assert bool(g._answered(said)) == job


@pytest.mark.parametrize("said, kind", [("install Sodium in my Minecraft world", None), ("install Sodium on my Minecraft server", "mods")])
def test_a_world_of_their_own_can_have_mods(said, kind):
    assert getattr(game_server.understand(said), "kind", None) == kind


def test_a_film_with_a_friend_is_no_empty_room(brain):
    assert not main._together(brain)
    brain.watch_together.room = types.SimpleNamespace(state="on")
    assert main._together(brain)


def test_the_window_they_watch_in_stays(brain):
    w = types.SimpleNamespace(exe="chrome.exe")
    assert not brain.clean_slate._watched(w)
    brain.watch_together.room = types.SimpleNamespace(state="on", who="x", player=types.SimpleNamespace(app="Chrome"))
    assert "watching something in it" in brain.clean_slate._watched(w)
    assert not brain.clean_slate._watched(types.SimpleNamespace(exe="WINWORD.EXE"))


@pytest.mark.parametrize("sharing", [True, False])
def test_a_match_is_told_while_the_screen_is_shared(brain, monkeypatch, sharing):
    heard, share = [], brain.screen_share
    share.on = sharing
    monkeypatch.setattr(brain.on_watch, "run", lambda: None)
    main._watch_screen(brain, types.SimpleNamespace(), lambda text, **k: heard.append((share.hold(text, "") if share.on else text, k["short"])))
    brain.on_watch.buzz("Your match is ready, sir. Omar is in the lobby.", "Your match is ready, sir.", 300)
    assert heard == [("Your match is ready, sir." if sharing else "Your match is ready, sir. Omar is in the lobby.", "Your match is ready, sir.")]


def test_no_code_for_the_remote_on_a_screen_that_others_see(brain, monkeypatch):
    r = brain.remote
    r.stage, r.hands, r.phone.phones = brain.stage, object(), [{"name": "iPhone", "key": "x"}]
    monkeypatch.setattr(r, "refuses", lambda: "")
    monkeypatch.setattr(r, "new_code", lambda mark: pytest.fail("a code came up"))
    showing(brain)
    assert "others can see your screen" in r.handle("use my phone as a remote")


# ---------- a friend's voice, and the microphone that goes to one ----------
class Bus:
    def __init__(self):
        self.muted, self.state, self.voice, self.seen, self.looking, self.call = {"voice": False, "mic": False}, "idle", False, [], True, threading.Event()

    def publish(self, kind, **what):
        self.seen.append((kind, what))

    def watched(self):
        return self.looking


class Ear:
    """Hears "Hey Jarvis" in a frame of ones."""

    def twin(self):
        return self

    def forget(self):
        pass

    def heard(self, frame):
        return frame[0] == 1


@pytest.fixture
def radio(brain):
    bus, said = Bus(), []
    brain.stage.overlay = None
    main._carry_voices(brain, types.SimpleNamespace(inner=types.SimpleNamespace(_play=1)), bus, lambda text, **k: said.append(text), (None, [Ear()]))
    brain.walkie.mic = types.SimpleNamespace(aside=None, name_only=None, there=True, noise_floor=50.0, _recent=[])
    return types.SimpleNamespace(w=brain.walkie, bus=bus, said=said)


def test_when_a_friend_may_be_heard(brain, radio):
    w, bus = radio.w, radio.bus
    assert w.may_hear() == "" and not w.why_not() and w.can_show() and w.quiet()
    bus.state = "thinking"
    assert w.may_hear() == "wait"
    bus.state = "listening"  # for a follow-up, and nobody says anything
    assert w.may_hear() == ""
    w.mic._recent = [np.full(1280, 5000, np.int16)]
    assert w.may_hear() == "wait"
    bus.state, w.mic.aside = "idle", print
    assert w.may_hear() == "wait"
    w.mic.aside = None
    bus.muted["voice"] = True
    assert w.may_hear() == "no" and not w.why_not()
    bus.muted.update(voice=False, mic=True)
    assert w.may_hear() == "" and w.why_not() == "my microphone is off"
    bus.muted["mic"] = False
    bus.looking = False
    assert not w.can_show()


def test_not_while_the_screen_is_shared_or_he_guards(brain, radio, monkeypatch):
    brain.screen_share.on = True
    monkeypatch.setattr(main, "_shared_screen", lambda b: True)
    assert radio.w.may_hear() == "no" and "sharing" in radio.w.why_not()
    monkeypatch.setattr(main, "_shared_screen", lambda b: False)
    monkeypatch.setattr(main, "_guarding", lambda b: True)
    assert radio.w.may_hear() == "no" and "guarding" in radio.w.why_not()


def test_the_phone_as_a_remote_opens_no_microphone(brain, radio):
    """It can type "talk to Omar" into his window, from another room."""
    brain.remote.on = {"name": "iPhone"}
    assert radio.w.why_not() == "your phone has the mouse and keyboard" and radio.w.may_hear() == ""
    brain.remote.on = None
    assert not radio.w.why_not()


def test_his_name_cuts_a_friend_off(brain, radio):
    w = radio.w
    w.listen_for_name(True)
    w.heard = Heard("x", 1, w.clock)
    w.heard.live = True
    assert w.holds() and main._together(brain)
    w.mic.name_only(np.zeros(1280, np.int16))
    time.sleep(0.1)
    assert not w.heard.cut.is_set() and not radio.bus.call.is_set()
    w.mic.name_only(np.ones(1280, np.int16))
    assert radio.bus.call.wait(5) and w.heard.cut.is_set()
    w.listen_for_name(False)
    assert w.mic.name_only is None
    w.heard = None


def test_a_doorbell_cuts_a_friend_off(brain, radio):
    """He couldn't say it before the friend had finished: their voice has the speakers."""
    w, brain.room_ears = radio.w, types.SimpleNamespace()
    main._hear_the_room(brain, types.SimpleNamespace(), radio.bus, lambda text, **k: radio.said.append((text, bool(w.heard and w.heard.cut.is_set()))))
    w.heard = Heard("x", 1, w.clock)
    w.heard.live = True
    w.heard.done.set()
    brain.room_ears.tell("The doorbell just rang, sir.")
    assert radio.said == [("The doorbell just rang, sir.", True)]
    w.heard = None


@pytest.mark.parametrize("kind, cut", [("timer", True), ("alarm", True), ("buzz", True), ("reminder", False)])
def test_what_else_a_friend_is_cut_off_for(brain, radio, monkeypatch, kind, cut):
    w = radio.w
    monkeypatch.setattr(main, "ALARM_TIMES", 1)
    w.heard = Heard("x", 1, w.clock)
    w.heard.live = True
    w.heard.done.set()
    speaker = types.SimpleNamespace(say=lambda *a, **k: None, wait=lambda *a, **k: None, chime=lambda *a, **k: None)
    with suppress(AttributeError):  # a made-up speaker, and only what comes before it matters here
        main.announcer(brain, speaker, radio.bus)("Something.", **{kind: True})
    assert w.heard.cut.is_set() == cut
    w.heard = None


def test_talk_to_two_isnt_who_is_in_the_group():
    from jarvis.group_projects import _FOR_OTHERS

    assert _FOR_OTHERS.match("Talk to Omar and Sara") and not _FOR_OTHERS.match("talk to the teacher, make the slides")


def test_stop_shuts_the_microphone_first(brain, radio):
    w = radio.w
    w.turn = turn = Turn("x", 1)
    turn.live = True
    assert main.handle_command("stop", "stop", brain, types.SimpleNamespace(), radio.bus)
    assert turn.over.is_set() and radio.bus.seen[-1][1]["text"].startswith("Your microphone is shut")
    w.turn = None


def test_a_goodbye_shuts_it_and_is_still_a_goodbye(brain, radio, monkeypatch):
    w = radio.w
    w.turn = turn = Turn("x", 1)
    turn.live, went_on = True, []
    monkeypatch.setattr(brain, "stop_screen", lambda: went_on.append(1))
    try:
        main.handle_command("quit", "goodbye", brain, types.SimpleNamespace(say=lambda *a, **k: None), radio.bus)
    except AttributeError:
        pass  # a made-up speaker, and only what comes before it matters here
    finally:
        main._shutdown.clear()
        w.turn = None
    assert turn.over.is_set() and went_on


def test_nobody_is_talked_to_by_a_job_or_a_phone(brain, radio):
    """Only the user, at this computer: what others ask in their name opens no microphone."""
    w, f = radio.w, {"id": "a" * 12, "name": "Omar", "sure": True}
    w.talk.friends.find, w.talk.friends.get = lambda n: f if n == "Omar" else None, lambda id: f
    w.kept[f["id"]] = {"id": "b" * 16, "state": "on"}
    started = []
    w._run_turn = started.append
    w.here = lambda: False
    assert "at the computer" in w.handle("talk to Omar") and not started and w.turn is None
