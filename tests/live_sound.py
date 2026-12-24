"""Moves this PC's sound to each connected device in turn and back, with a very quiet tone, and checks Windows agrees.

    python tests/live_sound.py            only looks: what is connected, in use and playing
    python tests/live_sound.py --move     moves it too (a few seconds; not while something is playing)

It needs no settings: the devices are the ones connected.
"""
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

TONE = """
import sys; sys.path.insert(0, {root!r})
import numpy as np, sounddevice as sd
from jarvis.voice_out import output_device
input()
tone = (np.sin(np.arange(24000 * 2) * 2 * np.pi * 220 / 24000) * 0.01).astype("float32").reshape(-1, 1)
while True:
    print("on", flush=True)
    with sd.OutputStream(samplerate=24000, channels=1, dtype="float32", latency="low", device=output_device(sd)) as out:
        out.write(tone)
    if input() == "stop": break
"""


def main():
    from jarvis.actions.sound import QUIET, Sound, WindowsSound
    from jarvis.games import running_game

    w = WindowsSound()
    started = time.time()
    outputs, home = w.outputs(), w.current()
    print(f"asked Windows in {time.time() - started:.2f} s")
    for o in outputs:
        print(("in use  " if o.id == home else "        ") + o.name)
    playing, game = w.others_playing(), running_game()
    print(f"playing: {playing}, game: {game}, programs with sound: {[round(v, 2) for v in w.volumes().values()]}")
    if "--move" not in sys.argv:
        return
    if playing or game:
        sys.exit("Something is playing, so nothing was moved.")
    ok = True

    def check(what, good):
        nonlocal ok
        ok &= bool(good)
        print(("ok    " if good else "WRONG ") + what)
    # Started before any move, as Jarvis is: his voice has to follow without a restart.
    voice = subprocess.Popen([sys.executable, "-c", TONE.format(root=str(Path(__file__).resolve().parent.parent))],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        for o in [o for o in outputs if o.id != home] + [o for o in outputs if o.id == home]:
            started = time.time()
            w.switch(o.id)
            took = time.time() - started
            voice.stdin.write("\n"); voice.stdin.flush(); voice.stdout.readline()
            time.sleep(1.0)
            check(f"{o.name}: moved in {took:.2f} s, and a program already running is heard there", w.others_playing())
        s = Sound(w, speakers=[next(o.name for o in outputs if o.id == home)], game=lambda: None)
        voice.stdin.write("\n"); voice.stdin.flush(); voice.stdout.readline()
        time.sleep(0.7)
        before = w.volumes()
        s.quieten()
        down = w.volumes()
        s.restore()
        check("other programs turned down", down and all(abs(down[k] - v * QUIET) < 0.02 for k, v in before.items() if k in down))
        check("and back up", all(abs(v - before[k]) < 0.02 for k, v in w.volumes().items() if k in before))
    finally:
        w.switch(home)
        voice.kill()
        check("back where it was", w.current() == home)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
