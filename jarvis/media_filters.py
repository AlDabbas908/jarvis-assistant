"""One streaming PyAV graph per input shape. Only a small copy goes through the blur."""
from __future__ import annotations

import av
import numpy as np

from . import media_photo
from .media_edits import RATIOS, dimensions


def _contain(size, into):
    w, h = size
    width, height = into
    return max(1, min(width, round(w * height / h))), max(1, min(height, round(h * width / w)))


def _rgb_effects(ops):
    # Clipping individual colours before another adjustment changes the result, especially in monochrome.
    brightness, contrast = ops.get("brightness", 1), ops.get("contrast", 1)
    high_gain = brightness * contrast > 1.25
    clipped = (brightness > 1 and "contrast" in ops) or ("mono" in ops and max(brightness, contrast) > 1)
    names = {"mono", "brightness", "contrast", "warmth", "sharpen", "blur"}
    if high_gain or clipped or ops.keys() & {"warmth", "sharpen", "blur"}:
        return {name: ops[name] for name in names if name in ops}


def _levels(frame, ops):
    """Match the photo controls in YUV. Contrast pivots about this frame's mean, not mid-grey."""
    frame.make_writable()
    y, u, v = (np.ndarray((p.height, p.width), np.uint8, buffer=p, strides=(p.line_size, 1)) for p in frame.planes)
    brightness, contrast = ops.get("brightness", 1), ops.get("contrast", 1)
    mean = y.mean() if contrast != 1 else 0
    black = 0 if frame.color_range == 2 else 16
    x = np.arange(256)
    light = ((x - mean) * contrast + mean - black) * brightness + black
    y[:] = light.round().clip(0, 255).astype(np.uint8)[y]
    if "mono" not in ops:
        chroma = ((x - 128) * brightness * contrast + 128).round().clip(0, 255).astype(np.uint8)
        u[:] = chroma[u]
        v[:] = chroma[v]


class Frames:
    """The filters here all produce exactly one frame per input, including the two halves of the overlay."""

    def __init__(self, size, tick):
        self.size, self.tick = size, tick
        self.key = self.graph = None

    def _after(self, previous, name, branch=0, **values):
        step = self.graph.add(name, **{k: str(v) for k, v in values.items()})
        previous.link_to(step, branch)
        return step

    def _scale(self, previous, size, branch=0):
        return self._after(previous, "scale", branch, w=size[0], h=size[1], flags="bilinear")

    def _crop(self, previous, size, crop):
        x, y = ((n - m) // 2 for n, m in zip(size, crop))
        return self._after(previous, "crop", w=crop[0], h=crop[1], x=x, y=y, exact=1)

    def _fitted(self, previous, size):
        # Match media_photo.fitted: centre a sharp, uncropped image over a soft, full-bleed copy.
        width, height = self.size
        tiny = tuple(max(1, round(96 * n / max(self.size))) for n in self.size)
        front = _contain(size, self.size)
        fork = self._after(previous, "split", outputs=2)
        back = self._crop(fork, size, _contain(tiny, size))
        back = self._scale(back, tiny)
        back = self._after(back, "format", pix_fmts="yuv444p")  # same blur radius on all three planes
        back = self._after(back, "gblur", sigma=6, steps=3)
        back = self._scale(back, self.size)
        back = self._after(back, "format", pix_fmts="yuv420p")
        over = self._after(back, "overlay", x=(width - front[0]) // 2, y=(height - front[1]) // 2)
        self._scale(fork, front, branch=1).link_to(over, 0, 1)
        return over

    def _build(self, frame, angle, ops):
        self.graph = av.filter.Graph()
        self.graph.threads = 2
        w, h = frame.width, frame.height
        step = self.source = self.graph.add_buffer(width=w, height=h, format=frame.format.name, time_base=self.tick)
        if angle in (90, 270):
            step = self._after(step, "transpose", dir="cclock" if angle == 90 else "clock")
            w, h = h, w
        if (angle == 180) != (ops.get("flip") == "horizontal"):
            step = self._after(step, "hflip")
        if (angle == 180) != (ops.get("flip") == "vertical"):
            step = self._after(step, "vflip")

        if "crop" in ops and "keep" not in ops:
            a, b = RATIOS[ops["crop"]]
            unit = min(w // a, h // b)
            if unit:
                crop = a * unit, b * unit
                step = self._crop(step, (w, h), crop)
                w, h = crop

        if (w, h) != self.size:
            different = abs(w / h - self.size[0] / self.size[1]) > .02
            if "keep" in ops or "crop" not in ops and different:
                step = self._fitted(step, (w, h))
            else:
                step = self._scale(step, self.size)
        step = self._after(step, "format", pix_fmts="yuv420p")
        self.rgb = _rgb_effects(ops)
        if "mono" in ops and not self.rgb:
            step = self._after(step, "lutyuv", u=128, v=128)
        self.sink = self._after(step, "buffersink")
        self.graph.configure()

    def apply(self, frame, angle, ops, pts):
        dimensions((frame.width, frame.height), video=True)
        key = frame.width, frame.height, frame.format.name, angle
        try:
            if key != self.key:
                self.key = key
                self._build(frame, angle, ops)
            if self.graph:
                frame.time_base, frame.pts = self.tick, pts
                self.source.push(frame)
                picture = self.sink.pull()
                if self.rgb:
                    return av.VideoFrame.from_image(media_photo.transform(picture.to_image(), self.rgb, video=True))
                if "brightness" in ops or "contrast" in ops:
                    _levels(picture, ops)
                return picture
        except (ValueError, AttributeError, av.FFmpegError):
            # Older PyAV builds may be missing a filter. Use the picture path for that input.
            self.source = self.sink = self.graph = None
        return None
