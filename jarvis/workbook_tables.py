"""Local spreadsheet values. Never start Excel, evaluate a formula or follow a workbook link."""
from __future__ import annotations

import csv
import io
import math
import posixpath
import re
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from . import failures
from . import downloads_fs as fs, excel_table, file_io, table_values
from .actions.pc import ActionError
from .conversation import hidden
from .making.common import right_to_left
from .making.sources import SHEETS, _S, _date_styles, decode
from .making.write import free
from .screenshot_reader import pixels
from .spreadsheet import FORMATS

KINDS = SHEETS | {".csv", ".tsv"}
MAX_ROWS = 100_000
LIMIT = "I can read up to 100,000 rows of data and 100 columns per table. I haven't made a partial copy."
CHANGED = "The files changed. Select the saved files and ask again."
UNREADABLE = "I couldn't read all the values. Check that the files are saved, unlocked local spreadsheets."
_RID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


@dataclass(frozen=True)
class Number:
    value: float
    format: str


@dataclass
class Sheet:
    path: Path
    name: str
    heads: tuple
    rows: list = field(default_factory=list)  # (original one-based row number, tuple of literal values)
    totals: set = field(default_factory=set)
    empty: int = 0
    formulas: int = 0
    formula_rows: set = field(default_factory=set)
    header: int = 1
    text_numbers: int = 0

    @property
    def source(self):
        return f"{self.path.name} / {self.name}"


def numeric_text(value):
    return isinstance(value, str) and bool(table_values._amount(table_values._digits(value.strip())))


def _strings(item):
    # Rich text runs, excluding phonetic annotations. Decode Excel's escapes once.
    text = "".join(t.text or "" for t in item.iter(_S + "t") if t.getparent().tag != _S + "rPh")
    return re.sub(r"_x([0-9a-fA-F]{4})_", lambda m: chr(int(m[1], 16)), text)


def _xml(archive, part):
    from lxml import etree

    return etree.fromstring(archive.read(part), etree.XMLParser(resolve_entities=False, no_network=True))


def _items(archive, part, tag):
    from lxml import etree

    with archive.open(part) as stream:
        for _, item in etree.iterparse(stream, events=("end",), tag=_S + tag, resolve_entities=False, no_network=True):
            yield item
            item.clear()
            while item.getprevious() is not None:
                del item.getparent()[0]


def _related(archive, part, kind):
    folder, name = posixpath.split(part)
    links = f"{folder}/_rels/{name}.rels"
    if links not in archive.namelist():
        return {}
    return {r.get("Id"): posixpath.normpath(posixpath.join(folder, r.get("Target"))).lstrip("/")
            for r in _xml(archive, links) if r.get("Type", "").endswith("/" + kind) and r.get("TargetMode") != "External"}


def _formats(archive):
    if "xl/styles.xml" not in archive.namelist():
        return {}
    styles = _xml(archive, "xl/styles.xml")
    dates = _date_styles(styles)
    custom = {int(x.get("numFmtId")): x.get("formatCode", "") for x in styles.iter(_S + "numFmt")}
    formats = {}
    for i, style in enumerate(styles.find(_S + "cellXfs")):
        n = int(style.get("numFmtId", 0))
        pattern = custom.get(n, "")
        if n in (18, 19, 20, 21, 45, 46, 47) or re.fullmatch(r"[\[\]hms:. 0]+", pattern, re.I) and "h" in pattern.lower():
            formats[i] = "[h]:mm:ss" if n == 46 or "[h]" in pattern.lower() else "hh:mm:ss"
        elif i in dates or 27 <= n <= 36 or 50 <= n <= 58:
            formats[i] = FORMATS["date"]
        elif n in (9, 10):
            formats[i] = FORMATS["percent"]
        elif re.fullmatch(r"[0#.,% ()+/-]{1,80}", pattern):
            formats[i] = pattern
    return formats


def _value(cell, shared, formats, early):
    kind = cell.get("t", "n")
    if kind == "inlineStr":
        return _strings(cell)
    raw = cell.findtext(_S + "v")
    if raw is None or raw == "" and kind != "str":
        if cell.find(_S + "f") is not None:
            raise ActionError("A formula has no saved result. Recalculate and save the workbook in Excel first.")
        return None
    if kind == "s" and raw.isdecimal():
        return shared[int(raw)]
    if kind == "b" and raw in ("0", "1"):
        return raw == "1"
    if kind == "str":
        return raw
    if kind == "d":
        return datetime.fromisoformat(raw)
    if kind != "n":
        raise ActionError("Fix the Excel errors or unsupported cells first. I left the files alone.")
    fmt = formats.get(int(cell.get("s", 0)))
    number = Decimal(raw)
    if not math.isfinite(float(number)):
        raise ValueError
    if fmt == FORMATS["date"]:
        if number % 1:
            fmt += " hh:mm:ss"
        return Number(float(number) + early, fmt)
    # Excel keeps only 15 significant digits. Don't let writing round a long identifier.
    if number.adjusted() >= 15 or len(number.as_tuple().digits) > 15:
        return format(number, "f") if number.adjusted() >= 15 else raw
    return Number(float(number), fmt) if fmt else float(number)


def _rows(archive, part, shared, formats, early):
    last = 0
    for row in _items(archive, part, "row"):
        number = int(row.get("r", last + 1))
        if number <= last or number > 1_048_576:
            raise ValueError
        last = number
        values, formulas = [], []
        for cell in row.findall(_S + "c"):
            col = len(values) + 1
            if ref := cell.get("r"):
                match = re.fullmatch(r"([A-Z]{1,3})([0-9]+)", ref)
                if not match or int(match[2]) != number:
                    raise ValueError
                col = 0
                for letter in match[1]:
                    col = col * 26 + ord(letter) - 64
            if col <= len(values) or col > 16384:
                raise ValueError
            value = _value(cell, shared, formats, early)
            if value is None:
                continue
            if col > 100:
                raise ActionError(LIMIT)
            values.extend([None] * (col - len(values) - 1))
            values.append(value)
            if (f := cell.find(_S + "f")) is not None:
                formulas.append("=" + (f.text or ""))
        yield number, values, formulas


def _workbook(data):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if sum(i.file_size for i in archive.infolist()) > 512 * 1024**2:
            raise ActionError("That workbook expands to more than 512 MB. Split it into smaller tables first.")
        book = _xml(archive, "xl/workbook.xml")
        props = book.find(_S + "workbookPr")
        early = 1462 if props is not None and props.get("date1904") in ("1", "true") else 0
        parts = _related(archive, "xl/workbook.xml", "worksheet")
        shared = ([_strings(item) for item in _items(archive, "xl/sharedStrings.xml", "si")]
                  if "xl/sharedStrings.xml" in archive.namelist() else [])
        formats = _formats(archive)
        for sheet in book.iter(_S + "sheet"):
            if sheet.get("state", "visible") != "visible":
                continue
            part = parts[sheet.get(_RID)]
            totals = set()
            for table in _related(archive, part, "table").values():
                meta = _xml(archive, table)
                if int(meta.get("totalsRowCount", 0)):
                    totals.add(int(re.search(r"\d+$", meta.get("ref"))[0]))
            yield sheet.get("name"), _rows(archive, part, shared, formats, early), totals


def _plain(data, suffix):
    text = decode(data)
    first = next((s for s in text.splitlines() if s.strip()), "")
    delimiter = "\t" if suffix == ".tsv" else max(",;\t|", key=first.count)
    rows = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
    yield suffix[1:].upper(), ((i, r, ()) for i, r in enumerate(rows, 1)), set()


def _blank(v):
    return v is None or isinstance(v, str) and not v.strip()


def _sheet(path, name, rows, structured, remaining):
    result = None
    above = []
    previous = 0
    for number, row, formulas in rows:
        if len(row) > 100:
            raise ActionError(LIMIT)
        if result:
            result.empty += number - previous - 1
        previous = number
        if all(_blank(v) for v in row):
            if result:
                result.empty += 1
            continue
        total = number in structured or any(excel_table._summary_formula(f, number) for f in formulas)
        if not total:
            words = [excel_table._words(v) for v in row if isinstance(v, str) and v.strip()]
            total = any(v in excel_table._LABELS for v in words) and all(
                v in excel_table._LABELS or numeric_text(v) for v in words)
        if not result:
            if total and (formulas or not excel_table._headings(row)):
                above.append((number, tuple(row)))
                continue
            if not excel_table._headings(row) or formulas or any(len(r) > len(row) for _, r in above):
                raise ActionError(excel_table.SIMPLE)
            result = Sheet(path, name, tuple(h.strip() for h in row), empty=number - 1 - len(above), header=number)
            for n, values in above:
                result.rows.append((n, values + (None,) * (len(row) - len(values))))
                result.totals.add(n)
            continue
        width = len(result.heads)
        if any(not _blank(v) for v in row[width:]):
            raise ActionError(excel_table.SIMPLE)
        if formulas:
            result.formula_rows.add(number)
        if total:
            result.totals.add(number)
        else:
            remaining -= 1
            if remaining < 0:
                raise ActionError(LIMIT)
            result.formulas += len(formulas)
            result.text_numbers += sum(numeric_text(v) for v in row)
        result.rows.append((number, tuple(row[:width]) + (None,) * max(0, width - len(row))))
    return result


class Selection:
    """A checked snapshot for the question and the eventual write beside the originals."""

    active = None  # the saved table already open and checked through Excel

    def __init__(self, brain, minimum, maximum):
        self.brain = brain
        self.paths = self._selected()
        if (not minimum <= len(self.paths) <= maximum or len(set(self.paths)) != len(self.paths)
                or any(p.suffix.lower() not in KINDS or p.parent != self.paths[0].parent for p in self.paths)):
            count = "one file" if maximum == 1 else "2 to 50 files in one folder"
            raise ActionError(f"Select {count} first. I can read XLSX, XLSM, CSV and TSV.")
        self.folder = self.paths[0].parent
        self.key = fs.directory(self.folder)
        self.marks = tuple(fs.stamp(p) for p in self.paths)

    def _selected(self):
        return tuple(Path(p) for p in self.brain.file_jobs.in_front_now())

    def read(self, sheet_name=None):
        tables = []
        left = MAX_ROWS
        for path, mark in zip(self.paths, self.marks):
            if mark.size > 100 * 1024**2:
                raise ActionError("Choose local spreadsheets up to 100 MB each.")
            if path.suffix.lower() in SHEETS and self.brain.file_jobs.unsaved(str(path)):
                raise ActionError("Save your changes first. I can only use saved values.")
            if self.active is None:  # Excel creates its own owner file while this table is open
                file_io.check_lock(path)
            data = pixels(path, mark)
            suffix = path.suffix.lower()
            sheets = _workbook(data) if suffix in SHEETS else _plain(data, suffix)
            before = len(tables)
            for name, rows, totals in sheets:
                if sheet_name is not None and name != sheet_name:
                    continue
                if sheet := _sheet(path, name, rows, totals, left):
                    left -= len(sheet.rows) - len(sheet.totals)
                    tables.append(sheet)
            if before == len(tables):
                raise ActionError("I need headings in each file. Choose a visible table with headings.")
        if left == MAX_ROWS:
            raise ActionError("There are no data rows to copy. Choose a table with rows below its headings.")
        return tables

    def check(self):
        if not self.brain.at_unlocked_computer():
            raise ActionError("Ask me at the computer with the files selected.")
        if self.paths != self._selected() or self.marks != tuple(fs.stamp(p) for p in self.paths):
            raise ActionError(CHANGED)
        if any(p.suffix.lower() in SHEETS and self.brain.file_jobs.unsaved(str(p)) for p in self.paths):
            raise ActionError(CHANGED)

    def save(self, title, heads, rows, *, review=()):
        self.check()
        output = io.BytesIO()
        write(output, title, heads, rows, review=review)
        self.check()
        with fs.guard(self.folder, self.key) as fd:
            path = free(self.folder, title, ".xlsx")
            if fd is None:
                file_io.write(path, output.getbuffer())
            else:
                file_io.write_in(fd, path.name, output.getbuffer())
        return path


def write(output, title, heads, rows, *, review=()):
    """Write every string literally, even a URL, an Excel error or a command starting with '='."""
    import xlsxwriter

    if len(heads) > 16384:
        raise ActionError("The combined headings don't fit in one Excel sheet. Choose fewer columns.")
    with xlsxwriter.Workbook(output, {"constant_memory": True, "strings_to_formulas": False, "strings_to_urls": False}) as book:
        sheet = book.add_worksheet(title)
        if right_to_left(" ".join(heads)):
            sheet.right_to_left()
        heading = book.add_format({"bold": True, "bg_color": "#19475C", "font_color": "white", "valign": "vcenter"})
        formats = {}

        def style(code):
            if code not in formats:
                formats[code] = book.add_format({"num_format": code})
            return formats[code]

        sheet.freeze_panes(1, 0)
        sheet.set_row(0, 24)
        widths = [max(14, len(h) + 5) for h in heads]
        for j, h in enumerate(heads):
            if sheet.write_string(0, j, h, heading):
                raise ActionError("A heading is too long for Excel. I haven't shortened it.")
        last = 0
        for last, row in enumerate(rows, 1):
            for j, v in (row.items() if isinstance(row, dict) else enumerate(row)):
                if v is None:
                    continue
                if isinstance(v, str):
                    if sheet.write_string(last, j, v):
                        raise ActionError("A cell is too long for Excel. I haven't shortened it. Split it into two cells.")
                    widths[j] = max(widths[j], len(v) + 2)
                elif isinstance(v, Number):
                    sheet.write_number(last, j, v.value, style(v.format))
                    widths[j] = max(widths[j], len(v.format) + 3)
                elif isinstance(v, datetime):
                    sheet.write_datetime(last, j, v, style("yyyy-mm-dd hh:mm:ss"))
                    widths[j] = max(widths[j], 22)
                else:
                    sheet.write(last, j, v)
        for j, width in enumerate(widths):
            sheet.set_column(j, j, min(52, width))
        sheet.autofilter(0, 0, last, len(heads) - 1)
        if review:
            pairs = book.add_worksheet("Review")
            pairs.freeze_panes(1, 0)
            pairs.set_column(0, 1, 21)
            pairs.set_column(2, 2, 60)
            pairs.write_row(0, 0, ["Original row", "Similar original row", "Kept both. Check these differences"], heading)
            for i, (first, other, why) in enumerate(review, 1):
                pairs.write_number(i, 0, first)
                pairs.write_number(i, 1, other)
                pairs.write_string(i, 2, why)


class TableJob:
    """Only direct requests at this computer. A follow-up gets the same checks as the first turn."""

    def __init__(self, brain):
        self.brain = brain

    def handle(self, text):
        b = self.brain
        if not self.request(text) or b.quizzing() or b.noting() or b.dictation and b.dictation.on:
            return None
        if b.actions.awaiting() or b.pipelines and (b.pipelines.match(text) or b.pipelines.teaching(text)):
            return None
        if not b.file_jobs or not b.at_unlocked_computer():
            return "Ask me at the computer with the files selected."
        b.actions.moved_on()
        b.actions.trace, b.actions.heard, b.actions.changing = [], text, None
        return self.checked(self.start)

    @staticmethod
    def checked(run):
        try:
            return run()
        except ActionError as e:
            return str(e)
        except Exception as e:
            # XML errors, invalid dates and OS exceptions can all quote file contents.
            cause = failures.kind(e)
            if cause == "locked":
                return "I need an unlocked spreadsheet. " + failures.caught(e)
            if cause != "other":
                return "I couldn't read all the values. " + failures.caught(e)
            return UNREADABLE

    def choose(self, question, answer):
        runner = self.brain.actions
        runner._ask(hidden(question, ""), lambda: "", about="the spreadsheet selection", themselves=True)
        runner.pending.whole = question
        runner.pending.answer, runner.pending.needs = answer, True
        runner.bind_message()
        return question
