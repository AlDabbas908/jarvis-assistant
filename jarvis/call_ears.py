"""One foreground call window, chosen once. Only its process tree feeds the second channel.
The microphone never waits for Windows, and neither source waits for speech recognition.
"""
from __future__ import annotations

import sys
import threading
import time
from collections import deque
from contextlib import nullcontext

import numpy as np

from .actions.windows import BROWSERS
from .lessons import PIECE, Listener, louder
from .mac import IS_MAC
from .missed import resampled
from .music_pulse import RATE, spotify_sound
from .subtitle_ears import tidy
from .voice_in import FRAME, SAMPLE_RATE, is_echo, not_noise

APPS = {"zoom.exe": "zoom", "zoom.us.exe": "zoom", "zoom workplace.exe": "zoom",
        "teams.exe": "teams", "ms-teams.exe": "teams", "microsoft teams (work or school).exe": "teams",
        "discord.exe": "discord", "discordptb.exe": "discord", "discordcanary.exe": "discord",
        **{name: "browser" for name in BROWSERS | {"safari.exe", "chromium.exe"}}}
BLOCK = FRAME * RATE // SAMPLE_RATE


class Window:
    def __init__(self, desktop, window, sound):
        self.desktop, self.window, self.sound = desktop, window, sound
        self.browser = APPS.get(window.exe.lower()) == "browser"

    def open(self):
        w = self.window
        return any((x.id, x.pid, x.exe) == (w.id, w.pid, w.exe) for x in self.desktop.windows())

    def foreground(self):
        return self.desktop.front() == self.window.id and self.open()

    def listen(self):
        return self.sound(self.window.pid) if self.sound else nullcontext()


def select(desktop, app="", *, mac=IS_MAC, build=None, sound=spotify_sound):
    """Never guess between open programs or fall back to the whole computer."""
    if not mac:
        if build is None:
            build = sys.getwindowsversion().build if sys.platform == "win32" else 0
        if build < 19041:
            raise ValueError("Hearing both sides needs Windows 10 version 2004 or later.")
    try:
        front = desktop.front()
        for w in desktop.windows():
            kind = APPS.get(w.exe.lower())
            if w.id == front and w.pid and kind and (not app or kind == app):
                return Window(desktop, w, None if mac else sound)
    except Exception:
        pass
    raise ValueError("Bring the call window to the front in Zoom, Teams, Discord or your browser and ask again.")


def find(pc, app):
    if IS_MAC:
        from .mac.desktop import MacDesktop as Desktop
    else:
        from .actions.windows import Desktop
    return select(Desktop(pc), app)


def without_echo(mic, other):
    """Subtract a delayed copy of the speakers. Leave simultaneous, unrelated speech alone.
    Re-estimate the delay and gain each second, including Bluetooth output lag.
    """
    clean = mic.astype(np.float32)
    if not other.any() or not mic.any():
        return mic
    lag = SAMPLE_RATE // 2
    played = np.pad(other.astype(np.float32), lag)
    for start in range(0, len(mic), SAMPLE_RATE):
        part = clean[start:start + SAMPLE_RATE]
        ref = played[start:start + len(part) + 2 * lag]
        if not part.any() or not ref.any():
            continue
        n = 1 << (len(ref) - 1).bit_length()
        corr = np.fft.irfft(np.fft.rfft(ref, n) * np.fft.rfft(part, n).conj(), n)[:2 * lag + 1]
        offset = int(np.argmax(abs(corr)))
        match = ref[offset:offset + len(part)]
        energy = match @ match
        if energy and abs(corr[offset]) > .18 * np.sqrt(energy * (part @ part)):
            part -= match * (corr[offset] / energy)
    return np.clip(clean, -32768, 32767).astype(np.int16)


class CallListener(Listener):
    """One lesson listener, with paired frames. Only tap() hears the microphone."""
    def __init__(self, hear, on_words, window, ended, recent=(), allowed=lambda: True):
        super().__init__(hear, on_words)
        self.window, self.ended, self.recent = window, ended, tuple(recent)
        self.allowed = allowed
        self._mic = deque(maxlen=100)
        self._played = deque(maxlen=100)  # eight seconds, to recognise the callers through the speakers
        self._stop = threading.Event()
        self._capture = threading.Thread(target=self._listen, name="call-window", daemon=True)

    def start(self):
        super().start()
        self._capture.start()

    def tap(self, frame):
        if not self.paused and not self._stop.is_set():
            self._mic.append(frame)

    def echoed(self, audio):
        """Did the wake phrase and stop come through the loudspeakers?"""
        played = self._played.copy()
        if not played or len(audio) < FRAME:
            return False
        other = np.concatenate(played).astype(np.float32)
        mic = np.asarray(audio, np.float32)
        # The wake recording may include silence at either end. Match anywhere in the recent output.
        if not other.any() or not mic.any():
            return False
        n = 1 << (len(other) + len(mic) - 1).bit_length()
        corr = np.fft.irfft(np.fft.rfft(other, n) * np.fft.rfft(mic, n).conj(), n)
        offset = int(np.argmax(abs(corr)))
        if offset >= len(other):
            offset -= n
        match = other[max(0, offset):max(0, offset + len(mic))]
        return bool(match.any() and abs(corr[offset]) > .35 * np.linalg.norm(match) * np.linalg.norm(mic))

    def finish(self):
        self._stop.set()  # the capture thread flushes the last pair before ending the lesson worker

    def _listen(self):
        failed = False
        try:
            if not self._stop.is_set() and self.allowed() and self.window.foreground():
                with self.window.listen() as sound:
                    self._follow(sound)
        except Exception:
            failed = True  # no exception text from the call, and never try a different output
        finally:
            super().finish()
            if not self._stop.is_set():
                self.ended(self, failed)

    def _follow(self, sound):
        rest = np.empty(0, np.float32)
        checked = tick = time.monotonic()
        while not self._stop.is_set():
            now = time.monotonic()
            if now - checked >= .5:
                if self.behind > PIECE * 2:
                    raise TimeoutError  # recognition has stalled, don't keep accumulating audio
                if not self.allowed() or not self.window.open() or sound and not sound.alive():
                    break
                checked = now
            if sound:
                block = sound.read()
                if self._stop.is_set():
                    break
                rest = np.concatenate((rest, block))
            if self.paused:
                self._mic.clear()
                rest, tick = rest[:0], now
            # Windows may supply no packets at all during silence. Don't move subsequent speech forward.
            while (self._mic and (len(rest) >= BLOCK or not sound)) or now - tick >= 2 * FRAME / SAMPLE_RATE:
                rest = self._pair(rest)
                tick = max(tick + FRAME / SAMPLE_RATE, now - .5)
            self._stop.wait(.02)
        while self._mic or len(rest):
            rest = self._pair(rest)

    def _pair(self, rest):
        mic = self._mic.popleft() if self._mic else np.zeros(FRAME, np.int16)
        block = rest[:BLOCK]
        if len(block) < BLOCK:
            block = np.pad(block, (0, BLOCK - len(block)))
        them = np.clip(resampled(block, RATE, SAMPLE_RATE) * 32768, -32768, 32767).astype(np.int16)
        self._played.append(them)
        super().tap(np.column_stack((mic, them)))
        return rest[BLOCK:]

    def _lines(self, sound):
        audio = louder(sound)
        if audio is None:
            return []
        try:
            return [(start, end, t) for start, end, words in self.hear(audio)
                    if (t := not_noise(tidy(words))) and not is_echo(t, self.recent)]
        except Exception:
            return []

    def _piece(self, sound, at):
        mic, other = sound.T
        them = self._lines(other)
        you = self._lines(without_echo(mic, other))
        turns = [(s, "them", t) for s, _, t in them]
        for s, end, t in you:
            # A room echo can survive subtraction. Only compare with the same moment on the other side.
            overlap = [words for a, b, words in them if a < end + .5 and b > s - .5]
            if t not in overlap and not is_echo(t, overlap):
                turns.append((s, "you", t))
        for start, side, text in sorted(turns):
            self.on_words(f"{side}: {text}", at + start)
        self.recent = ()
