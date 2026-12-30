"""What the workshop's lines of text (workshop_shapes.py) come to: closed solids, joined and cut by Manifold (Apache 2.0,
https://github.com/elalish/manifold), measured, checked for what a 3D printer can't make, drawn in light, and written as the files a slicer reads.

A design is {name, about, stands, scale, sizes: [{name, value, unit, side}], parts: [{name, piece, tone, shapes: [lines]}]}, in millimetres,
with y up and the table at y 0. A printer's files have z up.
"""
from __future__ import annotations

import base64
import math
import re
import struct
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from xml.sax.saxutils import quoteattr

from . import file_io, scan_kept
from .solid_shapes import TONES, CantBuild
from .workshop_shapes import _WORDS, LARGEST, LETTERS, called, read_shape

MOST_PARTS, MOST_SHAPES, MOST_SIZES, MOST_PIECES, MOST_ALL = 12, 24, 10, 6, 600
SMALLEST = 4                        # mm, for the whole thing
MOST_WORK = 1500                    # what a design may add up to (see _work), or it would keep him busy for minutes
MOST_TRIANGLES = 60_000             # more than that is slow to draw and to write
THIN = 0.8                          # mm: two lines of an ordinary nozzle. Less than that doesn't print, or snaps
THIN_SHARE = 0.03                   # how much of the surface may be on something thinner, as the edge of a wedge always is
STEEP = math.cos(math.radians(44))  # an underside flatter than this needs something under it
PLA = 1.24 / 1000                   # g in a mm3
LEVELS = 38                         # lines of light up its height, like the layers it is printed in
SHARP = math.cos(math.radians(28))  # where two faces meet at more than this there is an edge to draw
DIPS = 3                            # mm: what is this little under the table is cut off level with it
ROW = 210                           # mm: how wide a row of pieces may get there
GAP = 6                             # mm between two pieces on the printer's plate
UNITS = ("mm", "degrees", "count")
SIDES = ("width", "height", "depth", "")
PEN = 1.0                           # how wide a stroke of a letter is, of the six it is high
SAMPLES = 700


class NoKernel(RuntimeError):
    """Manifold isn't installed."""


def _kernel():
    try:
        import manifold3d
    except ImportError as e:
        raise NoKernel("manifold3d isn't installed") from e
    return manifold3d


@dataclass
class Piece:
    """What is printed in one go."""
    name: str
    solid: object                   # a Manifold, as it stands in the design
    lay: tuple = ((1, 0, 0), (0, 0, -1), (0, 1, 0))  # how it is turned to lie on the printer's plate
    supports: bool = False
    apart: tuple = (0.0, 0.0, 0.0)  # how far it goes when the design is taken apart


@dataclass
class Built:
    design: dict
    pieces: list[Piece]
    owners: dict[int, int]          # which part each surface came from
    low: tuple
    high: tuple
    grams: float

    @property
    def size(self) -> tuple[float, float, float]:
        """Width, height and depth in mm."""
        return tuple(round(b - a, 1) for a, b in zip(self.low, self.high))


# ---------- one shape as a solid ----------
def _round(r: float) -> int:
    """How many sides a circle of that radius gets: no more than 0.04 mm off, which no printer shows."""
    return max(24, min(96, 4 * math.ceil(math.pi / math.sqrt(2 * 0.04 / max(r, 0.05)) / 4)))


def _smooth(p: list, n: int, closed: bool = False) -> list:
    """A flowing line through the points (Catmull-Rom), as solid.js draws it."""
    k, out = len(p), []
    for i in range(k if closed else k - 1):
        a, b, c, d = (p[(i + j) % k] for j in (-1, 0, 1, 2)) if closed else (p[max(0, i - 1)], p[i], p[i + 1], p[min(k - 1, i + 2)])
        for s in range(n):
            t = s / n
            out.append([v + 0.5 * t * (c[j] - a[j] + t * (2 * a[j] - 5 * v + 4 * c[j] - d[j] + t * (3 * (v - c[j]) + d[j] - a[j]))) for j, v in enumerate(b)])
    return out if closed else [*out, list(p[-1])]


def _along(solid, axis: int, at):
    """What was made up along z, along that axis instead, at that place."""
    turns = {0: ((0, 0, 1), (1, 0, 0), (0, 1, 0)), 1: ((0, 1, 0), (0, 0, 1), (1, 0, 0)), 2: ((1, 0, 0), (0, 1, 0), (0, 0, 1))}[axis]
    return solid.transform([[*row, at[i]] for i, row in enumerate(turns)])


def _text(m, words: str, high: float):
    """The letters as a flat outline, their middle at 0 0."""
    unit = high / (6 + PEN)
    dot, x, out = m.CrossSection.circle(PEN / 2 * unit, quality=20), 0.0, []
    for ch in words:
        if ch == " ":
            x += 3
            continue
        for line in LETTERS[ch]:
            at = [dot.translate(((x + a) * unit, b * unit)) for a, b in line]
            out += [m.CrossSection.batch_hull(list(pair)) for pair in zip(at, at[1:])] or at
        x += max(a for line in LETTERS[ch] for a, _ in line) + 2
    flat = m.CrossSection.batch_boolean(out, m.OpType.Add)
    x0, y0, x1, y1 = flat.bounds()
    return flat.translate((-(x0 + x1) / 2, -(y0 + y1) / 2))


_FACES = {"front": ((1, 0, 0), (0, 1, 0), (0, 0, 1)), "back": ((-1, 0, 0), (0, 1, 0), (0, 0, -1)), "right": ((0, 0, 1), (0, 1, 0), (-1, 0, 0)),
          "left": ((0, 0, -1), (0, 1, 0), (1, 0, 0)), "top": ((1, 0, 0), (0, 0, 1), (0, -1, 0))}


def _solid(m, s: dict):
    k = s["k"]
    if k == "box":
        size, r = s["size"], s["r"]
        if s["soft"] and r > 0:
            most = min(size) / 2 if s["soft"] == "round" else min(v for i, v in enumerate(size) if i != s["a"]) / 2
            r = min(r, most * 0.999)
            if s["soft"] == "round":
                ball = m.Manifold.sphere(r, quality=max(24, _round(r) // 4 * 4))
                x, y, z = (v / 2 - r for v in size)
                made = m.Manifold.batch_hull([ball.translate((i * x, j * y, l * z)) for i in (-1, 1) for j in (-1, 1) for l in (-1, 1)])
                have = made.bounding_box()
                made = made.scale([v / (have[i + 3] - have[i]) for i, v in enumerate(size)])  # a ball of flat sides is a hair too small
            else:
                a = s["a"]
                flat = m.CrossSection.square((size[(a + 1) % 3] - 2 * r, size[(a + 2) % 3] - 2 * r), True).offset(r, m.JoinType.Round, quality=_round(r))
                made = _along(flat.extrude(size[a]).translate((0, 0, -size[a] / 2)), a, (0, 0, 0))
        else:
            made = m.Manifold.cube(size, True)
        made = made.translate(s["at"])
    elif k == "lathe":
        line = _smooth(s["p"], 8) if s["smooth"] else s["p"]
        ends = [a for a, _ in s["p"]]
        line = [(max(0.0, r), min(max(ends), max(min(ends), a))) for a, r in line]  # a flowing line swings past its ends
        if math.dist(line[0], line[-1]) > 1e-6:  # not a closed outline of its own: solid from there to the axis
            line = [(0.0, line[0][1]), *line, (0.0, line[-1][1])]
        flat = m.CrossSection.non_zero([line if _area(line) > 0 else line[::-1]]).simplify(0.02)
        made = _along(flat.revolve(quality=_round(max(r for r, _ in line))), s["a"], s["at"])
    elif k == "tube":
        path = _smooth(s["p"], max(4, min(12, math.ceil(70 / len(s["p"]))))) if s["smooth"] and len(s["p"]) > 2 else s["p"]
        a, b, last = *s["r"], len(path) - 1
        balls = [m.Manifold.sphere(a + (b - a) * i / last, quality=min(48, _round(max(a, b)))).translate(q) for i, q in enumerate(path)]
        made = m.Manifold.batch_boolean([m.Manifold.batch_hull([p, q]) for p, q in zip(balls, balls[1:])], m.OpType.Add)
    elif k == "plate":
        line = _smooth(s["p"], max(3, min(12, math.ceil(90 / len(s["p"])))), closed=True) if s["smooth"] else s["p"]
        line = [[min(max(v, min(q[i] for q in s["p"])), max(q[i] for q in s["p"])) for i, v in enumerate(p)] for p in line]  # it never swings past its outermost points, so a flat foot stays flat
        # the outline is given in the order x, y, z, and _along has the next axis round first
        line = [(b, a) for a, b in line] if s["a"] == 1 else line
        flat = m.CrossSection.non_zero([line if _area(line) > 0 else line[::-1]])
        made = _along(flat.extrude(s["thick"]).translate((0, 0, -s["thick"] / 2)), s["a"], s["at"])
    elif k == "ball":
        r = max(s["size"])
        made = m.Manifold.sphere(1, quality=_round(r)).scale(s["size"]).translate(s["at"])
    elif k == "ring":
        bar = m.CrossSection.circle(s["thick"], quality=_round(s["thick"])).translate((s["r"], 0))
        made = _along(bar.revolve(quality=_round(s["r"] + s["thick"])), s["a"], s["at"])
    elif k == "scan":
        made = scan_kept.solid(m, s["scan"], s["at"], s["high"])
    else:
        made = _text(m, s["text"], s["high"]).extrude(s["thick"]).translate((0, 0, -s["thick"] / 2))
        turn = _FACES[s["face"]]
        made = made.transform([[*row, s["at"][i]] for i, row in enumerate(turn)])
    if any(s["turn"]):
        box = made.bounding_box()
        mid = [(box[i] + box[i + 3]) / 2 for i in range(3)]
        made = made.translate([-v for v in mid]).rotate(s["turn"]).translate(mid)
    for again in s["repeat"]:
        if "by" in again:
            copies = [made.translate([i * v for v in again["by"]]) for i in range(again["n"])]
        else:
            copies = [made.rotate([360 * i / again["n"] if j == again["around"] else 0 for j in range(3)]) for i in range(again["n"])]
        made = m.Manifold.batch_boolean(copies, m.OpType.Add)
    return made


def _area(line) -> float:
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(line, [*line[1:], line[0]])) / 2


# ---------- the whole design ----------
def _work(s: dict) -> int:
    """How much there is to one shape, roughly: a flowing or a round one has many more faces than a plain one."""
    return {"box": 12 if s.get("round") else 2, "ball": 12, "ring": 12, "scan": 100, "tube": 4 * len(s.get("p", ())), "lathe": len(s.get("p", ())) * (3 if s.get("smooth") else 1), "plate": len(s.get("p", ()))}.get(s["k"], 2 * len(s.get("text", "")))


def tidy(design: dict) -> dict:
    """A design as a model or the kept file gives it, with only what belongs in one. Raises CantBuild."""
    def words(v, most: int) -> str:
        return re.sub(r"\s+", " ", str(v or "")).strip()[:most]
    try:
        sizes, seen = [], set()
        for s in list(design.get("sizes") or []):
            name, value = words(s["name"], 30), float(s["value"])
            if not re.fullmatch(r"[a-z][a-z0-9_]*", called(name)) or called(name) in _WORDS | {"sin", "cos", "tan", "sqrt", "min", "max"}:
                raise CantBuild(f"a size can't be called {name!r}")
            if called(name) in seen:
                raise CantBuild(f"two sizes are called {name!r}")
            if not math.isfinite(value):
                raise CantBuild(f"the size {name!r} isn't a number")
            seen.add(called(name))
            value = round(value) if s.get("unit") == "count" else value
            sizes.append({"name": name, "value": round(value, 3), "unit": s.get("unit") if s.get("unit") in UNITS else "mm", "side": s.get("side") if s.get("side") in SIDES else ""})
        if len(sizes) > MOST_SIZES:
            raise CantBuild(f"at most {MOST_SIZES} sizes, not {len(sizes)}")
        parts = [{"name": words(p["name"], 32), "piece": words(p.get("piece"), 32), "tone": p.get("tone") if p.get("tone") in TONES else "gold", "shapes": [str(x)[:4000] for x in p["shapes"]]} for p in design["parts"]]
        scale = float(design.get("scale") or 1)
    except (KeyError, TypeError, ValueError, AttributeError) as e:
        if isinstance(e, CantBuild):
            raise
        raise CantBuild(f"it isn't written as asked ({e.__class__.__name__}: {str(e)[:80]})") from e
    if not 1 <= len(parts) <= MOST_PARTS:
        raise CantBuild(f"1 to {MOST_PARTS} parts, not {len(parts)}")
    if any(not p["name"] for p in parts) or len({p["name"].lower() for p in parts}) < len(parts):
        raise CantBuild("every part needs a name of its own")
    if any(not 1 <= len(p["shapes"]) <= MOST_SHAPES for p in parts):
        raise CantBuild(f"every part has 1 to {MOST_SHAPES} shapes")
    if not 0.05 <= scale <= 20:
        raise CantBuild("that is too far from the size it was drawn at")
    return {"name": words(design.get("name"), 40) or "Design", "about": words(design.get("about"), 300), "stands": bool(design.get("stands", True)), "scale": round(scale, 4), "sizes": sizes, "parts": parts}


def build(design: dict) -> Built:
    """The solids of a design. Raises CantBuild, saying what is wrong for whoever wrote it, or NoKernel."""
    m, design = _kernel(), tidy(design)
    sizes, owners, wrong = {called(s["name"]): s["value"] for s in design["sizes"]}, {}, []
    adds, cuts, count, work, names = {}, {}, 0, 0, {}
    for n, p in enumerate(design["parts"]):
        piece = p["piece"].lower()
        names.setdefault(piece, p["piece"] or design["name"])
        for line in p["shapes"]:
            try:
                s = read_shape(line, sizes)
                count += math.prod(r["n"] for r in s["repeat"])
                work += math.prod(r["n"] for r in s["repeat"]) * _work(s)
                if work > MOST_WORK:
                    raise CantBuild("too much detail to work out: use fewer copies, and fewer points in them")
                if count > MOST_ALL:
                    raise CantBuild(f"over {MOST_ALL} shapes with their copies: use fewer")
                made = _solid(m, s)
                if made.is_empty() or made.volume() <= 0:
                    raise CantBuild(f"{line!r} comes to nothing")
                made = made.as_original()
                owners[made.original_id()] = n
                (cuts if s["cut"] else adds).setdefault(piece, []).append(made)
            except CantBuild as e:
                wrong.append(f"{p['name']}: {e}")
            except m.ManifoldError as e:
                wrong.append(f"{p['name']}: {line!r} can't be made ({str(e)[:80]})")
    if lone := set(cuts) - set(adds):
        wrong.append(f"the piece {names[lone.pop()]!r} is only cuts")
    if len(adds) > MOST_PIECES:
        wrong.append(f"{len(adds)} separate pieces, and {MOST_PIECES} are the most: parts of one piece have the same `piece`")
    if wrong:
        raise CantBuild("; ".join(wrong[:8]))
    pieces = []
    for key, solids in adds.items():
        whole = m.Manifold.batch_boolean(solids, m.OpType.Add)
        if key in cuts:
            whole = whole - m.Manifold.batch_boolean(cuts[key], m.OpType.Add)
        if whole.is_empty():
            raise CantBuild(f"nothing is left of {names[key]} once it is cut")
        whole = whole.simplify(0.004)
        if design["stands"] and -DIPS < whole.bounding_box()[1] < 0:  # a flowing outline swings a little past its corners
            whole = whole.trim_by_plane((0, 1, 0), 0)
        if design["scale"] != 1:
            whole = whole.scale([design["scale"]] * 3)
        loose = sorted(whole.decompose(), key=lambda x: -x.volume())
        crumbs = [x for x in loose[1:] if x.volume() < max(1.0, 0.002 * loose[0].volume())]
        if len(loose) - len(crumbs) > 1:
            where = loose[1].bounding_box()
            raise CantBuild(f"{names[key]} is in {len(loose) - len(crumbs)} parts that don't touch: one of them is loose around {' '.join(f'{(where[i] + where[i + 3]) / 2:.0f}' for i in range(3))}. Let them run into each other by 1 mm, or make it a piece of its own")
        pieces.append(Piece(names[key], loose[0] if crumbs else whole))
    if sum(x.solid.num_tri() for x in pieces) > MOST_TRIANGLES:
        raise CantBuild("too much detail to draw or to print: use fewer copies and smooth shapes")
    boxes = [x.solid.bounding_box() for x in pieces]
    low, high = tuple(min(b[i] for b in boxes) for i in range(3)), tuple(max(b[i + 3] for b in boxes) for i in range(3))
    built = Built(design, pieces, owners, low, high, sum(x.solid.volume() for x in pieces) * PLA)
    _spread(built)
    for x in pieces:
        _lay(x)
    return built


def _spread(built: Built):
    """Where the pieces go when it is taken apart: away from the biggest, along the way they are furthest from each other."""
    if len(built.pieces) < 2:
        return
    mids = [[(b[i] + b[i + 3]) / 2 for i in range(3)] for b in (x.solid.bounding_box() for x in built.pieces)]
    home = max(range(len(mids)), key=lambda i: built.pieces[i].solid.volume())
    away = {}
    for i, x in enumerate(built.pieces):
        if i == home:
            continue
        d = [a - b for a, b in zip(mids[i], mids[home])]
        axis = max(range(3), key=lambda k: abs(d[k]) + (0.5 if k == 1 else 0))
        way = 1 if d[axis] >= 0 else -1
        far = max(built.size) * 0.45
        n = away[axis, way] = away.get((axis, way), 0) + 1
        x.apart = tuple(round(way * far * n, 2) if k == axis else 0.0 for k in range(3))


# ---------- whether a printer can make it ----------
def _faces(solid):
    """(corners, the way each faces, how big each is) of its triangles."""
    import numpy as np

    mesh = solid.to_mesh()
    p = np.asarray(mesh.vert_properties)[:, :3].astype(float)[np.asarray(mesh.tri_verts)]
    n = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    size = np.linalg.norm(n, axis=1)
    keep = size > 1e-9
    return p[keep], n[keep] / size[keep, None], size[keep] / 2


_LAYS = {"up": ((1, 0, 0), (0, 0, -1), (0, 1, 0)), "on its back": ((1, 0, 0), (0, 1, 0), (0, 0, 1)), "on its face": ((-1, 0, 0), (0, 1, 0), (0, 0, -1)),
         "on its left": ((0, 0, -1), (0, 1, 0), (1, 0, 0)), "on its right": ((0, 0, 1), (0, 1, 0), (-1, 0, 0)), "upside down": ((1, 0, 0), (0, 0, 1), (0, -1, 0))}


def _lay(piece: Piece):
    """Turn it so that as little as can be hangs in the air while it is printed. As it stands, unless another way is clearly better."""
    p, n, size = _faces(piece.solid)
    best = None
    for row in _LAYS.values():
        up = row[2]
        high, facing = p @ up, n @ up
        floor = high.min()
        down = (facing < -0.999) & (high.max(axis=1) < floor + 0.05)
        foot = size[down].sum()
        hangs = (size * -facing)[(facing < -STEEP) & ~down & (high.mean(axis=1) > floor + 0.3)].sum()
        cost = hangs + (400 if foot < 40 else 0) - 0.02 * min(foot, 4000)  # something to stand on while it is made
        if best is None or cost < best[0] - 60:
            best = (cost, row, hangs)
    piece.lay, piece.supports = best[1], bool(best[2] > max(120, 0.03 * size.sum()))


def _too_thin(solid) -> tuple[float, float, list] | None:
    """(how thin, how much of its surface, where) if too much of it is thinner than a printer can make."""
    import numpy as np

    p, n, size = _faces(solid)
    if not len(p):
        return None
    pick, share = np.random.default_rng(3), size / size.sum()
    at, thin, found = pick.choice(len(p), SAMPLES, p=share), 0, []
    a, b = pick.random(SAMPLES), pick.random(SAMPLES)
    a, b = np.where(a + b > 1, 1 - a, a), np.where(a + b > 1, 1 - b, b)
    start = p[at, 0] + a[:, None] * (p[at, 1] - p[at, 0]) + b[:, None] * (p[at, 2] - p[at, 0])
    reach = 2 * THIN
    for q, way in zip(start - n[at] * 1e-3, n[at]):
        hits = solid.ray_cast(tuple(q), tuple(q - way * reach))
        first = min(hits, key=lambda h: h.distance, default=None)
        if first and first.distance * reach < THIN - 0.02 and float(np.dot(first.normal, way)) < -0.7:  # the far side of a wall, not the next side of a corner
            thin += 1
            found.append((first.distance * reach, q))
    if thin / SAMPLES <= THIN_SHARE:
        return None
    found.sort(key=lambda f: f[0])
    thick, where = found[len(found) // 2]
    return thick, thin / SAMPLES, [round(float(v)) for v in where]


def check(built: Built) -> list[str]:
    """What is wrong with it, for whoever wrote it: nothing if it can be printed and does what it should."""
    m, out, size = _kernel(), [], built.size
    if max(size) < SMALLEST:
        out.append(f"it is only {max(size):g} mm across: sizes are millimetres")
    if max(size) > LARGEST:
        out.append(f"it is {max(size):.0f} mm long, and {LARGEST} is the most: sizes are millimetres")
    scanned = scan_kept.scans_in(built.design)  # a real thing is as thin as it is, and stands as it stood
    for x in built.pieces if not scanned else ():
        if thin := _too_thin(x.solid):
            out.append(f"{x.name} is only {thin[0]:.1f} mm thick in places, such as around {' '.join(map(str, thin[2]))}. Under {THIN} mm it can't be printed, and walls want 1.6 or more")
    for i, x in enumerate(built.pieces):
        for y in built.pieces[i + 1:]:
            both = (x.solid ^ y.solid).volume()
            if both > max(2.0, 0.002 * min(x.solid.volume(), y.solid.volume())):
                out.append(f"{x.name} and {y.name} are in the same place by {both:.0f} mm3, so they wouldn't go together. Leave 0.3 mm between pieces that fit in each other")
    if built.design["stands"] and not out and not scanned:
        whole = m.Manifold.batch_boolean([x.solid for x in built.pieces], m.OpType.Add)
        if tips := _tips(whole):
            out.append(tips)
    return out


def _tips(solid) -> str:
    """Why it would fall over where it stands, or ""."""
    import numpy as np

    p, _, _ = _faces(solid)
    each = np.einsum("ij,ij->i", p[:, 0], np.cross(p[:, 1], p[:, 2])) / 6
    middle = (p.sum(axis=1) / 4 * each[:, None]).sum(axis=0) / each.sum()
    pts = p.reshape(-1, 3)
    low = pts[:, 1].min()
    foot = pts[pts[:, 1] < low + 0.3][:, [0, 2]]
    flat = _kernel().CrossSection.hull_points(foot)
    if flat.is_empty() or flat.area() < 4:
        return "it has nothing flat to stand on. Give it a flat foot, or say stands: false if it hangs, is worn or is held"
    if not flat.offset(-min(1.5, 0.04 * max(np.ptp(foot, axis=0)))).winding_number([(middle[0], middle[2])])[0]:
        return f"it would fall over: its weight is over x {middle[0]:.0f} z {middle[2]:.0f}, outside its foot. Make the foot reach further that way, or say stands: false if it hangs, is worn or is held"
    return ""


# ---------- in light ----------
def drawing(built: Built) -> dict:
    """What workshop.js draws: for each piece its strokes (from, to, the way they face, light, part), the points of its surface (where, and the
    way it faces there) and its faces (three points, part). Places are whole numbers, 32000ths of `unit` from the middle."""
    import numpy as np

    mid = np.array([(a + b) / 2 for a, b in zip(built.low, built.high)])
    unit = max(1e-6, max(built.size) / 2)
    step, pieces = built.size[1] / LEVELS, []
    scanned = np.array(scan_kept.of_scans(built.design))
    for x in built.pieces:
        mesh = x.solid.to_mesh()
        v, tri = np.asarray(mesh.vert_properties)[:, :3].astype(float), np.asarray(mesh.tri_verts).astype(int)
        runs, ids = list(mesh.run_index), list(mesh.run_original_id)
        owner = np.zeros(len(tri), int)
        for i, k in enumerate(ids):
            owner[runs[i] // 3:runs[i + 1] // 3] = built.owners.get(int(k), 0)
        p = v[tri]
        n = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
        long = np.linalg.norm(n, axis=1)
        n = n / np.maximum(long, 1e-12)[:, None]
        # where two faces meet sharply
        a, b = tri.ravel(), np.roll(tri, -1, axis=1).ravel()
        face = np.repeat(np.arange(len(tri)), 3)
        order = np.lexsort((a > b, np.maximum(a, b), np.minimum(a, b)))
        one, two = order[::2], order[1::2]
        f, g = face[one], face[two]
        turn = np.einsum("ij,ij->i", n[f], n[g])
        sharp = (turn < SHARP) & ~(scanned[owner[f]] & scanned[owner[g]]) & (long[f] > 1e-9) & (long[g] > 1e-9)
        way = n[f] + n[g]
        way /= np.maximum(np.linalg.norm(way, axis=1), 1e-6)[:, None]
        edges = np.hstack([v[a[one]], v[b[one]], way, np.where(turn < 0.6, 1.0, 0.7)[:, None], owner[f][:, None]])[sharp]
        # and level lines, as it would be printed
        rows = [edges]
        lowest, highest = p[:, :, 1].min(axis=1), p[:, :, 1].max(axis=1)
        for k in range(LEVELS):
            y = built.low[1] + (k + 0.5) * step
            on = np.flatnonzero((lowest < y) & (highest >= y) & (np.abs(n[:, 1]) < 0.985))
            if not len(on):
                continue
            q, ends = p[on], []
            over = q[:, :, 1] >= y
            for i in range(3):
                j = (i + 1) % 3
                cross = over[:, i] != over[:, j]
                t = np.where(cross, (y - q[:, i, 1]) / np.where(cross, q[:, j, 1] - q[:, i, 1], 1), 0)
                ends.append((cross, q[:, i] + t[:, None] * (q[:, j] - q[:, i])))
            first = np.where(ends[0][0][:, None], ends[0][1], ends[1][1])
            last = np.where(ends[2][0][:, None], ends[2][1], ends[1][1])
            rows.append(np.hstack([first, last, n[on], np.where(scanned[owner[on]], 0.14, 0.3)[:, None], owner[on][:, None]]))
        s = np.vstack(rows)
        s = s[np.linalg.norm(s[:, :3] - s[:, 3:6], axis=1) > unit * 1e-4]
        s[:, :3], s[:, 3:6] = (s[:, :3] - mid) / unit, (s[:, 3:6] - mid) / unit
        soft = x.solid.calculate_normals(70 if scanned.any() else 35).to_mesh()
        sv, st = np.asarray(soft.vert_properties).astype(float), np.asarray(soft.tri_verts).astype(int)
        whose = np.zeros(len(st), int)
        for i, k in enumerate(soft.run_original_id):
            whose[soft.run_index[i] // 3:soft.run_index[i + 1] // 3] = built.owners.get(int(k), 0)
        paint = {}
        if scanned.any():  # its own colours, and the last number is whether it has any there
            rgb = np.zeros((len(sv), 4), np.uint8)
            own = np.zeros(len(sv), bool)
            own[st[scanned[whose]].ravel()] = True
            rgb[own] = np.hstack([np.clip(sv[own, 6:9] * 255, 0, 255), np.full((own.sum(), 1), 255)])
            paint = {"paint": base64.b64encode(rgb.tobytes()).decode("ascii")}
        points = np.hstack([(sv[:, :3] - mid) / unit, sv[:, 3:6]])
        pieces.append({"name": x.name, "apart": [round(v / unit, 4) for v in x.apart], "lines": _packed(s, 10),
                       "points": _packed(points, 6), "faces": base64.b64encode(np.hstack([st, whose[:, None]]).astype("<u4").tobytes()).decode("ascii"), **paint})
    return {"pieces": pieces, "parts": [{"name": p["name"], "tone": p["tone"]} for p in built.design["parts"]], "size": list(built.size), "unit": round(unit, 4)}


def _packed(rows, whole: int) -> str:
    """The rows as 16-bit whole numbers: the first `whole` are -1 to 1, and what comes after is a number as it is."""
    import numpy as np

    out = np.array(rows, float)
    out[:, :whole] = np.clip(out[:, :whole], -1.02, 1.02) * 32000
    return base64.b64encode(np.round(out).astype("<i2").tobytes()).decode("ascii")


# ---------- for the printer ----------
def _laid(built: Built) -> list[tuple[str, object]]:
    """The pieces as they lie on the printer's plate, side by side, flat on it."""
    out, x, y, row = [], 0.0, 0.0, 0.0
    for p in built.pieces:
        s = p.solid.transform([[*r, 0] for r in p.lay])
        b = s.bounding_box()
        wide, deep = b[3] - b[0], b[4] - b[1]
        if x and x + wide > ROW:  # the next one goes behind them
            x, y, row = 0.0, y + row + GAP, 0.0
        out.append((p.name, s.translate((x - b[0], y - b[1], -b[2]))))
        x, row = x + wide + GAP, max(row, deep)
    each = [s.bounding_box() for _, s in out]
    middle = [(min(b[i] for b in each) + max(b[i + 3] for b in each)) / 2 for i in range(2)]
    return [(name, s.translate((-middle[0], -middle[1], 0))) for name, s in out]


def plate(built: Built, together: bool = False) -> tuple[float, float, float]:
    """How much room the biggest piece needs on the printer, or all of them together: across, deep and high."""
    each = [s.bounding_box() for _, s in _laid(built)]
    if together:
        return tuple(max(b[i + 3] for b in each) - min(b[i] for b in each) for i in range(3))
    return tuple(max(b[i + 3] - b[i] for b in each) for i in range(3))


def _mesh(solid):
    import numpy as np

    mesh = solid.to_mesh()
    v, tri = np.asarray(mesh.vert_properties)[:, :3], np.asarray(mesh.tri_verts).astype(int)
    if len(mesh.merge_from_vert):  # corners written twice are one corner
        to = np.arange(len(v))
        to[np.asarray(mesh.merge_from_vert)] = np.asarray(mesh.merge_to_vert)
        tri = to[tri]
    return v, tri


def write_stl(built: Built, path: Path):
    """The old file that every slicer reads. It says nothing of units: they are millimetres, as all of them take it."""
    import numpy as np

    rows = []
    for _, s in _laid(built):
        v, tri = _mesh(s)
        p = v[tri].astype("<f4")
        n = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
        n = n / np.maximum(np.linalg.norm(n, axis=1), 1e-12)[:, None]
        row = np.zeros(len(tri), dtype=[("n", "<f4", 3), ("p", "<f4", (3, 3)), ("a", "<u2")])
        row["n"], row["p"] = n, p
        rows.append(row)
    data = np.concatenate(rows)
    with file_io.writing(path) as out:
        out.write(b"Made by Jarvis, in millimetres".ljust(80) + struct.pack("<I", len(data)) + data.tobytes())


def write_3mf(built: Built, path: Path):
    """The newer file, which knows its units and keeps the pieces apart, each with its name."""
    things, items = [], []
    for i, (name, s) in enumerate(_laid(built), 1):
        v, tri = _mesh(s)
        points = "".join(f'<vertex x="{x:.5f}" y="{y:.5f}" z="{z:.5f}"/>' for x, y, z in v.tolist())
        faces = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in tri.tolist())
        things.append(f'<object id="{i}" type="model" name={quoteattr(name)}><mesh><vertices>{points}</vertices><triangles>{faces}</triangles></mesh></object>')
        items.append(f'<item objectid="{i}"/>')
    model = ('<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">'
             f'<metadata name="Title">{quoteattr(built.design["name"])[1:-1]}</metadata><resources>{"".join(things)}</resources><build>{"".join(items)}</build></model>')
    with file_io.writing(path) as out, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                                          '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
        z.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="rel0" '
                                  'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
        z.writestr("3D/3dmodel.model", model)
