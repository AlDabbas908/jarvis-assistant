"""python tests/measure_rewind.py. An hour at Mac cadence, without touching a screen or account.

Use two already drawn screens so drawing doesn't count. Copy the RGBX buffer as the Mac adapter does.
The changing case alternates two noisy pictures, deliberately forcing compression and eviction every time.
"""
import resource
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import psutil
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jarvis.rewind import KEEP, MAC_EVERY, Rewind


def measure():
    process = psutil.Process()
    width, height = 1440, 900
    rng = np.random.default_rng(281)
    samples = [rng.bytes(width * height * 4) for _ in range(2)]
    for changing in (False, True):
        def see():
            frame = Image.frombytes("RGB", (width, height), samples[i % 2 if changing else 0], "raw", "RGBX")
            return frame, "Meadow"

        eyes = SimpleNamespace(see=see, permit=lambda: "", session=lambda: "")
        r = Rewind(eyes, clock=lambda: i * MAC_EVERY, mac=True, windows=False)
        r.begin = lambda: None
        i = 0
        r.turn(True)
        baseline = process.memory_info().rss
        most = 0
        start = time.process_time()
        for i in range(KEEP // MAC_EVERY):
            r.look()
            most = max(most, process.memory_info().rss)
        cpu = time.process_time() - start
        count = len(r.hour.now())
        size = sum(len(f.data) for f in r.hour.now())
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == "darwin" else 1024)
        print(f"{'Changing' if changing else 'Unchanged'}: {i+1} samples, {count} kept, {size/1e6:.1f} MB of JPEGs, "
              f"{cpu:.2f} CPU seconds ({cpu/KEEP:.3%} of one core), "
              f"{(most-baseline)/1e6:.1f} MB sampled RSS growth, {peak/1e6:.1f} MB whole process high water")
        r.close()


if __name__ == "__main__":
    measure()
