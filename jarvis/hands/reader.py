"""Finds a hand in a picture: 21 points on it, from Google's MediaPipe hand models, run on the processor of this computer.

The two models are the ONNX copies in OpenCV's model zoo (Apache 2.0). One finds palms, the other places the points. While a hand
is followed from one picture to the next, only the second has to run.
"""
from __future__ import annotations

import hashlib
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import numpy as np

_FROM = "https://media.githubusercontent.com/media/opencv/opencv_zoo/48b10fa505aeb51fbd127fc60a5c660040e823b7/models/"
MODELS = {  # name: (where, SHA-256)
    "palm": ("palm_detection_mediapipe/palm_detection_mediapipe_2023feb.onnx", "78ff51c38496b7fc8b8ebdb6cc8c1abb02fa6c38427c6848254cdaba57fcce7c"),
    "hand": ("handpose_estimation_mediapipe/handpose_estimation_mediapipe_2023feb.onnx", "db0898ae717b76b075d9bf563af315b29562e11f8df5027a1ef07b02bef6d81c"),
}
SURE_PALM, SURE_HAND = 0.6, 0.7


def there(folder: Path) -> bool:
    return all((folder / f"{name}.onnx").exists() for name in MODELS)


def fetch(folder: Path):
    """Download the models (8 MB, once). Nothing is kept that isn't exactly what is expected."""
    folder.mkdir(parents=True, exist_ok=True)
    for name, (where, sha) in MODELS.items():
        file = folder / f"{name}.onnx"
        if file.exists():
            continue
        with urllib.request.urlopen(_FROM + where, timeout=30) as r:
            data = r.read()
        if hashlib.sha256(data).hexdigest() != sha:
            raise OSError(f"{file.name} didn't arrive as it should have")
        part = file.with_suffix(".part")
        part.write_bytes(data)
        part.replace(file)


@dataclass
class Hand:
    points: np.ndarray   # 21 x 2, in pixels of the picture
    sure: float          # 0 to 1: that this is a hand
    right: float         # 0 to 1: that it is a right hand


def _spots() -> np.ndarray:
    """The middle of each place the palm model looks at, from 0 to 1."""
    out = []
    for cells, each in ((24, 2), (12, 6)):
        y, x = np.mgrid[0:cells, 0:cells]
        out.append(np.repeat(np.stack([x, y], -1).reshape(-1, 2) + 0.5, each, axis=0) / cells)
    return np.concatenate(out).astype(np.float32)


class Reader:
    def __init__(self, folder: Path):
        import onnxruntime as ort

        how = ort.SessionOptions()
        how.intra_op_num_threads = how.inter_op_num_threads = 1  # a little of one core, whatever else is going on
        how.add_session_config_entry("session.intra_op.allow_spinning", "0")
        self._palm, self._hand = (ort.InferenceSession(str(folder / f"{n}.onnx"), how, providers=["CPUExecutionProvider"]) for n in ("palm", "hand"))
        self._at = _spots()

    def palms(self, picture) -> list[tuple[np.ndarray, float]]:
        """Each palm in a PIL picture, biggest first: seven points on it, and its size, both in pixels."""
        w, h = picture.size
        side = max(w, h)
        small = np.zeros((192, 192, 3), np.float32)
        nw, nh = round(192 * w / side), round(192 * h / side)
        small[:nh, :nw] = np.asarray(picture.resize((nw, nh), 2), np.float32) / 255  # in the corner, so nothing has to be shifted back
        found, sure = self._palm.run(None, {"input_1": small[None]})
        sure = sure[0, :, 0]
        good = np.flatnonzero(sure > np.log(SURE_PALM / (1 - SURE_PALM)))
        good = good[np.argsort(-sure[good])]
        out: list[tuple[np.ndarray, float]] = []
        for i in good:
            points = (found[0, i, 4:].reshape(7, 2) / 192 + self._at[i]) * side
            size = float(found[0, i, 2:4].max() / 192 * side)
            if all(np.linalg.norm(points.mean(0) - p.mean(0)) > 0.5 * max(size, s) for p, s in out):  # not the same one again
                out.append((points, size))
        return sorted(out, key=lambda p: -p[1])

    def hand(self, picture, near) -> Hand | None:
        """The points of the hand in the square `near`: (middle, side, up), up being the way the fingers go."""
        middle, side, up = near
        across = np.array([-up[1], up[0]])
        k = side / 224
        corner = middle - across * side / 2 + up * side / 2
        # Pillow wants, for each point of the new picture, where it comes from in the old one.
        crop = picture.transform((224, 224), 0, (across[0] * k, -up[0] * k, corner[0], across[1] * k, -up[1] * k, corner[1]), 2)
        points, sure, right, _ = self._hand.run(None, {"input_1": np.asarray(crop, np.float32)[None] / 255})
        if sure[0, 0] < SURE_HAND:
            return None
        p = points[0].reshape(21, 3)[:, :2]
        return Hand(corner + p[:, :1] * across * k - p[:, 1:] * up * k, float(sure[0, 0]), float(right[0, 0]))


def _unit(v) -> np.ndarray:
    n = float(np.linalg.norm(v))
    return np.asarray(v, float) / n if n > 1e-6 else np.array([0.0, -1.0])


def around_palm(points: np.ndarray):
    """The square a whole hand is in, from the palm model's seven points."""
    up = _unit(points[2] - points[0])
    across = np.array([-up[1], up[0]])
    a, b = points @ across, points @ up
    side = max(np.ptp(a), np.ptp(b))
    middle = across * (a.max() + a.min()) / 2 + up * ((b.max() + b.min()) / 2 + 0.5 * side)
    return middle, side * 2.6, up


def around_hand(points: np.ndarray):
    """The same from the points of the hand a moment ago."""
    up = _unit(points[[5, 9, 13]].mean(0) - points[0])
    across = np.array([-up[1], up[0]])
    a, b = points @ across, points @ up
    side = max(np.ptp(a), np.ptp(b))
    return across * (a.max() + a.min()) / 2 + up * (b.max() + b.min()) / 2, side * 1.7, up


class Follower:
    """Follows one hand from picture to picture: a raised one, if there is one."""
    LOOK_ROUND = 4  # pictures between looks at the whole picture while a hand is followed

    def __init__(self, reader: Reader, raised=lambda points: True):
        """raised: whether these are the points of a hand held up, so that one on a chin or a desk isn't followed instead."""
        self.reader, self.raised = reader, raised
        self.last: np.ndarray | None = None
        self.up = 0       # how many hands are held up
        self._n = 0

    def look(self, picture) -> Hand | None:
        found = self.reader.hand(picture, around_hand(self.last)) if self.last is not None else None
        up = found is not None and self.raised(found.points)
        self._n += 1
        if found is None or self._n % (self.LOOK_ROUND if up else 2) == 0:
            hands = [h for h in (self.reader.hand(picture, around_palm(p)) for p, _ in self.reader.palms(picture)[:3]) if h]
            raised = [h for h in hands if self.raised(h.points)]
            self.up = max(len(raised), int(up))
            if not up and (raised or found is None):
                found = (raised or hands or [None])[0]
        self.last = found.points if found else None
        if not found:
            self.up = 0
        return found
