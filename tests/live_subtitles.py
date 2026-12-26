"""How far behind the speech do the live subtitles run (jarvis/subtitle_ears.py), with the real model on this computer? Silent, and nothing is shown.

    python tests/live_subtitles.py talk.wav [film.mp4 ...] [--model=large|medium|small] [--from=1 --for=60] [--noise=0.05] [--words]

Each recording is "played" at its own speed into the part that listens, as if it came from this PC, and the lines are timed:
  first words    from the moment somebody begins to speak until the first words of it can be read
  settled        from the last sound of a line until the line stands as it will stay
  behind         how old the newest word on the screen is, on average, while somebody speaks
  changed        words that were shown and then changed, of all that were shown
"""
import difflib
import re
import sys
import threading
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jarvis import subtitle_ears as ears  # noqa: E402


class Played:
    """A recording that is handed over as Windows does the PC's sound: what was played since the last time."""

    def __init__(self, sound):
        self.sound, self.at, self.since = sound, 0, None

    def read(self):
        now = time.monotonic()
        self.since = self.since or now
        until = min(len(self.sound), int((now - self.since) * ears.RATE))
        got, self.at = self.sound[self.at:until], until
        return got

    @property
    def over(self):
        return self.at >= len(self.sound)


def play(sound, model, language=""):
    """[(seconds into the recording, what the listening part told)], and the Lines."""
    told, stop, lock = [], threading.Event(), threading.Lock()
    lines, played = ears.Lines(ears.Voices()), Played(np.concatenate((sound, np.zeros(ears.RATE, np.float32))))
    threading.Thread(target=ears.listen, args=(played, ears.RATE, lines, lock, stop, lambda: False), daemon=True).start()

    def tell(**what):
        told.append((time.monotonic() - played.since, what))
    worker = threading.Thread(target=ears.work, args=(lines, ears.Translator(model, language), lock, stop, tell), daemon=True)
    worker.start()
    while not played.over:
        time.sleep(0.1)
    time.sleep(3)
    stop.set()
    worker.join(30)
    return told


def measure(told, sound):
    """The four numbers, by the times the lines really began and ended."""
    lines, first, settled, changed, shown = {}, [], [], 0, 0
    for at, m in told:
        lines.setdefault(m["line"], []).append((at, m))
    probabilities = ears.Voices()(sound[:len(sound) // ears.CHUNK * ears.CHUNK])
    speaking = probabilities >= 0.5
    fresh = []  # (when, how recent the newest sound on the screen is)
    for updates in lines.values():
        begins = None
        for at, m in updates:
            took_until = at - m["behind"]
            if m["text"]:
                fresh.append((at, took_until))
                begins = begins if begins is not None else at
        done = [(at, m) for at, m in updates if m["done"] and m["text"]]
        if done:
            settled.append(done[0][1]["behind"] + 0.2)  # a line keeps 0.2 s of the silence after it
            start = done[0][0] - done[0][1]["behind"] - done[0][1]["long"] + ears.LEAD
            first.append(begins - start)
        before = []
        for _, m in updates:
            words = re.findall(r"\w+", m["text"].lower())
            if words:
                same = sum(b.size for b in difflib.SequenceMatcher(None, before, words, False).get_matching_blocks())
                changed, shown, before = changed + len(before) - same, shown + len(words) - same, words
    old = []
    for i in np.flatnonzero(speaking)[::4]:
        now = i / ears.SECOND
        seen = [until for at, until in fresh if at <= now]
        if seen and now > 3:
            old.append(now - max(seen))
    middle = lambda x: f"{np.median(x):.1f} s (9 in 10 under {np.quantile(x, 0.9):.1f})" if len(x) else "none"
    return f"first words {middle(first)}, settled {middle(settled)}, behind {np.mean(old) if old else 0:.1f} s, changed {100 * changed / max(1, shown):.0f}%, {len(settled)} lines"


def decoded(file):
    import av

    with av.open(file) as f:
        to = av.AudioResampler(format="flt", layout="mono", rate=ears.RATE)
        return np.concatenate([x.to_ndarray()[0] for frame in f.decode(audio=0) for x in to.resample(frame)])


def main():

    options = dict(a[2:].partition("=")[::2] for a in sys.argv[1:] if a.startswith("--"))
    model, name, where = ears.load(options.get("model", "auto"), lambda **w: print(w))
    print(name, "on", where)
    for file in (a for a in sys.argv[1:] if not a.startswith("--")):
        begin = int(float(options.get("from", 0)) * ears.RATE)
        sound = decoded(file)[begin:begin + int(float(options.get("for", 60)) * ears.RATE)]
        if noise := float(options.get("noise", 0)):
            sound = sound + np.random.default_rng(1).normal(0, noise, len(sound)).astype(np.float32)
        told = play(sound, model)
        print(f"{Path(file).name}: {measure(told, sound)}, model {np.median([m['took'] for _, m in told]):.2f} s a time, busy {sum(m['took'] for _, m in told) / len(sound) * ears.RATE:.0%}")
        if "words" in options:
            for at, m in told:
                print(f"  {at:5.1f}  {'=' if m['done'] else ' '} {m['line']} {m['language']} {m['sure']:.2f} -{m['behind']:.1f}  {m['text']}")
    sys.stdout.flush()
    import os
    os._exit(0)


if __name__ == "__main__":
    main()
