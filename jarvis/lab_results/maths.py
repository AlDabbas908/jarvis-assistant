"""Measured points, independent of the simulated physics lab. No rounding until display."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from statistics import fmean


@dataclass(frozen=True)
class Value:
    n: float | None = None
    error: float | None = None
    why: str = ""


def mean(readings, instrument=None, method="larger"):
    present = [n for n in readings if n is not None]
    if not present:
        return Value(why="missing")
    half = (max(present) - min(present)) / 2 if len(present) > 1 else None
    if method == "instrument" or method == "larger" and instrument is not None and (half is None or instrument >= half):
        return Value(fmean(present), instrument, "instrument")
    return Value(fmean(present), half, "half range" if half is not None else "unspecified")


def calculate(op, a, b=None):
    """The product rule written without division works at zero as well."""
    x, u = a.n, a.error
    if x is None or b and b.n is None:
        return Value(why="missing")
    if op == "square":
        return Value(x*x, None if u is None else 2*abs(x)*u)
    if op == "inverse":
        if x == 0:
            return Value(why="division by zero")
        return Value(1/x, None if u is None else u/x**2)
    if op in ("log", "ln"):
        if x <= 0:
            return Value(why="log needs positive values")
        base = math.log(10) if op == "log" else 1
        return Value(math.log(x)/base, None if u is None else u/(x*base))
    y, v = b.n, b.error
    known = u is not None and v is not None
    if op in ("+", "-"):
        return Value(x+y if op == "+" else x-y, u+v if known else None)
    if op == "*":
        return Value(x*y, abs(y)*u + abs(x)*v if known else None)
    if op == "/":
        if y == 0:
            return Value(why="division by zero")
        return Value(x/y, (abs(y)*u + abs(x)*v)/y**2 if known else None)
    raise ValueError("Use a square, reciprocal, log, sum, difference, product or quotient.")


@dataclass
class Column:
    name: str
    unit: str = ""
    raw: tuple[int, ...] = ()
    instrument: float | None = None
    errors: int | None = None  # raw column of row-specific instrument uncertainties
    method: str = "larger"
    op: str = ""
    inputs: tuple[int, ...] = ()
    values: list[Value] = field(default_factory=list)

    @property
    def label(self):
        return self.name + (f" ({self.unit})" if self.unit else "")


@dataclass(frozen=True)
class Point:
    row: int
    x: float
    y: float
    dx: float = 0
    dy: float = 0


@dataclass(frozen=True)
class Line:
    m: float
    c: float

    def at(self, x):
        return self.m*x + self.c


@dataclass
class Fit:
    line: Line | None = None
    r2: float | None = None
    low: Line | None = None
    high: Line | None = None
    note: str = ""

    @property
    def uncertainty(self):
        if self.low and self.high:
            return (self.high.m - self.low.m)/2


def least_squares(points):
    if len(points) < 2:
        return Fit(note="I need two complete pairs for a line.")
    x, y = fmean(p.x for p in points), fmean(p.y for p in points)
    xx = math.fsum((p.x-x)**2 for p in points)
    if not xx or all(p.x == points[0].x for p in points):
        return Fit(note="Vertical line. Gradient, intercept and R² are undefined.")
    m = math.fsum((p.x-x)*(p.y-y) for p in points)/xx
    line = Line(m, y-m*x)
    yy = math.fsum((p.y-y)**2 for p in points)
    residual = math.fsum((p.y-line.at(p.x))**2 for p in points)
    return Fit(line, 1-residual/yy if yy and any(p.y != points[0].y for p in points) else None)


def bounds(points, sign):
    """For m = sign*k, k >= 0, the intercept must be in every rectangle's interval.
    Each lower endpoint must be <= every upper endpoint. Each pair therefore
    gives a lower or upper bound on k, or an impossibility independent of k.
    """
    low, high = 0., math.inf
    for p in points:
        for q in points:
            rise = p.y - q.y - (p.dy + q.dy)
            run = sign*(p.x-q.x) + (p.dx + q.dx)
            if run > 0:
                low = max(low, rise/run)
            elif run < 0:
                high = min(high, rise/run)
            elif rise > 0:
                return None
    if low > high and not math.isclose(low, high, rel_tol=1e-12):
        return None
    return sorted((sign*low, sign*max(low, high)))


def fit(points, errors=True):
    result = least_squares(points)
    if not result.line:
        return result
    if not errors:
        result.note = "No uncertainties supplied. No limiting gradients."
        return result
    spans = [s for sign in (-1, 1) if (s := bounds(points, sign))]
    if not spans:
        result.note = "No straight line crosses all the error bars."
        return result
    lo, hi = min(s[0] for s in spans), max(s[1] for s in spans)
    if not math.isfinite(lo) or not math.isfinite(hi):
        result.note = "The error bars allow unbounded gradients."
        return result

    def edge(m):
        return Line(m, max(p.y - p.dy - m*p.x - abs(m)*p.dx for p in points))

    result.low, result.high = edge(lo), edge(hi)
    return result


def unusual(points):
    """Flag only. Prefer the point whose absence leaves the closest straight line."""
    if len(points) < 4:
        return None
    candidates = []
    for p in points:
        rest = [q for q in points if q is not p]
        line = least_squares(rest).line
        if not line:
            continue
        rms = math.sqrt(fmean((q.y-line.at(q.x))**2 for q in rest))
        gap = abs(p.y-line.at(p.x))
        if gap > max(4*rms, 2*(p.dy + abs(line.m)*p.dx), 1e-12*max(abs(q.y) for q in points)):
            candidates.append((rms, -gap, p.row))
    return min(candidates)[2] if candidates else None


def figures(error):
    """Two significant figures in an uncertainty, value to the same place."""
    return 1 - math.floor(math.log10(float(f"{error:.2g}"))) if error else None


def fmt(n, error=None):
    if n is None:
        return "—"
    places = figures(error)
    if places is None:
        return f"{n:.7g}"
    return f"{round(n, places):.{max(0, places)}f}"


def shown(n, error):
    return fmt(n, error) + (" ± " + fmt(error, error) if error is not None else "")


@dataclass
class Table:
    # Raw strings remain separate, including empty and uncertain cells.
    headers: list[str]
    rows: list[list[str]]
    numbers: list[list[float | None]]
    columns: list[Column]
    x: int | None = 0
    y: int = 1
    zero: bool = False
    excluded: set[int] = field(default_factory=set)
    reviewed: set[int] = field(default_factory=set)

    def update(self):
        for c in self.columns:
            if c.raw:
                c.values = [mean([r[i] for i in c.raw], r[c.errors] if c.errors is not None else c.instrument, c.method)
                            for r in self.numbers]
            else:
                sources = [self.columns[i].values for i in c.inputs]
                c.values = [calculate(c.op, *vs) for vs in zip(*sources)]
            if any(v is not None and (not math.isfinite(v) or abs(v) > 1e60 or 0 < abs(v) < 1e-60)
                   for a in c.values for v in (a.n, a.error)):
                raise ValueError("These figures are outside the range I can plot safely.")

    def pairs(self):
        xs = self.columns[self.x].values if self.x is not None else [Value()] * len(self.rows)
        return list(zip(xs, self.columns[self.y].values))

    @property
    def title(self):
        y = self.columns[self.y].label
        return f"{y} against {self.columns[self.x].label}" if self.x is not None else y

    def points(self):
        return [Point(i, a.n, b.n, a.error or 0, b.error or 0) for i, (a, b) in enumerate(self.pairs(), 1)
                if i not in self.excluded and a.n is not None and b.n is not None]

    def result(self):
        if self.x is None:
            return Fit(note="One measured quantity. A graph needs a second quantity.")
        points = self.points()
        pairs = self.pairs()
        errors = any(v.error is not None for p in points for v in pairs[p.row-1])
        return fit(points, errors)
