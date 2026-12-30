"""Local text-to-speech, streamed sentence by sentence and interruptible.

Engines, best first:
- kokoro: Kokoro-82M (Apache 2.0). The most natural open voice, with British male
  voices such as bm_george. Very fast on an NVIDIA GPU, fine on a modern CPU.
- piper: very fast on any CPU, a little more robotic.
- system: the Windows built-in voice, as a last resort.

Every speaker streams: it makes the next sentence's audio while the current one
plays, so Jarvis starts talking after the first sentence instead of the whole reply.
Playback goes out in 40 ms blocks, so `interrupt()` (barge-in) stops it almost at once.

Try the voices:  python -m jarvis.voice_out --compare
"""
from __future__ import annotations

import os
import queue
import re
import threading
import time
import urllib.request
from collections import deque
from contextvars import copy_context
from pathlib import Path

import numpy as np

from . import corrections, known_as
from .mac import IS_MAC
from .sound_devices import HIS
from .recorded_voice import NAME as RECORDED, Arriving

KOKORO_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/"
BRITISH_VOICES = ["bm_george", "bm_fable", "bm_lewis", "bm_daniel",
                  "bf_emma", "bf_isabella", "bf_alice", "bf_lily"]
BLOCK_SECONDS = 0.04
OUTPUT_GRACE = 5.0  # allow this many seconds on top of three times the sound's length
USUAL_SPEED = 1.15  # of Kokoro's voices. One the user recorded goes at the pace they read at when this is chosen
ARABIC = re.compile("[\u0621-\u064a]")  # his own voice can't say these
# Held while anything is played. Restarting the sound system (voice_in.py, to find a new microphone) under a
# stream that is playing takes the whole program down, so that has to hold it too.
PLAYING = threading.Lock()


class PrivateLine(str):
    """Keep just long enough to recognise an echo, then forget along with the message it came from."""
    pause = 0  # already split into sentences


class Sample(str):
    """A line to be said in another of his voices, so that the user can hear it (style.py)."""
    pause = 0  # in one piece

    def __new__(cls, text: str, voice: str, speed: float):
        line = super().__new__(cls, text)
        line.voice, line.speed = voice, max(0.5, min(2.0, speed))
        return line


def language(voice: str) -> str:
    """What a Kokoro voice speaks: am_ and af_ are American."""
    return "en-us" if voice.startswith("a") else "en-gb"


def split_sentences(text: str) -> list[str]:
    """Break text into speakable pieces: sentences, and long sentences at commas. Each still knows its language (interpreter.Line)."""
    by = getattr(text, "by", None)
    if by is not None:
        return [type(text)(s, by) for s in split_sentences(str(text))]
    parts = re.split(r"(?<=[.!?;:؟؛])\s+", text.strip())
    out: list[str] = []
    for p in parts:
        while len(p) > 220 and re.search("[,،]", p[:200]):
            cut = max(p.rfind(",", 0, 200), p.rfind("،", 0, 200)) + 1
            out.append(p[:cut].strip())
            p = p[cut:].strip()
        if p:
            out.append(p)
    return out


def output_device(sd) -> int | None:
    """The one the user chose for his voice (sound_devices.py), or else the one the computer uses."""
    chosen = HIS.number(sd, "voice")
    return chosen if chosen is not None else _computers_own(sd)


def _computers_own(sd) -> int | None:
    if IS_MAC:
        from .mac.sound import output_named

        return output_named(sd)
    return _sound_mapper(sd)


def _sound_mapper(sd) -> int | None:
    """The output that is whatever Windows is set to at that moment, so Jarvis's voice moves with the rest of the
    sound. The usual one is settled when he starts, and stays there. It is MME's first output, the Sound Mapper.
    None: the usual one."""
    try:
        mme = next((h for h in sd.query_hostapis() if h["name"] == "MME"), None)
        return next((i for i in mme["devices"] if sd.query_devices(i)["max_output_channels"] > 0), None) if mme else None
    except Exception:
        return None


class Voiced(str):
    """A line of the council's (council.py), in the voice of whoever says it, whoever has the voice otherwise."""
    pause = 0  # in one piece

    def __new__(cls, text: str, who: str, guise=None, *, name: str = "", first: bool = False, verdict: bool = False, asking: bool = False, before: float = 0.0, by=None):
        """guise: None for his own voice. first: they begin to speak with it. before: seconds of silence in front. by: as in interpreter.Line."""
        line = super().__new__(cls, text)
        line.who, line.guise, line.name, line.first, line.verdict, line.asking, line.before, line.by = who, guise, name, first, verdict, asking, before, by
        line.origin = str(text)  # as it was written, whatever it is said as
        return line

    def but(self, text: str, by=None) -> "Voiced":
        """The same, in other words."""
        line = Voiced(text, self.who, self.guise, name=self.name, first=self.first, verdict=self.verdict, asking=self.asking, before=self.before, by=by or self.by)
        line.origin = self.origin
        return line


class _OutputWatch:
    """A blocked write can't check its own clock. Only abort here. The writer closes the stream under PLAYING."""

    def __init__(self, out):
        self.out = out
        self._lock, self._done = threading.Lock(), threading.Event()
        self._due, self._aborted = None, False
        self._thread = threading.Thread(target=self._watch, name="speaker watch", daemon=True)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *args):
        self._done.set()
        self._thread.join()  # abort must be over before close, let alone a restart of PortAudio

    def _watch(self):
        while not self._done.wait(0.05):
            with self._lock:
                if self._due is None or time.monotonic() < self._due:
                    continue
                self._aborted = True
            try:
                self.out.abort()
            except Exception as e:
                print(f"[voice] couldn't stop the sound device: {e}")
            return

    def write(self, piece, allowed):
        """Time left for this sentence. Waiting for the next piece of a recording doesn't count."""
        with self._lock:
            self._due = time.monotonic() + allowed
        try:
            self.out.write(piece)
        finally:
            with self._lock:
                left = self._due - time.monotonic()
                self._due = None
        if self._aborted:
            raise TimeoutError("the speaker stopped taking sound")
        return left


class StreamingSpeaker:
    """Base class: synthesises the next sentence while the current one plays.

    Barge-in support:
    - `speaking` is set while audio is going out.
    - `out_level()` is the loudness of what was played in the last ~0.3 s, so a
      microphone monitor can tell Jarvis's own echo from the user talking.
    - `interrupt()` stops playback now and mutes every further `say()` until
      `resume()` is called, so the rest of an interrupted answer is not spoken.
    """

    sample_rate = 22050
    interruptible = True
    LOOK_AGAIN = 20  # at least this many seconds between two looks for a new sound device, as the microphone is off for a moment

    def __init__(self):
        self.lost = False  # there was nothing to say the last thing on
        self.on_lost = lambda lost: None  # see when_lost
        self.look_again = None  # see use_mic
        self._looked = -1e9
        self.muted = lambda: False  # the HUD's voice button; answers are then only shown
        self.speaking = threading.Event()
        self._stop = threading.Event()
        self._hear_too = None  # given what is played and when, to take it out of the microphone (echo.py)
        self.on_level = None  # called with the loudness of each block as it plays, for the HUD
        self.on_sentence = None  # called with each sentence as it starts to play, for the HUD's captions
        self._levels: list[tuple[float, float]] = []  # (time, rms) of recent output blocks
        self.last_interrupted = False
        self.recent: deque[str] = deque(maxlen=3)  # the last sentences played, to recognise an echo of them
        self.arabic = None  # the voice for sentences in Arabic (arabic_voice.py)
        self.manner = None  # gives (pace, loudness) for his next sentence, 1 being as usual: how the user sounds, and how late it is (mood.py)
        self.guise = None  # someone else's voice in place of his own (friday.Voice, ultron.Voice)
        self.recorded = None  # a RecordedVoice (recorded_voice.py): a voice the user made for him
        self.in_recorded = False  # it is his own now. While it isn't ready he speaks in self.voice
        self._making = threading.Lock()  # one sentence at a time, though the phone (phone.py) may want one too
        self.now_saying = ""  # the sentence being played, so an interrupted answer can be picked up again

    def synth(self, sentence: str, pace: float = 1.0) -> np.ndarray:  # float32 mono, -1..1
        """pace: faster or slower than usual, when reading aloud."""
        raise NotImplementedError

    def become(self, guise):
        """Speak in another voice from the next say() on. None: his own again."""
        self.guise = self._can_be(guise)

    def _can_be(self, guise):
        """That voice, or what stands in for it where this speaker hasn't got it."""
        return guise if guise is None or self.has(guise.kokoro) else getattr(guise, "stand_in", guise)

    def take_voice(self, voice: str = "", speed: float = 0) -> bool:
        """His own voice and pace from the next sentence on. False if it isn't one this speaker has."""
        if voice and not self.has(voice):
            return False
        if speed and not hasattr(self, "speed"):
            return False
        if voice == RECORDED:
            self.in_recorded = True
            self.recorded.start()
        elif voice:
            self.voice, self.lang = voice, language(voice)
            if self.in_recorded:
                self.in_recorded = False
                self.recorded.rest()
        if speed:
            self.speed = max(0.5, min(2.0, speed))
        return True

    def sample(self, voice: str, speed: float, text: str):
        """A line in another voice of his, without taking it."""
        if self.has(voice):
            self.say([Sample(text, voice, speed)])

    not_recorded = staticmethod(lambda: False)  # whether he keeps to a voice of his own for now. Set by main
    can_be_recorded = False  # whether he can speak in a voice the user reads to him

    def has(self, voice: str) -> bool:
        """Whether there is a voice by that name to speak with."""
        return False

    def _manner(self, sentence) -> tuple[float, float]:
        own = getattr(sentence, "pace", 1.0)  # slower for someone who is learning the language (partner.py)
        if self.manner is None or hasattr(sentence, "sound") or isinstance(sentence, Sample):  # not his talking to them
            return own, 1.0
        pace, loudness = self.manner()
        return (own if hasattr(sentence, "pause") else pace), loudness  # what he reads aloud goes at the pace they chose

    def use_recorded(self, recorded, now: bool):
        """recorded: a RecordedVoice. now: he speaks in it, if there is one."""
        self.recorded = recorded
        if now and not self.take_voice(RECORDED):
            print("[voice] the recorded voice isn't on this computer any more. Say \"use my recorded voice\" to have it back.")

    def _in_recorded(self, sentence: str, pace: float) -> Arriving | None:
        """In the voice the user recorded, or None when one of the others has to do."""
        if getattr(sentence, "to_others", False):  # nobody else is spoken to in a voice that could be taken for the user's own
            return None
        if self.not_recorded():
            return None
        wanted = sentence.voice == RECORDED if isinstance(sentence, Sample) else self.in_recorded
        if not wanted or not self.recorded or not self.recorded.ready:
            return None
        speed = sentence.speed if isinstance(sentence, Sample) else getattr(self, "speed", USUAL_SPEED)
        try:
            return self.recorded.say(str(sentence), speed / USUAL_SPEED * pace, self.sample_rate)
        except Exception as e:
            print(f"[voice] not in the recorded voice this time ({e.__class__.__name__}: {e}).")
            return None

    def _made(self, sentence: str, pace: float, arriving: bool = False) -> np.ndarray | Arriving:
        """arriving: what is still being made is given as it is, an Arriving."""
        if hasattr(sentence, "sound"):  # something to play rather than say (missed.Heard)
            return sentence.sound(self.sample_rate)
        if type(sentence) is str:  # his own words. What he reads out, or passes on, is left as it was written
            sentence = known_as.said(corrections.addressed(sentence))
        elif isinstance(sentence, Voiced):
            sentence = sentence.but(known_as.said(corrections.addressed(str(sentence))))
            sentence.guise = self._can_be(sentence.guise)
        elif getattr(sentence, "by", None) is not None:  # the same in another language, which it still has to know
            sentence = type(sentence)(known_as.said(str(sentence)), sentence.by)
        guise = sentence.guise if isinstance(sentence, Voiced) else self.guise
        with self._making:
            if ARABIC.search(sentence):
                arabic = self.arabic or getattr(getattr(sentence, "by", None), "voice", None)  # while he interprets he may speak it without answering in it
                if not (arabic and arabic.ready):
                    raise RuntimeError("there is no Arabic voice yet")
                own = getattr(guise, "arabic", "")  # a voice of theirs for Arabic
                if own:
                    return arabic.make(sentence, self.sample_rate, pace, own)
                audio = arabic.make(sentence, self.sample_rate, pace * (guise.speed if guise else 1.0))
                return guise.shape(audio, self.sample_rate) if guise else audio
            by = getattr(sentence, "by", None)
            voice = getattr(by, "voice", None)
            if voice is not None and voice.ready and not by.left_in_english(sentence):
                if getattr(guise, "woman", False):
                    return voice.make(sentence, self.sample_rate, pace, woman=True)
                audio = voice.make(sentence, self.sample_rate, pace * (guise.speed if guise else 1.0))
                return guise.shape(audio, self.sample_rate) if guise else audio
            if guise is None or isinstance(sentence, Sample):
                if mine := self._in_recorded(sentence, pace):
                    return mine if arriving else mine.whole()
                return self.synth(sentence) if pace == 1.0 else self.synth(sentence, pace)
            return guise.shape(self.synth(sentence, pace * guise.speed), self.sample_rate)

    # --- barge-in controls -------------------------------------------------
    def interrupt(self):
        self._stop.set()
        self.last_interrupted = True

    def forget_private(self):
        self.recent = deque((s for s in self.recent.copy() if not isinstance(s, PrivateLine)), maxlen=self.recent.maxlen)
        if isinstance(self.now_saying, PrivateLine):
            self.now_saying = ""

    def hear_too(self, played):
        """played(samples, sample rate, when they start to sound) is called with everything he says."""
        self._hear_too = played

    def use_mic(self, look_again):
        """look_again: reads the list of sound devices again while the microphone is open (Microphone.look_again)."""
        self.look_again = look_again

    def when_lost(self, fn):
        """fn(True) when there is nothing to speak on any more, fn(False) once there is again."""
        self.on_lost = fn

    def resume(self):
        self._stop.clear()
        self.last_interrupted = False

    def out_level(self, window: float = 0.3) -> float:
        """Loudest output block (RMS, 0 to 1) played in the last `window` seconds."""
        now = time.time()
        recent = [lvl for t, lvl in self._levels if now - t <= window]
        return max(recent, default=0.0)

    # --- speaking ----------------------------------------------------------
    def say(self, text, began=None, pace: float = 1.0):
        """Speak `text`: a string, or an iterable of pieces that may still be arriving
        (a SpeechStream), in which case each piece is spoken as soon as it comes.
        began(sentence) is called as each one starts to play. A piece with a `pause` (aloud.Say) is
        one line already, and is followed by that many seconds of silence."""
        if self._stop.is_set():
            return
        if isinstance(text, str):
            sentences = split_sentences(text)
            if not sentences:
                return
        else:
            sentences = (s for piece in text for s in ([piece] if hasattr(piece, "pause") else split_sentences(piece)))
        q: queue.Queue = queue.Queue(maxsize=3)
        over = threading.Event()    # nothing more will be played: cut off
        silent = threading.Event()  # there is nothing to play it on

        def put(item):
            while not over.is_set():
                try:
                    return q.put(item, timeout=0.1)
                except queue.Full:
                    pass

        def produce():
            for s in sentences:
                if self._stop.is_set() or over.is_set():
                    break
                if self.muted() or silent.is_set():
                    continue  # still read to the end, as the HUD shows a streamed answer from here
                try:
                    faster, louder = self._manner(s)
                    audio = self._made(s, pace * faster, True) if self.in_recorded or isinstance(s, Sample) else self._made(s, pace * faster)
                    if isinstance(audio, Arriving):
                        try:
                            put((s, audio.shaped(louder, *(int(self.sample_rate * (getattr(s, k, 0) or 0)) for k in ("before", "pause")))))
                        finally:  # the next one can only be made once this one is
                            audio.fill(lambda: not (self._stop.is_set() or over.is_set() or silent.is_set()))
                        continue
                    if louder != 1.0:
                        audio = np.asarray(audio, dtype=np.float32) * louder
                    if getattr(s, "before", 0):
                        audio = np.concatenate([np.zeros(int(self.sample_rate * s.before), dtype=np.float32), np.ravel(audio)])
                    if getattr(s, "pause", 0):
                        audio = np.concatenate([np.ravel(audio), np.zeros(int(self.sample_rate * s.pause), dtype=np.float32)])
                    put((s, audio))
                except Exception as e:  # one bad sentence shouldn't silence the rest
                    print(f"[voice] couldn't say a sentence: {e.__class__.__name__}")
            put(None)

        # Reading a stream publishes partial lines from this thread, for the same phone or quick box.
        threading.Thread(target=copy_context().run, args=(produce,), daemon=True).start()
        self.speaking.set()
        left: list = []  # what is still to play of the sentence being played
        try:
            for tried in range(3):
                try:
                    self._play(q, left, began)
                    self._found(True)
                    return
                except Exception as e:  # the headset was unplugged, say: on with whatever Windows uses now
                    HIS.failed("voice", e)
                    again = tried == 0 or tried == 1 and self._new_devices()
                    print(f"[voice] the sound device failed ({e.__class__.__name__}: {e})." + (" Trying again." if again else " This one is text only."))
                    if not again:
                        break
            self._found(False)
            silent.set()
            while not self._stop.is_set():
                try:
                    if q.get(timeout=0.05) is None:
                        return
                except queue.Empty:
                    pass
        finally:
            over.set()
            self.speaking.clear()
            self._levels.clear()

    def _found(self, there: bool):
        if self.lost == there:
            self.lost = not there
            try:
                self.on_lost(self.lost)
            except Exception as e:
                print(f"[voice] {e.__class__.__name__}: {e}")

    def _new_devices(self) -> bool:
        """Read the list of sound devices again. It is only read at the start, so a speaker that came since isn't on it."""
        import sounddevice as sd

        if time.monotonic() - self._looked < self.LOOK_AGAIN:
            return False
        self._looked = time.monotonic()
        if not HIS.may_read:
            return False
        try:
            with PLAYING:
                if self.look_again:
                    self.look_again()
                else:
                    HIS.read_again(sd)
            return True
        except Exception as e:
            print(f"[voice] couldn't look for another sound device ({e.__class__.__name__}: {e}).")
            return False

    def _play(self, q: queue.Queue, left: list, began=None):
        """Play what comes out of q until None. left: the unplayed rest of a sentence, kept there if this fails: a piece, and where more of them come from."""
        import sounddevice as sd

        block = int(self.sample_rate * BLOCK_SECONDS)
        with PLAYING, sd.OutputStream(samplerate=self.sample_rate, channels=1, dtype="float32",
                             latency="low", device=output_device(sd)) as out, _OutputWatch(out) as watch:
            while not self._stop.is_set():
                if not left:
                    try:
                        chunk = q.get(timeout=0.05)
                    except queue.Empty:
                        continue
                    if chunk is None:
                        return
                    if self.muted():
                        continue
                    self.now_saying, chunk = chunk
                    self.recent.append(self.now_saying)
                    if self.on_sentence:
                        self.on_sentence(self.now_saying)
                    if began:
                        began(self.now_saying)
                    more = chunk.pieces(self._stop) if isinstance(chunk, Arriving) else iter((chunk,))
                    left[:] = [np.zeros((0, 1), np.float32), more]
                allowed = OUTPUT_GRACE
                while left:
                    if not len(left[0]):
                        piece = None if self.muted() else next(left[1], None)
                        if piece is None:
                            break
                        left[0] = np.ascontiguousarray(piece, dtype=np.float32).reshape(-1, 1)
                        continue
                    if self._stop.is_set():
                        out.abort()
                        return
                    if self.muted():
                        break
                    piece = left[0][:block]
                    self._note_level(piece)
                    if self._hear_too:
                        try:
                            self._hear_too(piece, self.sample_rate, time.monotonic() + float(out.latency))
                        except Exception as e:  # not worth falling silent for
                            self._hear_too = None
                            print(f"[voice] can't keep track of what is played ({e.__class__.__name__}: {e}).")
                    allowed = watch.write(piece, allowed + 3 * len(piece) / self.sample_rate)
                    left[0] = left[0][block:]  # a slow write that finished needn't be played twice
                    if allowed < 0:
                        raise TimeoutError("the speaker took too long over a sentence")
                left.clear()

    def _note_level(self, piece: np.ndarray):
        now = time.time()
        self._levels = [(t, l) for t, l in self._levels if now - t < 1.0]
        level = float(np.sqrt(np.mean(piece ** 2))) if len(piece) else 0.0
        self._levels.append((now, level))
        if self.on_level:
            self.on_level(level)


def onnx_providers(device: str = "auto") -> list[str]:
    """ONNX Runtime providers to try, fastest first. device: auto, cuda, directml or cpu."""
    from .gpu import enable_pip_cuda, onnxruntime_clash

    enable_pip_cuda()
    if device != "cpu" and onnxruntime_clash():
        print("[voice] The CPU onnxruntime came back next to onnxruntime-gpu (after a pip install?). "
              "Run install_gpu.bat again to keep the voice on the GPU.")
    try:
        import onnxruntime as ort

        if hasattr(ort, "preload_dlls"):  # onnxruntime-gpu 1.21+: load CUDA/cuDNN from pip packages
            try:
                ort.preload_dlls()
            except Exception:
                pass
        available = ort.get_available_providers()
    except Exception:
        return ["CPUExecutionProvider"]
    wanted = {"cuda": ["CUDAExecutionProvider"], "directml": ["DmlExecutionProvider"],
              "cpu": []}.get(device, ["CUDAExecutionProvider", "DmlExecutionProvider"])
    return [p for p in wanted if p in available] + ["CPUExecutionProvider"]


class _GivesBack:
    """A model on an NVIDIA card that gives back the memory it worked in after each sentence. Otherwise it keeps what the longest
    one took: 2.3 GB, where the model itself is 0.6. That costs about a hundredth of a second for a sentence."""

    def __init__(self, session):
        import onnxruntime as ort

        self._session, self._options = session, ort.RunOptions()
        self._options.add_run_config_entry("memory.enable_memory_arena_shrinkage", "gpu:0")

    def __getattr__(self, name):
        return getattr(self._session, name)

    def run(self, outputs, inputs, options=None):
        return self._session.run(outputs, inputs, options or self._options)


class KokoroSpeaker(StreamingSpeaker):
    can_be_recorded = True

    sample_rate = 24000

    def __init__(self, voice: str = "bm_george", speed: float = 1.15, lang: str = "en-gb",
                 model: str = "kokoro-v1.0.onnx", voices_dir: Path = Path("voices"), device: str = "auto"):
        super().__init__()
        import onnxruntime as ort
        from kokoro_onnx import Kokoro

        voices_dir.mkdir(parents=True, exist_ok=True)
        files = [voices_dir / model, voices_dir / "voices-v1.0.bin"]
        for f in files:
            if not f.exists():
                print(f"Downloading {f.name} for the Kokoro voice (one time)...")
                tmp = f.with_suffix(f.suffix + ".part")
                urllib.request.urlretrieve(KOKORO_URL + f.name, tmp)
                tmp.replace(f)
        providers = onnx_providers(device)
        opts = ort.SessionOptions()
        on_card = providers[0] == "CUDAExecutionProvider"
        opts.intra_op_num_threads = 2 if on_card else max(1, (os.cpu_count() or 4) - 1)
        if on_card:  # the model itself straight onto the card, rather than in a block rounded up to the next power of two
            opts.add_session_config_entry("session.use_device_allocator_for_initializers", "1")
        try:
            session = ort.InferenceSession(str(files[0]), sess_options=opts, providers=providers)
            if session.get_providers()[0] == "CUDAExecutionProvider":
                session = _GivesBack(session)
        except Exception as e:  # GPU provider present but broken (missing DLLs): use the CPU
            print(f"Kokoro GPU start failed ({e}). Using the CPU.")
            opts = ort.SessionOptions()
            opts.intra_op_num_threads = max(1, (os.cpu_count() or 4) - 1)
            session = ort.InferenceSession(str(files[0]), sess_options=opts, providers=["CPUExecutionProvider"])
        self.provider = session.get_providers()[0]
        self.tts = Kokoro.from_session(session, str(files[1]))
        self.voice, self.speed, self.lang = voice, max(0.5, min(2.0, speed)), lang
        self.synth("Ready.")  # warm up so the first real sentence is quick

    def synth(self, sentence: str, pace: float = 1.0) -> np.ndarray:
        if isinstance(sentence, Sample):
            audio, _ = self.tts.create(str(sentence), voice=sentence.voice, speed=sentence.speed, lang=language(sentence.voice))
            return audio
        guise = sentence.guise if isinstance(sentence, Voiced) else self.guise
        voice, lang = (guise.kokoro, getattr(guise, "lang", self.lang)) if guise and self.has(guise.kokoro) else (self.voice, self.lang)
        return self.synth_as(sentence, voice, lang, pace)

    def synth_as(self, sentence: str, voice: str, lang: str, pace: float = 1.0) -> np.ndarray:
        """In another of the voices there are. lang: as eSpeak calls the language it is read in."""
        audio, _ = self.tts.create(sentence, voice=voice, speed=max(0.5, min(2.0, self.speed * pace)), lang=lang)
        return audio

    def has(self, voice: str) -> bool:
        return bool(self.recorded and self.recorded.here and self.recorded.added) if voice == RECORDED else voice in self.tts.get_voices()


class PiperSpeaker(StreamingSpeaker):
    def __init__(self, voice: str, voices_dir: Path, speed: float = 1.15, use_cuda: bool = False):
        super().__init__()
        import subprocess
        import sys

        try:
            from piper_tts import PiperVoice, SynthesisConfig
        except ImportError:  # older piper-tts releases
            from piper import PiperVoice, SynthesisConfig

        voices_dir.mkdir(parents=True, exist_ok=True)
        model = voices_dir / f"{voice}.onnx"
        if not model.exists():
            print(f"Downloading Piper voice {voice} (one time)...")
            subprocess.run([sys.executable, "-m", "piper_tts.download_voices", "--download-dir",
                            str(voices_dir), voice], check=True)
        self.voice = PiperVoice.load(str(model), use_cuda=use_cuda)
        self.sample_rate = self.voice.config.sample_rate
        self.speed, self._config = speed, SynthesisConfig

    def synth(self, sentence: str, pace: float = 1.0) -> np.ndarray:
        config = self._config(length_scale=1.0 / max(0.5, min(2.0, self.speed * pace)))
        chunks = [c.audio_float_array for c in self.voice.synthesize(sentence, syn_config=config)]
        return np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float32)


class SystemSpeaker:
    """The built-in voice. Only its own thread may drive the engine, even to stop it."""

    interruptible = True
    on_sentence = None
    forget_private = StreamingSpeaker.forget_private

    def __init__(self, speed: float = 1.15):
        self.speed = speed
        self.muted = lambda: False
        self.speaking = threading.Event()
        self.recent, self.now_saying = deque(maxlen=3), ""
        self._stop, self.last_interrupted = threading.Event(), False
        self._queue, self._lock = queue.Queue(), threading.Lock()
        self._closed = False
        ready = queue.Queue()
        self._thread = threading.Thread(target=self._run, args=(ready,), name="system voice", daemon=True)
        self._thread.start()
        try:
            error = ready.get(timeout=2 * OUTPUT_GRACE)
        except queue.Empty:
            self._queue.put(None)  # release a late engine on its own thread
            raise TimeoutError("system voice did not start") from None
        if error:
            raise error  # make_speaker can still fall back to text

    def interrupt(self):
        with self._lock:
            self.last_interrupted = True
            self._stop.set()

    stop = interrupt

    def resume(self):
        with self._lock:
            if not self._closed and self._stop.is_set():
                self._stop = threading.Event()  # a queued sentence keeps the old stop even if we resume at once
                self.last_interrupted = False

    def close(self):
        with self._lock:
            if not self._closed:
                self._closed = True
                self._stop.set()
                self._queue.put(None)
        if threading.current_thread() is not self._thread:
            self._thread.join(2)

    def out_level(self, window: float = 0.3) -> float:
        # The system voice gives no samples. Let the barge-in monitor learn its echo against a steady level.
        return 0.1 if self.speaking.is_set() else 0.0

    def _open(self):
        import pyttsx3

        engine = pyttsx3.Engine()  # init() can return an engine cached on another thread
        engine.setProperty("rate", int(engine.getProperty("rate") * self.speed))
        return engine

    def _run(self, ready):
        com = engine = None
        try:
            try:
                if os.name == "nt":
                    import pythoncom

                    pythoncom.CoInitialize()
                    com = pythoncom
                engine = self._open()
            except Exception as e:
                ready.put(e)
                return
            ready.put(None)
            while (job := self._queue.get()) is not None:
                sentence, began, stop, done = job
                try:
                    if stop.is_set() or self.muted():
                        continue
                    if engine is None:
                        engine = self._open()
                    self.speaking.set()
                    self.now_saying = sentence
                    self.recent.append(sentence)
                    if self.on_sentence:
                        self.on_sentence(sentence)
                    if began:
                        began(sentence)
                    if isinstance(sentence, Voiced):  # there is only the one voice, so it says whose words they are
                        sentence = str(f"{'The verdict' if sentence.verdict else sentence.name}: {sentence}" if sentence.first and not sentence.asking else sentence)
                    if not stop.is_set():
                        with HIS.playing():
                            cut = self._speak(engine, known_as.said(corrections.addressed(sentence)) if type(sentence) is str else sentence, stop)
                        if cut:  # Windows reports the end of what was cut off late, and the next sentence would take it for its own
                            engine = None
                except Exception as e:
                    engine = None  # release it here, then open a fresh one for the next sentence
                    print(f"[voice] couldn't say a sentence: {e.__class__.__name__}")
                finally:
                    self.speaking.clear()
                    job = sentence = began = None  # the next job may be a long time coming
                    done.set()
        finally:
            engine = None
            if com:
                com.CoUninitialize()

    def _speak(self, engine, sentence, stop):
        # The driver pumps its Windows messages in iterate(). runAndWait() would keep us from stopping it.
        due = time.monotonic() + OUTPUT_GRACE + max(len(sentence) / 4, len(sentence.split())) / max(0.5, self.speed)
        engine.say(sentence)
        engine.startLoop(False)
        try:
            engine.iterate()
            while engine.isBusy():
                if stop.is_set() or self.muted():
                    engine.stop()
                    return True
                if time.monotonic() >= due:
                    engine.stop()
                    raise TimeoutError("the system voice took too long")
                if IS_MAC:  # iterate starts the Mac voice, but its completion arrives on the Cocoa run loop
                    from Foundation import NSDate, NSRunLoop

                    NSRunLoop.currentRunLoop().runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(0.02))
                elif not stop.wait(0.02):
                    engine.iterate()
        finally:
            engine.endLoop()

    def say(self, text, began=None, pace: float = 1.0):
        stop = self._stop
        if stop.is_set():
            return
        for piece in ([text] if isinstance(text, str) else text):
            for sentence in ([piece] if hasattr(piece, "pause") else split_sentences(piece)):
                if stop.is_set():
                    return
                if self.muted():
                    continue  # keep reading a streamed answer for the display
                done = threading.Event()
                with self._lock:
                    if stop.is_set():
                        return
                    self._queue.put((sentence, began, stop, done))
                # Native driver calls can stall even inside iterate() or stop().
                if not done.wait(3 * OUTPUT_GRACE + len(sentence) / max(0.5, self.speed)):
                    self.interrupt()
                    return
                if stop.is_set():
                    return


class SilentSpeaker:
    interruptible = False

    def say(self, text, began=None, pace: float = 1.0):
        if not isinstance(text, str):
            for piece in text:  # let a stream run to its end
                if began and isinstance(piece, Voiced):
                    began(piece)  # so that the display follows who has the floor


def make_speaker(voice_cfg: dict, resolve_path) -> object:
    if not voice_cfg.get("speak_replies", True):
        return SilentSpeaker()
    speed = float(voice_cfg.get("speech_speed", 1.15))
    voices_dir = resolve_path(voice_cfg.get("voices_dir", "./voices"))
    device = str(voice_cfg.get("tts_device", "auto"))
    engine = voice_cfg.get("tts_engine", "kokoro")
    order = {"kokoro": ["kokoro", "piper", "system"], "piper": ["piper", "system"]}.get(engine, ["system"])
    for name in order:
        try:
            if name == "kokoro":
                model = str(voice_cfg.get("kokoro_model", "auto"))
                if model == "auto":
                    on_gpu = onnx_providers(device)[0] != "CPUExecutionProvider"
                    model = "kokoro-v1.0.onnx" if on_gpu else "kokoro-v1.0.int8.onnx"
                own = str(voice_cfg.get("kokoro_voice", "bm_george"))
                own = "bm_george" if own == RECORDED else own  # until that one is ready (use_recorded)
                how = (own, speed, voice_cfg.get("kokoro_lang") or language(own))
                try:
                    s = KokoroSpeaker(*how, model, voices_dir, device)
                except ValueError as e:
                    if not IS_MAC or "int8" not in model:
                        raise
                    print("The smaller voice doesn't work on this Mac. I'll use the full one. Check the voice settings.")  # it makes no sound on some
                    s = KokoroSpeaker(*how, "kokoro-v1.0.onnx", voices_dir, device)
                print(f"Voice: Kokoro {s.voice} on {s.provider.replace('ExecutionProvider', '')}")
                return s
            if name == "piper":
                use_cuda = device == "cuda" or (device == "auto" and "CUDAExecutionProvider" in onnx_providers("cuda"))
                s = PiperSpeaker(voice_cfg.get("piper_voice", "en_GB-alan-medium"), voices_dir, speed, use_cuda)
                print("Voice: Piper")
                return s
            return SystemSpeaker(speed)
        except Exception as e:
            print(f"{name} voice unavailable ({e}). Trying the next one.")
    print("No text-to-speech available. Replies will be text only.")
    return SilentSpeaker()


def _compare(argv=None):
    """Say one line in each British Kokoro voice, timing how fast each is made."""
    import argparse

    from .config import load_config

    p = argparse.ArgumentParser(description="Hear the British Kokoro voices one after another.")
    p.add_argument("--voices", nargs="*", default=BRITISH_VOICES)
    p.add_argument("--speed", type=float)
    p.add_argument("--text", default="Good evening, sir. I've run the diagnostics. Everything is in order, "
                                     "apart from your sleep schedule.")
    a = p.parse_args(argv)
    cfg = load_config()
    v = dict(cfg.voice, tts_engine="kokoro")
    if a.speed:
        v["speech_speed"] = a.speed
    s = make_speaker(v, cfg.path)
    if not isinstance(s, KokoroSpeaker):
        raise SystemExit("Kokoro isn't working here. See the messages above.")
    for name in a.voices:
        s.voice = name
        t = time.time()
        audio = s.synth(a.text)
        made = time.time() - t
        print(f"{name}: {len(audio) / s.sample_rate:.1f} s of speech made in {made:.2f} s")
        s.say(a.text)
        time.sleep(0.4)


if __name__ == "__main__":
    _compare()
