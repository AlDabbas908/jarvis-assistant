"""Economics diagrams. The model only names one and what happens in it ("tax", "demand right"): every curve and point is
worked out here, the way an IB Economics teacher wants them. Points come from where curves cross, a shift is an
arrow between the old curve and the new one, two shifts go through the point in between, and SRAS crosses LRAS.

Each diagram sets `values` for its prices and quantities, which the model's claims ("P2 > P1") are checked against.
"""
from __future__ import annotations

import math
import re

from .scene import Axes, CantDraw, Scene

MOVE = 2.0  # how far a curve moves along, of 10
SIZES = {"small": 0.55, "large": 1.35}
STEEP = {"demand": {"elastic": -0.35, "inelastic": -2.2, "": -0.9}, "supply": {"elastic": 0.35, "inelastic": 2.2, "": 0.9}}


class Line:
    """y = a + bx"""

    def __init__(self, a: float, b: float):
        self.a, self.b = a, b

    def __call__(self, x: float) -> float:
        return self.a + self.b * x

    def x(self, y: float) -> float:
        return (y - self.a) / self.b

    def along(self, dx: float) -> "Line":
        return Line(self.a - self.b * dx, self.b)

    def up(self, dy: float) -> "Line":
        return Line(self.a + dy, self.b)

    @staticmethod
    def through(x: float, y: float, b: float) -> "Line":
        return Line(y - b * x, b)


def meet(f: Line, g: Line) -> tuple[float, float]:
    x = (g.a - f.a) / (f.b - g.b)
    return x, f(x)


def root(f, lo: float, hi: float) -> float:
    """Where f, which changes sign between lo and hi, is 0."""
    if f(lo) * f(hi) > 0:
        raise CantDraw("those curves don't cross on this diagram")
    for _ in range(80):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if f(lo) * f(mid) > 0 else (lo, mid)
    return (lo + hi) / 2


class Board:
    """What the diagrams have in common."""

    def __init__(self, options: "Options"):
        self.o, self.s = options, Scene()
        self.tags: list[dict] = []   # names beside the axes
        self.drawn: dict = {}        # each straight curve: where it starts and ends
        self.points: list[tuple] = []
        self.ax = Axes(self.s)

    def axes(self, x: str, y: str):
        self.ax.draw(self.o.x or x, self.o.y or y)

    def curve(self, part: str, f: Line, name: str, ink: str, dash: bool = False, lo: float = 0.0, hi: float = 9.6):
        ends = self.ax.straight(f.a, f.b, lo, hi)
        self.drawn[f.a, f.b] = ends
        self.s.line(part, [self.ax.at(*p) for p in ends], ink, dash)
        end = ends[-1]
        self.s.label(part, name, *self.ax.at(*end), ink, "e ne se n s" if end[0] > 8.9 else ("n ne e nw" if f.b > 0 else "e se ne s"), gap=9)

    def bend(self, part: str, f, lo: float, hi: float, name: str, ink: str, sides: str = "e ne n se", steps: int = 70):
        """A curve that isn't straight."""
        xs = [lo + (hi - lo) * i / steps for i in range(steps + 1)]
        pts = [(x, f(x)) for x in xs]
        pts = [p for p in pts if -0.001 <= p[1] <= 10]
        self.s.line(part, [self.ax.at(*p) for p in pts], ink)
        self.s.label(part, name, *self.ax.at(*pts[-1]), ink, sides, gap=9)

    def tag(self, part: str, axis: str, v: float, name: str):
        """A name beside an axis, kept clear of one already there: each keeps the side it is really on."""
        x, y = (self.ax.X(v), self.ax.BOTTOM + 24) if axis == "x" else (self.ax.LEFT - 12, self.ax.Y(v))
        near = [t for t in self.tags if t["axis"] == axis and abs((t["x"] if axis == "x" else t["y"]) - (x if axis == "x" else y)) < (40 if axis == "x" else 25)]
        if any(t["name"] == name for t in near):
            return
        if first := next((t for t in near if abs(t["v"] - v) < 0.02), None):  # the very same place: "Q_1 = Q_3"
            if axis == "x":
                self.tags.append({"axis": "", "x": x + 7 * len(first["name"]), "y": y, "name": f"= {name}", "part": part})
            return
        mark = {"axis": axis, "v": v, "name": name, "x": x, "y": y, "part": part}
        self.tags.append(mark)

    def _tags(self):
        """Write the names on the axes, spread out where two would run into each other."""
        for axis, key, room, lo, hi in (("x", "x", 44, 60, 940), ("y", "y", 27, 20, 560)):
            tags = sorted((t for t in self.tags if t["axis"] == axis), key=lambda t: t[key])
            for _ in range(60):
                for a, b in zip(tags, tags[1:]):
                    need = room if axis == "y" else 10 + 11 * (len(a["name"]) + len(b["name"])) / 2 + 12
                    short = need - (b[key] - a[key])
                    if short > 0.1:
                        a[key], b[key] = max(lo, a[key] - short / 2), min(hi, b[key] + short / 2)
            for t in tags:
                self.s.write(t["part"], t["name"], t["x"], t["y"], "plain", "middle" if axis == "x" else "end", 23)
        for t in self.tags:
            if not t["axis"]:
                self.s.write(t["part"], t["name"], t["x"], t["y"], "plain", "start", 23)

    def point(self, part: str, x: float, y: float, name: str = "", xn: str = "", yn: str = "", sides: str = "e ne n nw se w s sw", values: bool = True):
        """A point, with dotted lines to the axes where it has names there."""
        X, Y = self.ax.at(x, y)
        if yn:
            self.s.line(part, [(X, Y), (self.ax.LEFT, Y)], "guide", True, 2)
            self.tag(part, "y", y, yn)
        if xn:
            self.s.line(part, [(X, Y), (X, self.ax.BOTTOM)], "guide", True, 2)
            self.tag(part, "x", x, xn)
        self.s.dot(part, X, Y)
        self.points.append((x, y))
        if name:
            self.s.label(part, name, X, Y, "point", sides, gap=11)
        for n, v in ((yn, y), (xn, x)):
            if n and values:
                self.s.values[n.replace("_", "")] = v

    def moved(self, part: str, old: Line, new: Line, *near: tuple):
        """The arrow of a shift, from the old curve to the new one, where both are drawn. near: points to stay clear of."""
        def on(f, y):
            (x0, _), (x1, _) = self.drawn[f.a, f.b]
            return x0 + 0.3 < f.x(y) < x1 - 0.3
        best, most = None, -1.0
        for k in range(95):
            y = 0.4 + k * 0.1
            if on(old, y) and on(new, y):
                a, b = old.x(y), new.x(y)
                clear = min((math.hypot(max(min(a, b) - px, px - max(a, b), 0), (y - py) * 1.6) for px, py in (*self.points, *near)), default=9.0)
                clear = min(clear, 2.4) - 0.02 * abs(y - 5)
                if clear > most:
                    best, most = y, clear
        if best is None:
            raise CantDraw("that shift is too large to show")
        a, b = old.x(best), new.x(best)
        k = 0.12 if b > a else -0.12
        self.s.arrow(part, self.ax.at(a + k, best), self.ax.at(b - k, best))

    def aside(self, part: str, old: float, new: float, *near: tuple):
        """The same between two upright curves."""
        ys = [9.0 - 0.1 * k for k in range(80)]
        y = max(ys, key=lambda y: (min(min((abs(y - py) for _, py in (*self.points, *near)), default=9), 1.3), y))
        k = 0.12 if new > old else -0.12
        self.s.arrow(part, self.ax.at(old + k, y), self.ax.at(new - k, y))

    def walk(self, part: str, a: tuple, b: tuple):
        """The arrow of a movement along a curve that stayed where it was."""
        k = 0.16
        go = lambda t: (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
        self.s.arrow(part, self.ax.at(*go(k)), self.ax.at(*go(1 - k)), w=5)

    def region(self, part: str, corners, name: str, ink: str = "good", sides: str = ""):
        pts = [self.ax.at(*c) for c in corners]
        self.s.area(part, pts, ink)
        self.s.extra.add(part)
        cx, cy = sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
        self.s.label(part, name, cx, cy, ink, sides or "c n s e w ne se nw sw", size=22, gap=10)

    def span(self, part: str, x0: float, x1: float, y: float, name: str, ink: str = "point", sides: str = "s n"):
        """A gap, measured along."""
        self.s.extra.add(part)
        self.s.arrow(part, self.ax.at(x0, y), self.ax.at(x1, y), ink, both=True)
        self.s.label(part, name, *self.ax.at((x0 + x1) / 2, y), ink, sides, size=22, gap=6)

    def done(self, *extra: str) -> Scene:
        self.s.extra |= set(extra)
        self._tags()
        return self.s


class Options:
    """The lines under the diagram's name: what happens, and how the curves are."""

    def __init__(self, lines: list[str], allowed: dict, name: str):
        self.x = self.y = ""
        self.events: list[tuple[str, str, float]] = []
        self.set: dict[str, str] = {}
        curves, words = allowed.get("curves", ()), allowed.get("words", ())
        for raw in lines:
            line = re.sub(r"\s+", " ", raw.strip())
            axis = re.fullmatch(r"([xy])(?: axis)? ?: ?(.+)", line, re.I)
            if axis:
                setattr(self, axis[1].lower(), axis[2][:44])
                continue
            line = line.lower().rstrip(".")
            m = re.fullmatch(r"(\w+) (?:shifts? )?(right|left)(?: (small|large))?", line)
            if m and m[1] in curves:
                self.events.append((m[1], m[2], SIZES.get(m[3] or "", 1.0)))
                continue
            m = re.fullmatch(r"(demand|supply) (elastic|inelastic)", line)
            if m and allowed.get("slopes"):
                self.set[m[1]] = m[2]
                continue
            if line in words:
                self.set[line] = line
                continue
            can = [*(f"{c} right" for c in curves), *(f"{c} left" for c in curves), *(["demand elastic", "supply inelastic"] if allowed.get("slopes") else []), *words, "x: ...", "y: ..."]
            raise CantDraw(f"the {name} diagram has no option {raw!r}. It takes: {', '.join(can)}")
        if len(self.events) > 2:
            raise CantDraw("no more than two shifts on one diagram")

    def has(self, *words: str) -> str:
        return next((w for w in words if w in self.set), "")


def _curves(o: Options) -> tuple[Line, Line]:
    """Demand and supply that meet in the middle."""
    return tuple(Line.through(5, 5, STEEP[c][o.set.get(c, "")]) for c in ("demand", "supply"))


# ---------- markets ----------
def market(o: Options) -> Scene:
    b = Board(o)
    b.axes("Quantity (Q)", "Price (P)")
    now = dict(zip(("demand", "supply"), _curves(o)))
    count = {c: 1 for c in now}
    many = {c: any(e[0] == c for e in o.events) for c in now}
    for c, letter in (("demand", "D"), ("supply", "S")):
        b.curve(f"{letter}1", now[c], f"{letter}_1" if many[c] else letter, c)
    at = meet(now["demand"], now["supply"])
    b.point("E1", *at, "E_1", "Q_1", "P_1")
    for n, (c, way, size) in enumerate(o.events, 2):
        old, letter = now[c], c[0].upper()
        new = now[c] = old.along(MOVE * size * (1 if way == "right" else -1))
        count[c] += 1
        name = f"{letter}{count[c]}"
        b.curve(name, new, f"{letter}_{count[c]}", c)
        was, at = at, meet(now["demand"], now["supply"])
        b.moved(name, old, new, at)
        b.walk(f"E{n}", was, at)
        b.point(f"E{n}", *at, f"E_{n}", f"Q_{n}", f"P_{n}")
        b.s.needs[f"E{n}"] = (name,)
    return b.done()


def _wedge(o: Options, up: float) -> Scene:
    """A specific tax (up > 0) or subsidy: supply moves up or down by the same amount all along."""
    b, tax = Board(o), up > 0
    b.axes("Quantity (Q)", "Price (P)")
    d, s = _curves(o)
    new = s.up(up)
    q1, p1 = meet(d, s)
    q2, pc = meet(d, new)
    pp = s(q2)
    b.curve("D", d, "D", "demand")
    b.curve("S1", s, "S_1", "supply")
    b.point("E1", q1, p1, "E_1", "Q_1", "P_1", "e ne se s n")
    b.curve("S2", new, "S_1 + tax" if tax else "S_1 + subsidy", "supply")
    b.walk("E2", (q1, p1), (q2, pc))
    b.point("E2", q2, pc, "E_2", "Q_2", "P_c", "n ne nw e" if tax else "s se sw e")
    b.s.values |= {"Pc": pc, "Pp": pp}
    b.point("Pp", q2, pp, "", "", "P_p")
    b.s.arrow("wedge", b.ax.at(q2, pp), b.ax.at(q2, pc), both=True)
    b.s.label("wedge", "tax" if tax else "subsidy", *b.ax.at(q2, (pc + pp) / 2), "point", "e w" if not tax else "w e", size=22, gap=8)
    hi, lo = max(pc, pp), min(pc, pp)
    if tax:
        b.region("consumer burden", [(0, p1), (0, pc), (q2, pc), (q2, p1)], "paid by consumers", "demand")
        b.region("producer burden", [(0, pp), (0, p1), (q2, p1), (q2, pp)], "paid by producers", "supply")
        b.region("revenue", [(0, lo), (0, hi), (q2, hi), (q2, lo)], "tax revenue", "good")
        b.s.values |= {"consumer burden": (pc - p1) * q2, "producer burden": (p1 - pp) * q2, "revenue": (hi - lo) * q2}
    else:
        b.region("spending", [(0, lo), (0, hi), (q2, hi), (q2, lo)], "government spending", "bad")
        b.s.values["spending"] = (hi - lo) * q2
    b.region("welfare loss", [(q2, pc), (q1, p1), (q2, pp)], "welfare loss", "bad", "e ne se n s")
    b.s.needs |= {"E2": ("S2",), "Pp": ("E2",), "wedge": ("E2", "Pp"), "consumer burden": ("Pp", "E1"), "producer burden": ("Pp", "E1"), "revenue": ("Pp",), "spending": ("Pp",), "welfare loss": ("Pp", "E1")}
    return b.done("wedge")


def tax(o: Options) -> Scene:
    return _wedge(o, 2.0)


def subsidy(o: Options) -> Scene:
    return _wedge(o, -2.0)


def _control(o: Options, by: float) -> Scene:
    """A price held above (by > 0) or below where the market would have it."""
    b, floor = Board(o), by > 0
    b.axes("Quantity (Q)", "Price (P)")
    d, s = _curves(o)
    q, p = meet(d, s)
    held = p + by
    qd, qs = d.x(held), s.x(held)
    if min(qd, qs) < 0.6 or max(qd, qs) > 9.4:
        held = p + by * 0.45  # flat curves: a smaller change is plenty
        qd, qs = d.x(held), s.x(held)
    b.curve("D", d, "D", "demand")
    b.curve("S", s, "S", "supply")
    b.point("E", q, p, "E", "Q_e", "P_e", "e ne se n s")
    line = "floor" if floor else "ceiling"
    b.s.line(line, [b.ax.at(0, held), b.ax.at(9.6, held)], "good", w=4)
    b.tag(line, "y", held, "P_min" if floor else "P_max")
    b.s.label(line, f"price {line}", *b.ax.at(9.6, held), "good", "nw n" if floor else "sw s", size=22, gap=8)
    b.s.values["Pmin" if floor else "Pmax"] = held
    b.point("Qd", qd, held, "", "Q_d", "")
    b.point("Qs", qs, held, "", "Q_s", "")
    gap = "surplus" if floor else "shortage"
    b.span(gap, min(qd, qs), max(qd, qs), held + (0.55 if floor else -0.55), gap, sides="n s" if floor else "s n")
    b.s.values[gap] = abs(qd - qs)
    traded = min(qd, qs)
    b.region("welfare loss", [(traded, d(traded)), (q, p), (traded, s(traded))], "welfare loss", "bad", "w nw sw e")
    b.s.needs |= {"Qd": (line,), "Qs": (line,), gap: ("Qd", "Qs"), "welfare loss": ("Qd", "Qs", "E")}
    return b.done()


def price_ceiling(o: Options) -> Scene:
    return _control(o, -1.7)


def price_floor(o: Options) -> Scene:
    return _control(o, 1.7)


def _externality(o: Options, producing: bool, harm: bool) -> Scene:
    b = Board(o)
    b.axes("Quantity (Q)", "Costs and benefits (P)")
    d, s = Line.through(5, 5, -0.8), Line.through(5, 5, 0.8)
    q, p = meet(d, s)
    if producing:
        social, name, ink, where = s.up(2.0 if harm else -2.0), "MSC", "supply", (lambda f: meet(d, f))
        b.curve("D", d, "D = MPB = MSB", "demand", hi=8.4)
        b.curve("S", s, "S = MPC", "supply", hi=9.0)
    else:
        social, name, ink, where = d.up(-2.0 if harm else 2.0), "MSB", "demand", (lambda f: meet(f, s))
        b.curve("D", d, "D = MPB", "demand", hi=8.8)
        b.curve("S", s, "S = MPC = MSC", "supply", hi=8.0)
    b.point("market", q, p, "", "Q_m", "P_m")
    b.curve(name, social, name, ink, hi=9.0)
    b.s.arrow("external", b.ax.at(q, p), b.ax.at(q, social(q)), both=True)
    b.s.label("external", f"external {'cost' if harm else 'benefit'}", *b.ax.at(q, (p + social(q)) / 2), "point", "e w", size=22, gap=8)
    qo, po = where(social)
    b.point("optimum", qo, po, "", "Q_opt", "P_opt")
    b.region("welfare loss", [(q, p), (q, social(q)), (qo, po)], "welfare loss" if harm else "potential welfare gain", "bad" if harm else "good", "w nw sw e" if harm else "e se ne w")
    b.s.needs |= {"external": (name, "market"), "optimum": (name,), "welfare loss": ("optimum", "market")}
    return b.done("external")


def tariff(o: Options) -> Scene:
    b = Board(o)
    b.axes("Quantity (Q)", "Price (P)")
    d, s = Line.through(5, 5.4, -0.9), Line.through(5, 5.4, 0.9)
    low, high = 2.3, 3.7
    q1, q2, q3, q4 = s.x(low), s.x(high), d.x(high), d.x(low)
    b.curve("D", d, "D_domestic", "demand")
    b.curve("S", s, "S_domestic", "supply")
    for part, p, name in (("world price", low, "S_world"), ("tariff", high, "S_world + tariff")):
        b.s.line(part, [b.ax.at(0, p), b.ax.at(9.6, p)], "other")
        b.s.label(part, name, *b.ax.at(9.6, p), "other", "nw n ne", size=22, gap=8)
        b.tag(part, "y", p, "P_w" if p == low else "P_t")
    b.s.values |= {"Pw": low, "Pt": high, "Q1": q1, "Q2": q2, "Q3": q3, "Q4": q4, "imports before": q4 - q1, "imports after": q3 - q2}
    for part, q, p, n in (("Q1", q1, low, 1), ("Q4", q4, low, 4), ("Q2", q2, high, 2), ("Q3", q3, high, 3)):
        b.point(part, q, p, "", f"Q_{n}", "")
        b.s.needs[part] = ("world price",) if p == low else ("tariff",)
    b.span("imports before", q1, q4, 0.95, "imports before")
    b.span("imports after", q2, q3, 1.75, "imports after", sides="n s")
    b.region("revenue", [(q2, low), (q2, high), (q3, high), (q3, low)], "tariff revenue", "good")
    b.region("production loss", [(q1, low), (q2, high), (q2, low)], "loss", "bad", "nw w n")
    b.region("consumption loss", [(q3, high), (q4, low), (q3, low)], "loss", "bad", "ne e n")
    b.s.needs |= {"imports before": ("Q1", "Q4"), "imports after": ("Q2", "Q3"), "revenue": ("Q2", "Q3"), "production loss": ("Q1", "Q2"), "consumption loss": ("Q3", "Q4")}
    return b.done()


# ---------- firms ----------
def _costs(fixed: float):
    """Marginal and average total cost from one total cost curve, so MC cuts ATC at its lowest point."""
    return (lambda q: 4 - 1.2 * q + 0.15 * q * q), (lambda q: fixed / q + 4 - 0.6 * q + 0.05 * q * q)


def _box(b: Board, q: float, p: float, cost: float):
    """Abnormal profit, or a loss, for the whole output."""
    if abs(p - cost) < 1e-3:
        return
    won = p > cost
    b.region("profit" if won else "loss", [(0, cost), (0, p), (q, p), (q, cost)], "abnormal profit" if won else "loss", "good" if won else "bad")


def monopoly(o: Options) -> Scene:
    b, losing = Board(o), bool(o.has("loss"))
    b.axes("Quantity (Q)", "Price, costs and revenue")
    ar, mr = Line(9, -0.8), Line(9, -1.6)
    mc, atc = _costs(16 if losing else 2)
    q = root(lambda x: mr(x) - mc(x), 0.5, 9)
    p, cost = ar(q), atc(q)
    best = root(lambda x: ar(x) - mc(x), 4, 9.9)
    b.curve("AR", ar, "D = AR", "demand")
    b.curve("MR", mr, "MR", "demand", dash=True)
    b.bend("MC", mc, 0.4, 9.0, "MC", "supply", "n e ne")
    b.bend("ATC", atc, 0.5 if not losing else 2.2, 9.4, "ATC", "other", "e se ne")
    b.point("output", q, mr(q), "MR = MC", "Q_m", "", "sw w s se")
    b.point("price", q, p, "", "", "P_m")
    b.point("cost", q, cost, "", "", "C")
    b.s.values |= {"ATC": cost, "MC": mc(q)}
    _box(b, q, p, cost)
    b.point("efficient output", best, ar(best), "P = MC", "Q_c", "P_c", "n ne e")
    xs = [q + (best - q) * i / 20 for i in range(21)]
    b.region("welfare loss", [*((x, ar(x)) for x in xs), *((x, mc(x)) for x in reversed(xs))], "welfare loss", "bad", "s e se c")
    b.s.needs |= {"output": ("MR", "MC"), "price": ("output", "AR"), "cost": ("output", "ATC"), "profit": ("price", "cost"), "loss": ("price", "cost"), "efficient output": ("AR", "MC"), "welfare loss": ("efficient output", "price")}
    return b.done("efficient output")


def perfect_competition(o: Options) -> Scene:
    """One firm that takes the market's price."""
    b, how = Board(o), o.has("profit", "loss") or "normal"
    b.axes("Quantity (Q)", "Price, costs and revenue")
    mc, atc = _costs(8)
    lowest = root(lambda x: mc(x) - atc(x), 4.2, 9.5)
    p = atc(lowest) + {"profit": 1.7, "loss": -0.75, "normal": 0}[how]
    q = root(lambda x: mc(x) - p, 4.1, 9.9)
    b.s.line("price", [b.ax.at(0, p), b.ax.at(9.6, p)], "demand")
    b.s.label("price", "P = AR = MR", *b.ax.at(9.6, p), "demand", "nw sw n s", size=23, gap=8)
    b.tag("price", "y", p, "P")
    b.s.values["P"] = p
    b.bend("MC", mc, 0.4, 9.6, "MC", "supply", "n ne nw")
    b.bend("ATC", atc, 1.25, 9.6, "ATC", "other", "e ne se n s")
    b.point("output", q, p, "", "Q", "")
    cost = atc(q)
    b.s.values |= {"ATC": cost, "MC": mc(q)}
    if how != "normal":
        b.point("cost", q, cost, "", "", "C")
        _box(b, q, p, cost)
    b.s.needs |= {"output": ("price", "MC"), "cost": ("output", "ATC"), "profit": ("cost",), "loss": ("cost",)}
    return b.done()


# ---------- the whole economy ----------
def _gap(b: Board, y: float, full: float, at: float = 0.75):
    if abs(y - full) < 0.05:
        return
    name = "recessionary gap" if y < full else "inflationary gap"
    b.span("gap", min(y, full), max(y, full), at, name, "bad")
    b.s.values["gap"] = full - y
    b.s.needs["gap"] = ("LRAS",) if "LRAS" in b.s.parts else ("AS",)


def ad_as(o: Options) -> Scene:
    """AD, SRAS and LRAS. A shock from full employment unless told the economy starts with a gap."""
    b = Board(o)
    b.axes("Real GDP (Y)", "Average price level (PL)")
    full = 5.4
    sras = Line.through(full, 5, 0.8)
    start = o.has("recessionary gap", "inflationary gap")
    ad = Line.through(full, 5, -0.8).along({"recessionary gap": -MOVE, "inflationary gap": MOVE}.get(start, 0))
    now = {"ad": ad, "sras": sras}
    count = {"ad": 1, "sras": 1, "lras": 1}
    many = {e[0] for e in o.events}
    if "lras" in many:
        many.add("sras")
    names = {"ad": "AD", "sras": "SRAS"}

    def long_run(n: int, x: float, old: float | None = None):
        part = "LRAS" if n == 1 else f"LRAS{n}"
        b.s.line(part, [b.ax.at(x, 0), b.ax.at(x, 9.7)], "other", w=4)
        b.s.label(part, f"LRAS_{n}" if "lras" in many else "LRAS", *b.ax.at(x, 9.7), "other", "n ne e nw", gap=4)
        if old is not None:
            b.aside(part, old, x, (0, 5), (0, 7))
        b.tag(part, "x", x, "Y_p" if n == 1 else f"Y_p{n}")
        b.s.values["Yp" if n == 1 else f"Yp{n}"] = x

    b.curve("AD1", ad, "AD_1" if "ad" in many else "AD", "demand")
    b.curve("SRAS1", sras, "SRAS_1" if "sras" in many else "SRAS", "supply", hi=9.0)
    long_run(1, full)
    at, n = meet(ad, sras), 1
    letters = "ABC"
    on = abs(at[0] - full) < 1e-6  # then Y1 is Yp, and one name is enough
    b.point("A", *at, "A", "" if on else "Y_1", "PL_1", "e se w ne")
    b.s.values["Y1"] = at[0]
    for c, way, size in o.events:
        dx = MOVE * size * (1 if way == "right" else -1)
        count[c] += 1
        needs = ()
        if c == "lras":  # what the economy can make changes, so SRAS moves with it
            long_run(count[c], full + dx, full)
            needs = (f"LRAS{count[c]}",)
            full += dx
            old, c = now["sras"], "sras"
            count[c] += 1
            # by itself: on to the new long-run equilibrium. With another shift: as far as LRAS
            new = Line.through(full, now["ad"](full), 0.8) if len(o.events) == 1 else old.along(dx)
        else:
            old, new = now[c], now[c].along(dx)
        n += 1
        now[c] = new
        part = f"{names[c]}{count[c]}"
        b.curve(part, new, f"{names[c]}_{count[c]}", {"ad": "demand", "sras": "supply"}[c], hi=9.0 if c == "sras" else 9.6)
        was, at = at, meet(now["ad"], now["sras"])
        b.moved(part, old, new, at)
        b.walk(letters[n - 1], was, at)
        same = abs(at[0] - full) < 0.02
        b.point(letters[n - 1], *at, letters[n - 1], "" if same else f"Y_{n}", f"PL_{n}", "e ne w se n")
        b.s.values[f"Y{n}"] = at[0]
        b.s.needs[letters[n - 1]] = (part, *needs)
    _gap(b, at[0], full)
    if "gap" in b.s.needs:
        b.s.needs["gap"] = ("LRAS" if count["lras"] == 1 else f"LRAS{count['lras']}", letters[n - 1])
    return b.done()


def keynesian(o: Options) -> Scene:
    """AD on the Keynesian AS curve: flat, then rising, then upright at full employment."""
    b, full = Board(o), 7.6
    b.axes("Real GDP (Y)", "Average price level (PL)")
    low, top, bend = 2.6, 7.0, 3.6  # flat at `low`, then a quarter of an ellipse up to full employment
    height = lambda y: low if y < bend else top - (top - low) * math.sqrt(max(0.0, 1 - ((y - bend) / (full - bend)) ** 2))
    falls = o.events and o.events[0][1] == "left"  # then there has to be room to fall on the flat part
    start = {"deep recession": 3.4 if falls else 1.6, "full employment": full}.get(o.has("deep recession", "full employment"), 5.2)
    pts = [(0, low), *((bend + (full - bend) * math.sin(math.pi * i / 80), top - (top - low) * math.cos(math.pi * i / 80)) for i in range(41)), (full, 9.6)]
    b.s.line("AS", [b.ax.at(*p) for p in pts], "supply")
    b.s.label("AS", "AS", *b.ax.at(full, 9.6), "supply", "ne e n", gap=6)
    b.tag("AS", "x", full, "Y_p")
    b.s.line("AS", [b.ax.at(full, 0), b.ax.at(full, top)], "guide", True, 2)
    b.s.values["Yp"] = full
    ad = Line.through(start, 7.4 if start == full else height(start), -1.0)

    def meets(f):
        """Where AD crosses: on the upright part if it is still above the curve at full employment."""
        return (full, f(full)) if f(full) >= top else (lambda y: (y, height(y)))(root(lambda y: f(y) - height(y), 0.01, full))

    b.curve("AD1", ad, "AD_1" if o.events else "AD", "demand")
    y, pl = meets(ad)
    b.point("A", y, pl, "A", "" if y == full else "Y_1", "PL_1", "ne n e")
    b.s.values["Y1"] = y
    for n, (_, way, size) in enumerate(o.events, 2):
        old, ad = ad, ad.along(MOVE * size * (1 if way == "right" else -1))
        b.curve(f"AD{n}", ad, f"AD_{n}", "demand")
        was, (y, pl) = pl, meets(ad)
        if pl > 9.4 or y < 0.5:
            raise CantDraw("AD would leave the board: a smaller shift, or another starting point")
        b.moved(f"AD{n}", old, ad, (y, pl))
        b.point("ABC"[n - 1], y, pl, "ABC"[n - 1], "" if y == full else f"Y_{n}", "" if abs(pl - was) < 1e-9 else f"PL_{n}", "ne n e")
        b.s.values |= {f"Y{n}": y, f"PL{n}": pl}
        b.s.needs["ABC"[n - 1]] = (f"AD{n}",)
    if full - y > 0.35:
        _gap(b, y, full)
        b.s.needs["gap"] = ("ABC"[len(o.events)],)
    return b.done()


def money_market(o: Options) -> Scene:
    b = Board(o)
    b.axes("Quantity of money (Q)", "Interest rate (i)")
    supply, md = 5.0, Line.through(5, 5, -0.9)
    count, many = {"ms": 1, "md": 1}, {e[0] for e in o.events}

    def upright(n, x):
        part = f"MS{n}"
        b.s.line(part, [b.ax.at(x, 0), b.ax.at(x, 9.6)], "supply")
        b.s.label(part, f"MS_{n}" if "ms" in many else "MS", *b.ax.at(x, 9.6), "supply", "n ne nw", gap=4)
        return part

    upright(1, supply)
    b.curve("MD1", md, "MD_1" if "md" in many else "MD", "demand")
    b.point("E1", supply, md(supply), "E_1", "Q_1", "i_1", "ne e sw")
    for n, (c, way, size) in enumerate(o.events, 2):
        dx, was = MOVE * size * (1 if way == "right" else -1), (supply, md(supply))
        count[c] += 1
        if c == "ms":
            supply += dx
            part = upright(count[c], supply)
            b.aside(part, supply - dx, supply, (supply, md(supply)))
        else:
            old, md = md, md.along(dx)
            part = f"MD{count[c]}"
            b.curve(part, md, f"MD_{count[c]}", "demand")
            b.moved(part, old, md, (supply, md(supply)))
        at = (supply, md(supply))
        b.walk(f"E{n}", was, at)
        b.point(f"E{n}", *at, f"E_{n}", f"Q_{n}" if c == "ms" else "", f"i_{n}", "ne e sw")
        b.s.needs[f"E{n}"] = (part,)
    return b.done()


def phillips(o: Options) -> Scene:
    """Inflation against unemployment, short run and long run."""
    b = Board(o)
    b.axes("Unemployment rate (%)", "Inflation rate (%)")
    natural = 5.0
    short = lambda up: (lambda u: 14 / (u + 0.6) - 14 / (natural + 0.6) + 3 + up)
    case = o.has("ad up", "ad down", "ad up then long run", "stagflation")
    if not case:
        case = "ad up"
    one = short(0)
    many = case in ("ad up then long run", "stagflation")
    b.bend("SRPC1", one, 1.0, 9.4, "SRPC_1" if many else "SRPC", "demand", "e ne n")
    b.s.line("LRPC", [b.ax.at(natural, 0), b.ax.at(natural, 9.6)], "other", w=4)
    b.s.label("LRPC", "LRPC", *b.ax.at(natural, 9.6), "other", "n ne", gap=4)
    b.tag("LRPC", "x", natural, "NRU")
    b.s.values["NRU"] = natural
    b.point("A", natural, one(natural), "A", "", "π_1", "ne e sw")
    b.s.values |= {"inflation1": one(natural), "unemployment1": natural}

    def second(part, u, pi, n):
        b.point(part, u, pi, part, "" if u == natural else f"U_{n}", f"π_{min(n, 2)}", "ne e n sw")
        b.s.values |= {f"inflation{n}": pi, f"unemployment{n}": u}

    if case == "stagflation":
        two = short(2.4)
        b.bend("SRPC2", two, 1.6, 9.4, "SRPC_2", "demand", "e ne n")
        u = 6.8
        b.s.arrow("SRPC2", b.ax.at(8.4, one(8.4) + 0.15), b.ax.at(8.4, two(8.4) - 0.15))
        second("B", u, two(u), 2)
        b.s.needs["B"] = ("SRPC2",)
    else:
        u = 7.6 if case == "ad down" else 3.0
        second("B", u, one(u), 2)
        if case == "ad up then long run":
            rise = one(u) - one(natural)  # expectations catch up with the inflation at B
            b.bend("SRPC2", short(rise), 2.6, 9.4, "SRPC_2", "demand", "e ne n")
            second("C", natural, one(natural) + rise, 3)
            b.s.needs["C"] = ("SRPC2",)
    return b.done()


# ---------- the rest ----------
def ppc(o: Options) -> Scene:
    b, grows = Board(o), bool(o.has("growth"))
    b.axes("Consumer goods", "Capital goods")
    size = 6.6
    edge = lambda k: (lambda x: k * max(0.0, 1 - (x / k) ** 2) ** 0.5)
    f = edge(size)

    def frontier(part, k, name):
        pts = [(k * math.sin(math.pi * i / 160), k * math.cos(math.pi * i / 160)) for i in range(81)]
        b.s.line(part, [b.ax.at(*p) for p in pts], "demand")
        b.s.label(part, name, *b.ax.at(k * 0.94, edge(k)(k * 0.94)), "demand", "ne e", gap=12)

    frontier("PPC1", size, "PPC_1" if grows else "PPC")
    (ax_, ay), (bx, by) = (2.4, f(2.4)), (5.2, f(5.2))
    for part, x, y in (("A", ax_, ay), ("B", bx, by)):
        b.point(part, x, y, part, f"C_{part}", f"K_{part}", "ne n e")
    b.point("inside", 3.0, 2.6, "X", sides="ne e")
    b.point("outside", 7.4, 6.2, "Z", sides="ne e")
    b.s.arrow("opportunity cost", b.ax.at(ax_, ay), b.ax.at(ax_, by), "bad")
    b.s.label("opportunity cost", "given up", *b.ax.at(ax_, (ay + by) / 2), "bad", "w e", size=22, gap=8)
    b.s.arrow("opportunity cost", b.ax.at(ax_, by), b.ax.at(bx, by), "good")
    b.s.label("opportunity cost", "gained", *b.ax.at((ax_ + bx) / 2, by), "good", "s n", size=22, gap=8)
    b.s.needs["opportunity cost"] = ("A", "B")
    if grows:
        frontier("PPC2", 8.6, "PPC_2")
        k = 0.7071
        b.s.arrow("PPC2", b.ax.at(size * k + 0.1, size * k + 0.1), b.ax.at(8.6 * k - 0.1, 8.6 * k - 0.1))
    return b.done("inside", "outside", "opportunity cost")


def lorenz(o: Options) -> Scene:
    b = Board(o)
    b.ax = Axes(b.s, (0, 100), (0, 100))
    b.axes("Cumulative % of population", "Cumulative % of income")
    b.s.line("equality", [b.ax.at(0, 0), b.ax.at(100, 100)], "guide", w=3)
    b.s.label("equality", "line of equality", *b.ax.at(58, 58), "plain", "nw w n", size=22, gap=10)
    for v in (20, 40, 60, 80, 100):
        b.tag("equality", "x", v, str(v))
        b.tag("equality", "y", v, str(v))

    def curve(part, k, name, ink, at):
        pts = [(i, 100 * (i / 100) ** k) for i in range(101)]
        b.s.line(part, [b.ax.at(*p) for p in pts], ink)
        b.s.label(part, name, *b.ax.at(at, 100 * (at / 100) ** k), ink, "se e s", gap=12)
        b.s.values["Gini" + part[1:]] = 1 - 2 / (k + 1)
        return pts

    other = o.has("more equal", "less equal")
    pts = curve("L1", 2.4, "Lorenz curve_1" if other else "Lorenz curve", "demand", 72)
    b.s.area("area A", [b.ax.at(*p) for p in pts], "good")
    b.s.label("area A", "A", *b.ax.at(58, 42), "good", "c", gap=1)
    b.s.area("area B", [b.ax.at(*p) for p in [*pts, (100, 0)]], "other")
    b.s.label("area B", "B", *b.ax.at(84, 14), "other", "c", gap=1)
    if other:
        curve("L2", 1.7 if other == "more equal" else 3.6, "Lorenz curve_2", "supply", 50 if other == "more equal" else 84)
    b.s.needs |= {"area A": ("L1", "equality"), "area B": ("L1",)}
    return b.done("area A", "area B")


SLOPES = {"slopes": True}
# name: (how it is drawn, the options it takes, what the model is told of it)
DIAGRAMS = {
    "market": (market, {"curves": ("demand", "supply"), "slopes": True},
               "supply and demand. Options, in the order they happen: demand right, demand left, supply right, supply left (add small or large to say which moved more), at most two. "
               "Also demand elastic, demand inelastic, supply elastic, supply inelastic. Parts: D1, S1, E1, then D2 or S2 and E2 for the first shift, and E3 for a second. Values: P1, Q1, P2, Q2, P3, Q3. "
               "If both curves move, only one of price and quantity is certain; say the other depends on which moved more. Rename the axes for labour, foreign exchange and the like"),
    "tax": (tax, SLOPES, "a specific indirect tax. Options: demand elastic, demand inelastic, supply elastic, supply inelastic. Parts: D, S1, E1, S2, E2, Pp (what producers keep), wedge, consumer burden, producer burden, revenue, welfare loss. "
                         "Show either the two burdens or the revenue, not all three. Values: P1, Q1, Q2, Pc (rises), Pp (falls), consumer burden, producer burden, revenue. The less elastic side bears more"),
    "subsidy": (subsidy, SLOPES, "a specific subsidy. Options as for tax. Parts: D, S1, E1, S2, E2, Pp (what producers get), wedge, spending, welfare loss. Values: P1, Q1, Q2 (more), Pc (falls), Pp (rises), spending"),
    "price ceiling": (price_ceiling, SLOPES, "a maximum price below equilibrium, such as rent control. Options as for tax. Parts: D, S, E, ceiling, Qd, Qs, shortage, welfare loss. Values: Pe, Qe, Pmax, Qd, Qs"),
    "price floor": (price_floor, SLOPES, "a minimum price above equilibrium, or a minimum wage (then x: Quantity of labour, y: Wage rate). Options as for tax. Parts: D, S, E, floor, Qd, Qs, surplus, welfare loss. Values: Pe, Qe, Pmin, Qd, Qs. "
                                         "The welfare loss is for a floor without government buying"),
    "negative production externality": (lambda o: _externality(o, True, True), {}, "e.g. a polluting factory. Parts: D, S (MPC), market, MSC (above), external, optimum, welfare loss. Values: Qm > Qopt, Pm < Popt"),
    "positive production externality": (lambda o: _externality(o, True, False), {}, "e.g. training workers. Parts: D, S (MPC), market, MSC (below), external, optimum, welfare loss. Values: Qm < Qopt, Pm > Popt"),
    "negative consumption externality": (lambda o: _externality(o, False, True), {}, "e.g. cigarettes. Parts: D (MPB), S, market, MSB (below), external, optimum, welfare loss. Values: Qm > Qopt, Pm > Popt"),
    "positive consumption externality": (lambda o: _externality(o, False, False), {}, "e.g. vaccination. Parts: D (MPB), S, market, MSB (above), external, optimum, welfare loss. Values: Qm < Qopt, Pm < Popt"),
    "tariff": (tariff, {}, "Parts: D, S, world price, Q1, Q4, imports before, tariff, Q2, Q3, imports after, revenue, production loss, consumption loss. At Pw home firms make Q1 and people buy Q4; with the tariff Q2 and Q3. Values: Pw, Pt, Q1 to Q4"),
    "monopoly": (monopoly, {"words": ("loss",)}, "Option: loss. Parts: AR, MR, MC, ATC, output (MR = MC), price (read up to AR), cost, profit (or loss), efficient output (P = MC), welfare loss. Values: Pm, Qm, Pc, Qc, ATC, MC"),
    "perfect competition": (perfect_competition, {"words": ("profit", "loss", "normal")}, "one firm. Option: profit, loss or normal. Parts: price (P = AR = MR), MC, ATC, output, and with profit or loss also cost and profit or loss. Values: P, Q, ATC, MC"),
    "ad as": (ad_as, {"curves": ("ad", "sras", "lras"), "words": ("recessionary gap", "inflationary gap", "full employment")},
              "AD, SRAS and LRAS (monetarist or new classical). Where it starts: full employment (default), recessionary gap or inflationary gap. Then shifts: ad, sras or lras, right or left, small or large. "
              "A second shift the other way takes output exactly back to where it was; add small if it only closes part of the gap. LRAS brings SRAS along: by itself to the new long-run equilibrium, together with an ad shift only as far as LRAS moves. Parts: AD1, SRAS1, LRAS, A, then AD2 or SRAS2 (and LRAS2), B, C, and gap if there is one at the end. Values: PL1, Y1, PL2, Y2, PL3, Y3, Yp"),
    "keynesian": (keynesian, {"curves": ("ad",), "words": ("deep recession", "recession", "full employment")},
                  "AD on the Keynesian AS curve. Where it starts: deep recession (the flat part), recession (default) or full employment. Shifts: ad right or left. Parts: AS, AD1, A, AD2, B, gap. Values: PL1, Y1, PL2, Y2, Yp"),
    "money market": (money_market, {"curves": ("ms", "md")}, "money supply and demand. Shifts: ms or md, right or left. Parts: MS1, MD1, E1, MS2 or MD2, E2. Values: i1, i2, Q1, Q2"),
    "phillips": (phillips, {"words": ("ad up", "ad down", "ad up then long run", "stagflation")},
                 "the Phillips curve. One option: ad up (A to B, up the SRPC), ad down, ad up then long run (adds SRPC2 and C, back at the natural rate), stagflation (SRPC moves out). Parts: SRPC1, LRPC, A, B, SRPC2, C. "
                 "Values: inflation1, unemployment1, inflation2, unemployment2, inflation3, unemployment3"),
    "ppc": (ppc, {"words": ("growth",)}, "a production possibilities curve. Option: growth. Parts: PPC1, A, B, inside (X), outside (Z), opportunity cost (from A to B), PPC2. Name the goods with x: and y:"),
    "lorenz": (lorenz, {"words": ("more equal", "less equal")}, "Option: more equal or less equal, for a second curve. Parts: equality, L1, area A, area B, L2. Values: Gini1, Gini2 (drawn curves, not a real country's)"),
}


def draw(setup: list[str]) -> Scene:
    """setup: the diagram's name, then its options, a line each."""
    lines = [x for x in (s.strip() for s in setup) if x]
    name = re.sub(r"^diagram:\s*", "", lines[0].lower()).replace("-", " ").strip() if lines else ""
    if name not in DIAGRAMS:
        raise CantDraw(f"there is no economics diagram called {name!r}. There are: {', '.join(DIAGRAMS)}")
    how, allowed, _ = DIAGRAMS[name]
    return how(Options(lines[1:], allowed, name))


def about() -> str:
    return "\n".join(f"  - {name}: {told}." for name, (_, _, told) in DIAGRAMS.items())
