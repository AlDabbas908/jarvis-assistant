"""Opens each microphone and each speaker of this computer the way he does once it is chosen (jarvis/sound_devices.py). Nothing is heard: only silence is played,
and of the microphones only the number of frames is counted.

    python tests/live_sound_devices.py
"""
import sys
import time
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402
import sounddevice as sd  # noqa: E402

from jarvis.sound_devices import HIS  # noqa: E402
from jarvis.voice_in import Microphone  # noqa: E402
from jarvis.voice_out import PLAYING, output_device  # noqa: E402


def main():
    voice, wrong = {"microphone": "", "speaker": ""}, 0

    def check(what, good):
        nonlocal wrong
        wrong += not good
        print(("ok    " if good else "WRONG ") + what)
    HIS.follow(types.SimpleNamespace(voice=voice, raw={}))
    check("nothing has changed since the list was read", not HIS.behind)
    mic = HIS.mic = Microphone()
    for name in ["", *(n for n in HIS.connected("mic") if "hands-free" not in n.lower())]:  # that would switch a headset over to its telephone sound
        voice["microphone"] = name
        HIS.chosen()
        began = time.perf_counter()
        HIS.look()
        took = time.perf_counter() - began
        mic.flush()
        time.sleep(1)
        check(f"microphone {name or '(the usual)'}: {mic._q.qsize()} frames in a second, {took:.2f} s to go over", mic.on == name and 9 <= mic._q.qsize() <= 15)
    for name in ["", *(n for n in HIS.connected("voice") if "hands-free" not in n.lower())]:
        voice["speaker"] = name
        with PLAYING, sd.OutputStream(samplerate=24000, channels=1, dtype="float32", latency="low", device=output_device(sd)) as out:
            began = time.perf_counter()
            for _ in range(20):
                out.write(np.zeros((1200, 1), np.float32))
            took = time.perf_counter() - began
        check(f"speaker {name or '(the usual)'}: a second of silence took {took:.2f} s", HIS.using["voice"] == name and .6 < took < 1.4)  # none at all: it isn't played
    HIS._read_at = "something else"  # as after a device has come
    check("the list is read again, and he goes on hearing", HIS.look() and not HIS.behind and mic._stream is not None)
    mic.flush()
    time.sleep(1)
    check(f"{mic._q.qsize()} frames in the second after", mic._q.qsize() >= 9)
    mic.close()
    sys.exit(bool(wrong))


if __name__ == "__main__":
    main()
