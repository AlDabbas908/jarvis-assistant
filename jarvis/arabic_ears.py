"""Hearing other languages than English, on this computer: Arabic, also with English mixed in, and those in tongues/.

The speech recognition that hears English (voice_in.py) stays exactly as it is and always goes first. Only when it is
unsure of what it heard does this come in: a small check of which language it was, and then a second model, made for
Arabic among others, writes it down. That is Cohere Transcribe 2 Nano (Apache-2.0), in an ONNX version of under 300 MB that
needs only the processor: about 0.2 s for a sentence.

Measured on 250 clips of Jordanian TV: 7 words in 10 exactly right and 92% of the letters, where Whisper of the same size
is far behind. None of 200 clips of English with a foreign accent was taken for Arabic.

The others, on 40 recordings over the phone each: every one in Spanish, French, German and Italian was known for what it is, and 85
to 94 words in 100 came out as they were noted down. Portuguese: 37 of 40, and 78 in 100. None of 110 in English, a third of those with
a foreign accent, was taken for another language.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import re
import shutil
import threading
import time
from pathlib import Path

import numpy as np

from .interpreter import Heard
from .tongues import sounds_like, told

REPO, REVISION = "whisperian/cohere-transcribe-2.0-nano-onnx", "0f160e8363f4febc59b4d8524a12239995f25b5f"
FILES = ["config.json", "tokenizer.json", "frontend.f32", "encoder/model.onnx", "encoder/model.onnx.data.bsgz",
         "cache_init/*", "decoder/*", "LICENSE", "NOTICE.md"]
RATE = 16000
LETTER = re.compile("[\u0621-\u064a\u0671-\u06d3]")
UNSURE = -0.35      # Whisper's average log probability. Arabic comes out below this 98 times in 100, clear English above it
LOST = -0.9         # so unsure that no English gets there, whatever the language check says
A_CHANCE = 0.01     # how likely it has to be Arabic for the second model to listen (3 of 200 clips of accented English get there)
ANOTHER = 0.03      # the same for the languages in tongues/, which are easier to take for English (one of 110 clips of English gets there)
LATELY = 90.0       # after Arabic, or another, the second model listens to everything for this many seconds: "yes" or "stop" alone fools the others
CHUNK = 28          # seconds the model takes at once
KEEP = 14 * 86400   # someone who spoke Arabic this lately has it all loaded as he starts. For anyone else it waits until it is wanted,
LET_GO = 600.0      # and goes again when it was wanted, but there was no Arabic, for this many seconds


def _sha256(file: Path) -> str:
    h = hashlib.sha256()
    with file.open("rb") as f:
        while block := f.read(1 << 20):
            h.update(block)
    return h.hexdigest()


def unpack(src: Path, out: Path):
    """The model as it is downloaded (its bytes sorted and zipped) to the files ONNX Runtime reads, each checked."""
    config = json.loads((src / "config.json").read_text(encoding="utf-8"))
    for name, e in config["onnx_bundle"]["files"].items():
        target = (out / name).resolve()
        if out.resolve() not in target.parents:
            raise ValueError(f"a file outside its folder: {name}")
        target.parent.mkdir(parents=True, exist_ok=True)
        if e["encoding"] == "raw":
            shutil.copyfile(src / e["asset"], target)
        else:
            with gzip.open(src / e["asset"], "rb") as f, target.open("wb") as o:
                left = e["bytes"]
                while left > 0:
                    block = f.read(min(left, 1 << 20))
                    if not block:
                        raise ValueError(f"{name} is cut short")
                    whole = len(block) // 4 * 4
                    o.write(np.frombuffer(block[:whole], np.uint8).reshape(4, -1).T.tobytes() + block[whole:])
                    left -= len(block)
        if _sha256(target) != e["sha256"]:
            raise ValueError(f"{name} isn't what it should be")
    shutil.copyfile(src / "config.json", out / "config.json")  # last, as it says that all of it is there


def _plain(name: str) -> str:
    return name.removeprefix("input.").removeprefix("output.")


class Nano:
    """The model itself, from its unpacked folder."""

    def __init__(self, folder: Path, threads: int = 4):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.c = c = json.loads((folder / "config.json").read_text(encoding="utf-8"))["onnx_bundle"]
        self.parts = []
        for part in ("encoder", "cache_init", "decoder"):
            o = ort.SessionOptions()
            o.intra_op_num_threads, o.inter_op_num_threads = threads, 1
            self.parts.append(ort.InferenceSession(str(folder / part / "model.onnx"), o, providers=["CPUExecutionProvider"]))
        self.words = Tokenizer.from_file(str(folder / "tokenizer.json"))
        table, w, n = np.fromfile(folder / "frontend.f32", "<f4"), c["window_size"], c["fft_size"]
        self.window = np.zeros(n, np.float32)
        self.window[(n - w) // 2:(n - w) // 2 + w] = table[:w]
        self.mel = table[w:].reshape(c["feature_bins"], -1)

    def _features(self, audio: np.ndarray) -> dict:
        c, n = self.c, len(audio)
        valid = n // c["hop_size"]
        x = audio.astype(np.float32) + c["dither"] * np.random.default_rng(n).standard_normal(n).astype(np.float32)
        x = np.pad(np.concatenate([x[:1], x[1:] - c["preemphasis"] * x[:-1]]), c["fft_size"] // 2)
        frames = np.lib.stride_tricks.sliding_window_view(x, c["fft_size"])[::c["hop_size"]]
        power = np.abs(np.fft.rfft(frames * self.window, axis=1)) ** 2
        v = np.log(power.astype(np.float32) @ self.mel.T + 2 ** -24)
        real = np.arange(len(v)) < valid
        mean = v[real].sum(0) / valid
        spread = np.sqrt(((v[real] - mean) ** 2).sum(0) / (valid - 1))
        return {"input_features": ((v - mean) / (spread + 1e-5) * real[:, None])[None].astype(np.float32), "attention_mask": real[None]}

    @staticmethod
    def _run(session, v: dict) -> dict:
        got = session.run(None, {i.name: v[_plain(i.name)] for i in session.get_inputs()})
        return {_plain(o.name): x for o, x in zip(session.get_outputs(), got)}

    def __call__(self, audio: np.ndarray, language: str = "auto") -> str:
        if len(audio) < RATE // 10:
            return ""
        encoder, first, decoder = self.parts
        e = self._run(encoder, self._features(audio))
        v = self._run(first, {"encoder_outputs.last_hidden_state": e["last_hidden_state"], "encoder_outputs.attention_mask": e["attention_mask"]})
        v["cross_bias"] = np.where(e["attention_mask"][:, None, None, :], np.float32(0), np.float32(-1e4))
        for i in decoder.get_inputs():
            if i.name.startswith("past_key_values."):
                v[i.name] = np.empty((1, int(i.shape[1]), 0, int(i.shape[3])), np.float32)
        tokens, at, out = self.c["prompts"][language]["clean"], 0, []
        for _ in range(min(400, 30 + int(len(audio) / RATE * 12))):  # nobody says more, so it can't go in circles for long
            v["input_ids"] = np.array([tokens], np.int64)
            v["position_ids"] = np.arange(at, at + len(tokens), dtype=np.int64)[None]
            got = self._run(decoder, v)
            t = int(got["logits"][0, -1].argmax())
            if t == self.c["eos_token_id"]:
                break
            out.append(t)
            at, tokens = at + len(tokens), [t]
            for k, x in got.items():
                if k.startswith("present."):
                    v["past_key_values." + k[len("present."):]] = x
        return self.words.decode(out, skip_special_tokens=True).strip()


def pieces(audio: np.ndarray, seconds: int = CHUNK) -> list[np.ndarray]:
    """Cut at the quietest moment of the last five seconds, if it is longer than the model takes."""
    out, step = [], RATE // 10
    while len(audio) > seconds * RATE:
        end = audio[(seconds - 5) * RATE:seconds * RATE]
        loud = (end[:len(end) // step * step].reshape(-1, step) ** 2).mean(1)
        cut = (seconds - 5) * RATE + int(loud.argmin()) * step + step // 2
        out.append(audio[:cut])
        audio = audio[cut:]
    return [*out, audio]


def is_arabic(text: str) -> bool:
    return len(LETTER.findall(text or "")) >= 2


def spoken(folder: Path):
    """Remember that Arabic was spoken today. Nothing of what was said."""
    try:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "spoken").touch()
    except OSError as e:
        print(f"[arabic] couldn't note that Arabic was spoken ({e.__class__.__name__}).")


def spoken_lately(folder: Path) -> bool:
    try:
        return time.time() - (folder / "spoken").stat().st_mtime < KEEP
    except OSError:
        return False


class ArabicEars:
    def __init__(self, folder: Path, light: bool | None = None, clock=time.monotonic, on=None):
        """folder: where the model is kept. on: the languages there are (tongues.Tongue, arabic.Arabic), or None: Arabic. light: load it only once Arabic is spoken (None: unless it was lately, on a computer with memory for it)."""
        self.home, self.folder, self.clock = Path(folder), Path(folder) / "ears", clock
        self._leaving: threading.Timer | None = None
        self.light = light
        self._model, self._lock, self._getting = None, threading.Lock(), threading.Lock()
        self._heard_at, self._last = -LATELY, ""  # when it last was another language than English, and which
        self.tongues = [t for t in on or () if t.code != "ar"]
        self.arabic = on is None or len(self.tongues) < len(on)

    @property
    def ready(self) -> bool:
        """It has been downloaded."""
        return self._model is not None or (self.folder / "config.json").exists()

    def get_ready(self):
        """Download it (once), and load it if it is likely to be wanted. Takes minutes the first time, so call it on a thread of its own."""
        with self._getting:  # the interpreter (between.py) may ask for it too
            self._get()

    def _get(self):
        if not self.ready:
            from huggingface_hub import snapshot_download

            print("Downloading what Jarvis needs to hear other languages (one time, about 280 MB)...")
            packed, out = self.folder.with_name("ears.packed"), self.folder.with_name("ears.part")
            snapshot_download(REPO, revision=REVISION, allow_patterns=FILES, local_dir=packed)
            shutil.rmtree(out, ignore_errors=True)
            unpack(packed, out)
            shutil.rmtree(self.folder, ignore_errors=True)
            out.replace(self.folder)
            shutil.rmtree(packed, ignore_errors=True)
            print("Jarvis can hear other languages than English now.")
        light = self.light
        if light is None:
            import psutil

            light = not spoken_lately(self.home) or psutil.virtual_memory().total < 12e9
        if not light:
            self._load()

    def _load(self):
        with self._lock:
            if self._model is None:
                self._model = Nano(self.folder)
            return self._model

    def _let_go_later(self):
        """It takes 280 MB, and now and then it is asked about a cough or some English that wasn't clear."""
        with self._lock:
            if self._leaving:
                self._leaving.cancel()
            self._leaving = None if spoken_lately(self.home) else threading.Timer(LET_GO, self._let_go)
            if self._leaving:
                self._leaving.daemon = True
                self._leaving.start()

    def _let_go(self):
        with self._lock:
            if not spoken_lately(self.home):
                self._model = None  # freed once nothing is using it

    def lately(self) -> bool:
        return self.clock() - self._heard_at < LATELY

    def wanted(self, text: str, sure: float, chances) -> bool:
        """Whether to listen again, as another language. text and sure: what Whisper made of it and its average log probability.
        chances(): how likely it is to be each language, 0 to 1, or None if that can't be told. Asked only when it matters."""
        if not self.ready:
            return False
        if self.lately() and text:
            return True
        if sure >= UNSURE:
            return False
        got = chances()
        if not text:  # it may be no one at all, and a model that is asked for words will find some
            return got is not None and any(got.get(code, 0.0) > 0.3 for code in self._codes())
        return sure < LOST or got is None or self.likely(got)

    def _codes(self) -> list[str]:
        return [*(["ar"] if self.arabic else []), *(t.code for t in self.tongues)]

    def likely(self, chances: dict[str, float] | None) -> bool:
        return any((chances or {}).get(code, 0.0) > (A_CHANCE if code == "ar" else ANOTHER) for code in self._codes())

    def write_down(self, audio: np.ndarray, code: str) -> str:
        """What was said, when it is known to be this language ("es"). For two people he interprets between (between.py)."""
        model = self._load()
        self._let_go_later()
        return " ".join(filter(None, (model(p, code) for p in pieces(audio))))

    def __call__(self, audio: np.ndarray, chances: dict[str, float] | None = None) -> str:
        """What was said if it was in one of the languages, or partly, as a Heard, else ""."""
        text = self.transcribe(audio, chances, self._last if self.lately() else "")
        if text:
            self._heard_at, self._last = self.clock(), text.tongue
            spoken(self.home)
        return text

    def transcribe(self, audio: np.ndarray, chances: dict[str, float] | None = None, last: str = "") -> str:
        """The same for someone else's recording, which mustn't change which language we expect from the user."""
        model = self._load()
        self._let_go_later()

        def heard(*language) -> str:
            return " ".join(filter(None, (model(p, *language) for p in pieces(audio))))
        text = heard()
        if self.arabic and is_arabic(text):
            if re.search("[\u00c0-\u024f]", text):  # "شو ça": a short one, begun as Arabic and ended as French
                text = heard("ar")
            if is_arabic(text):
                return Heard(text, "ar")
        if not self.tongues or not text:
            return ""
        code, by_sound = told(text, self.tongues, chances, last), sounds_like(self.tongues, chances)
        if by_sound and code != by_sound:  # it sounded like Italian, and came out as Spanish or English: ask for Italian
            again = heard(by_sound)
            if told(again, self.tongues, chances, last) == by_sound:
                text, code = again, by_sound
        return Heard(text, code) if code else ""
