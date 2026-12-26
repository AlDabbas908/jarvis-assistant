"""One level, one snapshot. A change of mind can narrow it, never add files to it."""
from __future__ import annotations

import hashlib
import os
import re
import stat
import time
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, replace
from pathlib import Path

from . import downloads_fs as fs
from .files import TYPES, WRITING
from .storage import BIG_FILE

DAY, OLD = 86400, 90
JUST_NOW = 300  # seconds in which a file may still be being written
HASH_BYTES, HASH_FILES, HASH_SECONDS = 2 * 2**30, 4096, 8
KINDS = {
    "Documents": WRITING | {"epub", "tex", "mobi", "odg", "html", "htm", "log", "json", "xml"},
    "Pictures": TYPES["picture"] | {"avif", "heif", "raw", "dng", "psd", "ico"},
    "Videos": TYPES["video"] | {"mpeg", "mpg", "3gp", "flv", "mts"},
    "Music": TYPES["audio"] | {"opus", "aiff", "midi", "aif"},
    "Installers": {"exe", "msi", "msix", "msixbundle", "appx", "apk", "dmg", "pkg", "iso"},
    "Archives": TYPES["zip"] | {"tar", "gz", "tgz", "xz", "bz2", "zst", "cab"},
    "Other": set(),
}
ALIASES = {"Documents": ("Docs", "Document"), "Pictures": ("Photos", "Images", "Pics", "Picture"),
           "Videos": ("Movies", "Video"), "Music": ("Audio", "Songs"), "Installers": ("Setup", "Setups", "Installer"),
           "Archives": ("Zips", "Zip", "Zip Files", "Compressed", "Archive"), "Other": ("Misc", "Others")}
UNFINISHED = {".crdownload", ".part", ".partial", ".tmp", ".temp", ".!ut", ".!qb", ".download", ".opdownload",
              ".filepart", ".aria2", ".bc!", ".td", ".crswap", ".saving", ".incomplete"}
SHORTCUTS = {".lnk", ".url", ".website", ".desktop", ".alias", ".webloc", ".inetloc", ".appref-ms", ".fileloc"}
_COPY = re.compile(r"(?:^copy (?:of )?|[ _-]+copy\b|\s*[\[(]\d+[\])](?:$|\s)|[ _-]+duplicate\b)", re.I)


def _key(name):
    return unicodedata.normalize("NFC", name).casefold()


def _plainest(name):
    stem = Path(name).stem
    return bool(_COPY.search(stem)), len(stem), _key(name), name


@dataclass(frozen=True)
class Move:
    name: str
    mark: fs.Stamp
    kind: str
    folder: str
    to: str
    digest: str = ""


@dataclass(frozen=True)
class Plan:
    root: tuple
    folders: dict                  # actual name -> identity, or None if to be made
    moves: dict[str, Move]
    doubles: list[tuple[str, ...]]  # first of each stays
    old: list[str]
    left: list[tuple[str, str]]    # reason, name
    unchecked: set[str]
    held: list[str]                # also large and old, protected from the second bin question
    where: str = ""                # another folder than Downloads
    called: str = "Downloads"      # as it is said: "your desktop"

    def extras(self):
        return {name: group[0] for group in self.doubles for name in group[1:]}

    def narrow(self, only: bool, what: str) -> Plan:
        if what == "doubles":
            names = set(self.extras())
        elif what == "old":
            names = set(self.old)
        elif what in KINDS:
            names = {m.name for m in self.moves.values() if m.kind == what}
        else:
            names = {n for n in self.moves if Path(n).suffix.casefold() == "." + what}
        moves = {n: m for n, m in self.moves.items() if (n in names) == only}
        left = self.left + [("Left out as requested", n) for n in self.moves if n not in moves]
        groups = [tuple(n for n in g if n in moves) for g in self.doubles if g[0] in moves]
        return replace(self, moves=moves, doubles=[g for g in groups if len(g) > 1], old=[n for n in self.old if n in moves],
                       left=left, unchecked=self.unchecked.intersection(moves), held=[n for n in self.held if n in moves])


def _reason(path, st, now, settled=DAY):
    name, ext = path.name.casefold(), path.suffix.casefold()
    reason = fs.protected(name, st)
    if reason:
        return reason
    if name in ("desktop.ini", "thumbs.db", "ehthumbs.db"):
        return "Hidden or system files"
    if name.startswith(("~", "unconfirmed ")) or ext in UNFINISHED or name.endswith("~"):
        return "Unfinished downloads"
    if ext in SHORTCUTS:
        return "Shortcuts"
    if stat.S_ISDIR(st.st_mode):
        return "Existing folders"
    if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
        return "Links or special files"
    if now - st.st_mtime < settled:
        return "Changed in the last 24 hours" if settled == DAY else "Changed just now"
    return ""


def _destinations(entries):
    places = {}
    for kind, aliases in ALIASES.items():
        for name in (kind, *aliases):
            if _key(name) in entries and entries[_key(name)][1]:
                places[kind] = entries[_key(name)]
                break
        else:
            places[kind] = entries.get(_key(kind), (kind, None))
    return places


def _numbered(name, number):
    """Leave room for the number on either filesystem, without cutting through a character."""
    stem, ext = os.path.splitext(name)
    suffix = f" ({number}){ext}"
    if not stem or len(ext) > 64:
        stem, suffix = name, f" ({number})"
    while stem and (len((stem + suffix).encode("utf-16-le")) > 510 or len(os.fsencode(stem + suffix)) > 255):
        stem = stem[:-1]
    return stem + suffix


def _target(root, folder, key, name, taken):
    for i in range(1, 10002):
        target = name if i == 1 else _numbered(name, i)
        folded = _key(target)
        if folded in taken:
            continue
        if key:
            # Probe just this name. Never list an existing destination.
            if fs.directory(root / folder) != key:
                raise OSError("folder changed")
            try:
                fs.child(root / folder, target).lstat()
                continue
            except FileNotFoundError:
                pass
        taken.add(folded)
        return target
    raise OSError("no free name")


def digest(path, mark, until):
    """Only called for a possible double. Check both the handle and the name around the read."""
    if fs.stamp(path) != mark:
        raise OSError("file changed")
    result = hashlib.sha256()
    with open(path, "rb", buffering=0, opener=fs.read_fd) as stream:
        if not mark.same_file(fs.stamp(path, os.fstat(stream.fileno()))):
            raise OSError("file changed")
        left = mark.size
        while left:
            if time.monotonic() >= until:
                raise TimeoutError()
            block = stream.read(min(1024 * 1024, left))
            if not block:
                raise OSError("file changed")
            left -= len(block)
            result.update(block)
    if fs.stamp(path) != mark:
        raise OSError("file changed")
    return result.hexdigest()


def _compare(root, moves, left, seconds):
    sizes, matches, unchecked = defaultdict(list), defaultdict(list), set()
    for m in moves.values():
        sizes[m.mark.size].append(m)
    until, budget, files = time.monotonic() + seconds, HASH_BYTES, HASH_FILES
    for size in sorted(sizes):
        group = sizes[size]
        if len(group) < 2:
            continue
        if size * len(group) > budget or len(group) > files:
            unchecked.update(m.name for m in group)
            continue
        for m in group:
            if time.monotonic() >= until:
                unchecked.update(g.name for g in group)
                break
            budget -= size
            files -= 1
            try:
                value = digest(root / m.name, m.mark, until)
            except TimeoutError:
                unchecked.update(g.name for g in group)
                break
            except OSError:
                left.append(("Changed or unreadable", m.name))
                del moves[m.name]
            else:
                moves[m.name] = replace(m, digest=value)
                matches[size, value].append(m.name)
    groups = [tuple(sorted(g, key=_plainest)) for g in matches.values() if len(g) > 1]
    return groups, unchecked


def within(called: str) -> str:
    return f"{'on' if called.endswith('desktop') else 'in'} {called}"


def plan(where: str = "", called: str = "Downloads", seconds: float | None = None) -> Plan:
    """seconds: how long it may spend looking for doubles. where: another folder to tidy. There a file made today is as much in the way as the others, and nothing is still coming down."""
    root, now, settled = Path(where) if where else fs.downloads(), time.time(), JUST_NOW if where else DAY
    key = fs.directory(root)
    entries, candidates, left = {}, [], []
    with fs.guard(root, key), os.scandir(root) as listing:
        for entry in listing:
            path, name = Path(entry.path), entry.name
            entries[_key(name)] = (name, False)
            try:
                st = path.lstat()  # DirEntry.stat can lack file IDs on Windows
                reason = _reason(path, st, now, settled)
                if reason:
                    left.append((reason, name))
                    if reason == "Existing folders" and st.st_dev == key[0]:
                        entries[_key(name)] = (name, fs.directory(path))
                    continue
                mark = fs.stamp(path, st)
                fs.available(path)
            except OSError:
                left.append(("In use, gone or inaccessible", name))
                continue
            candidates.append((name, mark))
        places, taken, folders, moves = _destinations(entries), defaultdict(set), {}, {}
        for name, mark in sorted(candidates, key=lambda pair: (_key(pair[0]), pair[0])):
            ext = Path(name).suffix[1:].casefold()
            kind = next((k for k, exts in KINDS.items() if ext in exts), "Other")
            folder, identity = places[kind]
            if identity is False or mark.device != key[0]:
                left.append(("No safe destination", name))
                continue
            try:
                target = _target(root, folder, identity, name, taken[folder])
            except OSError:
                left.append(("No safe destination", name))
                continue
            folders[folder] = identity
            moves[name] = Move(name, mark, kind, folder, target)
        groups, unchecked = _compare(root, moves, left, HASH_SECONDS if seconds is None else seconds)
    protected = {n for g in groups for n in g} | unchecked
    large = [n for n, m in moves.items() if m.mark.size >= BIG_FILE and now - m.mark.modified / 1e9 >= OLD * DAY]
    large.sort(key=lambda n: -moves[n].mark.size)
    return Plan(key, folders, moves, groups, [n for n in large if n not in protected], left, unchecked, [n for n in large if n in protected], where, called)
