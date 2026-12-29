"""Type a table only after seeing its other cells. Keep the reading when there is no safe conversion."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .making.common import clean, day
from .making.formulas import serial
from .making.sheet import _letters, _shape
from .receipts import _TOKEN as CURRENCY


@dataclass(frozen=True)
class Reading:
    text: str = ""
    check: bool = False
    span: int = 1  # 0 is covered by the heading beside it


@dataclass
class Cell:
    value: str | float | None
    kind: str = "text"
    check: bool = False
    span: int = 1
    unit: str = ""
    places: int = 0

    @property
    def format(self):
        if self.kind == "text":
            return "@"
        return _shape(self.kind, self.unit, [], words=True, places=self.places)


@dataclass
class Table:
    rows: list[list[Cell]]
    rtl: bool
    wrong: list[tuple[int, int]]

    def report(self, top=1, left=1, reverse=False, colour=True):
        n = sum(c.check for row in self.rows for c in row)
        out = f"{n} cell{'s' if n != 1 else ''} to check" + (", marked in yellow." if n and colour else ".")
        if self.wrong:
            where = ", ".join(f"{_letters(left - 1 + (len(self.rows[i]) - 1 - j if reverse else j))}{top + i}" for i, j in self.wrong)
            out += f" The totals don't add up at {where}."
        return out


_UNIT = rf"{CURRENCY}|د\.?\s?ا\.?|ر\.?س\.?"
_AMOUNT = re.compile(rf"(?P<sign>[+−-]?)\s*(?P<before>{_UNIT})?\s*(?P<minus>[−-]?)\s*"
                     rf"(?P<digits>\d(?:[\d.,' ٫٬]*\d)?)\s*(?P<after>{_UNIT}|[%٪])?", re.I)
_LOCAL_DATE = re.compile(r"(\d{1,2})([./-])(\d{1,2})\2(\d{4})")
_UNREADABLE = re.compile(r"(?:[?？�▯□]+|\[?(?:unreadable|illegible|unclear)\]?)", re.I)
_TOTAL = re.compile(r"(?:grand |sub ?)?totals?|sum|(?:ال)?(?:مجموع|[إا]جمالي|مجموع الكلي)", re.I)


def _digits(t):
    return "".join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in t)


def _amount(t):
    brackets = t.startswith("(") and t.endswith(")")
    m = _AMOUNT.fullmatch(t[1:-1].strip() if brackets else t)
    if not m or m["before"] and m["after"] or sum(map(bool, (brackets, m["sign"], m["minus"]))) > 1:
        return None
    return m["digits"], m["before"] or m["after"] or "", brackets or (m["sign"] or m["minus"]) in ("-", "−")


def _conventions(rows):
    """A single 1,234 or 1.234 doesn't settle the question. Look for decisive examples."""
    decimals, dates = set(), set()
    for row in rows:
        for r in row:
            t = _digits(r.text.strip())
            if r.check:
                continue
            if m := _LOCAL_DATE.fullmatch(t):
                if 12 < int(m[1]) <= 31:
                    dates.add("day")
                if 12 < int(m[3]) <= 31:
                    dates.add("month")
            elif amount := _amount(t):
                n = amount[0]
                signs = re.findall("[.,]", n)
                if len(set(signs)) == 2 or len(signs) == 1 and (len(n.split(signs[0])[-1]) != 3 or n.startswith("0")):
                    decimals.add(signs[-1])
                elif len(signs) > 1:
                    decimals.add("," if signs[0] == "." else ".")
    return decimals, dates


def _cell(r, decimals, dates):
    original = clean(r.text).strip()
    t = _digits(" ".join(original.split()))
    if not r.span or not t or _UNREADABLE.fullmatch(t):
        return Cell(None, check=bool(r.span), span=r.span)
    word = Cell(original, check=r.check or "�" in t or "?" in t, span=r.span)
    if r.span > 1:
        return word
    if m := _LOCAL_DATE.fullmatch(t):
        a, b = int(m[1]), int(m[3])
        if a <= 12 and b <= 12 and a != b and len(dates) != 1:
            word.check = True
            return word
        if b > 12 or a <= 12 and dates == {"month"}:
            a, b = b, a
        try:
            d = date(int(m[4]), b, a)
        except ValueError:
            d = None
    elif re.match(r"\d{4}[-/]\d|\d{1,2}(?:st|nd|rd|th)? [a-zA-Z]|[a-zA-Z]+ \d{1,2},? \d{4}$", t):
        d = day(t)
    else:
        d = None
    if d and d >= date(1900, 3, 1):
        return Cell(serial(d), "date", word.check)
    if _LOCAL_DATE.fullmatch(t) or re.fullmatch(r"\d{4}[-/]\d{1,2}[-/]\d{1,2}", t):
        word.check = True
        return word
    amount = _amount(t)
    if not amount:
        if re.fullmatch(r"[\d.,?OIl�]+", t) and any(c.isdigit() for c in t):
            word.check = True
        return word
    n, unit, negative = amount
    if re.match(r"0\d|0[ '٬]", n) or len(re.findall(r"\d", n)) > 15 or not unit and n.isdigit() and len(n) >= 12:
        return word
    if "." in n or "," in n:
        if len(decimals) != 1:
            word.check = True
            return word
        point, = decimals
        n = n.replace("," if point == "." else ".", "٬").replace(point, "٫")
    whole, _, fraction = n.partition("٫")
    groups = re.split(r"[٬' ]", whole)
    if (len(groups) > 1 and (len(groups[0]) > 3 or any(len(x) != 3 for x in groups[1:]))
            or fraction and not fraction.isdecimal()):
        word.check = True
        return word
    if len(groups) > 2 and unit == "" and " " in n and not fraction:
        return word  # a phone number
    value = Decimal("".join(groups) + "." + fraction)
    percent = unit in ("%", "٪")
    if percent:
        value /= 100
    return Cell(float(-value if negative else value), "percent" if percent else "money" if unit else "number",
                word.check, unit=unit, places=len(fraction))


def _total(c):
    return isinstance(c.value, str) and _TOTAL.fullmatch(c.value.strip(" :").casefold())


def _verify(rows):
    """Never supply a missing sum. Report a disagreement only when the addends are known."""
    wrong = []
    numeric = ("money", "number", "percent")

    def compare(i, j, parts):
        total = rows[i][j]
        if total.kind not in numeric or not any(x.kind in numeric for x in parts):
            return
        if (any(x.check or x.kind not in numeric for x in parts)
                or len({x.unit for x in [total, *parts] if x.unit}) > 1):
            total.check = True
        elif sum(Decimal(str(x.value)) for x in parts) != Decimal(str(total.value)):
            wrong.append((i, j))

    head = next((i for i, row in enumerate(rows) if not any(c.span > 1 for c in row)), 0)
    heading = rows[head]
    start = head + int(not any(c.kind in numeric for c in heading) or any(_total(c) for c in heading[1:]))
    total_cols = [j for j, c in enumerate(heading) if _total(c) and j > 0]
    previous = start
    for i, row in enumerate(rows[start:], start):
        label = next((c.value.casefold() for c in row if _total(c)), "")
        if label:
            first = previous if label.startswith("sub") else start
            data = [line for line in rows[first:i] if not any(_total(c) for c in line)]
            for j in range(len(row)):
                compare(i, j, [line[j] for line in data])
            previous = i + 1
        for j in total_cols:
            first = next((k for k in range(j) if row[k].kind in numeric), j)
            compare(i, j, row[first:j])
    for i, j in wrong:
        rows[i][j].check = True
    return sorted(set(wrong))


def typed(readings, rtl=False):
    conventions = _conventions(readings)
    rows = [[_cell(r, *conventions) for r in row] for row in readings]
    return Table(rows, rtl, _verify(rows))
