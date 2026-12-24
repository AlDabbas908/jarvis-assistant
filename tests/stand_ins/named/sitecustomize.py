"""For live_weight.py --threads: writes down now and then what each of Jarvis's threads is called, as only he knows."""
import json
import os
import sys
import threading
import time


def _write(file: str):
    while True:
        rows = {}
        frames = sys._current_frames()
        for t in threading.enumerate():
            at = getattr(getattr(t, "_target", None), "__qualname__", "") or type(t).__name__
            f = frames.get(t.ident)
            where = ""
            while f and not where:
                if "jarvis" in f.f_code.co_filename.replace("\\", "/").split("/")[-2:-1] or "/jarvis/jarvis/" in f.f_code.co_filename.replace("\\", "/"):
                    where = f"{f.f_code.co_filename.replace(chr(92), '/').split('/')[-1]}:{f.f_code.co_name}"
                f = f.f_back
            rows[t.native_id] = f"{t.name} | {at} | {where}"
        try:
            with open(file + ".part", "w", encoding="utf-8") as out:
                json.dump(rows, out)
            os.replace(file + ".part", file)
        except OSError:
            pass
        time.sleep(5)


if os.environ.get("JARVIS_THREADS"):
    threading.Thread(target=_write, args=(f"{os.environ['JARVIS_THREADS']}.{os.getpid()}.json",), name="thread names", daemon=True).start()
