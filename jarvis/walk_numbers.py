"""Compare the values in directions with the pages read for this task. Never keep the pages to resume it."""
from __future__ import annotations

import re
from dataclasses import dataclass
from fractions import Fraction

_SMALL = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
_TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
_WORDS = {**{w: i for i, w in enumerate(_SMALL)}, **{w: 10*i for i, w in enumerate(_TENS, 2)}, "couple": 2, "pair": 2, "dozen": 12}
_PART = {"half": 2, "halves": 2, "third": 3, "quarter": 4, "fourth": 4, "fifth": 5, "sixth": 6, "eighth": 8}
_GLYPHS = dict(zip("¼½¾⅐⅑⅒⅓⅔⅕⅖⅗⅘⅙⅚⅛⅜⅝⅞", map(Fraction, "1/4 1/2 3/4 1/7 1/9 1/10 1/3 2/3 1/5 2/5 3/5 4/5 1/6 5/6 1/8 3/8 5/8 7/8".split())))
_LESS = rf"(?:(?:{'|'.join(_TENS)})(?:[ -](?:{'|'.join(_SMALL[1:10])}))?|{'|'.join(_SMALL)})"
_WHOLE = rf"(?:(?:(?:{'|'.join(_SMALL[1:10])}) hundred)(?: (?:and )?{_LESS})?|{_LESS})"
_RATIO = rf"(?:(?:a|{_LESS})[ -])?(?:{'|'.join(_PART)})s?"
_VALUE = re.compile(
    rf"(?<![\w{{])(?:"
    rf"(?P<digits>(?:\d+ )?\d+[/⁄]\d+|\d*[{''.join(_GLYPHS)}]|\d+(?:\.\d+)?)"
    rf"|(?:(?:{_WHOLE} and )?{_RATIO}|{_WHOLE}|(?:a )?(?:dozen|couple|pair)|an?)\b)", re.I)
_TEMP = re.compile(r"\s*(?:°\s*|degrees?\s*)?(celsius|fahrenheit|c|f)\b", re.I)
_FIXED = re.compile(r"[ -]*(?:of )?(?:an? )?(?:°|degrees?|seconds?|secs?|s|minutes?|mins?|hours?|hrs?|h|days?|weeks?|months?|"
                    r"km/h|mph|km|ft|feet|foot|inches|inch|in\b|mm|cm|m|(?:milli|centi|kilo)?met(?:er|re)s?|"
                    r"turns?|sides?|pieces?|halves|rounds?|batches?|times?|parts?|steps?|layers?|holes?|teeth|rivets?)\b|[″\"%°]", re.I)
_UNITS = {
    "cup": "cups?", "tsp": "tsps?|teaspoons?", "tbsp": "tbsps?|tablespoons?", "fl oz": "fl oz|fluid ounces?",
    "ml": "ml|millilit(?:re|er)s?", "l": "l|lit(?:re|er)s?", "mg": "mg|milligrams?", "g": "g|grams?",
    "kg": "kg|kilos?|kilograms?", "oz": "oz|ounces?", "lb": "lbs?|pounds?",
    "pinch": "pinch(?:es)?", "clove": "cloves?", "slice": "slices?", "bunch": "bunch(?:es)?", "packet": "packets?",
}
_MEASURE = re.compile(r"[ -]*(?:of )?(?:an? )?(" + "|".join(_UNITS.values()) + r")\b", re.I)
_PER = re.compile(r"\b(?:for (?:each|every|one)|per|each|at a time|apiece|one by one)\b", re.I)
_RANGE = re.compile(r"\s*(?:[-–—]|to|through)\s*", re.I)
_SENTENCES = re.compile(r".+?(?:[.!?]+(?=\s|$)|$)")


def _number(raw):
    if len(raw) > 64:
        raise ValueError
    if raw[-1] in _GLYPHS:
        return int(raw[:-1] or 0) + _GLYPHS[raw[-1]]
    if raw[0].isdigit():
        parts = raw.replace("⁄", "/").split()
        return sum(map(Fraction, parts))
    words = raw.replace("-", " ").split()
    last = words[-1].removesuffix("s") if words[-1] != "halves" else "halves"
    if last in _PART:
        before, _, part = raw.rpartition(" and ")
        count = re.split("[ -]", part)[0]
        return (_number(before) if before else 0) + Fraction(_WORDS.get(count, 1), _PART[last])
    if words[-1] in ("a", "an"):
        return Fraction(1)
    n = 0
    for word in words:
        n = n * 100 if word == "hundred" else n + _WORDS.get(word, 0)
    return Fraction(n)


@dataclass(frozen=True)
class Amount:
    start: int
    end: int
    value: Fraction | None
    unit: str
    through: int  # end of the unit, including e.g. "of a cup"


def _amounts(text, ingredients=None, *, source=False):
    """An item reference, 'if you have one' and 'a second bowl' don't give new amounts."""
    end = 0
    for m in _VALUE.finditer(text):
        if m.start() < end:
            continue
        raw, rest = m[0].lower(), text[m.end():m.end()+64]
        temp, measure, fixed = _TEMP.match(rest), _MEASURE.match(rest), _FIXED.match(rest)
        unit, through = "", m.end()
        if temp:
            unit, through = temp[1][0].upper(), m.end() + temp.end()
        elif measure:
            unit = next(k for k, pattern in _UNITS.items() if re.fullmatch(pattern, measure[1], re.I))
            through += measure.end()
        elif fixed:
            unit = "fixed"
            through += fixed.end()
        if raw in ("a", "an"):
            if re.match(r" (?:time|side|step|turn|piece|layer|hole|round|part|batch)\b", rest, re.I):
                continue
            if not unit and not re.match(r" (?:splash|dash|handful|stick|spoonful|drop|ladle|scoop)\b", rest, re.I):
                if not ingredients or not m.start() or not ingredients.match(text, text.rfind(" ", 0, m.start()-1)+1):
                    continue
            if re.match(r" (?:second|pinch|splash|dash|drop|cup) (?!of\b|or\b|before\b|until\b|then\b|and\b|after\b)[a-z]", rest, re.I):
                continue
        elif not source and not m["digits"] and not unit:
            if raw == "one" and not re.match(r" (?!if\b|you\b|well\b|may\b|for\b|of\b|that\b|is\b)[a-z]", rest, re.I):
                continue
            if raw.rstrip("s").endswith(tuple(_PART)) and not re.match(r" (?:of |the |an? )", rest, re.I) and not (ingredients and ingredients.match(text, m.start())):
                continue
        try:
            value = _number(raw)
        except (ValueError, ZeroDivisionError):
            value = None
        start = m.start()
        if value is not None and unit in ("C", "F") and start and text[start-1] == "-" and (start == 1 or not text[start-2].isdigit()):
            start, value = start-1, -value
        end = through
        yield Amount(start, m.end(), value, unit, through)


def _convert(value, unit):
    return (value - 32) * 5 / 9 if unit == "F" else value * 9 / 5 + 32


class Evidence:
    """Remember only the numeric values used in the accepted directions, including approved temperature conversions."""
    def __init__(self, material="", verified=()):
        self.available, self.used = set(verified), set()
        for q in _amounts(re.sub(r"(?:https?://|www\.)\S+", " ", material), source=True):
            if q.value is None:
                continue
            self.available.add(str(q.value))
            if q.unit in ("C", "F"):
                converted = _convert(q.value, q.unit)
                other = "F" if q.unit == "C" else "C"
                self.available.update(str(round(converted, places)) + other for places in (0, 1, 2))

    def missing(self, text, ingredients):
        used = set()
        for q in _amounts(text, ingredients):
            key = str(q.value)
            if key not in self.available and q.unit in ("C", "F"):
                key += q.unit
            if q.value is None or key not in self.available:
                return text[q.start:q.through]
            used.add(key)
        self.used.update(used)
        return ""


def sentences(text):
    return [m[0].strip() for m in _SENTENCES.finditer(text)]


def has_temperature(step, fields=("say", "show", "warning")):
    return any(q.unit in ("C", "F") for k in fields for q in _amounts(step[k]))


def _count(rest, needed):
    """Only treat a count as food if it names an item counted in the list."""
    for item in needed:
        if item["tool"] or item["unit"]:
            continue
        words = item["name"].split()
        for i in range(len(words)):
            name = " ".join(words[i:]).removesuffix("s")
            if found := re.match(rf" ({re.escape(name)}s?)\b", rest, re.I):
                return found


def adjusted(text, original, serves, needed, units):
    """Work on the original text, before the already scaled {item} references are filled in."""
    from .walk_plan import kind, measure, number

    factor = serves / original if original and serves else 1
    if not text or factor == 1 and not any(units.values()):
        return text, False
    edits, unsure = [], False
    amounts = list(_amounts(text))
    for i, q in enumerate(amounts):
        if q.value is None:
            continue
        following = amounts[i+1] if i+1 < len(amounts) else None
        after = text[q.through:following.start if following else None]
        before = text[amounts[i-1].through if i else 0:q.start]
        ranged = not q.unit and following and _RANGE.fullmatch(after)
        unit = following.unit if ranged else q.unit
        if unit in ("C", "F"):
            to = units.get("degrees")
            if to and to != unit:
                value = float(_convert(q.value, unit))
                edits.append((q.start, q.through, f"{value:.1f}".removesuffix(".0") + ("" if ranged else " °" + to)))
            continue
        if not q.value or unit == "fixed" or not unit and i and amounts[i-1].unit == "fixed" and before.strip() == "or":
            continue
        local = re.split(r"[.;!?]", before)[-1] + " " + re.split(r"[.;!?]", after)[0]
        scale = 1 if _PER.search(local) else factor
        if unit:
            to = units.get(kind(unit), "")
            if scale != 1 or to and to != unit:
                item = dict(name="", amount=float(q.value), unit=unit, tool=False)
                shown = measure(item, scale, to)
                if ranged:
                    shown = shown.rsplit(" ", 1)[0]
                edits.append((q.start, q.through, shown))
        elif scale != 1:
            if count := _count(text[q.end:], needed):
                total = float(q.value) * scale
                noun = count[1].removesuffix("s") + ("" if total == 1 else "s")
                edits.append((q.start, q.end + count.end(), f"{number(total)} {noun}"))
            else:
                unsure = True
    for start, end, replacement in reversed(edits):
        text = text[:start] + replacement + text[end:]
    return text, unsure
