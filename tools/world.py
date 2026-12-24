"""Makes the two files the globe draws and measures with (jarvis/globe.py, jarvis/hud/static/globe.js). Only needed to renew them:

    pip download --no-deps geonamescache==3.0.2 && unzip geonamescache-*.whl -d geonames
    npm pack world-atlas@2.0.2 && tar xzf world-atlas-*.tgz
    python tools/world.py geonames/geonamescache/data package/countries-50m.json

Coasts and borders are Natural Earth's (public domain). Towns are GeoNames' (geonames.org, CC BY 4.0).
"""
import json
import math
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent / "jarvis"
FINE = 0.04      # degrees a line may be off by, once it is made simpler
APART = 1.9      # degrees between the dots that fill the land
TOWN = 100_000   # people. Capitals are always in, and smaller towns in Jordan


def simpler(line: list, off: float) -> list:
    """Douglas-Peucker."""
    keep, todo = {0, len(line) - 1}, [(0, len(line) - 1)]
    while todo:
        a, b = todo.pop()
        (x1, y1), (x2, y2), far, at = line[a], line[b], 0, None
        long = math.hypot(x2 - x1, y2 - y1)
        for i in range(a + 1, b):
            x, y = line[i]
            d = abs((x2 - x1) * (y1 - y) - (x1 - x) * (y2 - y1)) / long if long else math.hypot(x - x1, y - y1)
            if d > far:
                far, at = d, i
        if far > off:
            keep.add(at)
            todo += [(a, at), (at, b)]
    return [line[i] for i in sorted(keep)]


def unrolled(ring: list) -> list:
    """The ring without its jump where the map's edge is, so that one across it is a shape like any other."""
    out = ring[:1]
    for x, y in ring[1:]:
        out.append((x - 360 * round((x - out[-1][0]) / 360), y))
    return out


def plain(name: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", name.strip().lower().replace("st.", "saint").replace("-", " ")) if not unicodedata.combining(c))


def area_and_middle(ring: list) -> tuple[float, float, float]:
    a = x = y = 0.0
    for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
        c = x1 * y2 - x2 * y1
        a, x, y = a + c, x + (x1 + x2) * c, y + (y1 + y2) * c
    return (abs(a / 2) * math.cos(math.radians(y / (3 * a))), x / (3 * a), y / (3 * a)) if a else (0.0, *ring[0])


def main(geonames: Path, atlas: Path):
    known = json.loads((geonames / "countries.json").read_text("utf-8"))
    code = {int(c["isonumeric"]): iso for iso, c in known.items()}
    topo = json.loads(atlas.read_text("utf-8"))
    (sx, sy), (tx, ty) = topo["transform"]["scale"], topo["transform"]["translate"]
    arcs, used = [], [0] * len(topo["arcs"])
    for arc in topo["arcs"]:
        x = y = 0
        line = []
        for dx, dy in arc:
            x, y = x + dx, y + dy
            line.append((x * sx + tx, y * sy + ty))
        arcs.append(line)
    lands = []  # (code or "", name, rings of arc numbers)
    for g in topo["objects"]["countries"]["geometries"]:
        rings = [r for p in ([g["arcs"]] if g["type"] == "Polygon" else g.get("arcs", [])) for r in p]
        for r in rings:
            for i in r:
                used[i if i >= 0 else ~i] += 1
        lands.append((code.get(int(g.get("id") or 0), ""), g["properties"]["name"], rings))
    full = [[unrolled([p for i in r for p in (arcs[i] if i >= 0 else arcs[~i][::-1])]) for r in rings] for _, _, rings in lands]

    def owner(x, y):
        for n, rings in enumerate(full):
            inside = False
            for r, (w, s, e, north) in zip(rings, boxes[n]):
                if w <= x <= e and s <= y <= north:
                    for (a, b), (c, d) in zip(r, r[1:]):
                        if (b > y) != (d > y) and x < (c - a) * (y - b) / (d - b) + a:
                            inside = not inside
            if inside:
                return n
        return None
    boxes = [[(min(x for x, _ in r), min(y for _, y in r), max(x for x, _ in r), max(y for _, y in r)) for r in rings] for rings in full]
    dots, lat = [], -60.0
    while lat < 83:
        step = APART / math.cos(math.radians(lat))
        lon = -180 + (round(lat / APART) % 2) * step / 2
        while lon < 180:
            n = next((n for x in (lon, lon + 360, lon - 360) if (n := owner(x, lat)) is not None), None)
            if n is not None:
                dots += [round(lon * 10), round(lat * 10), n]
            lon += step
        lat += APART * 0.87
    packed = []
    for line, n in zip(arcs, used):
        whole = [(round(x * 50), round(y * 50)) for x, y in simpler(line, FINE)] if n else []
        flat = [v for i, (x, y) in enumerate(whole) for v in ((x, y) if not i else (x - whole[i - 1][0], y - whole[i - 1][1]))]
        packed.append([int(n > 1), *flat])  # 1: a border between two countries, 0: a coast
    world = {"from": "Natural Earth, public domain", "arcs": packed, "lands": [[iso, sorted({i if i >= 0 else ~i for r in rings for i in r})] for iso, _, rings in lands], "dots": dots}
    (HERE / "hud" / "static" / "world.json").write_text(json.dumps(world, separators=(",", ":")), "utf-8")

    shapes = {}
    for (iso, _, _), rings in zip(lands, full):
        big = max(map(area_and_middle, rings), default=(0, 0, 0))
        if iso and big[0] > shapes.get(iso, (0,))[0]:
            shapes[iso] = big
    towns = json.loads((geonames / "cities15000.json").read_text("utf-8"))
    towns = list(towns.values()) if isinstance(towns, dict) else towns
    for iso in ("AN", "CS"):  # no longer countries
        del known[iso]
    known["KZ"]["capital"], known["TO"]["capital"], known["PW"]["capital"] = "Astana", "Nuku‘alofa", "Koror"
    known["MN"]["capital"], known["MO"]["capital"], known["MO"]["name"] = "Ulan Bator", "Macau", "Macau"
    capital = {(iso, plain(c["capital"])) for iso, c in known.items()}
    towns = [t for t in towns if t["population"] >= TOWN or (t["countrycode"], plain(t["name"])) in capital or t["countrycode"] == "JO"]
    zones = sorted({t["timezone"] for t in towns})
    rows = [[t["name"], t["countrycode"], round(t["latitude"], 3), round(t["longitude"], 3), zones.index(t["timezone"]), t["population"]] for t in sorted(towns, key=lambda t: -t["population"])]
    countries = {}
    for iso, c in sorted(known.items()):
        area, lon, lat = shapes.get(iso, (0, None, None))
        countries[iso] = [c["name"].strip(), c["capital"].strip(), *([round(lat, 2), round((lon + 180) % 360 - 180, 2), round(math.sqrt(area), 1)] if lat is not None else [None, None, 1])]
    text = json.dumps({"from": "GeoNames (geonames.org), CC BY 4.0", "zones": zones, "countries": countries}, ensure_ascii=False, separators=(",", ":"))[:-1]
    (HERE / "places.json").write_text(text + ',"towns":[\n' + ",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in rows) + "\n]}\n", "utf-8")
    print(f"{len(rows)} towns, {len(dots) // 3} dots, {sum(len(a) // 2 for a in packed)} points")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
