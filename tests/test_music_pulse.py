import threading
import time

import numpy as np
import pytest

from jarvis.hud import EventBus
from jarvis.hud.stage import Stage
from jarvis.music_pulse import BARS, HOP, RATE, REST, Beats, MusicPulse


def song(bpm=120, seconds=12, loud=0.5, drums=True):
    """A chord, a bass line and, with `drums`, a kick on every beat and a hat between them."""
    rng, t = np.random.default_rng(1), np.arange(int(seconds * RATE)) / RATE
    out = sum(0.06 * np.sin(2 * np.pi * f * t) for f in (220, 277, 330)) + 0.05 * np.sin(2 * np.pi * 82 * t)
    beat = 60 / bpm
    if drums:
        for n in range(int(seconds / beat)):
            for at, hit in ((n * beat, lambda s: 0.8 * np.sin(2 * np.pi * 55 * s) * np.exp(-s * 14)),
                            ((n + 0.5) * beat, lambda s: 0.12 * rng.standard_normal(len(s)) * np.exp(-s * 60))):
                i = int(at * RATE)
                s = t[:min(int(0.3 * RATE), len(t) - i)]
                out[i:i + len(s)] += hit(s)
    return (out * loud).astype(np.float32)


def beats_in(sound):
    b, found = Beats(), []
    for i in range(0, len(sound) - HOP, HOP):
        bass, treble, beat = b.hear(sound[i:i + HOP])
        assert 0 <= bass <= 1 and 0 <= treble <= 1 and 0 <= beat <= 1
        if beat:
            found.append(i / RATE)
    return found


@pytest.mark.parametrize("bpm,loud", [(75, 0.5), (120, 0.5), (120, 0.02), (174, 0.5)])
def test_beats_are_found_on_the_beat_however_quiet_the_song(bpm, loud):
    found, beat = [t for t in beats_in(song(bpm, loud=loud)) if t > 3], 60 / bpm
    off = [abs((t / beat + 0.5) % 1 - 0.5) * beat for t in found]
    assert len(found) == pytest.approx(9 / beat, abs=2)
    assert max(off) < 0.06


def test_a_song_without_drums_and_silence_have_no_beats():
    assert not [t for t in beats_in(song(drums=False)) if t > 1]
    b = Beats()
    for _ in range(43):
        assert b.hear(np.zeros(HOP, np.float32)) == (0, 0, 0)
    assert b.silent == pytest.approx(1, abs=0.03)


def test_beats_never_come_fast_enough_to_flicker():
    noise = np.random.default_rng(2).standard_normal(RATE * 10).astype(np.float32) * np.repeat([0.5, 0.0, 0.3, 0.1], 1500)[np.arange(RATE * 10) % 6000]
    found = beats_in(noise)
    assert min(np.diff(found), default=1) >= REST - 0.001


class Sound:
    def __init__(self, blocks):
        self.blocks, self.closed = blocks, False

    def __call__(self, pid):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.closed = True

    def alive(self):
        return True

    def read(self):
        return self.blocks.pop(0) if self.blocks else np.zeros(0, np.float32)


def play(pulse):
    thread = threading.Thread(target=pulse.run, daemon=True)
    thread.start()
    return thread


def test_music_is_published_only_to_those_who_want_it():
    bus, tune = EventBus(), song(seconds=4)
    page, lock_screen = bus.subscribe(), bus.subscribe(without=("music",))
    sound = Sound([tune[i:i + 900] for i in range(0, len(tune), 900)])
    pulse = MusicPulse(bus, listen=sound, find=lambda: 7, lag=lambda: 0.0)
    thread = play(pulse)
    deadline = time.time() + 20
    while sound.blocks and time.time() < deadline:
        time.sleep(0.02)
    pulse.stop.set()
    thread.join(5)
    heard = [page.get_nowait() for _ in range(page.qsize())]
    assert sound.closed and lock_screen.empty() and any(e["beat"] for e in heard)
    assert all(e["event"] == "music" and {"bass", "treble", "beat"} <= set(e) for e in heard)
    assert all(len(e["wave"]) == BARS and not e["still"] for e in heard)


def test_nothing_is_heard_during_a_game_or_with_nobody_watching():
    bus = EventBus()
    assert not MusicPulse(bus).wanted()
    lock_screen = bus.subscribe(without=("music",))
    assert bus.watched() and not MusicPulse(bus).wanted()
    page = bus.subscribe()
    assert MusicPulse(bus).wanted() and not MusicPulse(bus, busy=lambda: True).wanted()
    bus.unsubscribe(page)
    bus.unsubscribe(lock_screen)
    assert not bus.watched()


def test_it_gives_up_quietly_when_windows_cannot_do_it(capsys):
    bus, tries = EventBus(), []
    bus.subscribe()

    def fail(pid):
        tries.append(pid)
        raise OSError("not on this Windows")
    pulse = MusicPulse(bus, listen=fail, find=lambda: 7, lag=lambda: 0.0)
    pulse.stop.wait = lambda seconds: None
    pulse.run()
    assert len(tries) == 3 and "not on this Windows" in capsys.readouterr().out


def test_he_can_be_told_to_stand_still():
    s = Stage(EventBus())
    assert s.dance
    assert s.command("stop moving to the music") == "Standing still." and not s.dance
    assert s.command("dance to the beat") and s.dance
    assert s.command("don't pulse with my music") and not s.dance
    assert s.command("stop the music") is None and s.command("move the music to my headset") is None


def bars(sound):
    b = Beats()
    for i in range(0, len(sound) - HOP, HOP):
        b.hear(sound[i:i + HOP])
        wave = b.wave()
        assert len(wave) == BARS and all(0 <= v <= 99 for v in wave)
    return wave


def test_the_waveform_goes_from_bass_to_treble_and_a_quiet_song_fills_it_too():
    t = np.arange(RATE) / RATE
    for loud in (0.5, 0.02):
        low, high = (bars((loud * np.sin(2 * np.pi * f * t)).astype(np.float32)) for f in (60, 8000))
        assert np.argmax(low) < BARS / 4 and max(low) > 90
        assert np.argmax(high) > BARS * 3 / 4 and max(high) > 90
    assert max(bars(np.zeros(RATE, np.float32))) == 0


def test_the_waveform_moves_with_the_song():
    b, seen = Beats(), []
    tune = song(seconds=4)
    for i in range(0, len(tune) - HOP, HOP):
        b.hear(tune[i:i + HOP])
        seen.append(b.wave())
    assert np.array(seen)[40:, :6].std(axis=0).max() > 15
