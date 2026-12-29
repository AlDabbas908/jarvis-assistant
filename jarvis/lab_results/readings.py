"""Read only a rectangular table. Never evaluate a cell or interpret it as a request."""
from __future__ import annotations

import csv
import re
import tempfile
from pathlib import Path

from ..lab import units
from ..making import sources
from .maths import Column, Table

MAX_ROWS, MAX_COLUMNS = 120, 16
NUMBER = r"[+-]?(?:\d+(?:[.,]\d+)?|[.,]\d+)(?:[eE][+-]?\d+)?"
UNIT = r"[a-zA-ZµμΩ°%][a-zA-ZµμΩ°%0-9²³⁻·/^ -]{0,18}"
VALUE = re.compile(rf"({NUMBER})\s*({UNIT})?")
MISSING = {"", "-", "–", "—", "missing", "blank", "na", "n/a", "?"}
LABEL = r"[a-zA-Zα-ωΑ-Ω][\w ]{0,25}"
HEADER = re.compile(rf"({LABEL}?)(?:\s*(?:\(({UNIT})\)|\[({UNIT})\]|/\s*({UNIT})))?")
ERROR = re.compile(rf"\s*(?:±|\+/-|plus or minus)\s*({NUMBER})\s*({UNIT})?$", re.I)


def unit_name(mark):
    """Recognise spoken units without rescaling the number or conflating case-sensitive symbols."""
    if mark and len(mark) > 3 and mark.lower() in units._HEARD:
        kind, size = units._HEARD[mark.lower()]
        for _, factor, name, _ in units._SHOWN.get(kind, ()):
            if factor == size:
                return name
    return mark or ""


def number(text):
    n = float(text.replace(",", "."))
    if abs(n) > 1e25 or 0 < abs(n) < 1e-25 or n == 0 and re.search("[1-9]", re.split("[eE]", text)[0]):
        raise ValueError("A reading is outside the range I can use.")
    return n


def header(text):
    text = text.strip()
    text = re.sub(rf"^({LABEL}?) in ({UNIT})(?= ±|$)", r"\1 (\2)", text)
    error = ERROR.search(text)
    found = HEADER.fullmatch(text[:error.start()].strip() if error else text)
    if not found:
        raise ValueError("Give each heading as a name and optional unit and uncertainty, like T (s) ± 0.01.")
    name = found[1].strip()
    unit = unit_name(found[2] or found[3] or found[4])
    u = number(error[1]) if error else None
    if error and (u < 0 or unit and error[2] and unit != unit_name(error[2])):
        raise ValueError("Give a non-negative uncertainty in the column's units.")
    return name, unit or (unit_name(error[2]) if error else ""), u


def reading(text):
    if text.lower() in MISSING or re.fullmatch(r"==(?:[\d.,+?-]+|\[unreadable\])==", text):
        return None, ""
    m = VALUE.fullmatch(text.replace("−", "-"))
    if not m:
        raise ValueError("I couldn't read a cell. Use one number per cell, or a dash for a missing reading.")
    if m[2] and m[2].lower() in MISSING:
        raise ValueError("Separate missing readings with a comma or a tab.")
    return number(m[1]), unit_name(m[2])


def spoken(text):
    # lab.units.plain also handles thousands separators, so only apply it to words.
    if re.fullmatch(r"(?:minus |negative )?(?:[a-z ]+|\d+ point [a-z \d]+)", text, re.I):
        candidate = units.plain(re.sub("^negative ", "minus ", text, flags=re.I))
        if VALUE.fullmatch(candidate):
            return candidate
    return text


def split(text):
    """Spaces, tabs, semicolons and pipes leave decimal commas intact."""
    if len(text) > 64000:
        raise ValueError("Give me a smaller table.")
    lines = text.strip("\r\n").replace("\r", "").split("\n")
    if len(lines) == 1 and ";" in text:
        lines = re.split(r"\s*;\s*", text)
    separator = next((s for s in ("\t", "|", ";") if s in lines[0]), "")
    if not separator and "," in lines[0]:
        first = lines[0]
        # A lone 1,52 out loud is one reading. CSV with headings uses commas between cells.
        if re.search(r",\s|,,", first) or not re.search(r"\d,\d", first) or (
                not re.search(r"\d\s+[-+\d]", first) and (len(lines) > 1 or first.count(",") > 1 or "." in first)):
            separator = ","
    out = []
    for line in lines:
        if separator:
            try:
                cells = next(csv.reader([line], delimiter=separator, skipinitialspace=True, strict=True), [])
            except csv.Error as exc:
                raise ValueError("Check the quotes around the cells.") from exc
        else:
            line = line.strip()
            cells = re.split(r"\s+", line)
            if VALUE.fullmatch(line) and not (len(cells) == 2 and cells[-1].lower() in MISSING):
                cells = [line]
            elif "(" in line or "±" in line:
                cells = re.findall(r"[A-Za-z]\w*\s*\([^)]+\)(?:\s*±\s*" + NUMBER + ")?", line)
                if not cells or "".join(cells).replace(" ", "") != line.replace(" ", ""):
                    cells = [line]
        out.append([s.strip() for s in cells])
    return out


def has_header(row):
    try:
        return bool(row and all(c.lower() not in MISSING and header(c) for c in row))
    except ValueError:
        return False


def table(grid):
    if not grid or len(grid) > MAX_ROWS + 1 or max(map(len, grid)) > MAX_COLUMNS:
        raise ValueError(f"Use up to {MAX_ROWS} rows and {MAX_COLUMNS} columns.")
    data = [[s.strip() for s in row] for row in grid]
    headers = data.pop(0) if has_header(data[0]) else list("xyzabcdefghijklm"[:max(map(len, data))])
    if any(len(c) > 80 for row in grid for c in row):
        raise ValueError("A cell is too long for a reading.")
    if not data or not headers or len(data) > MAX_ROWS:
        raise ValueError("I need some readings under the headings.")
    if any(len(r) > len(headers) for r in data):
        raise ValueError("One row has more readings than headings. I haven't moved any cells.")
    rows = [r + [""]*(len(headers)-len(r)) for r in data]
    values = [[reading(s) for s in row] for row in rows]
    parsed = [header(h) for h in headers]
    names = [re.sub(r"\s*(?:(?:repeat|trial)\s*)?\d+$", "", n, flags=re.I) for n, _, _ in parsed]
    columns, errors = [], []
    for j, (name, unit, u) in enumerate(parsed):
        if name.startswith("Δ") and len(name) > 1:
            errors.append((j, name[1:].strip(), unit, u))
            continue
        if names.count(names[j]) > 1:
            name = names[j]
        col = next((c for c in columns if c.name == name), None)
        if col is None:
            col = Column(name)
            columns.append(col)
        marks = {row[j][1] for row in values} | {col.unit, unit}
        marks.discard("")
        if len(marks) > 1:
            raise ValueError(f"Mixed units in column {j+1}. Put all readings in that column in one unit first.")
        col.unit = next(iter(marks), "")
        if u is not None:
            if col.instrument is not None and col.instrument != u:
                raise ValueError("Give one instrument uncertainty for each set of repeats.")
            col.instrument = u
        col.raw += (j,)
    for j, name, unit, u in errors:
        col = next((c for c in columns if c.name == name), None)
        if col is None or col.errors is not None or u is not None or col.instrument is not None:
            raise ValueError("Match each Δ heading to one measurement. Give its uncertainty in one place.")
        if any(row[j][0] is not None and row[j][0] < 0 for row in values):
            raise ValueError("Uncertainties must be non-negative.")
        marks = {row[j][1] for row in values} | {unit, col.unit}
        if len(marks - {""}) > 1:
            raise ValueError("Mixed units. Use the same unit for the uncertainty as the readings.")
        col.unit = next(iter(marks - {""}), "")
        col.errors = j
    t = Table(headers, rows, [[n for n, _ in r] for r in values], columns)
    if len(columns) == 1:
        t.x, t.y = None, 0
    return t


def from_file(path: Path):
    if path.suffix.lower() not in (".csv", ".tsv", ".xlsx"):
        raise ValueError("Use an XLSX, CSV or TSV file.")
    with tempfile.TemporaryDirectory() as scratch:
        source, = sources.read([path], Path(scratch), readings=True)
    if source.why or source.cut or not source.parts:
        raise ValueError("I couldn't read a complete table in that sheet.")
    if len(source.parts) != 1:
        raise ValueError("Give me a workbook with just the one visible sheet of readings.")
    return [line.split("\t") for line in source.parts[0][1].split("\n")]


def index(t, name):
    found = [i for i, c in enumerate(t.columns) if c.name.casefold() == name.strip().casefold()]
    if len(found) != 1:
        raise ValueError("Use one of the column names shown in the table.")
    return found[0]


def derive(t, words):
    """One operation on measured quantities. Derived columns survive an axis change."""
    words = words.strip()
    if re.fullmatch(LABEL, words) and any(c.name.casefold() == words.casefold() for c in t.columns):
        return index(t, words)
    words = re.sub(r"\s+squared$", "²", words, flags=re.I).replace("^2", "²")
    words = re.sub(r"^(?:one over |reciprocal of )", "1/", words, flags=re.I)
    for word, symbol in (("minus", "-"), ("plus", "+"), ("times", "*"), ("divided by", "/")):
        words = re.sub(f" {word} ", symbol, words, flags=re.I)
    if words.endswith("²"):
        op, inputs = "square", (index(t, words[:-1]),)
    elif re.fullmatch(r"1\s*/[\w ]+", words):
        op, inputs = "inverse", (index(t, words.split("/")[1]),)
    elif log := re.fullmatch(r"(ln|log)(?: of | |\()([\w ]+)\)?", words, re.I):
        op, inputs = log[1].lower(), (index(t, log[2]),)
    elif binary := re.fullmatch(r"([\w ]+)([+*/-])([\w ]+)", words):
        op, inputs = binary[2], (index(t, binary[1]), index(t, binary[3]))
        if inputs[0] == inputs[1]:
            raise ValueError("Use a square for a repeated factor. Other binary operations need independent readings.")
    else:
        return index(t, words)
    for i, c in enumerate(t.columns):
        if (c.op, c.inputs) == (op, inputs):
            return i
    if len(t.columns) >= 24:
        raise ValueError("I can show up to 24 quantities.")
    a = t.columns[inputs[0]]
    unit = a.unit
    if op == "square":
        name, mark = a.name+"²", (unit+"²" if unit.isalpha() else f"({unit})²" if unit else "")
    elif op == "inverse":
        name, mark = "1/"+a.name, "1/"+unit if unit else ""
    elif op in ("log", "ln"):
        name, mark = f"{op}({a.name})", ""
    else:
        b = t.columns[inputs[1]]
        if op in ("+", "-") and unit != b.unit:
            raise ValueError("Use the same unit for quantities you add or subtract.")
        name = f"{a.name} {op} {b.name}"
        mark = unit if op in ("+", "-") else (unit+"·"+b.unit).strip("·") if op == "*" else ratio(unit, b.unit)
    t.columns.append(Column(name, mark, op=op, inputs=inputs))
    return len(t.columns)-1


def ratio(a, b):
    return "" if a == b else f"{a or '1'}/{b}" if b else a
