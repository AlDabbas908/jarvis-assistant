"""Jarvis's own voice taken out of the microphone (echo.py), with a pretend speaker right beside a pretend microphone."""
import types

import numpy as np
import pytest

from jarvis import echo
from jarvis.echo import RATE, EchoCanceller, captured_at, make_canceller
from jarvis.voice_in import BargeIn, Microphone
from test_voice import FakeMic, FakeSpeaker, frame_at

FRAME = 1280
OUT = 24000  # what his voice is made at


def talking(seconds: float, rate: int, seed: int, level: float = 0.07) -> np.ndarray:
    """Something with the shape of speech: a buzzing voice whose pitch and sound keep changing, in syllables."""
    rng = np.random.default_rng(seed)
    n = int(seconds * rate)
    t = np.arange(n) / rate
    knots = np.arange(0, seconds + 0.2, 0.12)
    pitch = np.interp(t, knots, rng.uniform(90, 180, len(knots)))
    loud = np.interp(t, knots, rng.choice([0.0, 0.5, 1.0], len(knots), p=[0.25, 0.35, 0.4]))
    phase = 2 * np.pi * np.cumsum(pitch) / rate
    voice = sum(np.interp(t, knots, rng.uniform(0, 1, len(knots))) * np.sin(k * phase) for k in range(1, 25))
    voice = (voice + rng.standard_normal(n)) * loud
    return (voice / np.sqrt(np.mean(voice ** 2)) * level).astype(np.float32)


def rms(x):
    return float(np.sqrt(np.mean(np.square(x))))


class Desk:
    """A speaker and a microphone side by side, on a clock of their own."""

    def __init__(self, canceller, gain, late=0.0):
        """late: how much later his voice arrives than the sound system claims."""
        self.canceller, self.gain, self.late, self.now = canceller, gain, late, 100.0
        self.wobble = np.random.default_rng(0)
        rng = np.random.default_rng(1)
        self.room = rng.standard_normal(2400) * 10 ** (-3 * np.arange(2400) / 2400) * 0.1
        self.room[0] = 1.0

    def answer(self, seconds, seed, user=None, at=0.0):
        """He talks. Gives what the microphone hears, before and after (as floats), and what he played."""
        his = talking(seconds, OUT, seed)
        x = np.interp(np.arange(int((seconds + 1) * RATE)) / RATE, np.arange(len(his)) / OUT, his, right=0.0)
        heard = np.convolve(np.tanh(4 * x) / 4, self.room)[:len(x)]
        heard *= self.gain * rms(x) / rms(heard)
        heard = np.roll(heard, int(self.late * RATE)) + np.random.default_rng(seed).standard_normal(len(x)) * 0.0008
        if user is not None:
            heard[int(at * RATE):int(at * RATE) + len(user)] += user
        raw = (heard.clip(-1, 1) * 32767).astype(np.int16)
        events = [(max(0.0, i / OUT - 0.05), 0, i) for i in range(0, len(his), 960)]
        events += [((i + FRAME) / RATE, 1, i) for i in range(0, len(raw) - FRAME + 1, FRAME)]
        out = raw.copy()
        for when, mic, i in sorted(events):
            when += self.now + abs(self.wobble.normal(0, 0.003))
            if mic:
                out[i:i + FRAME] = self.canceller.clean(raw[i:i + FRAME], when - FRAME / RATE)
            else:
                self.canceller.played(his[i:i + 960], OUT, when)
        self.now += seconds + 6
        return raw / 32768, out / 32768, x


def cuts_in(barge, heard, x) -> bool:
    votes = []
    for i in range(0, len(heard) - FRAME + 1, FRAME):
        said = x[max(0, i + FRAME - 4800):i + FRAME]
        barge.speaker.level = max(rms(said[k:k + 640]) for k in range(0, len(said) - 639, 640))
        votes.append(barge._is_user((heard[i:i + FRAME] * 32767).astype(np.int16), settling=i < 5 * FRAME))
        if sum(votes[-6:]) >= 3:
            return True
    return False


def ears(cancelled):
    barge = BargeIn(FakeMic(), FakeSpeaker(0.0), cancelled=cancelled)
    barge.speaker.speaking.set()
    return barge


def needs_the_canceller():
    pytest.importorskip("livekit.rtc")


def test_without_it_he_cuts_himself_off_when_he_gets_louder():
    """What the Mac's log of 2026-12-23 shows: he had learnt an echo of 0.03, and then it was 0.65."""
    class Nothing:
        def played(self, *_): pass
        def clean(self, frame, at): return frame
    desk, barge = Desk(Nothing(), 0.03), ears(False)
    raw, _, x = desk.answer(5, 1)
    assert not cuts_in(barge, raw, x)
    desk.gain = 0.65
    raw, _, x = desk.answer(5, 2)
    assert cuts_in(barge, raw, x)


@pytest.mark.parametrize("late", [-0.05, 0.0, 0.15])
def test_his_voice_is_taken_out_however_loud(late):
    needs_the_canceller()
    desk, barge = Desk(EchoCanceller(), 0.03, late), ears(True)
    for seed, gain in enumerate([0.03, 0.65, 0.2, 0.65]):
        desk.gain = gain
        raw, clean, x = desk.answer(5, seed)
        assert not cuts_in(barge, clean, x), (seed, gain)
        if seed and gain == 0.65:
            assert rms(clean) < rms(raw) / 5
    assert desk.canceller.delay == pytest.approx(late, abs=0.02)


def test_someone_talking_over_him_still_gets_through():
    needs_the_canceller()
    desk, barge = Desk(EchoCanceller(), 0.4), ears(True)
    _, clean, x = desk.answer(5, 1)
    assert not cuts_in(barge, clean, x)
    _, clean, x = desk.answer(5, 2, user=talking(1.5, RATE, 50, level=0.08), at=3.0)
    before = 3 * RATE // FRAME * FRAME
    assert not cuts_in(barge, clean[:before], x[:before])
    assert cuts_in(barge, clean[before:], x[before:])


def test_nothing_is_changed_while_he_is_quiet():
    needs_the_canceller()
    c, frame = EchoCanceller(), frame_at(0.05)
    assert c.clean(frame, 10.0) is frame
    c.played(np.full(960, 0.1, np.float32), OUT, 10.0)
    assert c.clean(frame, 10.0) is not frame
    assert c.clean(frame, 11.0) is frame


def test_a_pause_between_sentences_stays_a_pause():
    c = EchoCanceller.__new__(EchoCanceller)
    c._lock, c._voice, c._rate, c._from = echo.threading.Lock(), np.zeros(0, np.float32), RATE, 0.0
    piece = np.full(960, 0.1, np.float32)  # 40 ms
    c.played(piece, OUT, 10.0)
    c.played(piece, OUT, 10.02)  # written ahead: it follows on
    assert len(c._voice) == 1920
    c.played(piece, OUT, 10.58)  # half a second later than it could have been
    assert len(c._voice) == pytest.approx(1920 + 12000 + 960, abs=2)
    for _ in range(200):
        c.played(piece, OUT, 0.0)
    assert len(c._voice) == int(echo.KEEP * OUT)  # it doesn't grow for ever
    assert c._from == pytest.approx(10.58 + 0.04 + 8 - echo.KEEP, abs=0.01)


def test_the_microphone_carries_on_if_it_breaks(monkeypatch, capsys):
    monkeypatch.setattr(Microphone, "_open", lambda self: None)

    def broken(frame, at):
        raise RuntimeError("no")
    mic = Microphone(clean=broken)
    frame = frame_at(0.05)
    for _ in range(2):
        mic._callback(frame.reshape(-1, 1), FRAME, None, None)
    assert mic.clean is None and (mic._q.get() == frame).all() and (mic._q.get() == frame).all()
    assert capsys.readouterr().out.count("stopped taking") == 1


def test_only_on_a_mac_unless_asked(monkeypatch):
    monkeypatch.setattr(echo, "EchoCanceller", lambda: "on")
    assert make_canceller({}, mac=True) == "on" and make_canceller({}, mac=False) is None
    assert make_canceller({"echo_cancel": True}, mac=False) == "on"
    assert make_canceller({"echo_cancel": False}, mac=True) is None

    def missing():
        raise ImportError("no livekit")
    monkeypatch.setattr(echo, "EchoCanceller", missing)
    assert make_canceller({}, mac=True) is None


def test_when_a_frame_began(monkeypatch):
    monkeypatch.setattr(echo.time, "monotonic", lambda: 50.0)
    said = types.SimpleNamespace
    assert captured_at(said(currentTime=7.0, inputBufferAdcTime=6.88), 0.08) == pytest.approx(49.88)
    for useless in (None, said(currentTime=0.0, inputBufferAdcTime=0.0), said(currentTime=9.0, inputBufferAdcTime=1.0)):
        assert captured_at(useless, 0.08) == pytest.approx(49.92)


def test_everything_he_says_is_passed_on(monkeypatch):
    """Through the HUD's wrapper too. A fault there doesn't silence him."""
    from jarvis.hud import EventBus, HudSpeaker
    from test_voice import FakeStream, ToneSpeaker, _fake_sounddevice
    _fake_sounddevice(monkeypatch)
    got, inner = [], ToneSpeaker()
    HudSpeaker(inner, EventBus()).hear_too(lambda piece, rate, at: got.append((len(piece), rate, at - echo.time.monotonic())))
    inner.say("One.")
    assert sum(n for n, _, _ in got) == 4000 and {rate for _, rate, _ in got} == {8000}
    assert all(0 < ahead < 0.05 for _, _, ahead in got[:1])

    def broken(*_):
        raise RuntimeError("no")
    inner.hear_too(broken)
    FakeStream.written = 0
    inner.say("Two.")
    assert FakeStream.written == 4000


def test_the_voice_loop_joins_the_two(monkeypatch):
    """What he plays and what the microphone hears go to the same canceller."""
    import test_voice_loop
    made = []

    class Canceller:
        def __init__(self): made.append(self)
        def played(self, *_): pass
        def clean(self, frame, at): return frame
    monkeypatch.setattr(echo, "make_canceller", lambda cfg, mac: Canceller())
    voices, first = [], test_voice_loop.Voice.__init__
    monkeypatch.setattr(test_voice_loop.Voice, "__init__", lambda self: (first(self), voices.append(self))[0])
    test_voice_loop.talk(monkeypatch, [])
    assert voices[0].tells == made[0].played
