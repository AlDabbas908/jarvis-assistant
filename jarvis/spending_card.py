"""The same rows for the private card, spoken totals on request, and an Excel file made locally."""
from __future__ import annotations

from collections import Counter
from datetime import date, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from .conversation import unkept
from .receipts import REASONS, can_count, name, places
from .spending_words import Query, SCOPE


def _number(value, unit):
    n = places(unit)
    whole, fraction = divmod(abs(value), 10 ** n)
    return ("-" if value < 0 else "") + str(whole) + (f".{fraction:0{n}}" if n else "")


def _money(value, unit):
    return f"{unit} {_number(value, unit)}"


def _source(row):
    return f"{row['from']} {datetime.fromisoformat(row['at']):%d %b %H:%M}".strip()


def _select(rows, query: Query, month: date):
    return sorted((r for r in rows if r["day"].startswith(month.isoformat()[:7]) and (not query.category or query.category == r["category"])
                   and (not query.shop or name(query.shop) == name(r["shop"]))), key=lambda r: (r["day"], r["at"], r["id"]), reverse=True)


def _totals(rows):
    got = Counter()
    for r in rows:
        got[r["currency"]] += r["amount"]
    return got


def _units(totals):
    """Order by the printed number. A thousand fils is one dinar, not ten."""
    return sorted(totals, key=lambda unit: (-totals[unit] * 10 ** (3 - places(unit)), unit))


class Report:
    def __init__(self, query: Query, rows: list[dict], months: dict, review=()):
        self.query, self.month = query, query.month
        self.rows = _select(rows, query, query.month)
        self.then = _select(rows, query, query.previous) if query.previous.isoformat() in months else None
        self.total, self.before = _totals(self.rows), _totals(self.then or [])
        self.units = _units(self.total) + [c for c in _units(self.before) if c not in self.total]
        self.notes, self.coverage, self.review = [], [], []
        for when in [query.month] + ([query.previous] if self.then is not None else []):
            info = months.get(when.isoformat())
            if not info:
                continue
            through = datetime.fromisoformat(info["through"])
            if through.month == when.month:
                self.coverage.append(f"{when:%B} through {through:%d %b, %H:%M}")
            self.review.extend(_select(review, query, when))
            if info["more"]:
                self.notes.append(f"I only saw part of {when:%B}'s mail.")
        if self.review:
            self.notes.insert(0, f"Plus {len(self.review)} I couldn't be sure of.")
        if any(r.get("assumed") for r in [*self.rows, *(self.then or []), *self.review]):
            self.coverage.append("$ taken as US dollars.")
        if query.compare and self.then is None:
            self.notes.append(f"I haven't read {query.previous:%B}.")
        self.biggest = {unit: sorted((r for r in self.rows if r["currency"] == unit and r["amount"] > 0), key=lambda r: -r["amount"])[:3] for unit in self.units}

    def _comparison(self, unit):
        if self.then is None:
            return ""
        change = self.total[unit] - self.before[unit]
        how = f"{_money(abs(change), unit)} {'more' if change > 0 else 'less'}" if change else "the same"
        return f" In {self.query.previous:%B} it was {_money(self.before[unit], unit)}. {self.month:%B} is {how}."

    def aloud(self):
        lines = []
        for unit in self.units:
            if self.query.biggest:
                if top := self.biggest[unit]:
                    lines.append(f"{top[0]['shop']}, {_money(top[0]['amount'], unit)}.")
            else:
                lines.append(f"{_money(self.total[unit], unit)}." + self._comparison(unit))
        return " ".join((lines or ["No matching purchases counted."]) + self.notes)

    def card(self, note=""):
        query = self.query
        title = f"Spending in {self.month:%B %Y}"
        parts = [SCOPE, *self.coverage, *self.notes]
        if note:
            parts.append(note)
        if query.category or query.shop:
            parts.append(f"**{query.category.capitalize() or query.shop.title()}**")
        if not self.rows:
            parts.append("No matching purchases counted.")
        for unit in self.units:
            parts.append(f"**{_money(self.total[unit], unit)}**" + self._comparison(unit))
            by = Counter()
            for r in self.rows:
                if r["currency"] == unit:
                    by[r["category"]] += r["amount"]
            if by:
                parts.append("```chart\nbar " + unit + "\n" + "\n".join(f"{s.capitalize()}: {_number(n, unit)}" for s, n in by.most_common()) + "\n```")
            if big := self.biggest[unit]:
                parts.append("**Biggest**\n" + "\n".join(f"- {r['shop']} · {_money(r['amount'], unit)} · row {self.rows.index(r) + 1}" for r in big[:1 if query.biggest else 3]))
        if self.rows:
            parts.append("Say the row number, then “that wasn't mine” or “that's food”.")
            lines = ["# | Date | Shop | Type | Net | Email", "---|---|---|---|---|---"]
            for i, r in enumerate(self.rows, 1):
                net = _money(r["amount"], r["currency"])
                if r["back"]:
                    net += f" ({_number(r['back'], r['currency'])} refunded)"
                lines.append(f"{i} | {date.fromisoformat(r['day']):%d %b} | {r['shop']} | {r['category']} | {net} | {_source(r)}")
            parts.append("\n".join(lines))
        if self.review:
            parts.append("**Not counted**")
            rows = list(enumerate(self.review, len(self.rows) + 1))
            if example := next((i for i, r in rows if can_count(r)), None):
                parts.append(f"Say “count row {example}” to include that receipt and remember its sender.")
            lines = ["# | Date | Shop | Verified total | Why", "---|---|---|---|---"]
            for i, r in rows:
                day = date.fromisoformat(r["day"]).strftime("%d %b") if len(r["day"]) > 7 else datetime.strptime(r["day"], "%Y-%m").strftime("%b %Y")
                amount = _money(r["amount"], r["currency"]) if r["amount"] else "—"
                if r.get("kind") == "refund":
                    amount = "Refund " + amount
                lines.append(f"{i} | {day} | {r['shop']} | {amount} | {REASONS[r['why']]}")
            parts.append("\n".join(lines))
        return {"title": title, "text": unkept("\n\n".join(parts)), "private": True, "kind": "spending", "key": "spending"}

    def workbook(self):
        sheets = []
        for month, rows in ((self.month, self.rows), (self.query.previous, self.then)):
            for code in _units(_totals(rows or [])):
                lines = [[r["day"], r["shop"], r["category"], _number(r["amount"], code), _number(r["back"], code), _source(r)] for r in rows if r["currency"] == code]
                columns = [{"name": "Date", "kind": "date"}, {"name": "Shop"}, {"name": "Type"},
                           *({"name": label, "kind": "money", "unit": code, "total": "sum"} for label in ("Net", "Refunded")), {"name": "Email received"}]
                sheets.append({"name": f"{month:%b %Y} {code}", "about": " ".join([SCOPE, *self.coverage, *self.notes]), "columns": columns, "rows": lines})
        return {"title": f"Spending in {self.month:%B %Y}", "sheets": sheets}

    def write(self, folder: Path, *, valid=lambda: True) -> Path:
        from .making import sheet
        from .making.write import free

        made = self.workbook()
        folder.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=folder, suffix=".xlsx.part", delete=False) as f:
            part = Path(f.name)
        try:
            result = sheet.build(made, part)
            if result["problems"] or result["rows"] != len(self.rows) + len(self.then or []):
                raise ValueError("Incomplete spreadsheet")
            to = free(folder, made["title"], ".xlsx")
            data = part.read_bytes()
            if not valid():
                raise ValueError("Stopped while making the spreadsheet")
            out = to.open("xb")
            try:
                with out:
                    out.write(data)
                if not valid():
                    raise ValueError("Stopped while saving the spreadsheet")
            except Exception:
                to.unlink(missing_ok=True)
                raise
            return to
        finally:
            part.unlink(missing_ok=True)
