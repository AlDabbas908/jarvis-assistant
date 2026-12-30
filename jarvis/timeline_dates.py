"""Find dates in the document itself. Only offsets into a passage supply the words on a timeline.

Time bounds are for ordering only. A year, month or decade is never printed as its first day.
Different calendars have separate runs. A span is filed under its start, not broken into events.
"""
from __future__ import annotations

import calendar
import json
import re
import sys
from dataclasses import asdict, dataclass
from itertools import groupby, islice
from pathlib import Path

from .document_diff import CannotRead, Passage, _load

DATED, HIJRI, UNCLEAR = "By date", "Hijri", "Order unclear"
LIMIT = 20


@dataclass(frozen=True)
class Event:
    date: str
    words: str
    place: str
    section: str


@dataclass(frozen=True, order=True)
class _When:
    first: int
    last: int
    section: str
    phase: int = 0  # early, mid and late in the same period can be ordered without assigning them specific years


_MONTHS = "january february march april may june july august september october november december".split()
_MONTH = {name: n for names in (
    _MONTHS, [m[:3] for m in _MONTHS],
    "يناير فبراير مارس أبريل مايو يونيو يوليو أغسطس سبتمبر أكتوبر نوفمبر ديسمبر".split(),
    "كانون الثاني|شباط|آذار|نيسان|أيار|حزيران|تموز|آب|أيلول|تشرين الأول|تشرين الثاني|كانون الأول".split("|"),
) for n, name in enumerate(names, 1)}
_MONTH.update(sept=9, ابريل=4, اغسطس=8, اكتوبر=10)
_LUNAR = {name: n for names in (
    "محرم|صفر|ربيع الأول|ربيع الآخر|جمادى الأولى|جمادى الآخرة|رجب|شعبان|رمضان|شوال|ذو القعدة|ذو الحجة".split("|"),
    "muharram|safar|rabi al-awwal|rabi al-thani|jumada al-awwal|jumada al-thani|rajab|shaban|ramadan|shawwal|dhu al-qadah|dhu al-hijjah".split("|"),
) for n, name in enumerate(names, 1)}
_NAME = "(?:" + "|".join(sorted(_MONTH.keys() | _LUNAR.keys(), key=len, reverse=True)) + r")\.?"
_ERA = r"(?:BCE?|B\.C\.?(?:E\.?)?|AD|A\.D\.?|CE|C\.E\.?|AH|A\.H\.?|Hijri|ق\.?\s?م\.?|قبل الميلاد|هـ?|هجري(?:ة)?|م)"
_SEASON = r"(?:spring|summer|autumn|fall|winter|صيف|شتاء|خريف|ربيع)"
_QUALIFIER = (rf"(?:(?:early|mid(?:dle of)?|late|around|about|approximately|circa|before|after|"
              rf"أوائل|أواخر|منتصف|حوالي|نحو|قرابة|قبل|بعد|{_SEASON}(?: of)?)(?: the)?[ -]+|(?:ca?\.|approx\.|[~≈]) *)")
_YEAR = rf"(?:\d{{3,4}}|\d{{1,2}}(?= *{_ERA}\b))"
_DAY = r"\d{1,2}(?:st|nd|rd|th)?"
_DASH = r"[-–—−]"
_JOIN = rf" *(?:{_DASH}|to|through|until|إلى|الى|حتى) *"
_RELATIVE = (rf"(?:(?:that|this|last|next|the next|the following|the previous|the same) (?:{_SEASON}|year|month|week|day)"
             r"|(?:ذلك|هذا) (?:الصيف|الشتاء|الخريف|الربيع|العام)|(?:العام|السنة|الشهر) (?:التالي|التالية|الماضي|الماضية))")
# Consume complete numeric dates, even when ambiguous. Never let their year escape as a second, certain event.
_DATE = re.compile(
    rf"(?<!\w)(?:(?P<relative>{_RELATIVE})|(?P<qual>{_QUALIFIER})?(?:(?P<prefix>{_ERA}) *)?"
    rf"(?:(?P<numeric>\d{{1,4}}[./-]\d{{1,2}}[./-]\d{{2,4}})"
    rf"|(?P<day>{_DAY})(?:{_JOIN}(?P<until>{_DAY}))? (?:of )?(?P<month>{_NAME})(?:,? (?P<year>{_YEAR}))?"
    rf"|(?P<name>{_NAME})(?: (?P<my>{_YEAR})| (?P<num>{_DAY})(?:{_JOIN}(?P<last>{_DAY}))?(?:,? (?P<full>{_YEAR}))?)"
    rf"|(?P<shared>{_NAME})(?={_JOIN}{_NAME} \d{{4}}\b)"
    rf"|(?P<century>\d{{1,2}})(?:st|nd|rd|th) century"
    rf"|(?P<y>\d{{1,4}})(?P<decade>['’]?s)?)"
    rf"(?: *(?P<suffix>{_ERA}))?)(?!\w)", re.I)
_NOT_YEAR = re.compile(r"(?:[$£€#] *|(?:\b(?:page|p|isbn|id|ref|no|number|code|tel|phone|room|costs?|paid|usd|jod|jd|رقم|صفحة)\.?|(?<!\d)\d{3})[: ]+)$", re.I)
_UNIT = re.compile(r"^(?:[.,]\d| *[%٪$£€]| (?:people|men|women|students|soldiers|seats|years?|days?|hours?|km|kg|miles?|metres?|pages?|words?|usd|jod|jd|dollars?|دينار|شخص|طالب|سنة)\b)", re.I)
_UNCLEAR = re.compile(r"before|after|قبل|بعد", re.I)


def _era(m):
    era = (m["prefix"] or m["suffix"] or "").replace(".", "").lower()
    if era in ("ah", "hijri", "ه", "هـ", "هجري", "هجرية") or (m["name"] or m["month"] or m["shared"] or "").lower() in _LUNAR:
        return HIJRI
    return "BC" if era.startswith(("bc", "ق")) else "AD" if era else ""


def _day(value):
    return int(re.match(r"\d+", value)[0]) if value else 0


def _when(m, era, shared_year=None):
    """Inclusive bounds on a start. Only an unambiguous month and day can give a day key."""
    if m["relative"] or _UNCLEAR.match(m["qual"] or ""):
        return None
    if m["numeric"]:
        a, b, c = re.split("[./-]", m["numeric"])
        if len(a) == 4:
            year, month, day = map(int, (a, b, c))
        elif len(a) <= 2 and len(c) == 4 and (int(a) > 12 or int(b) > 12 or int(a) == int(b)):
            year, month, day = int(c), min(int(a), int(b)), max(int(a), int(b))
        else:
            return None
    else:
        year = int(m["y"] or m["year"] or m["my"] or m["full"] or m["century"] or shared_year or 0)
        name = (m["month"] or m["name"] or m["shared"] or "").lower().rstrip(".")
        month = _MONTH.get(name) or _LUNAR.get(name, 0)
        day = _day(m["day"] or m["num"])
        if name and (not month or (name in _LUNAR) != (era == HIJRI)):
            return None
    if not year or month > 12 or day and not month or (m["numeric"] or m["day"] or m["num"]) and not day:
        return None
    end = _day(m["until"] or m["last"]) or day
    if month and not day <= end <= (30 if era == HIJRI else calendar.monthrange(year, month)[1]):
        return None
    first = last = -year if era == "BC" else year
    if m["century"]:
        first, last = (year-1)*100+1, year*100
        if era == "BC":
            first, last = -last, -first
    elif m["decade"]:
        if year % 10:
            return None
        if era == "BC":
            first -= 9
        else:
            last += 9
    start = first * 10000 + month * 100 + day
    stop = last * 10000 + (month or 12) * 100 + (day or 31)
    qual = (m["qual"] or "").lower()
    phase = (1 if qual.startswith(("early", "أوائل")) else 2 if qual.startswith(("mid", "منتصف"))
             else 3 if qual.startswith(("late", "أواخر")) else 4 if qual else 0)
    return _When(start, stop, HIJRI if era == HIJRI else DATED, phase)


def _span(a, b):
    era = _era(a) or _era(b)
    end_era = _era(b) or era
    begin = _when(a, era, b["full"] or b["year"] or b["my"])
    if a["y"] and b["y"] and len(b["y"]) == 2 and len(a["y"]) == 4 and not _era(b):
        # 1914–18. No need to invent or print a century for the endpoint.
        return begin if int(a["y"][-2:]) <= int(b["y"]) and era != "BC" else None
    end = _when(b, end_era)
    if begin and end and begin.section == end.section and begin.first <= end.last:
        return begin


def _possible(m, text):
    """Exclude amounts, identifiers and stray numbers. Short years need some evidence."""
    if not m["y"] or _era(m):
        return True
    left, right = text[max(0, m.start()-32):m.start()], text[m.end():m.end()+24]
    if _NOT_YEAR.search(left) or _UNIT.match(right) or int(m["y"]) == 0:
        return False
    return len(m["y"]) == 4 or len(m["y"]) == 3 and (m["qual"] or re.search(r"\b(?:in|year|عام|سنة) $", left, re.I) or right.startswith(":"))


def _dates(text):
    matches = iter(_DATE.finditer(text))
    a = next(matches, None)
    while a:
        b = next(matches, None)
        start = a.start()
        if a["y"] and re.search(r"\b0\d{2}[- ]\d{3}[- ]$", text[max(0, start-8):start]):
            a = b
            continue
        if b:
            gap = text[a.end():b.start()]
            between = re.search(r"\bbetween $", text[max(0, start-8):start], re.I)
            if (re.fullmatch(_JOIN, gap, re.I) or between and gap.lower() == " and ") and (
                    _possible(a, text) or _era(b) or a["y"] and len(a["y"]) == 3 and b["y"] and len(b["y"]) == 3 and not a["y"].startswith("0")):
                lead = between or re.search(r"\b(?:from|من) $", text[max(0, start-5):start], re.I)
                yield start - (len(lead[0]) if lead else 0), b.end(), _span(a, b)
                a = next(matches, None)
                continue
        if _possible(a, text):
            yield start, a.end(), _when(a, _era(a))
        a = b


_EDGE = re.compile(r"[;؛!?\n]|[.؟](?: |$)|,? (?:and|but|then|while|وذلك|ثم) | (?=وفي (?:عام|سنة|\d))", re.I)


def _label(before, after, previous, following):
    """A short extract from the same clause, without borrowing a neighbouring event."""
    left = _EDGE.split(before)[-1]
    right = _EDGE.split(after, 1)[0]
    if previous:
        left = re.split("[,،] ", left)[-1]
    left = left.strip(" ,،:–—-()")
    right = right.strip(" ,،:–—-.").lstrip(") ").rstrip("( ")
    left = re.sub(r"\b(?:(?:in|on|by|during|from|of|at)(?: the)?|(?:و?في )?(?:عام|سنة)|و?في)$", "", left, flags=re.I).strip()
    if following:
        if left and after.startswith((", ", "، ")):
            right = ""
        else:
            right = re.split("[,،] ", right, maxsplit=1)[0]
    words = (left.rstrip(" ,،").split()[-5:] + right.split()[:7])[:8]
    label = " ".join(words)
    return label if len(label) <= 68 else label[:68].rsplit(" ", 1)[0] + "…"


def events(parts):
    """One row per mention, with unclear ones in document order. Don't order overlapping partial dates by fiat."""
    found = []
    for part in parts:
        text = " ".join(part.text.split())
        dates = list(islice(_dates(text), 10_001))
        if len(dates) + len(found) > 10_000:
            raise CannotRead("There are too many dates for one timeline. Select a shorter passage.")
        for i, (start, stop, when) in enumerate(dates):
            prev = dates[i-1][1] if i else 0
            following = dates[i+1][0] if i+1 < len(dates) else len(text)
            label = _label(text[max(prev, start-200):start], text[stop:min(following, stop+200)], i > 0, i+1 < len(dates))
            found.append((when, text[start:stop], label, part.place))

    unclear = set()
    for section in (DATED, HIJRI):
        ordered = sorted({when for when, *_ in found if when and when.section == section})
        # Only the broader entry needs to move out: 4 March 1914 is still a perfectly good date.
        for a, b in zip(ordered, ordered[1:]):
            if a.last < b.first:
                continue
            if (a.first, a.last) == (b.first, b.last):
                if b.phase == 4:
                    unclear.add(b)
                elif not a.phase:
                    unclear.add(a)
            else:
                unclear.add(a)
    runs = {DATED: [], HIJRI: [], UNCLEAR: []}
    for when, date, label, place in found:
        section = when.section if when and when not in unclear else UNCLEAR
        runs[section].append((when, Event(date, label, place, section)))
    return [event for section, rows in runs.items()
            for _, event in (rows if section == UNCLEAR else sorted(rows, key=lambda row: row[0]))]


def selected(rows):
    """Group repeats first, then keep the ends and sample across each calendar and the unplaced entries."""
    if len(rows) <= LIMIT:
        return set(range(len(rows)))
    distinct = {}
    for i, r in enumerate(rows):
        # Two "that summer" mentions may have nothing to do with each other.
        key = i if r.section == UNCLEAR else (r.section, r.date.casefold())
        if key not in distinct or not rows[distinct[key]].words:
            distinct[key] = i
    if len(distinct) <= LIMIT:
        return set(distinct.values())
    groups = [[i for i in sorted(distinct.values()) if rows[i].section == key] for key in (DATED, HIJRI, UNCLEAR)]
    counts = [min(2, len(g)) for g in groups]
    while sum(counts) < LIMIT:
        k = max(range(len(groups)), key=lambda i: len(groups[i]) / (counts[i]+1))
        counts[k] += 1
    return {group[round(j * (len(group)-1) / max(1, n-1))] for group, n in zip(groups, counts) for j in range(n)}


def read(path):
    """Use the comparison reader's accepted Word view and bounded local reads, including PDF pages."""
    doc, _ = _load(path)
    parts = []
    if path.suffix.lower() == ".pdf":
        # A date or its caption can wrap onto the following line, but never borrow from a different page.
        for page, lines in groupby(doc.parts, key=lambda p: p.place.split(",")[0]):
            parts.append(Passage(page, " ".join(p.text for p in lines)))
    else:
        parts = [Passage(f"Paragraph {n}", p.text) if p.place.startswith("Line ") else p
                 for n, p in enumerate(doc.parts, 1)]
    return events(parts), doc.blank_pages, doc.tracked


if __name__ == "__main__":
    # PDFium runs in a disposable process. A damaged file cannot bring the voice loop down with it.
    try:
        rows, blank, tracked = read(Path(json.load(sys.stdin.buffer)))
        result = dict(rows=[asdict(r) for r in rows], blank=blank, tracked=tracked)
    except CannotRead as e:
        result = {"error": str(e).replace("compare", "read")}
    sys.stdout.buffer.write(json.dumps(result).encode())
