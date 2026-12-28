"""Whether they can hear each other, in the first-run setup: his voice, the microphone, and "Hey Jarvis, can you hear me?".

The voice and speech recognition are downloaded here the first time, some hundreds of megabytes, while the rest of the setup goes on.
Both are timed, and on a slow computer the quicker ones are taken instead.
"""
from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path

from ..sound_devices import HIS
from .accounts import bytes_in

SMALLER = "base.en"         # speech recognition for a slow computer
SLOW_TO_HEAR = 3.0          # seconds to work out a short sentence, past which SMALLER is taken
SLOW_TO_TALK = 0.9          # seconds of work for each second of speech, past which the plainer voice is
SAY_WITHIN = 12             # seconds to begin talking in
# About how much comes down, in MB, to show how far it is. Nothing depends on these but the bar.
SIZES = {"kokoro-v1.0.onnx": 311, "kokoro-v1.0.int8.onnx": 88, "voices": 27, "tiny.en": 75, "base.en": 141, "small.en": 464, "medium.en": 1460}


class Sound:
    def __init__(self, cfg, make_speaker=None, make_ears=None, make_mic=None, clock=time.perf_counter):
        HIS.follow(cfg)  # the microphone and the speaker they chose, if this isn't the first time
        self.cfg, self.voices, self.clock = cfg, cfg.path(cfg.voice.get("voices_dir", "./voices")), clock
        self.voice, self.ears = "loading", "loading"     # loading, ready or failed
        self.mic, self.heard, self.level = "", "", 0.0   # mic: "", listening, thinking, heard, nothing, silent, none
        self.saying = False
        self.line, self.quiet = "", False                 # what he is saying or would be, for the page, and whether they'd rather read it
        self._turn = 0                                    # so that a newer line ends the one before it
        self._talking = threading.Lock()
        self.changed: dict = {}                           # what turned out to suit this computer better, for the settings
        self.speaker = self.listen = None
        self._make_speaker, self._make_ears, self._make_mic = make_speaker or self._speaker, make_ears or self._transcriber, make_mic or self._microphone
        self._work: queue.Queue = queue.Queue()
        self._sizes, self._sized = (0, 0), 0.0
        self._listening, self._lock = threading.Lock(), threading.RLock()
        self._over = False

    # ---------- the page ----------
    def shown(self) -> dict:
        voice, ears = self._progress()
        return {"voice": self.voice, "ears": self.ears, "saying": self.saying, "line": self.line, "quiet": self.quiet, "mic": self.mic, "heard": self.heard,
                "level": round(self.level, 3), "voice_progress": voice, "ears_progress": ears, "plain": self.changed.get("tts_engine") == "piper"}

    def _progress(self) -> tuple[int, int]:
        """How far the downloads of his voice and his hearing are, from how much their folders have grown. Never quite 100 until each works."""
        now = time.monotonic()
        if "loading" in (self.voice, self.ears) and now - self._sized > 1.5:
            hearing = Path(os.environ.get("HF_HOME") or Path(self.voices) / "hf")
            heard, every = bytes_in(hearing), bytes_in(self.voices)
            self._sizes, self._sized = (every - (heard if hearing.is_relative_to(self.voices) else 0), heard), now
        wanted = (SIZES["kokoro-v1.0.int8.onnx"] + SIZES["voices"], SIZES.get(str(self.cfg.voice.get("whisper_model", "small.en")), 464))
        return tuple(100 if state != "loading" else max(1, min(98, round(have / want / 10_000))) for state, have, want in zip((self.voice, self.ears), self._sizes, wanted))

    # ---------- getting ready ----------
    def start(self):
        threading.Thread(target=self._load_voice, daemon=True, name="voice").start()

    def work(self, over) -> None:
        """Run on the main thread until over() is true: speech recognition may only be loaded there (see main._load_ears)."""
        self._load_ears()
        while not over():
            try:
                self._work.get(timeout=0.2)()
            except queue.Empty:
                pass

    def _speaker(self, voice: dict):
        from ..voice_out import make_speaker

        return make_speaker(voice, self.cfg.path)

    def _transcriber(self, model: str):
        from ..voice_in import Transcriber

        return Transcriber(model, self.cfg.voice.get("whisper_device", "cpu"), hotwords=lambda: "Jarvis")

    @staticmethod
    def _microphone(on_level):
        from ..voice_in import Microphone

        return Microphone(on_level=on_level)

    def _load_voice(self):
        try:
            self.speaker = self._make_speaker(dict(self.cfg.voice, speak_replies=True))
            if self._over:  # setup ended while the voice was loading
                if hasattr(self.speaker, "close"):
                    self.speaker.close()
                return
            synth = getattr(self.speaker, "synth", None)
            if synth and self.speaker.__class__.__name__ == "KokoroSpeaker":
                began = self.clock()
                made = synth("I'm listening, and everything is in order.")
                if self.clock() - began > SLOW_TO_TALK * len(made) / self.speaker.sample_rate:
                    plainer = self._make_speaker(dict(self.cfg.voice, speak_replies=True, tts_engine="piper"))
                    if plainer.__class__.__name__ == "PiperSpeaker":
                        self.speaker, self.changed["tts_engine"] = plainer, "piper"
                    elif hasattr(plainer, "close"):
                        plainer.close()
            silent = self.speaker.__class__.__name__ == "SilentSpeaker"
            self.voice = "failed" if silent else "ready"
            if self.voice == "ready" and self.line:  # he has only been read until now
                self.tell(f"There, now you can hear me too. {self.line}", shown=self.line)
        except Exception as e:
            print(f"[setup] his voice: {e.__class__.__name__}: {e}")
            self.voice = "failed"

    def _load_ears(self, model: str = ""):
        try:
            self.listen = self._make_ears(model or str(self.cfg.voice.get("whisper_model", "small.en")))
            self.ears = "ready"
        except Exception as e:
            print(f"[setup] speech recognition: {e.__class__.__name__}: {e}")
            self.ears = "failed"

    def again(self):
        """After a download that failed."""
        if self.voice == "failed":
            self.voice = "loading"
            self.start()
        if self.ears == "failed":
            self.ears = "loading"
            self._work.put(self._load_ears)

    # ---------- talking ----------
    def tell(self, text: str, shown: str = ""):
        """Say this now, in place of whatever he is saying, and show it. With no voice yet, or a quiet one, it is only shown."""
        with self._lock:
            self._turn += 1
            turn, self.line = self._turn, shown or text
            if self.voice != "ready" or self.quiet:
                return
            self.saying = True
            self._hush()
        threading.Thread(target=self._tell, args=(turn, text), daemon=True).start()

    def _tell(self, turn: int, text: str):
        with self._talking:  # the one before it has stopped
            try:
                with self._lock:
                    if turn != self._turn or self._over:
                        return
                    for again in filter(None, [getattr(self.speaker, "resume", None)]):
                        again()
                self.speaker.say(text)
            except Exception as e:
                print(f"[setup] the speaker: {e.__class__.__name__}: {e}")
            finally:
                with self._lock:
                    if turn == self._turn:
                        self.saying = False

    def _hush(self):
        stop = getattr(self.speaker, "interrupt", None)
        if stop:
            stop()

    def hush(self, quiet: bool):
        """Stop talking, or talk again. What he would say is still shown."""
        with self._lock:
            self.quiet = quiet
            if quiet:
                self._turn += 1
                self.saying = False
                self._hush()
        if not quiet and self.line:
            self.tell(self.line)

    # ---------- hearing ----------
    def hear(self):
        """Listen for one sentence, and show what it was."""
        if self.ears == "ready" and self._listening.acquire(blocking=False):
            self.mic, self.heard, self.level = "listening", "", 0.0
            threading.Thread(target=self._hear, daemon=True).start()

    def _hear(self):
        mic = None
        try:
            from ..voice_in import SAMPLE_RATE, record_utterance

            try:
                mic = self._make_mic(self._loud)
            except Exception as e:  # there is none, or Windows keeps it from every program
                print(f"[setup] the microphone: {e.__class__.__name__}: {e}")
                self.mic = "none"
                return
            audio = record_utterance(mic, start_timeout=SAY_WITHIN, max_seconds=10, hold=lambda: self.saying, stop=lambda: self._over)
            if audio is None:
                self.mic = "nothing" if mic.heard_anything else "silent"
                return
            self.mic = "thinking"
            began = self.clock()
            text = self.listen(audio)
            took = self.clock() - began
            print(f"[setup] heard {len(audio) / SAMPLE_RATE:.1f} s of speech in {took:.1f} s")
            self.heard, self.mic = text, "heard" if text else "nothing"
            if took > SLOW_TO_HEAR and "whisper_model" not in self.changed and self.cfg.voice.get("whisper_model") == "small.en":
                self.changed["whisper_model"] = SMALLER
                self._work.put(lambda: self._load_ears(SMALLER))
        except Exception as e:
            print(f"[setup] listening: {e.__class__.__name__}: {e}")
            self.mic = "nothing"
        finally:
            if mic is not None:
                try:
                    mic.close()
                except Exception:
                    pass  # it was unplugged meanwhile
            self.level = 0.0
            self._listening.release()

    def _loud(self, level: float):
        self.level = level

    def close(self):
        self._over = True
        with self._lock:
            self._turn += 1
            self.saying = False
            self._hush()
        until = time.monotonic() + 5
        while (self._talking.locked() or self._listening.locked()) and time.monotonic() < until:  # he is about to open both again
            time.sleep(0.05)
        if hasattr(self.speaker, "close"):
            self.speaker.close()


# ---------- the system's own settings ----------
WINDOWS = {"speaker": "ms-settings:sound", "microphone": "ms-settings:privacy-microphone", "microphones": "ms-settings:sound"}
MAC = {"speaker": "x-apple.systempreferences:com.apple.Sound-Settings.extension",
       "microphone": "x-apple.systempreferences:com.apple.settings.PrivacySecurity.extension?Privacy_Microphone",
       "microphones": "x-apple.systempreferences:com.apple.Sound-Settings.extension"}


def open_settings(which: str):
    """Open the page of Windows' or macOS's settings where this is put right."""
    pages = MAC if sys.platform == "darwin" else WINDOWS
    if which not in pages:
        return
    if sys.platform == "win32":
        import os

        os.startfile(pages[which])
    elif sys.platform == "darwin":
        subprocess.Popen(["open", pages[which]])
