"""Pairs in one open folder. A name alone proves neither a rename nor a deletion."""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import downloads_fs as fs, file_moves, file_work
from .actions.pc import ActionError
from .the_rest import LIMIT, Mismatch


def folder(root):
    key = fs.directory(root)
    files, folders = {}, {}
    with fs.guard(root, key):
        for p in root.iterdir():
            if len(files) + len(folders) >= LIMIT:
                raise ActionError(f"Choose a smaller folder, up to {LIMIT} items.")
            try:
                if p.is_dir():
                    folders[p.name] = fs.directory(p)
                else:
                    files[p.name] = fs.stamp(p)
            except OSError:
                continue  # links, hidden, system or cloud-only files
    return dict(kind="files", where=[str(root), list(key)], files=files, folders=folders)


def _row(name):
    p = Path(name)
    return [name, p.stem, p.suffix]


def evidence(before, now, steps):
    files = now["files"]
    observed = {}
    data = dict(now, observed=observed, allowed=["copy"])
    names = sorted(files, key=str.casefold)
    data["rows"] = [_row(n) for n in names]
    if not before:
        return data
    old = before["files"]
    gone = old.keys() - files.keys()
    if not gone:
        if len(files.keys() - old.keys()) < 2:
            raise Mismatch
        # The names must be new and the files must be byte-for-byte copies.
        data["new"] = files.keys() - old.keys()
        return data
    if len(gone) < 2:
        raise Mismatch
    root = Path(now["where"][0])
    moved = {mark[:-1]: n for n, mark in files.items() if n not in old}
    missing = {old[n][:-1] for n in gone} - moved.keys()
    # A drag to an immediate subfolder leaves the same file ID and name.
    if missing:
        for folder_name, key in now["folders"].items():
            sub = root / folder_name
            with fs.guard(sub, key):
                for name in gone:
                    if old[name][:-1] in missing:
                        try:
                            mark = fs.stamp(sub / name)
                        except OSError:
                            continue
                        if old[name].same_file(mark):
                            moved[mark[:-1]] = f"{folder_name}/{name}"
    names = sorted(old, key=str.casefold)
    data["rows"] = [_row(n) for n in names]
    data["files"] = {n: m for n, m in files.items() if old.get(n) == m}
    found, ops = {}, set()
    for n in gone:
        target = moved.get(old[n][:-1])
        if target is None:
            try:
                file_moves._bin_look()(root, {"mark": old[n], "trash": None}, found)
            except (KeyError, OSError) as e:
                raise Mismatch from e
            ops.add("bin")
            target = "bin"
        else:
            ops.add("rename")
        observed[names.index(n) + 1] = target
    if len(ops) != 1:
        raise Mismatch
    data.update(op=ops.pop(), allowed=["rename", "bin"])
    return data


def matching_copy(data, name, other):
    if other == name or other not in data["files"] or "new" in data and (other not in data["new"] or name in data["new"]):
        raise Mismatch
    if data["files"][name].size != data["files"][other].size:
        raise Mismatch
    root, key = data["where"]
    a, b = (fs.child(Path(root), n) for n in (name, other))
    with fs.guard(Path(root), tuple(key)), os.fdopen(fs.read_fd(a, os.O_RDONLY), "rb") as src, os.fdopen(fs.read_fd(b, os.O_RDONLY), "rb") as dest:
        while block := src.read(1024 * 1024):
            if dest.read(len(block)) != block:
                raise Mismatch
        if dest.read(1) or fs.stamp(a) != data["files"][name] or fs.stamp(b) != data["files"][other]:
            raise Mismatch
    return other


def _target(root, after):
    parts = after.split("/")
    if len(parts) > 2 or any(not part or file_moves.safe_name(part) != part for part in parts):
        raise ValueError
    for part in parts:
        root = fs.child(root, part)
    return root


def prepare(data, job, op, claimed):
    root, key = data["where"]
    src = fs.child(Path(root), job["label"])
    job["mark"] = list(data["files"][src.name])
    file_moves.may(src, "delete" if op == "bin" else op)
    after = job["after"]
    if op == "bin":
        if after != "bin":
            raise ValueError
        return
    if not isinstance(after, str):
        raise ValueError
    dest = _target(Path(root), after)
    if dest.suffix.lower() != src.suffix.lower() or os.path.lexists(dest) or after.casefold() in claimed:
        raise ValueError
    job["target"] = list(data["folders"][dest.parent.name]) if "/" in after else key
    file_moves.may(dest)
    claimed.add(after.casefold())


def _copy(src, dest, mark):
    # Publish only a complete copy. A competing save always wins.
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        part = Path(tmp) / "copy"
        with os.fdopen(fs.read_fd(src, os.O_RDONLY), "rb") as f, part.open("xb") as out:
            shutil.copyfileobj(f, out)
        # Preserve the operating system's warning on downloaded files.
        try:
            file_moves._mark_it(Path(tmp), file_moves._from_the_web(src))
        except subprocess.SubprocessError as e:
            raise OSError from e
        shutil.copystat(src, part, follow_symlinks=False)
        if fs.stamp(src) != mark:
            raise OSError
        try:
            file_work.publish(part, dest)
        except file_work.CantDo as e:
            raise OSError from e


def apply(run, job):
    root, key = run["where"]
    root, key = Path(root), tuple(key)
    src, mark = fs.child(root, job["label"]), fs.Stamp(*job["mark"])
    file_moves.may(src)
    if run["op"] == "bin":
        with fs.guard(root, key):
            if fs.stamp(src) != mark:
                raise OSError
            now = file_moves._to_bin(src)
            job["trash"] = now.name if now else None
        return
    if run["op"] not in ("copy", "rename"):
        raise ValueError
    dest, target = _target(root, job["after"]), tuple(job["target"])
    if dest.suffix.lower() != src.suffix.lower():
        raise ValueError
    file_moves.may(dest)
    if run["op"] == "copy":
        with fs.guard(root, key), fs.guard(dest.parent, target):
            if fs.stamp(src) != mark:
                raise OSError
            _copy(src, dest, mark)
    else:
        fs.rename(src, dest, mark, key, target)
    job["written"] = list(fs.stamp(dest))


def undo(run, job, workspace):
    root, key = run["where"]
    root, key = Path(root), tuple(key)
    original = fs.child(root, job["label"])
    if run["op"] == "bin":
        path, source = file_moves._bin_look()(root, {"mark": job["mark"], "trash": job["trash"]}, {})
        current = fs.stamp(path)
        if not current.same_file(fs.Stamp(*job["mark"])):
            raise OSError
        fs.rename(path, original, current, source, key, trash=True)
        return
    path = _target(root, job["after"])
    if run["op"] == "copy":
        # Same convention as deeds_kept._made. Undo never deletes a copy.
        away = fs.child(workspace / "undone", run["id"])
        away.parent.mkdir(exist_ok=True)
        fs.directory(away.parent)
        away.mkdir(exist_ok=True)
        original, key = fs.child(away, path.name), fs.directory(away)
    fs.rename(path, original, fs.Stamp(*job["written"]), tuple(job["target"]), key)
