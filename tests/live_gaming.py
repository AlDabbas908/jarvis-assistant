"""Check game mode on a real Windows PC: python tests/live_gaming.py [window] [song] [speech]

window: fills the screen with a black window for about 8 seconds and checks it is noticed as a game, and
        that game mode ends when it closes. song: says what is playing. speech: moves speech recognition
        off the graphics card and back, timing it and showing the card's memory. No model is called.
"""
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import numpy as np

from jarvis import games, nowplaying
from jarvis.gaming import GameMode

WINDOW = ("import tkinter as t; r=t.Tk(); r.title('Test Game'); r.configure(bg='black', cursor='none');"
          "r.attributes('-fullscreen', True, '-topmost', True); r.after(200, r.focus_force); r.after(8000, r.destroy); r.mainloop()")


def window():
    exe = Path(getattr(sys, "_base_executable", sys.executable)).name
    g = GameMode(extra=[exe])
    g.watch(lambda game: print(f"  {time.perf_counter() - began:.1f} s: {game}"))
    began = time.perf_counter()
    child = subprocess.Popen([sys.executable, "-c", WINDOW])
    print("in front without being told it is a game:", games.front())
    while child.poll() is None:
        g.check()
        time.sleep(1)
    time.sleep(0.5)
    g.check()
    print("window: ended properly" if g.playing is None else f"window: STILL ON ({g.playing})")


def song():
    began = time.perf_counter()
    raw = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", nowplaying._SCRIPT],
                         capture_output=True, text=True, encoding="utf-8", errors="replace")
    print(f"media controls ({time.perf_counter() - began:.1f} s): {raw.stdout.strip()} {raw.stderr.strip()[:300]}")
    print("he would say:", nowplaying.say(nowplaying.now_playing()))


def memory() -> str:
    try:
        return subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader"],
                              capture_output=True, text=True).stdout.strip()
    except OSError:
        return "?"


def speech():
    from jarvis.voice_in import Transcriber

    print("card memory before:", memory())
    t = Transcriber("small.en", "auto")
    rng = np.random.default_rng(1)
    clip = (rng.normal(0, 0.05, 16000 * 4)).astype(np.float32)  # noise: only the time matters

    def timed(label):
        t.model.transcribe(clip, beam_size=1, vad_filter=False)[0].__iter__()
        times = []
        for _ in range(3):
            s = time.perf_counter()
            list(t.model.transcribe(clip, beam_size=1, vad_filter=False, temperature=0.0, max_new_tokens=20)[0])
            times.append(time.perf_counter() - s)
        print(f"{label}: {t.model.model.device}, {sorted(times)[1]:.2f} s for a 4 s clip, card memory {memory()}")
    timed("normal")
    for off in (True, False):
        s = time.perf_counter()
        t.off_gpu(off)
        print(f"  moved in {time.perf_counter() - s:.1f} s")
        timed("during a game" if off else "afterwards")


if __name__ == "__main__":
    print("game running now:", games.running_game(), "| in front:", games.front())
    for part in sys.argv[1:] or ("window", "song", "speech"):
        print(f"--- {part}")
        {"window": window, "song": song, "speech": speech}[part]()
