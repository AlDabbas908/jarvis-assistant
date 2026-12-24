"""Reading aloud on the real PC. No model, no keys pressed and nothing clicked.

  python tests/live_reading.py            what is open in front: what he would read of it (silent)
  python tests/live_reading.py FILE       the same for a file
  python tests/live_reading.py --speak    also reads about 15 seconds aloud, with a pause and "faster" in the middle

Switch to the page or document within 5 seconds of starting. Nothing is kept in workspace/reading.
"""
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jarvis.actions.front_text import file_text, make_front_text
from jarvis.actions.pc import ActionError
from jarvis.aloud import Aloud, Narrator
from jarvis.aloud_text import lines_of, seconds
from jarvis.config import load_config


def main():
    args = [a for a in sys.argv[1:] if a != "--speak"]
    cfg = load_config()
    from jarvis.actions import make_runner
    from jarvis.files import make_files

    pc = make_runner(cfg).pc
    if args:
        found = file_text(args[0])
    else:
        front = make_front_text(pc, make_files(cfg, pc))
        print("Switch to what is to be read...")
        time.sleep(5)
        began = time.time()
        try:
            found = front.look()
        except ActionError as e:
            sys.exit(f"He would say: {e}")
        print(f"looked in {time.time() - began:.1f} s")
    if found is None:
        sys.exit("FAILED: no text found there")
    lines = lines_of(found.parts, found.kind)
    print(f"{found.title} ({found.kind}), {len(lines)} lines, {seconds(lines) / 60:.1f} minutes\n")
    for x in [*lines[:15], *lines[-5:]]:
        print(f"{'# ' if x.head else '  '}[{x.place[:30]}] {x.text[:140]}")
    if "--speak" not in sys.argv or not lines:
        return
    from jarvis.voice_out import make_speaker

    speaker = make_speaker(cfg.voice, cfg.path)
    with tempfile.TemporaryDirectory() as folder:
        aloud = Aloud(Path(folder))
        reader = Narrator(aloud, speaker)
        print("\n" + aloud.begin(found, "the start"))
        for said, after in (("pause", 6), ("carry on", 1), ("faster", 5), ("stop reading", 5)):
            if aloud.on:
                threading.Thread(target=reader.run, daemon=True).start()
            time.sleep(after)
            with reader.floor():
                at = aloud.book.at
                print(f"line {at}: \"{said}\" -> {aloud.handle(said)!r}")
        time.sleep(0.5)
        print("OK" if not aloud.on and aloud.book.at > 0 else "FAILED: he didn't get anywhere")


if __name__ == "__main__":
    main()
