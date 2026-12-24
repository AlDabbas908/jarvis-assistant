""" "Shhh" stops him by its sound: speech recognition writes nothing for it."""
import numpy as np
import pytest

from jarvis.commands import classify
from jarvis.shush import Shush, only_a_shush
from jarvis.voice_in import FRAME, SAMPLE_RATE

RNG = np.random.default_rng(3)
FLOOR = 300.0  # as loud as speech must be, of 32768


def noise(seconds, low, high, loud):
    n = int(seconds * SAMPLE_RATE) // FRAME * FRAME
    f = np.fft.rfft(RNG.standard_normal(n))
    hz = np.fft.rfftfreq(n, 1 / SAMPLE_RATE)
    f[(hz < low) | (hz > high)] = 0
    x = np.fft.irfft(f, n)
    return x / np.sqrt((x ** 2).mean()) * loud


def voiced(seconds, loud, hz=130):
    t = np.arange(int(seconds * SAMPLE_RATE) // FRAME * FRAME) / SAMPLE_RATE
    x = sum(np.sin(2 * np.pi * hz * k * t) / k for k in range(1, 20)) * (1 + 0.5 * np.sin(2 * np.pi * 4 * t))
    return x / np.sqrt((x ** 2).mean()) * loud


def frames(x):
    return [(f * 32767).clip(-32768, 32767).astype(np.int16) for f in x.reshape(-1, FRAME)]


def heard(x):
    s = Shush()
    return any([s.heard(f, FLOOR) for f in frames(np.concatenate([noise(0.8, 50, 7000, 0.0005), x]))])


def test_a_shush_is_heard():
    assert heard(noise(0.7, 1800, 7500, 0.05))


@pytest.mark.parametrize("sound", [voiced(1.0, 0.05), noise(1.0, 50, 400, 0.05), noise(0.2, 1800, 7500, 0.05)], ids=["talking", "a rumble", "one s"])
def test_other_sounds_are_not(sound):
    assert not heard(sound)


def test_a_fan_that_was_already_on_is_not():
    s = Shush()
    assert not any([s.heard(f, FLOOR) for f in frames(noise(3, 1800, 7500, 0.05))][5:])


def test_a_recording_with_nothing_else_in_it():
    quiet = noise(0.5, 50, 7000, 0.0005)
    assert only_a_shush(np.concatenate([quiet, noise(0.7, 1800, 7500, 0.05), quiet]).astype(np.float32), FLOOR)
    assert not only_a_shush(np.concatenate([quiet, noise(0.7, 1800, 7500, 0.05), voiced(1.0, 0.05)]).astype(np.float32), FLOOR)


@pytest.mark.parametrize("said", ["Shh.", "Shhh!", "Shush", "Shhhhh, Jarvis"])
def test_written_down_it_is_stop(said):
    assert classify(said) == "stop"
