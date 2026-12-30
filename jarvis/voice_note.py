"""A private take, with no wake word, command handling, transcript or microphone playback echo."""
from __future__ import annotations

import queue
import re
import time
from contextlib import nullcontext

import numpy as np

from . import voice_audio, welcome_back
from .actions.pc import ActionError
from .nowplaying import now_playing
from .voice_in import FRAME, SAMPLE_RATE, _unsure, rms
from .voice_out import PLAYING, SilentSpeaker, output_device

LIMIT = 120
SILENT = "I didn't hear a message. Nothing was sent."


def stop_at(ears, tail):
    """Only look for a final “that's it” in the last two seconds at a pause.
    Use local word boundaries, never the ordinary transcriber, translator or planner.
    Return a sample offset, never words."""
    segments, _ = ears.model.transcribe(tail.astype(np.float32) / 32768, beam_size=1, word_timestamps=True,
                                        temperature=0.0, condition_on_previous_text=False, vad_filter=False)
    words = [w for segment in segments if not _unsure(segment) for w in segment.words or ()]
    for n in (2, 3, 1):
        last = words[-n:]
        if not last or min(w.probability for w in last) < 0.5:
            continue
        if re.sub("[^a-z]", "", "".join(w.word.lower() for w in last)) in ("thatsit", "thatisit"):
            if last[-1].end >= len(tail) / SAMPLE_RATE - 0.45:
                return max(0, round(last[0].start * SAMPLE_RATE))
    return None


class Take:
    exclusive = True  # voice_in.Microphone diverts even the room and name listeners

    def __init__(self):
        self.frames = queue.Queue()
        self.until = 0.0

    def __call__(self, frame):
        if time.monotonic() < self.until:
            self.frames.put_nowait(frame)

    def collect(self, floor, pause, stopped, check, ending):
        """The clock limits a stalled input. Sample counts also bound a fast or buffered one."""
        audio = np.empty(SAMPLE_RATE * LIMIT, np.int16)
        count = first = last = checked = 0
        self.until = time.monotonic() + LIMIT
        while count < len(audio) and time.monotonic() < self.until:
            check()
            if stopped():
                break
            try:
                frame = self.frames.get(timeout=0.08)
            except queue.Empty:
                if time.monotonic() > self.until - LIMIT + count / SAMPLE_RATE + 3:
                    raise ActionError("I lost the microphone. Nothing was sent.")
                continue
            frame = frame[:len(audio) - count]
            audio[count:count + len(frame)] = frame
            count += len(frame)
            if rms(frame) > floor:
                if not last:
                    first = max(0, count - 4 * FRAME)
                last = count
            if not last and count >= 7 * SAMPLE_RATE:
                break
            if last and count - last >= pause * SAMPLE_RATE:
                break
            if last > checked and count - last >= 0.56 * SAMPLE_RATE:
                checked = last
                start = max(first, last - 2 * SAMPLE_RATE)
                cut = ending(audio[start:last])
                if cut is not None:
                    last = start + cut
                    count = checked = last
                    break
        self.until = 0
        check()
        if last > checked:  # Esc, quiet or the time limit before a pause
            start = max(first, last - 2 * SAMPLE_RATE)
            cut = ending(audio[start:last])
            if cut is not None:
                count = last = start + cut
        kept = audio[first:min(count, last + 2 * FRAME)]
        if sum(rms(kept[i:i + FRAME]) > floor for i in range(0, len(kept), FRAME)) < 2:
            raise ActionError(SILENT)
        return kept


def play(data, check):
    """Play the same Ogg that would go, through the user's chosen output."""
    import sounddevice as sd

    samples = voice_audio.decode(data)
    with PLAYING, sd.OutputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32", device=output_device(sd)) as out:
        for i in range(0, len(samples), FRAME):
            check()
            out.write(samples[i:i + FRAME])
    time.sleep(0.25)  # keep the echo out of the next answer too


class MicrophoneNote:
    """Runs synchronously in main.respond, which holds off reminders and other requests."""

    def __init__(self, brain, mic, speaker, bus, ears, shutdown):
        self.brain, self.mic, self.speaker, self.bus, self.ears = brain, mic, speaker, bus, ears
        self.shutdown = shutdown
        self.pause = max(2, min(10, float((brain.cfg.raw.get("messages") or {}).get("voice_silence_seconds", 4))))

    def check(self):
        b = self.brain
        if getattr(getattr(b, "guest", None), "on", False):
            raise ActionError("I can't record or play that in guest mode. Nothing was sent.")
        if self.bus.muted["mic"]:
            raise ActionError("Your microphone is muted. Nothing was sent.")
        if not self.mic.there:
            raise ActionError("I can't find a microphone. Nothing was sent.")
        if self.bus.muted["voice"] or isinstance(getattr(self.speaker, "inner", self.speaker), SilentSpeaker):
            raise ActionError("My voice is muted, so I can't play it back. Nothing was sent.")
        if b.discord_call and b.discord_call.holds() or b.walkie and b.walkie.on or welcome_back.on_call():
            raise ActionError("There's a call. I've stopped and sent nothing.")
        if (self.shutdown.is_set() or getattr(getattr(b.stage, "lock", None), "up", False) or b.actions._locked() or
                b.screen_share and b.screen_share.on or b.recordings.take or b.lessons and b.lessons.on or
                b.between and b.between.on or b.hum_tracks and b.hum_tracks.playing):
            raise ActionError("I can't record or play that privately just now. Nothing was sent.")

    def review(self, data=None):
        """New take, or the same sound for a different person. Never unmute the mic for playback."""
        self.check()
        strip = self.brain.actions.last_moment.strip
        track = now_playing()
        paused = None
        with getattr(self.speaker, "_turn", nullcontext()):
            if self.mic.aside:
                raise ActionError("The microphone is already in use. Nothing was sent.")
            take = self.mic.aside = Take()
            try:
                if track and track.playing:
                    self.brain.actions.pc.media("pause")
                    paused = track
                    current = now_playing()
                    if current and current.playing:
                        raise ActionError("I couldn't pause the music. Nothing was sent.")
                if data is None:
                    if not strip:
                        raise ActionError("I need my on-screen recording sign first. Nothing was sent.")

                    def watching():
                        self.check()
                        if self.mic.aside is not take or not strip.recording_shown.is_set():
                            raise ActionError("Recording was interrupted. Nothing was sent.")

                    try:
                        if not strip.record(LIMIT):
                            raise ActionError("I couldn't show the recording sign. Nothing was sent.")
                        watching()
                        self.speaker.say("Go.")
                        if getattr(self.speaker, "last_interrupted", False):
                            raise ActionError("I've stopped. Nothing was sent.")
                        with PLAYING:
                            samples = take.collect(max(300, self.mic.noise_floor * 3), self.pause, strip.stop_recording.is_set,
                                                   watching, lambda audio: stop_at(self.ears, audio))
                    finally:
                        take.until = 0
                        strip.left()
                    data = voice_audio.encode(samples)
                self.check()
                play(data, self.check)
                self.check()
                return data
            finally:
                if self.mic.aside is take:
                    self.mic.aside = None
                if paused and not self.shutdown.is_set() and not welcome_back.on_call():
                    current = now_playing()
                    if current and not current.playing and (current.app, current.title, current.artist) == (paused.app, paused.title, paused.artist):
                        self.brain.actions.pc.media("play")
