"""Say everyday requests out loud (generated voices, with room noise) and check Jarvis's own speech recognition
and name fixes still turn each into the same thing to do. Nothing is played or recorded. Not run by pytest.

    python tests/live_hearing.py C:/path/to/voices [speech model] [cpu or cuda]
"""
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from live_tasks import TALKS

from jarvis.actions.runner import quick_actions
from jarvis.commands import classify
from jarvis.config import load_config
from jarvis.main import _hotwords
from jarvis.notes import Notes
from jarvis.reminders import Reminders
from jarvis.router import decide_locally
from jarvis.school import fix_levels
from jarvis.voice_in import Transcriber
from jarvis.voice_out import KokoroSpeaker

MORE = ["Next", "Stop", "Goodbye", "Pause", "Mute", "Volume fifty", "What time is it?", "Hey Jarvis, open WhatsApp",
        "Set a timer for fifteen minutes", "Set a timer for fifty minutes", "Wake me up at six thirty tomorrow", "Never mind",
        "That's all", "Shut down", "Lock my PC", "What's the weather in Dubai?", "Yes", "No", "Send it", "Cancel",
        "Remind me in twenty minutes to check the oven", "Play the next song", "Turn it down", "Open Toddle"]


def meaning(text: str, cfg) -> str:
    """What Jarvis would do with it before any model is asked."""
    said = classify(text)
    if said:
        return said
    steps = quick_actions(text)
    if steps:
        return f"{steps[0].tool} {steps[0].target.lower()} {steps[0].count}"
    r = Reminders()
    r.handle(text)
    if r.items:
        return f"{r.items[0].kind} {r.items[0].due[:16]} {r.items[0].what.lower()}"
    d = decide_locally(text, cfg)
    return d.route if d else "router"


def main(voices: str, model: str = "", device: str = ""):
    cfg = load_config(ROOT / "config.yaml")
    notes = Notes(Path(tempfile.mkdtemp()) / "notes.md")
    notes.path.write_text("# Teachers\n\n- Ms Dina AbuTaleb: economics\n\n# Classmates\n\n- Abbas Hourani\n- Omar Daoud\n- Omar Hijazi\n",
                          encoding="utf-8")
    hear = Transcriber(model or cfg.voice["whisper_model"], device or cfg.voice["whisper_device"],
                       hotwords=_hotwords("Jarvis, Claude, ChatGPT", notes))
    noise, total, wrong, took = np.random.default_rng(1), 0, 0, []
    lines = list(dict.fromkeys([t for talk in TALKS.values() for t, _ in talk if isinstance(t, str)] + MORE))
    for voice in ("am_michael", "bm_daniel", "af_heart"):
        who = KokoroSpeaker(voice, 1.1, "en-gb" if voice[0] == "b" else "en-us", voices_dir=Path(voices))
        for line in lines:
            said = who.synth(line)
            at = np.arange(0, len(said), who.sample_rate / 16000)
            audio = np.concatenate([np.zeros(8000), np.interp(at, np.arange(len(said)), said), np.zeros(12000)])
            audio = (audio * 0.4 + noise.normal(0, 0.006, len(audio))).astype(np.float32)
            began = time.perf_counter()
            heard = hear(audio)
            took.append(time.perf_counter() - began)
            fixed = notes.fix(fix_levels(heard, notes.names()), float(cfg.raw["name_correction"])) if heard else ""
            total += 1
            want, got = meaning(line, cfg), meaning(fixed, cfg) if fixed else "nothing heard"
            if want != got:
                wrong += 1
                print(f"{voice}: {line!r} heard as {fixed!r}: {want} became {got}", flush=True)
    print(f"{total - wrong} of {total} came through with the same meaning. Median {np.median(took):.2f} s a line.")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main(*sys.argv[1:4])
