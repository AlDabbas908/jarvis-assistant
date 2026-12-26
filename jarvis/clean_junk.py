"""What a clean slate (clean_slate.py) counts as junk, and the loose files it puts away.

Junk is only what nobody misses, in the Downloads folder and on the Desktop themselves, never in a folder in them: extra copies of a file
whose first copy stays, downloads that broke off a while ago, and installers that have been lying there for a month. All of it goes to the
bin and nothing past it. Temporary files are left to Windows: a program may still want them, and from the bin they would free no space.
"""
from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import downloads_fs as fs
from . import downloads_plan as dp
from .actions.pc import ActionError
from .file_moves import _to_bin, carry, may, usual
from .other_computer import _free

DAY = 86400
BROKEN_OFF, OLD_INSTALLER = 14, 30  # days
_BROKEN = {".crdownload", ".part", ".partial", ".opdownload"}
_INSTALLERS = {".msi", ".msix", ".msixbundle", ".appx", ".dmg", ".pkg"}
_SETUP = re.compile(r"(?:^|[^a-z])(?:setup|install(?:er)?)(?:[^a-z]|$)|(?:setup|installer)$", re.I)  # a program that needs no installing may be the only copy


@dataclass(frozen=True)
class Junk:
    path: Path
    mark: fs.Stamp
    why: str
    keeper: Path | None = None        # of a copy: the one that stays, and must still be there
    kept: fs.Stamp | None = None


@dataclass
class Loose:
    """The loose files on the Desktop, each with the folder there it goes in."""
    files: list[tuple[Path, fs.Stamp, str]] = field(default_factory=list)


def _installer(p: Path) -> bool:
    ext = p.suffix.casefold()
    return ext in _INSTALLERS or ext == ".exe" and bool(_SETUP.search(p.stem))


def look(seconds: float = 2.0) -> tuple[list[Junk], Loose]:
    """What there is of both. seconds: how long it may spend comparing files, in each of the two folders."""
    junk, loose, now = [], Loose(), time.time()
    desktop = usual("desktop")
    for folder, called in ((fs.downloads(), "Downloads"), (desktop, "your desktop")):
        if folder is None or not folder.is_dir():
            continue
        try:
            plan = dp.plan("" if called == "Downloads" else str(folder), called, seconds)  # in Downloads, what came today isn't looked at
        except OSError:
            continue  # not an ordinary folder, or not to be read
        found = {}
        for name, first in plan.extras().items():
            found[name] = Junk(folder / name, plan.moves[name].mark, f"a copy of {first}", folder / first, plan.moves[first].mark)
        for name, m in plan.moves.items():
            days = (now - m.mark.modified / 1e9) / DAY
            if name not in found and called == "Downloads" and days >= OLD_INSTALLER and _installer(Path(name)):
                found[name] = Junk(folder / name, m.mark, f"an installer from {int(days)} days ago")
        for why, name in plan.left:
            if why != "Unfinished downloads" or Path(name).suffix.casefold() not in _BROKEN:
                continue
            try:
                mark = fs.stamp(folder / name)
                fs.available(folder / name)
            except OSError:
                continue
            if now - mark.modified / 1e9 >= BROKEN_OFF * DAY:
                found[name] = Junk(folder / name, mark, "a download that broke off")
        junk += [j for j in found.values() if _allowed(j.path, "delete")]
        if folder == desktop and not _a_project(folder):
            loose.files = [(folder / n, m.mark, m.folder) for n, m in plan.moves.items() if n not in found and _allowed(folder / n)]
    return junk, loose


def _allowed(p: Path, doing: str = "move") -> bool:
    try:
        may(p, doing)
        return True
    except ActionError:
        return False


def _a_project(folder: Path) -> bool:
    try:
        return any(n.lower() in {".git", ".obsidian", "package.json", "pyproject.toml"} or n.endswith((".sln", ".xcodeproj")) for n in os.listdir(folder))
    except OSError:
        return True


def clear(junk: list[Junk], stop=lambda: False) -> tuple[list[list[str]], int, list[Path]]:
    """Into the bin. ([[where it is now, where it was], ...], how many are in the bin at a place that can't be told, what is still there)"""
    moves, lost, left = [], 0, []
    for j in junk:
        if stop():
            break
        try:
            if fs.stamp(j.path) != j.mark or j.keeper and fs.stamp(j.keeper) != j.kept:
                raise OSError("it has changed since the question")
            now = _to_bin(j.path)
        except OSError as e:
            print(f"(clean slate: a file stayed: {e.__class__.__name__})")
            left.append(j.path)
            continue
        if now is None:
            lost += 1
        else:
            moves.append([str(now), str(j.path)])
    return moves, lost, left


def put_away(loose: Loose, stop=lambda: False) -> tuple[list[list[str]], list[str], list[Path]]:
    """Into their folders. ([[where it is now, where it was], ...], the folders made, what is still there)"""
    moves, made, left = [], [], []
    for p, mark, kind in loose.files:
        if stop():
            break
        folder = p.parent / kind
        try:
            if fs.stamp(p) != mark:
                raise OSError("it has changed since the question")
            if not folder.exists():
                folder.mkdir()
                made.append(str(folder))
            fs.directory(folder)
            to = _free(folder, p.name)
            carry(p, to)
            moves.append([str(to), str(p)])
        except Exception as e:  # Across too: nothing is copied to another disk here
            print(f"(clean slate: a file stayed: {e.__class__.__name__})")
            left.append(p)
    for f in [f for f in made if not any(Path(now).parent == Path(f) for now, _ in moves)]:
        try:
            Path(f).rmdir()
            made.remove(f)
        except OSError:
            pass
    return moves, made, left
