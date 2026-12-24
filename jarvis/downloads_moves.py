"""Carry out just the approved part of a snapshot. Undo follows the same file IDs, even out of the bin."""
from __future__ import annotations

import os
import sqlite3
import time
from contextlib import ExitStack
from dataclasses import dataclass, field
from pathlib import Path

from . import downloads_bin as bin
from . import downloads_fs as fs
from . import downloads_plan as dp
from .downloads_log import Journal


@dataclass
class Result:
    done: list[str] = field(default_factory=list)
    left: list[str] = field(default_factory=list)
    trouble: str = ""


def _root(where: str) -> Path:
    """Whose identity is checked before anything in it is touched, wherever the path came from."""
    return Path(where) if where else fs.downloads()


def _empty(root, data):
    for name in list(data["made"]):
        try:
            path = fs.child(root, name)
            if fs.directory(path) == tuple(data["folders"][name]):
                path.rmdir()  # only succeeds if still empty
        except OSError:
            pass
    pending = {entry["folder"] for entry in data["files"].values()}
    data["made"] = [n for n in data["made"] if n in pending]


def _keep(log, data, result):
    try:
        log.save(data)
    except (OSError, sqlite3.Error):
        # The earlier, durable record still suffices to put the files back.
        result.trouble = "I couldn't update the journal, but the original move list is safe."


def arrange(plan: dp.Plan, log: Journal, at: str, since: str) -> Result:
    root, result = _root(plan.where), Result()
    data = {"where": plan.where, "called": plan.called, "root": plan.root, "folders": {}, "made": [], "files": {}}
    files, folders = data["files"], data["folders"]
    with fs.guard(root, plan.root):
        for n, m in plan.moves.items():
            files[n] = {"folder": m.folder, "to": m.to, "mark": m.mark}
            folders[m.folder] = plan.folders[m.folder]
        log.begin(at, since, data)
        for name, key in folders.items():
            if key is not None:
                continue
            path = fs.child(root, name)
            try:
                path.mkdir()
                folders[name] = fs.directory(path)
                data["made"].append(name)
            except OSError:
                pass  # a folder appearing after the plan isn't ours to use
        if data["made"]:
            try:
                log.save(data)  # new folder IDs and every source and destination, before the first rename
            except (OSError, sqlite3.Error):
                _empty(root, data)
                raise
        for n, m in plan.moves.items():
            key = folders[m.folder]
            try:
                src, dest = fs.child(root, n), fs.child(fs.child(root, m.folder), m.to)
                if not key:
                    raise OSError("no destination")
                fs.rename(src, dest, m.mark, plan.root, key)
            except OSError:
                result.left.append(n)
                del files[n]
                continue
            result.done.append(n)
            try:
                after = fs.stamp(dest)
                if m.mark.same_file(after):
                    files[n]["after"] = after
            except OSError:
                pass  # keep the earlier stamp for recovery
        used = {r["folder"] for r in files.values()}
        _empty(root, {**data, "made": [d for d in data["made"] if d not in used]})
        data["made"] = [d for d in data["made"] if d in used]
        _keep(log, data, result)
    return result


def _path(root, row):
    return fs.child(fs.child(root, row["folder"]), row["to"])


def _checked(path, row):
    mark = fs.Stamp(*row["mark"])
    current = fs.stamp(path)
    return mark.same_file(current) and ("after" not in row or current == tuple(row["after"]))


def recycle(plan, log, names, *, doubles):
    """Never offer anything in a set of doubles as a big old file as well."""
    root, result, data = _root(plan.where), Result(), log.read()
    files, pairs = data["files"], plan.extras()
    allowed = set(pairs if doubles else plan.old)
    if tuple(data["root"]) != plan.root or not set(names) <= allowed or not set(names) <= files.keys():
        raise OSError("wrong plan")
    for n in set(names) | ({pairs[n] for n in names} if doubles else set()):
        m, row = plan.moves[n], files[n]
        if (row["folder"], row["to"], tuple(row["mark"])) != (m.folder, m.to, m.mark) or "trash" in row:
            raise OSError("not the approved file")
    with fs.guard(root, plan.root):
        trash = bin.location(root)
        for n in names:
            files[n]["trash"] = None  # the OS chooses its name, so recover by file ID after a crash
        log.save(data)
        until, proved = time.monotonic() + dp.HASH_SECONDS, set()
        for n in names:
            row = files[n]
            related = (pairs[n], n) if doubles else (n,)
            paths = {}
            try:
                with ExitStack() as guards:
                    for other in related:
                        entry = files[other]
                        path = paths[other] = _path(root, entry)
                        guards.enter_context(fs.guard(path.parent, tuple(data["folders"][entry["folder"]])))
                        if not _checked(path, entry) or "after" not in entry:
                            raise OSError("changed")
                        fs.available(path)
                        if doubles and other not in proved:
                            actual = dp.digest(path, fs.Stamp(*entry["after"]), until)
                            if actual != plan.moves[n].digest:
                                raise OSError("no longer a double")
                            proved.add(other)

                    def unchanged():
                        return all(_checked(paths[k], files[k]) for k in related)

                    for path in paths.values():
                        fs.available(path)  # someone may have opened it during a comparison
                    moved = bin.recycle(paths[n], unchanged)
                    if moved is None:
                        moved, _ = _in_bin(root, row, {})
                    if moved.parent != trash:
                        raise OSError("unknown bin")
                    row["trash"] = moved.name
                    mark = fs.stamp(moved)
                    if not mark.same_file(fs.Stamp(*row["mark"])):
                        raise OSError("unexpected file in bin")
                    row["after"] = mark
                    result.done.append(n)
            except (OSError, KeyError):
                result.left.append(n)
                try:
                    if _checked(paths[n], row):
                        del row["trash"]
                except (OSError, KeyError):
                    pass
        _keep(log, data, result)
    return result


def _in_bin(root, row, found):
    trash = bin.location(root)
    key = fs.directory(trash, trash=True)
    mark = fs.Stamp(*row["mark"])
    if row["trash"]:
        path = fs.child(trash, row["trash"])
        if not _checked(path, row):
            raise OSError("changed in the bin")
    else:
        # Only after a crash between recycling and recording the system's chosen name.
        if not found:
            with fs.guard(trash, key, trash=True), os.scandir(trash) as listing:
                for e in listing:
                    try:
                        path = fs.child(trash, e.name)
                        found[fs.stamp(path)[:-1]] = path
                    except OSError:
                        pass
        path = found[mark[:-1]]
    return path, key


def undo(log):
    result, data = Result(), log.read()
    root = _root(data.get("where", ""))
    key, found = tuple(data["root"]), {}
    with fs.guard(root, key):
        for n, row in list(data["files"].items()):
            try:
                original, mark = fs.child(root, n), fs.Stamp(*row["mark"])
                try:
                    if not mark.same_file(fs.stamp(original)):
                        raise OSError("another file has that name")
                except FileNotFoundError:
                    path, binned = _path(root, row), "trash" in row
                    folder = data["folders"].get(row["folder"])
                    if not row.get("trash") and folder and fs.directory(path.parent) == tuple(folder):
                        try:
                            if _checked(path, row):
                                binned = False
                            else:
                                raise OSError("changed")
                        except FileNotFoundError:
                            if not binned:
                                raise
                    elif not binned:
                        raise OSError("folder changed")
                    if binned:
                        path, source = _in_bin(root, row, found)
                    else:
                        source = tuple(folder)
                    current = fs.stamp(path)
                    if not mark.same_file(current) or ("after" in row and (not binned or row["trash"]) and current != tuple(row["after"])):
                        raise OSError("changed")
                    fs.rename(path, original, current, source, key, trash=binned)
                    result.done.append(n)
                del data["files"][n]  # or already back, e.g. after a crash during undo
            except (OSError, KeyError):
                result.left.append(n)
        _empty(root, data)
        _keep(log, data, result)
    return result
