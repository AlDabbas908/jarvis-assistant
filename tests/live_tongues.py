"""Spanish, French, German, Italian and Portuguese from end to end with the real models: his own voice for each says a request, and he hears
it, tells which language it is and looks up what it means. English is timed with and without them.

No sound is played or recorded, and no call is made. Not run by pytest: the first run downloads about 900 MB into `folder`.

    python tests/live_tongues.py C:\\Temp\\jarvis-languages
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import numpy as np
from live_arabic import ENGLISH, save, timed

ASKED = {  # each with what it should be taken for, or None: that is for a model
    "es": [("¿Qué hora es?", "what's the time?"), ("Pon un temporizador de diez minutos.", "set a timer for 10 minutes"), ("Sí, envíalo.", "yes, send it"), ("Dile a Omar que llego tarde.", None)],
    "fr": [("Quelle heure est-il ?", "what's the time?"), ("Mets un minuteur de dix minutes.", "set a timer for 10 minutes"), ("Oui, envoie-le.", "yes, send it"), ("Dis à Omar que je suis en retard.", None)],
    "de": [("Wie spät ist es?", "what's the time?"), ("Stell einen Timer auf zehn Minuten.", "set a timer for 10 minutes"), ("Ja, schick es ab.", "yes, send it"), ("Sag Omar, dass ich zu spät komme.", None)],
    "it": [("Che ore sono?", "what's the time?"), ("Imposta un timer di dieci minuti.", "set a timer for 10 minutes"), ("Sì, invialo.", "yes, send it"), ("Scrivi a Omar che sono in ritardo.", None)],
    "pt": [("Que horas são?", "what's the time?"), ("Coloca um timer de dez minutos.", "set a timer for 10 minutes"), ("Sim, pode enviar.", "yes, send it"), ("Diz ao Omar que estou atrasado.", None)],
}


def main(folder: Path):
    from faster_whisper.utils import download_model

    from jarvis.arabic_ears import ArabicEars
    from jarvis.config import load_config
    from jarvis.interpreter import Tongues
    from jarvis.tongue_voice import TongueVoice
    from jarvis.tongues import ALL, Tongue
    from jarvis.voice_in import TELLS_LANGUAGES, Transcriber
    from jarvis.voice_out import KokoroSpeaker

    folder.mkdir(parents=True, exist_ok=True)
    voice = load_config(ROOT / "config.yaml").voice
    speaker = KokoroSpeaker(voices_dir=folder, model="kokoro-v1.0.onnx", device="cpu")
    tongues = Tongues([Tongue(m, {}) for m in ALL.values()])
    for t in tongues:
        t.voice = TongueVoice(t, speaker, folder / "languages", woman=True)
        t.voice.get_ready()
    ears = ArabicEars(folder / "arabic", on=tongues.on)
    ears.get_ready()
    ears._load()
    download_model(TELLS_LANGUAGES)
    device = voice.get("whisper_device", "auto")
    plain, hears = Transcriber(voice["whisper_model"], device), Transcriber(voice["whisper_model"], device, arabic=ears)
    quiet = np.zeros(4800, dtype=np.float32)

    print("\n--- English, with and without them")
    same, took = 0, [0.0, 0.0]
    plain(quiet), hears(quiet)
    for text in ENGLISH:
        audio = speaker.synth(text)
        audio = np.concatenate([quiet, np.interp(np.arange(0, len(audio), speaker.sample_rate / 16000), np.arange(len(audio)), audio).astype(np.float32), quiet])
        (a, ta), (b, tb) = timed(plain, audio), timed(hears, audio)
        took[0], took[1], same = took[0] + ta, took[1] + tb, same + (a == b)
        if a != b:
            print(f"DIFFERENT {a!r} -> {b!r}")
    print(f"{same} of {len(ENGLISH)} the same, {took[0] / len(ENGLISH):.3f} s each before, {took[1] / len(ENGLISH):.3f} s now")

    for t in tongues:
        print(f"\n--- {t.language}")
        for i, (text, means) in enumerate(ASKED[t.code]):
            for woman in (False, True):
                audio, made = timed(lambda: t.voice.make(text, 16000, woman=woman))
                save(folder, f"{t.code} {i}{' hers' if woman else ''}", audio, 16000)
                ears._heard_at = -1e9
                got, took = timed(hears, np.concatenate([quiet, audio, quiet]))
                right = getattr(got, "tongue", "") == t.code and t.quick(got) == means
                print(f"{'ok   ' if right else 'WRONG'} {'hers' if woman else 'his '} {text} -> {got!r} {getattr(got, 'tongue', '')} {t.quick(got)}   voice {made:.2f} s, hearing {took:.2f} s")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main(Path(sys.argv[1]))
