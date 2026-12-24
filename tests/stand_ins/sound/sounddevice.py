"""Stands in for the microphone and the speaker in live_start.py, on a computer that has neither.

The microphone hears silence, and each .pcm file (16 kHz, 16 bit) that turns up in JARVIS_CHECK_SAYS. What is played takes
as long as it would, and leaves a file called out.played there once there has been some sound in it.
"""
import os
import threading
import time
from pathlib import Path

import numpy as np

SAYS = Path(os.environ["JARVIS_CHECK_SAYS"])


class InputStream:
    def __init__(self, samplerate, channels, dtype, blocksize, callback):
        assert (samplerate, channels, dtype) == (16000, 1, "int16"), "the clips are made for this"
        self.size, self.callback, self._over = blocksize, callback, threading.Event()

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        waiting, due = np.zeros(0, dtype=np.int16), time.monotonic()
        while not self._over.is_set():
            for f in sorted(SAYS.glob("*.pcm")):
                waiting = np.concatenate([waiting, np.fromfile(f, dtype="<i2")])
                f.unlink()
            frame, waiting = waiting[:self.size], waiting[self.size:]
            frame = np.pad(frame, (0, self.size - len(frame)))
            frame[0] = frame[0] or 1  # a real microphone is never quite silent: one that is has been kept from him by macOS
            self.callback(frame.reshape(-1, 1), self.size, None, None)
            due += self.size / 16000
            time.sleep(max(0, due - time.monotonic()))

    def stop(self):
        self._over.set()

    close = abort = stop


class OutputStream:
    latency = 0.02

    def __init__(self, samplerate, **_):
        self.rate = samplerate

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def write(self, data):
        if np.abs(data).max(initial=0) > 0.01:
            (SAYS / "out.played").touch()
        time.sleep(len(data) / self.rate)

    def abort(self):
        pass


def query_hostapis():
    return []


def query_devices(*_):
    return []


def _initialize():
    pass


_terminate = _initialize
