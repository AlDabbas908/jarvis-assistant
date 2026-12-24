"""Try "open GTA VI" and Spotify's volume with the real Spotify app on a Windows PC. No game is opened.

    python tests/live_gta.py "my playlist"

Spotify is silenced in Windows' mixer while this runs. Afterwards it is paused, and both volumes are put back.
"""
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jarvis.actions import music, spotify_volume  # noqa: E402
from jarvis.actions.gta import Gta  # noqa: E402
from jarvis.actions.pc import WindowsPC  # noqa: E402
from jarvis.actions.runner import ActionRunner  # noqa: E402
from jarvis.actions.sound import WindowsSound  # noqa: E402
from jarvis.config import load_config  # noqa: E402


def main():
    cfg = load_config()
    pc = WindowsPC(cache_file=cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_apps.json")
    pc.apps()
    hands = ActionRunner(pc, None)
    hands.gta = Gta(sys.argv[1] if len(sys.argv) > 1 else "")
    windows, before, done = WindowsSound(), {}, threading.Event()

    def spotify():
        return {k: v for k, v in windows.volumes().items() if "spotify" in k.lower()}

    def hush():
        while not done.is_set():
            for k, v in spotify().items():
                before.setdefault(k, v)
                if v:
                    windows.set_volumes({k: 0.0})
            time.sleep(0.05)
    print("GTA V:", hands.gta._way_in(pc, "5"), "GTA VI:", hands.gta._way_in(pc, "6"))
    slider = pc._powershell(spotify_volume._SET.replace("$range.SetValue(", "$null = (").format(window=music._window(pc), level=0), 25).strip()
    if not slider.isdigit():
        sys.exit("Spotify isn't showing its controls just now. Try again in a minute.")
    print("slider was", slider)
    quiet = threading.Thread(target=hush)
    quiet.start()
    try:
        print("by keys:", spotify_volume._by_keys(pc, music._window(pc), "set", 4))
        for said in ("Hey Jarvis, open GTA VI with my Spotify on max volume", "open GTA 6", "turn Spotify down a lot",
                     "Spotify to full volume"):
            start = time.time()
            print(f"> {said}\n  {hands.quick(said)}  [{time.time() - start:.1f} s]", flush=True)
            time.sleep(2)
        print("window title:", music._windows())
    finally:
        pc.media("pause")
        time.sleep(1)
        done.set()
        quiet.join()
        print("slider back at", spotify_volume.change(pc, "set", int(slider)))
        windows.set_volumes(before)
        print("mixer back at", list(spotify().values()))


if __name__ == "__main__":
    main()
