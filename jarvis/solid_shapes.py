"""Things in 3D, written in lines of text: "lathe x at 0 0 0: -1 .2, 0 .4". The library (solid_library.py) and a model that builds something
new (solids.py) use the same lines. They are read and checked here, and drawn by hud/static/solid.js.

x runs to the right, y up and z towards the viewer. Sizes are whatever suits the thing: it is made to fit the screen afterwards.
"""
from __future__ import annotations

import math
import re

N = r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)"
_XYZ = rf"({N}) ({N}) ({N})"
AXES = {"x": 0, "y": 1, "z": 2}
TONES = ("gold", "hot", "cool", "pale")
MOST_PARTS, MOST_SHAPES, MOST_POINTS, MOST_COPIES, MOST_LINES = 14, 12, 40, 72, 90_000
FAR = 1000

ABOUT = """Each shape is one line of text:
  lathe x at X Y Z: a r, a r, ...            turned on a lathe: at each place a along the axis (x, y or z) the radius is r. Write "smooth lathe" for a flowing outline. Cylinders, cones, bottles, domes, wheels, shells
  tube R: x y z, x y z, ...                  a round pipe or rod of radius R, curving smoothly through the points. "tube R1 R2:" narrows from R1 to R2
  rod R: x y z, x y z, ...                   the same with straight pieces
  box X Y Z size W H D                       a box with its middle at X Y Z. May end in "turn A B C", degrees about x, y and z
  ball X Y Z size RX RY RZ                   a ball or an egg shape
  ring x at X Y Z radius R thick T           a hoop round that axis
  blades x at X Y Z count N from R1 to R2 wide W twist DEG     blades or spokes round that axis
  plate z at X Y Z thick T: u v, u v, ...    a flat outline, cut out of a sheet that faces along that axis. The outline is given in the other two directions, in the order x, y, z
  line: x y z, x y z, ...                    a thin line of light
  cloud X Y Z size RX RY RZ count N          loose sparks: gas, flame, electrons, stars
Any shape may end in " repeat N around y" (N copies round that axis through 0 0 0) or " repeat N by DX DY DZ" (N copies in a row)."""


class CantBuild(ValueError):
    """What is wrong with it, for whoever wrote it."""


def _numbers(said: str, each: int, what: str) -> list[list[float]]:
    out = []
    for one in said.split(","):
        if not one.strip():
            continue
        got = one.split()
        if len(got) != each or not all(re.fullmatch(N, g) for g in got):
            raise CantBuild(f"{one.strip()!r} in {what!r} should be {each} numbers")
        out.append([float(g) for g in got])
    if not 2 <= len(out) <= MOST_POINTS:
        raise CantBuild(f"{what!r} needs 2 to {MOST_POINTS} points")
    return out


def _xyz(m: re.Match, at: int) -> list[float]:
    return [float(m[at]), float(m[at + 1]), float(m[at + 2])]


_FORMS = (
    ("lathe", re.compile(rf"(smooth )?lathe ([xyz]) at {_XYZ}:(.+)")),
    ("tube", re.compile(rf"(tube|rod) ({N})(?: ({N}))?:(.+)")),
    ("box", re.compile(rf"box {_XYZ} size {_XYZ}(?: turn {_XYZ})?")),
    ("ball", re.compile(rf"ball {_XYZ} size {_XYZ}")),
    ("ring", re.compile(rf"ring ([xyz]) at {_XYZ} radius ({N}) thick ({N})")),
    ("blades", re.compile(rf"blades ([xyz]) at {_XYZ} count (\d+) from ({N}) to ({N}) wide ({N}) twist ({N})")),
    ("plate", re.compile(rf"plate ([xyz]) at {_XYZ} thick ({N}):(.+)")),
    ("line", re.compile(r"line:(.+)")),
    ("cloud", re.compile(rf"cloud {_XYZ} size {_XYZ} count (\d+)")),
)
_REPEAT = re.compile(rf"(.+?),? repeat (\d+) (?:around ([xyz])|by {_XYZ})")


def shape(line: str) -> dict:
    """One line as solid.js takes it. Raises CantBuild."""
    said = re.sub(r"\s+", " ", line.strip().lower().replace("−", "-"))
    copies = _REPEAT.fullmatch(said)
    base = copies[1] if copies else said
    for kind, form in _FORMS:
        m = form.fullmatch(base)
        if m:
            break
    else:
        raise CantBuild(f"can't read the shape {line.strip()[:120]!r}")
    if kind == "lathe":
        out = {"a": AXES[m[2]], "at": _xyz(m, 3), "p": _numbers(m[6], 2, base), "smooth": bool(m[1])}
        if any(r < 0 for _, r in out["p"]):
            raise CantBuild(f"a radius in {line!r} is less than 0")
    elif kind == "tube":
        out = {"r": [float(m[2]), float(m[3] or m[2])], "p": _numbers(m[4], 3, base), "smooth": m[1] == "tube"}
    elif kind == "box":
        out = {"at": _xyz(m, 1), "size": _xyz(m, 4), "turn": _xyz(m, 7) if m[7] else [0, 0, 0]}
    elif kind == "ball":
        out = {"at": _xyz(m, 1), "size": _xyz(m, 4)}
    elif kind == "ring":
        out = {"a": AXES[m[1]], "at": _xyz(m, 2), "r": float(m[5]), "thick": float(m[6])}
    elif kind == "blades":
        out = {"a": AXES[m[1]], "at": _xyz(m, 2), "n": int(m[5]), "from": float(m[6]), "to": float(m[7]), "wide": float(m[8]), "twist": float(m[9])}
        if not 1 <= out["n"] <= MOST_COPIES:
            raise CantBuild(f"1 to {MOST_COPIES} blades, not {out['n']}")
    elif kind == "plate":
        out = {"a": AXES[m[1]], "at": _xyz(m, 2), "thick": float(m[5]), "p": _numbers(m[6], 2, base)}
    elif kind == "line":
        out = {"p": _numbers(m[1], 3, base)}
    else:
        out = {"at": _xyz(m, 1), "size": _xyz(m, 4), "n": min(int(m[7]), 3000)}
    if copies:
        n = int(copies[2])
        if not 1 <= n <= MOST_COPIES:
            raise CantBuild(f"1 to {MOST_COPIES} copies, not {n}")
        out["repeat"] = {"n": n, "around": AXES[copies[3]]} if copies[3] else {"n": n, "by": _xyz(copies, 4)}
    if any(abs(v) > FAR for v in _all(out)):
        raise CantBuild(f"a number in {line!r} is far too big")
    return {"k": kind, **out}


def _all(v):
    if isinstance(v, dict):
        v = v.values()
    if isinstance(v, (list, tuple)) or not isinstance(v, (int, float, str)):
        for x in v:
            yield from _all(x)
    elif isinstance(v, (int, float)):
        yield v


def _turned(axis: int, at, along: float, r: float) -> list[list[float]]:
    out = []
    for i in range(8):
        p, (u, v) = list(at), [k for k in range(3) if k != axis]
        p[axis] += along
        p[u] += r * math.cos(i * math.pi / 4)
        p[v] += r * math.sin(i * math.pi / 4)
        out.append(p)
    return out


def _corners(at, size) -> list[list[float]]:
    return [[at[0] + i * size[0], at[1] + j * size[1], at[2] + k * size[2]] for i in (-1, 1) for j in (-1, 1) for k in (-1, 1)]


def corners(s: dict) -> list[list[float]]:
    """Points that say how far a shape reaches."""
    k = s["k"]
    if k == "lathe":
        got = [p for a, r in s["p"] for p in _turned(s["a"], s["at"], a, r)]
    elif k == "tube":
        r = max(s["r"])
        got = [q for p in s["p"] for q in _corners(p, (r, r, r))]
    elif k == "box":
        got = _corners(s["at"], [v / 2 for v in s["size"]])
        if any(s["turn"]):
            r = math.hypot(*s["size"]) / 2
            got = _corners(s["at"], [r * 0.8] * 3)
    elif k in ("ball", "cloud"):
        got = [[s["at"][j] + (e if i == j else 0) * s["size"][i] for j in range(3)] for i in range(3) for e in (-1, 1)]
    elif k == "ring":
        got = _turned(s["a"], s["at"], 0, s["r"] + s["thick"])
    elif k == "blades":
        got = _turned(s["a"], s["at"], 0, s["to"])
    elif k == "plate":
        u, v = [i for i in range(3) if i != s["a"]]
        got = []
        for a, b in s["p"]:
            p = list(s["at"])
            p[u] += a
            p[v] += b
            got.append(p)
    else:
        got = [list(p) for p in s["p"]]
    again = s.get("repeat")
    if not again:
        return got
    out = []
    for i in range(again["n"]):
        for p in got:
            if "by" in again:
                out.append([p[j] + i * again["by"][j] for j in range(3)])
            else:
                a, (u, v) = 2 * math.pi * i / again["n"], [j for j in range(3) if j != again["around"]]
                q = list(p)
                q[u], q[v] = p[u] * math.cos(a) - p[v] * math.sin(a), p[u] * math.sin(a) + p[v] * math.cos(a)
                out.append(q)
    return out


def cost(s: dict) -> int:
    """About how many strokes of light it takes."""
    one = {"lathe": 900, "tube": 90 * len(s.get("p", ())), "box": 40, "ball": 700, "ring": 500, "blades": 26 * s.get("n", 1), "plate": 4 * len(s.get("p", ())), "line": 12 * len(s.get("p", ())), "cloud": s.get("n", 0)}[s["k"]]
    return one * (s.get("repeat") or {"n": 1})["n"]


_MOVES = (
    ("spin", re.compile(rf"spin ([xyz]) ({N})(?: at {_XYZ})?")),                 # turns a second
    ("swing", re.compile(rf"swing ([xyz]) ({N}) ({N})(?: ({N}))?(?: at {_XYZ})?")),  # degrees each way, times a second, where it starts (0 to 1)
    ("slide", re.compile(rf"slide ([xyz]) ({N}) ({N})(?: ({N}))?")),             # how far each way, times a second, where it starts
    ("beat", re.compile(rf"beat ({N}) ({N})(?: ({N}))?")),                       # by how much, times a second, where it starts
)
MOVES = """"" for a part that keeps still, or one or more of these, with ";" between them:
  spin x TURNS                 turns round that axis through 0 0 0, TURNS a second (.2 is calm). "spin x TURNS at X Y Z" for another centre
  swing z DEGREES TIMES        rocks that far each way, TIMES a second. May end in "at X Y Z"
  slide y FAR TIMES            goes to and fro that far each way, TIMES a second
  beat HOW TIMES               swells by HOW (.05) and back"""


def moves(said: str) -> list[dict]:
    out = []
    for one in filter(None, (x.strip().lower() for x in said.split(";"))):
        for kind, form in _MOVES:
            m = form.fullmatch(re.sub(r"\s+", " ", one))
            if m:
                break
        else:
            raise CantBuild(f"can't read the move {one!r}")
        if kind == "spin":
            out.append({"k": kind, "a": AXES[m[1]], "rate": float(m[2]), "at": _xyz(m, 3) if m[3] else [0, 0, 0]})
        elif kind == "swing":
            out.append({"k": kind, "a": AXES[m[1]], "far": float(m[2]), "rate": float(m[3]), "from": float(m[4] or 0), "at": _xyz(m, 5) if m[5] else [0, 0, 0]})
        elif kind == "slide":
            out.append({"k": kind, "a": AXES[m[1]], "far": float(m[2]), "rate": float(m[3]), "from": float(m[4] or 0)})
        else:
            out.append({"k": kind, "far": float(m[1]), "rate": float(m[2]), "from": float(m[3] or 0)})
        if abs(out[-1]["rate"]) > 3:
            raise CantBuild(f"{one!r} is too fast to look at")
    return out


def _box(points: list) -> tuple[list[float], list[float]]:
    return [min(p[i] for p in points) for i in range(3)], [max(p[i] for p in points) for i in range(3)]


def build(parts: list[dict]) -> dict:
    """The parts of a thing, as solid.js takes them, with its middle and size. Each has a name, what it does, its shapes, and may have
    `apart` (how far it moves when the thing comes apart), `move` and `tone`. Raises CantBuild."""
    if not 1 <= len(parts) <= MOST_PARTS:
        raise CantBuild(f"1 to {MOST_PARTS} parts, not {len(parts)}")
    out, wrong, reach = [], [], []
    for p in parts:
        name = re.sub(r"\s+", " ", str(p.get("name", ""))).strip()[:32]
        try:
            lines = [str(x) for x in p["shapes"]]
            if not name:
                raise CantBuild("a part has no name")
            if not 1 <= len(lines) <= MOST_SHAPES:
                raise CantBuild(f"1 to {MOST_SHAPES} shapes, not {len(lines)}")
            shapes = [shape(x) for x in lines]
            apart = str(p.get("apart") or "").split()
            if apart and (len(apart) != 3 or not all(re.fullmatch(N, a) and abs(float(a)) <= FAR for a in apart)):
                raise CantBuild("apart should be three numbers, like \"-1 0 0\"")
            tone = str(p.get("tone") or "gold").strip().lower()
            out.append({"name": name, "does": re.sub(r"\s+", " ", str(p.get("does", ""))).strip()[:60], "shapes": shapes, "apart": [float(a) for a in apart] or None,
                        "moves": moves(str(p.get("move") or "")), "tone": tone if tone in TONES else "gold"})
            reach.append([c for s in shapes for c in corners(s)])
        except CantBuild as e:
            wrong.append(f"{name or 'a part'}: {e}")
        except (KeyError, TypeError, AttributeError) as e:
            wrong.append(f"{name or 'a part'}: not written as asked ({e.__class__.__name__})")
    if len({p["name"].lower() for p in out}) < len(out):
        wrong.append("two parts have the same name")
    if not wrong and sum(cost(s) for p in out for s in p["shapes"]) > MOST_LINES:
        wrong.append("too much of it: use fewer copies and shapes")
    if wrong:
        raise CantBuild("; ".join(wrong))
    low, high = _box([c for r in reach for c in r])
    middle, size = [(a + b) / 2 for a, b in zip(low, high)], max(1e-6, max(b - a for a, b in zip(low, high)))
    for p, r in zip(out, reach):
        a, b = _box(r)
        p["mid"] = [round((x + y) / 2, 4) for x, y in zip(a, b)]
        if p["apart"] is None:
            p["apart"] = [round((m - c) * 0.9, 4) for m, c in zip(p["mid"], middle)] if len(out) > 1 else [0, 0, 0]
    whole = max(math.dist(c, middle) for r in reach for c in r)
    spread = [[c[i] + p["apart"][i] for i in range(3)] for p, r in zip(out, reach) for c in r]
    low, high = _box(spread)
    loose = [(a + b) / 2 for a, b in zip(low, high)]
    return {"parts": out, "mid": [round(v, 4) for v in middle], "size": round(max(whole, size / 2), 4),
            "loose": {"mid": [round(v, 4) for v in loose], "size": round(max(math.dist(c, loose) for c in spread), 4)}}
