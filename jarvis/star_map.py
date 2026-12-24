"""The user's notes as a sky of stars, for the HUD: a cluster for each vault, a star for each note.

The notes an answer really came from light up (vault_answers.py says which). All of it is made from the search index
(vault_index.py), so no note is opened for it and nothing is written near them. A star's place comes from its path
alone, so the sky looks the same every day, and notes from one folder lie together.
"""
from __future__ import annotations

import math
import re
import threading
import zlib
from pathlib import PurePath

from .vault_index import Library, is_list

MOST_LINKS = 5  # lines drawn from one star; an overview that links to everything would hide the rest


def star_id(path: str) -> int:
    return zlib.crc32(path.encode("utf-8", "replace"))


def _spot(text: str) -> tuple[float, float]:
    """A place in a circle of radius 1 that is always the same for the same text."""
    n = zlib.crc32(f"star {text}".encode("utf-8", "replace"))
    turn, out = (n & 0xFFFF) / 0x10000 * math.tau, math.sqrt((n >> 16) / 0x10000)
    return math.cos(turn) * out, math.sin(turn) * out


def _cluster(name: str, files: list[tuple[str, int, str]]) -> dict:
    """files: (path, how many passages, the names it links to) of each note in one vault."""
    folders: dict[str, int] = {}
    where = [str(PurePath(path.replace("\\", "/")).parent) for path, _, _ in files]
    for f in where:
        folders[f] = folders.get(f, 0) + 1
    stars, named = [], {}
    for i, ((path, size, _), folder) in enumerate(zip(files, where)):
        wide = 0.3 + 0.7 * math.sqrt(folders[folder] / len(files))
        (fx, fy), (x, y) = _spot(folder), _spot(path)
        stars.append([star_id(path), round(fx * (1 - wide) + x * wide, 3), round(fy * (1 - wide) + y * wide, 3), min(9, round(2 * math.log2(1 + size)))])
        named.setdefault(PurePath(path.replace("\\", "/")).stem.lower(), i)
    links, count = set(), [0] * len(files)
    for i, (path, _, to) in enumerate(files):
        if is_list(PurePath(path.replace("\\", "/")).stem):
            continue
        for other in to.split("\n") if to else ():
            j = named.get(other)
            if j is None or j == i or is_list(other) or (min(i, j), max(i, j)) in links or max(count[i], count[j]) >= MOST_LINKS:
                continue
            links.add((min(i, j), max(i, j)))
            count[i] += 1
            count[j] += 1
    return {"name": name or "Your notes", "stars": stars, "links": sorted(links)}


class StarMap:
    def __init__(self, library: Library):
        self.library = library
        self._made, self._mark = {"vaults": []}, None
        self._lock = threading.Lock()

    def picture(self) -> dict:
        """{"vaults": [{name, stars: [[id, x, y, size]], links: [(star, star)]}]}, the fullest vault first. Made again only after the notes change."""
        with self._lock:
            mark = self.library.mark()
            if mark != self._mark:
                vaults: dict[str, list] = {}
                for path, vault, size, links in self.library.contents():
                    vaults.setdefault(vault, []).append((path, size, links))
                self._made = {"vaults": [_cluster(v, files) for v, files in sorted(vaults.items(), key=lambda kv: (-len(kv[1]), kv[0]))]}
                self._mark = mark
            return self._made


_NOTES = r"(?:(?:all|both) (?:of )?)?(?:my |the |your |our )?(?:school )?(?:notes|vaults?)"
_SKY = rf"(?:{_NOTES} (?:as|like) (?:a |the )?(?:stars?|star ?map|(?:night )?sky|constellations?|galaxy)|(?:my |the |your |a )?star ?map(?: of {_NOTES})?|(?:my|the|your) (?:note )?(?:stars|constellations)(?: of {_NOTES})?)"
SHOW = re.compile(rf"(?:show(?: me)?|let me see|bring (?:up|back)|open|put up|display|turn on) {_SKY}(?: again)?(?: (?:up )?on (?:the |my |your )?(?:screen|hud|display))?")
HIDE = re.compile(rf"(?:hide|close|dismiss|remove|put away|take down|turn off) {_SKY}")
