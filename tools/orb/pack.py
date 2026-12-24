"""Packs the frames film.js left in this folder into orb.webp. The last pictures fade into the first, so the loop has no join."""
import numpy as np
from PIL import Image

PICTURES, FADE = 96, 12

frames = [np.asarray(Image.open(f"f{i:03d}.png").convert("L").resize((320, 320), Image.LANCZOS)).astype(float) for i in range(PICTURES + FADE)]
out = []
for i in range(PICTURES):
    k = min(1.0, (i + 0.5) / FADE)
    frame = frames[i] if k == 1 else frames[i] * k + frames[PICTURES + i] * (1 - k)
    out.append(Image.fromarray(np.clip(frame, 0, 255).astype("uint8")))
out[0].save("orb.webp", save_all=True, append_images=out[1:], duration=83, loop=0, quality=50, method=4)
