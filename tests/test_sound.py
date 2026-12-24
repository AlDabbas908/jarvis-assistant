"""Sending sound to the speaker or the headset, and hearing the user over music on the speaker."""
import json
import types

import numpy as np
import pytest

from jarvis.actions import Action, ActionError, ActionRunner, Plan, planner_prompt
from jarvis.actions.runner import TOOLS
from jarvis.router import local_route
from jarvis.actions import sound as jsound
from jarvis.actions.sound import Output, Sound
from jarvis.voice_in import BargeIn
from jarvis.voice_out import output_device

from test_actions import CFG, FakePC, runner
from test_voice import FakeMic, FakeSpeaker, _run
from test_voice_loop import ANSWER, Q, talk

JBL = Output("jbl", "Speakers (JBL Clip 5 Stereo)")
TV = Output("tv", "SAMSUNG (NVIDIA High Definition Audio)")
HEADSET = Output("head", "Headphones (LE-Skylarks Headset Stereo)")
CALLS = Output("calls", "Headset (Skylarks Headset Hands-Free AG Audio)")
MONITOR = Output("mon", "VG271 S (NVIDIA High Definition Audio)")
AIRPODS = Output("pods", "Headphones (moh's AirPods Stereo)")


class FakeWindows:
    """Windows' sound settings: what is connected, the one in use, and each program's own volume."""

    def __init__(self, *connected, on=HEADSET):
        self.connected, self.on = list(connected or (MONITOR, CALLS, HEADSET, TV, JBL)), on.id
        self.programs, self.playing = {}, False

    def outputs(self):
        return list(self.connected)

    def current(self):
        return self.on

    def switch(self, output_id):
        self.on = output_id

    def others_playing(self):
        return self.playing

    def volumes(self):
        return dict(self.programs)

    def set_volumes(self, levels):
        self.programs.update({k: v for k, v in levels.items() if k in self.programs})


def sound(*connected, on=HEADSET, game=None, **kw):
    windows = FakeWindows(*connected, on=on)
    return Sound(windows, speakers=["JBL Clip 5", "Samsung"], headphones=["Skylarks Headset"], game=lambda: game, **kw), windows


# ---------- choosing where ----------
def test_the_speaker_is_the_first_one_on_the_list_that_is_connected():
    s, w = sound()
    assert s.use("speaker") == "Sound's on the JBL Clip 5." and w.on == "jbl"
    s, w = sound(MONITOR, HEADSET, TV)
    assert s.use("the speakers") == "The JBL Clip 5 isn't connected, so sound's on the Samsung." and w.on == "tv"


def test_back_to_the_headset_never_picks_its_call_quality_twin():
    s, w = sound(on=TV)
    assert s.use("my headset") == "Sound's on your headset." and w.on == "head"


@pytest.mark.parametrize("said,where", [
    ("JBL", "jbl"), ("the JBL speaker", "jbl"), ("Samsung", "tv"), ("samsung output device", "tv"), ("skylarks headphones", "head"),
    ("the skylark headset", "head"), ("airpods", "pods")])
def test_a_device_can_be_named(said, where):
    s, w = sound(MONITOR, HEADSET, TV, JBL, AIRPODS, on=MONITOR)
    s.use(said)
    assert w.on == where


def test_says_so_when_it_is_not_connected():
    s, w = sound(MONITOR, HEADSET, TV)
    with pytest.raises(ActionError, match="The JBL Clip 5 isn't connected"):
        s.use("JBL")
    s, w = sound(MONITOR, HEADSET)
    with pytest.raises(ActionError, match="Neither the JBL Clip 5 nor the Samsung is connected"):
        s.use("speaker")
    with pytest.raises(ActionError, match="couldn't find"):
        s.use("bathroom radio")
    assert w.on == "head"


def test_with_no_names_set_it_goes_by_what_windows_calls_them():
    w = FakeWindows(MONITOR, CALLS, HEADSET, Output("spk", "Speakers (Realtek(R) Audio)"))
    s = Sound(w, game=lambda: None)
    s.use("speaker"); assert w.on == "spk"
    s.use("headphones"); assert w.on == "head"
    assert s.for_music() is None and w.on == "head"  # moving by itself needs a speaker named in the settings


# ---------- moving by itself for music ----------
def test_music_moves_to_the_speaker():
    s, w = sound()
    assert s.for_music() == "It's on the JBL Clip 5." and w.on == "jbl"
    assert s.for_music() is None  # there already


def test_music_stays_where_the_user_put_it_for_a_while():
    now = [1000.0]
    s, w = sound(clock=lambda: now[0])
    s.use("headset")
    assert s.for_music() is None and w.on == "head"
    now[0] += jsound.HOLD_SECONDS + 1
    assert s.for_music() and w.on == "jbl"


def test_music_does_not_take_a_games_sound_off_the_headset():
    s, w = sound(game="Rocket League")
    assert s.for_music() is None and w.on == "head"


def test_music_plays_anyway_with_no_speaker_connected():
    s, w = sound(MONITOR, HEADSET)
    assert s.for_music() == "No speaker's connected, so it's on your headset." and w.on == "head"


def test_moving_for_music_can_be_switched_off():
    s, w = sound(music_to_speaker=False)
    assert s.for_music() is None and w.on == "head"


# ---------- by voice ----------
class MusicPC(FakePC):
    broken = False

    def play_music(self, what):
        self.calls.append(("play", what, self.windows.on))
        if self.broken:
            raise ActionError("Nothing started playing.")
        return f"Playing {what}."

    def media(self, what):
        self.calls.append(("media", what, self.windows.on))


def hands(*connected, **kw):
    pc = MusicPC()
    s, pc.windows = sound(*connected, **kw)
    h = ActionRunner(pc, None, settle_seconds=0)
    h.sound = s
    return h, pc, pc.windows


@pytest.mark.parametrize("said", [
    "put it on the speaker", "Switch to the speaker", "Hey Jarvis, um, can you put the music on speaker please", "swap from my headset to the speaker",
    "switch the sound to the JBL", "play it on the speaker", "move this to the JBL", "use the speaker", "put this on speaker", "on the speaker",
    "switch my audio over to the JBL Clip 5"])
def test_to_the_speaker_with_no_model_call(said):
    h, pc, w = hands()
    assert h.quick(said) == "Sound's on the JBL Clip 5." and w.on == "jbl" and pc.calls == []


@pytest.mark.parametrize("said", [
    "back to my headset", "go back to my headphones", "put it back on my headset", "switch it back to my headphones", "use my headset"])
def test_back_to_the_headset_with_no_model_call(said):
    h, _, w = hands(on=JBL)
    assert h.quick(said) == "Sound's on your headset." and w.on == "head"


@pytest.mark.parametrize("said", [
    "switch to Samsung Notes", "switch to Word", "use the calculator", "go back to YouTube",
    "play a round of chess on the speaker", "write about the speaker", "put it on the speaker and play some Drake"])
def test_other_requests_do_not_move_the_sound(said):
    h, _, w = hands()
    h.quick(said)
    assert w.on == "head"


def test_a_song_and_where_to_play_it():
    h, pc, _ = hands()
    assert h.quick("play some Drake on the Samsung") == "Sound's on the Samsung. Playing Drake." and pc.calls == [("play", "Drake", "tv")]
    assert h.quick("play Fairuz on my headphones") == "Sound's on your headset. Playing Fairuz." and pc.calls[-1] == ("play", "Fairuz", "head")


def test_a_song_goes_to_the_speaker_by_itself_and_he_says_where():
    h, pc, _ = hands()
    assert h.quick("play some Drake") == "Playing Drake. It's on the JBL Clip 5."
    assert pc.calls == [("play", "Drake", "jbl")]
    assert h.quick("play Fairuz") == "Playing Fairuz."


def test_play_music_goes_to_the_speaker_but_a_video_stays_put():
    h, pc, _ = hands()
    h.heard = "resume the video"; h.quick("resume the video")
    assert pc.calls[-1] == ("media", "play", "head")
    h.heard = "play music"; h.quick("play music")
    assert pc.calls[-1] == ("media", "play", "jbl")


def test_sound_goes_back_if_the_song_would_not_play():
    h, pc, w = hands()
    pc.broken = True
    assert h.quick("play some Drake") == "Nothing started playing." and w.on == "head"


def test_a_plan_that_says_where_is_not_overruled():
    h, pc, w = hands()
    said = h.run(Plan(say="Right away.", actions=[Action("play_music", "Drake"), Action("sound_output", "headphones")]))
    assert pc.calls == [("play", "Drake", "head")] and w.on == "head" and "Playing Drake." in said


def test_without_sound_settings_nothing_changes():
    h = runner()
    assert h.sound is None and h.quick("switch to the speaker") != "Sound's on the JBL Clip 5."
    assert "sound_output" not in planner_prompt("x", user="sir", name="Jarvis")


def test_the_planner_knows_the_devices_and_where_sound_is():
    s, _ = sound()
    prompt = planner_prompt("x", user="sir", name="Jarvis", sound=s.about())
    assert "sound_output" in TOOLS and "- sound_output:" in prompt
    assert "JBL Clip 5, Samsung" in prompt and "Sound is on your headset now" in prompt.replace("the user's headset", "your headset")


@pytest.mark.parametrize("said", ["put it on the speaker", "switch the sound to my headset", "swap from my headset to the speaker", "back to my headphones"])
def test_routed_to_the_pc(said):
    assert local_route(said, CFG)


# ---------- his own voice ----------
def test_his_voice_follows_the_windows_setting(monkeypatch):
    """The first MME output is the Sound Mapper, which is whatever Windows uses at that moment."""
    monkeypatch.setattr("jarvis.voice_out.IS_MAC", False)
    sd = types.SimpleNamespace(
        query_hostapis=lambda: [{"name": "MME", "devices": [0, 1, 3, 4]}, {"name": "Windows WASAPI", "devices": [5]}],
        query_devices=lambda i: {"max_output_channels": 0 if i < 3 else 2})
    assert output_device(sd) == 3
    assert output_device(types.SimpleNamespace()) is None  # not Windows, or no answer: the usual one


def _barge(loud, level):
    mic, sp = FakeMic(), FakeSpeaker(0.1)
    barge = BargeIn(mic, sp, "voice", 3.0, loud=loud)
    barge.echo_gain = 0.05  # learnt on the headset, where none of his voice comes back
    sp.speaking.set()
    _run(barge, mic, level)
    return barge


def test_music_on_the_speaker_does_not_cut_him_off():
    assert _barge(lambda: ("head", False), [0.1] * 25).triggered.is_set()
    assert not _barge(lambda: ("jbl", True), [0.1] * 25).triggered.is_set()


def test_he_does_not_hear_himself_after_moving_to_the_speaker():
    where = ["head"]
    mic, sp = FakeMic(), FakeSpeaker(0.1)
    barge = BargeIn(mic, sp, "voice", 3.0, loud=lambda: (where[0], False))
    sp.speaking.set(); _run(barge, mic, [0.001] * 60); sp.speaking.clear(); _run(barge, mic, [0.001] * 3)
    assert barge.echo_gain < 0.5
    where[0] = "jbl"
    sp.speaking.set(); _run(barge, mic, [0.09] * 25)
    assert not barge.triggered.is_set()


# ---------- hearing the user over the music ----------
def test_other_programs_are_turned_down_and_back_up(tmp_path):
    s, w = sound(on=JBL, file=tmp_path / "d.json")
    w.programs = {"spotify": 1.0, "chrome": 0.5}
    w.playing = True
    s.quieten()
    assert w.programs == {"spotify": pytest.approx(0.15), "chrome": pytest.approx(0.075)}
    s.quieten()  # twice is once
    assert w.programs["spotify"] == pytest.approx(0.15)
    s.restore()
    assert w.programs == {"spotify": 1.0, "chrome": 0.5}


def test_a_volume_changed_meanwhile_is_left_alone(tmp_path):
    s, w = sound(on=JBL, file=tmp_path / "d.json")
    w.programs, w.playing = {"spotify": 1.0}, True
    s.quieten(); w.programs["spotify"] = 0.6; s.restore()
    assert w.programs == {"spotify": 0.6}


def test_volumes_come_back_after_a_crash(tmp_path):
    s, w = sound(on=JBL, file=tmp_path / "d.json")
    w.programs, w.playing = {"spotify": 0.8}, True
    s.quieten()
    again = Sound(w, speakers=["JBL Clip 5"], game=lambda: None, file=tmp_path / "d.json")
    left, w.programs = w.programs, {}
    again.restore()  # Spotify isn't open yet
    w.programs = left
    again.restore()
    assert w.programs == {"spotify": 0.8} and json.loads((tmp_path / "d.json").read_text()) == {}


def test_nothing_is_turned_down_on_the_headset(tmp_path):
    s, w = sound(file=tmp_path / "d.json")
    w.programs, w.playing = {"spotify": 1.0}, True
    s.quieten()
    assert w.programs == {"spotify": 1.0} and not s.noisy()


def test_a_windows_failure_never_stops_the_voice_loop(tmp_path):
    s, w = sound(on=JBL, file=tmp_path / "d.json")
    def broken(*a):
        raise OSError("no")
    w.current = w.volumes = w.others_playing = broken
    s.quieten(); s.restore()
    assert s.noisy() is False and s.around() == ("", False) and s.for_music() is None


class LoudRoom:
    """Stands in for Sound in the voice loop."""
    def __init__(self, noisy):
        self.is_noisy, self.log = noisy, []

    def noisy(self):
        return self.is_noisy

    def knows(self, where):
        return False

    def around(self):
        return "jbl", self.is_noisy

    def quieten(self):
        self.log.append("down")

    def restore(self):
        self.log.append("up")


def _talk_in(monkeypatch, noisy, heard=(Q, Q)):
    acts = runner()
    acts.sound = LoudRoom(noisy)
    said, waits, _ = talk(monkeypatch, list(heard), one_breath=[True, True, True], actions=acts)
    return said, waits, acts.sound


def test_with_music_on_the_speaker_he_waits_for_his_name_after_an_answer(monkeypatch):
    """Otherwise the next thing he hears, and answers, is the lyrics."""
    said, waits, room = _talk_in(monkeypatch, True)
    assert said == [ANSWER, ANSWER] and len(waits) == 3
    assert room.log[:3] == ["up", "down", "up"] and room.log[-1] == "up"
    _, waits, _ = _talk_in(monkeypatch, False)
    assert len(waits) == 1


def test_he_still_listens_for_the_answer_to_his_own_question(monkeypatch):
    _, waits, _ = _talk_in(monkeypatch, True, heard=("close spotify", "yes"))
    assert len(waits) == 2  # the first request, then goodbye: "yes" needed no "Hey Jarvis"


def test_settings(tmp_path):
    from jarvis.actions.sound import make_sound

    cfg = types.SimpleNamespace(raw={}, codex={}, path=lambda p: tmp_path / p)
    assert CFG.raw["sound"] == {"enabled": True, "speakers": [], "headphones": [], "music_to_speaker": True}
    assert make_sound(cfg, windows=FakeWindows()) is None  # an older config.yaml without the section
    cfg.raw["sound"] = {"speakers": "JBL Clip 5"}
    assert make_sound(cfg, windows=FakeWindows()).speakers == ["JBL Clip 5"]
    cfg.raw["sound"]["enabled"] = False
    assert make_sound(cfg, windows=FakeWindows()) is None


def test_music_is_turned_down_again_after_a_program_was_closed_while_the_user_talked(tmp_path):
    s, w = sound(on=JBL, file=tmp_path / "d.json")
    w.programs, w.playing = {"spotify": 1.0, "chrome": 0.5}, True
    s.quieten()
    del w.programs["spotify"]  # "close Spotify"
    s.restore()
    s.quieten()
    assert w.programs == {"chrome": pytest.approx(0.075)}
    w.programs["spotify"] = 0.15  # opened again, as Windows kept it
    s.restore()
    assert w.programs == {"chrome": 0.5, "spotify": 1.0}
    w.programs = {"chrome": 0.0}  # nothing to turn down this time
    s.quieten(); s.restore()
    w.programs = {"chrome": 1.0}
    s.quieten()
    assert w.programs == {"chrome": pytest.approx(0.15)}
