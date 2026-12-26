"""Makes jarvis/doorbell.npz, by which Jarvis hears a doorbell (jarvis/doorbell.py), and says how well it does.

    pip install numpy scipy soundfile scikit-learn onnxruntime
    python tools/doorbell/train.py <a folder for the recordings>                         about 4,000 of them to download, and 10 minutes
    python tools/doorbell/train.py <the folder> --measure <folders of other sounds>      how well the one that is there does

It learns from FSD50K (Fonseca and others, zenodo.org/records/4060432): sounds from freesound.org with what is in each written down by hand.
Only those that are CC0 or CC BY are learnt from. Nothing of Jarvis's users is in it.

--measure plays doorbells that were never learnt from, each as if from three other rooms too, and every .wav and .flac in the folders to the very
Listener that Jarvis uses, and prints how many bells he heard, how many once he was taught them, and what else he took for one. On
2026-12-26, for ESC-50 (every second one of 2,000 household and outdoor sounds, 100 minutes; only listened to, as it isn't free for commerce),
LibriSpeech dev-clean (42 minutes of people reading) and one meeting of the AMI corpus (10 minutes):

    doorbells never heard before    76% close by, 83% from another room
    of bells he was taught          95%
    taken for a doorbell            7 of the 1,000 sounds: 2 church bells, 2 alarm clocks, breaking glass, a washing machine, a vacuum cleaner. Talk: never
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
import random
import sys
import time
import urllib.request
import zlib
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
import numpy as np  # noqa: E402
import scipy.signal as signal  # noqa: E402
import soundfile  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from jarvis import doorbell, room_ears  # noqa: E402

FSD = "https://huggingface.co/datasets/Fhrozen/FSD50k/resolve/main/"
RATE = doorbell.RATE
# What is most like a doorbell, or most often heard in a room: more of these are learnt from
LIKE_IT = {"Bell", "Telephone", "Ringtone", "Alarm", "Chime", "Glockenspiel", "Marimba_and_xylophone", "Keyboard_(musical)", "Computer_keyboard", "Knock", "Door",
           "Microwave_oven", "Typing", "Church_bell", "Bicycle_bell", "Wind_chime", "Cowbell", "Harp", "Piano", "Dishes_and_pots_and_pans", "Speech", "Laughter", "Shout",
           "Mechanical_fan", "Electric_piano", "Cutlery_and_silverware", "Glass", "Coin_(dropping)", "Keys_jangling", "Beep_and_bleep"}
HOW_MANY = {"dev": (1700, 1000), "eval": (700, 500)}  # like it, and any others. "eval" is never learnt from
WINDOW = 2 * RATE
SURE_FROM = 1.0           # the line is drawn this far above even odds: a bell missed is better than one made up


# ---------- the recordings ----------
def fetch(path: str) -> bytes:
    for wait in (2, 5, 15, None):
        try:
            with urllib.request.urlopen(FSD + path, timeout=60) as r:
                return r.read()
        except OSError:
            if wait is None:
                raise
            time.sleep(wait)


def recordings(folder: Path) -> dict[str, dict]:
    """{"dev_1234": {"bell": True, "free": True}, ...}, downloaded."""
    listed = folder / "list.json"
    if not listed.exists():
        chance, labels, licence = random.Random(2), {}, {}
        for part in HOW_MANY:
            info = json.loads(fetch(f"metadata/{part}_clips_info_FSD50K.json"))
            for row in csv.DictReader(io.StringIO(fetch(f"labels/{part}.csv").decode())):
                key = (part, row["fname"])
                labels[key], licence[key] = set(row["labels"].split(",")), info[row["fname"]]["license"]
        free = {k for k, at in licence.items() if "zero" in at or "/by/" in at}
        chosen = [k for k in labels if "Doorbell" in labels[k]]
        for part, (like, others) in HOW_MANY.items():
            rest = [k for k in labels if k[0] == part and "Doorbell" not in labels[k] and k in free]
            chance.shuffle(rest)
            chosen += [k for k in rest if labels[k] & LIKE_IT][:like] + [k for k in rest if not labels[k] & LIKE_IT][:others]
        listed.write_text(json.dumps({f"{p}_{n}": {"bell": "Doorbell" in labels[p, n], "free": (p, n) in free} for p, n in chosen}))
    every = json.loads(listed.read_text())

    def get(key: str):
        file = folder / f"{key}.wav"
        if not file.exists():
            part = file.with_suffix(".part")
            part.write_bytes(fetch(f"clips/{key.replace('_', '/', 1)}.wav"))
            part.replace(file)

    with ThreadPoolExecutor(16) as pool:
        list(pool.map(get, every))
    return every


def load(file: Path, seconds: int) -> np.ndarray:
    x, rate = soundfile.read(file, dtype="float32", always_2d=True)
    by = int(np.gcd(rate, RATE))
    return signal.resample_poly(x.mean(1)[:rate * seconds], RATE // by, rate // by).astype(np.float32)


# ---------- as it is heard in a room ----------
def from_afar(x: np.ndarray, chance) -> np.ndarray:
    """As if from another room: echoing and dull."""
    long = chance.uniform(0.3, 0.8)
    n = int(long * RATE)
    echo = chance.standard_normal(n) * np.exp(-6.9 * np.arange(n) / RATE / long)
    wet = chance.uniform(0.4, 0.9)
    echo *= wet / np.sqrt((echo ** 2).sum())
    echo[0] += 1 - wet
    dull = signal.butter(2, chance.uniform(2200, 6500) / (RATE / 2), output="sos")
    return signal.sosfilt(dull, signal.fftconvolve(x, echo)[:len(x) + n // 2]).astype(np.float32)


def hiss(n: int, chance) -> np.ndarray:
    f = np.fft.rfft(chance.standard_normal(n))
    y = np.fft.irfft(f / np.sqrt(np.maximum(np.arange(len(f)), 20.0)), n)
    return (y / y.std()).astype(np.float32)


def over(x: np.ndarray, noise: np.ndarray, db: float) -> np.ndarray:
    """x this much louder than the noise, by its loudest half second."""
    so_far = np.r_[0, np.cumsum(x.astype(np.float64) ** 2)]
    loudest = max(float(np.sqrt((so_far[RATE // 2:] - so_far[:-(RATE // 2)]).max() / (RATE // 2))), 1e-7)
    return x / loudest * 10 ** (db / 20) + noise


# ---------- learning ----------
def plain(folder: Path) -> doorbell.Doorbell:
    """The model with nothing of ours on it: look() gives what it makes of the 527 kinds as it is."""
    d = doorbell.Doorbell.__new__(doorbell.Doorbell)
    d._model, d._mean, d._spread, d._w, d._b = doorbell.session(folder), 0.0, 1.0, np.zeros(527, np.float32), 0.0
    return d


def looks(job) -> tuple[list[np.ndarray], bool]:
    """What the model makes of one recording, close by and from other rooms, where it is loud."""
    folder, key, bell = job
    chance, model = np.random.default_rng(zlib.crc32(key.encode())), plain(folder)
    x, out = load(folder / f"{key}.wav", 8), []
    if len(x) < 800 or np.abs(x).max() < 1e-4:
        return out, bell
    for way in range(8 if bell else 2):
        y = np.r_[np.zeros(3 * RATE // 2), from_afar(x, chance) if way else x, np.zeros(RATE)].astype(np.float32)
        y = over(y, hiss(len(y), chance), chance.uniform(3, 25) if way else 30)
        at = np.arange(0, max(1, len(y) - WINDOW + 1), RATE // 2)
        loud = np.array([np.sqrt((y[i:i + WINDOW] ** 2).mean()) for i in at])
        at = at[loud > 0.5 * loud.max()]
        for i in at[:10] if bell else chance.permutation(at)[:3]:
            out.append(model.look(y[i:i + WINDOW]))
    return out, bell


def train(folder: Path, every: dict):
    from sklearn.linear_model import LogisticRegression

    with ProcessPoolExecutor() as pool:
        got = list(pool.map(looks, [(folder, k, v["bell"]) for k, v in every.items() if k.startswith("dev") and v["free"]], chunksize=8))
    x = np.array([v for found, _ in got for v in found])
    y = np.array([bell for found, bell in got for _ in found])
    mean, spread = x.mean(0), x.std(0)
    print(f"learning from {len(x)} looks, {y.sum()} of them at a doorbell")
    line = LogisticRegression(alpha=100, max_iter=500, class_weight={0: 1, 1: 3}).fit((x - mean) / spread, y)
    np.savez(doorbell.WEIGHTS, mean=mean.astype(np.float32), spread=spread.astype(np.float32), w=line.coef_[0].astype(np.float32), b=np.float32(line.intercept_[0] - SURE_FROM))


# ---------- how well it does ----------
class Watched:
    """A Doorbell that remembers its looks."""
    def __init__(self, folder):
        self.bell, self.looks = doorbell.Doorbell(folder), []

    def look(self, audio):
        self.looks.append(self.bell.look(audio))
        return self.looks[-1]

    def sure(self, look):
        return self.bell.sure(look)


def listen(folder: Path, x: np.ndarray, taught=()) -> tuple[int, list]:
    """How often he says there is a doorbell in it, and his looks at it."""
    told, bell = [], Watched(folder)
    ears = room_ears.Listener(bell, None, lambda: 60.0, lambda what, look: told.append(what))
    ears.known = lambda look: float(max((doorbell.alike(look, t) for t in taught), default=0) >= room_ears.SAME_BELL)
    x = np.clip(x, -32768, 32767).astype(np.int16)
    for i in range(0, len(x) - room_ears.FRAME + 1, room_ears.FRAME):
        ears.hear(x[i:i + room_ears.FRAME])
    return len(told), bell.looks


def a_bell(job) -> tuple[bool, list[bool], bool | None]:
    """Heard close by, heard from three other rooms, and heard from the third once taught from the other two."""
    folder, key = job
    chance, x = np.random.default_rng(zlib.crc32(key.encode()) + 1), load(folder / f"{key}.wav", 8)
    x, sounds = np.r_[np.zeros(3 * RATE // 2), x, np.zeros(2 * RATE)], []
    for way in range(4):
        y = from_afar(x, chance) if way else x
        sounds.append(over(y, hiss(len(y), chance), chance.uniform(5, 20) if way else 25) * 60)
    got = [listen(folder, s) for s in sounds]
    model = doorbell.Doorbell(folder)
    taught = [max(found, key=model.sure) for _, found in got[1:3] if found]
    return got[0][0] > 0, [n > 0 for n, _ in got[1:]], listen(folder, sounds[3], taught)[0] > 0 if len(taught) == 2 else None


def another(job) -> tuple[str, float, int]:
    folder, file = job
    x = load(file, 600)
    x = np.r_[np.zeros(RATE // 2), np.clip(x / max(1e-5, float(np.sqrt((x ** 2).mean()))) * 900, -20000, 20000), np.zeros(RATE // 2)]
    return str(file), len(x) / RATE, listen(folder, x + hiss(len(x), np.random.default_rng(0)) * 40)[0]


def measure(folder: Path, every: dict, others: list[Path]):
    with ProcessPoolExecutor() as pool:
        bells = list(pool.map(a_bell, [(folder, k) for k, v in every.items() if v["bell"] and k.startswith("eval")]))
        print(f"{len(bells)} doorbells: heard {np.mean([b[0] for b in bells]):.0%} close by, {np.mean([w for b in bells for w in b[1]]):.0%} from another room, "
              f"{np.mean([b[2] for b in bells if b[2] is not None]):.0%} once taught")
        for other in others:
            got = list(pool.map(another, [(folder, f) for f in sorted([*other.rglob("*.wav"), *other.rglob("*.flac")])], chunksize=8))
            wrong = [name for name, _, n in got if n]
            print(f"{other}: {len(wrong)} of {len(got)} taken for one, in {sum(s for _, s, _ in got) / 60:.0f} minutes", *wrong[:20], sep="\n    ")


if __name__ == "__main__":
    ask = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ask.add_argument("folder", type=Path)
    ask.add_argument("--measure", type=Path, nargs="*")
    a = ask.parse_args()
    a.folder.mkdir(parents=True, exist_ok=True)
    doorbell.fetch(a.folder)
    found = recordings(a.folder)
    if a.measure is None:
        train(a.folder, found)
    measure(a.folder, found, a.measure or [])
