"""Reads what is said in real videos, as "where does he explain torque?" does, and prints how it starts. With a question it asks a model too.

    python tests/live_ask_video.py https://www.youtube.com/watch?v=... ["where does he explain torque?"]

It opens the page in the hidden Chrome, signed in to nothing. No window is touched and nothing is played."""
import sys
import tempfile
import time
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jarvis.ask_video import make_ask_video, understand
from jarvis.config import load_config
from jarvis.own_chrome import OwnChrome
from jarvis.page_look import Looker, Trouble


def main(url: str, question: str = ""):
    cfg = load_config()
    services = types.SimpleNamespace(ask_fn=lambda *a, **k: None)
    if question:
        from jarvis.brain import Brain

        services = Brain(cfg).services
    it = make_ask_video(cfg, services)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        it.words.looker = Looker(OwnChrome(Path(folder) / "chrome"))
        began = time.time()
        try:
            v = it.read(url)
        except Trouble as e:
            return print(f"No words: {e.why}, after {time.time() - began:.1f} s")
        print(f"{v.title} by {v.by}: {len(v.lines)} lines, the last at {v.lines[-1][0]:.0f} of {v.length:.0f} s, {'made by a machine' if v.by_machine else 'written'}, in {time.time() - began:.1f} s")
        print("\n".join(f"  {at:6.0f}  {text}" for at, text in v.lines[:8]))
        if question:
            began, ask = time.time(), understand(f"{question.rstrip('?')} in this video?") or understand(question)
            ask.said = f"{question} {url}"
            it._jump = lambda *a: True  # nothing is moved
            print(f"\n{it.answer(ask)}\n{(it.card or {}).get('text', '')}\n({time.time() - began:.1f} s)")


if __name__ == "__main__":
    main(*sys.argv[1:3])
