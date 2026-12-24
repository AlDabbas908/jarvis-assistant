"""Arabic from end to end with the real models: his own Arabic voice says a request, he hears it, works out what it means and answers.

Everything he could touch is a stand-in (live_tasks.py), so nothing is sent, opened or changed, and no sound is played or recorded.
Not run by pytest: the first run downloads about 700 MB into `folder`, and it uses about 40 short calls of the Claude and ChatGPT plans.

    python tests/live_arabic.py C:\\Temp\\jarvis-arabic\\live            all of it
    python tests/live_arabic.py C:\\Temp\\jarvis-arabic\\live hearing    only the hearing and the voice, with no calls
"""
from __future__ import annotations

import sys
import tempfile
import time
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import numpy as np

ASKED = [  # said, and what should come of it
    ("شو الساعة؟", "the time"), ("وقف", "stop"), ("آه", "yes"), ("حط تايمر عشر دقايق", "a 10 minute timer"), ("علي الصوت", "volume up"),
    ("ذكرني الساعة خمسة أحكي مع عمر", "a reminder at 5"), ("شغل Drake على Spotify", "Drake"), ("افتح Spotify", "opens Spotify"),
    ("احكي لعباس على الواتساب إني متأخر عشر دقايق", "asks before sending أنا متأخر to Abbas"), ("شو عندي اليوم؟", "today's calendar"),
    ("شو معنى المرونة السعرية للطلب؟", "explains elasticity"), ("في إيميلات جديدة؟", "new emails"), ("بدي أأجل الـ meeting مع عمر لبكرا", "about a meeting"),
    ("كيف الجو بكرا؟", "tomorrow's weather"),
]
ENGLISH = ["What's the time?", "Set a timer for ten minutes.", "Tell Abbas I'm running late.", "What's due this week?", "Open my physics IA.", "Stop.", "Yes, send it.",
           "Play some Drake on Spotify.", "Explain price elasticity of demand.", "Remind me at five to call Omar."]


def save(folder: Path, name: str, audio: np.ndarray, rate: int):
    with wave.open(str(folder / f"{name}.wav"), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(rate)
        w.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())


def timed(do, *a):
    t = time.perf_counter()
    return do(*a), time.perf_counter() - t


class Said:
    interruptible, last_interrupted = False, False

    def __init__(self):
        self.said = []

    def say(self, text, *a, **k):
        self.said.append(text if isinstance(text, str) else " ".join(map(str, text)))


def main(folder: Path, only: str = ""):
    from jarvis.arabic import quick
    from jarvis.arabic_ears import ArabicEars
    from jarvis.arabic_voice import ArabicVoice
    from jarvis.config import load_config
    from jarvis.voice_in import TELLS_LANGUAGES, Transcriber
    from jarvis.voice_out import KokoroSpeaker

    folder.mkdir(parents=True, exist_ok=True)
    from faster_whisper.utils import download_model

    cfg = load_config(ROOT / "config.yaml")
    voice, ears = ArabicVoice(folder / "arabic"), ArabicEars(folder / "arabic")
    print("voice ready in %.1f s" % timed(voice.get_ready)[1], "| ears ready in %.1f s" % timed(ears.get_ready)[1])
    download_model(TELLS_LANGUAGES)
    device = cfg.voice.get("whisper_device", "auto")
    plain, hears = Transcriber(cfg.voice["whisper_model"], device), Transcriber(cfg.voice["whisper_model"], device, arabic=ears)
    quiet = np.zeros(4800, dtype=np.float32)

    def through(t, audio):
        return timed(t, np.concatenate([quiet, audio, quiet]))

    print("\n--- English, with and without Arabic switched on")
    kokoro = KokoroSpeaker(voices_dir=folder, model="kokoro-v1.0.int8.onnx", device="cpu")
    same = 0
    through(plain, quiet), through(hears, quiet)
    for text in ENGLISH:
        audio = kokoro.synth(text)
        audio = np.interp(np.arange(0, len(audio), kokoro.sample_rate / 16000), np.arange(len(audio)), audio).astype(np.float32)
        (a, ta), (b, tb) = through(plain, audio), through(hears, audio)
        ears._heard_at = ears.clock()
        after = hears(np.concatenate([quiet, audio, quiet]))
        ears._heard_at = -1e9
        print(f"  just after Arabic: {after!r}" if after != a else "", end="")
        same += a == b
        print(f"{'same' if a == b else 'DIFFERENT'}  {ta:.3f} s, {tb:.3f} s  {a!r}" + ("" if a == b else f" -> {b!r}"))
    print(f"{same} of {len(ENGLISH)} the same")

    print("\n--- Arabic")
    heard = []
    for i, (text, means) in enumerate(ASKED):
        audio, made = timed(voice.make, text, 16000)
        save(folder, f"asked {i}", audio, 16000)
        ears._heard_at = -1e9
        first, _ = through(hears, audio)
        sure, around = hears._sure.last[0], np.concatenate([quiet, audio, quiet])
        ears._heard_at = ears.clock()  # in the middle of a conversation in Arabic
        got, took = through(hears, audio)
        heard.append(got)
        print(f"English model: {plain(around)!r}, sure {sure:.2f}, chance of Arabic {(hears._chances(around) or {}).get('ar')}, as Arabic: {ears._load()(around, 'ar')!r}, said first: {first!r}")
        print(f"said {text} ({means})\n  heard {got}   voice {made:.2f} s for {len(audio) / 16000:.1f} s, hearing {took:.2f} s   {quick(got) or ''}")
    voice.voice = "lv_female"
    audio = voice.make("أهلين، شو بدك نعمل اليوم؟ عندك meeting الساعة 5:45", 16000)
    save(folder, "lv_female", audio, 16000)
    print(f"lv_female: {len(audio) / 16000:.1f} s, heard as {hears(np.concatenate([quiet, audio, quiet]))}")
    voice.voice = "lv_male"
    if only == "hearing":
        return

    print("\n--- what he does and says")
    import live_tasks

    from jarvis import main as jmain

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        brain, calls = live_tasks.make(Path(tmp), "")
        brain.tongues.by("ar").voice = voice
        try:
            for i, ((said, means), text) in enumerate(zip(ASKED, heard)):
                speaker, before = Said(), len(brain.actions.pc.calls)
                english, took = timed(brain.tongues.by("ar").english, text)
                started = time.perf_counter()
                command = brain.command(english)
                if not jmain.handle_command(command, english, brain, speaker):
                    jmain.respond(brain, speaker, english)
                print(f"{said} ({means})\n  English {english!s} ({took:.1f} s)\n  did {brain.actions.pc.calls[before:]}\n  said {speaker.said} ({time.perf_counter() - started:.1f} s)")
                if speaker.said:
                    save(folder, f"answer {i}", voice.make(speaker.said[-1][:300], 24000), 24000)
        finally:
            brain.services.close()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main(Path(sys.argv[1]), *sys.argv[2:3])
