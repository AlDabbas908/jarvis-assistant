"""Jarvis speaking in a voice the user recorded for him (voice_recording.py has them read it), all of it on this computer.

The model is ZONOS3-Mini (Zyphra; the weights are Apache 2.0), run on the processor by llama.cpp's own ready-made llama-server (MIT).
Both are fetched once, at one fixed version, and checked: about 2 GB. While he speaks this way it holds about as much memory.

What someone sounds like is one row of 1024 numbers to it. It would work that out from the recording for every sentence, which takes
seconds, so it is worked out once (voice_worker.py) and written into the model's file over a voice that came with it. After that he
begins to speak in about 0.2 s.

Only the recording and that row are kept, in workspace/.jarvis_recorded_voice.npz. Nothing of them leaves the computer.
"""
from __future__ import annotations

import base64
import http.client
import json
import os
import platform
import queue
import re
import secrets
import shutil
import socket
import struct
import subprocess
import sys
import tarfile
import threading
import time
import zipfile
from collections import OrderedDict
from pathlib import Path

import numpy as np

from . import unreadable
from .voice_worker import ANSWER, WIDTH

NAME = "recorded"  # beside bm_george and the others, as a voice of his
KEPT = ".jarvis_recorded_voice.npz"
HEARD_AT = 16000   # the recording
MADE_AT = 44100    # what the model makes

VERSION = "b13721"  # voice_worker.py goes with this one. With another, whoever has a voice is without it until they say yes to the download again
_PROGRAM = f"https://github.com/ggml-org/llama.cpp/releases/download/{VERSION}/llama-{VERSION}-bin-"
PROGRAMS = {
    ("Windows", "AMD64"): ("win-cpu-x64.zip", "70a96c31253011ed1950834ecb530e59a69054539a57d09ac87f83ca1ceea9a4"),
    ("Darwin", "arm64"): ("macos-arm64.tar.gz", "0eda63d9a9d1753cde83c7441f32f4dab3d63b7834a1c58cfa5655a7eebfeb3b"),
    ("Linux", "x86_64"): ("ubuntu-x64.tar.gz", "c88b424a2f51751706c078811b5927c11c2d7d22b720678470d06caf86cad8ac"),
}
_WEIGHTS = "https://huggingface.co/ggml-org/ZONOS3-Mini-GGUF/resolve/932e429e3c75b5eda8325bf9c21f6c3d2b3059e2/"
MODEL = ("ZONOS3-Mini-Q8_0.gguf", "60568efc88e2f9231f4f5c061e246421f575986642d72ab9ae68f77d6cf76be4", 854726208)
VOICES = ("mmproj-ZONOS3-Mini-F32.gguf", "aeeb92325b4b6927bef656390b78e1246148065f947d8b59c2663557a809414d", 1142502880)
SIZE = MODEL[2] + VOICES[2] + 31_000_000
ROOM = SIZE + 1_500_000_000  # what has to be free on the drive
MEMORY = 7_500_000_000       # what the computer has to have

SLOT = "Cillian_en-Irish_M_1"  # the voice in the model's file that the user's is written over: the first of them
ASKED_LOUD = -22.0     # LUFS. Unasked, one sentence of a voice can be five times as loud as the next
LOUD = 0.075           # how loud he usually speaks (RMS), which recorded voices are brought to
FEW = 4                # words: a line this short is said in front of another one (see _short)
AFTER = " That is everything I have for you at the moment, and the rest can wait."
QUICK = 1.25           # seconds of sound made in a second, from which on he begins before a sentence is finished
HEAD_START = 0.25      # seconds of sound there are then, before he begins
SPARE = 1500           # MB that stay free beside something that needs the memory he takes
AGAIN = 3              # times it is started again after falling over


class CannotSpeak(RuntimeError):
    """Not in this voice, just now."""


def cannot(folder: Path) -> str:
    """Why this computer can't do it, for the user to read, or ""."""
    if (platform.system(), platform.machine()) not in PROGRAMS:
        return "that needs a 64-bit Windows PC or a Mac with an Apple chip"
    import psutil

    if psutil.virtual_memory().total < MEMORY:
        return "that needs 8 GB of memory, and this computer has less"
    if not installed(folder):
        at = next(p for p in (Path(folder), *Path(folder).parents) if p.exists())
        if shutil.disk_usage(at).free < ROOM:
            return f"that needs {ROOM / 1e9:.1f} GB free on the drive I'm on"
    return ""


def installed(folder: Path) -> bool:
    try:
        return (Path(folder) / "done").read_text(encoding="utf-8") == VERSION
    except OSError:
        return False


def write_voice(file: Path, row: np.ndarray):
    """Put a voice in the model's file, over one that came with it. The voices lie one after another, each with as many rows as it
    likes, and the file has to have no gaps: so the first is cut to the one row there is, and the second begins where that ends."""
    row = np.asarray(row, "<f4")
    if row.shape != (WIDTH,) or not np.isfinite(row).all():
        raise ValueError("that isn't a voice")
    size = WIDTH * 4
    with open(file, "r+b") as f:
        head = f.read(1 << 20)
        name = f"voice.{SLOT}".encode()
        at = head.index(struct.pack("<Q", len(name)) + name) + 8 + len(name)
        dims, wide, rows, kind, offset = struct.unpack_from("<IQQIQ", head, at)
        then = at + 32
        then += 8 + struct.unpack_from("<Q", head, then)[0]
        dims2, wide2, rows2, kind2, offset2 = struct.unpack_from("<IQQIQ", head, then)
        if (dims, wide, kind, dims2, wide2, kind2) != (2, WIDTH, 0) * 2 or offset2 != offset + rows * size:
            raise ValueError("the model's file isn't laid out as it was")
        if rows != 1:  # the first time
            f.seek(then + 12)
            f.write(struct.pack("<Q", rows2 + rows - 1))
            f.seek(then + 24)
            f.write(struct.pack("<Q", offset + size))
            f.seek(at + 12)
            f.write(struct.pack("<Q", 1))
        f.seek(_sound_begins(head) + offset)
        f.write(row.tobytes())


def _sound_begins(head: bytes) -> int:
    """Where the numbers begin in a GGUF file: after its header, at the next multiple of 32."""
    tensors, values = struct.unpack_from("<QQ", head, 8)
    at = 24
    fixed = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}

    def text(at: int) -> int:
        return at + 8 + struct.unpack_from("<Q", head, at)[0]

    def value(at: int, kind: int) -> int:
        if kind == 8:
            return text(at)
        if kind == 9:
            inner, n = struct.unpack_from("<IQ", head, at)
            at += 12
            for _ in range(n):
                at = value(at, inner)
            return at
        return at + fixed[kind]
    for _ in range(values):
        at = text(at)
        at = value(at + 4, struct.unpack_from("<I", head, at)[0])
    for _ in range(tensors):
        at = text(at)
        at += 4 + 8 * struct.unpack_from("<I", head, at)[0] + 12
    return (at + 31) // 32 * 32


class Arriving:
    """A sentence that is still being made. Whoever makes it calls fill(), whoever plays it goes through pieces()."""

    def __init__(self, made):
        self._made, self._ready = iter(made), queue.Queue()
        self._first = next(self._made, None)
        if self._first is None:
            raise CannotSpeak("there was no sound")
        self._louder, self._before, self._after = 1.0, None, None

    def shaped(self, louder: float = 1.0, before: int = 0, after: int = 0) -> "Arriving":
        """before, after: samples of silence."""
        self._louder = louder
        self._before, self._after = (np.zeros(n, np.float32) if n else None for n in (before, after))
        return self

    def fill(self, going=lambda: True):
        try:
            for piece in self._made:
                self._ready.put(piece)
                if not going():
                    break
        except Exception as e:
            print(f"[voice] the rest of a sentence didn't come ({e.__class__.__name__}: {e}).")
        finally:
            self._made.close()
            self._ready.put(None)

    def pieces(self, stop: threading.Event):
        if self._before is not None:
            yield self._before
        piece = self._first
        while piece is not None:
            yield piece * self._louder if self._louder != 1.0 else piece
            while True:
                try:
                    piece = self._ready.get(timeout=0.05)
                    break
                except queue.Empty:
                    if stop.is_set():
                        return
        if self._after is not None:
            yield self._after

    def whole(self) -> np.ndarray:
        try:
            return np.concatenate([self._first, *self._made])
        finally:
            self._made.close()


class _Slower:
    """44.1 kHz to what the speaker plays, piece by piece."""

    def __init__(self, rate: int):
        import av

        self._frame, self._to = av.AudioFrame, av.AudioResampler(format="flt", layout="mono", rate=rate)

    def __call__(self, sound: np.ndarray | None) -> np.ndarray:
        """None: that was all."""
        frame = None
        if sound is not None:
            if not len(sound):
                return sound
            frame = self._frame.from_ndarray(np.ascontiguousarray(sound, np.float32)[None], format="flt", layout="mono")
            frame.sample_rate = MADE_AT
        return np.concatenate([np.zeros(0, np.float32), *(f.to_ndarray().ravel() for f in self._to.resample(frame))])


class RecordedVoice:
    def __init__(self, folder: Path, file: Path | None):
        """folder: where the program and the model go. file: where the voice is kept. None (tests, one question): nowhere."""
        self.folder, self.file = Path(folder), Path(file) if file else None
        self.wanted = False       # he speaks in it, so it is kept running
        self._aside = False       # it is stopped for as long as something else needs its memory
        self.unwanted = threading.Event()  # he needn't go on downloading
        self.part = ""            # what is being fetched
        self.speed = 0.0          # seconds of sound made in a second, from the last few sentences
        self._server: subprocess.Popen | None = None
        self._at: tuple[int, str] | None = None  # its port and key, once it answers
        self._fell = 0
        self._changing = threading.RLock()  # fetching, starting, stopping, a new voice
        self._one = threading.Lock()        # one sentence at a time
        self._known: OrderedDict[tuple, np.ndarray] = OrderedDict()  # short lines he has said lately
        self._voice: dict = {}
        self._read()

    # ---------- what is kept ----------
    def _read(self):
        try:
            if self.file and self.file.exists():
                with np.load(self.file, allow_pickle=False) as d:
                    got = {"row": d["row"], "gain": float(d["gain"]), "made": float(d["made"])}
                if got["row"].shape != (WIDTH,):
                    raise ValueError
                self._voice = got
        except Exception:  # NumPy and the archive reader can each reject a damaged recording
            unreadable.keep(self.file, move=True)

    def _save(self):
        if self.file:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.file.with_name(self.file.name + ".tmp")
            with open(tmp, "wb") as f:
                np.savez(f, **self._voice)
            os.replace(tmp, self.file)

    @property
    def here(self) -> bool:
        """There is a voice to speak in."""
        return bool(self._voice)

    @property
    def added(self) -> bool:
        """What speaks in it is on this computer. Nothing puts it there but the user's yes (voice_recording.py)."""
        return installed(self.folder)

    @property
    def made(self) -> float:
        return self._voice.get("made", 0.0)

    @property
    def ready(self) -> bool:
        return self._at is not None

    def forget(self):
        """The voice, and the program with it."""
        self.wanted = False
        self.unwanted.set()
        with self._changing:
            self.stop()
            self._voice = {}
            self._known.clear()
            if self.file:
                self.file.unlink(missing_ok=True)
                self.file.with_name(self.file.name + ".tmp").unlink(missing_ok=True)
            shutil.rmtree(self.folder, ignore_errors=True)
            voices = self.folder / VOICES[0]
            if voices.exists():  # Windows still had it open. The voice at least has to be gone from it
                try:
                    write_voice(voices, np.zeros(WIDTH, np.float32))
                except (OSError, ValueError) as e:
                    print(f"[voice] couldn't take the voice out of {voices.name} ({e.__class__.__name__}: {e}).")

    # ---------- getting it ----------
    def fetch(self):
        """Download what is missing. Minutes, the first time. Goes on where it stopped."""
        from .arabic_voice import _fetch

        with self._changing:
            if installed(self.folder):
                return
            self.folder.mkdir(parents=True, exist_ok=True)
            print("Downloading what speaks in a recorded voice (one time, 2 GB)...")
            try:
                (self.folder / VOICES[0]).unlink(missing_ok=True)  # it may have a voice in it
                for name, sha256, _ in (MODEL, VOICES):
                    self.part = name
                    _fetch(_WEIGHTS + name, sha256, self.folder / name, lambda: not self.unwanted.is_set())
                name, sha256 = PROGRAMS[platform.system(), platform.machine()]
                self.part = name
                packed = _fetch(_PROGRAM + name, sha256, self.folder / name, lambda: not self.unwanted.is_set())
                shutil.rmtree(self.folder / "program", ignore_errors=True)
                if name.endswith(".zip"):
                    with zipfile.ZipFile(packed) as z:
                        z.extractall(self.folder / "program")
                else:
                    with tarfile.open(packed) as t:
                        t.extractall(self.folder / "program", filter="data")
                packed.unlink()
                (self.folder / "done").write_text(VERSION, encoding="utf-8")
            finally:
                self.part = ""

    def fetched(self) -> float:
        """How much of it is here, 0 to 1."""
        if installed(self.folder):
            return 1.0
        have = 0
        for name, _, size in (MODEL, VOICES):
            for file in (self.folder / name, self.folder / f"{name}.part"):
                try:
                    have += min(size, file.stat().st_size)
                    break
                except OSError:
                    pass
        return min(0.99, have / SIZE)

    def _program(self) -> Path:
        """The folder with the program in it. In the Mac's and Linux's it is one further down."""
        name = "llama-server.exe" if sys.platform == "win32" else "llama-server"
        found = next((self.folder / "program").rglob(name), None)
        if found is None:
            raise CannotSpeak("the program isn't there")
        return found.parent

    def _worker(self, *args, **how) -> subprocess.Popen:
        env = {k: v for k, v in os.environ.items() if not k.startswith(("LLAMA_", "MTMD_"))}
        env.update(how.pop("env", {}))
        folder = str(self._program())
        if sys.platform.startswith("linux"):
            env["LD_LIBRARY_PATH"] = folder
        return subprocess.Popen([sys.executable, "-m", "jarvis.voice_worker", *map(str, args)], cwd=Path(__file__).resolve().parent.parent, env=env,
                                stdin=subprocess.PIPE, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), **how)

    # ---------- a new voice ----------
    def learn(self, sound: np.ndarray):
        """Take on the voice in this recording (16 kHz, -1..1). Raises when it can't be, and then the one there was is still there."""
        with self._changing:
            self.fetch()
            row = self._worked_out(sound)
            before, wanted = self._voice, self.wanted
            self.stop()
            try:
                self._voice = {"row": row, "gain": 1.0, "made": time.time()}
                self._known.clear()
                self._start()
                self._voice["gain"] = self._gain()
                self._known.clear()  # which were said at another loudness
                self._save()
            except Exception:
                self.stop()
                self._voice = before
                self._known.clear()
                if wanted and before:
                    self.start()
                raise

    def _worked_out(self, sound: np.ndarray) -> np.ndarray:
        p = self._worker("print", self._program(), self.folder / MODEL[0], self.folder / VOICES[0], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        try:
            out, _ = p.communicate(np.asarray(sound, "<f4").tobytes(), timeout=180)
        except subprocess.TimeoutExpired:
            p.kill()
            p.communicate()
            raise CannotSpeak("it took too long") from None
        line = next((x for x in out.splitlines() if x.startswith(ANSWER)), None)
        row = np.frombuffer(base64.b64decode(line[len(ANSWER):]), "<f4") if line else np.zeros(0)
        if row.shape != (WIDTH,) or not np.isfinite(row).all() or not row.any():
            raise CannotSpeak("the voice couldn't be worked out")
        return row.copy()

    def _gain(self) -> float:
        """What brings this voice to his usual loudness. Recordings differ a lot in that, and so does what is made from them."""
        said = np.concatenate([Arriving(self._sound(t, 1.0, MADE_AT)).whole() for t in (
            "Good evening. I've gone through your day, and there's one thing you'll want to hear about first.",
            "It's twenty four degrees outside, and the rest of the week looks much the same.")])
        n = len(said) // 882
        loud = np.sqrt((said[:n * 882].reshape(n, 882) ** 2).mean(1))
        loud = float(np.sqrt((loud[loud > loud.max() * 0.1] ** 2).mean())) if n and loud.max() > 0.003 else 0.0
        if not loud:
            raise CannotSpeak("there was next to no sound")
        return float(np.clip(LOUD / loud, 0.3, 8.0))

    # ---------- the program ----------
    def start(self):
        """Have it running, on another thread. Until it is, he speaks in one of his others. Downloads nothing."""
        self.wanted, self._aside = True, False
        self.unwanted.clear()

        def run():
            try:
                with self._changing:
                    if self.wanted and self.here and self.added and not self.ready:
                        self._start()
            except Exception as e:
                print(f"[voice] can't speak in the recorded voice ({e.__class__.__name__}: {e}). Using one of mine.")
        if self.here:
            threading.Thread(target=run, name="recorded voice", daemon=True).start()

    def wait(self, seconds: float = 15):
        """For it to be ready, if it is on its way."""
        until = time.monotonic() + seconds
        while self.wanted and self.here and not self.ready and self.added and self._fell <= AGAIN and time.monotonic() < until:
            time.sleep(0.05)

    def _start(self):
        self.stop()
        folder, voices = self._program(), self.folder / VOICES[0]
        write_voice(voices, self._voice["row"])
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        key = secrets.token_hex(24)
        exe = folder / ("llama-server.exe" if sys.platform == "win32" else "llama-server")
        self._server = p = self._worker(
            "serve", exe, "-m", self.folder / MODEL[0], "-mm", voices, "--host", "127.0.0.1", "--port", port, "-c", 2048, "-np", 1, "--device", "none",
            "--no-mmproj-offload", "--no-webui", "--offline", env={"LLAMA_API_KEY": key}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        until = time.monotonic() + 120
        while True:
            if p.poll() is not None or time.monotonic() > until:
                self.stop()
                raise CannotSpeak("the program didn't start")
            try:
                c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                c.request("GET", "/health")
                fine = c.getresponse().status == 200
                c.close()
                if fine:
                    break
            except (OSError, http.client.HTTPException):
                pass
            time.sleep(0.1)
        self._at = port, key

    def stop(self):
        """Give back its memory."""
        with self._changing:
            self._at, p, self._server = None, self._server, None
            if p:
                try:
                    p.stdin.close()  # at which it ends the program, and then itself
                    p.wait(10)
                except (OSError, subprocess.TimeoutExpired):
                    import psutil

                    try:
                        for child in psutil.Process(p.pid).children():  # the program first, or it goes on without it
                            child.kill()
                    except psutil.Error:
                        pass
                    p.kill()

    def rest(self):
        """He speaks in another voice now."""
        self.wanted = self._aside = False
        threading.Thread(target=lambda: self.wanted or self.stop(), name="recorded voice", daemon=True).start()

    def aside(self, need: int):
        """Something else needs so many MB of memory (a Minecraft server): where that isn't free, he speaks in one of his others until back()."""
        import psutil

        if self.wanted and psutil.virtual_memory().available < (need + SPARE) << 20:
            self.rest()
            self._aside = True

    def back(self):
        if self._aside and not self.wanted:
            self.start()
        self._aside = False

    def _broke(self):
        """Start it again, unless it keeps falling over."""
        self._at = None
        self._fell += 1
        if self.wanted and self._fell <= AGAIN:
            self.start()

    # ---------- speaking ----------
    def say(self, text: str, pace: float, rate: int) -> Arriving:
        """`text` in this voice, at `rate` samples a second. pace: 1 is as the user read. Raises when it can't."""
        text = " ".join(str(text).split())
        if not re.search(r"\w", text):
            raise CannotSpeak("nothing to say")
        try:
            return Arriving(self._sound(text, float(np.clip(pace, 0.6, 1.6)), rate))
        except (OSError, http.client.HTTPException) as e:
            self._broke()
            raise CannotSpeak(f"{e.__class__.__name__}: {e}") from e

    def _sound(self, text: str, pace: float, rate: int):
        """What it makes, in pieces of a fraction of a second. If it is slower than speech, in one piece."""
        gain, to = self._voice["gain"], _Slower(rate)

        def out(sound):
            return np.clip(to(sound) * gain, -0.98, 0.98)
        if len(text.split()) <= FEW:
            key = text, round(pace, 2), rate
            sound = self._known.get(key)
            if sound is None:
                sound = self._short(text)
                sound = np.concatenate([out(sound), out(None)])
                self._known[key] = sound
                while len(self._known) > 80:
                    self._known.popitem(last=False)
            yield sound
            return
        began, made, held, going = time.monotonic(), 0, [], False
        with self._one:
            for piece in self._asked(text, pace, 1):
                made += len(piece)
                held.append(out(piece))
                going = going or self.speed >= QUICK and made >= HEAD_START * MADE_AT
                if going:
                    yield np.concatenate(held)
                    held = []
        held.append(out(None))
        yield np.concatenate(held)
        if made > MADE_AT:
            now = made / MADE_AT / max(0.05, time.monotonic() - began)
            self.speed = now if not self.speed else 0.6 * self.speed + 0.4 * now
        self._fell = 0

    def _short(self, text: str) -> np.ndarray:
        """A line of a word or two. By itself the model talks on after it, in words of its own, so it is given another sentence to go
        on with, and what it says is cut where it takes a breath between the two."""
        letters = len(re.sub(r"\W", "", text))
        least, most = 0.05 * letters, 0.6 + 0.13 * letters
        for seed in range(1, 6):
            sound = np.zeros(0, np.float32)
            with self._one:
                asked = self._asked(text.rstrip(" .,;:") + ("" if text[-1] in "?!" else ".") + AFTER, 1.0, seed)
                try:
                    for piece in asked:
                        sound = np.concatenate([sound, piece])
                        end = breath(sound, least, most)
                        if end:
                            return sound[:end]
                        if end is None:
                            break
                finally:
                    asked.close()
        raise CannotSpeak("a short line wouldn't end")

    def _asked(self, text: str, pace: float, seed: int):
        """One request, as it comes back: 44.1 kHz, float32."""
        at = self._at
        if at is None:
            raise CannotSpeak("it isn't running")
        ask = {"input": text, "lang": "en", "voice": SLOT, "seed": seed, "response_format": "pcm", "stream": True, "loudness": ASKED_LOUD, "n_predict": int(15 * (2.5 + 0.12 * len(text) / pace))}
        if abs(pace - 1) > 0.04:
            ask["speed"] = round(pace, 2)
        c = http.client.HTTPConnection("127.0.0.1", at[0], timeout=30)
        try:
            c.request("POST", "/tts", json.dumps(ask), {"Content-Type": "application/json", "Authorization": f"Bearer {at[1]}"})
            r = c.getresponse()
            if r.status != 200 or f"rate={MADE_AT}" not in (r.headers.get("Content-Type") or ""):
                raise http.client.HTTPException(f"status {r.status}")
            rest = b""
            while got := r.read1(1 << 16):
                rest += got
                n = len(rest) // 4 * 4
                if n:
                    yield np.nan_to_num(np.frombuffer(rest[:n], "<f4"))
                    rest = rest[n:]
        finally:
            c.close()


def breath(sound: np.ndarray, least: float, most: float) -> int | None:
    """Where the first sentence in this ends: at a pause of 0.18 s that begins between `least` and `most` seconds after the first
    sound. 0: not yet. None: there won't be one."""
    step = MADE_AT // 100
    n = len(sound) // step
    if n < 30:
        return 0
    loud = np.sqrt((sound[:n * step].reshape(n, step) ** 2).mean(1))
    talk = loud > max(0.002, float(loud.max()) * 0.06)
    first = int(talk.argmax()) if talk.any() else n
    still = 0
    for i in range(first, n):
        still = 0 if talk[i] else still + 1
        if still == 18 and i - 17 - first >= least * 100:
            return (i - 5) * step  # a little of the pause stays
        if not still and i - first > most * 100:
            return None
    return 0


def make_recorded_voice(cfg, keep: bool = True) -> RecordedVoice:
    """keep=False (tests, one question from the command line): nothing is read or kept."""
    return RecordedVoice(cfg.path((cfg.raw.get("voice") or {}).get("voices_dir", "./voices")) / "recorded",
                         cfg.path(cfg.codex.get("workspace", "./workspace")) / KEPT if keep else None)
