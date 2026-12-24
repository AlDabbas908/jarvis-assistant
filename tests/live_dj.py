"""Try the music requests with the real Spotify app on a Windows PC, with a playlist made for the test.

    python tests/live_dj.py "my test playlist" [part ...]        parts: next shuffle queue add named similar (default: all but similar)

Spotify is silenced in Windows' mixer meanwhile, and paused afterwards. It adds the song that is on and one more to that playlist and one
song to the queue: take those out again yourself. "similar" replaces what is playing. Nothing is liked.
"""
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jarvis.actions.pc import WindowsPC  # noqa: E402
from jarvis.actions.runner import ActionRunner  # noqa: E402
from jarvis.actions.sound import WindowsSound  # noqa: E402
from jarvis.config import load_config  # noqa: E402


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    shelf = sys.argv[1]
    parts = sys.argv[2:] or ["next", "shuffle", "queue", "add", "named"]
    cfg = load_config()
    pc = WindowsPC(cache_file=cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_apps.json")
    hands, windows, before, done = ActionRunner(pc, None), WindowsSound(), {}, threading.Event()

    def hush():
        while not done.is_set():
            for k, v in windows.volumes().items():
                if "spotify" in k.lower():
                    before.setdefault(k, v)
                    if v:
                        windows.set_volumes({k: 0.0})
            time.sleep(0.05)
    asks = {"next": ["what song is next?"], "shuffle": ["shuffle off", "shuffle on"], "queue": ["queue Not Like Us", "what song is next?"],
            "add": [f"add this song to my {shelf} playlist"] * 2, "named": [f"add Nights by Frank Ocean to my {shelf} playlist"] * 2,
            "similar": ["play more like this"]}
    quiet = threading.Thread(target=hush)
    quiet.start()
    try:
        for said in [s for p in parts for s in asks[p]]:
            start = time.time()
            print(f"> {said}\n  {hands.quick(said)}  [{time.time() - start:.1f} s]", flush=True)
            time.sleep(1)
    finally:
        pc.media("pause")
        time.sleep(1)
        done.set()
        quiet.join()
        windows.set_volumes(before)


if __name__ == "__main__":
    main()
