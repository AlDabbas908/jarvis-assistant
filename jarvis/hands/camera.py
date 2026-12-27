"""The program that watches the webcam for a wave or a raised palm. Jarvis starts it when hand gestures are on.

It is a program of its own so that switching gestures off always lets go of the camera, and so that nothing it does can hold up
Jarvis's voice. Pictures stay in its memory for the moment it takes to look at them. They are never written to disk and never
sent anywhere, not even to Jarvis: he is only told what the hand did, one line of JSON at a time. When Jarvis goes, so does this.

    python -m jarvis.hands.camera --models FOLDER [--camera NAME] [--file VIDEO]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import threading
import time
from pathlib import Path

import numpy as np

from .. import certificates
from .moves import Moves, is_open
from .reader import Follower, Reader, fetch, there

RESTING, WATCHING = 1 / 6, 1 / 15   # seconds between looks: with no hand in the picture, and with one
MOVED = 3.0                         # how much a part of the picture has to change (of 255) to be worth a look
KEEP_LOOKING = 1.5                  # seconds after anything last moved
FROZEN = 5.0                        # exactly the same picture for this long: no camera behind it
KIND = {"win32": "dshow", "darwin": "avfoundation"}.get(sys.platform, "v4l2")
NOT_CAMERAS = re.compile(r"virtual|capture screen|desk view|\bOBS\b|snap camera|manycam", re.I)
LATER = re.compile(r"iphone|ipad|phone|iriun|droidcam|epoccam|camo", re.I)  # after one that is built in or plugged in


def tell(event: str, **more):
    print(json.dumps({"event": event, **more}), flush=True)


class NoCamera(Exception):
    """kind: none, unknown (not the one asked for) or closed (there, but it won't open)."""

    def __init__(self, kind: str, name: str = "", why: str = ""):
        super().__init__(why or kind)
        self.kind, self.name = kind, name


def choose(cameras: list[tuple[str, str]], wanted: str = "") -> tuple[str, str]:
    """(address, name) of the camera to use. wanted: part of its name."""
    if wanted:
        found = [c for c in cameras if wanted.lower() in c[1].lower()]
        if not found:
            raise NoCamera("unknown", wanted)
        return found[0]
    real = [c for c in cameras if not NOT_CAMERAS.search(c[1])]
    if not real:
        raise NoCamera("none")
    return min(real, key=lambda c: bool(LATER.search(c[1])))


def cameras() -> list[tuple[str, str]]:
    import av.device

    return [(d.name, d.description or d.name) for d in av.device.enumerate_input_devices(KIND) if "video" in (d.media_types or ["video"])]


def open_camera(wanted: str = ""):
    import av

    address, name = choose(cameras(), wanted)
    where = {"dshow": f"video={address}", "avfoundation": f"{address}:none"}.get(KIND, address)
    why = ""
    for how in ({"video_size": "640x480", "framerate": "30"}, {"framerate": "30"}, {}):  # as small as it goes
        try:
            return av.open(where, format=KIND, options=how), name
        except (av.FFmpegError, OSError) as e:
            why = str(e)
    raise NoCamera("closed", name, why)


def frames(source):
    """Each picture as it comes. A Mac's camera answers "not yet" between two of them."""
    while True:
        try:
            yield from source.decode(video=0)
            return
        except BlockingIOError:
            time.sleep(0.005)


class Watch:
    """Takes pictures as they come and says what the hand did."""

    def __init__(self, reader, say=tell):
        self.follower, self.moves, self.say = Follower(reader, is_open), Moves(), say
        self._next = 0.0
        self._before: np.ndarray | None = None
        self._moved = self._changed = -9.0
        self._hand = self._frozen = False
        self.looks = 0  # how often the models had to be asked

    def picture(self, now: float, frame):
        """frame: from the camera. Most are let go without a look."""
        if now < self._next:
            return
        wide = min(640, frame.width) // 2 * 2
        image = frame.reformat(width=wide, height=max(2, round(frame.height * wide / frame.width)), format="rgb24").to_image()
        self._next = now + (WATCHING if self._look(now, image) else RESTING)

    def _look(self, now: float, image) -> bool:
        small = np.asarray(image.convert("L").resize((32, 24), 4), np.int16)
        change = 255.0 if self._before is None else float(np.abs(small - self._before).max())
        self._before = small
        if change > 0 or self._changed < 0:
            self._changed = now
        frozen = now - self._changed > FROZEN
        if frozen != self._frozen:
            self._frozen = frozen
            self.say("picture", ok=not frozen)
        if change > MOVED:
            self._moved = now
        if now - self._moved > KEEP_LOOKING and not self._hand:
            return False
        self.looks += 1
        hand = self.follower.look(image)
        made = self.moves.hand(now, hand.points if hand else None, hand.right if hand else 0.5, image.height, self.follower.up)
        if (hand is not None) != self._hand:
            self._hand = hand is not None
            self.say("hand", seen=self._hand)
        if made:
            self.say("move", move=made)
        return self._hand


def _gentle():
    """Everything else on the computer goes first."""
    try:
        import psutil

        psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS if sys.platform == "win32" else 10)
    except Exception:
        pass


def _leave_with_jarvis():
    """He holds the other end of our input, so it closes when he does, however he goes."""
    try:
        while sys.stdin.buffer.read(1):
            pass
    finally:
        os._exit(0)


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", type=Path, required=True)
    parser.add_argument("--camera", default="")
    parser.add_argument("--file", help="a video to look at instead of the camera (tests)")
    a = parser.parse_args(argv)
    threading.Thread(target=_leave_with_jarvis, daemon=True).start()
    _gentle()
    try:
        if not there(a.models):
            tell("fetching")
            fetch(a.models)
        watch = Watch(Reader(a.models))
    except Exception as e:
        tell("failed", kind="models", why=f"{e.__class__.__name__}: {e}")
        return 1
    import av

    av.logging.set_level(av.logging.PANIC)
    name = "a file"
    try:
        source, name = (av.open(a.file), name) if a.file else open_camera(a.camera)
        told = -9.0
        for n, frame in enumerate(frames(source)):
            now = frame.time if a.file else time.monotonic()
            if n == 0:
                tell("ready", camera=name)
            watch.picture(now, frame)
            if now - told > 2:
                told = now
                tell("alive")
        if a.file:
            tell("done", looks=watch.looks)
            return 0
        tell("failed", kind="gone", camera=name)
    except NoCamera as e:
        tell("failed", kind=e.kind, camera=e.name, why=str(e))
    except Exception as e:  # unplugged, or taken by another program
        tell("failed", kind="gone", camera=name, why=f"{e.__class__.__name__}: {e}")
    return 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    certificates.use_this_computers()  # it fetches its models itself
    os._exit(main() or 0)  # without waiting for the thread that is reading
