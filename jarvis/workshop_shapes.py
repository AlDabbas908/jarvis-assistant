"""Real solids for the workshop (workshop.py), written in lines of text: "box 0 4 0 size width 8 60 corners 6", "cut lathe y at 0 0 0: 3 38, 95 38".

solid_shapes.py has lines like these for things made of light, which only have to look right. These have to be right: every shape is a closed
solid, made, joined, measured and checked in workshop_solid.py. The numbers may be sums with the design's own sizes in them, so that "make it
wider" changes one number and all that hangs on it.

x runs to the right, y up and z towards the viewer. y 0 is the table.
"""
from __future__ import annotations

import ast
import math
import re

from .solid_shapes import AXES, CantBuild

MOST_POINTS, MOST_COPIES = 60, 60
LARGEST = 1000                      # mm, for the whole thing
SMALL_TEXT = 5                      # mm

ABOUT = """Each shape is one line of text, and each is solid all through:
  box X Y Z size W H D                       its middle is at X Y Z. May end in "round R" (all its edges are rounded), or "corners R" (only the four upright ones, so that it still lies flat), or "corners R around x" (only the four that run along x)
  lathe x at X Y Z: a r, a r, ...            turned on a lathe: at each place a along the axis (x, y or z) the radius is r, and it is solid from there to the axis. "smooth lathe" for a flowing outline. Cylinders, cones, bowls, knobs
  tube R: x y z, x y z, ...                  a round bar of radius R with rounded ends, curving smoothly through the points. "tube R1 R2:" narrows. "rod" is the same with straight pieces
  plate z at X Y Z thick T: u v, u v, ...    a flat outline cut from a sheet that faces along that axis, T thick with its middle at X Y Z. The outline is in the other two directions, in the order x, y, z. "smooth plate" for a flowing outline, which goes no further out than its outermost points. The best way to a side view of a stand, a hook or a bracket
  ball X Y Z size RX RY RZ                   a ball or an egg shape
  ring x at X Y Z radius R thick T           a hoop round that axis: R to the middle of the bar, T the bar's own radius
  text front at X Y Z high H thick T: WORDS  raised letters in one line, their middle at X Y Z, half sunk in and half standing out. front, back, left, right or top says where they are read from. A to Z, 0 to 9 and . - & ' ! ? + # / only
A line that begins with "cut" takes that shape away instead: "cut lathe y at 0 0 0: 3 36, 96 36" hollows out a cup. Cuts are made last, through all parts of the same piece, so a handle that reaches into a cup is cut off inside it too. Let a cut stick out past the surface it opens, by 1 or more.
At the very end of any line, after its points or words, there may be "turn A B C" (degrees about x, y and z, round the shape's own middle) and then up to two of "repeat N by DX DY DZ" (N copies in a row) or "repeat N around y" (round that axis through 0 0 0): "cut box 0 20 0 size 4 4 99 repeat 5 by 9 0 0 repeat 3 by 0 9 0"."""


# ---------- sizes with names ----------
_SCAN = re.compile(r"scan_[0-9a-f]{12}")  # which one, in scan_kept.py
_WORDS = frozenset("scan cut smooth box lathe tube rod plate ball ring text at size round corners radius thick high turn repeat by around x y z front back left right top".split())
_DOES = {ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b, ast.Mult: lambda a, b: a * b, ast.Div: lambda a, b: a / b}
_KNOWS = {"sin": lambda v: math.sin(math.radians(v)), "cos": lambda v: math.cos(math.radians(v)), "tan": lambda v: math.tan(math.radians(v)), "sqrt": math.sqrt, "min": min, "max": max}


def called(name: str) -> str:
    """How a size is written in a shape: "Wall thickness" is wall_thickness."""
    return re.sub(r"\W+", "_", name.strip().lower()).strip("_")


def _worth(node, sizes: dict) -> float:
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return float(node.value)
    if isinstance(node, ast.Name) and node.id in sizes:
        return sizes[node.id]
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        v = _worth(node.operand, sizes)
        return -v if isinstance(node.op, ast.USub) else v
    if isinstance(node, ast.BinOp) and type(node.op) in _DOES:
        return _DOES[type(node.op)](_worth(node.left, sizes), _worth(node.right, sizes))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _KNOWS and not node.keywords and 1 <= len(node.args) <= 4:
        return _KNOWS[node.func.id](*(_worth(a, sizes) for a in node.args))
    raise ValueError("not a sum")


def _sum(said: str, sizes: dict) -> float:
    if len(said) > 200:
        raise CantBuild(f"{said[:40]!r} is too long a sum")
    try:
        v = _worth(ast.parse(said, mode="eval").body, sizes)
        if not math.isfinite(v):
            raise ValueError
        return v
    except (SyntaxError, ValueError, TypeError, ZeroDivisionError, OverflowError, RecursionError, MemoryError) as e:
        raise CantBuild(f"can't work out {said!r}: it may only use numbers, + - * / ( ) and the names of the sizes, with no spaces") from e


def _each(said: str, change) -> str:
    """Every word and sum in a line, changed. What is between brackets belongs together: min(a,b)."""
    out, word, deep = [], "", 0
    for ch in said + " ":
        deep += (ch == "(") - (ch == ")")
        if ch in " ,:" and deep <= 0:
            out += [change(word) if word else "", ch]
            word = ""
        else:
            word += ch
    if word.strip():
        raise CantBuild(f"a bracket in {said[:120]!r} isn't closed")
    return "".join(out)[:-1]


def _worked_out(line: str, sizes: dict) -> str:
    """The line with every sum in it as a number."""
    said = re.sub(r"\s+", " ", line.strip().replace("−", "-"))
    head, words = said.lower(), ""
    if m := re.match(r"((?:cut )?text [^:]*):(.*)", said, re.I):  # what is written on it is no sum
        head, words = m[1].lower(), m[2]
        if back := re.search(r"((?: turn \S+ \S+ \S+)?(?: repeat \d+ (?:around [xyz]|by \S+ \S+ \S+)){0,2})$", words, re.I):
            words, after = words[:back.start()], back[1].lower()
            head += after  # where the shape is read, they come before the colon
        words = ":" + words

    def one(t: str) -> str:
        return t if t in _WORDS or re.fullmatch(_N, t) or _SCAN.fullmatch(t) else f"{_sum(t, sizes):.5f}".rstrip("0").rstrip(".")
    return _each(head, one) + words


# ---------- reading a shape ----------
_N = r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)"
_XYZ = rf"({_N}) ({_N}) ({_N})"
_FORMS = (
    ("box", re.compile(rf"box {_XYZ} size {_XYZ}(?: (?:(round)|(corners)) ({_N})(?: around ([xyz]))?)?")),
    ("lathe", re.compile(rf"(smooth )?lathe ([xyz]) at {_XYZ} ?:(.+)")),
    ("tube", re.compile(rf"(?:smooth )?(tube|rod) ({_N})(?: ({_N}))? ?:(.+)")),
    ("plate", re.compile(rf"(smooth )?plate ([xyz]) at {_XYZ} thick ({_N}) ?:(.+)")),
    ("ball", re.compile(rf"ball {_XYZ} size {_XYZ}")),
    ("ring", re.compile(rf"ring ([xyz]) at {_XYZ} radius ({_N}) thick ({_N})")),
    ("scan", re.compile(rf"scan scan_([0-9a-f]{{12}}) at {_XYZ} high ({_N})")),
    ("text", re.compile(rf"text (front|back|left|right|top) at {_XYZ} high ({_N}) thick ({_N}) ?:(.+)", re.S)),
)
_REPEAT = re.compile(rf"(.+?),? repeat (\d+)(?:\.0*)? (?:around ([xyz])|by {_XYZ})")
_TURN = re.compile(rf"(.+?),? turn {_XYZ}")


def _xyz(m, at: int) -> list[float]:
    return [float(m[at]), float(m[at + 1]), float(m[at + 2])]


def _points(said: str, each: int, line: str) -> list[list[float]]:
    out = []
    for one in filter(None, (x.strip() for x in said.split(","))):
        got = one.split()
        if len(got) != each or not all(re.fullmatch(_N, g) for g in got):
            raise CantBuild(f"{one!r} in {line!r} should be {each} numbers")
        out.append([float(g) for g in got])
    if not 2 <= len(out) <= MOST_POINTS:
        raise CantBuild(f"{line!r} needs 2 to {MOST_POINTS} points")
    return out


def _above(line: str, **sizes):
    for name, v in sizes.items():
        if not v > 0:
            raise CantBuild(f"the {name} in {line!r} comes to {v:g}, and has to be more than 0")


def read_shape(line: str, sizes: dict) -> dict:
    """One line, with the sizes worked out: {k, cut, turn, repeat: [...], ...}. Raises CantBuild."""
    said = _worked_out(line, sizes)
    cut = said.startswith("cut ")
    base, again, turn, words = said[4:] if cut else said, [], [0.0, 0.0, 0.0], None
    if base.startswith("text ") and ":" in base:
        base, _, words = base.partition(":")
    while m := _REPEAT.fullmatch(base):
        n = int(m[2])
        if not 1 <= n <= MOST_COPIES or len(again) == 2:
            raise CantBuild(f"{line!r} may have two repeats at most, each of 1 to {MOST_COPIES} copies")
        again.insert(0, {"n": n, "around": AXES[m[3]]} if m[3] else {"n": n, "by": _xyz(m, 4)})
        base = m[1]
    if m := _TURN.fullmatch(base):
        base, turn = m[1], _xyz(m, 2)
    if words is not None:
        base = f"{base}:{words}"
    for kind, form in _FORMS:
        if m := form.fullmatch(base):
            break
    else:
        raise CantBuild(f"can't read the shape {line.strip()[:160]!r}")
    if kind == "box":
        out = {"at": _xyz(m, 1), "size": _xyz(m, 4), "soft": m[7] or m[8] or "", "r": float(m[9] or 0), "a": AXES[m[10] or "y"]}
        _above(line, **{"smallest side": min(out["size"])})
    elif kind == "lathe":
        out = {"a": AXES[m[2]], "at": _xyz(m, 3), "p": _points(m[6], 2, line), "smooth": bool(m[1])}
        if any(r < 0 for _, r in out["p"]):
            raise CantBuild(f"a radius in {line!r} comes to less than 0")
    elif kind == "tube":
        out = {"r": [float(m[2]), float(m[3] or m[2])], "p": _points(m[4], 3, line), "smooth": m[1] == "tube"}
        _above(line, radius=min(out["r"]))
    elif kind == "plate":
        out = {"a": AXES[m[2]], "at": _xyz(m, 3), "thick": float(m[6]), "p": _points(m[7], 2, line), "smooth": bool(m[1])}
        _above(line, thickness=out["thick"])
        if len(out["p"]) < 3:
            raise CantBuild(f"an outline needs 3 points or more, in {line!r}")
    elif kind == "ball":
        out = {"at": _xyz(m, 1), "size": _xyz(m, 4)}
        _above(line, **{"smallest radius": min(out["size"])})
    elif kind == "ring":
        out = {"a": AXES[m[1]], "at": _xyz(m, 2), "r": float(m[5]), "thick": float(m[6])}
        _above(line, thickness=out["thick"], radius=out["r"])
        if out["thick"] >= out["r"]:
            raise CantBuild(f"the ring in {line!r} is so thick that it has no hole")
    elif kind == "scan":
        out = {"scan": m[1], "at": _xyz(m, 2), "high": float(m[5])}
        _above(line, height=out["high"])
    else:
        out = {"face": m[1], "at": _xyz(m, 2), "high": float(m[5]), "thick": float(m[6]), "text": re.sub(r"\s+", " ", m[7].replace("’", "'")).strip().upper()}
        _above(line, thickness=out["thick"])
        if out["high"] < SMALL_TEXT:
            raise CantBuild(f"the letters in {line!r} are {out['high']:g} mm high, and under {SMALL_TEXT} mm they don't print")
        if strange := sorted(set(out["text"]) - set(LETTERS) - {" "}):
            raise CantBuild(f"there are no letters for {' '.join(strange)}")
        if not out["text"] or len(out["text"]) > 30:
            raise CantBuild("raised letters are 1 to 30 on a line")
    if any(abs(v) > 10 * LARGEST for v in _numbers(out)) or any(abs(v) > 10 * LARGEST for r in again for v in r.get("by", ())):
        raise CantBuild(f"a number in {line!r} is far too big: they are millimetres")
    return {"k": kind, "cut": cut, "turn": turn, "repeat": again, **out}


def _numbers(v):
    for x in v.values() if isinstance(v, dict) else v:
        if isinstance(x, (dict, list, tuple)):
            yield from _numbers(x)
        elif isinstance(x, (int, float)):
            yield x


# ---------- letters, drawn in single strokes ----------
def _strokes(said: str) -> list[list[tuple[int, int]]]:
    return [[(int(p[0]), int(p[1])) for p in line.split()] for line in said.split("/")]


LETTERS = {k: _strokes(v) for k, v in {  # each is up to 4 wide and 6 high, from the foot
    "A": "00 04 16 36 44 40/03 43", "B": "00 06 36 45 44 33 03/33 42 41 30 00", "C": "45 36 16 05 01 10 30 41", "D": "00 06 26 44 42 20 00", "E": "46 06 00 40/03 33", "F": "46 06 00/03 33",
    "G": "45 36 16 05 01 10 30 41 43 23", "H": "00 06/40 46/03 43", "I": "00 20/10 16/06 26", "J": "46 41 30 10 01 02", "K": "00 06/46 03 40", "L": "06 00 40", "M": "00 06 23 46 40", "N": "00 06 40 46",
    "O": "10 01 05 16 36 45 41 30 10", "P": "00 06 36 45 44 33 03", "Q": "10 01 05 16 36 45 41 30 10/22 40", "R": "00 06 36 45 44 33 03/23 40", "S": "45 36 16 05 04 13 33 42 41 30 10 01", "T": "06 46/26 20",
    "U": "06 01 10 30 41 46", "V": "06 20 46", "W": "06 10 24 30 46", "X": "00 46/06 40", "Y": "06 23 46/23 20", "Z": "06 46 00 40",
    "0": "10 01 05 16 36 45 41 30 10/12 34", "1": "05 16 10/00 20", "2": "05 16 36 45 44 00 40", "3": "05 16 36 45 44 33 13/33 42 41 30 10 01", "4": "30 36 02 42", "5": "46 06 03 33 42 41 30 10 01",
    "6": "45 36 16 05 01 10 30 41 42 33 03", "7": "06 46 10", "8": "13 04 05 16 36 45 44 33 13 02 01 10 30 41 42 33", "9": "01 10 30 41 45 36 16 05 04 13 43",
    ".": "00 01", "-": "13 33", "&": "42 20 10 01 02 25 26 16 15 40", "'": "05 06", "!": "06 02/00 00", "?": "05 16 36 45 44 23 22/20 20", "+": "23 21/12 32", "#": "10 16/30 36/02 42/04 44", "/": "00 46"}.items()}
_WIDE = {k: max(x for line in v for x, _ in line) for k, v in LETTERS.items()}
PEN = 1.0  # how wide a stroke is, of those six
