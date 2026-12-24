"""A card's simple markdown as plain blocks, for a screen that isn't a web page (see lock.py).

Follows md() in static/panels.js, so a card reads the same in both places. Each block is a dict with "t":
p, h, li (with "n" when numbered, "on" when it can be ticked), code, table, bars, line or hr. Text comes as
runs: [text, style] pairs, where style is "", "b", "i" or "c" (code).
"""
from __future__ import annotations

import re

_INLINE = re.compile(r"`([^`]+)`|\*\*([^*]+)\*\*|(?<![^\s(])[*_]([^*_\s][^*_]*)[*_](?=$|[\s).,;:!?])|\[([^\]]+)\]\([^)\s]+\)")
_ITEM = re.compile(r"\s*([-*•]|\d+[.)])\s+")
_POINT = re.compile(r"\s*(.+?)\s*[:|]\s*(-?[\d,]*\.?\d+)\s*\D*$")
_RULE = re.compile(r"\s*\|?\s*:?-{2,}")


def runs(text: str) -> list[list[str]]:
    out, at = [], 0
    for m in _INLINE.finditer(text):
        if m.start() > at:
            out.append([text[at:m.start()], ""])
        out.append([m[1], "c"] if m[1] else [m[2], "b"] if m[2] else [m[3], "i"] if m[3] else [m[4], ""])
        at = m.end()
    if at < len(text) or not out:
        out.append([text[at:], ""])
    return out


def _figure(v: float, unit: str) -> str:
    if unit == "time":  # in minutes
        h, m = divmod(round(v), 60)
        return " ".join(f"{n} {u}" for n, u in ((h, "h"), (m, "min")) if n) or "0 min"
    n = f"{abs(v) if unit in ('$', '£', '€') else v:,.2f}".rstrip("0").rstrip(".")
    if unit in ("$", "£", "€"):
        return f"{'-' if v < 0 else ''}{unit}{n}"
    return n + (" " if unit and unit[0] not in "%°" else "") + unit


def chart(lines: list[str]) -> dict | None:
    """"bar" or "line" and the unit, then "label: number" lines. None if it isn't one."""
    m = re.match(r"\s*(bar|line)?\b\s*(.*)$", lines[0] if lines else "", re.I)
    kind = (m[1] or "").lower() if m else ""
    points = [(p[1], float(p[2].replace(",", ""))) for p in map(_POINT.match, lines[1 if kind else 0:]) if p]
    if len(points) < 2:
        return None
    unit = m[2].strip() if kind else ""
    made = {"t": "line" if kind == "line" else "bars", "rows": [[label, v, _figure(v, unit)] for label, v in points]}
    if made["t"] == "bars" and unit == "%" and max(v for _, v in points) <= 100:
        made["top"] = 100  # so 91% isn't drawn as a full bar
    return made


def blocks(text: str) -> list[dict]:
    lines, out, i = (text or "").replace("\r", "").split("\n"), [], 0

    def cells(line):
        return [c.strip() for c in re.sub(r"^\||\|$", "", line.strip()).split("|")]

    while i < len(lines):
        line = lines[i]
        after = lines[i + 1] if i + 1 < len(lines) else ""
        if line.lstrip().startswith("```"):
            drawn, code = re.match(r"\s*```\s*chart\b", line, re.I), []
            i += 1
            while i < len(lines) and not lines[i].lstrip().startswith("```"):
                code.append(lines[i])
                i += 1
            i += 1
            out.append((drawn and chart(code)) or {"t": "code", "text": "\n".join(code)})
        elif "|" in line and "|" in after and _RULE.match(after):
            head, rows = cells(line), []
            i += 2
            while i < len(lines) and "|" in lines[i]:
                got = cells(lines[i])
                rows.append([runs(got[n]) if n < len(got) else runs("") for n in range(len(head))])
                i += 1
            out.append({"t": "table", "head": [runs(c) for c in head], "rows": rows})
        elif m := _ITEM.match(line):
            item: dict = {"t": "li"}
            rest = line[m.end():]
            if m[1][0].isdigit():
                item["n"] = m[1].rstrip(".)") + "."
            elif tick := re.match(r"\[([ xX])\]\s+", rest):
                item["on"], rest = tick[1] != " ", rest[tick.end():]
            out.append({**item, "runs": runs(rest)})
            i += 1
        elif m := re.match(r"\s*#{1,6}\s+(.*)", line):
            out.append({"t": "h", "runs": runs(m[1])})
            i += 1
        elif re.fullmatch(r"\s*([-*_])\1{2,}\s*", line):
            out.append({"t": "hr"})
            i += 1
        elif not line.strip():
            i += 1
        else:
            para = []
            while i < len(lines) and lines[i].strip() and not _ITEM.match(lines[i]) and not re.match(r"\s*(```|#{1,6}\s)", lines[i]):
                para.append(lines[i])
                i += 1
            out.append({"t": "p", "runs": runs("\n".join(para))})
    return out
