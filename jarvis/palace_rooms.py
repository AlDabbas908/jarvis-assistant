"""The rooms of a memory palace (palace.py): where the walls, the doors and the things stand, and how one walks from each to the next.

Two things to a room, each against a wall with no door in it, so that every one of them has a place of its own that is easy to tell from the
others. The way through turns a corner in nearly every room, for the same reason. Sizes are in metres: x to the right, y up, and the
front door faces +z. What comes out is a place to walk about in, as hud/static/place.js draws one.
"""
from __future__ import annotations

import math

from .solid_shapes import AXES, corners

ROOM, HIGH, WALL = 9.0, 4.0, 0.14     # across, up, and how thick a room's own wall is
DOOR, DOOR_HIGH = 2.4, 2.9
EYES = 1.68
BIG = 2.5                             # how large a thing stands there
PLINTH = 0.45
BACK = 2.1                            # from the wall to the middle of a thing
STAND = 1.5                           # and how far on the other side of the middle of the room one stops to look
ASIDE = 3.2                           # or this far towards the door one came in by, when a thing stands on that other side
OUTSIDE = 6.5                         # from the front door to where one starts
WAYS = {"n": (0, -1), "e": (1, 0), "s": (0, 1), "w": (-1, 0)}
OTHER = {"n": "s", "s": "n", "e": "w", "w": "e"}
PATH = "nenwnenwnenw"                 # the way out of each room: it never comes back on itself
COLOURS = ("#3d5a80", "#8a4f3d", "#4b6b4a", "#6d4b7a", "#8a7440", "#3f7078")
GOLD, STONE = "#ffbf5e", "#2c2a33"
# Night over open roofs, and the same light in every room. The floors are the rooms' own, so no land is drawn.
SKY = {"inside": True, "ambient": 0.8, "light": 0, "stars": 0, "clouds": 0, "aurora": 0, "way": 0, "high": 50, "size": 0.03, "top": "#0d1020", "low": "#1a1626", "sun": "#ffe2b0"}
HAZE = {"colour": "#0b0c16", "far": 420}
LAND = {"form": "none", "high": 1, "rough": 0, "seed": 1, "low": "#14141c", "top": "#14141c", "steep": "#14141c"}


def rooms_for(things: int) -> int:
    return max(1, things // 2)


def shares(things: int) -> list[int]:
    """How many things each room has. An odd one goes to the last room, which has a wall more."""
    n = rooms_for(things)
    return [2] * (n - 1) + [things - 2 * (n - 1)]


def _box(x, y, z, w, h, d, colour, glow=0.0) -> dict:
    return {"k": "box", "at": [round(v, 3) for v in (x, y, z)], "size": [round(v, 3) for v in (w, h, d)], "turn": [0, 0, 0], "c": colour, "glow": glow}


def _lathe(x, y, z, points, colour, glow=0.0) -> dict:
    return {"k": "lathe", "a": AXES["y"], "at": [round(v, 3) for v in (x, y, z)], "p": points, "smooth": False, "c": colour, "glow": glow}


def _wall(cx, cz, side, door: bool, colour) -> list[dict]:
    """One wall of a room, just inside its edge, with a line of light along the top and round a doorway."""
    dx, dz = WAYS[side]
    mx, mz = cx + dx * (ROOM / 2 - WALL / 2), cz + dz * (ROOM / 2 - WALL / 2)

    def piece(along, y, long, high, c, glow=0.0, thick=WALL, into=0.0):
        return _box(mx + dz * along - dx * into, y, mz + dx * along - dz * into, long if dz else thick, high, thick if dz else long, c, glow)
    trim = piece(0, HIGH + 0.05, ROOM, 0.1, GOLD, 0.35, WALL + 0.06)
    if not door:
        return [piece(0, HIGH / 2, ROOM, HIGH, colour), trim]
    side_long = (ROOM - DOOR) / 2
    return [*(piece(s * (DOOR + side_long) / 2, HIGH / 2, side_long, HIGH, colour) for s in (-1, 1)), piece(0, (HIGH + DOOR_HIGH) / 2, DOOR, HIGH - DOOR_HIGH, colour), trim,
            *(piece(s * (DOOR / 2 - 0.05), DOOR_HIGH / 2, 0.1, DOOR_HIGH, GOLD, 0.35, WALL + 0.1) for s in (-1, 1)), piece(0, DOOR_HIGH - 0.05, DOOR, 0.1, GOLD, 0.35, WALL + 0.1)]


def _barrier(cx, cz, side, door: bool) -> list[list[float]]:
    """The same wall as lines on the floor that can't be crossed."""
    dx, dz = WAYS[side]
    mx, mz = cx + dx * ROOM / 2, cz + dz * ROOM / 2
    ends = [(-ROOM / 2, -DOOR / 2), (DOOR / 2, ROOM / 2)] if door else [(-ROOM / 2, ROOM / 2)]
    return [[round(v, 3) for v in (mx + abs(dz) * a, mz + abs(dx) * a, mx + abs(dz) * b, mz + abs(dx) * b)] for a, b in ends]


def fitted(shapes: list[dict]) -> tuple[float, float, float]:
    """(how much larger to make a thing, how far to lift it so that it stands on the floor, how high it is then)."""
    points = [p for s in shapes for p in corners(s)]
    low, high = [min(p[i] for p in points) for i in range(3)], [max(p[i] for p in points) for i in range(3)]
    size = BIG / max(1e-6, *(b - a for a, b in zip(low, high)))
    return size, -low[1] * size, (high[1] - low[1]) * size


def lay_out(rooms: list[dict], things: list[dict]) -> dict:
    """The place. rooms: {name, colour} each. things: {name, shapes (as solid_shapes.shape gives them, with their colours)}, in the order of the walk."""
    counts, solid, walls, out, spots = shares(len(things)), [], [], [], []
    x = z = 0.0
    came, before, k = "s", None, 0
    for i, count in enumerate(counts):
        room = rooms[i] if i < len(rooms) else {}
        colour = room.get("colour") or COLOURS[i % len(COLOURS)]
        leaves = PATH[i] if i < len(counts) - 1 else ""
        for side in "nesw":
            solid += _wall(x, z, side, side in (came, leaves), colour)
            walls += _barrier(x, z, side, side in (came, leaves))
        solid.append(_box(x, -0.06, z, ROOM, 0.12, ROOM, STONE))
        solid.append({"k": "ring", "a": AXES["y"], "at": [x, 0.01, z], "r": 1.3, "thick": 0.03, "c": GOLD, "glow": 0.2})
        for sx in (-1, 1):
            for sz in (-1, 1):
                solid.append(_lathe(x + sx * (ROOM / 2 - 0.55), 0, z + sz * (ROOM / 2 - 0.55), [[0, 0.32], [0.25, 0.32], [0.3, 0.2], [3.2, 0.17], [3.3, 0.32], [3.5, 0.32]], colour))
                solid.append({"k": "ball", "at": [round(x + sx * (ROOM / 2 - 0.55), 3), 3.68, round(z + sz * (ROOM / 2 - 0.55), 3)], "size": [0.17, 0.17, 0.17], "c": GOLD, "glow": 1.0})
        door = [round(x + WAYS[came][0] * ROOM / 2, 3), round(z + WAYS[came][1] * ROOM / 2, 3)]
        free = [s for s in "wnes" if s not in (came, leaves)]
        # Going round from the door one came in by, so that the way through is never crossed twice.
        order = "nesw"
        free.sort(key=lambda s: (order.index(s) - order.index(came)) % 4)
        for j in range(count):
            thing, side = things[k], free[j]
            dx, dz = WAYS[side]
            tx, tz = x + dx * (ROOM / 2 - BACK), z + dz * (ROOM / 2 - BACK)
            if OTHER[side] in free[:count]:
                px, pz = x + WAYS[came][0] * ASIDE, z + WAYS[came][1] * ASIDE
            else:
                px, pz = x - dx * STAND, z - dz * STAND
            size, lift, high = fitted(thing["shapes"])
            solid.append(_lathe(tx, 0, tz, [[0, 1.45], [0.16, 1.45], [0.18, 1.2], [PLINTH, 1.2]], "#4a4753"))
            solid.append({"k": "ring", "a": AXES["y"], "at": [round(tx, 3), 0.17, round(tz, 3)], "r": 1.42, "thick": 0.025, "c": GOLD, "glow": 0.35})
            name = f"thing {k + 1}"
            # A thing is made to face +z, so it is turned to look at whoever stops before it.
            out.append({"name": name, "shapes": thing["shapes"], "at": [[round(tx, 3), round(tz, 3), round(math.degrees(math.atan2(px - tx, pz - tz)), 1), round(size, 4), round(lift + PLINTH, 4)]]})
            spots.append({"name": thing["name"], "at": [round(px, 3), EYES, round(pz, 3)], "look": [round(tx, 3), round(PLINTH + max(0.5, high * 0.5), 3), round(tz, 3)],
                          "over": [round(tx, 3), round(PLINTH + high + 0.35, 3), round(tz, 3)], "via": [] if j else [before, door] if before else [door], "thing": name, "room": room.get("name", "")})
            k += 1
        before = [round(x, 3), round(z, 3)]
        if leaves:
            x, z, came = x + WAYS[leaves][0] * ROOM, z + WAYS[leaves][1] * ROOM, OTHER[leaves]
    solid += [_box(0, -0.2, 0, 160, 0.1, 160, "#14141c"), _box(0, -0.04, ROOM / 2 + 4, 2.6, 0.08, 8, "#3a3743")]
    for s in (-1, 1):  # lamps along the path to the door
        for d in (2, 5):
            solid += [_lathe(s * 1.9, 0, ROOM / 2 + d, [[0, 0.12], [0.1, 0.05], [1.5, 0.05]], "#4a4753"), {"k": "ball", "at": [s * 1.9, 1.62, ROOM / 2 + d], "size": [0.14, 0.14, 0.14], "c": GOLD, "glow": 1.0}]
    still = {"spread": None, "on": "", "move": "still"}
    return {"sky": SKY, "haze": HAZE, "land": LAND, "water": None, "air": None, "things": [{**x, **still} for x in ({"name": "palace", "shapes": solid, "at": [[0, 0, 0, 1, 0]]}, *out)],
            "walls": walls, "spots": spots, "start": [0.0, ROOM / 2 + OUTSIDE, 0], "move": "walk"}
