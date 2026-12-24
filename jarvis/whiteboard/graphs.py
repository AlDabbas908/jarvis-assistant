"""Graphs of functions and data: the model writes "curve h = 20*t - 4.9*t^2" and "point top = max h", and everything on the
board (the curve, the point, its coordinates, a gradient, an area) is worked out here from that.

Formulas are read with Python's own parser but never run as Python: only numbers, the letter on the x axis, + - * / ^ and
the functions below are understood.
"""
from __future__ import annotations

import ast
import math
import operator
import re

from .scene import Axes, CantDraw, Scene, number

FUNCTIONS = {"sin": math.sin, "cos": math.cos, "tan": math.tan, "asin": math.asin, "acos": math.acos, "atan": math.atan, "exp": math.exp, "ln": math.log,
             "log": math.log10, "sqrt": math.sqrt, "abs": abs}
CONSTANTS = {"pi": math.pi, "e": math.e}
_DO = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Pow: operator.pow}
STEPS = 480
_NUM = r"-?\d+(?:\.\d+)?(?:e-?\d+)?"
_NAME = r"[A-Za-z][A-Za-z0-9']*"
INKS = ("demand", "supply", "other", "good")


def formula(text: str, letter: str):
    """`text` as a function of `letter`. nan where it has no value."""
    t = text.strip().replace("^", "**").replace("−", "-").replace("·", "*").replace("×", "*").replace("π", "pi")
    t = re.sub(r"(?<![A-Za-z0-9_.])(\d+(?:\.\d+)?)\s*(?=[A-Za-z(])(?!e-?\d)", r"\1*", t)  # 2x, 3sin(x), 2(x+1)
    t = re.sub(r"\)\s*(?=[A-Za-z(])", ")*", t)
    if len(t) > 200:
        raise CantDraw("that formula is too long")
    try:
        tree = ast.parse(t, mode="eval").body
    except (SyntaxError, ValueError) as e:
        raise CantDraw(f"can't read the formula {text!r}. Write it like 2*{letter}^2 - 3*{letter} + 1") from e

    def check(n):
        if isinstance(n, ast.Constant) and type(n.value) in (int, float):
            return
        if isinstance(n, ast.Name) and (n.id == letter or n.id in CONSTANTS):
            return
        if isinstance(n, ast.BinOp) and type(n.op) in _DO:
            check(n.left)
            return check(n.right)
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
            return check(n.operand)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in FUNCTIONS and len(n.args) == 1 and not n.keywords:
            return check(n.args[0])
        raise CantDraw(f"in the formula {text!r}, {ast.unparse(n)!r} isn't understood. Use only {letter}, numbers, + - * / ^ and {', '.join(FUNCTIONS)}")

    check(tree)

    def work(n, x):
        if isinstance(n, ast.Constant):
            return float(n.value)
        if isinstance(n, ast.Name):
            return x if n.id == letter else CONSTANTS[n.id]
        if isinstance(n, ast.BinOp):
            return _DO[type(n.op)](work(n.left, x), work(n.right, x))
        if isinstance(n, ast.UnaryOp):
            return -work(n.operand, x) if isinstance(n.op, ast.USub) else work(n.operand, x)
        return FUNCTIONS[n.func.id](work(n.args[0], x))

    def f(x: float) -> float:
        try:
            v = work(tree, float(x))
            return v if isinstance(v, float) and math.isfinite(v) else math.nan
        except (ValueError, ZeroDivisionError, OverflowError):
            return math.nan
    return f


def _nice(span: float, about: int = 6) -> float:
    """A step for the figures on an axis: 1, 2 or 5 times a power of ten."""
    rough = span / about
    power = 10 ** math.floor(math.log10(rough))
    return next(k * power for k in (1, 2, 5, 10) if k * power >= rough * 0.999)


class Curve:
    def __init__(self, name: str, f, lo: float, hi: float, ink: str, dash: bool, said: str):
        self.name, self.f, self.lo, self.hi, self.ink, self.dash, self.said = name, f, lo, hi, ink, dash, said
        self.xs = [lo + (hi - lo) * i / STEPS for i in range(STEPS + 1)]
        self.ys = [f(x) for x in self.xs]
        if sum(math.isfinite(y) for y in self.ys) < 8:
            raise CantDraw(f"curve {name} has no values between {number(lo)} and {number(hi)}")

    def __call__(self, x: float) -> float:
        if not self.lo - 1e-9 <= x <= self.hi + 1e-9:
            raise CantDraw(f"{number(x)} is outside curve {self.name}, which goes from {number(self.lo)} to {number(self.hi)}")
        y = self.f(x)
        if not math.isfinite(y):
            raise CantDraw(f"curve {self.name} has no value at {number(x)}")
        return y

    def slope(self, x: float) -> float:
        self(x)
        h = (self.hi - self.lo) * 1e-5
        d = (self.f(x + h) - self.f(x - h)) / (2 * h)
        left, right = (self.f(x) - self.f(x - h)) / h, (self.f(x + h) - self.f(x)) / h
        if not math.isfinite(d) or abs(left - right) > 0.01 * (1 + abs(d)):
            raise CantDraw(f"curve {self.name} has no gradient at {number(x)}")
        return d

    def zeros(self, g=None, lo=None, hi=None) -> list[float]:
        """Where it meets g (or 0), from left to right."""
        h = (lambda x: self.f(x) - g(x)) if g else self.f
        lo, hi = self.lo if lo is None else lo, self.hi if hi is None else hi
        xs = [lo + (hi - lo) * i / STEPS for i in range(STEPS + 1)]
        ys, big = [h(x) for x in xs], max((abs(y) for y in self.ys if math.isfinite(y)), default=1) or 1
        found = [x for x, y in zip(xs, ys) if y == 0]
        for a, b, p, q in zip(xs, xs[1:], ys, ys[1:]):
            if p * q < 0:  # false for nan
                for _ in range(70):
                    m = (a + b) / 2
                    v = h(m)
                    if v * p > 0:
                        a = m
                    else:
                        b = m
                if abs(h(a)) < big * 1e-3:  # not a jump from one side of an asymptote to the other
                    found.append((a + b) / 2)
        # Where it only touches: the smallest |h| of a dip that reaches 0.
        for i in range(1, STEPS):
            p, y, q = (abs(ys[i - 1]), abs(ys[i]), abs(ys[i + 1]))
            if y <= p and y <= q and ys[i - 1] * ys[i + 1] > 0 and 0 < y < big * 0.02:
                x = _lowest(lambda v: abs(h(v)), xs[i - 1], xs[i + 1])
                if abs(h(x)) < big * 1e-9:
                    found.append(x)
        out: list[float] = []
        for x in sorted(found):
            if not out or x - out[-1] > (hi - lo) * 1e-6:
                out.append(x)
        return out

    def turning(self, highest: bool, lo: float, hi: float) -> float:
        """The top or bottom between lo and hi, which has to be a turning point and not just an end."""
        sign = -1 if highest else 1
        xs = [lo + (hi - lo) * i / STEPS for i in range(STEPS + 1)]
        ys = [sign * self.f(x) for x in xs]
        if not all(math.isfinite(y) for y in ys):
            raise CantDraw(f"curve {self.name} isn't defined all the way from {number(lo)} to {number(hi)}: give a narrower \"between\"")
        i = min(range(len(ys)), key=ys.__getitem__)
        if i in (0, STEPS):
            raise CantDraw(f"curve {self.name} has no {'maximum' if highest else 'minimum'} inside {number(lo)} to {number(hi)}: it is at the end. Use \"{self.name} at ...\" for an end")
        return _lowest(lambda x: sign * self.f(x), xs[i - 1], xs[i + 1])


def _lowest(f, a: float, b: float) -> float:
    k = (math.sqrt(5) - 1) / 2
    for _ in range(80):
        c, d = b - k * (b - a), a + k * (b - a)
        if f(c) < f(d):
            b = d
        else:
            a = c
    x = (a + b) / 2
    r = round(x, 6)  # a smooth curve is flat there, which leaves the last digits to chance
    return r if f(r) <= f(x) + abs(f(x)) * 1e-9 + 1e-12 else x


class _Axis:
    def __init__(self, text: str, letter: str):
        bits = [b.strip() for b in text.split(",")]
        self.name = bits[0] or letter
        self.unit = bits[1] if len(bits) > 1 and not re.fullmatch(_NUM, bits[1]) else ""
        ends = [b for b in bits[1:] if re.fullmatch(_NUM, b)]
        self.lo = self.hi = None
        if len(ends) == 2:
            self.lo, self.hi = float(ends[0]), float(ends[1])
            if self.lo >= self.hi:
                raise CantDraw(f"the {letter} axis has to go from the smaller number to the larger")
        elif ends:
            raise CantDraw(f"the {letter} axis needs both its ends, like \"{letter}: time t, s, 0, 5\"")
        one = re.search(r"(?:^| )([A-Za-zθ])$", self.name)
        self.letter = one[1] if one else ""

    def written(self) -> str:
        return f"{self.name} ({self.unit})" if self.unit else self.name


def draw(setup: list[str]) -> Scene:
    s, lines = Scene(), [re.sub(r"\s+", " ", x.strip()) for x in setup if x.strip()]
    x = y = None
    sketch = False
    rest = []
    for line in lines:
        if m := re.fullmatch(r"([xy]) ?: ?(.+)", line, re.I):
            axis = _Axis(m[2], m[1].lower())
            x, y = (axis, y) if m[1].lower() == "x" else (x, axis)
        elif line.lower() == "sketch":
            sketch = True
        else:
            rest.append(line)
    if x is None or x.lo is None:
        raise CantDraw('a graph needs its x axis, with both ends, like "x: time t, s, 0, 5"')
    y = y or _Axis("y", "y")
    if not rest:
        raise CantDraw("there is nothing on that graph yet")
    letter = x.letter or "x"
    curves: dict[str, Curve] = {}
    dots, later, uprights = [], [], []
    taken = {"axes"}

    def new(name: str) -> str:
        if name in taken:
            raise CantDraw(f"two things on the graph are called {name!r}")
        taken.add(name)
        return name

    for line in rest:
        if m := re.fullmatch(rf"curve ({_NAME})(?:\((?:\w+)\))? ?= ?(.+?)(?: from ({_NUM}) to ({_NUM}))?( dashed)?(?: called (.+))?", line, re.I):
            lo, hi = (float(m[3]), float(m[4])) if m[3] else (x.lo, x.hi)
            if lo >= hi:
                raise CantDraw(f"curve {m[1]} goes from {m[3]} to {m[4]}, which is backwards")
            curves[new(m[1])] = Curve(m[1], formula(m[2], letter), max(lo, x.lo), min(hi, x.hi), INKS[len(curves) % len(INKS)], bool(m[5]), m[6] or m[1])
        elif m := re.fullmatch(rf"(?:points|data) ({_NAME}) ?= ?((?:\({_NUM} ?, ?{_NUM}\)[ ,]*)+)( joined)?", line, re.I):
            pts = [(float(a), float(b)) for a, b in re.findall(rf"\(({_NUM}) ?, ?({_NUM})\)", m[2])]
            dots.append((new(m[1]), pts, bool(m[3])))
        elif m := re.fullmatch(rf"upright ({_NAME}) ?= ?({_NUM})", line, re.I):
            uprights.append((new(m[1]), float(m[2])))
        else:
            later.append(line)

    def curve(name: str) -> Curve:
        if name not in curves:
            raise CantDraw(f"there is no curve called {name!r}" + (f". There are: {', '.join(curves)}" if curves else ""))
        return curves[name]

    # ---------- what is worked out from them ----------
    points, tangents, areas = [], [], []
    for line in later:
        m = re.fullmatch(rf"point ({_NAME}) ?= ?(.+)", line, re.I)
        if m:
            points.append((new(m[1]), *_where(m[2], curve, x)))
            continue
        if m := re.fullmatch(rf"tangent ({_NAME}) ?= ?({_NAME}) at ({_NUM})", line, re.I):
            c, at = curve(m[2]), float(m[3])
            tangents.append((new(m[1]), c, at, c(at), c.slope(at)))
            continue
        if m := re.fullmatch(rf"area ({_NAME}) ?= ?({_NAME})(?: to ({_NAME}))? from ({_NUM}) to ({_NUM})", line, re.I):
            c, lo, hi = curve(m[2]), float(m[4]), float(m[5])
            other = curve(m[3]) if m[3] else None
            if lo >= hi:
                raise CantDraw(f"area {m[1]} goes backwards")
            areas.append((new(m[1]), c, other, lo, hi))
            continue
        raise CantDraw(f"can't read the line {line!r}")

    # ---------- the axes ----------
    ys = [v for c in curves.values() for v in c.ys if math.isfinite(v)] + [p[1] for _, pts, _ in dots for p in pts]
    if y.lo is None:
        ys += [p[2] for p in points] + ([0] if areas else [])
        ordered = sorted(ys)
        lo, hi = ordered[0], ordered[-1]
        middle = ordered[len(ordered) // 12], ordered[-1 - len(ordered) // 12]
        if hi - lo > 12 * (middle[1] - middle[0] or 1e9):  # it shoots off beside an asymptote
            lo, hi = middle[0] - (middle[1] - middle[0]) * 0.6, middle[1] + (middle[1] - middle[0]) * 0.6
        if lo > 0 and lo < 0.6 * hi:
            lo = 0
        if hi < 0 and hi > 0.6 * lo:
            hi = 0
        room = (hi - lo or abs(hi) or 1) * 0.1
        y.lo, y.hi = lo - (room if lo != 0 else 0), hi + (room if hi != 0 else 0)
    ax = Axes(s, (x.lo, x.hi), (y.lo, y.hi))
    ax.draw(x.written(), y.written())
    if not sketch:
        _figures(s, ax)

    inside = lambda v: y.lo - 1e-9 <= v <= y.hi + 1e-9
    for name, at in uprights:
        if not x.lo <= at <= x.hi:
            raise CantDraw(f"{name} is off the graph")
        s.line(name, [ax.at(at, y.lo), ax.at(at, y.hi)], "guide", True, 3)
        s.label(name, f"{letter} = {number(at)}", *ax.at(at, y.hi), "plain", "ne nw e w", size=22, gap=6)
        s.values[name] = at
        s.units[name] = x.unit
    for c in curves.values():
        _curve(s, ax, c, inside)
    for name, pts, joined in dots:
        for px, py in pts:
            if not (x.lo <= px <= x.hi and inside(py)):
                raise CantDraw(f"the point ({number(px)}, {number(py)}) is off the graph")
            s.dot(name, *ax.at(px, py), "demand", 6)
        if joined:
            s.line(name, [ax.at(*p) for p in pts], "demand", w=3)
        s.given |= {v for p in pts for v in p}
    for name, c, other, lo, hi in areas:
        n = 400
        xs = [lo + (hi - lo) * i / n for i in range(n + 1)]
        top, low = [c(v) for v in xs], [other(v) if other else 0.0 for v in xs]
        gaps = [a - b for a, b in zip(top, low)]
        h = (hi - lo) / n / 3
        weigh = lambda vs: h * (vs[0] + vs[-1] + 4 * sum(vs[1:-1:2]) + 2 * sum(vs[2:-1:2]))
        net = weigh(gaps)
        size = net if min(gaps) >= -1e-9 else -net if max(gaps) <= 1e-9 else weigh([abs(g) for g in gaps])
        clip = lambda v: min(max(v, y.lo), y.hi)
        s.area(name, [ax.at(v, clip(t)) for v, t in zip(xs[::8], top[::8])] + [ax.at(v, clip(b)) for v, b in reversed(list(zip(xs[::8], low[::8])))], "good")
        middle = sum(i * abs(g) for i, g in enumerate(gaps)) / (sum(abs(g) for g in gaps) or 1)
        mid = max(range(n + 1), key=lambda i: abs(gaps[i]) - 2 * max(map(abs, gaps)) * abs(i - middle) / n)  # tall there, and near the middle
        s.label(name, name, *ax.at(xs[mid], clip((top[mid] + low[mid]) / 2)), "good", "c s n e w", gap=4)
        unit = _times(x.unit, y.unit)
        s.values |= {name: size, f"{name}.size": size, f"{name}.net": net}
        s.units |= {name: unit, f"{name}.size": unit, f"{name}.net": unit}
        s.needs[name] = (c.name,) + ((other.name,) if other else ())
    for name, c, at, v, k in tangents:
        reach = (x.hi - x.lo) * 0.24
        a, b = max(x.lo, at - reach), min(x.hi, at + reach)
        ends = [(a, v + k * (a - at)), (b, v + k * (b - at))]
        clipped = _clip(ends, y.lo, y.hi)
        if not clipped:
            raise CantDraw(f"the tangent {name} is off the graph")
        s.line(name, [ax.at(*p) for p in clipped], "point")
        s.dot(name, *ax.at(at, v))
        s.label(name, "tangent" if sketch else f"gradient {number(k)}", *ax.at(*clipped[-1]), "point", "ne se e n s nw sw w", size=22, gap=8)
        s.values |= {name: k, f"{name}.slope": k, f"{name}.x": at, f"{name}.y": v}
        s.units |= {name: _per(y.unit, x.unit), f"{name}.slope": _per(y.unit, x.unit), f"{name}.x": x.unit, f"{name}.y": y.unit}
        s.needs[name] = (c.name,)
    for name, px, py, on, told in points:
        if not (x.lo - 1e-9 <= px <= x.hi + 1e-9 and inside(py)):
            raise CantDraw(f"point {name} is at ({number(px)}, {number(py)}), which is off the graph: make the axes longer")
        X, Y = ax.at(px, py)
        near = lambda v, axis: abs(v) < 1e-9 * max(1.0, abs(axis[1] - axis[0]))
        zero_y, zero_x = ax.Y(min(max(0, y.lo), y.hi)), ax.X(min(max(0, x.lo), x.hi))
        if not near(py, (y.lo, y.hi)):
            s.line(name, [(X, Y), (X, zero_y)], "guide", True, 2)
        if not near(px, (x.lo, x.hi)):
            s.line(name, [(X, Y), (zero_x, Y)], "guide", True, 2)
        s.dot(name, X, Y)
        s.label(name, name if sketch else f"{name} ({number(px)}, {number(py)})", X, Y, "point", "ne nw n se sw e w s", size=23, gap=11)
        s.values |= {f"{name}.x": px, f"{name}.y": py}
        s.units |= {f"{name}.x": x.unit, f"{name}.y": y.unit}
        s.needs[name] = on
    return s


def _where(text: str, curve, x: _Axis) -> tuple[float, float, tuple, str]:
    """Where a point is: "(1, 3)", "f at 2", "max f", "root f near 2", "f meets g near 2"."""
    t = text.strip()
    if m := re.fullmatch(rf"\(({_NUM}) ?, ?({_NUM})\)", t):
        return float(m[1]), float(m[2]), (), "given"
    if m := re.fullmatch(rf"({_NAME}) at ({_NUM})", t):
        return float(m[2]), curve(m[1])(float(m[2])), (m[1],), "on"
    if m := re.fullmatch(rf"(max|min)(?:imum)?(?: of)? ({_NAME})(?: between ({_NUM}) and ({_NUM}))?", t, re.I):
        c = curve(m[2])
        at = c.turning(m[1].lower() == "max", float(m[3]) if m[3] else c.lo, float(m[4]) if m[4] else c.hi)
        return at, c(at), (m[2],), "turning"
    m = re.fullmatch(rf"(?:root|zero)(?: of)? ({_NAME})(?: near ({_NUM}))?", t, re.I)
    both = None if m else re.fullmatch(rf"({_NAME}) meets ({_NAME})(?: near ({_NUM}))?", t, re.I)
    if m or both:
        c = curve((m or both)[1])
        other = curve(both[2]) if both else None
        near = m[2] if m else both[3]
        lo, hi = (max(c.lo, other.lo), min(c.hi, other.hi)) if other else (c.lo, c.hi)
        found = c.zeros(other.f if other else None, lo, hi)
        what = f"{c.name} and {other.name} don't meet" if other else f"{c.name} doesn't reach zero"
        if not found:
            raise CantDraw(f"{what} between {number(lo)} and {number(hi)}")
        if len(found) > 1 and near is None:
            raise CantDraw(f"{text!r} could be at {letter_list(found)}: add \"near\" one of them")
        at = min(found, key=lambda v: abs(v - float(near))) if near is not None else found[0]
        return at, c(at) if other else 0.0, (c.name,) + ((other.name,) if other else ()), "crossing"
    raise CantDraw(f"can't tell where the point {text!r} is")


def letter_list(xs: list[float]) -> str:
    return ", ".join(number(v) for v in xs[:6])


def _curve(s: Scene, ax: Axes, c: Curve, inside):
    """Draw it, in pieces where it leaves the board or has no value."""
    pieces, piece = [], []
    for i, (x, y) in enumerate(zip(c.xs, c.ys)):
        jump = piece and math.isfinite(y) and abs(y - piece[-1][1]) > (ax.y[1] - ax.y[0]) * 0.9
        if math.isfinite(y) and inside(y) and not jump:
            if not piece and i and math.isfinite(c.ys[i - 1]) and not jump:  # from the edge it came in by
                piece.extend(_clip([(c.xs[i - 1], c.ys[i - 1]), (x, y)], *ax.y)[:1])
            piece.append((x, y))
            continue
        if piece:
            if math.isfinite(y) and not jump:
                piece.extend(_clip([piece[-1], (x, y)], *ax.y)[1:])
            pieces.append(piece)
        piece = [(x, y)] if jump and inside(y) else []
    if piece:
        pieces.append(piece)
    pieces = [p for p in pieces if len(p) > 1]
    if not pieces:
        raise CantDraw(f"none of curve {c.name} is on the graph: change the axes")
    for p in pieces:
        s.line(c.name, [ax.at(*q) for q in _thin(p)], c.ink, c.dash, 4)
    longest = max(pieces, key=len)
    s.label(c.name, c.said, *ax.at(*longest[-1]), c.ink, "e ne se n s nw w", gap=9)


def _thin(pts: list) -> list:
    """Straight stretches need only their ends."""
    a, b = pts[0], pts[-1]
    span = max(abs(q[1] - p[1]) for p in (a, b) for q in pts) or 1
    if all(abs(a[1] + (b[1] - a[1]) * (p[0] - a[0]) / ((b[0] - a[0]) or 1) - p[1]) < span * 1e-6 for p in pts):
        return [a, b]
    return pts if len(pts) < 200 else [*pts[:-1:2], pts[-1]]


def _clip(ends: list, lo: float, hi: float) -> list:
    """The part of a straight line that is between two heights."""
    (x0, y0), (x1, y1) = ends
    if max(y0, y1) < lo or min(y0, y1) > hi:
        return []

    def cut(x, y, ox, oy):
        for edge in (lo, hi):
            if (y < edge) if edge == lo else (y > edge):
                return x + (ox - x) * (edge - y) / (oy - y), edge
        return x, y
    return [cut(x0, y0, x1, y1), cut(x1, y1, x0, y0)]


def _figures(s: Scene, ax: Axes):
    """The numbers along both axes."""
    across, up = ax.Y(min(max(0, ax.y[0]), ax.y[1])), ax.X(min(max(0, ax.x[0]), ax.x[1]))
    for (lo, hi), way in ((ax.x, "x"), (ax.y, "y")):
        step = _nice(hi - lo)
        n = math.ceil(lo / step - 1e-9)
        while n * step <= hi + step * 1e-9:
            v = n * step
            n += 1
            crossing = abs(v) < step * 1e-6
            other = ax.y if way == "x" else ax.x
            if crossing and other[0] < 0 < other[1]:
                continue  # the axes cross there
            t = f"{v:.10g}" if 1e-4 < abs(v) < 1e6 or crossing else f"{v:.2g}"
            if way == "x":
                s.line("axes", [(ax.X(v), across - 5), (ax.X(v), across + 5)], "axis", w=2)
                s.write("axes", "0" if crossing else t, ax.X(v), across + 20, "axis", size=20)
            else:
                s.line("axes", [(up - 5, ax.Y(v)), (up + 5, ax.Y(v))], "axis", w=2)
                s.write("axes", "0" if crossing else t, up - 11, ax.Y(v), "axis", "end", size=20)


def _per(a: str, b: str) -> str:
    if a == b:
        return ""
    known = {("m", "s"): "m/s", ("m/s", "s"): "m/s²", ("J", "s"): "W", ("J", "m"): "N", ("C", "s"): "A", ("V", "A"): "Ω", ("N", "m"): "N/m"}
    return known.get((a, b), f"{a or '1'}/{b}" if b else a)


def _times(a: str, b: str) -> str:
    if not a or not b:
        return a or b
    if a == b:
        return f"{a}²"
    known = {("s", "m/s"): "m", ("s", "m/s²"): "m/s", ("m", "N"): "J", ("s", "N"): "N s", ("s", "W"): "J", ("s", "A"): "C"}
    return known.get((a, b), f"{b} {a}")


ABOUT = f"""  Lines of setup, in this order:
  - x: name letter, unit, from, to    e.g. "x: time t, s, 0, 5". The letter at the end is the one in the formulas (x if there is none). Leave the unit out for pure maths: "x: x, -4, 4"
  - y: name letter, unit              its ends are worked out; add ", from, to" only to force them
  - sketch                            for a shape with no figures on the axes
  - curve f = formula                 {', '.join(FUNCTIONS)}, pi and e, angles in radians; log is base 10. May end with "from 0 to 2", then "dashed", then "called y = x²"
  - points D = (1, 2) (2, 4)          data; end with "joined" to join them
  - upright L = 2                     a dashed vertical line, for an asymptote
  - point P = f at 2, or max f, or min f between 0 and 3, or root f near 4, or f meets g near 1, or (1, 3)
  - tangent T = f at 2                its gradient is worked out
  - area A = f from 0 to 3, or f to g from 0 to 3
  The names (f, D, L, P, T, A) are the parts; "axes" is there from the start. Figures for speech and claims: {{P.x}}, {{P.y}}, {{T.slope}}, {{A.size}} (all positive), {{A.net}} (below the axis counts as negative)."""
