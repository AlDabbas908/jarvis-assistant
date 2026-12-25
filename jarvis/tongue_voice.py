"""Jarvis's voice, and Friday's, in Spanish, French, German, Italian and Portuguese.

Where the voice he speaks English with (Kokoro) has one for the language, that is used: it is on this computer already. For
the rest there is a Piper voice, up to 77 MB, which is downloaded once, in the background. Until then he answers in English.
Which ones: VOICES in each file of tongues/. Their licences: NOTICE.md in the public copy.
"""
from __future__ import annotations

import threading
from pathlib import Path

import numpy as np

from .arabic_voice import same_rate

REPO, REVISION = "rhasspy/piper-voices", "97f2183611472245675bc257b5849a85ad0e853e"


class TongueVoice:
    def __init__(self, tongue, speaker, folder: Path, woman: bool = False, speed: float = 1.15):
        """speaker: his own voice, which may have one for this language. woman: hers will be wanted too."""
        names = tongue.m.VOICES
        kokoro, piper = names.get("kokoro", ("", "")), names["piper"]
        self.language, self.speaker, self.folder, self.speed = tongue.language, speaker, Path(folder), speed
        self.reads = names.get("at_home", {}).get(tongue.country, names.get("reads", ""))
        self._own = [v if v and speaker.has(v) else "" for v in kokoro]
        self._piper = ["" if own else p for own, p in zip(self._own, piper)]
        if not woman:
            self._piper[1] = ""
        self._models: dict = {}
        self._lock, self._getting = threading.Lock(), threading.Lock()
        self.ready = self._there(0)

    def _there(self, who: int) -> bool:
        name = self._piper[who].partition("#")[0]
        return bool(self._own[who] or name and (self.folder / f"{name}.onnx").exists() and (self.folder / f"{name}.onnx.json").exists())

    def get_ready(self):
        """Download what is missing. It can take a while, so call it on a thread of its own."""
        with self._getting:  # the interpreter (between.py) may ask for it too
            self._get()

    def _get(self):
        for who in (0, 1):
            name = self._piper[who].partition("#")[0]
            if name and not self._there(who):
                from huggingface_hub import snapshot_download

                print(f"Downloading Jarvis's {self.language} voice (one time)...")
                snapshot_download(REPO, revision=REVISION, allow_patterns=[f"{name}.onnx", f"{name}.onnx.json"], local_dir=self.folder)
            if who == 0:
                self.ready = self._there(0)

    def warm(self):
        """An answer is on its way: load it meanwhile."""
        def load():
            try:
                self._loaded(self._piper[0])
            except Exception as e:  # he answers in English from here on
                self.ready = False
                print(f"[{self.language}] can't speak it ({e.__class__.__name__}: {e}).")
        if self.ready and self._piper[0] and self._piper[0] not in self._models:
            threading.Thread(target=load, name=f"{self.language} voice", daemon=True).start()

    def _loaded(self, name: str):
        with self._lock:
            if name not in self._models:
                try:
                    from piper_tts import PiperVoice
                except ImportError:  # older piper-tts releases
                    from piper import PiperVoice
                self._models[name] = PiperVoice.load(str(self.folder / f"{name.partition('#')[0]}.onnx"))
            return self._models[name]

    def make(self, text: str, rate: int, pace: float = 1.0, woman: bool = False) -> np.ndarray:
        """The sound of `text`, at `rate` samples a second. Called with the speaker to itself, one sentence at a time."""
        who = 1 if woman and self._there(1) else 0
        if self._own[who]:
            return self.speaker.synth_as(str(text), self._own[who], self.reads, pace)
        try:
            from piper_tts import SynthesisConfig
        except ImportError:
            from piper import SynthesisConfig
        model = self._loaded(self._piper[who])
        how = SynthesisConfig(speaker_id=int(self._piper[who].partition("#")[2] or 0), length_scale=1.0 / max(0.5, min(2.0, self.speed * pace)))
        chunks = [c.audio_float_array for c in model.synthesize(str(text), syn_config=how)]
        return same_rate(np.concatenate(chunks), model.config.sample_rate, rate) if chunks else np.zeros(0, dtype=np.float32)
