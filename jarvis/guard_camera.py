"""Takes one photo with the webcam for guard.py and writes it out as a JPEG. A program of its own, so that the camera is always let go of
and whatever a camera's driver does can't hold up Jarvis. Nothing is saved here or sent anywhere.

    python -m jarvis.guard_camera [--camera NAME] [--there | --file VIDEO]
"""
from __future__ import annotations

import argparse
import os
import sys
import time

from .hands.camera import NoCamera, cameras, choose, frames, open_camera

SETTLE = 1.0   # seconds a camera needs before its picture is bright enough
AT_LEAST = 5   # pictures


def take(source, clock=time.monotonic) -> bytes:
    import io

    began = clock()
    for n, frame in enumerate(frames(source), 1):
        if n >= AT_LEAST and clock() - began >= SETTLE:
            out = io.BytesIO()
            frame.to_image().convert("RGB").save(out, "JPEG", quality=88)
            return out.getvalue()
    return b""


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--camera", default="")
    parser.add_argument("--there", action="store_true", help="only say which camera it would be")
    parser.add_argument("--file", help="a video in place of the camera (tests)")
    a = parser.parse_args(argv)
    try:
        import av

        av.logging.set_level(av.logging.PANIC)
        if a.there:
            got = choose(cameras(), a.camera)[1].encode("utf-8")
        else:
            got = take(av.open(a.file) if a.file else open_camera(a.camera)[0])
    except (NoCamera, OSError, ImportError, ValueError):
        return 1
    sys.stdout.buffer.write(got)
    sys.stdout.buffer.flush()
    return 0 if got else 1


if __name__ == "__main__":
    os._exit(main())  # a camera that won't close doesn't keep it here
