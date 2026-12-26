"""Jarvis's voice when he speaks Arabic: Levantine, with the English words in it said as English.

It is tiny-voca-neural (Apache-2.0), 27 MB, about 0.2 s for a sentence on the processor. Its own small reader comes along with
it from the same place, at one fixed version. That reader needs the vowels Arabic leaves out; a model called CATT
(Apache-2.0, 86 MB) puts them in. The package CATT comes in asks for the graphics card version of ONNX Runtime, which can't
be installed next to Jarvis's, so it isn't in requirements.txt and only its code is used, straight from its file.

All of it goes to the voices folder, once, in the background. Until it is there he answers in English.
"""
from __future__ import annotations

import os
import re
import shutil
import sys
import threading
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import numpy as np

from .arabic_ears import LETTER, _sha256, spoken, spoken_lately

REPO, REVISION = "oddadmix/tiny-voca-neural-levantine-code-switching", "93f7e81a68d6e23e170ef2da92b5568778fd2e09"
FILES = ["code/tiny_voca/*", "code/dizione/*", "code/tiny_voca_neural_onnx.py", "onnx/*", "phonemizer/*", "LICENSE"]
CATT = ("https://files.pythonhosted.org/packages/34/b6/bd30c9f69fbf9c3b72d3ccd80ab514a109332b64c759f398883b7eda5922/catt_tashkeel-1.0.2-py3-none-any.whl",
        "2778c976c72f9d61fa1feae931aa0ee0439ad87184c4c3172b621896d2ee20e5")
VOWELS = ("https://github.com/abjadai/catt/releases/download/v2/ed_model_onnx.zip",
          "75d2a6360725c7e0bbb238b5a950f621fb8e30b21ad7c65e91e0f36759bcb3ce")
VOICES = ("lv_male", "lv_female")


class GivenUp(RuntimeError):
    """The download isn't wanted any more. What there is of it stays, for another time."""


def _fetch(url: str, sha256: str, to: Path, going=lambda: True) -> Path:
    if to.exists():
        return to
    part = to.with_name(to.name + ".part")
    for tries_left in reversed(range(5)):  # GitHub can be slow, and may hang up in the middle: go on from there
        have = part.stat().st_size if part.exists() else 0
        ask = urllib.request.Request(url, headers={"Range": f"bytes={have}-"} if have else {})
        try:
            with urllib.request.urlopen(ask, timeout=60) as r, part.open("ab" if r.status == 206 else "wb") as f:
                while piece := r.read(1 << 18):
                    if not going():
                        raise GivenUp(to.name)
                    f.write(piece)
                size = f.tell()
            whole = r.headers.get("Content-Range", "").rpartition("/")[2] or r.headers.get("Content-Length") or size
            if size >= int(whole):
                break
        except urllib.error.HTTPError as e:
            if e.code != 416:  # 416: all of it was there already
                raise
            break
        except OSError:
            if not tries_left:
                raise
    if _sha256(part) != sha256:
        part.unlink()  # so the next try starts afresh
        raise ValueError(f"{to.name} isn't what it should be")
    part.replace(to)
    return to


def _vowels(folder: Path):
    """CATT, reading its models from `folder` and always on the processor."""
    import onnxruntime as ort
    from catt_tashkeel.models import CATTEncoderDecoder

    class Vowels(CATTEncoderDecoder):
        def _load_onnx_sessions(self, encoder, decoder):
            o = ort.SessionOptions()
            o.intra_op_num_threads = 4
            self.encoder_session, self.decoder_session = (
                ort.InferenceSession(str(p), o, providers=["CPUExecutionProvider"]) for p in (encoder, decoder))
    return Vowels(str(folder / "encoder.onnx"), str(folder / "decoder.onnx"))


class ArabicVoice:
    def __init__(self, folder: Path, voice: str = "lv_male", speed: float = 1.0):
        self.folder = Path(folder) / "voice"
        self.voice, self.speed = voice if voice in VOICES else VOICES[0], max(0.5, min(2.0, float(speed)))
        self.in_words = time_in_words  # how a time is said, which isn't the same everywhere (arabic.Arabic.in_words)
        self.ready = False  # it is on this computer, so it can be used: it loads in under a second
        self._model = None
        self._lock = threading.Lock()

    def get_ready(self):
        """Download what is missing, and load it if Arabic was spoken lately. Takes minutes the first time, so call it on a thread of its own."""
        with self._lock:
            if self.ready:
                return
            here, done = self.folder, self.folder / "done"
            if not done.exists():
                from huggingface_hub import snapshot_download

                print("Downloading Jarvis's Arabic voice (one time, about 120 MB)...")
                here.mkdir(parents=True, exist_ok=True)
                snapshot_download(REPO, revision=REVISION, allow_patterns=FILES, local_dir=here / "voca")
                _fetch(*CATT, here / "catt.whl")
                packed = _fetch(*VOWELS, here / "vowels.zip")
                shutil.rmtree(here / "vowels", ignore_errors=True)
                with zipfile.ZipFile(packed) as z:
                    for name in ("encoder.onnx", "decoder.onnx"):
                        z.extract(name, here / "vowels")
                packed.unlink()
                done.write_text(REVISION, encoding="utf-8")
            if spoken_lately(self.folder.parent):
                self._load()
            self.ready = True

    def warm(self):
        """An answer in Arabic is on its way: load it meanwhile."""
        def load():
            try:
                self._loaded()
            except Exception as e:  # he answers in English from here on
                print(f"[arabic] can't speak Arabic ({e.__class__.__name__}: {e}).")
        if self.ready and self._model is None:
            threading.Thread(target=load, name="arabic voice", daemon=True).start()

    def _loaded(self):
        with self._lock:
            if self._model is None:
                try:
                    self._load()
                except Exception:
                    self.ready = False
                    raise
            return self._model

    def _load(self):
        os.environ["DIZIONE_DATA"] = str(self.folder / "voca" / "phonemizer")
        for p in (self.folder / "voca" / "code", self.folder / "catt.whl"):
            if str(p) not in sys.path:
                sys.path.append(str(p))
        import tiny_voca.arabic_frontend as reader
        import tiny_voca.text as words
        import tiny_voca_neural_onnx as voca

        reader._diacritizer = _vowels(self.folder / "vowels")
        words.latin_language = lambda runs: "en"  # French would go through eSpeak, which the English voice is using
        model = voca.load(self.folder / "voca" / "onnx" / "model.onnx", threads=2)
        voca.speak(model, "\u062c\u0627\u0647\u0632.", self.voice)  # so the first real sentence is quick
        self._speak, self._model = voca.speak, model

    def make(self, text: str, rate: int, pace: float = 1.0, voice: str = "") -> np.ndarray:
        """The sound of `text`, at `rate` samples a second. voice: another of VOICES."""
        model = self._loaded()
        spoken(self.folder.parent)
        audio = self._speak(model, speakable(text, self.in_words), voice or self.voice, speed=max(0.5, min(2.0, self.speed * pace)))
        return same_rate(audio, model.meta["sample_rate"], rate)


def same_rate(audio: np.ndarray, own: int, rate: int) -> np.ndarray:
    """`audio`, made at `own` samples a second, at `rate`."""
    if own != rate and len(audio):
        audio = np.interp(np.arange(0, len(audio), own / rate), np.arange(len(audio)), audio)
    return np.asarray(audio, dtype=np.float32)


_TIME = re.compile(r"(?<![\d:])(\d{1,2}):(\d\d)(?![\d:])\s*(am|pm|a\.m\.|p\.m\.|[\u0635\u0645](?![\u0621-\u064a]))?", re.I)
_HOURS = "تناعش وحدة تنتين تلاتة أربعة خمسة ستة سبعة تمنية تسعة عشرة حداعش".split()
_MINUTES = {0: "", 5: " وخمسة", 10: " وعشرة", 15: " وربع", 20: " وتلت", 25: " ونص إلا خمسة", 30: " ونص", 35: " ونص وخمسة"}
_TO = {40: "إلا تلت", 45: "إلا ربع", 50: "إلا عشرة", 55: "إلا خمسة"}


def time_in_words(hour: int, minute: int) -> str:
    """5:45 as it is said: ستة إلا ربع."""
    if minute in _TO:
        return f"{_HOURS[(hour + 1) % 12]} {_TO[minute]}"
    return _HOURS[hour % 12] + _MINUTES.get(minute, f" و{minute} دقيقة")


_PLAIN_HOURS = "الثانية عشرة|الواحدة|الثانية|الثالثة|الرابعة|الخامسة|السادسة|السابعة|الثامنة|التاسعة|العاشرة|الحادية عشرة".split("|")
_PLAIN_MINUTES = {0: "", 5: " وخمس دقائق", 10: " وعشر دقائق", 15: " والربع", 20: " والثلث", 30: " والنصف"}
_PLAIN_TO = {40: "إلا ثلثاً", 45: "إلا ربعاً", 50: "إلا عشر دقائق", 55: "إلا خمس دقائق"}


def plain_time(hour: int, minute: int) -> str:
    """The same in standard Arabic, which is understood everywhere: السادسة إلا ربعاً."""
    if minute in _PLAIN_TO:
        return f"{_PLAIN_HOURS[(hour + 1) % 12]} {_PLAIN_TO[minute]}"
    return _PLAIN_HOURS[hour % 12] + _PLAIN_MINUTES.get(minute, f" و{minute} دقيقة")


def speakable(text: str, in_words=time_in_words) -> str:
    """Text as the voice reads it best."""
    def said(m):
        hour, minute = int(m[1]), int(m[2])
        return in_words(hour, minute) if hour < 24 and minute < 60 else m[0]
    text = _TIME.sub(said, text)
    return re.sub(r"\s*%", " بالمية", text)


def speaks(text: str) -> bool:
    """Whether a sentence is for this voice: there is Arabic in it."""
    return bool(LETTER.search(text))
