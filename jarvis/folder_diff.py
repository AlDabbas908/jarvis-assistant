"""Read a pair of local trees. Names locate candidates, bytes decide equality, dates only order different copies."""
from __future__ import annotations

import os
import stat
import sys
import unicodedata
from collections import defaultdict, deque
from dataclasses import dataclass, field
from pathlib import Path

from . import downloads_fs as fs, version_fs


def drive_root(path):
    return sys.platform == "win32" and path.is_absolute() and path == path.parent


def folder_key(path):
    # Windows sometimes marks the root of a USB disk hidden/system. Still reject links and placeholders.
    version_fs.parents(path)
    if sys.platform == "darwin" and hasattr(os, "ST_LOCAL") and not os.statvfs(path).f_flag & os.ST_LOCAL:
        raise OSError("network drive")
    return fs.directory(path, trash=drive_root(path))


def _key(name):
    return unicodedata.normalize("NFC", name).casefold()


def _newer(a, b):
    # FAT's two-second ticks and a local clock crossing daylight saving, possibly both.
    delta = (a.modified - b.modified) / 1e9
    if abs(delta) <= 2 or abs(abs(delta) - 3600) <= 2:
        return None
    return 0 if delta > 0 else 1


@dataclass
class File:
    path: Path
    mark: fs.Stamp
    digest: str = ""


@dataclass
class Tree:
    root: Path
    dirs: dict[str, tuple[Path, tuple]] = field(default_factory=dict)
    files: dict[str, File] = field(default_factory=dict)
    cloud: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    blocked: set[str] = field(default_factory=set)

    def name(self, path):
        return path.relative_to(self.root).as_posix()

    def check(self, folder):
        if folder_key(folder) != self.dirs[_key(self.name(folder))][1]:
            raise OSError("folder changed")

    def scan(self, tick):
        root_key = folder_key(self.root)
        self.dirs["."] = self.root, root_key
        todo = [self.root]
        while todo:
            folder = todo.pop()
            tick()
            self.check(folder)
            try:
                entries = os.scandir(folder)
            except PermissionError:
                if folder == self.root:
                    raise
                self.blocked.add(_key(self.name(folder)))
                self.skipped.append(self.name(folder))
                continue
            with entries:
                for entry in entries:
                    tick("found")
                    path = Path(entry.path)
                    name = self.name(path)
                    key = _key(name)
                    try:
                        # DirEntry.stat on Windows can omit the disk and file numbers.
                        st = path.lstat()
                        why = fs.protected(path.name, st)
                        if why == "Only in the cloud":
                            self.cloud.append(name)
                            self.blocked.add(key)
                            if key.endswith(".icloud"):  # legacy .Letter.docx.icloud stands for Letter.docx
                                self.blocked.add(_key(self.name(path.with_name(path.name[:-7].lstrip(".") or "_"))))
                            continue
                        if why or st.st_dev != root_key[0] or key in self.dirs or key in self.files:
                            raise OSError
                        if stat.S_ISDIR(st.st_mode):
                            self.dirs[key] = path, fs.directory(path)
                            todo.append(path)
                        else:
                            self.files[key] = File(path, fs.stamp(path, st))
                    except OSError:
                        self.blocked.add(key)
                        self.skipped.append(name)
            self.check(folder)

    def obstructed(self, name):
        """A skipped subtree isn't an empty one. A file can't also be a destination folder."""
        if name in self.dirs or name in self.blocked:
            return True
        while "/" in name:
            name = name.rsplit("/", 1)[0]
            if name in self.blocked or name in self.files:
                return True
        return False

    def destination(self, source, file):
        # Keep the spelling on this disk for existing ancestors.
        rel = file.path.relative_to(source.root)
        parent = rel.parent
        while _key(parent.as_posix()) not in self.dirs:
            parent = parent.parent
        return self.dirs[_key(parent.as_posix())][0] / rel.relative_to(parent)


@dataclass
class Difference:
    trees: tuple[Tree, Tree]
    only: tuple[list, list] = field(default_factory=lambda: ([], []))
    newer: tuple[list, list] = field(default_factory=lambda: ([], []))
    uncertain: list = field(default_factory=list)
    renamed: list = field(default_factory=list)
    already: tuple[set, set] = field(default_factory=lambda: (set(), set()))
    same: int = 0


def compare(here, there, tick=lambda *a: None):
    a, b = Tree(here), Tree(there)
    if here.is_relative_to(there) or there.is_relative_to(here) or folder_key(here) == folder_key(there):
        raise ValueError("choose separate folders")
    result = Difference((a, b))
    for tree in result.trees:
        tree.scan(tick)

    # No reason to read a large file whose size occurs nowhere on the other disk.
    sizes = {f.mark.size for f in a.files.values()} & {f.mark.size for f in b.files.values()}
    tick("total", sum(f.mark.size for t in result.trees for f in t.files.values() if f.mark.size in sizes))
    for tree in result.trees:
        for key, f in tree.files.items():
            tick()
            if f.mark.size in sizes:
                try:
                    tick("checking", f.mark.size)
                    f.digest = version_fs.digest(f.path, f.mark, check=lambda: tick("reading"))
                except (OSError, version_fs.Unsafe):
                    tree.blocked.add(key)
                    tree.skipped.append(tree.name(f.path))
                tick("read", f.mark.size)
        tree.check(tree.root)

    # First reserve matching paths. A second copy under a different name can't hide a conflict.
    unmatched = [], []
    for name in sorted(a.files.keys() | b.files.keys()):
        tick()
        left, right = a.files.get(name), b.files.get(name)
        if a.obstructed(name) or b.obstructed(name):
            for tree, f in ((a, left), (b, right)):
                if f and name not in tree.blocked:
                    tree.skipped.append(tree.name(f.path))
        elif left and right:
            if left.digest and left.digest == right.digest:
                result.same += 1
            elif (which := _newer(left.mark, right.mark)) is None:
                result.uncertain.append(name)
            else:
                result.newer[which].append(name)
        else:
            unmatched[int(left is None)].append(name)

    # A newer file already copied beside the old one is still newer at the original path.
    # Show both facts, but never offer to copy it again (in either direction).
    def renamed(i, candidates, other):
        """Pair equal contents once each. Two copies on one side and one on the other leave one extra."""
        here, there = result.trees[i], result.trees[1 - i]
        available = defaultdict(deque)
        for key in other:
            if digest := there.files[key].digest:
                available[digest].append(key)
        found, used = set(), set()
        for key in candidates:
            tick()
            if matches := available.get(here.files[key].digest):
                second = matches.popleft()
                result.renamed.append((second, key) if i else (key, second))
                found.add(key)
                used.add(second)
        other[:] = [key for key in other if key not in used]
        return found

    paired = renamed(0, *unmatched)
    result.only[0].extend(n for n in unmatched[0] if n not in paired)
    result.only[1].extend(unmatched[1])
    for i in (0, 1):
        result.already[i].update(renamed(i, result.newer[i], result.only[1 - i]))
    return result
