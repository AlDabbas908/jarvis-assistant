"""Does Jarvis hear the beat of what is playing? For a Windows PC; it never starts or changes any music.

    python tests/live_music_pulse.py            what Spotify plays now, for 20 seconds
    python tests/live_music_pulse.py --quiet    a drum of its own, too soft to hear, at 120 beats a minute
    ... --save events.json                      keep the numbers (bass, treble, beat), never the sound
"""
import json
import os
import sys
import threading
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jarvis.hud import EventBus  # noqa: E402
from jarvis.music_pulse import RATE, MusicPulse, output_lag, spotify  # noqa: E402


def soft_drum():
    import sounddevice as sd

    t = np.arange(int(RATE * 0.5)) / RATE
    beat = (0.003 * np.sin(2 * np.pi * 55 * t) * np.exp(-t * 14)).astype(np.float32)
    sd.play(np.tile(beat, 60), RATE)


def main():
    quiet, seconds = "--quiet" in sys.argv, 20
    pid = os.getpid() if quiet else spotify()
    print("Windows", sys.getwindowsversion().build, "| process", pid, "| speaker lag", output_lag())
    if not pid:
        return print("Spotify isn't running.")
    if quiet:
        soft_drum()
    bus, events = EventBus(), []
    page = bus.subscribe()
    pulse = MusicPulse(bus, find=lambda: pid)
    threading.Thread(target=pulse.run, daemon=True).start()
    start, used = time.time(), time.process_time()
    while time.time() - start < seconds:
        time.sleep(0.05)
        while not page.empty():
            e = page.get_nowait()
            events.append({"t": round(e["time"] - start, 3), **{k: e[k] for k in ("bass", "treble", "beat")}})
    used = (time.process_time() - used) / seconds
    pulse.stop.set()
    time.sleep(0.3)
    beats = [e["t"] for e in events if e["beat"]]
    print(f"{len(events)} moments, {len(beats)} beats, {used:.1%} of one core")
    if len(beats) > 4:
        gap = float(np.median(np.diff(beats)))
        print(f"about {60 / gap:.0f} a minute; gaps {np.round(np.diff(beats)[:16], 2).tolist()}")
        print("bass, first 40:", [e["bass"] for e in events[:40]])
    if "--save" in sys.argv:
        Path(sys.argv[sys.argv.index("--save") + 1]).write_text(json.dumps(events))


if __name__ == "__main__":
    main()
