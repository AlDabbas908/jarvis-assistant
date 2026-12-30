"""One reviewed snapshot, one undo ticket. File names only come from the scan."""
from __future__ import annotations

from contextlib import ExitStack
from pathlib import Path

from . import copy_scan, downloads_bin as bin, downloads_fs as fs, downloads_moves as moves, version_fs
from .deeds import KEEP
from .downloads_log import Journal


def approved(groups, selected):
    """Bind every tick to a particular *unticked* file. Reject a malformed review as a whole."""
    pairs = []
    for group in groups:
        keep = next((f for f in group if f not in selected), None)
        if keep is None:
            return ()
        pairs.extend((f, keep) for f in group if f in selected)
    if len(pairs) != len(selected):
        return ()
    return tuple(pairs)


def _move(file, keep, scope, here):
    def check():
        try:
            file.check(scope)
            keep.check(scope)
            return here()
        except copy_scan.ERRORS:
            return False

    if not check():
        raise OSError("changed since review")
    trash = bin.location(file.path.parent)
    version_fs.parents(trash)
    try:
        device = fs.directory(trash, trash=True)[0]
    except FileNotFoundError:
        device = trash.parent.stat().st_dev
    if device != file.mark.device:
        raise OSError("bin on another disk")
    with ExitStack() as guards:
        for parent, key in {(f.path.parent, f.parent) for f in (file, keep)}:
            guards.enter_context(fs.guard(parent, key))
        # No cached proof, even if several files have the very same keeper.
        if not copy_scan.equal(file, keep, scope):
            raise OSError("no longer identical")
        for f in (file, keep):
            fs.available(f.path)
        if not check():
            raise OSError("changed during comparison")
        try:
            return bin.recycle(file.path, check)  # checked again by the Shell or immediately before Trash
        except OSError:
            # The native call could fail after moving the file. Count it only if we can verify it in the bin.
            try:
                file.path.lstat()
            except FileNotFoundError:
                path, _ = moves._in_bin(file.path.parent, {"mark": file.mark, "trash": None}, {})
                return path
            raise


def recycle(log: Journal, at, pairs, scope, here):
    targets = {f.mark[:2] for f, _ in pairs}
    if not pairs or len(targets) != len(pairs) or any(k.mark[:2] in targets for _, k in pairs):
        raise OSError("missing keeper")
    # Record the identity before moving anything. A crash before the bin tells us its new name is recoverable.
    rows = {str(i): dict(parent=str(f.path.parent), key=f.parent, name=f.path.name, mark=f.mark, digest=f.digest, trash=None)
            for i, (f, _) in enumerate(pairs)}
    data = {"files": rows, "made": []}
    log.begin(at.isoformat(), (at - KEEP).isoformat(), data)
    result = moves.Result()
    for i, (file, keep) in enumerate(pairs):
        key = str(i)
        try:
            path = _move(file, keep, scope, here)
        except (*copy_scan.ERRORS, KeyError):
            result.left.append(key)
            del rows[key]
            continue
        result.done.append(key)
        if path is not None:
            try:
                if path.parent != bin.location(file.path.parent):
                    raise OSError("unexpected bin")
                mark = fs.stamp(path)
                if not mark.same_file(file.mark):
                    raise OSError("different file")
                rows[key].update(trash=path.name, after=mark)
            except OSError:
                result.trouble = "I couldn't verify the new name in the bin. Undo will check the file ID."
    moves._keep(log, data, result)
    return result


def restore(log: Journal, scope):
    data, found, result = log.read(), {}, moves.Result()
    for key, row in list(data["files"].items()):
        try:
            parent, mark = Path(row["parent"]), fs.Stamp(*row["mark"])
            folder = tuple(row["key"])
            if scope.folder(parent) != folder:
                raise OSError("different folder")
            dest = fs.child(parent, row["name"])
            try:
                if not mark.same_file(fs.stamp(dest)):
                    raise OSError("name in use")
            except FileNotFoundError:
                trash = bin.location(parent)
                version_fs.parents(trash)
                path, source = moves._in_bin(parent, row, found.setdefault(trash, {}))
                current = fs.stamp(path)
                if not current.same_file(mark) or "after" in row and current != tuple(row["after"]):
                    raise OSError("file changed in bin")
                # A same-size edit can happen before the bin returns its stamp.
                # Older receipts have only that stamp. Never trust an interrupted one without proof.
                if "digest" in row or "after" not in row:
                    if not row.get("digest") or version_fs.digest(path, current) != row["digest"]:
                        raise OSError("unverified contents in bin")
                if scope.folder(parent) != folder:
                    raise OSError("folder changed")
                fs.rename(path, dest, current, source, folder, trash=True)
                result.done.append(key)
            del data["files"][key]
        except (*copy_scan.ERRORS, KeyError, ValueError, TypeError):
            result.left.append(key)
    moves._keep(log, data, result)
    return result
