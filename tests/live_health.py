"""Ask Jarvis about the PC this runs on, for real. It only reads: nothing is closed, changed or deleted.

    python tests/live_health.py            the quick ones
    python tests/live_health.py storage    adds up every drive (minutes), speed runs the speed test
"""
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from jarvis.actions.pc import WindowsPC  # noqa: E402
from jarvis.health import Health  # noqa: E402
from jarvis.storage import Storage  # noqa: E402


def main(kinds):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    folder = Path(tempfile.mkdtemp())
    h = Health(WindowsPC(), storage=Storage(folder / "storage.json"), path=folder / "health.json")
    for kind in kinds:
        at = time.time()
        said, hog = h.answer(kind)
        print(f"\n===== {kind} ({time.time() - at:.1f}s)\n{said}{f' [offers to close {hog.label}]' if hog else ''}")
        if h.card:
            print(f"--- {h.card['title']}\n{h.card['text']}")
    at = time.time()
    for _ in range(2):
        print("\nlook:", h.look(), f"{time.time() - at:.2f}s")
        time.sleep(1)
        at = time.time()
    print("failing disks:", h.readings.failing_disks(), h.looks)


if __name__ == "__main__":
    main(sys.argv[1:] or ["slow", "all", "numbers", "heat", "space", "internet"])
