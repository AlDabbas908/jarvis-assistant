"""Microphone input: wake word, recording until you stop talking, and local speech-to-text."""
from __future__ import annotations

import copy
import queue
import re
import threading
import time
import unicodedata
from collections import deque
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np

from .echo import captured_at
from .own_name import calls, calls_last
from .shush import Shush
from .sound_devices import HIS

SAMPLE_RATE = 16000
FRAME = 1280  # 80 ms, the chunk size openWakeWord expects
BEGAN_GAP = 3  # frames: a longer pause than this, and what came before it was something else
NOISE_CAP = 600.0  # a noise floor above this is someone talking (or Jarvis), not the room
LONGEST = 120.0  # seconds that someone who goes on talking to him is heard out
FEW = 62         # frames, 5 s, by which it is told whether it is still them


CALL_FRAMES = 20  # 1.6 s: all of "Hey Jarvis", which is only recognised once it has been said

# Listening for "Jarvis" by itself, in frames of 80 ms. Only how someone begins to speak is looked at, never the rest.
NAME_LEAD = 4      # kept from before they spoke
NAME_LOUD = 3      # less than this is a click or a cough
NAME_PAUSE = 4     # a pause this long, and what was said so far is looked at
NAME_WITHIN = 20   # or once they have talked for 1.6 s
NAME_QUIET = 8     # it was quiet for this long, so they are beginning, not carrying on
NAME_LAST = 100    # "What do you think, Jarvis?": all of it is looked at once they stop, if it took less than 8 s
NAME_AFTER = 8     # and was more than his name can have been alone

RECENT = 40  # frames of sound kept, 3.2 s: enough for someone who began to talk before he had finished

MIC_GONE = 3.0   # seconds without a frame (one comes every 80 ms, even in silence) before it is opened again
MIC_RETRY = 3.0  # and between tries while there isn't one
MIC_SELDOM = 20.0  # the same once there has been none for a while: many computers have none at all


class Microphone:
    live_show = None  # during a PowerPoint show only the local control loop gets sound

    def __init__(self, on_level=None, muted=None, on_change=None, clean=None, wait: bool = False):
        """on_level, if given, is called with the loudness (0 to 1) of every 80 ms chunk.
        muted: a function that is True while the user has muted the microphone. Silence is passed
        on then, so nothing said is kept, and whatever waits for a frame still gets one.
        on_change: called with False when the microphone is gone (unplugged, or lost while the PC slept) and
        can't be opened again, and with True once it is back.
        clean: takes Jarvis's own voice out of a frame, given when it began (echo.py).
        wait: with no microphone on this computer, go on without one and look for one now and then, as after
        unplugging it. Otherwise that is an error."""
        self._q: queue.Queue[np.ndarray] = queue.Queue()
        self.on_level = on_level
        self.clean = clean
        self.muted = muted or (lambda: False)
        self.lock = threading.Lock()  # held while a frame is handed out, so barge-in can hand over cleanly
        self._taps: list = []
        self._levels: deque[float] = deque(maxlen=75)   # loudness of the last 6 s, for the noise floor
        self._recent: deque[np.ndarray] = deque(maxlen=RECENT)  # so a quick start isn't cut off
        self.on_change = on_change or (lambda there: None)
        self._there, self._try_at, self._tries = True, 0.0, 0
        self.heard_anything = False  # a real microphone is never quite silent, but one macOS keeps from us is
        self._sound_at = time.monotonic()
        self.silences = 0  # how often it gave nothing for a second or more and then went on by itself (see mic_watch.py)
        self.room = None   # hears the room itself, whoever is not to be heard by him (room_ears.py). It looks at the user's own mute
        self.name_only = None  # hears all there is while his ears are shut because a friend talks, for "Hey Jarvis" and nothing else (walkie.py)
        self.aside = None  # while set, what is said goes to this function and nowhere else (hold_key.py, walkie.py)
        self.on = ""  # the one the user chose for him, while it is open. "": the computer's own (sound_devices.py)
        self._opening = threading.RLock()
        self._stream = None
        try:
            self._stream = self._open()
        except Exception as e:
            if not wait:
                raise
            print(f"(no microphone: {e})")
            self._there, self._try_at = False, time.monotonic() + MIC_RETRY

    @property
    def there(self) -> bool:
        return self._there

    def _open(self):
        import sounddevice as sd

        def begin(**which):
            stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="int16", blocksize=FRAME, callback=self._callback, **which)
            try:
                stream.start()
            except Exception:
                stream.close()
                raise
            return stream

        was, self.on = self.on, ""
        number = HIS.number(sd, "mic")
        stream = None
        if number is not None:
            try:
                stream, self.on = begin(device=number), HIS.using["mic"]
            except Exception as e:
                HIS.failed("mic", e)
        stream = stream or begin()
        if self.on != was:  # what is known of the one before says nothing about this one
            self.heard_anything, self._sound_at = False, time.monotonic()
            self._levels.clear()
        return stream

    def look_again(self, read: bool = True):
        """Open it anew, on the one that is chosen by now (sound_devices.py). read: read the list of sound devices again first, also
        for the speaker's sake (voice_out.py). That ends every stream there is, so hold voice_out.PLAYING."""
        import sounddevice as sd

        with self._opening:
            try:
                self.close()
            except Exception:
                pass
            if read:
                HIS.read_again(sd)
            try:
                self._stream = self._open()
            except Exception as e:
                print(f"(no microphone: {e})")  # frames() tries again in a moment

    def _reopen(self) -> bool:
        """Open the microphone again, whichever is Windows' default by now."""
        with self._opening:
            return self._open_again()

    def _open_again(self) -> bool:
        import sounddevice as sd

        from .voice_out import PLAYING

        try:
            self.close()
        except Exception:
            pass  # it's gone, which is why we are here
        try:
            self._stream = self._open()
            return True
        except Exception as e:
            if self._there:  # said once, not at every try
                print(f"(no microphone: {e})")
        # The list of devices is only read at the start. Reading it again ends all sound, so never while he talks.
        if HIS.may_read and PLAYING.acquire(blocking=False):
            try:
                HIS.read_again(sd)
                self._stream = self._open()
                return True
            except Exception:
                pass
            finally:
                PLAYING.release()
        return False

    def _callback(self, data, _frames=None, info=None, _status=None):
        frame = data[:, 0].copy()
        if frame.any():
            now = time.monotonic()
            self.silences += self.heard_anything and now - self._sound_at > 1
            self.heard_anything, self._sound_at = True, now
        # During a private take and its playback even the room, name detector, echo
        # canceller and recent-speech buffer must never get a copy.
        private = getattr(self, "aside", None)
        if getattr(private, "exclusive", False):
            if not self.muted():
                private(frame)
            self._q.put(np.zeros_like(frame))
            return
        if self.live_show and self.live_show.is_set():
            # Don't copy a talk into the lead-in buffer or any other listener, even briefly.
            if self.muted():
                frame[:] = 0
            self._q.put(frame)
            return
        if self.clean:
            try:
                frame = self.clean(frame, captured_at(info, len(frame) / SAMPLE_RATE))
            except Exception as e:  # better to hear him too than nothing
                self.clean = None
                print(f"[voice] stopped taking his own voice out of the microphone ({e.__class__.__name__}: {e}).")
        room = self.room
        if room:
            try:
                room(frame.copy())
            except Exception:
                pass
        name_only = self.name_only
        if name_only:
            name_only(frame.copy())
        if self.muted():
            frame[:] = 0
        else:
            self._levels.append(rms(frame))
        aside = self.aside
        if aside:
            aside(frame)
            frame = np.zeros_like(frame)
        with self.lock:
            self._recent.append(frame)
            for tap in self._taps:
                try:
                    tap(frame)
                except Exception:
                    pass
            self._q.put(frame)
        if self.on_level:
            try:
                self.on_level(min(1.0, rms(frame) / 6000.0))
            except Exception:
                pass

    def silent_for(self) -> float:
        """Seconds it has been there and given nothing at all, not even the hiss of a quiet room: switched off at the
        microphone itself, or kept from us by the system. 0 while it is unplugged, which is noticed anyway."""
        return time.monotonic() - self._sound_at if self._there else 0.0

    def add_tap(self, fn):
        """Also send every frame to fn (called on the audio thread, so keep it quick)."""
        self._taps.append(fn)

    def frames(self):
        while True:
            try:
                frame = self._q.get(timeout=MIC_GONE if self._there else FRAME / SAMPLE_RATE)
            except queue.Empty:
                pass
            else:
                if not self._there:  # look_again() found it
                    self._there = True
                    self.on_change(True)
                yield frame
                continue
            if time.monotonic() >= self._try_at:
                there = self._reopen()
                self._tries = 0 if there else self._tries + 1
                self._try_at = time.monotonic() + (0 if there else MIC_RETRY if self._tries < 20 else MIC_SELDOM)
                if there != self._there:
                    self._there, self._sound_at = there, time.monotonic()
                    self.on_change(there)
            yield np.zeros(FRAME, dtype=np.int16)  # silence, so nothing that waits on a frame gets stuck

    def flush(self):
        try:
            while not self._q.empty():
                self._q.get_nowait()
        except queue.Empty:  # the listening thread took the last frame
            pass

    def forget_recent(self):
        """Discard the short lead-in as well as frames nobody has taken yet."""
        with self.lock:
            self._recent.clear()
            with self._q.mutex:
                self._q.queue.clear()

    def waiting(self) -> bool:
        """Whether there is audio nobody has taken yet."""
        return not self._q.empty()

    def said_meanwhile(self) -> bool:
        """Whether someone has spoken in the audio nobody has taken yet."""
        with self.lock:
            frames = list(self._q.queue)
        return sum(rms(f) > max(300.0, min(NOISE_CAP, self.noise_floor) * 3) for f in frames) >= 3

    @property
    def noise_floor(self) -> float:
        """Background loudness: the quieter end of the last few seconds, measured all the time.

        Measuring it at the start of each recording (as before) went wrong whenever you
        started talking at once: your voice became the "noise" and Jarvis went deaf.
        """
        levels = list(self._levels)
        if len(levels) < 10:
            return 100.0
        return min(NOISE_CAP, float(np.percentile(levels, 20)))

    def forget_recent(self):
        """Don't prepend a visitor's last words to the owner's first recording."""
        with self.lock:
            self._recent.clear()
            self.flush()

    def recent(self) -> list[np.ndarray]:
        """The last ~0.3 s of audio, including what flush() threw away."""
        return [] if self.live_show and self.live_show.is_set() else list(self._recent)[-4:]

    def since(self, frame: np.ndarray, lead: int = 3) -> list[np.ndarray]:
        """Everything from `frame` on, and a little before it, if that is still kept. What is recorded next carries on from there."""
        with self.lock:
            kept = list(self._recent)
            at = next((i for i, f in enumerate(kept) if f is frame), None)
            if at is None:
                return []
            self.flush()
            return kept[max(0, at - lead):]

    def close(self):
        if self._stream:
            self._stream.stop()
            self._stream.close()


def rms(frame: np.ndarray) -> float:
    return float(np.sqrt(np.mean(frame.astype(np.float32) ** 2)))


def _still_talking(levels: list[float], threshold: float) -> bool:
    """Whether it is still the one who began: about as loud as they were, which a television across the room isn't, and with the gaps
    between words that a fan or a vacuum cleaner hasn't."""
    first, last = levels[3:FEW], levels[-FEW:]
    was, now = ([x for x in part if x > threshold] for part in (first, last))
    gaps = sum(x <= threshold for x in levels[-2 * FEW:])
    return bool(was and now) and gaps >= 2 and np.percentile(now, 75) > 0.5 * np.percentile(was, 75)


def record_utterance(mic: Microphone, silence_seconds: float = 1.2, max_seconds: float = 20,
                     start_timeout: float = 6, prefix: list[np.ndarray] | None = None,
                     hold=None, keep: bool = False, stop=None, ends=None, slack: float = 0.0, discard=None, cut_off=None, longest: float = 0,
                     prepare=None) -> np.ndarray | None:
    """Record from now until the speaker pauses. Returns float32 audio, or None if nobody spoke.

    prefix: audio already heard (the start of a barge-in). Recording then carries straight
    on from it, since the user is already talking.

    The room's noise level comes from the microphone's running measurement, so speaking
    straight away works, and the last 0.3 s before recording is kept as lead-in.

    hold: a function that is True while Jarvis is talking (answering something typed, or a
    reminder). Nothing is recorded meanwhile, or he would hear himself and answer that.

    keep: carry on from where the last recording ended, for voice typing: what was said while that was
    being typed is still waiting in the queue. Someone who hardly pauses is then cut at a short gap
    once half of max_seconds is used, not in the middle of a word at the end.

    stop: a function that is True once nobody needs to be listened to any more. It ends the wait, never someone's sentence.
    discard: the listener has changed, e.g. a call started during a walkthrough. Drop even a partly recorded sentence.

    ends: a TurnEnd, which hears whether they have finished or are only thinking, and so how long to wait (turn_end.py).
    slack: seconds added to the pause, when people think longer.

    cut_off: a function that is True once the user has clicked him to stop listening.
    That and muting the microphone end it at once, and what was said so far is thrown away.

    longest: someone who is still talking after max_seconds isn't cut off in the middle, but heard out, for this many seconds at most.
    prepare: convert the int16 sound to float32 with the gain used for a talk, if needed.
    """
    if ends:
        ends.begin()
    muted = getattr(mic, "muted", lambda: False)
    frames_per_sec = SAMPLE_RATE / FRAME
    threshold = max(300.0, min(NOISE_CAP, mic.noise_floor) * 3)
    if prefix:
        audio, started = list(prefix), True
    elif keep:
        waiting = getattr(mic, "waiting", lambda: True)()
        audio, started = [] if waiting else mic.recent()[-3:], False
    else:
        mic.flush()
        recent = mic.recent() if hasattr(mic, "recent") else []
        audio, started = recent[-3:], False  # lead-in; the next loud frame starts the recording
    quiet, waited = 0, 0
    levels = [rms(f) for f in audio]
    for frame in mic.frames():
        if muted() or discard and discard() or cut_off and cut_off():
            return None
        if stop and not started and stop():
            return None
        if hold and not started and hold():
            audio, waited = [], 0
            continue
        level = rms(frame)
        loud = level > threshold
        if not started:
            waited += 1
            if loud:
                started = True
            elif waited > start_timeout * frames_per_sec:
                return None
            else:
                audio = (audio + [frame])[-3:]  # keep a little lead-in
                continue
        audio.append(frame)
        levels.append(level)
        if loud and quiet and ends:
            ends.went_on()
        quiet = 0 if loud else quiet + 1
        if ends:
            pause = ends.wait(quiet, audio, len(audio) - quiet, silence_seconds, slack)
        else:
            pause = slack + (min(silence_seconds, 0.4) if keep and len(audio) > max_seconds * frames_per_sec / 2 else silence_seconds)
        if quiet > pause * frames_per_sec or len(audio) > max_seconds * frames_per_sec and not (len(audio) < longest * frames_per_sec and _still_talking(levels, threshold)):
            break
    sound = np.concatenate(audio)
    return prepare(sound) if prepare else sound.astype(np.float32) / 32768.0


def carried_on(mic: Microphone, seconds: float = 0.8) -> list[np.ndarray] | None:
    """After "Hey Jarvis": did the user go straight on ("...what's the time")? Returns what was
    said so far, to carry on recording from, or None if they are waiting to be answered.

    The window covers the end of the name and a short breath ("Hey Jarvis... what's the time").
    It ends as soon as they are clearly talking."""
    threshold = max(300.0, min(NOISE_CAP, mic.noise_floor) * 3)
    heard, loud = [], 0
    for frame in mic.frames():
        heard.append(frame)
        # The first frames can still be the end of "Jarvis", so only later ones count.
        loud += len(heard) > 2 and rms(frame) > threshold
        if loud >= 2:
            return heard
        if len(heard) >= seconds * SAMPLE_RATE / FRAME:
            break
    return None


class WakeWord:
    """Wakes to "Hey Jarvis" through a small model that knows those two words together (or "hey" and the name he was given). His name in any other way ("Jarvis",
    "yo Jarvis", "Jarvis, what's the time?") it mostly misses, so with `hear` set, how someone begins to speak is also
    turned into text on this computer, and he wakes if that calls him. With `last` set, so is the whole of something short,
    for "what do you think, Jarvis?" That audio and text are kept nowhere."""

    hear = None      # speech recognition: audio to text. None = "Hey Jarvis" alone
    last = False     # whether his name may also come at the end
    also = None      # as own_name.calls(), for someone else who may be called (cast.py)
    named = False    # after wait(): it was by his name as speech recognition heard it,
    asked = False    # they went on after it, so there is a request to record,
    greeted = False  # and it began with a greeting to answer ("good morning, Jarvis")
    call_frames = CALL_FRAMES  # how much of the sound before it had heard his name holds all of it
    second = None    # another model beside his, for who is there in his place
    ended = False    # his name came at the end, so all of the request is in `lead`

    def __init__(self, threshold: float = 0.5, name: str = "Jarvis", folder=None):
        """name: what he is called (known_as.py). Any other than Jarvis is listened for by name_spotter.py, whose model goes in `folder`."""
        self.threshold = threshold
        self.lead: deque | None = None  # the audio that had the name in it, after wait()
        if name != "Jarvis":
            from .name_spotter import Spotter

            self.model = Spotter([f"hey {name}"], folder)
            self.call_frames = CALL_FRAMES + 7  # it looks at a third of a second at a time, and a little past it
            return
        import openwakeword
        from openwakeword.model import Model

        openwakeword.utils.download_models(["hey_jarvis"])
        self.model = Model(wakeword_models=["hey_jarvis"], inference_framework="onnx")
        self.model.preprocessor.raw_data_buffer = deque(maxlen=SAMPLE_RATE)  # it keeps ten seconds and copies them for each frame, to look at the last 0.1

    def listen_too(self, phrases: list[str], folder):
        """Wake to these as well: "hey Friday", for someone who has her there from the start (cast.py)."""
        from .name_spotter import Spotter

        self.second = Spotter(phrases, folder)
        self.call_frames = CALL_FRAMES + 7

    def twin(self) -> WakeWord:
        """Another one to listen with at the same time. It shares the models, and hears for itself."""
        other = copy.copy(self)
        other.lead = None
        other.second = self.second and self.second.twin()
        if hasattr(self.model, "twin"):
            other.model = self.model.twin()
            return other
        other.model = copy.copy(self.model)
        sound = other.model.preprocessor = copy.copy(self.model.preprocessor)
        sound.raw_data_buffer = deque(maxlen=sound.raw_data_buffer.maxlen)  # the one thing of its own that reset() empties rather than replaces
        other.model.reset()
        return other

    def wait(self, mic: Microphone, stop: threading.Event | None = None) -> bool:
        """Block until he is called (True) or `stop` is set (False)."""
        mic.flush()
        self.forget()
        self.named = self.asked = self.greeted = self.ended = False
        self.lead = deque(maxlen=self.call_frames)
        before: deque = deque(maxlen=NAME_LEAD)
        said: list[np.ndarray] | None = None  # what someone is beginning to say
        whole: list[np.ndarray] | None = None  # all of it, for as long as his name could still come at the end
        loud, quiet, enough = 0, NAME_QUIET, NAME_QUIET
        for frame in mic.frames():
            self.lead.append(frame)
            if stop is not None and stop.is_set():
                return False
            if self.heard(frame):
                return True
            if self.hear is None:
                continue
            talking = rms(frame) > max(300.0, min(NOISE_CAP, mic.noise_floor) * 3)
            if said is None and talking and quiet >= enough:
                said, loud = list(before), 0
                if self.last and quiet >= NAME_QUIET:
                    whole = list(before)
            before.append(frame)
            quiet = 0 if talking else quiet + 1
            if whole is not None:
                whole.append(frame)
                if len(whole) > NAME_LAST:
                    whole = None
                elif quiet >= NAME_QUIET:
                    all_of_it, whole = whole, None
                    if len(all_of_it) > NAME_LEAD + NAME_AFTER + NAME_QUIET and self._ends_with_him(all_of_it):
                        self.lead = deque(all_of_it)
                        self.named = self.asked = self.ended = True
                        return True
            if said is None:
                continue
            said.append(frame)
            loud += talking
            if quiet < NAME_PAUSE and len(said) < NAME_LEAD + NAME_WITHIN:
                continue
            how = self._called(said) if loud >= NAME_LOUD else ""
            if how in ("name", "asked", "greeted"):
                self.lead = deque(said)
                self.named, self.asked, self.greeted = True, how != "name", how == "greeted"
                return True
            enough = NAME_PAUSE if how == "hello" else NAME_QUIET  # "Yo... Jarvis"
            said = None
        return False

    def _called(self, said: list[np.ndarray]) -> str:
        try:
            text = self.hear(np.concatenate(said).astype(np.float32) / 32768.0) or ""
            return calls(text) or (self.also(text) if self.also else "")
        except Exception as e:  # "Hey Jarvis" doesn't need it
            print(f"[voice] couldn't listen for the name ({e.__class__.__name__}: {e}).")
            return ""

    def _ends_with_him(self, said: list[np.ndarray]) -> bool:
        try:
            return calls_last(self.hear(np.concatenate(said).astype(np.float32) / 32768.0) or "")
        except Exception as e:
            print(f"[voice] couldn't listen for the name ({e.__class__.__name__}: {e}).")
            return False

    def heard(self, frame: np.ndarray) -> bool:
        second = self.second is not None and max(self.second.predict(frame).values()) > 0  # both hear every frame
        return max(self.model.predict(frame).values()) >= self.threshold or second

    def forget(self):
        """Drop what was heard so far. The model scores the last second or two, so once it has heard its
        name it goes on hearing it in whatever frames come next, however much later those are."""
        self.model.reset()
        if self.second:
            self.second.reset()


class BargeIn:
    """Lets the user talk over Jarvis: stops the speaker the moment they start.

    It listens to the microphone only while Jarvis is speaking. The hard part is
    telling the user's voice from Jarvis's own voice coming back through the mic
    (echo). The speaker reports how loud it is playing, and this learns how much
    of that reaches the mic in this room at its loudest (the echo gain). Speech
    counts as the user only when the mic is clearly louder than that.

    mode "voice": any speech over Jarvis interrupts (best with headphones or a
    headset; works with speakers at a sensible volume).
    "Hey Jarvis" always interrupts, however loud the speakers are.
    mode "wakeword": only "Hey Jarvis" interrupts (best with loud speakers).
    A "shhh" always does too (shush.py), and nothing is listened for after it: `shushed` is then set.
    """

    def __init__(self, mic: Microphone, speaker, mode: str = "voice", sensitivity: float = 3.0,
                 wake: WakeWord | None = None, on_interrupt=None, loud=None, cancelled=False):
        """loud: a function giving (the output in use, whether music is playing on a speaker). With music on,
        only "Hey Jarvis" interrupts, or the singing would. Likewise while `speaker.scene` is set, as the HUD is making a noise of its own.
        cancelled: his voice is taken out of the microphone already (echo.py). Little of it is left then, but how
        much varies, so it is never taken to be nothing."""
        self._first_gain, self._least_gain = (0.3, 0.1) if cancelled else (1.0, 0.0)
        self.loud, self._output, self._only_name = loud, None, False
        self.mic, self.speaker, self.mode = mic, speaker, mode
        self.sensitivity = max(1.2, float(sensitivity))
        self.wake = wake
        self.on_interrupt = on_interrupt
        self.triggered = threading.Event()
        self.echo_gain = self._first_gain  # loudest mic RMS per unit of output RMS; learnt while Jarvis talks
        self._ratios = deque(maxlen=15)   # that ratio over the last 1.2 s
        self._since_loud = 99             # frames since one was louder than the echo should be
        self._levels = deque(maxlen=6)    # (mic, output, needed) of the last frames
        self.cut_in_levels: dict = {}     # what set off the last interruption, for the debug log
        self.called = False               # it was "Hey Jarvis"
        self.shushed = False              # it was a "shhh"
        self._shush = Shush()
        self._lead = deque(maxlen=getattr(wake, "call_frames", CALL_FRAMES))  # the audio before that
        self._heard: list[np.ndarray] = []
        self.before: list[np.ndarray] = []  # what came before that: mostly his own voice, but maybe a quiet "don't"
        self._votes = deque(maxlen=6)
        self._over: deque[tuple[np.ndarray, bool]] = deque(maxlen=RECENT)  # the frames while he last talked, and whether each was louder than he can be
        self._new_stretch = True
        self._spoken_frames = 0       # frames since Jarvis started this stretch of speech
        self._frames: queue.Queue = queue.Queue(maxsize=50)
        mic.add_tap(self._tap)
        threading.Thread(target=self._run, daemon=True).start()

    def _tap(self, frame: np.ndarray):
        # Runs on the audio thread with mic.lock held: only buffer here.
        if self.triggered.is_set():
            if len(self._heard) < 300:  # 24 s cap
                self._heard.append(frame)
        elif self.speaker.speaking.is_set():
            try:
                self._frames.put_nowait(frame)
            except queue.Full:
                pass
        else:
            self._new_stretch = True

    def _run(self):
        """For as long as he runs: one thing that goes wrong mustn't leave him talking on over everybody."""
        said = ""
        while True:
            try:
                self._listen()
            except Exception as e:
                if str(e) != said:
                    said = str(e)
                    print(f"[voice] a moment of listening while he talked was lost ({e.__class__.__name__}: {e}).")
                time.sleep(0.2)

    def _listen(self):
        while True:
            frame = self._frames.get()
            if self.triggered.is_set():
                continue
            if not self.speaker.speaking.is_set():
                self._votes.clear()
                self._lead.clear()
                self._spoken_frames = 0
                continue
            if self._new_stretch:  # he was silent before this
                self._new_stretch = False
                self._votes.clear()
                self._lead.clear()
                self._over.clear()
                self._spoken_frames = 0
                self._shush.reset()
            self._spoken_frames += 1
            if self._spoken_frames == 1 and self.loud:
                self._look_around()
            self._lead.append(frame)
            called = self.wake is not None and self.wake.heard(frame)
            if self.mode == "wakeword" or self._only_name or getattr(self.speaker, "scene", False):
                hit = called
            else:
                hit = self._is_user(frame, settling=self._spoken_frames <= 5)  # first 0.4 s: echo path settles
            self._votes.append(hit)
            shushed = not getattr(self.speaker, "scene", False) and self._shush.heard(frame, self.floor)
            if called or shushed or sum(self._votes) >= 3:
                self.called, self.shushed = called, shushed and not called
                self._fire()
                if self.wake is not None:
                    self.wake.forget()  # or he would cut himself off again as soon as he next speaks

    @property
    def floor(self) -> float:
        """How loud something has to be, to be someone in the room."""
        return max(300.0, min(NOISE_CAP, self.mic.noise_floor) * 3)

    def _look_around(self):
        """Jarvis has just started talking: where, and over what?"""
        output, self._only_name = self.loud()
        if output != self._output:
            if self._output is not None:  # how much of him comes back was learnt on the other one
                self.echo_gain = self._first_gain
                self._ratios.clear()
            self._output = output

    def _is_user(self, frame: np.ndarray, settling: bool) -> bool:
        mic_level = rms(frame) / 32768.0
        out = self.speaker.out_level()
        noise = self.mic.noise_floor / 32768.0
        # The gain is of the echo's peaks, so half the sensitivity is margin enough: 3 means twice as loud.
        needed = max(noise * 3, 300 / 32768.0) + out * self.echo_gain * (1 + self.sensitivity) / 2
        loud = mic_level > needed
        self._levels.append((mic_level, out, needed))
        # Someone may be talking: the quieter bits between their loud ones aren't echo to learn from.
        self._since_loud = 0 if loud else self._since_loud + 1
        self._over.append((frame, loud))
        if out > 0.01 and not settling and self._since_loud > 8:
            # Mostly Jarvis's own voice. Follow the loudest echo of the last second, not the average:
            # speech has gaps, and learning from those made his next loud word look like the user.
            self._ratios.append(mic_level / out)
            peak = max(self._ratios)
            if peak > self.echo_gain:  # slowly, so a voice starting quietly isn't learnt as echo
                self.echo_gain = min(peak, self.echo_gain * 1.03)
            elif len(self._ratios) == self._ratios.maxlen:
                self.echo_gain += (max(peak, self._least_gain) - self.echo_gain) * 0.1
        return loud and not settling

    def began(self) -> np.ndarray | None:
        """The frame in which someone began to talk just before he had finished, too late or too quietly to cut in on him. None if nobody did.
        Without this their first word was lost: "update yourself" came out as "yourself"."""
        over = list(self._over)
        self._over.clear()  # it is told once
        first, loud, gap = None, 0, 0
        for frame, hit in reversed(over):
            if hit:
                first, loud, gap = frame, loud + 1, 0
            else:
                gap += 1
                if gap > BEGAN_GAP:
                    break
        return first if loud >= 2 else None

    def false_alarm(self):
        """The last interruption was Jarvis hearing himself: this room echoes more than it had learnt."""
        if self.called:
            return  # it went by the name, so how loud it was says nothing about the echo
        gain = self.cut_in_levels.get("echo", 0.0)
        if gain > self.echo_gain:
            self.echo_gain = min(gain, 4.0)
            self._ratios.append(self.echo_gain)

    def _fire(self):
        with self.mic.lock:
            # Cut in on by voice, half a second has the start of it. More would be mostly his own voice.
            self._heard = list(self._lead)[0 if self.called else -6:]
            self.before = [] if self.called else list(self._lead)[:-6]
            self.triggered.set()
        if self._levels:
            mic, out, needed = max(self._levels)
            self.cut_in_levels = {"mic": round(mic, 4), "out": round(out, 4), "needed": round(needed, 4),
                                  "gain": round(self.echo_gain, 3), "echo": round(mic / out, 3) if out > 0.01 else 0.0,
                                  **({"by_name": True} if self.called else {})}
            self._levels.clear()
        self.speaker.interrupt()
        print("(interrupted)")
        if self.on_interrupt:
            try:
                self.on_interrupt()
            except Exception:
                pass

    def take(self) -> list[np.ndarray]:
        """The audio heard since the user cut in. Frames from now on go to the mic queue again."""
        with self.mic.lock:
            heard, self._heard = self._heard, []
            self.mic.flush()
            self.triggered.clear()
        self._votes.clear()
        self._lead.clear()
        return heard


_ONE_ALEF = str.maketrans("أإآىة", "ااايه")  # letters that are written either way in Arabic


def is_echo(text: str, said, alike: float = 0.8) -> bool:
    """True if text is a piece of the sentences Jarvis was just saying: he heard himself.
    Allows for small mishearings ("Righto" for "Right away"), and for bigger ones with a lower `alike`."""
    def words_of(t: str) -> list[str]:
        t = unicodedata.normalize("NFD", t.lower().translate(_ONE_ALEF)).replace("ß", "ss")
        t = re.sub("[\u0300-\u036f\u064b-\u065f\u0640]", "", t)  # accents, and the vowels of Arabic
        return re.sub("[^a-z0-9' \u0621-\u064a]+", " ", t).split()
    heard = words_of(text)
    joined = "".join(heard)
    if len(joined) < 5:
        return False  # "yes", "no", "stop": too short to tell, so always the user
    for sentence in said:
        words = words_of(sentence)
        for i in range(len(words)):
            rest = "".join(words[i:])
            if SequenceMatcher(None, joined, rest[:len(joined)], autojunk=False).ratio() >= alike:
                return True
    return False


# What Whisper writes for breathing, a fan or music (it learnt from video subtitles).
_NOISE = {"you", "thanks for watching", "thank you for watching", "please subscribe", "subtitles by the amara org community",
          "music", "applause", "silence", "blank audio"}


def not_noise(text: str) -> str:
    """The transcript, or "" if it is one of the things Whisper makes up when nobody spoke."""
    said = re.sub(r"[^a-z]+", " ", text.lower()).strip()
    return "" if not said and not re.search(r"\w", text) or said in _NOISE else text


def _unsure(segment) -> bool:
    """Whisper itself thinks this probably wasn't speech."""
    return getattr(segment, "no_speech_prob", 0) > 0.6 and getattr(segment, "avg_logprob", 0) < -0.7


TELLS_LANGUAGES = "base"  # 17 ms on the graphics card

# "Abba, Abba, Abba, Abba, Abba", "Al-Saleh, Al-Saleh, Al-Saleh"
_CIRCLES = re.compile(r"\b(?P<a>\w+)(?:\W+(?P=a)\b){4,}|\b(?P<b>\w+\W\w+)(?:\W+(?P=b)\b){2,}", re.I)


class Transcriber:
    """faster-whisper speech-to-text.

    With device "auto", faster-whisper picks CUDA whenever an NVIDIA GPU is present,
    even if the CUDA libraries (cuBLAS, cuDNN) are not installed. That only fails on
    the first transcription, so we catch it there and switch to the CPU for good.
    """

    def __init__(self, model_name: str = "small.en", device: str = "cpu", hotwords=None, arabic=None):
        """hotwords: a function returning names to listen out for (from your notes), or None.
        arabic: what hears Arabic and other languages (arabic_ears.ArabicEars), or None. English always goes first, and it is only asked about
        what that was unsure of."""
        self.arabic = arabic
        self._which = None  # tells one language from another (a small Whisper model)
        self._sure = threading.local()  # how sure Whisper was, and whether anyone spoke. The phone has a thread of its own
        self.model_name = model_name
        self.device = device
        self.hotwords = hotwords
        self._home: str | None = None  # the device to go back to after a game
        self.away = False  # a game has the graphics card
        self.model = self._load(device)
        self._moving = threading.Lock()
        self._load_which()

    def _load_which(self):
        """The model that says which language it was. Without it (it is downloaded meanwhile) the Arabic one is asked straight away."""
        if self.arabic is None:
            return
        from faster_whisper import WhisperModel
        from faster_whisper.utils import download_model

        try:
            here = download_model(TELLS_LANGUAGES, local_files_only=True)
        except Exception:
            return
        on = "cuda" if self._on_gpu() else "cpu"
        try:
            self._which = WhisperModel(here, device=on, compute_type="float16" if on == "cuda" else "int8")
        except Exception as e:
            print(f"[arabic] can't check which language is spoken ({e.__class__.__name__}: {e}).")

    def off_gpu(self, off: bool):
        """Move to the processor and free the graphics card (a game wants it), or move back.
        Speech is still understood during the move, by whichever model is in place."""
        self.away = off
        with self._moving:
            if off and self._on_gpu():
                self._home = self.device
                model, self.device = self._load("cpu"), "cpu"  # the old one is freed once nothing is using it
                self.model = model
                self._which = None  # that space too
            elif not off and self._home:
                self.device, self._home = self._home, None
                self.model = self._load(self.device)
                self._load_which()

    def _on_gpu(self) -> bool:
        return self.device != "cpu" and getattr(getattr(self.model, "model", None), "device", "cuda") != "cpu"

    def _here(self) -> str:
        """Where the model is on this computer, so that he starts without asking the internet for a newer one, or else its name."""
        try:
            from faster_whisper.utils import download_model

            here = download_model(self.model_name, local_files_only=True)
            return here if (Path(here) / "model.bin").exists() else self.model_name
        except Exception:  # a folder already, or not downloaded yet
            return self.model_name

    def _load(self, device: str):
        from faster_whisper import WhisperModel

        from .gpu import enable_pip_cuda

        enable_pip_cuda()  # CUDA DLLs from `pip install nvidia-cublas-cu12 nvidia-cudnn-cu12`
        model = self._here()

        if device == "cpu":
            return WhisperModel(model, device="cpu", compute_type="int8")
        try:
            return WhisperModel(model, device=device,
                                compute_type="int8" if device == "auto" else "float16")
        except Exception as e:
            print(f"GPU speech recognition unavailable ({e}). Using the CPU.")
            self.device = "cpu"
            return WhisperModel(model, device="cpu", compute_type="int8")

    def _transcribe(self, audio: np.ndarray, before: str = "") -> str:
        hot = self.hotwords() if self.hotwords else None
        text = self._hear(audio, hot, before)
        if getattr(self, "arabic", None) is not None:
            arabic = self._in_arabic(audio, text)
            if arabic:
                return arabic
        if hot and text and set(re.findall(r"\w+", text.lower())) <= set(re.findall(r"\w+", hot.lower())):
            # Nothing but names: a noise often comes out as one of the hints, so listen without them.
            text = self._hear(audio, None, before)
        elif hot and _CIRCLES.search(text):
            text = self._hear(audio, None, before)
        return _CIRCLES.sub(lambda m: m["a"] or m["b"], text)

    def _in_arabic(self, audio: np.ndarray, text: str) -> str:
        """What was said, if it was Arabic or another of the languages and not the English that `text` makes of it, else ""."""
        sure, spoken = getattr(self._sure, "last", (0.0, False))
        told = []  # by the sound, if that was asked

        def chances():
            told.append(self._chances(audio))
            return told[0]
        try:
            if spoken and self.arabic.wanted(text, sure, chances):
                return self.arabic(audio, *told)
        except Exception as e:
            print(f"[arabic] couldn't listen for another language ({e.__class__.__name__}: {e}).")
        return ""

    def _chances(self, audio: np.ndarray) -> dict[str, float] | None:
        """How likely it is to be each language ("ar")."""
        which = self._which
        return None if which is None else dict(which.detect_language(audio)[2])

    def plain(self, audio: np.ndarray) -> str:
        """What it sounds like without the names to listen out for."""
        return self._or_on_the_cpu(lambda: self._hear(audio, None))

    def careful(self, audio: np.ndarray) -> str:
        """On an open mic, don't turn a doubtful segment or a fragment of a longer sentence into a command."""
        def hear():
            segments, _ = self.model.transcribe(audio, beam_size=1, vad_filter=True, temperature=0.0, max_new_tokens=200)
            parts = list(segments)
            if not parts or any(not (s.avg_logprob >= -0.5 and s.no_speech_prob <= 0.35) for s in parts):
                return ""
            return not_noise(" ".join(s.text.strip() for s in parts).strip())
        return self._or_on_the_cpu(hear)

    def _hear(self, audio: np.ndarray, hot: str | None, before: str = "") -> str:
        # One try only: with unclear audio Whisper otherwise starts over up to five times, more loosely each
        # time, which took seconds and made up more than the first try. The token limit stops it going in circles.
        segments, info = self.model.transcribe(audio, beam_size=1, vad_filter=True, hotwords=hot, initial_prompt=before or None,
                                            temperature=0.0, max_new_tokens=200)
        if getattr(self, "arabic", None) is not None:
            segments = list(segments)
            self._sure.last = (min((s.avg_logprob for s in segments), default=-9.0), bool(segments) or info.duration_after_vad > 0)
        return not_noise(" ".join(s.text.strip() for s in segments if not _unsure(s)).strip())

    def timed(self, audio: np.ndarray) -> list[tuple[float, float, str]]:
        """What was said and when: (start, end, text), in seconds, for each piece of it. For someone else's words, so without the names to listen for."""
        return self._or_on_the_cpu(lambda: self._timed(audio))

    def recording(self, audio: np.ndarray) -> list[tuple[float, float, str]]:
        """Use only the loaded ears. No model reload on errors and no names from the user's notes."""
        return self._timed(audio, mark_unclear=True)

    def caption_words(self, audio: np.ndarray) -> list[tuple[float, float, str]]:
        """Ask the same local model for word boundaries where it has them."""
        return self._timed(audio, mark_unclear=True, word_times=True)

    def _timed(self, audio: np.ndarray, mark_unclear=False, word_times=False) -> list[tuple[float, float, str]]:
        segments, info = self.model.transcribe(audio, beam_size=1, vad_filter=True, temperature=0.0, max_new_tokens=200,
                                               **({"word_timestamps": True} if word_times else {}))
        segments = list(segments)
        said = [(float(s.start), float(s.end), _CIRCLES.sub(lambda m: m["a"] or m["b"], not_noise(s.text.strip()))) for s in segments if not _unsure(s)]
        said = [s for s in said if s[2]]
        if getattr(self, "arabic", None) is not None:
            self._sure.last = (min((s.avg_logprob for s in segments), default=-9.0), bool(segments) or info.duration_after_vad > 0)
            arabic = self._in_arabic(audio, " ".join(s[2] for s in said))
            if arabic:
                if word_times:
                    # These ears only time a whole utterance. Leave leading and trailing silence off the page.
                    level = np.abs(audio)
                    speech = np.flatnonzero(level > max(0.005, level.max() * .04))
                    if len(speech):
                        return [(float(speech[0]) / SAMPLE_RATE, float(speech[-1] + 1) / SAMPLE_RATE, arabic)]
                return [(0.0, len(audio) / SAMPLE_RATE, arabic)]
        if mark_unclear:
            from .subtitle_ears import made_up

            rows = []
            for s in segments:
                text = "" if _unsure(s) or s.avg_logprob < -0.85 or made_up(s) or _CIRCLES.search(s.text) else not_noise(s.text.strip())
                if text and word_times and getattr(s, "words", None):
                    rows.extend((float(w.start), float(w.end), w.word.strip()) for w in s.words if w.word.strip())
                else:
                    rows.append((float(s.start), float(s.end), text))
            return rows
        return said

    def __call__(self, audio: np.ndarray, before: str = "") -> str:
        """before: the text this carries on from, when it is being written down (voice typing)."""
        return self._or_on_the_cpu(lambda: self._transcribe(audio, before))

    def _or_on_the_cpu(self, hear):
        try:
            return hear()
        except RuntimeError as e:
            if self.device == "cpu":
                raise
            print(f"GPU speech recognition failed ({e}). Switching to the CPU.")
            self.device = "cpu"
            self.model = self._load("cpu")
            return hear()
