"""Hearing whether someone has finished or is only thinking (turn_end.py)."""
import threading
import time
import types

import numpy as np
import pytest

from jarvis.config import load_config
from jarvis.turn_end import TurnEnd, features, make_turn_end, trails_off
from jarvis.voice_in import record_utterance

from test_voice import frame_at


def ears(sure, hear=None, on=True):
    ends = TurnEnd(on=lambda: on)
    ends.model, ends.hear = (sure if callable(sure) else lambda audio: sure), hear
    return ends


class Talking:
    """A microphone that gives these levels one after the other, as fast as they are asked for once the pause has been looked at."""
    noise_floor = 80.0

    def __init__(self, levels, ends=None):
        self.levels, self.ends, self.at = levels, ends, 0

    def frames(self):
        for i, level in enumerate(self.levels):
            look = self.ends and self.ends._look
            if look:
                look._heard.wait(2)
            self.at = i
            yield frame_at(level, i)

    def flush(self):
        pass

    def recent(self):
        return []


def waited(sure, spoken=12, slack=0.0, hear=None, usual=1.2, on=True):
    """Seconds of silence before he took it as finished."""
    ends = ears(sure, hear, on)
    mic = Talking([0.1] * spoken + [0.0005] * 60, ends)
    assert record_utterance(mic, usual, ends=ends, slack=slack) is not None
    return (mic.at + 1 - spoken) * 0.08, ends


def test_he_waits_less_when_they_have_finished_and_longer_when_they_have_not():
    old = waited(None, on=False)[0]
    assert 1.2 <= old <= 1.3
    assert waited(0.95)[0] <= 0.65
    assert waited(0.5)[0] == old
    assert 2.4 <= waited(0.05)[0] <= 2.5


def test_a_long_request_gets_a_longer_pause_as_people_stop_between_sentences():
    short, middle, long_, very = (waited(0.95, spoken=n)[0] for n in (12, 40, 90, 150))
    assert short < middle < long_ < very <= 1.3


def test_the_setting_still_counts():
    assert waited(0.95, usual=2.4)[0] == pytest.approx(2 * waited(0.95)[0], abs=0.17)
    assert waited(0.01, usual=2.0)[0] <= 3.1  # never more than three seconds, unless that is what was set


def test_a_quiz_gets_its_extra_time_whatever_was_heard():
    assert waited(0.95, slack=0.8)[0] == pytest.approx(waited(0.95)[0] + 0.8, abs=0.1)


def test_words_that_can_not_be_the_end_are_waited_for():
    assert waited(0.95, hear=lambda audio: "Send an email to")[0] >= 1.2
    assert waited(0.95, hear=lambda audio: "Send an email to Omar.")[0] < 0.7


@pytest.mark.parametrize("text,hangs", [
    ("send an email to", True), ("play something by Drake and", True), ("remind me about", True), ("it's called...", True), ("open the", True),
    ("turn it on", False), ("who is it to?", False), ("what's that about?", False), ("stop", False), ("log in", False), ("Is that what it's called?", False)])
def test_what_trails_off(text, hangs):
    assert trails_off(text) is hangs


def test_a_pause_and_then_more_is_one_recording_and_the_early_words_are_not_kept():
    heard = []

    def hear(audio):
        heard.append(len(audio))
        return f"heard {len(audio)}"

    ends = ears(0.95, hear)
    mic = Talking([0.1] * 10 + [0.0005] * 4 + [0.1] * 10 + [0.0005] * 40, ends)
    audio = record_utterance(mic, 1.2, ends=ends)
    assert len(audio) >= 24 * 1280
    text = ends.text()
    assert len(heard) == 2 and text == f"heard {heard[1]}" and heard[1] > heard[0]


def test_nothing_is_made_out_early_unless_they_have_finished():
    ends = ears(0.5, lambda audio: pytest.fail("not yet"))
    record_utterance(Talking([0.1] * 10 + [0.0005] * 40, ends), 1.2, ends=ends)
    assert ends.text() is None


def test_a_failure_in_the_early_listening_leaves_it_to_the_real_one():
    ends = ears(0.95, lambda audio: 1 / 0)
    record_utterance(Talking([0.1] * 10 + [0.0005] * 40, ends), 1.2, ends=ends)
    assert ends.text() is None


def test_a_broken_model_is_said_once_and_he_waits_as_before(capsys):
    def broken(audio):
        raise RuntimeError("no")

    ends = ears(broken)
    for _ in range(2):
        mic = Talking([0.1] * 12 + [0.0005] * 60, ends)
        record_utterance(mic, 1.2, ends=ends)
        assert 1.2 <= (mic.at + 1 - 12) * 0.08 <= 1.3
    assert capsys.readouterr().out.count("can't tell when you have finished") == 1


def test_a_slow_model_holds_nobody_up():
    gate = threading.Event()
    ends = ears(lambda audio: gate.wait(5) and 0.9)
    mic = Talking([0.1] * 12 + [0.0005] * 60)
    start = time.monotonic()
    record_utterance(mic, 1.2, ends=ends)
    assert time.monotonic() - start < 2 and ends.text() is None
    gate.set()


def test_tests_and_the_command_line_download_nothing():
    ends = make_turn_end(load_config(), keep=False)
    ends.start()
    assert ends.model is None and ends.wait(10, [], 0, 1.2) == 1.2


def test_a_download_that_is_something_else_is_thrown_away(tmp_path, monkeypatch):
    from jarvis import turn_end

    class Got:
        def __enter__(self):
            return types.SimpleNamespace(read=lambda: b"<html>")

        def __exit__(self, *a):
            pass

    monkeypatch.setattr(turn_end.urllib.request, "urlopen", lambda *a, **k: Got())
    with pytest.raises(ValueError):
        turn_end.load_model(tmp_path)
    assert not list(tmp_path.iterdir())


def test_the_sound_is_given_as_the_model_was_taught():
    t = np.arange(16000 * 3) / 16000
    f = features((0.1 * np.sin(2 * np.pi * 440 * t)).astype(np.float32))
    assert f.shape == (80, 800) and f.dtype == np.float32
    assert f[:, :450].max() < f[:, 600].max()                 # what is short is at the end, with silence before it
    assert 8 <= int(f[:, 700].argmax()) <= 13                 # and 440 Hz is where Whisper has it
    assert features(np.zeros(100, np.float32)).shape == (80, 800)
