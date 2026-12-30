"""No time before the warning counts towards the user's time to stop a send."""
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from jarvis.hud import EventBus
from jarvis.last_moment import LastMoment, Leaving


def desk():
    moment = LastMoment(.08)
    moment.source, moment.bus = "typed", EventBus(pages=True)
    return moment


NOTE = Leaving("Mira", "At six", "WhatsApp")


def test_late_page_gets_the_current_warning_and_has_time_to_stop_it():
    m = desk()
    with ThreadPoolExecutor(1) as pool:
        sent = pool.submit(m.hold, NOTE)
        while not m.on and not sent.done():
            time.sleep(.001)
        time.sleep(.12)
        assert not sent.done()
        q = m.bus.subscribe()
        warning = q.get(timeout=1)
        assert warning["who"] == "Mira"
        assert not m.bus.shown("earlier")
        assert m.bus.shown(warning["notice"])
        assert m.undo()
        assert not sent.result(timeout=1)
        assert not m.bus.shown(warning["notice"])
        assert m.bus.subscribe().empty()


def test_busy_page_cannot_spend_the_seconds_before_drawing():
    m = desk()
    q = m.bus.subscribe()
    with ThreadPoolExecutor(1) as pool:
        sent = pool.submit(m.hold, NOTE)
        warning = q.get(timeout=1)
        time.sleep(.12)
        assert not sent.done()
        began = time.monotonic()
        assert m.bus.shown(warning["notice"])
        assert sent.result(timeout=1)
        assert time.monotonic() - began >= m.seconds


@pytest.mark.parametrize("audible", [True, False])
def test_lost_display_falls_back_to_a_full_spoken_warning_or_keeps_the_draft(audible):
    m, heard = desk(), []
    m.say = lambda line: heard.append((line, time.monotonic())) or audible
    assert m.hold(NOTE) is audible
    assert len(heard) == 1 and "Mira" in heard[0][0] and "undo" in heard[0][0].lower()
    assert not audible or time.monotonic() - heard[0][1] >= m.seconds


def test_late_display_cannot_replay_a_warning_across_a_curtain():
    m = desk()
    q = m.bus.subscribe()
    with ThreadPoolExecutor(1) as pool:
        sent = pool.submit(m.hold, NOTE)
        notice = q.get(timeout=1)["notice"]
        m.bus.project({"show": {"cue": "sharing"}})
        m.bus.project({"show": None})
        assert m.bus.subscribe().empty() and not m.bus.shown(notice)
        assert not sent.result(timeout=3)


def test_a_second_yes_cannot_skip_an_unseen_warning():
    m = desk()
    q = m.bus.subscribe()
    with ThreadPoolExecutor(1) as pool:
        sent = pool.submit(m.hold, NOTE)
        notice = q.get(timeout=1)["notice"]
        assert m.heard("yes") == "" and not sent.done()
        assert m.bus.shown(notice)
        assert m.heard("send it") == "go"
        assert sent.result(timeout=1)


def test_a_strip_write_is_not_a_paint():
    from jarvis.hud.floating import Floating

    m = desk()
    m.strip = Floating(m.bus, None, command=["-"])
    m.strip._send = lambda message: True
    m.say = lambda words: False
    assert not m.hold(NOTE)


@pytest.mark.parametrize("said", ["yes", "sure", "go ahead"])
def test_a_background_yes_during_undo_does_not_hurry_the_send(said):
    m = desk()
    m.source = "voice"
    m.seconds = 3
    q = m.bus.subscribe()
    with ThreadPoolExecutor(1) as pool:
        sent = pool.submit(m.hold, NOTE)
        assert m.bus.shown(q.get(timeout=1)["notice"])
        try:
            assert m.heard(said) == "" and not sent.done()
            assert m.heard("yes, send it") == "go"
            assert sent.result(timeout=1)
        finally:
            m.undo()


def test_a_tv_yes_is_not_saved_for_the_next_question():
    from test_last_moment import by_voice

    went, leftover, _ = by_voice("yes")
    assert went and not leftover


@pytest.mark.parametrize("sound", ["finished", "interrupted", "muted", "lost"])
def test_only_a_complete_voice_warning_can_replace_the_screen(monkeypatch, sound):
    from types import SimpleNamespace

    from jarvis.hud import HudSpeaker
    from jarvis.main import _can_be_stopped

    m = desk()
    brain = SimpleNamespace(actions=SimpleNamespace(last_moment=m))
    voice = SimpleNamespace(last_interrupted=False, lost=False)

    def speak(words, began, pace):
        began(words)
        voice.last_interrupted = sound == "interrupted"
        voice.lost = sound == "lost"
        m.bus.muted["voice"] = sound == "muted"

    voice.say = speak
    monkeypatch.setattr("jarvis.last_moment.WAIT_FOR_DISPLAY", .01)
    _can_be_stopped(brain, "voice", HudSpeaker(voice, m.bus))
    assert m.hold(NOTE) == (sound == "finished")


@pytest.mark.parametrize("sound", ["none", "muted"])
def test_an_open_microphone_is_a_way_to_stop_it_without_a_screen_or_a_voice(monkeypatch, sound):
    monkeypatch.setattr("jarvis.last_moment.WAIT_FOR_DISPLAY", .01)
    for stopped in (False, True):
        m, listened = desk(), []
        m.source, m.say = "voice", None if sound == "none" else lambda line: False
        m.listen = lambda left, until, moment: listened.append(left()) or stopped and moment.heard("undo")
        assert m.hold(NOTE) is not stopped
        assert listened[0] > 0
