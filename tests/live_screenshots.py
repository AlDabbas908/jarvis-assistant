"""Try the search through screenshots with this computer's own text reader, on made-up pictures in a temporary folder.

    python tests/live_screenshots.py

Nothing of the user's is read, no window opens and no model is asked. It says what was read, how long each took, and what was found."""
import sys
import tempfile
import time
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent.parent)]
sys.stdout.reconfigure(encoding="utf-8")

import live_tasks  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from jarvis import screenshot_reader as reader  # noqa: E402
from jarvis.screenshot_brain import Screenshots  # noqa: E402

PICTURES = ("Bus times\nLine 12 from West station\n08:15  08:45  09:15", "Wi-Fi password\nblue-flower-77", "Chicken pasta recipe\nBoil the water, then add salt",
            "Physics test on Monday\nChapters four and five")
ASKED = (("the bus times", 0), ("the wi-fi password", 1), ("chicken pasta", 2), ("the physics test", 3), ("a giraffe", None))


def font(size):
    for name in ("segoeui.ttf", "arial.ttf", "/System/Library/Fonts/Helvetica.ttc"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def main():
    failed = 0

    def check(what, ok):
        nonlocal failed
        failed += not ok
        print("ok  " if ok else "FAIL", what)

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        tmp = Path(tmp).resolve()
        folder = tmp / "Screenshots"
        folder.mkdir()
        for n, text in enumerate(PICTURES):
            picture = Image.new("RGB", (1920, 1080), "white")
            ImageDraw.Draw(picture).multiline_text((200, 200), text, "black", font(44), spacing=20)
            picture.save(folder / f"Screenshot ({n + 1}).png")
        brain, _ = live_tasks.make(tmp, "claude", ask=lambda *a: sys.exit("a model was asked"))
        shots = brain.screenshots = Screenshots(brain, folders=lambda: [folder], app=lambda: "")
        shots._pause = lambda: False  # a laptop on its battery still tries it
        time.sleep(2.1)
        print(brain.instant("search my screenshots").text)
        print(brain.instant("yes").text)
        for _ in PICTURES:
            began = time.monotonic()
            line = shots.look()
            print(f"     {time.monotonic() - began:.2f} s", line)
        rows = shots.store.entries()
        for r in rows:
            print("    ", r["name"], "|", r["text"].replace("\n", " / "))
        check("all were read", len(rows) == len(PICTURES))
        check("the password isn't kept", b"flower" not in shots.store.path.read_bytes())
        check("nothing was moved", len(list(folder.iterdir())) == len(PICTURES))
        for what, n in ASKED:
            shots.choices = []
            said = brain.instant(f"find the screenshot with {what}").text
            best = shots.store.entries(shots.choices[0])[0]["path"] if shots.choices else ""
            check(f"{what}: {said}", best.endswith(f"({n + 1}).png") if n is not None else not best)
        check("a sorted name", reader.is_one(folder / "Screenshot (1).png"))
        shots.close()
    print("all well" if not failed else f"{failed} failed")
    return failed


if __name__ == "__main__":
    sys.exit(bool(main()))
