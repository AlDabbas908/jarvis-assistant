"""Private Core Audio taps. No input device, file, or permission probe at startup."""
from __future__ import annotations

import os
import platform
import threading
import time
from collections import deque
from contextlib import contextmanager

import numpy as np

from ..music_pulse import RATE

TRY_SECONDS = 3
QUIET = ("I heard only silence. Play something and try again. If it was already playing, open System Settings, "
         "Privacy & Security, Screen & System Audio Recording and allow system audio for Terminal. Quit Terminal and restart me.")
MISSING = "I couldn't open Mac audio. Check that catap is installed and Terminal has System Audio Recording permission."
# Only a successful trial, never the sound, is shared with the silent screen recorder. It expires on exit.
heard = threading.Event()


def local_console():
    from . import native

    try:
        return not any(native.session_state())
    except Exception:
        return False  # unable to verify who is at this Mac


def supported() -> bool:
    try:
        return tuple(map(int, platform.mac_ver()[0].split(".")[:2])) >= (14, 2)
    except ValueError:
        return False


def _mono(buffer):
    fmt = buffer.format
    kind = {("float", 32): "f4", ("signed_integer", 16): "i2", ("signed_integer", 24): "i3",
            ("signed_integer", 32): "i4"}.get((fmt.sample_type, fmt.bits_per_sample))
    if not kind or fmt.num_channels != 1 or not 8000 <= fmt.sample_rate <= 384000:
        raise ValueError("Unsupported Mac sound format")
    if kind == "i3":  # packed little-endian PCM, shifted into the high bytes for sign extension
        samples = np.zeros((buffer.frame_count, 4), np.uint8)
        samples[:, 1:] = np.frombuffer(buffer.data, np.uint8).reshape(-1, 3)
        block = samples.view("<i4").ravel().astype(np.float32) / 2**31
    else:
        block = np.frombuffer(buffer.data, kind).astype(np.float32, copy=False)
        if kind.startswith("i"):
            block /= 2 ** (fmt.bits_per_sample - 1)
    if not np.isfinite(block).all():
        raise ValueError("Invalid audio")
    return block


class Sound:
    """Like spotify_sound on Windows. No process means the system mix minus this Python process."""

    def __init__(self, process=None, *, permitted=lambda: True):
        self.permitted = permitted
        self.process = process
        self._lock = threading.Lock()
        self._blocks = deque(maxlen=64)
        self._ready = threading.Event()
        self._fraction = 0.0
        self._session = None

    def _buffer(self, buffer, session):
        # catap calls from its worker. Never wait for the reader or stop a tap here.
        if self._session is not session:
            return
        data = _mono(buffer)
        if not len(data):
            return
        with self._lock:
            if self._session is not session:
                return
            self._blocks.append((data.copy(), buffer.format.sample_rate))
        if not self._ready.is_set() and np.max(np.abs(data)) >= 1e-4:
            self._ready.set()

    def __enter__(self):
        if not supported():
            raise OSError(MISSING)
        import catap

        self._ready.clear()
        self._fraction = 0.0
        options = dict(mono=True, on_buffer=lambda block: self._buffer(block, session), max_pending_buffers=32)
        if self.process is None:
            me = catap.find_process_by_pid(os.getpid())
            if me is None:  # never fall back to a tap that includes Jarvis
                raise OSError("Start me in voice mode so I can leave my own voice out.")
            session = catap.record_system_audio(exclude=[me], **options)
        else:
            session = catap.record_process(self.process, **options)
        self._session = session
        try:
            if not self.permitted():
                raise PermissionError(MISSING)
            session.start()
            until = time.monotonic() + TRY_SECONDS
            while not self._ready.wait(0.05) and time.monotonic() < until:
                if not self.permitted() or session.capture_failed:
                    raise OSError(MISSING)
            ready = self._ready.is_set()
            if not self.permitted():
                raise OSError(MISSING)
            if session.capture_failed:
                raise OSError(MISSING)
            if not ready:
                raise PermissionError(QUIET)
            heard.set()
            return self
        except BaseException:
            self.__exit__()
            raise

    def __exit__(self, *_):
        session, self._session = self._session, None
        try:
            if session:
                session.close()
        finally:
            with self._lock:
                self._blocks.clear()

    def alive(self):
        if self._session is None or self._session.capture_failed or not self.permitted():
            return False
        if self.process is None:
            return True
        # MusicPulse checks this every few seconds. Drop the tap when playback stops or the player restarts.
        import catap

        current = catap.find_process_by_pid(self.process.pid)
        return bool(current and current.is_outputting and current.audio_object_id == self.process.audio_object_id)

    def read(self):
        if self._session is None or self._session.capture_failed or not self.permitted():
            raise OSError(MISSING)
        with self._lock:
            blocks = list(self._blocks)
            self._blocks.clear()
        if not blocks:
            return np.empty(0, np.float32)
        rate = blocks[0][1]
        if any(r != rate for _, r in blocks):
            raise OSError("The output device changed.")
        data = np.concatenate([d for d, _ in blocks])
        if rate == RATE:
            return data
        # Carry the fractional sample across reads so that 48 kHz playback keeps time with the minute.
        step = rate / RATE
        positions = np.arange(self._fraction, len(data), step)
        self._fraction += len(positions) * step - len(data)
        return np.interp(positions, np.arange(len(data)), data).astype(np.float32)


def try_sound(cancel=None) -> str:
    """A cancelled or stalled native check cannot hold the user or grant later consent."""
    if heard.is_set():
        return ""
    cancel = cancel or threading.Event()
    done = threading.Event()
    problem = MISSING

    def probe():
        nonlocal problem
        try:
            with Sound(permitted=lambda: not cancel.is_set() and local_console()):
                problem = ""
        except PermissionError:
            problem = QUIET
        except Exception:
            problem = MISSING
        finally:
            done.set()

    threading.Thread(target=probe, name="Mac audio check", daemon=True).start()
    deadline = time.monotonic() + TRY_SECONDS + 0.5
    while not done.wait(0.05):
        if cancel.is_set() or time.monotonic() >= deadline:
            cancel.set()
            return "I stopped the sound check."
    return "I stopped the sound check." if cancel.is_set() else problem


def spotify():
    """Only the player (including its audio helper), never a system mix for the visualiser."""
    import catap

    return next((p for p in catap.list_audio_processes()
                 if p.is_outputting and (p.bundle_id == "com.spotify.client" or (p.bundle_id or "").startswith("com.spotify.client."))), None)


class Music:
    """An explicit local request starts the existing pulse worker. A failed trial ends it until asked again."""
    def __init__(self, stage, busy, away, tell):
        self.stage, self.busy, self.away, self.tell = stage, busy, away, tell
        self.pulse = None
        self.live = False

    def _visible(self):
        return (self.stage.bus.watched("music") and not self.stage.bus.showcase
                and not getattr(self.stage.lock, "up", False) and local_console())

    def switch(self, on):
        from ..music_pulse import MusicPulse

        if not on:
            if self.pulse:
                self.pulse.stop.set()
            self.stage.dance = False
            return "Standing still."
        if self.away():
            return "Ask me at this Mac to move to the music."
        if self.busy() or not self._visible():
            return "Open my display outside a game first."
        if self.pulse and not self.pulse.stop.is_set():
            return "I'm already following Spotify." if self.live else "I'm waiting for Spotify."
        try:
            if spotify() is None:
                return "Play something in Spotify on this Mac, then say “move to the music”."
        except Exception:
            return MISSING
        self.stage.dance = False
        pulse = self.pulse = MusicPulse(self.stage.bus, busy=self.busy, find=lambda: self._find(pulse),
                                        listen=lambda process: self._listen(pulse, process), lag=lambda: 0.0)
        threading.Thread(target=pulse.run, name="Spotify beats", daemon=True).start()
        return "I'll check I can hear Spotify first."

    def _find(self, pulse):
        try:
            return spotify()
        except Exception:
            pulse.stop.set()
            self.tell(MISSING)
            return None

    @contextmanager
    def _listen(self, pulse, process):
        try:
            def permitted():
                return self.pulse is pulse and not pulse.stop.is_set() and self._visible()

            with Sound(process, permitted=permitted) as sound:
                if not pulse.stop.is_set():
                    self.live = self.stage.dance = True
                    self.stage._changed()
                yield sound
        except Exception as e:
            if not pulse.stop.is_set():
                pulse.stop.set()
                self.stage.dance = False
                self.tell(QUIET if isinstance(e, PermissionError) else MISSING)
            raise
        finally:
            pulse.stop.set()  # never reopen a tap after the player or display went away
            if self.pulse is pulse:
                self.live = self.stage.dance = False
                self.stage._changed()
