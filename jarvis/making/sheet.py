"""An Excel workbook from a plain description of it: sheets with columns, rows, inputs to change, a summary and a chart.

Real numbers, dates and formulas (formulas.py), so the user can change a price and see everything follow. What the user may change is coloured.
Each sheet is top to bottom: its name, what to change, what it comes to, then the table with its header kept in sight, and it prints on
whole pages. Words that start with "=" stay words: nothing a file or a page said becomes a formula.
"""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from .. import file_io
from .common import BODY, HEAD, clean, day, look, number, plain, right_to_left, starts_rtl, width
from .formulas import Wrong, excel, parse, serial, value

KINDS = ("text", "number", "money", "percent", "date", "choice")
TOTALS = {"sum": "SUM", "average": "AVERAGE", "count": "COUNTA", "min": "MIN", "max": "MAX"}
MOST_ROWS, MOST_COLUMNS = 20_000, 60
_SIGNS = "$£€¥"


def _letters(n: int) -> str:
    out = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


def _key(name) -> str:
    return re.sub(r"\s+", " ", plain(name)).strip().lower()


class _Sheet:
    """One sheet: where everything is, and what every cell comes to."""

    def __init__(self, book: "_Book", d: dict, name: str):
        self.book, self.name = book, name
        self.about = plain(d.get("about"))
        self.columns = [{**c, "name": plain(c.get("name")) or f"Column {n}", "kind": c.get("kind") if c.get("kind") in KINDS else "text", "unit": plain(c.get("unit"))[:12],
                         "choices": [plain(x) for x in c.get("choices") or [] if plain(x)][:40]} for n, c in enumerate((d.get("columns") or [])[:MOST_COLUMNS], 1)]
        many = len(self.columns)
        self.rows = [[clean("" if x is None else x if isinstance(x, (int, float)) else str(x)) if not isinstance(x, (int, float)) else x for x in (list(r) + [""] * many)[:many]] for r in (d.get("rows") or [])[:MOST_ROWS]]
        for n, c in enumerate(self.columns):  # 0.5 is a half, unless 12 stands in the same column: then it is half a percent
            bare = [number(r[n]) for r in self.rows if "%" not in str(r[n])] if c["kind"] == "percent" else []
            c["hundreds"] = any(v is not None and abs(v) > 1 for v in bare)
        self.empty = max(0, min(int(d.get("empty_rows") or 0), 500)) if many else 0
        self.inputs = [{**i, "name": plain(i.get("name")), "kind": i.get("kind") if i.get("kind") in KINDS else "number", "unit": plain(i.get("unit"))[:12]} for i in d.get("inputs") or [] if plain(i.get("name"))]
        self.summary = [{**s, "label": plain(s.get("label")), "kind": s.get("kind") if s.get("kind") in KINDS else "number", "unit": plain(s.get("unit"))[:12]} for s in d.get("summary") or [] if plain(s.get("label")) and s.get("formula")]
        self.chart = d.get("chart") or {}
        self.at = {_key(c["name"]): n for n, c in reversed(list(enumerate(self.columns)))}
        self.input_at = {_key(i["name"]): n for n, i in reversed(list(enumerate(self.inputs)))}
        # Where things go, from 0: the name, what it is about, the inputs, the summary, the table.
        line = 1 + bool(self.about) + 1
        self.inputs_row = line + 1
        line += len(self.inputs) + 2 if self.inputs else 0
        self.summary_row = line + 1
        line += len(self.summary) + 2 if self.summary else 0
        self.head_row = line
        self.first = line + 1
        self.last = self.first + max(1, len(self.rows) + self.empty) - 1
        self.trees = {}
        for n, c in enumerate(self.columns):
            if c.get("formula"):
                self._read(("column", n), c["formula"], f"column {c['name']}")
        for n, s in enumerate(self.summary):
            self._read(("summary", n), s["formula"], f"summary {s['label']}")
        self.values, self._busy = {}, set()

    def _read(self, where, formula, called):
        try:
            self.trees[where] = parse(formula)
        except Wrong as e:
            self.book.problem(self, called, formula, e)

    # ---------- what is typed ----------
    def typed(self, said, column: dict):
        """A cell as a number, a date's number, or words. None for an empty one."""
        if said is None or said == "" or (isinstance(said, str) and said.strip() in ("", "-", "–", "—")):
            return None
        kind = column["kind"]
        if kind in ("number", "money", "percent"):
            v = number(said)
            if v is not None:
                if kind == "percent":
                    return v if isinstance(said, str) and ("%" in said or "٪" in said) or abs(v) <= 1 and not column.get("hundreds") else v / 100
                return v * 100 if isinstance(said, str) and said.strip().endswith(("%", "٪")) else v
        elif kind == "date" and (d := day(said)) and d.year > 1900:
            return serial(d)
        return plain(said) if isinstance(said, str) else said

    # ---------- what the braces mean ----------
    def _split(self, ref: str):
        """(sheet, whose row, what is named)"""
        sheet, name = self, ref
        if "!" in ref:
            s, n = ref.split("!", 1)
            if other := self.book.named(s.strip(" '")):
                sheet, name = other, n
        if m := re.match(r"\s*(previous|all)\s+(.+)", name, re.I):
            if _key(name) not in sheet.at and _key(name) not in sheet.input_at:
                return sheet, m[1].lower(), m[2]
        return sheet, "", name

    def place(self, ref: str, row: int | None):
        """What it names: ("cell", sheet, column, row), ("input", sheet, n), ("range", sheet, column) or ("none",) for the row above the first."""
        sheet, which, name = self._split(ref)
        key = _key(name)
        if key in sheet.at:
            n = sheet.at[key]
            if row is None or which == "all" or sheet is not self:
                return ("range", sheet, n)
            if which == "previous":
                return ("cell", sheet, n, row - 1) if row else ("none",)
            return ("cell", sheet, n, row)
        if key in sheet.input_at:
            return ("input", sheet, sheet.input_at[key])
        there = ", ".join([c["name"] for c in sheet.columns] + [i["name"] for i in sheet.inputs])
        raise Wrong(f"there is no column or input called {name.strip()!r} on {sheet.name} (there are: {there})")

    def cell(self, row: int | None):
        """For excel(): the braces as cells."""
        def go(ref: str) -> str:
            p = self.place(ref, row)
            if p[0] == "none":
                return "0"
            sheet = p[1]
            other = "" if sheet is self else "'" + sheet.name.replace("'", "''") + "'!"
            if p[0] == "input":
                return f"{other}$B${sheet.inputs_row + p[2] + 1}"
            col = _letters(p[2])
            if p[0] == "range":
                return f"{other}${col}${sheet.first + 1}:${col}${sheet.last + 1}"
            at = f"{col}{sheet.first + p[3] + 1}"
            return f"N({at})" if p[3] != row else at
        return go

    def get(self, row: int | None):
        """For value(): what is in them."""
        def go(ref: str):
            p = self.place(ref, row)
            if p[0] == "none":
                return 0.0
            sheet = p[1]
            if p[0] == "input":
                return sheet.typed(sheet.inputs[p[2]].get("value"), sheet.inputs[p[2]])
            if p[0] == "range":
                return [sheet.at_cell(n, p[2]) for n in range(len(sheet.rows) + sheet.empty)] or [None]
            v = sheet.at_cell(p[3], p[2])
            return (v if isinstance(v, (int, float)) else 0.0) if p[3] != row else v
        return go

    def bare(self, row: int) -> bool:
        """Is this a row left for the user to fill in? Its formulas then stay blank until they do."""
        return row >= len(self.rows) or all(self.typed(v, c) is None for v, c in zip(self.rows[row], self.columns) if not c.get("formula"))

    def at_cell(self, row: int, col: int):
        c, tree = self.columns[col], self.trees.get(("column", col))
        if tree is None:
            return self.typed(self.rows[row][col], c) if row < len(self.rows) else None
        if self.bare(row) and self.typing():
            return ""
        key = (row, col)
        if key not in self.values:
            if key in self._busy:
                raise Wrong("it goes round in a circle")
            self._busy.add(key)
            try:
                self.values[key] = value(tree, self.get(row), self.book.today)
            except Wrong as e:
                self.values[key] = e
            except RecursionError:
                self.values[key] = Wrong("it goes round in a circle")
            finally:
                self._busy.discard(key)
        if isinstance(self.values[key], Wrong):
            raise self.values[key]
        return self.values[key]

    def typing(self) -> list[int]:
        """The columns that are typed, not worked out."""
        return [n for n in range(len(self.columns)) if ("column", n) not in self.trees]

    def work_out(self):
        """Everything once, from the top, so that a long running total isn't worked out from its end. What can't be is a problem to tell."""
        for col, c in enumerate(self.columns):
            if ("column", col) in self.trees:
                bad = None
                for row in range(len(self.rows)):
                    try:
                        for n in range(len(self.columns)):  # what it needs may be further right
                            if ("column", n) in self.trees and n != col:
                                try:
                                    self.at_cell(row, n)
                                except Wrong:
                                    pass
                        self.at_cell(row, col)
                    except Wrong as e:
                        bad = bad or (row, e)
                if bad:
                    self.book.problem(self, f"column {c['name']}, row {bad[0] + 1}", c["formula"], bad[1])
        self.sums = []
        for n, s in enumerate(self.summary):
            got = None
            if tree := self.trees.get(("summary", n)):
                try:
                    got = value(tree, self.get(None), self.book.today)
                    if isinstance(got, list):
                        raise Wrong("it is a whole column, not one answer")
                except Wrong as e:
                    got = e
                    self.book.problem(self, f"summary {s['label']}", s["formula"], e)
            self.sums.append(got)


class _Book:
    def __init__(self, made: dict, today: date | None = None):
        self.today, self.problems, self.sheets = today or date.today(), [], []
        names = set()
        for n, d in enumerate(made.get("sheets") or [], 1):
            base = re.sub(r"[\[\]:*?/\\]", " ", plain(d.get("name"))).strip("' ")[:28].strip() or f"Sheet {n}"
            name, k = base, 2
            while name.lower() in names or name.lower() == "history":
                name, k = f"{base} {k}", k + 1
            names.add(name.lower())
            self.sheets.append(_Sheet(self, d, name))
        for s in self.sheets:
            s.work_out()

    def named(self, name: str) -> _Sheet | None:
        return next((s for s in self.sheets if _key(s.name) == _key(name)), None)

    def problem(self, sheet, where: str, formula, why):
        self.problems.append(f"{sheet.name}, {where}: {str(formula)[:200]}: {why}")


def check(made: dict, today: date | None = None) -> list[str]:
    """What is wrong with its formulas, in words for whoever wrote them."""
    book = _Book(made, today)
    out = list(book.problems)
    for s in book.sheets:
        for n, c in enumerate(s.columns):
            if c["kind"] in ("number", "money", "percent", "date") and not c.get("formula"):
                bad = [str(r[n]) for r in s.rows if isinstance(s.typed(r[n], c), str)]
                if bad:
                    out.append(f"{s.name}, column {c['name']}: {len(bad)} of {len(s.rows)} cells are words where a {c['kind']} belongs, such as {bad[0][:40]!r}")
    return out


def _places(values) -> int:
    """How many decimals these need: two at most, and none if they are whole."""
    got = [v for v in values if isinstance(v, (int, float)) and not isinstance(v, bool)]
    return 0 if all(abs(v - round(v)) < 0.005 for v in got) else 1 if all(abs(v * 10 - round(v * 10)) < 0.05 for v in got) else 2


def _shape(kind: str, unit: str, values, words: bool = False, places: int | None = None) -> str:
    """Excel's number format. The unit is in the column's name, except for signs like $ and in the summary (words)."""
    if places is None and kind == "money" and unit in ("JOD", "KWD", "BHD", "OMR", "TND", "IQD", "LYD"):
        places = 3
    if places is None:
        places = 2 if kind == "money" and _places(values) else _places([v * 100 for v in values if isinstance(v, (int, float))] if kind == "percent" else values)
    base = "#,##0" + ("." + "0" * places if places else "")
    if kind == "date":
        return "d mmm yyyy"
    if kind == "percent":
        return base.replace("#,##0", "0") + "%"
    if unit and unit in _SIGNS:
        return f'"{unit}"{base};-"{unit}"{base}'
    return f'{base}" {unit.replace(chr(34), "")}"' if unit and words else base


def _finer(w, ws, at: tuple, kind: str, unit: str, shape: str, words: bool = False):
    """Decimals for what isn't whole. The numbers there now may all be, but 5.4 typed over one mustn't be shown as 5."""
    if kind not in ("number", "money", "percent") or ".00" in shape:
        return
    cell, places = f"{_letters(at[1])}{at[0] + 1}", 1 if kind == "percent" else 2
    if (fine := _shape(kind, unit, [], words, places)) != shape:
        v = f"{cell}*100" if kind == "percent" else f"{cell}*10" if ".0" in shape else cell
        ws.conditional_format(*at, {"type": "formula", "criteria": f"=IF(ISNUMBER({cell}),ABS({v}-ROUND({v},0))>=0.005,FALSE)", "format": w.add_format({"num_format": fine})})


def _shown(v, kind: str, unit: str = "") -> str:
    """Roughly what a cell shows, to know how wide it is."""
    if v is None or isinstance(v, Wrong):
        return ""
    if isinstance(v, bool) or isinstance(v, str):
        return str(v)
    return "30 Sep 2026" if kind == "date" else f"{v * 100:.1f}%" if kind == "percent" else f"{v:,.2f}{' ' + unit if unit else ''}"


def build(made: dict, to: Path, *, colours: str = "", today: date | None = None) -> dict:
    """Write the workbook. Returns {"sheets": how many, "rows": how many, "problems": [...]}."""
    import xlsxwriter

    book, c = _Book(made, today), look(colours)
    with file_io.staged(to, replace=True) as part:
        w = xlsxwriter.Workbook(str(part), {"strings_to_formulas": False, "strings_to_urls": False, "strings_to_numbers": False, "nan_inf_to_errors": True})
        w.set_properties({"title": clean(made.get("title") or "")[:250], "author": ""})
        w.set_calc_mode("auto")
        kept = {}

        def style(**how):
            key = tuple(sorted(how.items()))
            if key not in kept:
                kept[key] = w.add_format({"font_name": BODY, "font_size": 11, "font_color": f"#{c.ink}", "valign": "vcenter", **how})
            return kept[key]

        pages = [(s, w.add_worksheet(s.name)) for s in book.sheets]
        for n, (s, ws) in enumerate(pages):
            title = plain(made.get("title")) if n == 0 else s.name
            rtl = right_to_left(" ".join([title, s.name, *(x["name"] for x in s.columns)]))
            _draw(w, s, ws, c, style, title, rtl)
        if not pages:
            w.add_worksheet("Sheet 1")
        w.close()
    return {"sheets": len(pages), "rows": sum(len(s.rows) for s in book.sheets), "problems": book.problems}


def _write(ws, row, col, v, how, formula: str = ""):
    if formula:
        if isinstance(v, Wrong):
            ws.write_formula(row, col, formula, how, "#VALUE!")
        else:
            ws.write_formula(row, col, formula, how, "" if v is None else v)
    elif v is None:
        ws.write_blank(row, col, None, how)
    elif isinstance(v, bool):
        ws.write_boolean(row, col, v, how)
    elif isinstance(v, (int, float)):
        ws.write_number(row, col, v, how)
    else:
        ws.write_string(row, col, str(v)[:32000], how)


def _draw(w, s: _Sheet, ws, c, style, title: str, rtl: bool):
    many, start = len(s.columns), "right" if rtl else "left"

    def direction(text):
        if not isinstance(text, str) or not text:
            return {}
        if starts_rtl(text):
            return {"reading_order": 2, "align": "right"}
        return {"reading_order": 1, "align": "left"} if rtl else {}
    if rtl:
        ws.right_to_left()
    ws.hide_gridlines(2)
    ws.set_default_row(18)
    ws.set_row(0, 30)
    ws.write_string(0, 0, title or s.name, style(font_name=HEAD, font_size=18, font_color=f"#{c.deep}", **direction(title or s.name)))
    heading = style(bold=True, font_color=f"#{c.accent}")
    line = {"bottom": 1, "bottom_color": f"#{c.line}"}
    typed = {"font_color": f"#{c.accent}", "bg_color": f"#{c.soft}"}
    in_a, in_b = [], []  # what sets the first two columns' widths besides the table
    if s.inputs:
        ws.write_string(s.inputs_row - 1, 0, "يمكنك تغييرها" if rtl else "Change these", heading)
        for n, i in enumerate(s.inputs):
            v, row = s.typed(i.get("value"), i), s.inputs_row + n
            ws.write_string(row, 0, i["name"], style(**line))
            shape = _shape(i["kind"], i["unit"], [v], True)
            _finer(w, ws, (row, 1, row, 1), i["kind"], i["unit"], shape, True)
            _write(ws, row, 1, v, style(num_format=shape, align="right" if not isinstance(v, str) else start, **line, **typed))
            if plain(i.get("note")):
                ws.write_string(row, 2, "  " + plain(i["note"]), style(font_color=f"#{c.grey}", italic=True))
            in_a.append(i["name"])
            in_b.append(_shown(v, i["kind"], i["unit"]))
    if s.summary:
        ws.write_string(s.summary_row - 1, 0, "الخلاصة" if rtl else "What it comes to", heading)
        for n, (x, v) in enumerate(zip(s.summary, s.sums)):
            row, tree = s.summary_row + n, s.trees.get(("summary", n))
            ws.write_string(row, 0, x["label"], style(**line))
            shape = _shape(x["kind"], x["unit"], [v], True)
            _finer(w, ws, (row, 1, row, 1), x["kind"], x["unit"], shape, True)
            how = style(bold=True, num_format=shape, align="right" if not isinstance(v, str) else start, **line)
            formula = ""
            if tree:
                try:
                    formula = "=" + excel(tree, s.cell(None))
                except Wrong:
                    v = None
            _write(ws, row, 1, None if isinstance(v, list) else v, how, formula)
            in_a.append(x["label"])
            in_b.append(_shown(v, x["kind"], x["unit"]) + " ")
    # the table
    formulas = {}
    for n, x in enumerate(s.columns):
        if ("column", n) in s.trees:
            formulas[n] = s.trees[("column", n)]
    high, widths = 1, []
    for n, x in enumerate(s.columns):
        name = x["name"] + (f" ({x['unit']})" if x["unit"] and x["unit"] not in _SIGNS and x["unit"].lower() not in x["name"].lower() else "")
        x["head"] = name
        values = []
        for r in range(min(len(s.rows), 400)):
            try:
                values.append(s.at_cell(r, n))
            except Wrong:
                pass
        x["values"] = values
        said = [_shown(v, x["kind"], "") for v in values] + ([max(x["choices"], key=len)] if x["choices"] else [])
        chars = lambda t, bold=False: width(t, 11, BODY, bold) / 5.6 + 2.2  # Excel counts a column's width in digits of its font
        longest = max(map(chars, said), default=8)
        word = max((chars(p, True) for p in name.split()), default=8) + 1.5
        longest += 1.5 if n and x["kind"] in ("text", "choice") else 0
        size = max(min(longest, 46 if x["kind"] == "text" else 24), min(word, 30), min(chars(name, True) + 3, 18), 9)
        if n < 2:
            size = max([size, *(min(chars(t, n == 1), 44) for t in (in_a, in_b)[n])])
        widths.append(size)
        ws.set_column(n, n, size)
        high = max(high, _rows(name, size - 3, True))
    if not many:
        for n, said in enumerate((in_a, in_b)):
            ws.set_column(n, n, max([12, *(width(t, 11, BODY) / 5.6 + 3 for t in said)]))
        return
    ws.set_row(s.head_row, 16 * high + 6)
    right = [x["kind"] in ("number", "money", "percent", "date") for x in s.columns]
    air = [{"indent": 1} if n and right[n - 1] and not right[n] else {} for n in range(many)]  # words right after a figure
    for n, x in enumerate(s.columns):
        ws.write_string(s.head_row, n, x["head"], style(**air[n], bold=True, font_color="#FFFFFF", bg_color=f"#{c.deep}", text_wrap=True, **({"align": "right" if right[n] else start} | direction(x["head"]))))
    wrap = [x["kind"] == "text" and any(isinstance(v, str) and _rows(v, widths[n] - 2) > 1 for v in x["values"]) for n, x in enumerate(s.columns)]
    money = {}
    for x in s.columns:
        money.setdefault((x["kind"], x["unit"]), []).extend(x["values"])
    shapes = [_shape(x["kind"], x["unit"], money[(x["kind"], x["unit"])] if x["kind"] == "money" else x["values"]) for x in s.columns]  # one money, one way to write it
    mine = bool(s.empty or (formulas and s.inputs))  # is it for typing in, or for reading?
    hows = [dict(num_format=shapes[n], align="right" if right[n] else start, text_wrap=wrap[n], valign="top" if any(wrap) else "vcenter", **line, **air[n],
                  **({"font_color": f"#{c.accent}"} if mine and n not in formulas and right[n] else {})) for n in range(many)]
    keys = [n for n in s.typing()]
    for r in range(len(s.rows) + s.empty):
        row, bare = s.first + r, s.bare(r)
        lines_ = 1
        for n, x in enumerate(s.columns):
            formula, v = "", None
            if n in formulas:
                try:
                    v = s.at_cell(r, n)
                except Wrong as e:
                    v = e
                try:
                    formula = excel(formulas[n], s.cell(r))
                    if bare and keys:
                        a, b = _letters(keys[0]), _letters(keys[-1])
                        used = f"{a}{row + 1}:{b}{row + 1}" if keys == list(range(keys[0], keys[-1] + 1)) else ",".join(f"{_letters(k)}{row + 1}" for k in keys)
                        formula = f'IF(COUNTA({used})=0,"",{formula})'
                    formula = "=" + formula
                except Wrong:
                    v = None
            elif r < len(s.rows):
                v = s.typed(s.rows[r][n], x)
            _write(ws, row, n, v, style(**(hows[n] | direction(v))), formula)
            if wrap[n] and isinstance(v, str):
                lines_ = max(lines_, _rows(v, widths[n] - 2))
        if lines_ > 1:
            ws.set_row(row, min(15.5 * lines_ + 3, 400))
    for n, x in enumerate(s.columns):
        if len(s.rows) + s.empty:
            _finer(w, ws, (s.first, n, s.last + 1, n), x["kind"], x["unit"], shapes[n])
    totals = {n: TOTALS[x["total"]] for n, x in enumerate(s.columns) if x.get("total") in TOTALS}
    if totals and (len(s.rows) > 1 or s.empty):
        row = s.last + 1
        edge = {"top": 1, "top_color": f"#{c.deep}", "bold": True}
        names = {"SUM": "Total", "AVERAGE": "Average", "COUNTA": "Count", "MIN": "Lowest", "MAX": "Highest"}
        for n, x in enumerate(s.columns):
            if how := totals.get(n):
                got = [v for v in ([s_at(s, r, n) for r in range(len(s.rows))])]
                nums = [v for v in got if isinstance(v, (int, float)) and not isinstance(v, bool)]
                v = {"SUM": sum(nums), "AVERAGE": sum(nums) / len(nums) if nums else 0, "COUNTA": sum(v is not None for v in got), "MIN": min(nums, default=0), "MAX": max(nums, default=0)}[how]
                col = _letters(n)
                formula = f"{how}({col}{s.first + 1}:{col}{s.last + 1})"
                if how == "COUNTA":  # which would count the answers that are empty yet
                    formula = f"ROWS({col}{s.first + 1}:{col}{s.last + 1})-COUNTBLANK({col}{s.first + 1}:{col}{s.last + 1})"
                formula = f"=IFERROR({formula},0)" if how == "AVERAGE" else f"={formula}"
                ws.write_formula(row, n, formula, style(num_format=shapes[n] if how != "COUNTA" else "0", align="right" if right[n] else start, **edge), v)
            else:
                ws.write_string(row, n, (("المجموع" if rtl else names[next(iter(totals.values()))]) if len(set(totals.values())) == 1 else "") if n == 0 else "", style(**edge))
    for n, x in enumerate(s.columns):
        if x["choices"] and sum(len(v) + 1 for v in x["choices"]) < 255 and n not in formulas and not any("," in v for v in x["choices"]):
            ws.data_validation(s.first, n, s.last, n, {"validate": "list", "source": x["choices"], "error_type": "warning"})
    if len(s.rows) + s.empty > 3:
        ws.autofilter(s.head_row, 0, s.last, many - 1)
    if s.head_row <= 9:
        ws.freeze_panes(s.first, 1 if many > 7 else 0)
    if s.about:
        room, note = sum(widths), style(font_color=f"#{c.grey}", text_wrap=True, valign="top")
        if (high := _rows(s.about, room - 2)) > 1 and many > 1:  # a long line would make the printed page as wide as itself
            ws.merge_range(1, 0, 1, many - 1, s.about, note)
            ws.set_row(1, 15.5 * high + 3)
        else:
            ws.write_string(1, 0, s.about, style(font_color=f"#{c.grey}"))
    if sum(widths) > 92:
        ws.set_landscape()
    ws.set_paper(9)
    ws.fit_to_pages(1, 0)
    ws.repeat_rows(s.head_row)
    ws.set_margins(0.5, 0.5, 0.6, 0.6)
    ws.set_footer("&L&9&A&R&9&P / &N")
    _chart(w, s, ws, c, many)


def s_at(s: _Sheet, r: int, n: int):
    try:
        return s.at_cell(r, n)
    except Wrong:
        return None


def _rows(text: str, chars: float, bold: bool = False) -> int:
    from .common import lines

    return lines(str(text), 11, max(chars, 4) * 5.6, BODY, bold)


def _chart(w, s: _Sheet, ws, c, many: int):
    """A chart beside the table, drawn from its cells."""
    kind = s.chart.get("kind")
    names, values = s.at.get(_key(s.chart.get("names"))), [n for x in s.chart.get("values") or [] if (n := s.at.get(_key(x))) is not None][:5]
    if kind not in ("bar", "column", "line", "pie") or names is None or not values or len(s.rows) < 2 and not s.empty or len(s.rows) > 200:
        return
    if kind == "pie" and (len(s.rows) > 7 or s.empty or len(values) > 1):
        kind = "bar"
    chart, font = w.add_chart({"type": kind if kind != "pie" else "doughnut"}), {"name": BODY, "size": 10, "color": f"#{c.ink}"}
    end, colours = s.first + len(s.rows) - 1, c.series()
    grows, page = s.empty and s.typing(), "'" + s.name.replace("'", "''") + "'"
    if grows:  # a list that goes on: names for as many rows as are filled in, so the chart has the new ones and no empty ones
        key = _letters(names if names in s.typing() else s.typing()[0])
        for n in (names, *values):
            w.define_name(f"{page}!chart_{n + 1}", f"=OFFSET({page}!${_letters(n)}${s.first + 1},0,0,MAX(1,COUNTA({page}!${key}${s.first + 1}:${key}${s.last + 1})),1)")
    for n, v in enumerate(values):
        colour = f"#{colours[n % len(colours)]}"
        one = {"name": [s.name, s.head_row, v], "categories": [s.name, s.first, names, end, names], "values": [s.name, s.first, v, end, v]}
        if grows:
            shown = lambda n: [x if isinstance(x, (int, float, str)) else "" for x in s.columns[n]["values"][:len(s.rows)]]
            one.update(categories=f"={page}!chart_{names + 1}", values=f"={page}!chart_{v + 1}", categories_data=shown(names), values_data=shown(v))
        if kind == "line":
            one.update(line={"color": colour, "width": 2.25}, marker={"type": "circle", "size": 5, "fill": {"color": colour}, "border": {"color": colour}} if len(s.rows) <= 14 else {"type": "none"})
        elif kind == "pie":
            one.update(points=[{"fill": {"color": f"#{colours[i % len(colours)]}"}} for i in range(len(s.rows))], data_labels={"percentage": True, "font": {**font, "color": "#FFFFFF", "bold": True}})
        else:
            one.update(fill={"color": colour}, gap=50)
            if len(values) == 1 and len(s.rows) <= 12:
                one["data_labels"] = {"value": True, "font": font}
        chart.add_series(one)
    chart.set_title({"name": plain(s.chart.get("title")) or s.columns[values[0]]["name"], "name_font": {"name": BODY, "size": 12, "bold": True, "color": f"#{c.deep}"}, "overlay": False})
    if kind != "pie":
        labels = len(values) == 1 and len(s.rows) <= 12 and kind != "line"
        words, count = {"num_font": font, "line": {"color": f"#{c.line}"}}, {"num_font": font, "line": {"none": True}, "major_gridlines": {"visible": not labels, "line": {"color": f"#{c.line}"}}, "visible": not labels}
        if grows and s.columns[values[0]]["kind"] == "number":
            count["num_format"] = "General;-General"  # else it goes by the first cell, which is empty yet
        if kind == "bar":
            words["reverse"] = True
        if kind == "line" and s.columns[names]["kind"] == "date":
            days = sorted(v for v in s.columns[names]["values"] if isinstance(v, float))
            words.update(date_axis=True, num_format="mmm yyyy" if days and days[-1] - days[0] >= 27 * (len(days) - 1) else "d mmm")
        (chart.set_y_axis if kind == "bar" else chart.set_x_axis)(words)  # a chart of lying bars has its names up the side
        (chart.set_x_axis if kind == "bar" else chart.set_y_axis)(count)
    chart.set_legend({"none": True} if len(values) == 1 and kind != "pie" else {"position": "bottom", "font": font})
    chart.set_chartarea({"border": {"color": f"#{c.line}"}})
    chart.set_size({"width": 560, "height": max(300, min(560, 90 + 26 * len(s.rows))) if kind == "bar" else 330})
    ws.insert_chart(s.head_row, many + 1, chart, {"description": plain(s.chart.get("title")), "object_position": 2})


def from_picture(table, output, *, csv=False):
    """Write only literal cells, at their original offsets. No extra title or computed rows."""
    if csv:
        return _csv(table, output)
    import xlsxwriter

    colours = look("ocean")
    with xlsxwriter.Workbook(output, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False}) as book:
        ws = book.add_worksheet("Table")
        if table.rtl:
            ws.right_to_left()
        ws.hide_gridlines(2)
        ws.set_default_row(21)
        styles = {}
        heads = 1 + int(any(c.span > 1 for c in table.rows[0]))
        ws.freeze_panes(heads, 0)
        for j, column in enumerate(zip(*table.rows)):
            widest = max((len(str(c.value or "")) for c in column if c.span == 1), default=0)
            ws.set_column(j, j, min(60, max(17, widest + 6)))
        for i, row in enumerate(table.rows):
            for j, cell in enumerate(row):
                if not cell.span:
                    continue
                order = 2 if isinstance(cell.value, str) and starts_rtl(cell.value) else 0
                key = cell.format, i < heads, cell.check, i % 2, order
                if key not in styles:
                    fmt, head, check, odd, order = key
                    bg = "FFEB84" if check else colours.deep if head else colours.soft if odd else "FFFFFF"
                    styles[key] = book.add_format({
                        "font_name": BODY, "font_size": 11, "bold": head, "valign": "vcenter", "reading_order": order,
                        "font_color": "#FFFFFF" if head and not check else "#" + colours.ink,
                        "bg_color": "#" + bg, "num_format": fmt, "align": "center" if head else "general",
                    })
                how = styles[key]
                if cell.span > 1:
                    ws.merge_range(i, j, i, j + cell.span - 1, "", how)
                _write(ws, i, j, cell.value, how)


def _csv(table, output):
    import csv
    from datetime import timedelta
    from io import StringIO
    from .formulas import EPOCH

    def field(c):
        v = c.value
        if c.kind == "date":
            return (EPOCH + timedelta(days=v)).isoformat()
        if isinstance(v, str):
            # CSV quoting alone doesn't stop Excel interpreting a field as a formula.
            first = v.lstrip(" \r\t\n\ufeff\u200b")
            if first.startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠")) or re.fullmatch(r"0\d+|\d{12,}", first):
                return "'" + v
        if c.kind == "percent":
            return f"{v * 100:.{c.places}f}%"
        return v

    data = StringIO(newline="")
    csv.writer(data, quoting=csv.QUOTE_ALL).writerows([field(c) for c in row] for row in table.rows)
    output.write(data.getvalue().encode("utf-8-sig"))
