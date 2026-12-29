"""Private microphone capture, local audio files and playback for hummed tracks. The microphone take lives only in memory."""
from __future__ import annotations

import io
import queue
import threading
import time
import wave

import numpy as np

from .hum_melody import RATE, LIMIT
from .shush import hisses

FORMATS = {".wav": "wav", ".mp3": "mp3", ".m4a": "mov", ".aac": "aac", ".ogg": "ogg", ".opus": "ogg", ".flac": "flac", ".aiff": "aiff"}


def read_file(path, limit=LIMIT):
    import av

    chunks, count = [], 0
    with path.open("rb") as data, av.open(data, format=FORMATS[path.suffix.lower()], options={"protocol_whitelist": "file"}) as container:
        mono = av.AudioResampler(format="flt", layout="mono", rate=RATE)
        for frame in container.decode(audio=0):
            for piece in mono.resample(frame):
                chunks.append(piece.to_ndarray().ravel())
                count += piece.samples
            if count >= RATE*limit:
                break
        else:
            chunks.extend(p.to_ndarray().ravel() for p in mono.resample(None))
    return np.concatenate(chunks)[:RATE*limit] if chunks else np.empty(0, np.float32)


class StopSound:
    """An isolated “stop”: sibilant, brief closure, vowel and silence. Times are in 20 ms pieces."""

    def __init__(self):
        self.start = None
        self.hiss = self.voiced = self.quiet = 0

    def end(self, frame, offset, floor):
        for at in range(0, len(frame)-319, 320):
            x = frame[at:at+320]
            loud = np.sqrt(np.mean(x*x)) > floor
            if loud and hisses(x, floor):
                if self.start is None or self.voiced:
                    self.start = offset+at
                    self.hiss = self.voiced = 0
                self.hiss += 1
                self.quiet = 0
            elif self.start is not None:
                if loud:
                    self.voiced += 1
                    self.quiet = 0
                else:
                    self.quiet += 1
                if self.quiet >= 7 and self.hiss >= 2 and 2 <= self.voiced <= 20:
                    return self.start
                if self.quiet >= 8 or self.voiced > 20 or self.hiss > 15:
                    self.start = None
        return None


class Take:
    """Microphone.aside sends silence to all other listeners. Drop even the prompt until it has been said."""

    def __init__(self, mic, off):
        self.mic, self.off = mic, off
        self.frames = queue.Queue(maxsize=600)
        self.ready, self.finished = threading.Event(), threading.Event()
        self.floor = max(50, min(600, mic.noise_floor)*1.8)
        mic.aside = self

    def __call__(self, frame):
        if self.ready.is_set() and not self.finished.is_set():
            try:
                self.frames.put_nowait(frame)
            except queue.Full:
                self.finished.set()

    def collect(self):
        heard, count, quiet = [], 0, 0
        stop_sound = StopSound()
        end = LIMIT*RATE
        try:
            if not self.ready.wait(20):
                return None
            deadline = time.monotonic()+8
            while time.monotonic() < deadline and (not self.finished.is_set() or not self.frames.empty()):
                if self.off() or self.mic.aside is not self:
                    raise ValueError("The microphone is off or in use, sir.")
                try:
                    frame = self.frames.get(timeout=.1)
                except queue.Empty:
                    continue
                x = frame.astype(np.float32)
                level = np.sqrt(np.mean(x*x))
                loud = level > self.floor
                if not loud and level > 25:
                    # A quiet whistle or hum can concentrate its power in a few bins
                    # even when its overall level is below the room threshold.
                    power = abs(np.fft.rfft((x-x.mean())*np.hanning(len(x))))**2
                    loud = power[5:].max() > .22*power.sum()
                if not heard:
                    if not loud:
                        continue
                    deadline = time.monotonic()+LIMIT
                heard.append(frame)
                count += len(frame)
                quiet = 0 if loud else quiet+len(frame)
                stopped = stop_sound.end(x, count-len(frame), self.floor)
                if stopped is not None:
                    end = stopped
                    break
                if quiet >= 2*RATE or count >= LIMIT*RATE:
                    break
            if self.off():
                raise ValueError("The microphone is off, sir.")
            return np.concatenate(heard)[:end].astype(np.float32)/32768 if heard else None
        finally:
            self.finished.set()
            if self.mic.aside is self:
                self.mic.aside = None
            while not self.frames.empty():
                self.frames.get_nowait()


def play_file(path, stopped):
    """Use our own output stream so stopping the track leaves the assistant's voice alone."""
    import sounddevice as sd

    from .sound_devices import HIS

    if stopped.is_set():
        return
    # Let the file go before playback so an edit or deletion works on Windows too.
    with HIS.playing(), wave.open(io.BytesIO(path.read_bytes()), "rb") as wav, sd.RawOutputStream(samplerate=wav.getframerate(), channels=2, dtype="int16") as out:
        while not stopped.is_set():
            block = wav.readframes(2048)
            if not block:
                break
            out.write(block)
