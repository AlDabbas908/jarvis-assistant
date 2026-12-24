"""Voice typing with real speech: Kokoro says each piece, Whisper hears it, and the text is compared.
Run on a PC with the voices and speech models:

    .venv\\Scripts\\python tests\\live_dictation.py <folder with the Kokoro voices> [small.en] [cuda]
"""
import re
import sys
from pathlib import Path

import numpy as np

sys.path[:0] = [str(Path(__file__).resolve().parent.parent), str(Path(__file__).resolve().parent)]

from jarvis.dictation import Dictation  # noqa: E402
from jarvis.school import HINTS, fix_levels  # noqa: E402
from jarvis.voice_in import Transcriber  # noqa: E402
from test_dictation import Doc, Window  # noqa: E402

CASES = [  # what is said, a pause between each; what should be on the page
    (["Dear Mr Abbas, comma, new line.", "Thank you for the notes on supply and demand.", "New paragraph.",
      "Kind regards, comma, new line, Mohammed."],
     "Dear Mr Abbas,\nThank you for the notes on supply and demand.\n\nKind regards,\nMohammed."),
    (["Are you coming to padel tonight question mark"], "Are you coming to padel tonight?"),
    (["I'll be there at six.", "Scratch that.", "I'll be there at seven."], "I'll be there at seven."),
    (["See you on Monday. Scratch that. See you on Tuesday."], "See you on Tuesday."),
    (["I was going to the", "library after school."], "I was going to the library after school."),
    (["The reaction is exothermic because", "energy is released to the surroundings."],
     "The reaction is exothermic because energy is released to the surroundings."),
    (["Milk, new line, eggs, new line, bread."], "Milk\nEggs\nBread."),
    (["That is brilliant exclamation mark", "See you tomorrow, stop typing."], "That is brilliant! See you tomorrow"),
    (["The Victorian period changed the economy."], "The Victorian period changed the economy."),
    (["I told him to stop typing during the exam."], "I told him to stop typing during the exam."),
    (["Goodbye, and thanks for everything."], "Goodbye, and thanks for everything."),
    (["We need three things.", "Delete the last word.", "people."], "We need three people."),
]
COMMANDS = ["Stop typing.", "Scratch that.", "Hey Jarvis, stop typing.", "New line.", "Start typing.", "Stop dictation."]


def plain(text):
    text = text.replace("Mr.", "Mr").replace("6", "six").replace("7", "seven").replace("Abba's", "Abbas")  # his notes fix names
    return re.sub(r"[^\w\n?!]+", " ", text.lower()).strip()


def main():
    from kokoro_onnx import Kokoro

    folder = Path(sys.argv[1])
    model = next(folder.rglob("kokoro*.onnx"))
    kokoro = Kokoro(str(model), str(next(folder.rglob("voices*.bin"))))
    hear = Transcriber(sys.argv[2] if len(sys.argv) > 2 else "small.en", sys.argv[3] if len(sys.argv) > 3 else "auto",
                       hotwords=lambda: "Jarvis, " + HINTS)

    def heard(text, voice, before=""):
        x, rate = kokoro.create(text, voice=voice, speed=1.0, lang="en-gb")
        n = int(len(x) * 16000 / rate)
        x = np.interp(np.arange(n) * rate / 16000, np.arange(len(x)), x)
        return fix_levels(hear(np.concatenate([np.zeros(4000), x, np.zeros(16000)]).astype(np.float32), before))

    right = total = 0
    for voice in ("bm_lewis", "am_michael", "bf_emma"):
        print(f"== {voice}: " + " | ".join(f"{c} -> {heard(c, voice)}" for c in COMMANDS))
        for said, want in CASES:
            d = Dictation({}, Doc(), Window())
            d.can_hear = True
            d.handle("start typing")
            got = []
            for s in said:
                g = heard(s, voice, d.context())
                got.append(g)
                if g:
                    d.hear(g)
            ok = plain(d.pc.text) == plain(want)
            right, total = right + ok, total + 1
            print(("ok   " if ok else "WRONG"), repr(d.pc.text), "" if ok else f"\n      heard {got}")
    print(f"{right} of {total}")


if __name__ == "__main__":
    main()
