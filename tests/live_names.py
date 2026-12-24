"""How well he hears a name, with the real wake word model and Kokoro's made-up voices. Silent, and nothing is kept.

  python tests/live_names.py Nova Atlas       "Hey Nova, what's the time?" in four voices, and the other names as what should not wake him

The model for names (18 MB) and the voices are downloaded into voices/ if they aren't there. About 10 seconds a name on a weak computer.
known_as.TRIED holds what this said of the names it lists.
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jarvis.config import load_config
from jarvis.known_as import SUGGESTED, trouble
from jarvis.name_spotter import Spotter
from jarvis.voice_out import KokoroSpeaker

VOICES = ("bm_george", "bf_emma", "am_michael", "af_heart")
FRAME = 1280


def heard(spotter: Spotter, clip: np.ndarray) -> bool:
    spotter.reset()
    return any(max(spotter.predict(clip[i:i + FRAME]).values()) > 0 for i in range(0, len(clip) - FRAME + 1, FRAME))


def main():
    names = sys.argv[1:] or list(SUGGESTED)
    cfg = load_config()
    folder = cfg.path(cfg.voice.get("voices_dir", "./voices"))
    kokoro = KokoroSpeaker(voices_dir=folder).tts

    def say(name: str, voice: str) -> np.ndarray:
        audio, rate = kokoro.create(f"Hey {name}, what's the time?", voice=voice, speed=1.1, lang="en-gb" if voice[0] == "b" else "en-us")
        at = np.arange(0, len(audio), rate / 16000)
        audio = np.concatenate([np.zeros(8000), np.interp(at, np.arange(len(audio)), audio), np.zeros(12000)])
        return (np.clip(audio, -1, 1) * 32767).astype(np.int16)

    clips = {name: [say(name, v) for v in VOICES] for name in dict.fromkeys([*names, *SUGGESTED[:4]])}
    for name in names:
        spotter = Spotter([f"hey {name}"], folder)
        wrong = [n for n, of in clips.items() if n != name and any(heard(spotter, c) for c in of)]
        print(f"{name}: {sum(heard(spotter, c) for c in clips[name])} of {len(VOICES)}; woken by {', '.join(wrong) or 'no other name'}"
              f"{'; not allowed: ' + trouble(name) if trouble(name) else ''}", flush=True)


if __name__ == "__main__":
    main()
