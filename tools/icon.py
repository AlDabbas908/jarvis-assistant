"""Makes Jarvis's icon, for Windows, the Mac and the page's own tab: python tools/icon.py  (needs Pillow, numpy, Node and Playwright)

It is his hologram on a dark tile. The hologram's thousands of strokes turn to dust when it is small, so under 64 pixels it is drawn
again as what can still be read: his ring, the swirl in him and his bright middle."""
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "jarvis/hud/static/icon"
SMALL = 64  # below this, the simple drawing


def tile(size: int, margin: float) -> tuple[Image.Image, Image.Image]:
    """The dark tile, and its shape. margin: the empty share on each side (macOS wants its icons smaller than their square)."""
    big = size * 4
    shape = Image.new("L", (big, big))
    at = round(big * margin)
    ImageDraw.Draw(shape).rounded_rectangle((at, at, big - at - 1, big - at - 1), radius=round((big - 2 * at) * 0.225), fill=255)
    y, x = np.mgrid[0:size, 0:size] / size - 0.5
    near = np.clip(1 - np.hypot(x, y) / 0.62, 0, 1)[..., None] ** 1.6
    ground = np.array([9, 9, 13]) * (1 - near) + np.array([58, 31, 10]) * near
    return Image.fromarray(ground.astype("uint8"), "RGB"), shape.resize((size, size), Image.LANCZOS)


def add(under: Image.Image, *lights) -> Image.Image:
    total = np.asarray(under, dtype="float32")
    for light, strength in lights:
        total = total + np.asarray(light, dtype="float32") * strength
    return Image.fromarray(np.clip(total, 0, 255).astype("uint8"), "RGB")


def detailed(size: int, him: Image.Image, margin: float) -> Image.Image:
    ground, shape = tile(size, margin)
    fills = round(size * (1 - 2 * margin) * 1.02)
    him = him.crop((125, 125, 975, 975)).resize((fills, fills), Image.LANCZOS)
    light = Image.new("RGB", (size, size))
    light.paste(him, ((size - fills) // 2, (size - fills) // 2))
    glow = lambda share: light.filter(ImageFilter.GaussianBlur(size * share))
    out = add(ground, (light, 1.2), (glow(0.006), 0.7), (glow(0.03), 0.55))
    out.putalpha(shape)
    return out


def simple(size: int, margin: float = 0.0) -> Image.Image:
    big = 768
    light = Image.new("RGB", (big, big))
    d, mid = ImageDraw.Draw(light), big / 2
    circle = lambda r, x=mid, y=mid: (x - r, y - r, x + r, y + r)
    few = size <= 20
    wide = 74 if few else 58
    d.ellipse(circle(322), outline=(255, 178, 66), width=wide)
    # the swirl: half a turn round from below, thinning into his middle
    for k in range(400):
        t = k / 399
        a, r = np.pi * (0.02 + 1.12 * t), 196 * (1 - 0.72 * t ** 1.7)
        w = (40 if few else 34) * (1 - 0.45 * t)
        d.ellipse(circle(w, mid + r * np.cos(a), mid + r * np.sin(a)), fill=(255, 146, 34))
    d.ellipse(circle(92 if few else 78), fill=(255, 240, 206))
    ground, shape = tile(size, margin)
    glow = light.filter(ImageFilter.GaussianBlur(26))
    lit = add(Image.new("RGB", (big, big)), (light, 1.0), (glow, 0.18)).resize((size, size), Image.LANCZOS)
    out = add(ground, (lit, 1.0))
    out.putalpha(shape)
    return out


def main():
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["node", str(HERE / "icon.js"), str(Path(tmp) / "him.png")], check=True)
        him = Image.open(Path(tmp) / "him.png").convert("RGB")
    draw = lambda size, margin=0.0: simple(size, margin) if size < SMALL else detailed(size, him, margin)
    OUT.mkdir(parents=True, exist_ok=True)
    windows = [draw(s) for s in (256, 128, 96, 64, 48, 40, 32, 24, 20, 16)]
    windows[0].save(OUT / "jarvis.ico", sizes=[i.size for i in windows], append_images=windows[1:])
    mac = [draw(s, 0.095) for s in (512, 256, 128, 64, 32, 16)]
    mac[0].save(OUT / "jarvis.icns", append_images=mac[1:])
    windows[0].save(OUT / "jarvis.png")
    if len(sys.argv) > 1:  # all of them side by side, to look at
        sheet = Image.new("RGB", (1180, 560), (236, 238, 242))
        sheet.paste((38, 40, 46), (0, 290, 1180, 560))
        for y in (10, 300):
            x = 10
            for i in (*windows, mac[1]):
                sheet.paste(i, (x, y), i)
                x += i.width + 16
        sheet.save(sys.argv[1])


if __name__ == "__main__":
    main()
