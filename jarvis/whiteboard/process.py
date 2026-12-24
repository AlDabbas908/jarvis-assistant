"""Boxes and arrows, for how something happens: a chain, a cycle, or causes that branch. The model gives the boxes and what
leads to what; where they go is worked out here."""
from __future__ import annotations

import math
import re

from .scene import HEIGHT, WIDTH, CantDraw, Scene, wide

MOST = 9
SIZE = 23
_BOX = re.compile(r"([a-z][a-z0-9]*) ?: ?(.+)", re.I)
_LINK = re.compile(r"([a-z][a-z0-9]*) ?-> ?([a-z][a-z0-9]*)(?: ?: ?(.+))?", re.I)


def _wrap(text: str, room: float) -> list[str]:
    lines = [""]
    for word in text.split():
        if lines[-1] and wide(f"{lines[-1]} {word}", SIZE) > room:
            lines.append(word)
        else:
            lines[-1] = f"{lines[-1]} {word}".strip()
    return lines


def draw(setup: list[str]) -> Scene:
    boxes: dict[str, str] = {}
    links: list[tuple[str, str, str]] = []
    cycle = False
    for line in (re.sub(r"\s+", " ", x.strip()) for x in setup if x.strip()):
        if line.lower() == "cycle":
            cycle = True
        elif m := _LINK.fullmatch(line):
            links.append((m[1], m[2], m[3] or ""))
        elif m := _BOX.fullmatch(line):
            if m[1] in boxes:
                raise CantDraw(f"two boxes are called {m[1]}")
            if len(m[2]) > 60:
                raise CantDraw(f"the words in box {m[1]} are too long: a few words")
            boxes[m[1]] = re.sub(r" (?:-|–|—) ", ": ", m[2])
        else:
            raise CantDraw(f"can't read the line {line!r}. Write \"a: Words in the box\" or \"a -> b: what the arrow means\"")
    if not 2 <= len(boxes) <= MOST:
        raise CantDraw(f"between 2 and {MOST} boxes")
    for a, b, words in links:
        for n in (a, b):
            if n not in boxes:
                raise CantDraw(f"there is no box called {n!r}")
        if len(words) > 28:
            raise CantDraw(f"the words on {a} -> {b} are too long: three words at most")
        if a == b or sum((a, b) == (p, q) for p, q, _ in links) > 1:
            raise CantDraw(f"{a} -> {b} is there twice, or leads to itself")
    if not links:
        raise CantDraw("nothing leads to anything: add lines like \"a -> b\"")
    lone = [n for n in boxes if not any(n in (a, b) for a, b, _ in links)]
    if lone:
        raise CantDraw(f"box {lone[0]} isn't joined to anything")
    s = Scene()
    s.parts.append("board")
    at, half = _ring(boxes, links) if cycle else _layers(boxes, links)
    for n, (x, y) in at.items():
        w, h = half[n]
        s.shape(n, [(x - w, y - h), (x + w, y - h), (x + w, y + h), (x - w, y + h)], "demand" if n == next(iter(at)) and not cycle else "plain")
        rows = _wrap(boxes[n], w * 2 - 24)
        for i, row in enumerate(rows):
            s.write(n, row, x, y + (i - (len(rows) - 1) / 2) * SIZE * 1.25, "plain", size=SIZE)
    for a, b, words in links:
        part = f"{a}->{b}"
        both = any((p, q) == (b, a) for p, q, _ in links)
        (x0, y0), (x1, y1) = _ends(at[a], half[a], at[b], half[b])
        if both:  # there and back again: side by side
            d = math.hypot(x1 - x0, y1 - y0) or 1
            ox, oy = -(y1 - y0) / d * 13, (x1 - x0) / d * 13
            x0, y0, x1, y1 = x0 + ox, y0 + oy, x1 + ox, y1 + oy
        s.arrow(part, (x0, y0), (x1, y1), "point", w=4)
        if words:
            flat = abs(x1 - x0) > abs(y1 - y0)
            s.label(part, words, (x0 + x1) / 2, (y0 + y1) / 2, "point", "n s ne se" if flat else "e w ne se", size=20, gap=8)
        s.needs[part] = (a, b)
    return s


def _size(text: str, room: float) -> tuple[float, float]:
    rows = _wrap(text, room - 24)
    return max(max(wide(r, SIZE) for r in rows) + 30, 90) / 2, (len(rows) * SIZE * 1.25 + 24) / 2


def _ring(boxes: dict, links: list):
    order, now = [], next(iter(boxes))
    after = {a: b for a, b, _ in links}
    while now and now not in order:
        order.append(now)
        now = after.get(now)
    if now != order[0] or len(order) != len(boxes) or len(after) != len(links):
        raise CantDraw("a cycle goes through every box once and back to the first: a -> b, b -> c, c -> a")
    half = {n: _size(t, 215) for n, t in boxes.items()}
    rx, ry = WIDTH / 2 - max(w for w, _ in half.values()) - 12, HEIGHT / 2 - max(h for _, h in half.values()) - 12
    at = {}
    for i, n in enumerate(order):
        a = -math.pi / 2 + 2 * math.pi * i / len(order)
        at[n] = (WIDTH / 2 + rx * math.cos(a), HEIGHT / 2 + ry * math.sin(a))
    return at, half


def _layers(boxes: dict, links: list):
    """Causes on the left, what they lead to on the right."""
    depth = {n: 0 for n in boxes}
    for turn in range(len(boxes) + 1):
        changed = False
        for a, b, _ in links:
            if (b, a) in [(p, q) for p, q, _ in links] and list(boxes).index(b) < list(boxes).index(a):
                continue  # the way back of a pair
            if depth[b] < depth[a] + 1:
                depth[b], changed = depth[a] + 1, True
        if not changed:
            break
    else:
        raise CantDraw("it goes round in a circle: add the line \"cycle\"")
    count = max(depth.values()) + 1
    gap = 62 + min(70, max((wide(w, 20) for _, _, w in links if w), default=0) * 0.7)  # room for the words on the arrows
    tall = max(sum(d == k for d in depth.values()) for k in range(count))
    if tall == 1 and count > 4:  # a long chain goes along, down and back
        order = sorted(boxes, key=depth.get)
        rows = math.ceil(count / 4) if count > 8 else 2
        per = math.ceil(count / rows)
        half = {n: _size(t, WIDTH / per - gap) for n, t in boxes.items()}
        at = {}
        for i, n in enumerate(order):
            row, col = divmod(i, per)
            col = col if row % 2 == 0 else per - 1 - col
            at[n] = ((col + 0.5) * WIDTH / per, (row + 0.5) * HEIGHT / rows)
        return at, half
    if count > 5 or tall > 5:
        raise CantDraw("that is too much for one board: at most five steps in a row and five side by side")
    room = WIDTH / count
    half = {n: _size(t, room - gap) for n, t in boxes.items()}
    at = {}
    for k in range(count):
        here = [n for n in boxes if depth[n] == k]
        if k:  # beside what leads to them, so that the arrows cross less
            before = lambda n: [at[a][1] for a, b, _ in links if b == n and a in at]
            here.sort(key=lambda n: sum(before(n)) / max(1, len(before(n))))
        for i, n in enumerate(here):
            at[n] = ((k + 0.5) * room, (i + 0.5) * HEIGHT / len(here))
    for a, b, _ in links:
        for n in boxes:
            if n not in (a, b) and _through(at[a], at[b], at[n], half[n]):
                raise CantDraw(f"the arrow from {a} to {b} would go through {n}: leave it out, or lead it through {n}")
    return at, half


def _through(a, b, c, half) -> bool:
    from .scene import _crosses

    return _crosses(a, b, (c[0] - half[0], c[1] - half[1], c[0] + half[0], c[1] + half[1]))


def _ends(a, ha, b, hb):
    """From the edge of one box to the edge of the other."""
    dx, dy = b[0] - a[0], b[1] - a[1]

    def out(h):
        return min(h[0] / abs(dx) if dx else 9e9, h[1] / abs(dy) if dy else 9e9)
    d = math.hypot(dx, dy) or 1
    p, q = out(ha) + 6 / d, 1 - out(hb) - 8 / d
    if (q - p) * d < 24:
        raise CantDraw("the boxes are too close together: fewer of them, or shorter words")
    return (a[0] + dx * p, a[1] + dy * p), (a[0] + dx * q, a[1] + dy * q)


ABOUT = f"""  Lines of setup:
  - a: Words in the box      2 to {MOST} boxes, each with a short name (a, b, c) and a few words
  - a -> b: words            an arrow, with up to three words on it, or none
  - cycle                    if it goes round, back to the first box
  The parts are the boxes' names; an arrow comes by itself with the later of its two boxes, and its own part is "a->b"."""
