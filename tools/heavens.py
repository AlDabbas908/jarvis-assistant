"""Makes the stars that jarvis/heavens.py names and the page draws (jarvis/hud/static/heavens.js). Only needed to renew them:

    npm pack d3-celestial@0.7.35 && tar xzf d3-celestial-*.tgz
    python tools/heavens.py package/data

Places, brightness and colours are the Hipparcos catalogue's, with the names, figures and Milky Way of d3-celestial
(Copyright (c) 2015 Olaf Frohn, BSD 3-Clause; its licence goes beside the file).
"""
import json
import shutil
import sys
from pathlib import Path

import numpy as np

STATIC = Path(__file__).resolve().parent.parent / "jarvis" / "hud" / "static"
FAINTEST = 5.2   # magnitude: about what a dark night shows. The brighter, the lower
NAMED = 2.8      # stars at least this bright keep their names
ALSO = {"Alcyone", "Albireo", "Megrez", "Alcor", "Thuban"}
UNSAID = {"Men", "Mula", "Navi", "Saik", "KeKouan", "Regor", "Tiaki"}  # hardly anyone's names for them, or words of their own
DUST = 2600      # specks of the Milky Way


def inside(x, y, rings: list):
    """Which of the points (x, y) lie in the outline."""
    hit = np.zeros(len(x), bool)
    for ring in rings:
        for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
            if y1 != y2 and abs(x1 - x2) < 180:
                hit ^= ((y1 > y) != (y2 > y)) & (x < (x2 - x1) * (y - y1) / (y2 - y1) + x1)
    return hit


def main(data: Path):
    def read(name):
        return json.loads((data / name).read_text(encoding="utf-8"))["features"]
    called = json.loads((data / "starnames.json").read_text(encoding="utf-8"))
    stars, names = [], []
    for s in sorted(read("stars.6.json"), key=lambda s: s["properties"]["mag"]):
        mag, (ra, dec), known = s["properties"]["mag"], s["geometry"]["coordinates"], called.get(str(s["id"]), {})
        if mag > FAINTEST:
            break
        name = known.get("name", "")
        if name and name not in UNSAID and (mag <= NAMED or name in ALSO) and name not in [n for _, n, _ in names]:
            names.append([len(stars) // 4, name, known.get("c", "")])
        stars += [round(ra % 360 * 100), round(dec * 100), round(mag * 10), round(float(s["properties"]["bv"] or 0.4) * 10)]
    lines = {}
    for f in read("constellations.lines.json"):
        lines.setdefault(f["id"], []).extend([[round(v * 10) for p in line for v in (p[0] % 360, p[1])] for line in f["geometry"]["coordinates"]])
    shapes = []
    for f in read("constellations.json"):
        p, (ra, dec) = f["properties"], f["geometry"]["coordinates"]
        if f["id"] not in [s[0] for s in shapes]:
            shapes.append([f["id"], p["name"].split(" Caput")[0], " ".join(p["en"].split()), int(p["rank"]), round(ra % 360, 1), round(dec, 1), lines.get(f["id"], [])])
    # The Milky Way comes as five outlines, one inside the other: more specks where more of them lie over each other.
    way = [[[(x, y) for x, y in ring] for part in f["geometry"]["coordinates"] for ring in part] for f in read("mw.json")]
    luck = np.random.default_rng(4)
    x, y = luck.uniform(-180, 180, 80_000), np.degrees(np.arcsin(luck.uniform(-1, 1, 80_000)))
    deep = sum(inside(x, y, rings).astype(int) for rings in way) / len(way)
    kept = np.flatnonzero(luck.random(len(x)) < deep ** 1.5)[:DUST]
    dust = [round(float(v) * 10) for i in kept for v in (x[i] % 360, y[i])]
    out = {"from": "Hipparcos stars, names and figures by way of d3-celestial (c) 2015 Olaf Frohn, BSD 3-Clause", "stars": stars, "names": names, "shapes": shapes, "dust": dust}
    (STATIC / "heavens.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    shutil.copy(data.parent / "LICENSE", STATIC / "heavens-LICENSE.txt")
    print(len(stars) // 4, "stars,", len(names), "named,", len(shapes), "constellations,", len(dust) // 2, "specks")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
