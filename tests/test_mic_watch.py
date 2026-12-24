"""He says so when the microphone gives no sound at all."""
import pytest

from jarvis.mic_watch import MicWatch


class Mic:
    def __init__(self):
        self.quiet, self.silences, self.heard_anything = 0.0, 0, True

    def silent_for(self):
        return self.quiet


@pytest.fixture
def watch(tmp_path):
    said, mic = [], Mic()
    w = MicWatch(mic, lambda t: said.append(t) or True, may=lambda: True, muted=lambda: False, user="sir", file=tmp_path / "mic.json")
    w.said = said
    return w


def test_nothing_is_said_about_a_mic_that_works(watch):
    watch.look()
    assert watch.said == []


def test_a_dead_mic_is_mentioned_once_and_its_return_too(watch):
    watch.mic.quiet = 500
    for _ in range(4):
        watch.look()
    assert len(watch.said) == 1
    watch.mic.quiet = 0
    watch.look()
    assert len(watch.said) == 2 and "hear you again" in watch.said[1]


def test_not_when_the_user_muted_it_or_it_is_a_bad_moment(watch):
    watch.mic.quiet = 500
    watch.muted = lambda: True
    watch.look()
    watch.muted, watch.may = lambda: False, lambda: False
    watch.look()
    assert watch.said == []


def test_a_mic_that_cuts_silence_out_by_itself_is_left_alone(watch, tmp_path):
    watch.look()
    watch.mic.silences = 5
    watch.look()
    watch.mic.quiet = 500
    watch.look()
    assert watch.said == []
