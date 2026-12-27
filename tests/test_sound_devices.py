"""The microphone and the speaker the user chooses for him alone (sound_devices.py), and choosing them by asking (sound_choice.py)."""
import sys
import types

import pytest

from jarvis import sound_devices, voice_in, voice_out
from jarvis.actions.sound import Output
from jarvis.hum_audio import play_file  # noqa: F401  (it goes by HIS.playing)
from jarvis.mic_watch import MicWatch
from jarvis.sound_choice import ByVoice, parse
from jarvis.sound_devices import SoundDevices

RAZER, WEBCAM = "Microphone (Razor Desk V2 X)", "Microphone (Phone Webcam)"
HEADSET, TWIN, TV = "Headphones (Blue Headset 900 Stereo)", "Headset (Blue Headset 900 Hands-Free AG Audio)", "BIGSCREEN (High Definition Audio)"


class Computer:
    """What is connected, and Windows' sound as sounddevice has it: a list that is only read at the start, by number."""
    def __init__(self, mics=(RAZER, WEBCAM), outputs=(HEADSET, TV)):
        self.mics, self.outs, self.reads, self.opened, self.busy = list(mics), list(outputs), 0, [], set()
        self.default = types.SimpleNamespace(hostapi=0)
        self._initialize()

    def inputs(self):
        return [Output(n, n) for n in self.mics]

    def outputs(self):
        return [Output(n, n) for n in self.outs]

    def snapshot(self):
        return tuple(self.mics), tuple(self.outs)

    def _terminate(self):
        self.reads += 1

    def _initialize(self):
        rows = [("Mapper - Input", 1, 0), *((n[:31], 1, 0) for n in self.mics), ("Mapper - Output", 0, 2), *((n[:31], 0, 2) for n in self.outs), (HEADSET, 0, 2)]
        self.list = [{"name": n, "max_input_channels": i, "max_output_channels": o} for n, i, o in rows]

    def query_hostapis(self):
        return [{"name": "MME", "devices": list(range(len(self.list) - 1))}, {"name": "Windows DirectSound", "devices": [len(self.list) - 1]}]

    def query_devices(self, i):
        return self.list[i]

    def InputStream(self, callback, device=None, **_):
        name = "" if device is None else self.list[device]["name"]
        if name in self.busy:
            raise OSError("in use")
        self.opened.append(name)
        return types.SimpleNamespace(start=lambda: None, stop=lambda: None, close=lambda: None, callback=callback)


@pytest.fixture
def pc(monkeypatch):
    it, now = Computer(), [0.0]
    his = SoundDevices(it, it.snapshot, clock=lambda: now[0])
    it.his, it.now, it.voice = his, now, {"microphone": "", "speaker": ""}
    his.follow(types.SimpleNamespace(voice=it.voice, raw={"sound": {"headphones": ["Blue Headset"], "speakers": []}}))
    monkeypatch.setitem(sys.modules, "sounddevice", it)
    monkeypatch.setattr(sound_devices, "IS_WINDOWS", True)
    monkeypatch.setattr(voice_out, "IS_MAC", False)
    for module in (voice_in, voice_out):
        monkeypatch.setattr(module, "HIS", his)
    return it


def listen(pc):
    pc.his.mic = voice_in.Microphone()
    return pc.his.mic


# ---------- opening them ----------
def test_with_nothing_chosen_all_is_as_the_computer_has_it(pc):
    mic = listen(pc)
    assert pc.opened == [""] and mic.on == "" and pc.list[voice_out.output_device(pc)]["name"] == "Mapper - Output"
    pc.mics.pop()
    assert pc.his.look() and pc.reads == 0 and len(pc.opened) == 1  # and nothing is looked after


def test_the_chosen_ones_are_opened_by_the_name_windows_cuts_short(pc):
    pc.voice.update(microphone=WEBCAM, speaker=HEADSET)
    mic = listen(pc)
    assert pc.opened == [WEBCAM[:31]] and mic.on == WEBCAM
    assert pc.list[voice_out.output_device(pc)]["name"] == HEADSET[:31] != HEADSET and pc.his.using["voice"] == HEADSET


def test_choosing_another_moves_him_at_once_even_while_he_is_busy(pc):
    mic = listen(pc)
    pc.his.busy = lambda: True
    pc.voice["microphone"] = RAZER
    assert not pc.his.look() and mic.on == ""  # by himself he waits
    pc.his.chosen()
    assert pc.his.look() and mic.on == RAZER and pc.reads == 0
    pc.voice["microphone"] = ""
    pc.his.chosen()
    assert pc.his.look() and mic.on == "" and pc.opened[-1] == ""


def test_unplugged_he_uses_the_computers_and_goes_back_once_it_returns(pc):
    pc.voice.update(microphone=RAZER, speaker=HEADSET)
    mic = listen(pc)
    pc.mics.remove(RAZER)
    pc.outs.remove(HEADSET)
    assert voice_out.output_device(pc) == next(i for i, d in enumerate(pc.list) if d["name"] == "Mapper - Output")  # not whatever has that number now
    assert pc.his.look() and mic.on == "" and pc.reads == 1
    assert pc.his.look() and pc.reads == 1 and len(pc.opened) == 2  # and that is that, until it is back
    pc.mics.append(RAZER)
    pc.outs.append(HEADSET)
    pc.his.busy = lambda: True
    assert not pc.his.look() and mic.on == ""
    pc.his.busy = lambda: False
    assert pc.his.look() and mic.on == RAZER and pc.reads == 2 and pc.his.number(pc, "voice") is not None


def test_portaudio_is_never_started_again_under_a_sound_of_his(pc):
    pc.voice["speaker"] = HEADSET
    listen(pc)
    pc.outs.insert(0, "New (thing)")
    with voice_out.PLAYING:
        assert not pc.his.look()
    with pc.his.playing():
        assert not pc.his.look() and pc.reads == 0
    assert pc.his.look() and pc.reads == 1


def test_one_that_wont_open_is_left_for_a_while(pc):
    pc.busy.add(RAZER[:31])
    pc.voice["microphone"] = RAZER
    mic = listen(pc)
    assert mic.on == "" and pc.opened == [""] and mic.there
    assert pc.his.look() and len(pc.opened) == 1
    pc.busy.clear()
    pc.now[0] += sound_devices.LET_BE + 1
    assert pc.his.look() and mic.on == RAZER


def test_one_portaudio_hasnt_got_isnt_tried_every_few_seconds(pc):
    pc.voice["microphone"] = WEBCAM
    pc.list = [d for d in pc.list if d["name"] != WEBCAM[:31]]
    listen(pc)
    for _ in range(5):
        pc.his.look()
        pc.now[0] += 3600
    assert len(pc.opened) == 2
    pc.outs.append("New (thing)")
    assert pc.his.look() and pc.reads == 1 and pc.his.mic.on == WEBCAM  # the list read anew has it


def test_what_came_during_his_setup_is_seen(pc):
    pc.voice["microphone"] = "Microphone (New One)"
    pc.mics.insert(0, "Microphone (New One)")
    pc.his.follow(types.SimpleNamespace(voice=pc.voice, raw={}))  # his setup is over, and he starts
    assert pc.his.behind and listen(pc).on == ""
    assert pc.his.look() and pc.his.mic.on == "Microphone (New One)"


def test_the_list_isnt_read_while_his_microphone_may_be_opening(pc):
    pc.voice["speaker"], pc.his.hears = HEADSET, True
    pc.outs.insert(0, "New (thing)")
    assert not pc.his.look() and pc.reads == 0
    listen(pc)
    assert pc.his.look() and pc.reads == 1


def test_a_sound_that_begins_just_then_keeps_the_list_as_it_is(pc):
    pc.outs.insert(0, "New (thing)")
    with pc.his.playing():
        pc.his.read_again(pc)
    assert pc.reads == 0 and pc.his.behind


def test_two_windows_cant_tell_apart_are_left_alone(pc):
    pro, lite = "Microphone (Very Long Named Desk Device Pro)", "Microphone (Very Long Named Desk Device Lite)"
    pc.mics = [pro, lite]
    pc._initialize()
    pc.his._remember()
    pc.voice["microphone"] = lite
    assert listen(pc).on == "" and pc.opened == [""] and "can't tell them apart" in pc.his.about("mic")
    assert pc.his.look() and len(pc.opened) == 1
    assert "can't tell" in ByVoice(lambda *a: pytest.fail("nothing was to change"), pc.his).handle("use the device pro mic")


def test_the_same_one_in_another_socket_is_still_it(pc):
    pc.mics[1] = "Microphone (2- Phone Webcam)"
    pc._initialize()
    pc.his._remember()
    pc.voice["microphone"] = WEBCAM
    assert listen(pc).on == "Microphone (2- Phone Webcam)"


def test_on_a_mac_the_names_are_whole(pc, monkeypatch):
    monkeypatch.setattr(sound_devices, "IS_WINDOWS", False)
    pc.list = [{"name": "MacBook Air Microphone", "max_input_channels": 1, "max_output_channels": 0}, {"name": "Someone's AirPods", "max_input_channels": 1, "max_output_channels": 0}, {}]
    pc.query_hostapis = lambda: [{"name": "Core Audio", "devices": [0, 1]}]
    pc.mics, pc.voice["microphone"] = ["MacBook Air Microphone", "Someone's AirPods"], "Someone's AirPods"
    assert pc.his.number(pc, "mic") == 1


def test_a_silent_one_that_was_chosen_is_told_about_as_such():
    said, mic = [], types.SimpleNamespace(silent_for=lambda: 30.0, silences=0, heard_anything=False, on="")
    watch = MicWatch(mic, said.append)
    watch.look()
    mic.on = WEBCAM
    watch.look()
    assert "sound settings" in said[0] and "the microphone you chose for me" in said[1] and len(said) == 2


# ---------- asking ----------
@pytest.mark.parametrize("said,kind,name", [
    ("Use the webcam microphone", "mic", WEBCAM), ("Jarvis, switch to the Razor mic please", "mic", RAZER), ("listen to me through the webcam", "mic", WEBCAM),
    ("change your microphone to the phone webcam", "mic", WEBCAM), ("use the razor desk as your microphone", "mic", RAZER), ("Go back to the usual microphone", "mic", ""),
    ("use my computer's own microphone", "mic", ""), ("talk through my headset", "voice", HEADSET), ("Speak to me on the bigscreen", "voice", TV), ("put your voice on the headset", "voice", HEADSET),
    ("use the bigscreen for your voice", "voice", TV), ("set your speaker to the bathroom radio", "voice", None), ("use your usual speaker", "voice", "")])
def test_choosing_by_voice(pc, said, kind, name):
    pc.outs.append(TWIN)
    kept = []
    answer = ByVoice(lambda k, v: kept.append((k, v)) or {"ok": True}, pc.his).handle(said)
    if name is None:
        assert not kept and "I can't find" in answer and "BIGSCREEN" in answer
    else:
        assert kept == [(f"voice.{sound_devices.KEYS[kind]}", name)] and answer


@pytest.mark.parametrize("said", [
    "use my headset", "put it on the speaker", "talk on Tuesday", "speak to me in Spanish", "mute your microphone", "change your voice to Emma", "use your usual voice", "stop Zoom using my microphone",
    "talk to me on my phone", "use the Blue Yeti microphone", "listen to me", "switch the mic to the Yeti", "use my microphone", "play your voice notes on the headset", "talk over the game", "speak through the chat", "hear me on the stream",
    "talk via audio", "speak on the computer", "talk to me through the computer", "use the computer to talk to me", "change your output to English"])
def test_what_is_something_else(pc, said):
    pc.mics.append("Microphone (Cam Pro Stream)")
    pc.outs += ["Headphones (Arc Seven Game)", "Headphones (Arc Seven Chat)"]
    assert ByVoice(lambda *a: pytest.fail("nothing was to change"), pc.his).handle(said) is None


def test_the_computer_is_the_way_back_once_one_was_chosen(pc):
    pc.voice["speaker"], kept = HEADSET, []
    assert ByVoice(lambda k, v: kept.append((k, v)) or {"ok": True}, pc.his).handle("talk to me through the computer") and kept == [("voice.speaker", "")]


def test_two_that_fit_are_asked_about(pc):
    pc.mics = ["Microphone (USB Audio One)", "Microphone (USB Audio Two)"]
    assert "There are 2 of those, sir: USB Audio One and USB Audio Two" in ByVoice(None, pc.his).handle("use the USB audio mic")


def test_which_one_it_is(pc):
    ask = ByVoice(None, pc.his)
    assert ask.handle("Which microphone are you using?").startswith("The microphone your computer uses, sir. There's Razor Desk V2 X and")
    pc.voice["speaker"] = HEADSET
    assert ask.handle("what are you talking through") .startswith("The Blue Headset 900, sir.")
    pc.outs.remove(HEADSET)
    assert "until the Blue Headset 900 is connected again" in ask.handle("which speaker do you use")
    assert parse("what microphones are there") == ("which", "mic", True)


# ---------- his settings, and the whole of him ----------
def test_the_settings_page_lists_them_and_says_when_one_is_gone(pc, monkeypatch, tmp_path):
    import shutil

    from jarvis import settings
    from jarvis.config import ROOT, load_config, read_settings

    monkeypatch.setattr(settings, "HIS", pc.his)
    shutil.copy(ROOT / "config.yaml", tmp_path)
    cfg = load_config(tmp_path / "config.yaml")
    his = settings.Settings(cfg, types.SimpleNamespace(actions=None))
    pc.his.follow(cfg)
    row = lambda: next(r for p in his.picture()["pages"] for r in p["rows"] if r["key"] == "voice.microphone")  # noqa: E731
    assert row()["options"] == [["", "Same as computer"], [RAZER, "Razor Desk V2 X"], [WEBCAM, "Phone Webcam"]] and row()["value"] == "" and not row()["waits"]
    assert his.change("voice.microphone", WEBCAM) == {"ok": True, "waits": False}
    assert pc.his.wanted("mic") == WEBCAM and pc.his._soon.is_set() and read_settings(tmp_path) == {"voice": {"microphone": WEBCAM}}
    assert not his.change("voice.microphone", "Microphone (Nobody's)")["ok"]
    pc.mics.remove(WEBCAM)
    assert row()["value"] == WEBCAM and "isn't connected" in row()["help"] and row()["options"][-1][0] == WEBCAM


def test_moving_all_sound_says_that_his_voice_stays():
    from test_sound import sound

    s, _ = sound()
    s.own_voice = lambda: HEADSET
    assert s.use("speaker") == "Sound's on the JBL Clip 5. My own voice stays on the Blue Headset 900." and "Blue Headset 900" in s.about()
