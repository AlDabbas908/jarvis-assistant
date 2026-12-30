"""Takes Jarvis's own voice out of what the microphone hears.

On a laptop the speaker sits right beside the microphone, so his voice comes back about as loud as the user's, and
loudness can't tell the two apart. But he knows exactly what he is playing. WebRTC's echo canceller, the one browsers
use for calls (in the livekit package), learns how that sounds by the time it reaches the microphone and removes it.

It needs to know which moment of his voice belongs to which moment of the recording, to within some tens of
milliseconds, and that this doesn't wobble. So both are kept as unbroken lines of samples on one clock, and how late
his voice really arrives is measured from the recording, as the times a computer gives for its sound can be well off.
"""
from __future__ import annotations

import threading
import time

import numpy as np

RATE = 16000
STEP = RATE // 100   # the canceller takes 10 ms at a time
LEAD = 0.03          # his voice is handed over this much early, as the canceller can't use what comes after its echo
TAIL = 0.5           # the room still sounds for a moment after he stops
KEEP = 3.0           # seconds of his voice kept, well over what is waiting to be played
PLAY_GAP = 0.03      # a later start than this is a real pause in the playing, not a wobble of the clock
MIC_GAP = 0.05       # likewise for the microphone
LISTEN = 1.5         # seconds of recording to measure the delay from
EARLY, LATE = 0.2, 0.4  # how far off the sound system's times may be, in seconds
CLEAR = 10.0         # how far the match must stand out (in standard deviations) to be believed


class EchoCanceller:
    def __init__(self):
        from livekit.rtc import AudioFrame, AudioProcessingModule

        self._frame = AudioFrame
        self._apm = AudioProcessingModule(echo_cancellation=True, high_pass_filter=True)
        self._lock = threading.Lock()
        self._voice, self._rate, self._from = np.zeros(0, np.float32), RATE, 0.0  # what he plays, and when it began
        self._next: float | None = None  # when the next microphone frame should begin
        self.delay = 0.0  # his voice reaches the microphone this much later than the sound system's times say
        self._raw: list[np.ndarray] = []  # unbroken recording to measure that from
        self._low, self._before = None, None  # the filter for changing the sample rate, and the samples it still needs

    def forget(self):
        """Discard the reference audio. A fresh block starts a new measurement."""
        with self._lock:
            self._voice = np.zeros(0, np.float32)
            self._before, self._low = None, None
            self._raw, self._next = [], None

    # ---------- what he plays ----------
    def played(self, piece: np.ndarray, rate: int, at: float):
        """piece (float, -1 to 1) starts to sound at `at` (time.monotonic), or straight after the last one if that is still playing."""
        piece = np.ravel(piece).astype(np.float32)
        with self._lock:
            end = self._from + len(self._voice) / self._rate
            if rate != self._rate or at > end + KEEP or not len(self._voice):
                self._voice, self._rate, self._from, end = np.zeros(0, np.float32), rate, at, at
                self._low = _low_pass(rate)
                self._before = np.zeros(len(self._low) - 1, np.float32)
            if at > end + PLAY_GAP:
                self._voice = np.concatenate([self._voice, np.zeros(int((at - end) * rate), np.float32)])
            joined = np.concatenate([self._before, piece])
            self._before = joined[len(piece):]
            self._voice = np.concatenate([self._voice, np.convolve(joined, self._low, "valid").astype(np.float32)])
            extra = len(self._voice) - int(KEEP * rate)
            if extra > 0:
                self._voice, self._from = self._voice[extra:], self._from + extra / rate

    # ---------- what the microphone hears ----------
    def clean(self, frame: np.ndarray, at: float) -> np.ndarray:
        """The int16 frame that began at `at`, without his voice. While he is quiet it is left exactly as it was."""
        with self._lock:
            voice, rate, start = self._voice, self._rate, self._from
        if not len(voice) or at > start + len(voice) / rate + TAIL:
            self._next, self._raw = None, []
            return frame
        if self._next is None or abs(at - self._next) > MIC_GAP:
            self._next, self._raw = at, []
        at, self._next = self._next, self._next + len(frame) / RATE
        self._raw.append(frame)
        if sum(map(len, self._raw)) >= LISTEN * RATE:
            self._measure(np.concatenate(self._raw), self._next, voice, rate, start)
            self._raw = []
        his = _between(voice, rate, start, at + LEAD - self.delay, len(frame))
        his = (his.clip(-1, 1) * 32767).astype(np.int16)
        out = frame.copy()
        for i in range(0, len(frame) - STEP + 1, STEP):
            self._apm.process_reverse_stream(self._frame(his[i:i + STEP].tobytes(), RATE, 1, STEP))
            heard = self._frame(bytearray(frame[i:i + STEP].tobytes()), RATE, 1, STEP)
            self._apm.process_stream(heard)
            out[i:i + STEP] = np.frombuffer(heard.data, np.int16)
        return out

    def _measure(self, heard: np.ndarray, end: float, voice: np.ndarray, rate: int, start: float):
        """Find his voice in the recording that ended at `end`, by comparing the two at every delay."""
        n = len(heard)
        his = _between(voice, rate, start, end - n / RATE, n)
        if np.sqrt(np.mean(his ** 2)) < 0.01:
            return
        size = 2 * n
        both = np.fft.rfft(heard.astype(np.float32), size) * np.conj(np.fft.rfft(his, size))
        match = np.fft.irfft(both / (np.abs(both) + 1e-9), size)  # every pitch counts the same, which gives one sharp peak
        match = np.concatenate([match[-int(EARLY * RATE):], match[:int(LATE * RATE)]])
        at = int(np.argmax(np.abs(match)))
        found = at / RATE - EARLY
        if abs(match[at]) > CLEAR * match.std() and abs(found - self.delay) > 0.008:
            self.delay = found


def _between(voice: np.ndarray, rate: int, start: float, at: float, n: int) -> np.ndarray:
    """n samples, at the microphone's rate, of the voice that began at `start`, from the moment `at`."""
    return np.interp((at - start + np.arange(n) / RATE) * rate, np.arange(len(voice)), voice, left=0.0, right=0.0)


def _low_pass(rate: int, taps: int = 31) -> np.ndarray:
    """Keeps what fits in the microphone's sample rate."""
    n = np.arange(taps) - (taps - 1) / 2
    cut = min(0.5, 0.46 * RATE / rate)
    h = 2 * cut * np.sinc(2 * cut * n) * np.hamming(taps)
    return (h / h.sum()).astype(np.float32)


def make_canceller(voice_cfg: dict, mac: bool) -> EchoCanceller | None:
    """voice.echo_cancel: auto (on a Mac), true or false. None when it is off or its package isn't there."""
    wanted = voice_cfg.get("echo_cancel", "auto")
    if not (mac if str(wanted).lower() == "auto" else wanted):
        return None
    try:
        return EchoCanceller()
    except Exception as e:
        print(f"[voice] can't take his own voice out of the microphone ({e.__class__.__name__}: {e}). "
              "He may hear himself on a loud speaker.")
        return None


def captured_at(info, frame_seconds: float) -> float:
    """When a microphone frame began (time.monotonic), from what the sound system says about it."""
    try:
        ago = info.currentTime - info.inputBufferAdcTime
    except AttributeError:
        ago = 0.0
    return time.monotonic() - (ago if frame_seconds <= ago < 1.0 else frame_seconds)
