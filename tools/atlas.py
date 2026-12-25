"""Makes atlas.json, the map a mission shows near by (jarvis/hud/static/atlas.js). Only needed to renew it:

    get ne_10m_land, _lakes, _roads, _admin_0_boundary_lines_land, _populated_places, _admin_0_countries and _geography_marine_polys
    as .geojson from github.com/nvkelso/natural-earth-vector (v5.1.2, folder geojson) into one folder, the towns as tools/world.py says, then
    python tools/atlas.py folder geonames/geonamescache/data

Coasts, borders and roads are Natural Earth's (public domain). Towns are GeoNames' (geonames.org, CC BY 4.0).

The Earth in cells of ten degrees, as {"lon,lat": {land, lakes, borders, roads, main, towns}}. A line is points a thousandth of a degree
apart or more, written as in Google's encoded polylines: each step as one or more letters. A town is [name, lon, lat, how small, 0 to 10].
"""
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from world import HERE, simpler, unrolled

CELL, FINE = 10, 0.0025


def written(line: list) -> str:
    out, was = [], (0, 0)
    for x, y in line:
        now = (round(x * 1000), round(y * 1000))
        if now == was and out:
            continue
        for v in (now[0] - was[0], now[1] - was[1]):
            v = ~(v << 1) if v < 0 else v << 1
            while v >= 32:
                out.append(chr((32 | v & 31) + 63))
                v >>= 5
            out.append(chr(v + 63))
        was = now
    return "".join(out)


def cut(ring: list, axis: int, at: float, above: bool) -> list:
    """What of a ring is on one side of a line (Sutherland-Hodgman)."""
    out = []
    for p, q in zip(ring, ring[1:] + ring[:1]):
        inside, then = [(v[axis] >= at) == above or v[axis] == at for v in (p, q)]
        if inside:
            out.append(p)
        if inside != then:
            t = (at - p[axis]) / (q[axis] - p[axis])
            cross = [p[k] + t * (q[k] - p[k]) for k in (0, 1)]
            cross[axis] = at
            out.append(tuple(cross))
    return out


def lines_of(g: dict | None) -> list:
    if not g:
        return []
    c = g["coordinates"]
    return {"LineString": lambda: [c], "MultiLineString": lambda: c, "Polygon": lambda: c, "MultiPolygon": lambda: [r for p in c for r in p]}[g["type"]]()


def main(folder: Path, geonames: Path):
    cells: dict[str, dict] = {}

    def cell(i, j):
        return cells.setdefault(f"{(i + 18) % 36 - 18},{j}", {k: [] for k in ("land", "lakes", "borders", "roads", "main", "towns")})

    def got(name):
        return json.loads((folder / f"ne_10m_{name}.geojson").read_text("utf-8"))["features"]

    def fill(kind, rings, least=0.0):
        for ring in rings:
            ring = simpler(unrolled([tuple(p[:2]) for p in ring]), FINE)[:-1]
            if len(ring) < 3 or max(x for x, _ in ring) - min(x for x, _ in ring) < least:
                continue
            for i in range(math.floor(min(x for x, _ in ring) / CELL), math.floor(max(x for x, _ in ring) / CELL) + 1):
                strip = cut(cut(ring, 0, i * CELL, True), 0, (i + 1) * CELL, False)
                if len(strip) < 3:
                    continue
                for j in range(math.floor(min(y for _, y in strip) / CELL), math.floor(max(y for _, y in strip) / CELL) + 1):
                    part = cut(cut(strip, 1, j * CELL, True), 1, (j + 1) * CELL, False)
                    if len(part) > 2:
                        turn = 360 * (((i + 18) % 36 - 18 - i) // 36)
                        cell(i, j)[kind].append(written([(x + turn, y) for x, y in part]))

    def draw(kind, line, off=FINE):
        """In pieces, each in the cell where it starts and over its edge by one step."""
        line = simpler([tuple(p[:2]) for p in line], off)
        piece, of = [line[0]], None
        for p, q in zip(line, line[1:]):
            here = (math.floor((p[0] + q[0]) / 2 / CELL), math.floor((p[1] + q[1]) / 2 / CELL))
            if of not in (None, here):
                cell(*of)[kind].append(written(piece))
                piece = [p]
            of = here
            piece.append(q)
        if of:
            cell(*of)[kind].append(written(piece))

    fill("land", [r for f in got("land") for r in lines_of(f["geometry"])])
    fill("lakes", [r for f in got("lakes") for r in lines_of(f["geometry"])], 0.02)
    for f in got("admin_0_boundary_lines_land"):
        for line in lines_of(f["geometry"]):
            draw("borders", line)
    for f in got("roads"):
        kind = f["properties"]["type"]
        if "Ferry" not in kind:
            for line in lines_of(f["geometry"]):
                big = kind in ("Major Highway", "Beltway", "Bypass")
                draw("main" if big else "roads", line, FINE if big else 0.005)
    towns, near = [], {}
    for t in json.loads((geonames / "cities5000.json").read_text("utf-8")).values():
        small = next((n for people, n in ((3e6, 0), (1e6, 2), (3e5, 4), (1e5, 6), (3e4, 8), (12e3, 9)) if t["population"] >= people), 10)
        towns.append([t["name"], round(t["longitude"], 3), round(t["latitude"], 3), small])
        near.setdefault((round(t["longitude"]), round(t["latitude"])), []).append(towns[-1])
    for f in got("populated_places"):  # and the small ones far from any other
        p, (x, y) = f["properties"], f["geometry"]["coordinates"][:2]
        if all(math.hypot(t[1] - x, t[2] - y) > 0.4 for a in (-1, 0, 1) for b in (-1, 0, 1) for t in near.get((round(x) + a, round(y) + b), [])):
            towns.append([p["NAME"], round(x, 3), round(y, 3), int(p["SCALERANK"])])
    for t in sorted(towns, key=lambda t: t[3]):
        cell(math.floor(t[1] / CELL), math.floor(t[2] / CELL))["towns"].append(t)
    names = [[p["NAME"], round(p["LABEL_X"], 2), round(p["LABEL_Y"], 2), 0] for f in got("admin_0_countries") for p in [f["properties"]]]
    for f in got("geography_marine_polys"):
        ring = max(lines_of(f["geometry"]), key=len)
        x, y = (sum(p[k] for p in ring) / len(ring) for k in (0, 1))
        if f["properties"]["name"]:
            names.append([f["properties"]["name"], round(x, 2), round(y, 2), 1])
    cells = {k: {n: v for n, v in c.items() if v} for k, c in cells.items()}
    (HERE / "hud" / "static" / "atlas.json").write_text(json.dumps({"from": "Natural Earth, public domain; towns from GeoNames, CC BY 4.0", "cells": cells, "names": names}, ensure_ascii=False, separators=(",", ":")), "utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
