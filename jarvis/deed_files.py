"""Identify the outputs of a request, without keeping any of their contents."""
from __future__ import annotations

import hashlib
import os
import stat
from pathlib import Path

from .actions.pc import ActionError
from .conversation import unkept
from . import downloads_fs as fs


READ = 64 * 1024 * 1024  # of one folder's files, by what is in them. The rest go by size, date and change time


def _elsewhere(p, s):
    """A link, a junction or something only in the cloud. OneDrive's own files and folders that are on the disk are ordinary ones."""
    return fs.protected(p.name, s) in ("Links or junctions", "Only in the cloud")


def _mark(path):
    # Include empty directories and names too. Counting files misses replacements and
    # a rename inside a folder. Never follow links, junctions or cloud placeholders.
    h, left = hashlib.sha256(), READ

    def visit(p):
        nonlocal left
        s = p.lstat()
        if _elsewhere(p, s):
            raise OSError
        row = (str(p.relative_to(path)), s.st_dev, s.st_ino, s.st_mode, s.st_size, s.st_mtime_ns)
        h.update(os.fsencode(repr(row)))
        if stat.S_ISDIR(s.st_mode):
            for child in sorted(p.iterdir()):
                visit(child)
        elif stat.S_ISREG(s.st_mode):
            # Small documents are easily edited without changing either size or date.
            # Don't reread gigabytes of video on the speech thread.
            if s.st_size <= min(left, 16 * 1024 * 1024):
                left -= s.st_size
                with p.open("rb") as f:
                    h.update(hashlib.file_digest(f, "sha256").digest())
            else:
                h.update(str(fs.stamp(p).changed).encode())
        else:
            raise OSError

    visit(path)
    return h.hexdigest()


def check_parents(paths):
    """Neither an old name nor an undo destination may now lead through a link."""
    checked = set()
    for path in paths:
        for p in reversed(Path(path).parents):
            if p in checked:
                continue
            checked.add(p)
            try:
                info = p.lstat()
            except FileNotFoundError:
                continue  # a new destination can have missing parents
            except OSError:
                raise ActionError("I couldn't check a folder. I've left everything alone.") from None
            if not stat.S_ISDIR(info.st_mode) or _elsewhere(p, info):
                raise ActionError("A folder changed since. I've left the files alone.")


def folder_id(path):
    try:
        return [*fs.directory(path), getattr(path.lstat(), "st_birthtime_ns", 0)]
    except OSError:
        return None


def marks(moves):
    try:
        return [_mark(Path(a)) for a, _ in moves]
    except (OSError, ValueError, RecursionError):
        return None  # don't guess later


def check(brain, how, *, missing=False):
    check_parents(name for pair in how["moves"] for name in pair)
    check_parents(how.get("made", ()))
    unsaved = getattr(getattr(brain, "file_jobs", None), "unsaved", None)
    if unsaved:
        for name, _ in how["moves"]:
            if Path(name).suffix.lower() in {".doc", ".docx", ".docm", ".xls", ".xlsx", ".xlsm", ".ppt", ".pptx", ".pptm", ".csv"} and unsaved(str(name)):
                raise ActionError("An open document has changed since. Save or close it before trying again.")
    if "marks" not in how:
        if how["moves"] and not any(k in how for k in ("rule_file", "rule_output", "compared")):
            raise ActionError("I can't verify these older files. I've left them alone.")
        return  # a feature with its own journal
    moves, left = how["moves"], how["marks"]
    if not left or len(moves) != len(left):
        raise ActionError("I couldn't verify those files. I've left them alone.")
    for (name, _), mark in zip(moves, left):
        path = Path(name)
        if missing and not os.path.lexists(path):
            continue
        if marks([(path, None)]) != [mark]:
            raise ActionError(f"{unkept(path.name)} has been changed since, so I've left it.")


def recorded(how):
    """A rename may change the file's change time. Record the destination for redo."""
    if "marks" in how:
        how["marks"] = marks([(b, a) for a, b in how["moves"]])
