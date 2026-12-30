"""Something goes wrong and Jarvis carries on: a bug in one answer, a speaker or microphone that is unplugged,
a router that never answers, a ChatGPT server that was down for a while."""
import sys
import threading
import time
import types

import pytest

from jarvis import main as jmain
from jarvis import voice_in
from jarvis.actions import Action, ActionRunner, Plan
from jarvis.codex_server import CodexServer
from jarvis.config import load_config
from jarvis.reminders import Reminders
from jarvis.voice_in import FRAME, record_utterance
from jarvis.voice_out import PLAYING

from test_actions import FakeOutlook, FakePC
from test_convlog import Speaker, brain_with_log, lines
from test_voice import ToneSpeaker, frame_at
from test_voice_loop import ANSWER, Q, talk

CFG = load_config()
LONG = "tell me something about the history of rome in detail"


# ---------- one bad exchange ----------
def test_a_crash_in_one_answer_does_not_end_the_voice_loop(monkeypatch):
    real, crashes = jmain._respond, iter([True])

    def flaky(*a, **k):
        if next(crashes, False):
            raise KeyError("a bug")
        return real(*a, **k)
    monkeypatch.setattr(jmain, "_respond", flaky)
    said, _, _ = talk(monkeypatch, [Q, Q], one_breath=[True, True])
    assert said[0] == "I don't know why. I'll wait. Check what finished before asking again." and said[-1] == ANSWER


def test_speech_recognition_failing_once_is_asked_again(monkeypatch):
    said, waits, _ = talk(monkeypatch, [RuntimeError("out of memory"), Q], one_breath=[True])
    assert len(said) == 2 and said[1] == ANSWER and len(waits) == 1  # asked again, with no second "Hey Jarvis"


def test_a_crash_does_not_end_typing_mode(monkeypatch, tmp_path):
    typed = iter(["what broke", "what time is it", "quit"])
    monkeypatch.setattr("builtins.input", lambda *_: next(typed))
    brain, log = brain_with_log(tmp_path)
    real = brain.instant
    brain.instant = lambda text: real(text) if "broke" not in text else 1 / 0
    jmain._shutdown.clear()
    sp = Speaker()
    jmain.run_text(brain, sp)
    assert sp.said[0] == "I don't know why. I'll wait. Check what finished before asking again." and sp.said[1].startswith("It's")
    assert any("ZeroDivisionError" in str(e) for e in lines(tmp_path))


# ---------- the router ----------
def test_a_router_that_hangs_is_not_waited_for(monkeypatch, tmp_path):
    brain, _ = brain_with_log(tmp_path)
    monkeypatch.setattr(jmain, "ROUTER_SECONDS", 0.2)
    monkeypatch.setattr(brain, "route", lambda text: time.sleep(5))
    sp, started = Speaker(), time.time()
    jmain.respond(brain, sp, LONG)
    assert sp.said[-1] == "Forty two, sir." and time.time() - started < 4


def test_a_router_that_crashes_leaves_the_usual_route(monkeypatch, tmp_path):
    brain, _ = brain_with_log(tmp_path)
    monkeypatch.setattr(brain, "route", lambda text: 1 / 0)
    sp = Speaker()
    jmain.respond(brain, sp, LONG)
    assert sp.said[-1] == "Forty two, sir."


def test_a_long_wait_is_never_silent():
    waits, sp = [], Speaker()

    def ready(timeout):
        waits.append(timeout)
        return len(waits) > 6
    jmain._fill_silence(ready, CFG.routes["chat"], sp, "sir", after=1)
    assert None not in waits and len(sp.said) == 6


# ---------- the speaker ----------
class Device:
    """sounddevice.OutputStream that breaks after so many blocks, `times` times over."""
    def __init__(self, after, times):
        self.after, self.times, self.opened, self.written = after, times, 0, 0

    def __call__(self, **kw):
        self.opened += 1
        dev, left = self, [self.after]

        class Stream:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                pass

            def abort(self):
                pass

            def write(self, piece):
                if dev.times and not left[0]:
                    dev.times -= 1
                    raise OSError("the device is gone")
                left[0] -= 1
                dev.written += len(piece)
        return Stream()


def test_a_speaker_unplugged_mid_sentence_carries_on_through_the_next_one(monkeypatch):
    dev = Device(after=3, times=1)
    monkeypatch.setitem(sys.modules, "sounddevice", types.SimpleNamespace(OutputStream=dev))
    s = ToneSpeaker()
    s.say("One. Two.")
    assert dev.opened == 2 and dev.written == s.sample_rate  # both sentences, all of each
    assert not s.speaking.is_set()


def test_with_no_speaker_at_all_the_answer_is_still_written_out(monkeypatch):
    monkeypatch.setitem(sys.modules, "sounddevice", types.SimpleNamespace(OutputStream=Device(after=0, times=99)))
    s, seen = ToneSpeaker(), []
    s.say(seen.append(p) or p for p in ["One.", "Two.", "Three.", "Four.", "Five.", "Six.", "Seven."])
    assert len(seen) == 7 and not s.speaking.is_set()


def test_cutting_in_leaves_no_thread_behind(monkeypatch):
    monkeypatch.setitem(sys.modules, "sounddevice", types.SimpleNamespace(OutputStream=Device(after=10 ** 9, times=0)))
    s, before = ToneSpeaker(), threading.active_count()
    s.on_level = lambda level: s.interrupt()
    s.say("One. Two. Three. Four. Five. Six. Seven. Eight.")
    s.resume()  # as the voice loop does at once
    deadline = time.time() + 2
    while threading.active_count() > before and time.time() < deadline:
        time.sleep(0.02)
    assert threading.active_count() <= before  # one of an earlier test may have ended meanwhile


# ---------- the microphone ----------
class Inputs:
    """sounddevice, where the microphone can be unplugged."""
    def __init__(self):
        self.plugged, self.open, self.restarts = True, [], 0

    def InputStream(self, callback, **_):
        if not self.plugged:
            raise OSError("no input device")
        s = types.SimpleNamespace(callback=callback, start=lambda: None, stop=lambda: None, close=lambda: None)
        self.open.append(s)
        return s

    def _terminate(self):
        self.restarts += 1

    def _initialize(self):
        pass


def test_a_microphone_that_goes_quiet_is_opened_again(monkeypatch):
    sd, news = Inputs(), []
    monkeypatch.setitem(sys.modules, "sounddevice", sd)
    monkeypatch.setattr(voice_in, "MIC_GONE", 0.1)
    monkeypatch.setattr(voice_in, "MIC_RETRY", 0.1)
    mic = voice_in.Microphone(on_change=news.append)
    sd.plugged = False
    frames = mic.frames()
    assert not next(frames).any() and news == [False]  # silence, so nothing waiting on a frame hangs
    assert record_utterance(mic, 0.5, start_timeout=0.3) is None
    sd.plugged = True
    deadline = time.time() + 3
    while len(sd.open) < 2 and time.time() < deadline:
        next(frames)
    sd.open[-1].callback(frame_at(0.2).reshape(-1, 1), FRAME, None, None)
    while not next(frames).any():
        assert time.time() < deadline
    assert news == [False, True] and sd.restarts  # Windows' list of devices was read again


def test_a_microphone_is_not_reopened_while_he_talks_through_the_same_sound_system(monkeypatch):
    sd = Inputs()
    monkeypatch.setitem(sys.modules, "sounddevice", sd)
    monkeypatch.setattr(voice_in, "MIC_GONE", 0.05)
    monkeypatch.setattr(voice_in, "MIC_RETRY", 0.05)
    mic = voice_in.Microphone()
    sd.plugged = False
    frames = mic.frames()
    with PLAYING:
        for _ in range(6):
            next(frames)
        assert not sd.restarts
    for _ in range(6):
        next(frames)
    assert sd.restarts


# ---------- ChatGPT's server ----------
def test_a_server_that_was_down_is_tried_again_later(monkeypatch, tmp_path):
    starts, up = [], []

    def server(command):
        starts.append(1)
        if not up:
            raise OSError("down")
        return types.SimpleNamespace(alive=True, ask=lambda prompt, **k: "from the server", close=lambda: None)
    monkeypatch.setattr("jarvis.codex_server.AppServer", server)
    c = CodexServer(workdir=tmp_path, fallback=lambda prompt, **k: "from exec")
    for _ in range(5):
        assert c("hi", model="m") == "from exec"
    assert len(starts) == 3  # then left alone for a while
    up.append(1)
    c.retry_at = time.monotonic() - 1
    assert c("hi", model="m") == "from the server" and c.failures == 0


# ---------- reminders ----------
def test_reminders_survive_a_save_cut_short(tmp_path, monkeypatch):
    path = tmp_path / "r.json"
    r = Reminders(path)
    r.handle("remind me to call mum tomorrow at 5")
    before = path.read_text(encoding="utf-8")
    from pathlib import Path
    real = Path.write_text

    def cut(self, text, **k):
        real(self, text[:10], **k)
        raise OSError("the power went")
    monkeypatch.setattr(Path, "write_text", cut)
    r.handle("remind me to call dad tomorrow at 6")
    assert path.read_text(encoding="utf-8") == before


# ---------- acting without a yes ----------
def runner(heard="send it", **kw):
    r = ActionRunner(FakePC(), FakeOutlook(), settle_seconds=0, **kw)
    r.heard = heard
    return r


@pytest.mark.parametrize("keys", ["ctrl+enter", "alt+s", "shift+delete"])
def test_keys_that_send_or_delete_wait_for_a_yes(keys):
    r = runner("tell Omar I'm on my way")
    said = r.run(Plan(actions=[Action("switch_to", "Outlook"), Action("press_keys", keys)]))
    assert said.endswith("?") and ("press", keys) not in r.pc.calls
    r.answer_pending("yes")
    assert ("press", keys) in r.pc.calls


def test_keys_he_named_himself_are_just_pressed():
    r = runner("press control enter")
    r.run(Plan(actions=[Action("press_keys", "ctrl+enter")]))
    assert ("press", "ctrl+enter") in r.pc.calls


# ---------- music and the speaker ----------
def test_music_on_the_speaker_is_not_a_song_called_that():
    import test_sound

    r = runner("play some music on the speaker")
    r.sound, _ = test_sound.sound()
    assert r.quick("play some music on the speaker")
    assert [c[0] for c in r.pc.calls if c[0] in ("media", "play_music")] == ["media"]  # moved there, and playing


# ---------- starting up ----------
def test_the_voice_loads_while_speech_recognition_does():
    go = threading.Event()
    voice = jmain._meanwhile(lambda: go.wait(2) and "loaded")  # returns at once
    go.set()
    assert voice() == "loaded"


def test_speech_recognition_loads_on_the_main_thread(monkeypatch, tmp_path):
    """Loaded on another, it makes Windows end Python with a crash when Jarvis quits."""
    where = {}

    class Loaded(Exception):
        pass

    def ears(*a):
        where["ears"] = threading.current_thread()
        raise Loaded
    monkeypatch.setattr(jmain, "_load_ears", ears)
    monkeypatch.setattr(jmain, "make_speaker", lambda *a: where.setdefault("voice", threading.current_thread()))
    monkeypatch.setattr(jmain, "Brain", lambda *a, **k: types.SimpleNamespace(warm=lambda: None))
    cfg = types.SimpleNamespace(raw={"hud": {"weather": False}, "speed": {"cache_hours": 0}}, codex={}, voice={},
                          path=lambda p: tmp_path / p)
    monkeypatch.setattr("jarvis.focus.make_focus", lambda *a: None)
    with pytest.raises(Loaded):
        jmain._run(types.SimpleNamespace(route_only=None, mode="wakeword", mute=False, no_hud=True), cfg, None)
    assert where["ears"] is threading.main_thread()


def test_a_failure_while_loading_is_not_lost():
    voice = jmain._meanwhile(lambda: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        voice()


# ---------- mute ----------
@pytest.mark.parametrize("how, silent", [("mute", True), ("unmute", False)])
def test_mute_mutes_and_unmute_unmutes_whatever_it_was(how, silent):
    """The mute key only switches back and forth: "mute" on a muted PC turned the sound on."""
    from jarvis.actions import pc as desktop

    p, tapped, calls = desktop.WindowsPC(), [], []
    p.tap = lambda *a: tapped.append(a)
    p.set_mute = calls.append
    p.volume(how)
    assert calls == [silent] and not tapped


def test_mute_falls_back_to_the_key_when_windows_wont():
    from jarvis.actions import pc as desktop

    p, tapped = desktop.WindowsPC(), []

    def no(silent):
        raise desktop.ActionError("no")
    p.tap, p.set_mute = lambda *a: tapped.append(a[0]), no
    p.volume("mute")
    assert tapped == ["volume_mute"]


def test_a_computer_without_a_microphone_is_one_where_it_has_yet_to_be_plugged_in(monkeypatch, capsys):
    sd, news = Inputs(), []
    sd.plugged = False
    monkeypatch.setitem(sys.modules, "sounddevice", sd)
    monkeypatch.setattr(voice_in, "MIC_RETRY", 0.0)
    with pytest.raises(OSError):
        voice_in.Microphone()  # the setup asks, to say so
    mic = voice_in.Microphone(on_change=news.append, wait=True)
    assert not mic.there and mic.silent_for() == 0
    frames = mic.frames()
    for _ in range(3):
        assert not next(frames).any()
    assert not news and capsys.readouterr().out.count("no microphone") == 1  # not said again at every try
    mic.close()
    sd.plugged = True
    next(frames)
    assert mic.there and news == [True]
