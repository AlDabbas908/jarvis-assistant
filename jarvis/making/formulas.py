"""Spreadsheet formulas that name columns and inputs instead of cells: "{Price} * {Quantity}", "SUM({Total}) * (1 + {Tax})".

A model asked for Excel's own formulas has to work out which cell everything ends up in, and gets it wrong without anyone noticing. Here it
names what it means, code turns that into cells, and code works the answer out too. So a formula that names a column that isn't there, divides
by nothing or goes round in a circle is found before the file is made, and the file shows its answers in apps that don't calculate (a phone's
preview, a mail app).

In a row's formula {Price} is this row's, {previous Balance} the row above's (0 in the first row) and {all Price} the whole column.
In a summary {Price} is the whole column. {Inputs' name} is that input, and {Other sheet!Price} a whole column or an input of another sheet.
Only the functions below are known, none of which reads anything outside the file.
"""
from __future__ import annotations

import math
import re
from datetime import date
from statistics import median, stdev

EPOCH = date(1899, 12, 30)  # what Excel counts days from


class Wrong(Exception):
    """Why a formula can't be used, in words for whoever wrote it."""


def serial(d: date) -> float:
    return float((d - EPOCH).days)


# ---------- reading ----------
_TOKEN = re.compile(r'\s*(?:(?P<num>\d+(?:\.\d+)?|\.\d+)|(?P<str>"(?:[^"]|"")*")|\{(?P<ref>[^{}]+)\}|(?P<name>[A-Za-z][A-Za-z.]*)|(?P<op><>|<=|>=|[-+*/^&=<>%(),;]))')


def parse(text: str):
    """The formula as a tree: ("num", 2.0), ("str", ..), ("ref", ..), ("bool", ..), ("call", name, [...]), ("op", "+", a, b), ("neg", a), ("pct", a)."""
    text, at, tokens = str(text).strip().lstrip("=").strip(), 0, []
    while at < len(text):
        m = _TOKEN.match(text, at)
        if not m or m.end() == at:
            if not text[at:].strip():
                break
            raise Wrong(f"I can't read {text[at:at + 20]!r} in it")
        tokens.append((m.lastgroup, m[m.lastgroup]))
        at = m.end()
    if not tokens:
        raise Wrong("it is empty")
    pos = 0

    def peek(*ops):
        return pos < len(tokens) and tokens[pos][0] == "op" and tokens[pos][1] in ops

    def take():
        nonlocal pos
        pos += 1
        return tokens[pos - 1][1]

    def level(ops, below):
        def go():
            a = below()
            while peek(*ops):
                a = ("op", take(), a, below())
            return a
        return go

    def one():
        nonlocal pos
        if pos >= len(tokens):
            raise Wrong("it stops too soon")
        if peek("-"):
            take()
            return ("neg", one())
        if peek("+"):
            take()
            return one()
        kind, said = tokens[pos]
        pos += 1
        if kind == "num":
            a = ("num", float(said))
        elif kind == "str":
            a = ("str", said[1:-1].replace('""', '"'))
        elif kind == "ref":
            a = ("ref", said.strip())
        elif kind == "name":
            name = said.upper()
            if name in ("TRUE", "FALSE") and not peek("("):
                a = ("bool", name == "TRUE")
            elif not peek("("):
                raise Wrong(f"{said} is not in braces, so I don't know what it is")
            elif name not in FUNCTIONS:
                raise Wrong(f"{name} is not one of the functions that can be used")
            else:
                take()
                args = []
                while not peek(")"):
                    args.append(compare())
                    if peek(",", ";"):
                        take()
                    elif not peek(")"):
                        raise Wrong("a bracket is not closed")
                take()
                low, high = FUNCTIONS[name][:2]
                if not low <= len(args) <= high:
                    raise Wrong(f"{name} has {len(args)} things in it, which is not how many it takes")
                a = ("call", name, args)
        elif said == "(":
            a = compare()
            if not peek(")"):
                raise Wrong("a bracket is not closed")
            take()
            a = ("in", a)
        else:
            raise Wrong(f"I didn't expect {said!r} there")
        while peek("%"):
            take()
            a = ("pct", a)
        return a

    power = level(("^",), one)
    times = level(("*", "/"), power)
    plus = level(("+", "-"), times)
    join = level(("&",), plus)
    compare = level(("=", "<>", "<", ">", "<=", ">="), join)
    tree = compare()
    if pos != len(tokens):
        raise Wrong(f"I didn't expect {tokens[pos][1]!r} there")
    return tree


def refs(tree) -> list[str]:
    """Everything in braces in it."""
    if tree[0] == "ref":
        return [tree[1]]
    if tree[0] == "call":
        return [r for a in tree[2] for r in refs(a)]
    return [r for a in tree[1:] if isinstance(a, tuple) for r in refs(a)]


# ---------- as Excel writes it ----------
def excel(tree, cell) -> str:
    """The formula with cells in it. cell(what is in the braces) -> "B5", "$B$5:$B$20" or a number."""
    kind = tree[0]
    if kind == "num":
        return f"{tree[1]:.15g}"
    if kind == "str":
        return '"' + tree[1].replace('"', '""') + '"'
    if kind == "bool":
        return str(tree[1]).upper()
    if kind == "ref":
        return cell(tree[1])
    if kind == "in":
        return f"({excel(tree[1], cell)})"
    if kind == "neg":
        return f"-{excel(tree[1], cell)}"
    if kind == "pct":
        return f"{excel(tree[1], cell)}%"
    if kind == "call":
        return f"{'_xlfn.' if tree[1] in NEWER else ''}{tree[1]}({','.join(excel(a, cell) for a in tree[2])})"
    return f"{excel(tree[2], cell)}{tree[1]}{excel(tree[3], cell)}"


# ---------- working it out ----------
def _num(v) -> float:
    if v is None:
        return 0.0
    if isinstance(v, list):
        raise Wrong("a whole column is used where one number belongs")
    if isinstance(v, str):
        try:
            return float(v)
        except ValueError:
            raise Wrong(f"{v[:30]!r} is words, not a number" if v else "it counts with an empty text") from None
    return float(v)


def _flat(args) -> list:
    """What SUM and the like count: numbers in cells, and numbers given by themselves. Words and empty cells in a column are passed over."""
    out = []
    for a in args:
        if isinstance(a, list):
            out += [float(v) for v in a if isinstance(v, (int, float)) and not isinstance(v, bool)]
        elif a is not None and a != "":
            out.append(_num(a))
    return out


def _same(a, b) -> int:
    """-1, 0 or 1, in Excel's order: numbers before words, words whatever their capitals."""
    if a is None:
        a = "" if isinstance(b, str) else 0.0
    if b is None:
        b = "" if isinstance(a, str) else 0.0
    rank = lambda v: 2 if isinstance(v, bool) else 1 if isinstance(v, str) else 0
    x, y = (rank(a), a.lower() if isinstance(a, str) else a), (rank(b), b.lower() if isinstance(b, str) else b)
    return (x > y) - (x < y)


_TESTS = {"=": lambda c: c == 0, "<>": lambda c: c != 0, "<": lambda c: c < 0, ">": lambda c: c > 0, "<=": lambda c: c <= 0, ">=": lambda c: c >= 0}


def _meets(want):
    """COUNTIF's ">=50", "Yes" or "A*" as a test."""
    m = re.fullmatch(r"(<>|<=|>=|=|<|>)?(.*)", want, re.S) if isinstance(want, str) else None
    op, what = (m[1] or "=", m[2]) if m else ("=", want)
    if isinstance(what, str):
        try:
            what = float(what)
        except ValueError:
            pass
    if isinstance(what, str):
        shape = re.compile("".join(".*" if ch == "*" else "." if ch == "?" else re.escape(ch) for ch in what), re.I | re.S)
        if op in ("=", "<>"):
            return lambda v: bool(shape.fullmatch("" if v is None else v if isinstance(v, str) else "\0")) == (op == "=")
        return lambda v: isinstance(v, str) and _TESTS[op](_same(v, what))

    def test(v):
        if isinstance(v, str) and op in ("=", "<>"):  # Excel counts the words "2025" as 2025 here, though nowhere else
            try:
                v = float(v)
            except ValueError:
                pass
        return (isinstance(v, (int, float)) and _TESTS[op](_same(v, what))) or (op == "<>" and not isinstance(v, (int, float)))
    return test


def _column(v) -> list:
    if not isinstance(v, list):
        raise Wrong("it needs a whole column there")
    return v


def _where(pairs, among=None) -> list:
    """The rows (or what `among` has there) that meet every test."""
    cols = [(_column(c), _meets(w)) for c, w in pairs]
    if len({len(c) for c, _ in cols} | ({len(among)} if among is not None else set())) > 1:
        raise Wrong("the columns in it are not equally long")
    keep = [n for n in range(len(cols[0][0])) if all(test(c[n]) for c, test in cols)]
    return keep if among is None else [among[n] for n in keep]


def _mean(v):
    if not v:
        raise Wrong("it averages nothing")
    return sum(v) / len(v)


def _round(x, n, how):
    k = 10 ** int(_num(n))
    v = _num(x) * k
    v = float(f"{v:.10f}")
    return math.copysign(how(abs(v)), v) / k


def _pmt(rate, n, pv, fv=None):
    r, n, pv, fv = _num(rate), _num(n), _num(pv), _num(fv)
    if not n:
        raise Wrong("it is paid over no time at all")
    return -(pv + fv) / n if not r else -(r * (fv + pv * (1 + r) ** n)) / ((1 + r) ** n - 1)


def _match(x, col, how=1.0):
    if _num(how):
        raise Wrong("MATCH only looks for the exact thing here, so its last part must be 0")
    for n, v in enumerate(_column(col), 1):
        if v is not None and _same(v, x) == 0:
            return float(n)
    raise Wrong(f"it can't find {x!r}")


def _index(col, n):
    col, n = _column(col), int(_num(n))
    if not 1 <= n <= len(col):
        raise Wrong("it looks past the end of a column")
    return col[n - 1]


def _nth(col, n, most):
    got = sorted(_flat([_column(col)]), reverse=most)
    if not 1 <= int(_num(n)) <= len(got):
        raise Wrong("there aren't that many numbers")
    return got[int(_num(n)) - 1]


def _rank(x, col, up=0.0):
    x, got = _num(x), _flat([_column(col)])
    return 1.0 + sum(v < x if _num(up) else v > x for v in got)


def _of(v) -> date:
    from datetime import timedelta

    return EPOCH + timedelta(days=int(_num(v)))


def _text(v) -> str:
    return "" if v is None else str(v).upper() if isinstance(v, bool) else f"{v:.15g}" if isinstance(v, float) else str(v)


def _sqrt(x) -> float:
    if _num(x) < 0:
        raise Wrong("it takes the root of a number under nothing")
    return math.sqrt(_num(x))


def _times(*cols):
    cols = [_column(c) for c in cols]
    if len({len(c) for c in cols}) > 1:
        raise Wrong("the columns in it are not equally long")
    return float(sum(math.prod(v if isinstance(v, (int, float)) else 0.0 for v in row) for row in zip(*cols)))


ANY = 60
NEWER = {"DAYS"}  # came after Excel 2007, so a file has to say so: without it Excel shows #NAME?
FUNCTIONS = {  # name: (fewest, most, how). IF, IFERROR, AND and OR are worked out in value(), as they don't look at everything
    "IF": (2, 3, None), "IFERROR": (2, 2, None), "AND": (1, ANY, None), "OR": (1, ANY, None),
    "SUM": (1, ANY, lambda *a: float(sum(_flat(a)))), "AVERAGE": (1, ANY, lambda *a: _mean(_flat(a))),
    "MIN": (1, ANY, lambda *a: min(_flat(a), default=0.0)), "MAX": (1, ANY, lambda *a: max(_flat(a), default=0.0)),
    "MEDIAN": (1, ANY, lambda *a: median(_flat(a)) if _flat(a) else _mean([])), "STDEV": (1, ANY, lambda *a: stdev(_flat(a)) if len(_flat(a)) > 1 else _mean([])),
    "COUNT": (1, ANY, lambda *a: float(len(_flat(a)))),
    "COUNTA": (1, ANY, lambda *a: float(sum(v is not None for x in a for v in (x if isinstance(x, list) else [x])))),
    "COUNTBLANK": (1, 1, lambda c: float(sum(v is None or v == "" for v in _column(c)))),
    "COUNTIF": (2, 2, lambda c, w: float(len(_where([(c, w)])))),
    "COUNTIFS": (2, ANY, lambda *a: float(len(_where(list(zip(a[::2], a[1::2])))))),
    "SUMIF": (2, 3, lambda c, w, s=None: float(sum(_flat([_where([(c, w)], _column(s if s is not None else c))])))),
    "SUMIFS": (3, ANY, lambda s, *a: float(sum(_flat([_where(list(zip(a[::2], a[1::2])), _column(s))])))),
    "AVERAGEIF": (2, 3, lambda c, w, s=None: _mean(_flat([_where([(c, w)], _column(s if s is not None else c))]))),
    "NOT": (1, 1, lambda a: not a), "N": (1, 1, lambda a: float(a) if isinstance(a, (int, float)) else 0.0),
    "ROUND": (2, 2, lambda x, n: _round(x, n, lambda v: math.floor(v + 0.5))), "ROUNDUP": (2, 2, lambda x, n: _round(x, n, math.ceil)),
    "ROUNDDOWN": (2, 2, lambda x, n: _round(x, n, math.floor)), "INT": (1, 1, lambda x: float(math.floor(_num(x)))), "ABS": (1, 1, lambda x: abs(_num(x))),
    "SQRT": (1, 1, _sqrt), "POWER": (2, 2, lambda a, b: _num(a) ** _num(b)),
    "MOD": (2, 2, lambda a, b: _num(a) - _num(b) * math.floor(_num(a) / _num(b))), "PMT": (3, 4, _pmt), "SUMPRODUCT": (1, ANY, _times),
    "LARGE": (2, 2, lambda c, n: _nth(c, n, True)), "SMALL": (2, 2, lambda c, n: _nth(c, n, False)), "RANK": (2, 3, _rank),
    "MATCH": (2, 3, _match), "INDEX": (2, 2, _index),
    "TODAY": (0, 0, None), "YEAR": (1, 1, lambda v: float(_of(v).year)), "MONTH": (1, 1, lambda v: float(_of(v).month)), "DAY": (1, 1, lambda v: float(_of(v).day)),
    "WEEKDAY": (1, 1, lambda v: float(_of(v).isoweekday() % 7 + 1)), "DAYS": (2, 2, lambda a, b: _num(a) - _num(b)),
    "LEN": (1, 1, lambda v: float(len(_text(v)))), "UPPER": (1, 1, lambda v: _text(v).upper()), "LOWER": (1, 1, lambda v: _text(v).lower()),
    "TRIM": (1, 1, lambda v: " ".join(_text(v).split())), "ISBLANK": (1, 1, lambda v: v is None),
}


def value(tree, get, today: date | None = None):
    """What it comes to. get(what is in the braces) -> a number, words, True, None for an empty cell, or a list for a column."""
    go = lambda t: value(t, get, today)
    kind = tree[0]
    if kind in ("num", "str", "bool"):
        return tree[1]
    if kind == "ref":
        return get(tree[1])
    if kind == "in":
        return go(tree[1])
    if kind == "neg":
        return -_num(go(tree[1]))
    if kind == "pct":
        return _num(go(tree[1])) / 100
    if kind == "call":
        name, args = tree[1], tree[2]
        if name == "IF":
            yes = go(args[0])
            return go(args[1]) if (yes if isinstance(yes, bool) else _num(yes)) else go(args[2]) if len(args) > 2 else False
        if name == "IFERROR":
            try:
                got = go(args[0])
                return 0.0 if got is None else got
            except Wrong:
                return go(args[1])
        if name in ("AND", "OR"):
            got = [x if isinstance(x, list) else [x] for x in map(go, args)]
            all_ = [bool(v) for x in got for v in x if v is not None and not isinstance(v, str)]
            return all(all_) if name == "AND" else any(all_)
        if name == "TODAY":
            return serial(today or date.today())
        try:
            got = FUNCTIONS[name][2](*map(go, args))
        except ZeroDivisionError:
            raise Wrong("it divides by nothing") from None
        except (OverflowError, ValueError) as e:
            raise Wrong("it can't be worked out") from e
        return got
    op, a, b = tree[1], go(tree[2]), go(tree[3])
    if op == "&":
        return _text(a) + _text(b)
    if op in _TESTS:
        if isinstance(a, list) or isinstance(b, list):
            raise Wrong("a whole column is compared where one cell belongs")
        return _TESTS[op](_same(a, b))
    a, b = _num(a), _num(b)
    if op == "/":
        if not b:
            raise Wrong("it divides by nothing")
        return a / b
    if op == "^":
        try:
            got = a ** b
        except (OverflowError, ZeroDivisionError):
            raise Wrong("it can't be worked out") from None
        if isinstance(got, complex):
            raise Wrong("it takes the root of a number under nothing")
        return got
    return a + b if op == "+" else a - b if op == "-" else a * b
