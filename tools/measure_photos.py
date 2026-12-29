"""Measure first pages on 320 drawings. Run python -m tools.measure_photos MODEL_FOLDER.

Uses verified, already downloaded weights and the free Noto Color Emoji font (OFL).
No files from Pictures, no network.
"""
from pathlib import Path
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from jarvis import photo_index, photo_model

OBJECTS = """🐶 dog
🚗 red car
🐈 cat
🦒 giraffe
🐢 turtle
🐬 dolphin
🐘 elephant
🐎 horse
🦋 butterfly
🐟 fish
🐸 frog
🐼 panda
🌴 palm tree
🌷 tulip
🌵 cactus
🌈 rainbow
🍕 pizza
🍌 banana
🍎 red apple
🍓 strawberry
🍔 burger
🎂 birthday cake
🎸 guitar
🎻 violin
⚽ soccer ball
🏀 basketball
🚲 bicycle
✈ airplane
⛵ sailboat
🚁 helicopter
🚂 train
🚌 bus
🏠 house
🏰 castle
⛺ tent
☂ umbrella
📷 camera
💻 laptop
🎈 balloon
🌋 volcano"""
ABSENT = ("rabbit camel tiger penguin owl zebra crab eagle rose chocolate sushi salad piano tennis "
          "truck motorcycle skyscraper bridge phone fireworks").split()


def drawings(font):
    backgrounds = ("white", "lightblue", "ivory", "lightgray", "wheat", "lavender", "mintcream", "pink")
    for row in OBJECTS.splitlines():
        symbol, name = row.split(" ", 1)
        icon = Image.new("RGBA", (150, 150))
        ImageDraw.Draw(icon).text((6, 8), symbol, font=font, embedded_color=True)
        icon = icon.crop(icon.getbbox())
        for i, bg in enumerate(backgrounds):
            image = Image.new("RGB", (320, 320), bg)
            shape = icon.resize(tuple(round(n * (258 - i * 15) / max(icon.size)) for n in icon.size))
            shape = shape.rotate((i % 3 - 1) * 10, expand=True)
            x, y = (320 - shape.width) // 2, (320 - shape.height) // 2
            image.paste(shape, (x + (i % 3 - 1) * 16, y), shape)
            yield name, image


def measure(folder, font):
    model = photo_model.Model(Path(folder), False, lambda: None)
    labels, images = zip(*drawings(ImageFont.truetype(font, 109)))
    vectors = np.stack([model.vector(image=image) for image in images])
    queries = list(dict.fromkeys(labels)) + ABSENT
    old = np.stack([model.vector(text="a photo of the " + q) for q in queries])
    current = np.stack([model.query("the " + q) for q in queries])
    for label, scores, floor in (("main", old @ vectors.T, .22), ("prompts", current @ vectors.T, .22),
                                 ("fixed", current @ vectors.T, .32), ("fixed", current @ vectors.T, .36),
                                 ("adaptive", current @ vectors.T, None)):
        found = wrong = false_alarms = 0
        for q, row in zip(queries, scores):
            rank = photo_index.Ranking(model, "", photo_index.Filters())
            for score in row:
                rank.observe(float(score))
            cutoff = floor or rank.cutoff()
            hits = [labels[i] for i in np.argsort(-row)[:photo_index.LIMIT] if row[i] >= cutoff]
            found += hits.count(q)
            wrong += len(hits) - hits.count(q)
            false_alarms += bool(hits) and q in ABSENT
        print(label, floor, "correct", found, "wrong", wrong, "empty queries with hits", false_alarms)


if __name__ == "__main__":
    measure(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf")
