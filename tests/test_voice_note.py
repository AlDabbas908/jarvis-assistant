"""No sound devices. Invented 80 ms microphone frames and local word boundaries."""
import threading
import time
from types import SimpleNamespace as NS

import numpy as np
import pytest

from jarvis import voice_audio, voice_note
from jarvis.actions.pc import ActionError
from jarvis.voice_in import FRAME, SAMPLE_RATE, Microphone
from jarvis.voice_note import Take, stop_at

TALK = (5000 * np.sin(2 * np.pi * 320 * np.arange(FRAME) / SAMPLE_RATE)).astype(np.int16)
QUIET = np.zeros_like(TALK)


def take(frames, stop=lambda: False, end=lambda tail: None, check=lambda: None):
    t = Take()
    for f in frames:
        t.frames.put(f)
    return t.collect(300, 4, stop, check, end)


def test_silence_or_one_click_is_no_message():
    for frames in ([QUIET] * 100, [TALK] + [QUIET] * 55):
        with pytest.raises(ActionError, match="didn't hear"):
            take(frames)


def test_whole_two_minutes_and_an_ogg_we_can_read():
    samples = take([TALK] * 2000)
    assert len(samples) == 120 * SAMPLE_RATE
    data = voice_audio.encode(samples)
    assert data.startswith(b"OggS") and b"OpusHead" in data[:512]
    heard = voice_audio.decode(data)
    assert len(heard) == len(samples)
    assert np.corrcoef(heard, samples)[0, 1] > .95


def test_a_pause_a_key_and_the_last_two_words_only():
    assert len(take([TALK] * 20 + [QUIET] * 55)) == 22 * FRAME
    assert len(take([TALK] * 30, iter([False] * 17 + [True]).__next__)) == 17 * FRAME
    looked = []

    def local(tail, **kwargs):
        assert kwargs["word_timestamps"] and len(tail) <= 2 * SAMPLE_RATE
        looked.append(len(tail))
        words = [NS(word=w, probability=.9, start=t, end=t + .3) for t, w in
                 [(0, " Jarvis,"), (.7, " send"), (1.4, " that’s"), (1.7, " it!")]]
        return iter([NS(words=words)]), None

    ending = lambda tail: stop_at(NS(model=NS(transcribe=local)), tail)
    assert len(take([TALK] * 100 + [QUIET] * 10, end=ending)) == 100 * FRAME - round(.6 * SAMPLE_RATE)
    assert looked == [2 * SAMPLE_RATE]
    with pytest.raises(ActionError, match="didn't hear"):
        take([TALK] * 8 + [QUIET] * 10, end=lambda tail: 0)


def test_no_other_ears_not_even_when_replaying(monkeypatch):
    monkeypatch.setattr(Microphone, "_open", lambda self: None)
    mic = Microphone()
    heard = []
    mic.room = mic.name_only = heard.append
    mic.add_tap(heard.append)
    t = mic.aside = Take()
    t.until = time.monotonic() + 5
    mic._callback(TALK[:, None])
    assert np.array_equal(t.frames.get_nowait(), TALK)
    t.until = 0
    mic._callback(TALK[:, None])
    assert not heard and not mic.recent() and not mic.said_meanwhile() and t.frames.empty()


def test_a_call_during_the_take_drops_it_and_the_sign(monkeypatch):
    shown, stop = threading.Event(), threading.Event()
    events = []
    strip = NS(recording_shown=shown, record=lambda seconds: shown.set() or True,
               left=shown.clear, stop_recording=stop)
    mic = NS(aside=None, there=True, noise_floor=50)
    b = NS(cfg=NS(raw={}), actions=NS(_locked=lambda: False, last_moment=NS(strip=strip)), stage=None, recordings=NS(take=None),
           screen_share=None, lessons=None, between=None, discord_call=None, walkie=None, hum_tracks=None)
    monkeypatch.setattr(voice_note, "now_playing", lambda: None)
    monkeypatch.setattr(voice_note.welcome_back, "on_call", lambda: bool(events and mic.aside.frames.qsize() < 3))
    monkeypatch.setattr(voice_note, "play", lambda *a: pytest.fail("private audio played on a call"))

    def go(word):
        assert shown.is_set() and mic.aside
        events.append(word)
        for _ in range(8):
            mic.aside.frames.put(TALK)

    bus = NS(muted={"mic": True, "voice": False})
    note = voice_note.MicrophoneNote(b, mic, NS(say=go), bus, None, threading.Event())
    with pytest.raises(ActionError, match="muted"):
        note.review()
    assert not events
    bus.muted["mic"] = False
    with pytest.raises(ActionError, match="call"):
        note.review()
    assert events == ["Go."] and mic.aside is None and not shown.is_set()


@pytest.mark.parametrize("mac", [False, True], ids=["Windows", "Mac"])
def test_go_and_playback_are_private_and_music_waits(monkeypatch, mac):
    from test_floating import Screen
    from jarvis.hud.floating import Show
    from jarvis.nowplaying import Track

    events = []
    monkeypatch.setattr(voice_note, "now_playing", lambda: Track("A made-up tune", playing="pause" not in events))
    screen, stop, shown = Screen(), threading.Event(), threading.Event()
    if mac:
        screen.dots, screen.top_gap = 2, 24
    else:
        screen.scale = 1.25
    show = Show(screen, stop.set)

    def record(seconds):
        show.told({"leaving": dict(who="", app="recording", words="", seconds=seconds)})
        show.draw()
        assert show.strip.up
        shown.set()
        return True

    def left():
        show.told({"leaving": None})
        shown.clear()
        assert not show.strip.up

    strip = NS(record=record, left=left, stop_recording=stop, recording_shown=shown)
    mic = NS(aside=None, there=True, noise_floor=50)
    b = NS(cfg=NS(raw={}), actions=NS(_locked=lambda: False, last_moment=NS(strip=strip), pc=NS(media=events.append)), stage=None,
           recordings=NS(take=None), screen_share=None, lessons=None, between=None, discord_call=None, walkie=None, hum_tracks=None)

    def say(line):
        assert mic.aside.exclusive and show.strip.up
        events.append(line)
        for i in range(15):
            mic.aside.frames.put(TALK)

    def playing(data, check):
        assert mic.aside.exclusive and not show.strip.up and not mic.aside.until
        assert len(voice_audio.decode(data)) == 10 * FRAME
        events.append("playback")

    def on_call():
        if mic.aside and mic.aside.frames.qsize() == 5 and show.strip.up:
            screen.undo()  # Esc on the stand-in screen
        return False

    monkeypatch.setattr(voice_note.welcome_back, "on_call", on_call)
    monkeypatch.setattr(voice_note, "play", playing)
    ears = NS(model=NS(transcribe=lambda *a, **kw: ([], None)))
    bus = NS(muted={"mic": False, "voice": False})
    note = voice_note.MicrophoneNote(b, mic, NS(say=say), bus, ears, threading.Event())
    assert note.review().startswith(b"OggS")
    assert mic.aside is None and events == ["pause", "Go.", "playback", "play"]
