"""Reconstruct cells from rectangles and rules. Coordinates are in page units, down from the top left."""
from __future__ import annotations

from bisect import bisect_right
from collections import Counter
from dataclasses import dataclass
from itertools import pairwise
from statistics import median
from typing import NamedTuple

from .making.common import right_to_left
from .table_values import Reading


class Word(NamedTuple):
    """Its corners, unlike screenshot_reader's, and x and y are its middle."""
    text: str
    left: float
    top: float
    right: float
    bottom: float
    confidence: float = 1.0

    @property
    def x(self):
        return (self.left + self.right) / 2

    @property
    def y(self):
        return (self.top + self.bottom) / 2


@dataclass
class Grid:
    rows: list[list[Reading]]
    rtl: bool
    top: float
    left: float
    page: int = 1


def _read(words, span=1, check=False):
    if not words or any(w.confidence < .15 for w in words):
        return Reading("", True, span)
    rtl = right_to_left(" ".join(w.text for w in words))
    text = " ".join(w.text for w in sorted(words, key=lambda w: w.x, reverse=rtl))
    return Reading(text, check or any(w.confidence < .75 for w in words), span)


def _row(groups, rtl):
    row = []
    for reading in reversed(groups) if rtl else groups:
        row.append(reading)
        row.extend([Reading(span=0)] * (reading.span - 1))
    return row


def _join(lines, tolerance):
    """Coalesce thick strokes and adjacent segments. Each line is (level, start, end)."""
    groups = []
    for level, a, b in sorted(lines):
        if b <= a:
            continue
        if not groups or level - groups[-1][0][0] > tolerance:
            groups.append([])
        groups[-1].append((level, a, b))
    out = []
    for group in groups:
        level = median(s[0] for s in group)
        for _, a, b in sorted(group, key=lambda s: s[1]):
            if out and level == out[-1][0] and a <= out[-1][2] + tolerance:
                out[-1] = (level, out[-1][1], max(b, out[-1][2]))
            else:
                out.append((level, a, b))
    return out


def _ruled(words, horizontal, vertical, h):
    """Find grids bounded by horizontal and vertical strokes. Keep genuinely empty cells."""
    gap = h * .38
    across, down = _join(horizontal, gap), _join(vertical, gap)
    taken = set()
    for top, left, right in across:
        if (top, left, right) in taken or right - left < h * 3:
            continue
        sides = [(x, y, end) for x, y, end in down if left - gap <= x <= right + gap and y <= top + gap < end]
        bottom = min((max((b for x, a, b in sides if abs(x - edge) <= gap), default=top) for edge in (left, right)))
        if bottom <= top:
            continue
        lines = [s for s in across if top <= s[0] <= bottom + gap and abs(s[1] - left) <= gap and abs(s[2] - right) <= gap]
        ys = [s[0] for s in lines]
        if len(ys) < 3:
            continue
        bars = [(x, a, b) for x, a, b in down if left + gap < x < right - gap and top <= (a + b) / 2 <= ys[-1]]
        xs = [left]
        for x, a, b in bars:
            if x > xs[-1] + gap:
                xs.append(x)
        xs.append(right)
        if not 3 <= len(xs) <= 101 or len(xs) * len(ys) > 30000:
            continue
        inside = [w for w in words if left <= w.x < right and top <= w.y < ys[-1]]
        if len(inside) < 3:
            continue
        rtl = right_to_left(" ".join(w.text for w in inside))
        bands = [[] for _ in range(len(ys) - 1)]
        for w in inside:
            bands[bisect_right(ys, w.y) - 1].append(w)
        rows = []
        for (a, b), band in zip(pairwise(ys), bands):
            groups = []
            start = 0
            for j, edge in enumerate(xs[1:], 1):
                if j < len(xs) - 1 and not any(abs(x - edge) <= gap and lo <= (a + b) / 2 <= hi for x, lo, hi in bars):
                    continue  # a heading spans the columns
                part = [w for w in band if xs[start] <= w.x < edge]
                crosses = any(w.left < xs[start] - gap or w.right > edge + gap for w in part)
                groups.append(_read(part, j - start, crosses))
                start = j
            rows.append(_row(groups, rtl))
        taken.update(lines)
        yield Grid(rows, rtl, top, left), inside


def _level(words, h):
    """A small residual slope after straightening a photo. Repeated baselines vote for it."""
    if len(words) > 2000:
        return words
    sample = sorted(words, key=lambda w: w.x)[:180]
    votes = Counter()
    for i, a in enumerate(sample):
        for b in sample[i + 1:]:
            dx = b.x - a.x
            if dx >= 3 * h and abs(b.y - a.y) < dx * .32:
                votes[round((b.y - a.y) / dx, 2)] += 1
    if not votes:
        return words
    slope, n = votes.most_common(1)[0]
    if n < 2 or abs(slope) < .015 or n <= votes[0]:
        return words
    return [w._replace(top=w.top - slope * w.x, bottom=w.bottom - slope * w.x) for w in words]


def _bands(words, h):
    rows = []
    for w in sorted(_level(words, h), key=lambda w: w.y):
        if not rows or w.y - rows[-1][0].y > .65 * h:
            rows.append([])
        rows[-1].append(w)
    for row in rows:
        parts = []
        for w in sorted(row, key=lambda w: w.left):
            if not parts or w.left - parts[-1][-1].right > h * .95:
                parts.append([])
            parts[-1].append(w)
        yield parts


def _distance(a, b):
    """A column may be left, centre or right aligned."""
    l, r = a[0].left - b[0].left, a[-1].right - b[-1].right
    return min(abs(l), abs(r), abs(l + r) / 2)


def _plain(bands, h):
    # Use repeated anchors, not a count of words. A missing middle cell mustn't shift a row.
    counts = Counter(len(line) for line in bands if len(line) >= 2)
    if not counts:
        return
    size = max(counts, key=lambda n: (counts[n] >= 2, n))
    if size > 100 or len(bands) * size > 30000:
        return
    full = [line for line in bands if len(line) == size]
    ref = full[len(full) // 2]
    if size >= 4:
        # Two blocks side by side have a wide, persistent gutter between them.
        gaps = [b[0].left - a[-1].right for a, b in pairwise(ref)]
        cut = gaps.index(max(gaps)) + 1
        if 2 <= cut <= size - 2 and max(gaps) > max(5 * h, 2.2 * median(gaps)):
            mid = (ref[cut - 1][-1].right + ref[cut][0].left) / 2
            for side in (True, False):
                block = [[p for p in line if (p[0].x < mid) == side] for line in bands]
                yield from _plain([line for line in block if line], h)
            return
    rtl = right_to_left(" ".join(w.text for line in bands for p in line for w in p))
    rows, matched = [], 0
    for i, line in enumerate(bands):
        if i == 0 and len(line) == 1:
            # A centred title above all columns.
            part = line[0]
            if abs(part[0].left + part[-1].right - ref[0][0].left - ref[-1][-1].right) <= 4 * h:
                rows.append(_row([_read(part, size)], rtl))
            continue
        slots = [[] for _ in ref]
        shaky = set()
        for part in line:
            distances = [_distance(part, anchor) for anchor in ref]
            j = distances.index(min(distances))
            if distances[j] > 1.6 * h or slots[j]:
                shaky.add(j)
            slots[j].extend(part)
        if sum(bool(p) and j not in shaky for j, p in enumerate(slots)) >= 2:
            matched += 1
        rows.append(_row([_read(p, check=j in shaky) for j, p in enumerate(slots)], rtl))
    if matched >= 2 and not all(all(c.text == "" for c in row) for row in rows):
        yield Grid(rows, rtl, bands[0][0][0].top, ref[0][0].left)


def layout(words, horizontal=(), vertical=()):
    words = [w for w in words if w.text.strip() and w.bottom > w.top and w.right > w.left]
    if len(words) < 3:
        return []
    if len(words) > 12000 or len(horizontal) + len(vertical) > 5000:
        raise ValueError("Too much on one page")
    h = median(w.bottom - w.top for w in words)
    grids, taken = [], set()
    for grid, inside in _ruled(words, horizontal, vertical, h):
        grids.append(grid)
        taken.update(inside)
    bands = list(_bands([w for w in words if w not in taken], h))
    gaps = [b[0][0].y - a[0][0].y for a, b in pairwise(bands)]
    limit = max(3.6 * h, 1.9 * median(gaps)) if len(gaps) >= 3 else 5 * h
    start = 0
    for i, gap in enumerate(gaps, 1):
        if gap > limit:
            grids.extend(_plain(bands[start:i], h))
            start = i
    grids.extend(_plain(bands[start:], h))
    return sorted(grids, key=lambda g: (g.top, g.left))


def combine(pages):
    """Only consecutive pages with compatible columns can continue the same table."""
    def header(row):
        return [r.text.strip().casefold() for r in row]

    result, last = [], None
    for page, grids in enumerate(pages, 1):
        for grid in grids:
            grid.page = page
        if last and len(grids) == 1 and last.rtl == grids[0].rtl and len(last.rows[0]) == len(grids[0].rows[0]):
            more = grids[0].rows
            head = int(any(r.span > 1 for r in last.rows[0]))
            skip = int(head and header(more[0]) == header(last.rows[0]))
            repeated = header(more[skip]) == header(last.rows[head]) and any(c.isalpha() for r in more[skip] for c in r.text)
            # Without a repeated heading, require the same pattern of numeric columns.
            def numeric(row):
                return {i for i, r in enumerate(row) if any(c.isdigit() for c in r.text) and not any(c.isalpha() for c in r.text)}

            sample = numeric(more[0])
            if repeated or sample and any(numeric(row) == sample for row in last.rows[head:]):
                last.rows.extend(more[skip + int(repeated):])
                continue
        result.extend(grids)
        last = grids[0] if len(grids) == 1 else None
    return result
