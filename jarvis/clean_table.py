"""Preview a saved table locally. Only an explicit yes can make the values-only copy."""
from __future__ import annotations

import calendar
import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from difflib import SequenceMatcher
from pathlib import Path

from .request_words import after_preface
from . import arabic_names, downloads_fs as fs, excel_table, table_values
from .actions.pc import ActionError
from .actions.runner import tidy
from .conversation import shown, unkept
from .deeds_kept import made_how
from .join_tables import key
from .making.common import day
from .making.formulas import EPOCH, serial
from .personality import normalize
from .spreadsheet import FORMATS
from .workbook_tables import CHANGED, SHEETS, Number, Selection, TableJob, numeric_text

_TABLE = r"(?:this|the|my|that|the selected|the current) (?:excel )?(?:table|spread ?sheet|sheet)"
_CLEAN = re.compile(rf"(?:(?:clean(?: up)?|tidy(?: up)?) {_TABLE}|(?:clean|tidy) {_TABLE} up)(?: in excel)?")
_NAME = re.compile(r"\b(?:names?|customer|client|employee|vendor|supplier|company|person|الاسم|اسم|العميل|الموظف)\b")
_ID = re.compile(r"\b(?:id|identifier|code|ref|reference|sku|zip|postal|postcode|phone|telephone|mobile|account|serial|passport|رقم|رمز|هاتف|الهاتف|الجوال)\b")
_DATE = re.compile(r"\b(?:dates?|birthday|dob|day|when|due|start|end|تاريخ|التاريخ|الميلاد)\b")
_LOCAL = re.compile(r"(\d{1,2})([./-])(\d{1,2})(?:\2(\d{4}))?")
_YEAR = re.compile(r"\d{4}[-/]\d{1,2}[-/]\d{1,2}|(?:\d{1,2}(?:st|nd|rd|th)? [a-z]+|[a-z]+ \d{1,2},?) \d{4}", re.I)


class Source(Selection):
    """One explicitly selected file, or the active table of a saved Excel workbook."""

    def _selected(self):
        front = self.brain.file_jobs.in_front
        window = front._window() if front else None
        if window and window.exe.lower() == "excel.exe":
            table, = self.brain.spreadsheet.excel.read(False)
            if self.active is not None and self.active != table:
                raise ActionError(CHANGED)
            self.active = table
            path = table.book[1]
            if isinstance(table.book[0], tuple):
                from .mac.office import disk_path
                path = disk_path(path)
            if not Path(path).is_absolute() or Path(path).suffix.lower() not in SHEETS:
                raise ActionError("Save the Excel workbook locally first.")
            return (Path(path),)
        if self.active:
            raise ActionError(CHANGED)
        kind, paths = front.look(sending=True) if front else ("", None)
        return tuple(map(Path, paths)) if kind == "files" else ()

    def table(self):
        t = self.active
        tables = self.read(t.sheet if t else None)
        if len(tables) != 1:
            raise ActionError("Open the saved workbook in Excel and select a cell in the table you mean.")
        sheet, = tables
        if t and (t.left != 1 or t.top + t.header != sheet.header or tuple(h.strip() for h in t.heads) != sheet.heads
                  or sheet.rows[-1][0] >= t.top + len(t.rows)):
            raise ActionError("Choose a sheet with just one saved table, starting in column A.")
        if any(n < sheet.header for n in sheet.totals):
            raise ActionError("For a cleaned copy, choose a table with the headings above the totals.")
        return sheet


def _spaces(text):
    return re.sub(r"[^\S\r\n]+", " ", text.strip())


def _name(text):
    # Only case, spacing and Arabic spelling marks. Similar spellings are for review.
    folded = unicodedata.normalize("NFC", _spaces(text)).casefold()
    return re.sub(r"[ـ\u064b-\u065f\u0670]", "", folded)


def _local(text, date_column):
    m = _LOCAL.fullmatch(table_values._digits(text))
    if m and (m[4] or date_column and m[2] == "/"):
        return int(m[1]), int(m[3]), int(m[4]) if m[4] else None


def _date(text, date_column, order):
    t = table_values._digits(text)
    if local := _local(t, date_column):
        a, b, year = local
        if a <= 12 and b <= 12 and a != b:
            if order not in ("day", "month"):
                return text
            if order == "month":
                a, b = b, a
        elif b > 12:
            a, b = b, a
        try:
            parsed = date(year if year is not None else 2000, b, a)
        except ValueError:
            return text
        if year is None:
            return f"{a} {calendar.month_abbr[b]}"  # don't invent a year
    elif _YEAR.fullmatch(t):
        parsed = day(t)
    else:
        return text
    return Number(serial(parsed), FORMATS["date"]) if parsed and parsed >= date(1900, 3, 1) else text


def _number(text, decimals):
    if not numeric_text(text) or text.startswith("+"):
        return text
    cell = table_values._cell(table_values.Reading(text), decimals, set())
    if cell.check or cell.kind not in ("number", "money", "percent"):
        return text
    return Number(cell.value, cell.format) if cell.kind != "number" else cell.value


class Column:
    def __init__(self, heading, values):
        words = excel_table._words(heading.replace("_", " "))
        self.date = bool(_DATE.search(words))
        self.name = bool(_NAME.search(words))
        self.identifier = bool(_ID.search(words) or re.search(r"[a-z]I[Dd]$", heading) or key(heading).endswith(("number", "code")))
        self.order = ""
        self.unclear = ""
        variants = defaultdict(Counter)
        amounts = []
        partial = ""
        for v in values:
            if not isinstance(v, str) or not (text := _spaces(v)):
                continue
            if self.name:
                variants[_name(text)][text] += 1
            elif not self.identifier:
                if local := _local(text, True):
                    a, b, year = local
                    self.date |= year is not None
                    if 1 <= a <= 12 and 1 <= b <= 12 and a != b:
                        if year:
                            self.unclear = self.unclear or text
                        else:
                            partial = partial or text
                elif _YEAR.fullmatch(table_values._digits(text)):
                    self.date = True
                elif numeric_text(text):
                    amounts.append(table_values.Reading(text))
        if self.date and not self.unclear:
            self.unclear = partial
        self.names = {k: max(counts, key=lambda v: (counts[v], v.istitle())) for k, counts in variants.items()}
        self.decimals, _ = table_values._conventions([amounts])

    def clean(self, value, changes):
        if not isinstance(value, str):
            return value
        text = _spaces(value)
        if text != value:
            changes.add("spaces", f"“{_short(value)}” → “{_short(text)}”")
        if not text or self.identifier:
            return text
        if self.name:
            name = self.names[_name(text)]
            if name != text:
                changes.add("names", f"“{_short(text)}” → “{_short(name)}”")
            return name
        converted = _date(text, self.date, self.order)
        if converted != text:
            changes.add("dates", f"“{_short(text)}” → {_display(converted)}")
            return converted
        if not self.date:
            number = _number(text, self.decimals)
            if number != text:
                changes.add("numbers", f"“{_short(text)}” → {_display(number)}")
                return number
        return text


def _short(value):
    t = str(value).replace("\n", " ").replace("\r", " ")
    return t if len(t) <= 40 else t[:37] + "…"


def _display(value):
    if isinstance(value, Number):
        if value.format == FORMATS["date"]:
            return (EPOCH + timedelta(days=int(value.value))).isoformat()
        value = value.value
    return f"{value:.15g}" if isinstance(value, float) else _short(value)


@dataclass
class Changes:
    counts: Counter = field(default_factory=Counter)
    examples: dict = field(default_factory=dict)
    review: list = field(default_factory=list)
    rows: list = field(default_factory=list)

    def add(self, kind, example):
        self.counts[kind] += 1
        self.examples.setdefault(kind, example)

    def preview(self, sheet):
        labels = {"duplicates": "Exact repeat rows to remove", "spaces": "Cells with stray spaces",
                  "dates": "Dates to standardize", "numbers": "Text to numbers", "names": "Name variants to match",
                  "near": "Possible matches to keep for review"}
        report = [f"{label} ({self.counts[k]})" + (f" — {self.examples[k]}" if k in self.examples else "")
                  for k, label in labels.items()]
        if sheet.totals:
            report.append(f"I'll keep {len(sheet.totals)} saved total rows. Check them afterwards, as they won't recalculate.")
        if self.review:
            report.append("Both rows stay. The Review sheet lists the original row numbers.")
        return "For a separate copy of the saved values, I found\n" + unkept("\n".join(report)) + "\nShall I make the cleaned copy?"


def _similar(first, second, j):
    """The other cells already match. Keep every such candidate, including spelling variants."""
    a, b = first[j], second[j]
    same = sum(x == y and x not in (None, "") for x, y in zip(first, second))
    if same >= 2:
        return True
    if isinstance(a, str) and isinstance(b, str) and a and b:
        return SequenceMatcher(None, a[:120].casefold(), b[:120].casefold()).ratio() >= .75
    return same >= 1


def _review(changes, records, heads):
    """Index by all but one field. Verify matches before reporting them. At most one example per row."""
    if len(records) < 2:
        return
    seen, same = set(), {}

    def flag(earlier, n, why):
        changes.review.append((earlier, n, why))
        changes.add("near", f"rows {earlier} and {n} ({why})")
        seen.add(n)

    # Always include collisions created by the proposed edits, even in a one-column list.
    for n, row in records:
        if row in same:
            flag(same[row], n, "Same after cleanup")
        else:
            same[row] = n

    for j, heading in enumerate(heads):
        names = _NAME.search(excel_table._words(heading.replace("_", " ")))
        groups = {}
        for n, row in records:
            if n in seen:
                continue
            other = row[:j] + row[j+1:]
            # Compare neighbouring spellings in the same group as well as the first one.
            # One unrelated first entry should not hide all the other possible matches.
            candidates = groups.setdefault(other, {})
            value = _display(row[j]).casefold()
            # Aliases can suggest a review, never rewrite a name or remove a row.
            if names and value:
                alias = arabic_names.key(value)
                prior = candidates.setdefault(("name", alias), n)
                if prior != n:
                    flag(prior, n, f"{_short(heading)}: similar names")
                    continue
            for part in ("", value[:2], value[-2:]):
                if part in candidates:
                    earlier, first = candidates[part]
                    if _similar(first, row, j):
                        flag(earlier, n, f"{_short(heading)}: {_display(first[j])} / {_display(row[j])}")
                        break
            candidates.setdefault("", (n, row))
            if value:
                candidates[value[:2]] = candidates[value[-2:]] = (n, row)


def prepare(sheet, columns):
    changes = Changes()
    seen, group = {}, []
    previous = sheet.header
    for n, row in sheet.rows:
        if n in sheet.totals or n > previous + 1:
            _review(changes, group, sheet.heads)
            group, seen = [], {}
            if n > previous + 1:
                changes.rows.append(())
        previous = n
        if n in sheet.totals:
            changes.rows.append(row)
            continue
        # Compare originals, with types, before cleaning. Equal cached formula results may mean different things.
        identity = tuple((type(v), v) for v in row)
        if n not in sheet.formula_rows:
            if identity in seen:
                changes.add("duplicates", f"row {n} repeats row {seen[identity]}")
                continue
            seen[identity] = n
        cleaned = tuple(column.clean(value, changes) for column, value in zip(columns, row))
        changes.rows.append(cleaned)
        group.append((n, cleaned))
    _review(changes, group, sheet.heads)
    return changes


class CleanTable(TableJob):
    @staticmethod
    def request(text):
        return shown(text) == text and _CLEAN.fullmatch(normalize(tidy(after_preface(text))))

    def start(self):
        source = Source(self.brain, 1, 1)
        sheet = source.table()
        columns = [Column(h, (r[j] for n, r in sheet.rows if n not in sheet.totals))
                   for j, h in enumerate(sheet.heads)]
        return self.preview(source, sheet, columns)

    def preview(self, source, sheet, columns):
        source.check()
        for heading, column in zip(sheet.heads, columns):
            if not column.unclear or column.order:
                continue

            def answer(reply):
                order = {"day first": "day", "days first": "day", "month first": "month", "months first": "month",
                         "leave them": "keep", "leave them as text": "keep", "leave as text": "keep", "keep as text": "keep"}.get(normalize(tidy(reply)))
                if order:
                    column.order = order
                    return lambda: self.checked(lambda: self.preview(source, sheet, columns))

            example = unkept(f"“{heading}” includes “{column.unclear}”.")
            return self.choose(f"{example} For unclear dates in that column, day first, month first, or leave them as text?", answer)

        changes = prepare(sheet, columns)
        if not changes.counts:
            return "I found nothing to clean. I haven't made a copy. Check the selected table."

        def approve(reply):
            if re.fullmatch(r"yes(?: please)?", normalize(reply)):
                return lambda: self.checked(lambda: self.save(source, sheet, changes))

        return self.choose(changes.preview(sheet), approve)

    def save(self, source, sheet, changes):
        path = source.save("Cleaned table", sheet.heads, changes.rows, review=changes.review)
        how = made_how(self.brain, [path])
        how.update(cleanup=True, clean_table=True, rule_output=list(fs.stamp(path)[:-1]))
        self.brain.deeds.did("made a cleaned table copy", how, kept=False,
                             back="I moved the cleaned copy out of the way. Your original is untouched.")
        return f"I made {path.name} beside the original. Say “undo that” to move the copy out of the way."
