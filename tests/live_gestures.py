"""Hand gestures on a real computer: run the camera program and print what it makes of what it sees.

    python tests/live_gestures.py                  the webcam, for 30 seconds: wave, then hold up a palm. ASK WHOEVER IS THERE FIRST
    python tests/live_gestures.py --camera OBS     one camera by name. OBS's virtual one shows no one, so it tries out the rest
    python tests/live_gestures.py --file a.mp4     a video instead, with no camera
    python tests/live_gestures.py --list           only the names of the cameras. None is opened

Nothing it sees is kept. Jarvis isn't touched and nothing is paused or dismissed.
"""
import argparse
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from jarvis import calls  # noqa: E402

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--camera", default="")
    parser.add_argument("--file", default="")
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--seconds", type=float, default=30)
    parser.add_argument("--models", default=str(ROOT / "voices" / "hands"))
    a = parser.parse_args()
    if a.list:
        from jarvis.hands.camera import cameras

        for address, name in cameras():
            print(name)
        sys.exit()
    import psutil

    print("on a call:", calls.on_a_call())
    args = [sys.executable, "-m", "jarvis.hands.camera", "--models", a.models]
    args += ["--camera", a.camera] if a.camera else []
    args += ["--file", a.file] if a.file else []
    p = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8", cwd=ROOT)
    began, last = time.time(), {}

    def measure():
        try:
            while True:
                q = psutil.Process(p.pid)
                last.update(cpu=sum(q.cpu_times()[:2]) + sum(sum(c.cpu_times()[:2]) for c in q.children()), mb=max([q, *q.children()], key=lambda x: x.memory_info().rss).memory_info().rss >> 20)
                time.sleep(0.2)
        except psutil.Error:
            pass
    threading.Thread(target=measure, daemon=True).start()
    if not a.file:
        threading.Timer(a.seconds, p.stdin.close).start()  # as when Jarvis goes
    for line in p.stdout:
        if '"alive"' not in line:
            print(f"{time.time() - began:5.1f} s  {line.strip()}")
    p.wait()
    print(f"left with {p.returncode} after {time.time() - began:.1f} s, using {last.get('cpu', 0):.1f} s of processor and {last.get('mb', 0)} MB")
