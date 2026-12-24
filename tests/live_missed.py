"""Does Jarvis hear what this PC plays, and find the line that was missed? For a Windows PC. It never starts a film, and nothing is recorded or kept.

    python tests/live_missed.py --quiet    a tone of its own, too soft to hear: is the PC's sound there at all, and cut out while he talks?
    python tests/live_missed.py            what is playing now, for 30 seconds, then the last line of it. Have a video with someone talking on
"""
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jarvis.config import load_config  # noqa: E402
from jarvis.conversation import shown  # noqa: E402
from jarvis.missed import RATE, Missed  # noqa: E402


def main():
    quiet, talking = "--quiet" in sys.argv, [False]
    missed = Missed(user="sir", talking=lambda: talking[0])
    print("Windows", sys.getwindowsversion().build)
    used = time.process_time()
    print(missed.start())
    if not missed.on:
        return
    if quiet:
        import sounddevice as sd

        sd.play((0.003 * np.sin(2 * np.pi * 440 * np.arange(RATE * 6) / RATE)).astype(np.float32), RATE)
        time.sleep(3)
        talking[0] = True
        time.sleep(3.5)
        now = time.time()
        first, second = (missed.minute.take(now - a, now - b) for a, b in ((5.5, 4), (2, 1)))
        pitch = np.argmax(np.abs(np.fft.rfft(first))) * RATE / max(1, len(first)) if len(first) else 0
        print(f"tone heard: loudest {np.abs(first).max(initial=0):.4f} (0.003 at full volume), at {pitch:.0f} Hz (440); while he talks {np.abs(second).max(initial=0):.4f} (0)")
    else:
        from jarvis.voice_in import Transcriber

        v = load_config().voice
        missed.hear = Transcriber(v.get("whisper_model", "small.en"), v.get("whisper_device", "cpu")).timed
        used = time.process_time()
        time.sleep(30)
        print(f"{(time.process_time() - used) / 30:.1%} of one core while listening")
        for said in ("what did he just say?", "before that", "what did they say in the last 30 seconds?"):
            began = time.time()
            print(f"{said}  {shown(missed.handle(said, fresh=True))}  ({time.time() - began:.1f} s)")
    print(missed.stop(), "| kept:", missed.minute.held())


if __name__ == "__main__":
    main()
