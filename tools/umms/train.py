"""Makes jarvis/umms.npz, by which Jarvis hears "um" and "uh" when somebody practises a talk (jarvis/umms.py).

    pip install torch numpy
    python tools/umms/train.py <a folder for the recordings>          2 GB to download, and about an hour
    python tools/umms/train.py <the folder> --measure <recordings>    how well it does

It learns from the AMI Meeting Corpus (groups.inf.ed.ac.uk/ami/corpus, CC BY 4.0): people talking in meetings, with every word written
down by hand, the umms too, and when each was said. Nothing of Jarvis's users is in it.

--measure takes a folder with 16 kHz .wav files and, beside each, a .json with [[from, to], ...]: when each umm in it is, in seconds.
"""
from __future__ import annotations

import argparse
import io
import json
import re
import sys
import time
import urllib.request
import wave
import xml.etree.ElementTree as ET
import zipfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from jarvis import umms  # noqa: E402

AMI = "https://groups.inf.ed.ac.uk/ami/"
WORDS = AMI + "AMICorpusAnnotations/ami_public_manual_1.6.2.zip"
# One meeting of each group, so that there are as many different people as there can be.
MEETINGS = [f"ES20{i:02}b" for i in range(2, 17)] + [f"IS10{i:02}b" for i in range(10)] + [f"TS30{i:02}b" for i in range(3, 13)] + [
    "EN2001a", "EN2002a", "EN2003a", "EN2004a", "EN2005a", "EN2006a", "EN2009b", "IB4001", "IB4003", "IB4010", "IN1001", "IN1005", "IN1009", "IN1013"]
UMM = re.compile(r"um|uh|er|erm")
NEARLY = re.compile(r"m|mm|hmm|hm|mm-hmm|uh-huh|ah|eh|u")  # neither one nor the other: not learnt from
NO, YES, SKIP = 0, 1, 2
LONG = 800                # hundredths of a second it sees at once
WIDE, APART = 96, (1, 2, 4, 8, 1)


def fetch(url: str) -> bytes:
    for wait in (5, 15, 30, 60, None):
        try:
            with urllib.request.urlopen(url, timeout=120) as r:
                return r.read()
        except OSError:
            if wait is None:
                raise
            time.sleep(wait)


def prepare(job: tuple[str, Path]) -> str:
    """One meeting, as bands and where the umms are."""
    name, folder = job
    file = folder / f"{name}.npz"
    if file.exists():
        return f"{name}: there"
    with wave.open(io.BytesIO(fetch(f"{AMI}AMICorpusMirror/amicorpus/{name}/audio/{name}.Mix-Headset.wav"))) as w:
        sound = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    mel = umms.bands(sound).astype(np.float16)
    what = np.zeros(len(mel), np.int8)
    for words in (folder / "words").glob(f"{name}.*.words.xml"):
        for w in ET.parse(words).getroot():
            if not w.get("starttime") or not w.get("endtime") or w.get("punc") == "true":
                continue
            a, b, said = int(float(w.get("starttime")) * 100), int(float(w.get("endtime")) * 100) + 1, (w.text or "").strip().lower()
            if UMM.fullmatch(said) and b - a <= 150:
                what[a:b] = np.maximum(what[a:b], YES)
            elif UMM.fullmatch(said) or NEARLY.fullmatch(said) or w.tag != "w":  # laughter and the like
                what[a:b] = SKIP
    np.savez(file, mel=mel, what=what)
    return f"{name}: {len(mel) / 6000:.0f} minutes"


def network():
    from torch import nn

    class Block(nn.Module):
        def __init__(self, apart):
            super().__init__()
            self.near, self.steady = nn.Conv1d(WIDE, WIDE, 5, padding=2 * apart, dilation=apart, groups=WIDE), nn.BatchNorm1d(WIDE)
            self.up, self.down, self.steady2, self.drop = nn.Conv1d(WIDE, 2 * WIDE, 1), nn.Conv1d(2 * WIDE, WIDE, 1), nn.BatchNorm1d(WIDE), nn.Dropout(0.1)

        def forward(self, x):
            return x + self.drop(self.steady2(self.down(self.up(self.steady(self.near(x))).relu())))

    class Umms(nn.Module):
        def __init__(self):
            super().__init__()
            self.first, self.steady = nn.Conv1d(40, WIDE, 5, stride=2, padding=2), nn.BatchNorm1d(WIDE)
            self.blocks, self.last = nn.Sequential(*[Block(a) for a in APART]), nn.Conv1d(WIDE, 1, 1)

        def forward(self, x):  # (pieces, time, 40) to (pieces, time / 2)
            return self.last(self.blocks(self.steady(self.first(x.transpose(1, 2))).relu()))[:, 0]
    return Umms()


def pieces(meetings: list, rng, n: int):
    """n pieces of 8 seconds, most with an umm in them, each made to sound like another room and another microphone."""
    import torch

    x, y = np.empty((n, LONG, 40), np.float32), np.empty((n, LONG // 2), np.int8)
    umms_in, long = (np.array(v, float) / sum(v) for v in ([len(m[2]) for m in meetings], [len(m[0]) for m in meetings]))
    for i in range(n):
        with_one = rng.random() < 0.6
        mel, what, where = meetings[rng.choice(len(meetings), p=umms_in if with_one else long)]
        at = int(rng.choice(where)) - rng.integers(50, LONG - 50) if with_one else rng.integers(0, len(mel) - LONG)
        at = int(np.clip(at, 0, len(mel) - LONG))
        f = mel[at:at + LONG].astype(np.float32) + np.cumsum(rng.normal(0, 0.05, 40)).astype(np.float32)
        if rng.random() < 0.5:  # a noise underneath
            f = np.log10(10 ** f + 10 ** (f.max() - rng.uniform(2.5, 5.5) + rng.normal(0, 0.2, f.shape) + np.linspace(0, -rng.uniform(0, 2), 40)))
        if rng.random() < 0.3:  # a few bands gone
            wide = rng.integers(2, 8)
            first = rng.integers(0, 40 - wide)
            f[:, first:first + wide] = f[:, first:first + wide].mean()
        x[i], y[i] = umms.level(f), what[at:at + LONG:2]
    return torch.from_numpy(x), torch.from_numpy(y)


def train(folder: Path, steps: int):
    import torch
    from torch.nn.functional import binary_cross_entropy_with_logits as wrong

    torch.manual_seed(0)
    rng, meetings = np.random.default_rng(0), []
    for file in sorted(folder.glob("*.npz")):
        with np.load(file) as z:
            meetings.append((z["mel"], z["what"], np.flatnonzero(z["what"] == YES)))
    net = network()
    print(f"{len(meetings)} meetings, {sum(len(m[0]) for m in meetings) / 360_000:.1f} hours, {sum(p.numel() for p in net.parameters())} numbers")
    learn = torch.optim.AdamW(net.parameters(), weight_decay=1e-2)
    pace, off = torch.optim.lr_scheduler.OneCycleLR(learn, 4e-3, total_steps=steps), 0.0
    for step in range(1, steps + 1):
        x, y = pieces(meetings, rng, 48)
        count = (y != SKIP).float()
        loss = (wrong(net(x), (y == YES).float(), reduction="none", pos_weight=torch.tensor(1.5)) * count).sum() / count.sum()
        learn.zero_grad()
        loss.backward()
        learn.step()
        pace.step()
        off += loss.item()
        if step % 100 == 0:
            print(f"{step} of {steps}: {off / 100:.4f}", flush=True)
            off = 0.0
    return net.eval()


def save(net, file: Path):
    """As jarvis/umms.py wants it, with what steadied the training worked into the numbers beside it."""
    def plain(conv, steady=None):
        w, b = conv.weight.detach().numpy(), conv.bias.detach().numpy()
        if steady is None:
            return w, b
        by = (steady.weight / (steady.running_var + steady.eps).sqrt()).detach().numpy()
        return w * by[:, None, None], (b - steady.running_mean.numpy()) * by + steady.bias.detach().numpy()
    out = {"apart": np.array(APART)}
    out["in_w"], out["in_b"] = plain(net.first, net.steady)
    for i, block in enumerate(net.blocks):
        for name, (w, b) in (("near", plain(block.near, block.steady)), ("up", plain(block.up)), ("down", plain(block.down, block.steady2))):
            out[f"{i}_{name}_w"], out[f"{i}_{name}_b"] = w[:, 0] if name == "near" else w[:, :, 0], b
    w, b = plain(net.last)
    out["out_w"], out["out_b"] = w[0, :, 0], b
    np.savez_compressed(file, **{k: v.astype(np.float16) for k, v in out.items()})


def measure(folder: Path):
    net, there, found, right = umms.Net(), 0, 0, 0
    for file in sorted(folder.glob("*.wav")):
        with wave.open(str(file)) as w:
            sound = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
        real, heard = json.loads(file.with_suffix(".json").read_text()), []
        for at in range(0, len(sound), 28 * umms.RATE):  # as long as the pieces of a talk are
            heard += [(a + at / umms.RATE, b + at / umms.RATE) for a, b in umms.places(net(umms.level(umms.bands(sound[at:at + 28 * umms.RATE]))))]
        left = list(heard)
        for a, b in real:
            one = next((h for h in left if h[0] < b + 0.25 and h[1] > a - 0.25), None)
            if one:
                left.remove(one)
                right += 1
        there, found = there + len(real), found + len(heard)
        print(f"{file.stem}: {len(real)} there, he counts {len(heard)}")
    print(f"heard {right} of {there} ({right / max(1, there):.0%}). Of the {found} he counted, {right / max(1, found):.0%} were one")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("folder", type=Path)
    p.add_argument("--steps", type=int, default=2600)
    p.add_argument("--measure", type=Path)
    a = p.parse_args()
    if a.measure:
        return measure(a.measure)
    (a.folder / "words").mkdir(parents=True, exist_ok=True)
    if not any((a.folder / "words").iterdir()):
        with zipfile.ZipFile(io.BytesIO(fetch(WORDS))) as z:
            for name in z.namelist():
                if re.fullmatch(r"words/[\w.]+\.words\.xml", name):
                    (a.folder / name).write_bytes(z.read(name))
    with ProcessPoolExecutor(2) as two:  # more at once, and the site refuses
        for line in two.map(prepare, [(m, a.folder) for m in MEETINGS]):
            print(line, flush=True)
    save(train(a.folder, a.steps), umms.WEIGHTS)


if __name__ == "__main__":
    main()
