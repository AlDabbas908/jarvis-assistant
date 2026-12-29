"""Measure generated signals. No microphone, speaker, network or personal media."""
import wave

import av
import numpy as np
import pytest

from jarvis import clean_sound
from jarvis.file_work import CantDo
from test_media_video import video

RATE = 16000


def signal(seconds, *, noise=0, hum=0, level=.09, rate=RATE):
    t = np.arange(seconds * rate) / rate
    # A voiced sound with three harmonics and a syllabic envelope.
    voice = sum(np.sin(2 * np.pi * hz * t) / n for n, hz in enumerate((210, 420, 630), 1))
    voice *= level * (.75 + .25 * np.cos(8 * np.pi * t)) * (t % 4 >= 1)
    return voice + np.random.default_rng(7).normal(0, noise, len(t)) + .04 * np.sin(2 * np.pi * hum * t)


def recording(path, samples, repeat=1, rate=RATE):
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1 if samples.ndim == 1 else 2, 2, rate, 0, "NONE", ""))
        block = (samples * 32768).clip(-32768, 32767).astype("<i2").tobytes()
        for _ in range(repeat):
            wav.writeframesraw(block)
    return path


def read(path):
    with wave.open(str(path), "rb") as wav:
        return np.frombuffer(wav.readframes(wav.getnframes()), "<i2").astype(float) / 32768


def render(src, mode="noise", strength=0, breaths=False, minute=False, progress=lambda *a: None):
    dst = src.with_stem(f"{mode}{strength}")
    return dst, clean_sound.clean(src, dst, [mode, strength, breaths, minute], progress)


def tone(samples, hz):
    return abs(np.fft.rfft(samples)[round(hz * len(samples) / RATE)]) / len(samples)


@pytest.mark.parametrize("hum", [0, 50, 60])
def test_noise_drops_and_speech_stays(tmp_path, hum):
    original = recording(tmp_path / "room.wav", signal(8, noise=.012, hum=hum))
    before = read(original)
    path, done = render(original)
    after = read(path)
    assert done["hum"] == hum and -42 <= done["floor"] <= -35
    assert len(before) == len(after) and np.array_equal(read(original), before)
    assert after[:RATE].std() < .7 * before[:RATE].std()
    if hum:
        assert tone(after, hum) < .15 * tone(before, hum)
    for freq in (210, 420, 630):
        assert .85 < tone(after, freq) / tone(before, freq) < 1.1
    # A louder voice alone can't pass: broadband hiss *under* speech must fall too.
    for block in (before, after):
        assert np.isfinite(block).all()
    def hiss(block):
        return np.abs(np.fft.rfft(block[RATE:3*RATE]))[4000:12000].mean()
    assert hiss(after) < .7 * hiss(before)
    louder = read(render(original, "louder")[0])
    assert tone(louder, 210) > 1.25 * tone(before, 210)
    assert abs(louder).max() < 1


def test_stronger_and_gentler_are_measurable(tmp_path):
    p = recording(tmp_path / "mic.wav", signal(4, noise=.007))
    less, normal, more = [read(render(p, strength=s)[0])[:RATE].std() for s in (-1, 0, 1)]
    assert more < normal < less < read(p)[:RATE].std()


def test_clipping_empty_channel_and_digital_silence(tmp_path):
    x = signal(4, level=2)
    src = recording(tmp_path / "one side.wav", np.column_stack((x * 0, x)))
    path, info = render(src)
    assert info["clipped"] and info["balanced"]
    left, right = read(path).reshape(-1, 2).T
    assert left.std() > .1 and np.array_equal(left, right)
    src = recording(tmp_path / "quiet.wav", x * 0)
    with pytest.raises(CantDo, match="silence"):
        render(src, "pauses")


def test_pauses_and_breaths(tmp_path):
    x = signal(12)
    x[4*RATE:5*RATE] = np.random.default_rng(1).normal(0, .0006, RATE)
    src = recording(tmp_path / "pauses.wav", x)
    trimmed = read(render(src, "pauses")[0])
    gentle = read(render(src, "pauses", breaths=True)[0])
    assert 8.9 * RATE < len(trimmed) < len(gentle) < len(x)
    assert np.count_nonzero(abs(trimmed) > .02) > .98 * np.count_nonzero(abs(x) > .02)


def test_first_minute_leaves_the_rest_intact(tmp_path):
    src = recording(tmp_path / "long.wav", signal(64, noise=.012))
    before = read(src)
    for mode in ("noise", "louder", "pauses"):
        after = read(render(src, mode, minute=True)[0])
        assert not np.array_equal(after[:RATE], before[:RATE])
        assert np.array_equal(after[-4*RATE:], before[60*RATE:])


def test_preview_is_at_the_noisy_part_in_both_files(tmp_path):
    x = signal(40, noise=.0005)
    x[20*RATE:30*RATE] = signal(10, noise=.02)
    src = recording(tmp_path / "lab.wav", x)
    path, info = render(src)
    assert 19 <= info["before"] <= 21 and info["before"] == info["after"]
    preview = tmp_path / "comparison.wav"
    clean_sound.preview([src, path], [info["before"], info["after"]], preview)
    stereo = read(preview).reshape(-1, 2)
    rate = clean_sound.RATE
    assert len(stereo) == 20.5 * rate
    assert not stereo[10*rate:-10*rate].any()
    assert stereo[:rate].std() > stereo[-10*rate:-9*rate].std() > 0


def test_copy_packets_rotation_and_sync(tmp_path):
    src = video(tmp_path / "lecture.mp4", rotate=90, variable=True, delay=.25, seconds=5)
    def packets(path):
        with av.open(str(path)) as movie:
            assert next(movie.decode(video=0)).rotation == 90
        with av.open(str(path)) as movie:
            return [(bytes(p), p.pts * p.time_base) for p in movie.demux(video=0) if p.size]
    def onset(path):
        with av.open(str(path)) as movie:
            for frame in movie.decode(audio=0):
                active = np.where(np.abs(frame.to_ndarray()[0]) > .03)[0]
                if len(active):
                    return float(frame.pts * frame.time_base) + active[0] / frame.sample_rate
    dst, info = render(src)
    assert packets(src) == packets(dst)
    assert abs(onset(src) - onset(dst)) < .01
    with pytest.raises(CantDo, match="sync"):
        render(src, "pauses")
    with pytest.raises(CantDo, match="no sound"):
        render(video(tmp_path / "silent.mp4", rate=0))


def test_two_hours_streamed(tmp_path):
    src = recording(tmp_path / "long.wav", signal(4, noise=.008, rate=8000), repeat=1800, rate=8000)
    updates = []
    dst, info = render(src, progress=lambda detail, n=None: updates.append(n) if n is not None else None)
    assert info["seconds"] == 7200
    assert updates == sorted(updates) and updates[0] < .01 and updates[-1] == 1
    with wave.open(str(dst), "rb") as wav:
        assert wav.getnframes() == 7200 * 8000


def test_full_disk_before_writing(tmp_path, monkeypatch):
    src = recording(tmp_path / "sound.wav", signal(4))
    monkeypatch.setattr(clean_sound.shutil, "disk_usage", lambda path: type("Disk", (), {"free": 0}))
    with pytest.raises(CantDo, match="space"):
        render(src)
    assert list(tmp_path.iterdir()) == [src]


@pytest.mark.parametrize("shape", ["quiet", "variable", "spike"])
def test_louder_across_different_peak_and_average_levels(tmp_path, shape):
    x = signal(8, noise=.002, level=.02)
    if shape == "variable":
        x[-3*RATE:] *= 15
    elif shape == "spike":
        x[RATE] = .95
    src = recording(tmp_path / "speech.wav", x)
    before = read(src)
    after = read(render(src, "louder")[0])
    assert after[RATE:3*RATE].std() > 1.5 * before[RATE:3*RATE].std()
    assert len(after) == len(before) and abs(after).max() < .98
