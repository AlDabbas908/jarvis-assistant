"""Quantities in the physics lab: read as they are said ("half a metre", "20 km/h"), kept in SI units, and written or said with the unit that suits their size."""
from __future__ import annotations

import math
import re

from ..request_words import cleaned, pattern
from ..whiteboard.scene import number

# kind -> (from this much, its size in SI, written, said for one, said for more), the largest first
_SHOWN = {
    "length": ((1e3, 1e3, "km", "kilometre"), (1, 1, "m", "metre"), (1e-2, 1e-2, "cm", "centimetre"), (1e-3, 1e-3, "mm", "millimetre"), (0, 1e-6, "µm", "micrometre")),
    "small": ((1, 1, "m", "metre"), (0.1, 1e-2, "cm", "centimetre"), (1e-3, 1e-3, "mm", "millimetre"), (0, 1e-6, "µm", "micrometre")),  # what is bent or cut
    "mass": ((1e3, 1e3, "t", "tonne"), (1, 1, "kg", "kilogram"), (0, 1e-3, "g", "gram")),
    "force": ((1e6, 1e6, "MN", "meganewton"), (1e3, 1e3, "kN", "kilonewton"), (0, 1, "N", "newton")),
    "speed": ((1e3, 1e3, "km/s", "kilometre per second"), (0, 1, "m/s", "metre per second")),
    "acceleration": ((0, 1, "m/s²", "metre per second squared"),),
    "angle": ((0, 1, "°", "degree"),),
    "time": ((31557600e9, 31557600e9, "billion years", "billion years"), (31557600e6, 31557600e6, "million years", "million years"), (31557600, 31557600, "years", "year"), (172800, 86400, "days", "day"), (7200, 3600, "h", "hour"), (120, 60, "min", "minute"), (0.1, 1, "s", "second"), (1e-4, 1e-3, "ms", "millisecond"), (0, 1e-6, "µs", "microsecond")),
    "stress": ((1e9, 1e9, "GPa", "gigapascal"), (1e6, 1e6, "MPa", "megapascal"), (1e3, 1e3, "kPa", "kilopascal"), (0, 1, "Pa", "pascal")),
    "moment": ((1e3, 1e3, "kN m", "kilonewton metre"), (0, 1, "N m", "newton metre")),
    "stiffness": ((1e3, 1e3, "kN/m", "kilonewton per metre"), (0, 1, "N/m", "newton per metre")),
    "damping": ((0, 1, "kg/s", "kilogram per second"),),
    "energy": ((1e6, 1e6, "MJ", "megajoule"), (1e3, 1e3, "kJ", "kilojoule"), (0, 1, "J", "joule")),
    "power": ((1e3, 1e3, "kW", "kilowatt"), (1, 1, "W", "watt"), (0, 1e-3, "mW", "milliwatt")),
    "momentum": ((0, 1, "kg m/s", "kilogram metre per second"),),
    "voltage": ((0, 1, "V", "volt"),),
    "resistance": ((1e6, 1e6, "MΩ", "megaohm"), (1e3, 1e3, "kΩ", "kiloohm"), (0, 1, "Ω", "ohm")),
    "current": ((1, 1, "A", "amp"), (1e-3, 1e-3, "mA", "milliamp"), (0, 1e-6, "µA", "microamp")),
    "frequency": ((1e4, 1e3, "kHz", "kilohertz"), (0, 1, "Hz", "hertz")),
    "linear": ((0, 1e-3, "g/m", "gram per metre"),),
    "temperature": ((0, 1, "K", "kelvin"),),
    "volume": ((1, 1, "m³", "cubic metre"), (1e-3, 1e-3, "L", "litre"), (0, 1e-6, "mL", "millilitre")),
    "amount": ((0, 1, "mol", "mole"),),
    "activity": ((1e3, 1e3, "kBq", "kilobecquerel"), (0, 1, "Bq", "becquerel")),
    "share": ((0, 0.01, "%", "percent"),),
    "count": ((0, 1, "", ""),),
    "ratio": ((0, 1, "", ""),),
    "times": ((0, 1, "×", "times"),),
}
_SAME = {"hertz", "kilohertz", "kelvin", "percent", "times", "", "billion years", "million years"}


def unit(kind: str, v: float) -> tuple:
    """The row of _SHOWN that suits `v`."""
    v = abs(v) * (1 + 1e-9)  # 1 m is a metre, however it was rounded
    if not v:
        return next((u for u in _SHOWN[kind] if u[1] == 1), _SHOWN[kind][-1])
    return next(u for u in _SHOWN[kind] if v >= u[0])


def shown(kind: str, v: float, like: float | None = None) -> str:
    """As it is written: "19.6 mm". like: in the unit that suits this one."""
    _, size, mark, _ = unit(kind, v if like is None else like)
    n = number(v / size)
    return n if not mark else f"{n}{mark}" if mark in "°%×" else f"{n} {mark}"


def said(kind: str, v: float, like: float | None = None) -> str:
    """As he says it: "19.6 millimetres"."""
    _, size, _, name = unit(kind, v if like is None else like)
    n = number(v / size)
    if not name:
        return n
    if n != "1" and name not in _SAME:
        head, per, rest = name.partition(" per ")
        name = f"{head}s{per}{rest}"
    return f"{n} {name}"


# ---------- as they are heard ----------
_HEARD = {}
for kind, names in {
    "length": {"kilometres kilometers kilometre kilometer kms km": 1e3, "metres meters metre meter m": 1, "centimetres centimeters centimetre centimeter cms cm": 1e-2, "millimetres millimeters millimetre millimeter mms mm mil": 1e-3, "miles mile": 1609.344, "feet foot ft": 0.3048, "inches inch": 0.0254},
    "mass": {"kilograms kilogrammes kilogram kilogramme kilos kilo kgs kg": 1, "grams grammes gram gramme g": 1e-3, "tonnes tonne tons ton": 1e3, "pounds pound lbs lb": 0.45359237},
    "force": {"kilonewtons kilonewton kn": 1e3, "newtons newton n": 1},
    "speed": {"kilometres per second|kilometers per second|km per second|km/s": 1e3, "metres per second|meters per second|metre per second|meter per second|m per second|m/s": 1, "kilometres per hour|kilometers per hour|kilometres an hour|kilometers an hour|km per hour|km an hour|km/h|kmh|kph": 1 / 3.6, "miles per hour|miles an hour|mph": 0.44704},
    "acceleration": {"metres per second squared|meters per second squared|m/s²|m/s2|m/s^2": 1},
    "angle": {"degrees degree °": 1},
    "time": {"billion years": 31557600e9, "million years": 31557600e6, "years year": 31557600, "weeks week": 604800, "days day": 86400, "hours hour": 3600, "minutes minute": 60, "milliseconds millisecond ms": 1e-3, "seconds second s": 1},
    "stiffness": {"kilonewtons per metre|kn/m": 1e3, "newtons per metre|newtons per meter|newton per metre|newton per meter|n/m": 1, "newtons per centimetre|newtons per centimeter|n/cm": 100},
    "damping": {"kilograms per second|kg/s": 1},
    "voltage": {"volts volt v": 1},
    "resistance": {"megaohms megaohm mω": 1e6, "kiloohms kiloohm kilohms kilohm kω": 1e3, "ohms ohm ω": 1},
    "linear": {"grams per metre|grams per meter|gram per metre|gram per meter|g/m": 1e-3, "kilograms per metre|kg/m": 1},
    "temperature": {"kelvins kelvin k": 1},
    "celsius": {"degrees celsius|degrees centigrade|celsius|centigrade|°c": 1},
    "volume": {"cubic metres|cubic meters|cubic metre|cubic meter|m³": 1, "litres liters litre liter l": 1e-3, "millilitres milliliters millilitre milliliter ml": 1e-6},
    "amount": {"moles mole mol": 1},
    "percent": {"percent|per cent|%": 0.01},
}.items():
    for group, size in names.items():
        for w in ([group] if group in ("billion years", "million years") else group.split("|") if "|" in group else group.split()):
            _HEARD[w] = (kind, size)
UNIT = "|".join(re.escape(u) for u in sorted(_HEARD, key=len, reverse=True))
QUANTITY = re.compile(rf"(?<![\w.])(?P<n>-?\d+(?:\.\d+)?)[ -]?(?P<u>{UNIT})(?![\w/])|(?<![\w.])(?P<n2>-?\d+(?:\.\d+)?)(?![\w/.])")

_ONES = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())}
_TENS = {w: 10 * i for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
_NUM = "|".join([*_ONES, *_TENS])
_SPOKEN = re.compile(rf"\b(?:(?:an? |{'|'.join(_ONES)}|{'|'.join(_TENS)}|\d+)(?:[ -](?:{'|'.join(_ONES)}))? ?(?:hundred|thousand)(?:(?: and)? (?:{_NUM})(?:[ -](?:{'|'.join(_ONES)}))?)?|(?:{'|'.join(_TENS)})(?:[ -](?:{'|'.join(list(_ONES)[1:10])}))?|{'|'.join(_ONES)})\b(?! half\b| third)")


def _value(m: re.Match) -> str:
    total = part = 0
    for w in re.split(r"[ -]+", m[0]):
        if w in ("and", ""):
            continue
        if w in ("hundred", "thousand"):
            part = (part or 1) * (100 if w == "hundred" else 1000)
            if w == "thousand":
                total, part = total + part, 0
        elif w not in ("a", "an"):
            part += int(w) if w.isdigit() else _ONES.get(w, _TENS.get(w, 0))
    return str(total + part)


@cleaned
def plain(text: str) -> str:
    """What was said, in small letters, with its numbers in figures: "two and a half metres" is "2.5 metres"."""
    t = text.lower().replace("’", "'").replace("−", "-").replace("ohm's", "ohms")
    t = re.sub(r"(?<=\d),(?=\d{3}\b)", "", t)
    t = pattern(r"(?<!\d)\.|\.(?!\d)|[!?\"“”;:()]").sub(" ", t)
    t = pattern(r"\bminus (?=\w)").sub("-", t)
    t = _SPOKEN.sub(_value, t)
    t = pattern(r"\b(\d+) point ((?:\d ?)+)").sub(lambda m: f"{m[1]}.{m[2].replace(' ', '')} ", t)
    t = pattern(r"\b(\d+) and (?:a|1) half\b").sub(lambda m: f"{int(m[1]) + 0.5:g}", t)
    t = pattern(rf"\b(?:a|1) ({UNIT}) and (?:a|1) half\b").sub(r"1.5 \1", t)
    t = pattern(rf"\b(\d+) ({UNIT}) and (?:a|1) half\b").sub(lambda m: f"{int(m[1]) + 0.5:g} {m[2]}", t)
    t = pattern(rf"\bhalf (?:of )?(?:an?|1) (?=(?:{UNIT})\b)").sub("0.5 ", t)
    t = pattern(rf"\b(?:a )?quarter of (?:an?|1) (?=(?:{UNIT})\b)").sub("0.25 ", t)
    t = pattern(rf"\ban? (?=(?:{UNIT})\b)").sub("1 ", t)
    return re.sub(r"\s+", " ", t.replace(",", " , ")).replace(" ,", ",").strip(" ,")


def heard(m: re.Match) -> tuple[str, float]:
    """(kind, value in SI) of a match of QUANTITY. The kind is "" for a bare number."""
    if m["n2"] is not None:
        return "", float(m["n2"])
    kind, size = _HEARD[m["u"]]
    v = float(m["n"]) * size
    return ("temperature", v + 273.15) if kind == "celsius" else (kind, v)


def nice(v: float) -> float:
    """The next round number from `v` up, for the end of an axis."""
    if v <= 0 or not math.isfinite(v):
        return 1.0
    p = 10.0 ** math.floor(math.log10(v))
    return next(k * p for k in (1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10) if k * p >= v * (1 - 1e-9))
