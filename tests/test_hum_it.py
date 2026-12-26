"""A made-up tune through the private microphone, saved score, band, voice edits and playback. No audio devices."""
import copy
import threading
import wave
from types import SimpleNamespace

import numpy as np
import pytest

from jarvis import hum_audio, hum_band, hum_melody
from jarvis.hum_it import HumTracks, _change
from jarvis.voice_in import Microphone

RATE = hum_melody.RATE
TUNE = [60, 64, 62, 67, 67, 65, 64, 60]


def melody(shift=0, notes=TUNE, whistle=False):
    rng = np.random.default_rng(9)
    pieces = []
    for i, midi in enumerate(notes):
        t = np.arange(round(RATE*.455))/RATE
        glide = .8*np.maximum(0, 1-t/.032)
        hz = 440*2**((midi+shift+.18+.19*np.sin(t*32)-glide-69)/12)
        phase = 2*np.pi*np.cumsum(hz)/RATE
        signal = np.sin(phase)
        if not whistle:
            signal += .7*np.sin(2*phase)+.25*np.sin(3*phase)
        envelope = np.minimum(1, t/.02)*np.minimum(1, (.455-t)/.025)
        pieces += [signal*envelope*(.15+.02*(i%3)), np.zeros(round(.5*RATE)-len(t))]
    whole = np.concatenate(pieces)
    return (whole+rng.normal(0, .003, len(whole))).astype("f4")


@pytest.mark.parametrize("shift,whistle", [(-15, False), (3, False), (24, True)])
def test_finds_sung_and_whistled_notes(shift, whistle):
    s = hum_melody.score(melody(shift, whistle=whistle))
    assert [n[2] for n in s["notes"]] == [p+shift for p in TUNE]
    assert abs(s["bpm"]-120) <= 1
    assert [n[0] for n in s["notes"]] == list(range(8))
    assert s["root"] == shift%12 and s["mode"] == "major"


def test_minor_key_and_brief_octave_slip():
    tune = [57, 60, 62, 64, 62, 59, 60, 57]
    assert hum_melody.score(melody(notes=tune))["mode"] == "minor"
    p = np.array([60.]*15+[72.]*4+[60.]*20)
    assert [n[2] for n in hum_melody._phrases(p, np.ones(len(p)))] == [60]


def test_a_slow_tune_isnt_taken_for_one_twice_as_fast():
    beat, starts = 60/80, [0, 1, 2, 3, 4, 5, 6, 8, 8.5, 9, 9.5, 10, 11]
    assert abs(hum_melody._tempo([x*beat+.02*(i % 2) for i, x in enumerate(starts)]) - 80) <= 1
    assert abs(hum_melody._tempo([x*60/126 for x in starts]) - 126) <= 1


def test_low_voice_and_whistle_play_in_the_same_octave():
    low, high = ({**hum_melody.score(melody()), "notes": [[i, 1, p+shift, .8] for i, p in enumerate(TUNE)], "root": 0} for shift in (-12, 24))
    solo = _change(hum_band.arrangement(low), "just piano")
    assert np.array_equal(hum_band.render(low, solo), hum_band.render(high, solo))


@pytest.mark.parametrize("noise", [[], np.zeros(RATE), np.random.default_rng(3).normal(0, .14, RATE)])
def test_no_melody(noise):
    with pytest.raises(ValueError, match="clear tune"):
        hum_melody.score(noise)


def test_arrangement_and_actual_stems():
    s = hum_melody.score(melody())
    original = copy.deepcopy(s)
    settings = hum_band.arrangement(s)
    combined = hum_band.render(s, settings)
    only_drums = _change(settings, "just drums")
    no_drums = _change(settings, "no drums")
    assert not np.array_equal(combined, hum_band.render(s, no_drums))
    assert np.any(hum_band.render(s, only_drums))
    assert not np.any(hum_band.render(s, _change(only_drums, "no drums")))
    for part in ("strings", "guitar", "bass", "piano"):
        stem = hum_band.render(s, _change(settings, "just "+part))
        assert np.any(stem) and not np.array_equal(stem, combined)
    assert combined.shape[1] == 2 and np.max(abs(combined)) < 1
    solo = _change(settings, "just piano")
    quieter = hum_band.render(s, _change(solo, "piano quieter"))
    assert np.linalg.norm(quieter) < .9*np.linalg.norm(hum_band.render(s, solo))
    assert not np.array_equal(*combined.T)
    assert len(hum_band.render(s, _change(settings, "a lot faster"))) < len(combined)
    assert s == original


def mic(monkeypatch):
    monkeypatch.setattr(Microphone, "_open", lambda self: None)
    return Microphone()


def send(m, x):
    for start in range(0, len(x), 1280):
        frame = np.zeros((1280, 1), dtype="int16")
        chunk = x[start:start+1280]
        frame[:len(chunk), 0] = (chunk*32767).astype("int16")
        m._callback(frame)


def done(h):
    h.worker.join(5)
    assert not h.worker.is_alive()


def test_private_capture_then_edit_reopen_undo_delete(tmp_path, monkeypatch):
    m = mic(monkeypatch)
    tapped = []
    m.add_tap(tapped.append)
    h = HumTracks(tmp_path)
    h.mic, h.off = m, lambda: False
    notices = []
    h.tell = lambda said, card=None: notices.append((said, card))
    assert "Hum it now" in h.handle("I want to hum something")
    send(m, melody(12))  # his prompt or anything else before it has finished
    h.prompted()
    send(m, melody())
    send(m, np.zeros(RATE*2))
    done(h)
    assert m.aside is None and not any(frame.any() for frame in tapped)
    assert not any(frame.any() for frame in m._recent) and not any(frame.any() for frame in m._q.queue)
    assert notices[-1][1] and "ready" in notices[-1][0]
    key, track = h.records()[0]
    assert [n[2] for n in track["score"]["notes"]] == TUNE
    def change(words):
        assert h.handle(words, h.said)
        done(h)
        return h.records()[0][1]
    assert "between 45 and 220" in h.handle("at 30 beats a minute", h.said)
    assert "between 45 and 220" in h.said
    edited = change("at 90 beats a minute")
    assert edited["settings"]["bpm"] == 90 and edited["score"] == track["score"]
    assert change("no drums")["settings"]["parts"]["drums"] == 0
    assert change("undo that")["settings"] == edited["settings"]
    assert change("save it as Rainy Day")["wav"] == "Rainy Day.wav"
    h = HumTracks(tmp_path)
    assert "Rainy Day" in h.handle("edit my hummed track called Rainy Day")
    path = tmp_path/key/"Rainy Day.wav"
    assert str(path) in h.handle("where is it?", h.said)
    assert {f.name for f in path.parent.iterdir()} == {"Rainy Day.wav", "score.json"}
    with wave.open(str(path)) as wav:
        assert wav.getnchannels() == 2 and wav.getsampwidth() == 2
    called = threading.Event()
    def play(p, stop):
        assert p == path
        called.set()
        stop.wait(2)
    h.play_file = play
    h.handle("play it", h.said)
    assert called.wait(1)
    assert "Stopped" in h.handle("stop")
    assert h.playing is None
    h.forget({key})
    assert not list(tmp_path.iterdir())


def test_local_file_import(tmp_path):
    source = tmp_path/"Blue Rain.wav"
    with wave.open(str(source), "wb") as out:
        out.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        out.writeframes((melody()*32767).astype("<i2").tobytes())
    from jarvis.hum_it import make_hum_tracks
    cfg = SimpleNamespace(raw={}, codex={}, path=lambda _: tmp_path)
    h = make_hum_tracks(cfg, SimpleNamespace(files=None, _picked=lambda: [str(source)]))
    for request in ("Turn this audio file into a song", f"turn the hum in {source} into a song"):
        h.handle(request)
        done(h)
        assert [n[2] for n in h.records()[0][1]["score"]["notes"]] == TUNE
    assert len(h.records()) == 2 and source.is_file()


def test_only_while_the_track_is_the_topic(tmp_path):
    h = HumTracks(tmp_path)
    for text in ("slower", "undo that", "just the piano", "play it", "save it as Rain"):
        assert h.handle(text) is None
    h.said, h.touched = "Your track is ready.", float("inf")
    for text in ("I want to hum along to the radio", "how do I turn my humming into a song?", "make the podcast slower", "my car is slower",
                 "play it on Spotify", "add strings to my shopping list", "no drums in the house", "stop my screen recording", "yes", "no"):
        assert h.handle(text, h.said) is None
    assert h.handle("louder", h.said) is None
    h.other = lambda: True
    h.records = lambda: pytest.fail("must leave the other player in control")
    assert h.handle("slower", h.said) is None
    h.other = lambda: False
    assert h.handle("slower", "Here is your story.") is None
    h.touched = -float("inf")  # long ago, on a computer switched on a minute ago too
    assert h.handle("slower", h.said) is None
    assert "microphone" in h.handle("turn my humming into a song")


def test_edit_vocabulary():
    settings = hum_band.arrangement({"bpm": 110, "mode": "major"})
    assert _change(settings, "a lot faster")["bpm"] > _change(settings, "faster")["bpm"] > 110
    assert _change(settings, "higher")["shift"] == 2
    assert _change(settings, "make it sadder")["mode"] == "minor"
    assert _change(settings, "longer")["length"] == 2
    assert _change(settings, "make it dance")["style"] == "dance"
    assert _change(settings, "add strings")["parts"]["strings"]
    assert _change(settings, "make the bass quieter")["parts"]["bass"] < 1


def test_spoken_stop_sound_is_trimmed_before_the_next_note(monkeypatch):
    m = mic(monkeypatch)
    take = hum_audio.Take(m, lambda: False)
    take.ready.set()
    # A sustained note, a breath, then the hiss, closure and short pitched vowel of "stop".
    note = .2*np.sin(2*np.pi*220*np.arange(1280*6)/RATE)
    hiss = .14*np.diff(np.random.default_rng(0).normal(size=1281))
    send(m, np.r_[note, np.zeros(1280), hiss, np.zeros(320), note[:1920], np.zeros(2560), note])
    heard = take.collect()
    assert len(note) <= len(heard) <= len(note)+1280
    assert m.aside is None


def test_capture_limit_and_mute(monkeypatch):
    m = mic(monkeypatch)
    monkeypatch.setattr(hum_audio, "LIMIT", 1)
    take = hum_audio.Take(m, lambda: False)
    take.ready.set()
    send(m, np.ones(2*RATE)*.1)
    assert len(take.collect()) == RATE
    take = hum_audio.Take(m, lambda: True)
    take.ready.set()
    with pytest.raises(ValueError, match="microphone"):
        take.collect()
    assert m.aside is None


def test_prompt_and_edits_through_normal_routing(tmp_path, monkeypatch):
    from test_actions import runner
    from test_convlog import Speaker
    from jarvis.brain import Brain
    from jarvis.config import load_config
    from jarvis.main import respond

    cfg = load_config()
    cfg.codex["workspace"] = str(tmp_path)
    b = Brain(cfg, ask=lambda *a, **k: pytest.fail("a model was called"), actions=runner())
    tracks = b.hum_tracks
    tracks.other = lambda: False
    tracks.mic, tracks.off = mic(monkeypatch), lambda: False

    class Prompt(Speaker):
        def say(self, text):
            if "Hum it now" in text:
                assert tracks.take and not tracks.take.ready.is_set()
                send(tracks.mic, melody(12))
            super().say(text)

    reply = respond(b, Prompt(), "I want to hum a tune")
    assert reply["local"] == "hum_it" and tracks.take.ready.is_set()
    send(tracks.mic, np.r_[melody(), np.zeros(RATE*2)])
    done(tracks)
    for words in ("a lot faster", "add strings", "make it sadder", "just the piano", "undo that"):
        assert b.command(words) is None
        assert b.instant(words).details["local"] == "hum_it"
        done(tracks)
    assert tracks.records()[0][1]["settings"]["parts"]["strings"] == 1
    assert tracks.records()[0][1]["settings"]["mode"] == "minor"
    assert b.instant("what time is it").details["local"] != "hum_it"
    assert b._about_hum("slower") is None


def test_failed_and_deleted_edits_leave_no_new_version(tmp_path, monkeypatch):
    h = HumTracks(tmp_path)
    s = hum_melody.score(melody())
    data = {"name": "Rain", "score": s, "settings": hum_band.arrangement(s), "undo": []}
    h._job("a"*32, data)
    done(h)
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    def fail(path, *_):
        path.write_bytes(b"unfinished")
        raise OSError()
    monkeypatch.setattr(hum_band, "write_wav", fail)
    h.handle("edit my hummed track")
    h.handle("slower", h.said)
    done(h)
    assert "couldn't" in h.news
    assert before == {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    started, release = threading.Event(), threading.Event()
    def wait_for_delete(path, *_):
        started.set()
        assert release.wait(3)
        path.write_bytes(b"too late")
    monkeypatch.setattr(hum_band, "write_wav", wait_for_delete)
    h.handle("higher", h.said)
    assert started.wait(2)
    h.forget({h.current})
    release.set()
    done(h)
    assert not h.records() and not list(tmp_path.iterdir())


def test_quiet_hum_still_opens_the_capture(monkeypatch):
    m = mic(monkeypatch)
    take = hum_audio.Take(m, lambda: False)
    take.floor = 900
    take.ready.set()
    signal = np.sin(2*np.pi*200*np.arange(6400)/RATE)*.006
    send(m, np.r_[signal, np.zeros(RATE*2)])
    take.finished.set()
    assert np.max(take.collect()) > .005


def test_two_attacks_on_one_sustained_pitch():
    t = np.arange(RATE)/RATE
    level = .15*(1-.92*np.exp(-((t-.5)/.033)**2))
    s = hum_melody.score(level*np.sin(2*np.pi*225*t))
    assert [n[2] for n in s["notes"]] == [57, 57]


def test_media_player_keeps_its_followups(tmp_path):
    from jarvis.hum_it import make_hum_tracks
    spotify = SimpleNamespace(spotify_playing=lambda: True)
    b = SimpleNamespace(pictures=None, replays=None, aloud=SimpleNamespace(on=False), actions=SimpleNamespace(pc=spotify))
    cfg = SimpleNamespace(raw={}, codex={}, path=lambda _: tmp_path)
    h = make_hum_tracks(cfg, b)
    h.said, h.touched = "Your track is ready.", float("inf")
    h.records = lambda: pytest.fail("a command reached the track while another player was on")
    assert h.handle("make it slower", h.said) is None
    spotify.spotify_playing = lambda: False
    b.aloud.on = True  # stories and episodes both use the narrator
    assert h.handle("play it", h.said) is None
    b.aloud.on = False
    b.pictures = SimpleNamespace(loud=lambda: True)
    assert h.handle("make it longer", h.said) is None
