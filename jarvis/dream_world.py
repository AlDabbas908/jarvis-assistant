"""What a world of dream.py is made of, and the check that every one of them passes before it goes up. A model writes a world as JSON with its things in
lines of text; what comes out of read() is what hud/static/place.js draws. Nothing a model wrote is ever run.

A thing's line is a shape of solid_shapes.py, then a bar and its colour: "ball 0 5 0 size 3 2 3 | #4f7d3a rough .4", "box 0 2 3 size 1 1 .1 | #ffd98a glow .8".
"""
from __future__ import annotations

import json
import math
import re

from .dream_things import THINGS
from .solid_shapes import CantBuild, shape

LANDS = {"flat": "level, for cities and salt plains", "hills": "soft and rolling", "mountains": "sharp peaks round an open middle", "valley": "a long valley with a wall either side, along z",
         "dunes": "waves of sand", "canyon": "terraced walls either side of a winding floor, along z", "islands": "land that rises out of water: give water at level 0", "crater": "a rim all round",
         "seabed": "for under the sea: give no water", "floating": "islands in the air with nothing below: water may be clouds, far down"}
WATERS = ("water", "lava", "ice", "clouds")
AIRS = ("snow", "rain", "embers", "fireflies", "petals", "leaves", "bubbles", "dust", "sparks")
MOVES = {"still": "", "sway": "in the wind", "spin": "round where it stands", "bob": "up and down", "circle": "flies or swims round"}
ONS = ("land", "shore", "water", "air", "high", "steep")
MOST_THINGS, MOST_SPOTS, MOST_LINES, MOST_OF_ONE, MOST_AT = 22, 9, 26, 700, 60
EDGE = 480        # metres from the middle that anything may stand

# What the sky is at each time of day: a world may bring colours of its own.
SKIES = {
    "dawn": {"top": "#5a78b0", "low": "#ffc9a8", "sun": "#ffcf9e", "high": 9, "light": 0.95, "stars": 0.05, "clouds": 0.45, "size": 0.034},
    "day": {"top": "#2f6fc4", "low": "#bfdcf2", "sun": "#fff3dc", "high": 48, "light": 1.45, "stars": 0, "clouds": 0.4, "size": 0.03},
    "sunset": {"top": "#3b3f82", "low": "#ff9a5e", "sun": "#ffb066", "high": 7, "light": 1.05, "stars": 0.12, "clouds": 0.5, "size": 0.045},
    "dusk": {"top": "#1b2350", "low": "#b0668a", "sun": "#d58aa8", "high": 8, "light": 0.5, "stars": 0.6, "clouds": 0.35, "size": 0.03},
    "night": {"top": "#070c22", "low": "#1c2c52", "sun": "#b9cdf5", "high": 38, "light": 0.34, "stars": 1, "clouds": 0.12, "size": 0.045, "moon": True},
}


def _hex(v, name: str, may=False) -> str:
    v = str(v or "").strip().lower()
    if may and not v:
        return ""
    if re.fullmatch(r"#?[0-9a-f]{6}", v):
        return "#" + v.lstrip("#")
    if re.fullmatch(r"#[0-9a-f]{3}", v):
        return "#" + "".join(c * 2 for c in v[1:])
    raise CantBuild(f"{name} should be a colour such as #4f7d3a, not {v[:30]!r}")


def _num(v, low: float, high: float, name: str) -> float:
    try:
        v = float(v)
    except (TypeError, ValueError) as e:
        raise CantBuild(f"{name} should be a number") from e
    if not math.isfinite(v):
        raise CantBuild(f"{name} should be a number")
    return round(min(high, max(low, v)), 4)


_LOOK = re.compile(r"(?P<c>#?[0-9a-f]{3,6}|tint(?: #[0-9a-f]{6})?)?(?P<more>(?: ?(?:glow|rough) \d*\.?\d+)*)")


def _line(line: str, tint: str) -> dict:
    form, _, look = line.partition("|")
    m = _LOOK.fullmatch(re.sub(r"\s+", " ", look.strip().lower()))
    if not m:
        raise CantBuild(f"{look.strip()[:60]!r} after the bar should be a colour, then glow or rough with a number from 0 to 1")
    s = shape(form)
    if s["k"] == "cloud":
        s["n"] = min(s["n"], 260)
    s["c"] = tint if (m["c"] or "tint").startswith("tint") else _hex(m["c"], "a colour")
    for word, v in re.findall(r"(glow|rough) (\d*\.?\d+)", m["more"]):
        s[word] = min(1.0, float(v))
    return s


def shapes_of(like: str, lines: list[str], tint: str) -> tuple[list[dict], str]:
    """A thing's shapes, and how it moves by itself."""
    if lines:
        if len(lines) > MOST_LINES:
            raise CantBuild(f"a thing may have {MOST_LINES} shapes, not {len(lines)}")
        return [_line(x, tint or "#b9b2a6") for x in lines], "still"
    own, move, text = THINGS[like]
    return [_line(x, tint or own.split()[-1]) for x in text.strip().splitlines()], move


def _spread(v: dict, name: str, wide: float = EDGE) -> dict | None:
    n = int(_num(v.get("count", 0), 0, MOST_OF_ONE, f"count of {name}"))
    if not n:
        return None
    on = str(v.get("on") or "land").strip().lower()
    if on not in ONS:
        raise CantBuild(f"{name}: on should be one of {', '.join(ONS)}")
    small, big = sorted((_num(v.get("small", 1), 0.02, 60, "small"), _num(v.get("big", 1), 0.02, 60, "big")))
    low, high = sorted((_num(v.get("low", 0), -80, 300, "low"), _num(v.get("high", 0), -80, 300, "high")))
    return {"n": n, "x": _num(v.get("x", 0), -EDGE, EDGE, "x"), "z": _num(v.get("z", 0), -EDGE, EDGE, "z"), "r": _num(v.get("radius") or wide, 2, 560, "radius"), "on": on, "size": [small, big], "lift": [low, high]}


def thing(v: dict, wide: float = EDGE) -> dict:
    """One thing of a world, checked. wide: how far it is spread if that isn't said. Raises CantBuild."""
    name = re.sub(r"\s+", " ", str(v.get("name") or "")).strip()[:40]
    if not name:
        raise CantBuild("a thing has no name")
    like, lines = str(v.get("like") or "").strip().lower(), [str(x) for x in v.get("shapes") or [] if str(x).strip()]
    if not lines and like not in THINGS:
        raise CantBuild(f"{name}: like should be one of the ready things, or it needs shapes of its own" + (f" ({like!r} isn't one)" if like else ""))
    shapes, moves = shapes_of(like, lines, _hex(v.get("tint"), f"tint of {name}", may=True))
    move = str(v.get("move") or "").strip().lower() or moves
    if move not in MOVES:
        raise CantBuild(f"{name}: move should be one of {', '.join(MOVES)}")
    at = []
    for one in (v.get("at") or [])[:MOST_AT]:
        got = str(one).replace(",", " ").split() if isinstance(one, str) else list(one)
        if not 2 <= len(got) <= 5:
            raise CantBuild(f"{name}: each at is \"x z turn size lift\", not {str(one)[:40]!r}")
        x, z, turn, size, lift = [_num(q, -1000, 1000, f"at of {name}") for q in got] + [0, 1, 0][len(got) - 2:]
        far = math.hypot(x, z)
        if far > EDGE:
            x, z = round(x * EDGE / far, 2), round(z * EDGE / far, 2)
        at.append([x, z, turn, min(60, max(0.02, size)), min(400, max(-100, lift))])
    spread = _spread(v.get("spread") or {}, name, wide)
    if not at and not spread:
        raise CantBuild(f"{name} is nowhere: it needs at, or a spread with a count")
    on = str((v.get("spread") or {}).get("on") or "")
    out = {"name": name, "shapes": shapes, "at": at, "spread": spread, "move": move, "on": on if on in ("water", "air") else ""}
    if move == "circle":
        out["far"] = _num(v.get("far") or 40, 2, 300, "far")
    return out


def sky(v: dict) -> dict:
    time = str(v.get("time") or "day").strip().lower()
    if time not in SKIES:
        raise CantBuild(f"time should be one of {', '.join(SKIES)}")
    out = {"time": time, "way": _num(v.get("way", 200), -720, 720, "way"), "moon": False, "aurora": _num(v.get("aurora", 0), 0, 1, "aurora"), **SKIES[time]}
    for k in ("top", "low", "sun"):
        out[k] = _hex(v.get(k), k, may=True) or out[k]
    if v.get("clouds") not in (None, ""):
        out["clouds"] = _num(v["clouds"], 0, 1, "clouds")
    if time in ("dusk", "night") and v.get("stars") not in (None, ""):
        out["stars"] = _num(v["stars"], 0, 1, "stars")
    if out["moon"]:
        out["size"] = 0.045 * _num(v.get("moon_size") or 1, 0.4, 8, "moon_size")
    return out


def haze(v: dict, sky_: dict) -> dict:
    return {"colour": _hex(v.get("colour"), "colour of haze", may=True) or mixed(sky_["low"], sky_["top"], 0.25), "far": _num(v.get("far") or 420, 40, 620, "far")}


def mixed(a: str, b: str, t: float) -> str:
    return "#" + "".join(f"{round(int(a[i:i + 2], 16) * (1 - t) + int(b[i:i + 2], 16) * t):02x}" for i in (1, 3, 5))


def land(v: dict, seed: int) -> dict:
    form = str(v.get("form") or "hills").strip().lower()
    if form not in LANDS:
        raise CantBuild(f"form should be one of {', '.join(LANDS)}")
    return {"form": form, "high": _num(v.get("high") or 20, 0.5, 320, "high"), "rough": _num(v.get("rough", 0.4), 0, 6, "rough"), "seed": seed,
            "low": _hex(v.get("low"), "low of land"), "top": _hex(v.get("top") or v.get("low"), "top of land"), "steep": _hex(v.get("steep") or v.get("low"), "steep of land")}


def water(v: dict | None, dry: bool = False) -> dict | None:
    """dry: there is no ground for it to cover."""
    kind = str((v or {}).get("kind") or "").strip().lower()
    if not kind or kind == "none":
        return None
    if kind not in WATERS:
        raise CantBuild(f"kind of water should be one of {', '.join(WATERS)}, or empty")
    cover = 0 if dry else _num(v.get("cover") or 0, 0, 0.85, "cover")  # how much of the land is under it, and place.js works out how high that is
    return {"kind": kind, **({"cover": cover} if cover else {}), "level": _num(v.get("level", 0), -200, 200, "level"), "colour": _hex(v.get("colour"), "colour of water", may=True) or {"water": "#1f6f86", "lava": "#ff5a1c", "ice": "#a9d4e6", "clouds": "#ffffff"}[kind]}


def air(v: dict | None) -> dict | None:
    kind = str((v or {}).get("kind") or "").strip().lower()
    if not kind or kind == "none":
        return None
    if kind not in AIRS:
        raise CantBuild(f"kind of air should be one of {', '.join(AIRS)}, or empty")
    return {"kind": kind, "much": _num(v.get("much", 0.6) or 0.6, 0.05, 1, "much"), "colour": _hex(v.get("colour"), "colour of air", may=True)}


def reach(shapes: list[dict]) -> tuple[float, float]:
    """How wide a thing is from its middle, and how high."""
    from .solid_shapes import corners

    pts = [p for s in shapes for p in _copied(s, corners(s))]
    return max(math.hypot(p[0], p[2]) for p in pts), max(p[1] for p in pts)


def _copied(s: dict, pts: list) -> list:
    r = s.get("repeat")
    if not r or "by" not in r:
        return pts
    return pts + [[p[i] + r["by"][i] * (r["n"] - 1) for i in range(3)] for p in pts]


def spots(rows: list[dict], things: list[dict]) -> list[dict]:
    out, by = [], {t["name"].lower(): t for t in things}
    for v in rows[:MOST_SPOTS]:
        name, of = re.sub(r"\s+", " ", str(v.get("name") or "")).strip()[:40], by.get(str(v.get("thing") or "").strip().lower())
        if not name or name.lower() in [s["name"].lower() for s in out]:
            continue
        s = {"name": name, "text": str(v.get("text") or "").strip()[:240]}
        if of and of["at"] and of["move"] != "circle":
            x, z, _, size, lift = of["at"][0]
            wide, high = reach(of["shapes"])
            s.update(x=x, z=z, lift=lift, size=round(min(60, max(2, wide * size)), 2), high=round(min(90, max(1, high * size)), 2), thing=of["name"])
        elif v.get("x") is not None and v.get("z") is not None and not of:
            s.update(x=_num(v["x"], -EDGE, EDGE, "x of a spot"), z=_num(v["z"], -EDGE, EDGE, "z of a spot"), size=_num(v.get("size") or 12, 2, 80, "size of a spot"))
        elif of:  # flying about, or many of them: where they are is where it goes round
            a = of["at"][0] if of["at"] else [of["spread"]["x"], of["spread"]["z"], 0, 1, of["spread"]["lift"][0]]
            s.update(x=a[0], z=a[1], lift=a[4], size=20 if of["at"] else 26, thing=of["name"])
        else:
            raise CantBuild(f"the spot {name!r} needs the name of a thing, or x and z")
        out.append(s)
    return out


def world(got: dict, seed: int = 1) -> dict:
    """A whole world as the page takes it. Raises CantBuild, saying what is wrong for whoever wrote it."""
    s = sky(got["sky"])
    mist = haze(got.get("haze") or {}, s)
    things = [thing(t, min(EDGE, max(110, mist["far"] * 1.1))) for t in got.get("things") or []]  # none where they can't be seen
    if not 1 <= len(things) <= MOST_THINGS:
        raise CantBuild(f"a world needs 1 to {MOST_THINGS} things, not {len(things)}")
    names = [t["name"].lower() for t in things]
    if len(set(names)) != len(names):
        raise CantBuild("two things have the same name")
    start = [_num(q, -360, 360, "start") for q in (list(got.get("start") or []) + [0, 60, 0][len(got.get("start") or []):])[:3]]
    out = {"title": re.sub(r"\s+", " ", str(got.get("title") or "")).strip()[:60] or "A world", "sky": s, "haze": mist, "land": land(got["land"], seed),
           "water": water(got.get("water"), str(got["land"].get("form")).strip().lower() in ("floating", "seabed")), "air": air(got.get("air")), "things": things, "spots": spots(got.get("spots") or [], things), "move": "fly", "start": start}
    if out["water"] is None and out["land"]["form"] == "islands":
        out["water"] = water({"kind": "water"})
    return out


def read(raw: str) -> dict:
    """The JSON in a model's answer. Raises CantBuild."""
    try:
        got = json.loads(raw[raw.index("{"):raw.rindex("}") + 1])
    except ValueError as e:
        raise CantBuild("that isn't the JSON asked for") from e
    if not isinstance(got, dict):
        raise CantBuild("that isn't the JSON asked for")
    return got
