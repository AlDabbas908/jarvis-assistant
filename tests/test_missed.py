""" "What did he just say?" (missed.py), with sound made here: nothing is played and nothing is recorded."""
import json
import time
import types
from urllib.request import Request, urlopen

import numpy as np
import pytest

from jarvis.conversation import hidden, shown
from jarvis.hud.captions import corner
from jarvis.missed import KEEP, RATE, Heard, Minute, Missed, last_line, resampled, sentences

FILM = [(0.0, 3.0, "We should turn back."), (20.0, 23.0, "The storm is getting worse out there."), (23.5, 27.0, "If the bridge is out, we take the old road north.")]


def tone(seconds, loud=0.3):
    return (loud * np.sin(2 * np.pi * 440 * np.arange(int(seconds * RATE)) / RATE)).astype(np.float32)


class Clock:
    def __init__(self, at=1000.0):
        self.at = at

    def __call__(self):
        return self.at


def film(lines=FILM, ago=8.0, **more):
    """Listening, with these lines played, the last of which ended `ago` seconds back."""
    clock = Clock()
    m = Missed(user="sir", listen=lambda: None, mac=False, clock=clock, **more)
    m.on = True
    began = clock.at - ago - lines[-1][1]
    m.minute.add(tone(clock.at - began), clock.at)
    asked = []

    def hear(audio):
        """What speech recognition makes of the stretch it is given: whatever was said in it."""
        end = asked[-1]
        start = end - len(audio) / 16000
        return [(max(0.0, began + a - start), min(end, began + b) - start, t) for a, b, t in lines if began + b > start + 0.05 and began + a < end - 0.05]
    m.hear, take = hear, m.minute.take
    m.minute.take = lambda a, b: asked.append(b) or take(a, b)
    return m, clock


# ---------- the last minute ----------
def test_only_the_last_minute_is_kept():
    minute = Minute()
    for n in range(100):
        minute.add(np.full(RATE, n / 200, np.float32), 1000.0 + n)
    assert minute.held() <= KEEP * RATE
    assert minute.take(0, 1e9)[0] == pytest.approx(40 / 200, abs=0.01)


def test_a_stretch_is_found_by_its_time():
    minute = Minute()
    minute.add(np.concatenate((np.zeros(RATE * 5, np.float32), tone(2), np.zeros(RATE * 3, np.float32))), 1010.0)
    assert np.abs(minute.take(1005.1, 1006.9)).max() > 0.2
    assert np.abs(minute.take(1007.1, 1009.9)).max() == 0


def test_time_in_which_nothing_played_still_counts():
    minute = Minute()
    minute.add(tone(1), 1000.0)
    minute.add(tone(1), 1020.0)  # Windows gave nothing in between
    assert np.abs(minute.take(1001.0, 1018.5)).max() == 0
    assert np.abs(minute.take(1019.2, 1019.9)).max() > 0.2


def test_after_a_night_asleep_nothing_old_is_left():
    minute = Minute()
    minute.add(tone(30), 1000.0)
    minute.add(tone(1), 9000.0)
    assert np.abs(minute.take(0, 8998.0)).max(initial=0) == 0 and minute.held() <= KEEP * RATE


def test_resampling_keeps_the_sound_and_its_length():
    out = resampled(tone(2), RATE, 16000)
    assert len(out) == 32000 and out.dtype == np.float32
    assert np.argmax(np.abs(np.fft.rfft(out))) / 2 == pytest.approx(440, abs=1)


# ---------- which line ----------
def test_pieces_become_sentences():
    assert sentences([(0, 1, "If the bridge"), (1, 2, "is out, we go north."), (3, 4, "Now.")]) == [(0, 2, "If the bridge is out, we go north."), (3, 4, "Now.")]


def test_a_short_line_comes_with_the_one_before_it():
    assert last_line([(0, 2, "Where did you put the keys?"), (2.5, 3, "In the car.")])[2] == "Where did you put the keys? In the car."
    assert last_line([(0, 2, "Where did you put the keys?"), (9, 10, "In the car.")])[2] == "In the car."


def test_a_line_that_has_only_begun_isnt_it():
    assert last_line([(0, 3, "If the bridge is out, we take the old road north."), (3.2, 3.6, "But the")])[2] == "If the bridge is out, we take the old road north."


# ---------- asking ----------
@pytest.mark.parametrize("said", [
    "What did he just say?", "Hey Jarvis, what did she just say?", "wait, what did they just say", "what did the teacher just say?", "what did he say just now?", "What was that line?",
    "sorry, what did that guy just say?", "I missed that line", "what did I just miss?", "what did he say?", "what was the last thing she said?", "what did they say there?"])
def test_it_tells_the_line_and_how_long_ago(said):
    m, _ = film()
    assert shown(m.handle(said)) == "12 seconds ago: “If the bridge is out, we take the old road north.”"


@pytest.mark.parametrize("said", [
    "what did you just say?", "what did I just say?", "what did Abbas say?", "what did he say about the IA?", "what time is it?", "play some Drake", "play it again", "before that", "again",
    "stop listening", "what did Einstein say?", "listen to my chemistry class", "clip the last 30 seconds", "yes", "play the last song again", "what did he just say in that email?"])
def test_other_requests_are_left_alone(said):
    m, _ = film()
    assert m.handle(said) is None


def test_the_words_are_told_and_kept_nowhere():
    m, _ = film()
    said = m.handle("what did he just say?")
    assert "bridge" in shown(said) and "bridge" not in hidden(said)
    assert "bridge" not in hidden(m.card["text"]) and "bridge" in shown(m.card["text"]) and m.card["kind"] == "missed"


def test_what_was_playing_while_the_user_asked_doesnt_count():
    clock_woken = [0.0]
    m, clock = film(woken=lambda: clock_woken[0])
    clock_woken[0] = clock.at - 12.4  # called him as the bridge line began
    assert "storm" in shown(m.handle("what did he just say?"))


def test_further_back_each_time():
    m, _ = film()
    m.handle("what did he just say?")
    assert "The storm is getting worse" in shown(m.handle("and before that?", fresh=True))
    assert "We should turn back" in shown(m.handle("before that", fresh=True))
    assert "as far back" in m.handle("before that", fresh=True)


def test_the_last_so_many_seconds():
    m, _ = film()
    said = shown(m.handle("what did they say in the last 20 seconds?"))
    assert "storm" in said and "bridge" in said and "turn back" not in said


def test_nobody_spoke_or_nothing_played():
    m, _ = film()
    m.hear = lambda audio: []
    assert "nobody" in m.handle("what did he just say?").lower()
    m.minute.clear()
    assert "nothing" in m.handle("what did he just say?").lower()


def test_speech_recognition_failing_is_said():
    m, _ = film()

    def broken(audio):
        raise RuntimeError("no")
    m.hear = broken
    assert "couldn't make it out" in m.handle("what did he just say?")


# ---------- playing it again ----------
def test_playing_it_again_plays_just_that_line():
    m, _ = film()
    m.handle("what did he just say?")
    assert m.to_play() is None  # only when asked
    assert m.handle("play it again", fresh=True)
    piece = m.to_play()
    assert isinstance(piece, Heard) and "bridge" in piece
    assert len(piece.sound(24000)) / 24000 == pytest.approx(3.5, abs=1.0) and np.abs(piece.sound(24000)).max() > 0.2
    assert m.to_play() is None


@pytest.mark.parametrize("said", ["play that line again", "play what he just said", "play back the last 10 seconds", "let me hear that line again"])
def test_playing_it_without_being_told_first(said):
    m, _ = film()
    assert m.handle(said) and m.to_play() is not None


def test_the_line_is_gone_a_minute_later():
    m, clock = film()
    m.handle("what did he just say?")
    clock.at += KEEP + 1
    m.sweep()
    assert m.told is None
    m.minute.clear()
    m.handle("play it again", fresh=True)
    assert m.to_play() is None


def test_nothing_is_played_with_his_voice_muted():
    m, _ = film(muted=lambda: True)
    assert "muted" in m.handle("play what he just said") and m.to_play() is None


def test_his_voice_plays_a_piece_of_sound_as_it_is():
    from jarvis.voice_out import StreamingSpeaker

    piece = Heard("If the bridge is out", tone(1))
    assert len(StreamingSpeaker()._made(piece, 1.0)) == StreamingSpeaker.sample_rate


# ---------- on and off ----------
class Sound:
    def __init__(self, fail=False):
        self.fail, self.open, self.block = fail, False, tone(0.05)

    def __call__(self):
        return self

    def __enter__(self):
        if self.fail:
            raise OSError("too old")
        self.open = True
        return self

    def __exit__(self, *_):
        self.open = False

    def read(self):
        return self.block


def until(what, seconds=3):
    end = time.time() + seconds
    while not what() and time.time() < end:
        time.sleep(0.01)
    return what()


def live(**more):
    sound, seen = more.pop("sound", None) or Sound(), []
    m = Missed(user="sir", listen=sound, mac=False, **more)
    m.hear, m.changed = (lambda audio: []), lambda **what: seen.append(what)
    return m, sound, seen


def test_he_doesnt_listen_until_he_is_told_to():
    m, sound, _ = live()
    said = m.handle("what did he just say?")
    assert said.endswith("?") and "haven't been listening" in said and not sound.open and not m.on
    assert m.handle("no", fresh=True) and not m.on
    m.handle("what did he just say?")
    said = m.handle("yes", fresh=True)
    assert m.on and until(lambda: sound.open) and "last minute" in said
    m.close()
    assert not m.on and until(lambda: not sound.open)


def test_a_yes_to_something_else_doesnt_turn_it_on():
    m, sound, _ = live()
    m.handle("what did he just say?")
    assert m.handle("yes", fresh=False) is None and not m.on


@pytest.mark.parametrize("on, off", [("listen to this film", "stop listening to this film"), ("start listening to my PC", "stop listening to my PC"), ("catch what I miss", "stop catching what I miss"),
                                     ("turn on missed lines", "turn missed lines off"), ("keep listening to this call", "missed lines off")])
def test_turned_on_and_off_by_voice(on, off):
    m, sound, seen = live()
    assert m.handle(on) and m.on and seen[-1]["on"]
    assert until(lambda: m.minute.held())
    assert m.handle(off) and not m.on and not seen[-1]["on"]
    assert until(lambda: not sound.open) and m.minute.held() == 0 and m.told is None


def test_plain_he_said_is_someone_elses_while_it_is_off():
    m, _, _ = live()
    assert m.handle("what did he say?") is None and m.handle("play that line again") is not None and not m.on


def test_a_pc_that_wont_let_him_hear():
    m, _, seen = live(sound=Sound(fail=True), retry=0.01)
    said = m.handle("catch what I miss")
    assert "can't hear" in said and not m.on and not seen[-1]["on"]


def test_not_on_a_mac():
    m = Missed(user="sir", mac=True)
    assert not m.here
    assert "Mac" in m.handle("what did he just say?") and "Mac" in m.handle("catch what I miss") and not m.on
    assert m.handle("what did he say?") is None


def test_only_someone_at_the_pc_can_use_it():
    m, _, _ = live()
    assert "at the PC" in m.handle("catch what I miss", away=True) and not m.on
    m, _ = film()
    assert "bridge" not in shown(m.handle("what did he just say?", away=True))


def test_his_own_voice_is_left_out():
    talking = [True]
    m, sound, _ = live(talking=lambda: talking[0])
    m.handle("catch what I miss")
    assert until(lambda: m.minute.held() > RATE // 10)
    assert np.abs(m.minute.take(0, 1e12)).max() == 0
    talking[0] = False
    assert until(lambda: np.abs(m.minute.take(0, 1e12)).max() > 0.2)
    m.close()


def test_are_you_listening():
    m, _, _ = live()
    assert "not" in m.handle("are you listening to my PC?")
    m.on = True
    assert "last minute" in m.handle("are you listening to my PC?")


# ---------- shown ----------
def test_it_is_shown_over_the_film():
    boxes = []
    m, _ = film(box=lambda **what: boxes.append(what))
    m.handle("what did he just say?")
    assert boxes[-1]["heard"] == "12 seconds ago" and "bridge" in boxes[-1]["text"]
    assert corner("bottom", (0, 0, 1920, 1080), (400, 100), 28) == (760, 952)
    assert corner("bottom right", (0, 0, 1920, 1080), (400, 100), 28) == (1492, 952)


def test_the_page_says_so_and_can_turn_it_off_but_not_on():
    from jarvis.config import load_config
    from jarvis.hud import Hud

    hud = Hud(load_config(), port=0)
    m, _, _ = live()
    hud.brain = types.SimpleNamespace(missed=m)
    url = hud.start(open_window=False)
    try:
        assert not json.load(urlopen(url + "api/info"))["missed"]["on"]
        m.handle("catch what I miss")
        assert json.load(urlopen(url + "api/info"))["missed"]["on"]
        for sent in (b"{}", b'{"on": true}'):
            assert json.load(urlopen(Request(url + "api/missed", sent, method="POST")))["ok"] and not m.on
    finally:
        m.close()
        hud.stop()


# ---------- speech recognition ----------
def test_speech_recognition_gives_the_times(monkeypatch):
    from jarvis.voice_in import Transcriber

    class Model:
        def transcribe(self, audio, **how):
            seg = lambda a, b, t: types.SimpleNamespace(start=a, end=b, text=t, avg_logprob=-0.2, no_speech_prob=0.01, compression_ratio=1.0)
            return iter([seg(1.0, 2.0, " Hello there."), seg(3.0, 4.0, " Old friend.")]), types.SimpleNamespace(duration_after_vad=2.0)
    monkeypatch.setattr(Transcriber, "_load", lambda self, device: Model())
    assert Transcriber().timed(np.zeros(16000, np.float32)) == [(1.0, 2.0, "Hello there."), (3.0, 4.0, "Old friend.")]


# ---------- with the rest of him ----------
def test_a_whole_talk_with_him(tmp_path, monkeypatch):
    from together import everything

    from jarvis.main import respond

    brain, _ = everything(tmp_path, monkeypatch)
    brain.missed, _ = film()
    said, log = [], []
    speaker = types.SimpleNamespace(say=lambda text, *a, **k: said.extend([text] if isinstance(text, str) else text), last_interrupted=False)
    monkeypatch.setattr(brain.log, "write", lambda event, **what: log.append(what))
    for text in ("what did he just say?", "play it again", "and before that?"):
        assert respond(brain, speaker, text)["local"] == "missed"
    assert "bridge" in said[0] and said[1].startswith(("Here ", "There ", "As requested")) and isinstance(said[2], Heard) and "storm" in said[3]
    assert "bridge" not in json.dumps(log) and "bridge" not in "".join(a for _, a in map(tuple, [(q, hidden(r)) for q, r in brain.history]))
    respond(brain, speaker, "what's the time?")
    assert (brain.instant("play it again") is None) or brain.instant("play it again").details["local"] != "missed"


def test_a_message_just_read_comes_first(tmp_path, monkeypatch):
    from together import everything

    brain, _ = everything(tmp_path, monkeypatch)
    brain.missed, _ = film()
    chats = brain.actions.messages.chats
    chats.about, chats.at = "Abbas", time.time()
    assert brain._about_missed("what did he say?") is None
    chats.at -= 90
    assert "bridge" in brain._about_missed("what did he say?").text
