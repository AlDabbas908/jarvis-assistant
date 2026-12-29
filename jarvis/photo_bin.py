"""The reviewed files, their keepers and the durable undo ticket. No permanent-delete path."""
from __future__ import annotations

from collections import defaultdict
from contextlib import ExitStack
from pathlib import Path
import time

from . import downloads_bin as bin, downloads_fs as fs, downloads_moves as moves, downloads_plan, photo_scan as scan, version_fs
from .deeds import KEEP
from .downloads_log import Journal


def identity(photo):
    return photo.mark.device, photo.mark.inode


class Review:
    """Selection belongs to files, never to positions on a page. A keeper wins everywhere."""
    def __init__(self, groups, *, doubles=True, issues=True):
        self.all_groups = tuple(groups)
        self.groups = tuple(g for g in self.all_groups if (doubles if g.best else issues))
        self.protected = {identity(g.best) for g in self.all_groups if g.best}
        self.leave = set()
        self.selected = set()
        self.at = self.offset = 0

    def kept(self, photo):
        return identity(photo) in self.protected or identity(photo) in self.leave

    def keep(self, photos):
        for p in photos:
            key = identity(p)
            self.leave.add(key)
            self.selected.discard(key)

    def tick(self, photo, on):
        key = identity(photo)
        if not on:
            self.selected.discard(key)
        elif not self.kept(photo):
            self.selected.add(key)

    def doubles(self, skip_blurry):
        self.selected.clear()
        for g in self.groups:
            if g.best:
                for p in g.photos:
                    if not skip_blurry or not p.info.problem:
                        self.tick(p, True)

    def approved(self):
        """Rebuild from the scan, including ALL sets a file belongs to. Never trust UI flags."""
        best = {identity(g.best) for g in self.all_groups if g.best}
        allowed = self.selected - best - self.leave
        files, keepers = {}, defaultdict(set)
        for group in self.all_groups:
            for p in group.photos:
                key = identity(p)
                if key in allowed:
                    files[key] = p
                    if group.best:
                        keepers[key].add(group.best)
        return tuple((p, tuple(keepers[key])) for key, p in files.items())


def _unchanged(p):
    return scan.folder(p.path.parent) == p.parent and fs.stamp(p.path) == p.mark


def _move(photo, keepers, protected, proved, paired):
    """Check contents under guarded parents and check identities again inside the Shell veto."""
    related = (*keepers, photo)

    def safe():
        return identity(photo) not in protected and all(_unchanged(p) for p in related)

    if not safe():
        raise OSError("changed since review")
    parent = photo.path.parent
    trash = bin.location(parent)
    if (trash.exists() and fs.directory(trash, trash=True)[0] != photo.mark.device
            or not trash.exists() and trash.parent.stat().st_dev != photo.mark.device):
        raise OSError("bin on another device")
    with ExitStack() as stack:
        for path, key in {(p.path.parent, p.parent) for p in related}:
            stack.enter_context(fs.guard(path, key))
        if parent not in paired:
            paired[parent] = scan.companions(parent, lambda: None)
        if scan.family(photo.path) in paired[parent]:
            raise OSError("now part of a pair")
        for p in related:
            if p not in proved:
                if downloads_plan.digest(p.path, p.mark, time.monotonic() + 60) != p.info.digest:
                    raise OSError("changed contents")
                if p is not photo:
                    proved.add(p)
            fs.available(p.path)
        if not safe():
            raise OSError("changed during check")
        return bin.recycle(photo.path, safe)


def recycle(directory, ticket, at, review, approved):
    # An immutable snapshot of exactly what the user heard. Recompute independently at execution.
    if not approved or approved != review.approved():
        raise OSError("selection changed")
    protected = {identity(g.best) for g in review.all_groups if g.best} | review.leave
    files = {str(i): dict(parent=str(p.path.parent), key=p.parent, name=p.path.name, mark=p.mark, trash=None)
             for i, (p, _) in enumerate(approved)}
    data = {"files": files, "made": []}
    log = Journal(scan.database(directory), ticket)
    log.begin(at.isoformat(), (at - KEEP).isoformat(), data)
    proved, paired = set(), {}
    result = moves.Result()
    for i, (p, keepers) in enumerate(approved):
        key = str(i)
        row = files[key]
        try:
            path = _move(p, keepers, protected, proved, paired)
            # None means the Shell recycled it without returning a physical name.
            if path is not None:
                if path.parent != bin.location(p.path.parent):
                    raise OSError("unknown bin")
                mark = fs.stamp(path)
                if not mark.same_file(p.mark):
                    raise OSError("unexpected file in bin")
                row.update(trash=path.name, after=mark)
            result.done.append(key)
        except (OSError, version_fs.Unsafe):
            result.left.append(key)
            try:
                if scan.folder(p.path.parent) == p.parent and p.path.lstat():
                    del files[key]
            except (OSError, version_fs.Unsafe):
                pass  # If the Shell already moved it, undo can recover by file ID.
    moves._keep(log, data, result)
    return result


def restore(directory, ticket):
    log = Journal(scan.database(directory), ticket)
    data = log.read()
    result, found = moves.Result(), {}
    for i, row in list(data["files"].items()):
        try:
            parent, key = Path(row["parent"]), tuple(row["key"])
            if scan.folder(parent) != key:
                raise OSError("different folder")
            original = fs.child(parent, row["name"])
            mark = fs.Stamp(*row["mark"])
            try:
                if not mark.same_file(fs.stamp(original)):
                    raise OSError("name in use")
            except FileNotFoundError:
                path, source = moves._in_bin(parent, row, found)
                actual = fs.stamp(path)
                if not actual.same_file(mark) or "after" in row and actual != tuple(row["after"]):
                    raise OSError("changed in bin")
                fs.rename(path, original, actual, source, key, trash=True)
                result.done.append(i)
            del data["files"][i]
        except (KeyError, OSError, version_fs.Unsafe):
            result.left.append(i)
    moves._keep(log, data, result)
    return result
