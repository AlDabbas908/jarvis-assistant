"""A yes authorises exactly one transition. A durable ticket describes both sides before the rename."""
from __future__ import annotations

import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from . import version_fs as fs
from .downloads_fs import Stamp, rename
from .version_diff import Comparison, compare, size
from .version_store import Copy, Item
from .version_watch import current

CHANGED = "The file changed since I asked. I've left it alone."
OCCUPIED = "There's another file there. I won't replace it."
LOST = "I can't verify that saved version. I've left your file alone."


@dataclass(frozen=True)
class Plan:
    item: Item
    copy: Copy
    target: Path
    parent: tuple
    expected: Stamp | None
    difference: Comparison

    def question(self):
        when = self.copy.when.strftime("%d %b %Y at %H:%M")
        where = f"in {self.target.parent.name}"
        return (f"{self.target.name} {where}, {when}, {size(self.copy.size)}. {self.difference.summary} "
                + ("Keep the current one and put that version back?" if self.expected else "Put it back there?"))


def plan(store, item, copy, target=None, *, listed=()):
    target = target or item.path
    if copy.item != item.id or target != item.path and (item.id, target) not in store.earlier():
        raise fs.Unsafe(LOST)
    try:
        parent = fs.folder_key(target.parent)
    except OSError:
        raise fs.Unsafe("I can't find the original folder.") from None
    saved = store.checked(copy)
    if target == item.path:
        item, expected = current(store, item, listed)
    else:
        expected = fs.present(target, retry=True)
    if expected is None:
        fs.closed(target, absent=True)
        return Plan(item, copy, target, parent, None, Comparison("There's no file there now.", ""))
    if target != item.path or fs.identity(expected) != item.identity:
        raise fs.Unsafe(OCCUPIED)
    fs.closed(target)
    difference = compare(saved, copy, target, expected, restoring=True)
    if difference.current == copy.hash:
        raise fs.Unsafe("That's the version you have now.")
    return Plan(item, copy, target, parent, expected, difference)


@contextmanager
def _stage(store, copy, target, check):
    blob = store.blob(copy.hash)
    with fs.staged_copy(target.parent, blob, fs.mark(blob, inside=True), check) as (temporary, fingerprint, staged):
        if (fingerprint, staged.size) != (copy.hash, copy.size):
            raise fs.Unsafe(LOST)
        if os.name != "nt" and target.exists():
            temporary.chmod(target.lstat().st_mode & 0o777)
            staged = fs.mark(temporary, inside=True)
        yield temporary, staged


def _record(store, ticket, key, path, staged, copy, original, *, undo=False, at=None):
    """A cut after the rename still leaves the staged ID and hash in the journal."""
    stamp = fs.mark(path)
    # NTFS may give a replacement the old name's creation date (file system tunnelling).
    if staged[:4] != stamp[:4]:
        raise fs.Unsafe("The file changed immediately after I put it back.")
    with store.db() as db:
        if not original:
            db.execute("UPDATE items SET identity=?, stamp=? WHERE id=?", (fs.identity(stamp), json.dumps(stamp), key))
            db.execute("INSERT INTO copies(item, at, hash, size) VALUES (?, ?, ?, ?)", (key, (at or store.now()).timestamp(), copy.hash, copy.size))
        if undo:
            db.execute("DELETE FROM restores WHERE ticket=?", (ticket,))
        else:
            db.execute("UPDATE restores SET placed=?, complete=1 WHERE ticket=?", (json.dumps(stamp), ticket))


def restore(store, p, check=lambda: None):
    with store.lock:
        check()
        item = store.get(p.item.id)
        if item.path != p.item.path or item.identity != p.item.identity or p.copy not in store.history(item.id):
            raise fs.Unsafe(CHANGED)
        if fs.folder_key(p.target.parent) != p.parent or fs.present(p.target) != p.expected:
            raise fs.Unsafe(CHANGED if p.expected else OCCUPIED)
        if p.expected:
            fs.closed(p.target)
        with _stage(store, p.copy, p.target, check) as (temp, staged):
            before = None
            if p.expected:
                before = store.capture(item, p.expected, check, protect=p.copy.id)
                if before.hash != p.difference.current:
                    raise fs.Unsafe(CHANGED)
            ticket, original = uuid.uuid4().hex, p.target != item.path
            with store.db() as db:
                db.execute("INSERT INTO restores VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0)",
                           (ticket, item.id, store.now().isoformat(), before and before.id, p.copy.id,
                            str(p.target), json.dumps(p.parent), json.dumps(staged), original))
            try:
                check()
                fs.install(temp, staged, p.target, p.expected, p.parent)
            except Exception:
                with store.db() as db:
                    db.execute("DELETE FROM restores WHERE ticket=?", (ticket,))
                raise
            try:
                _record(store, ticket, item.id, p.target, staged, p.copy, original)
            except (OSError, sqlite3.Error):
                pass  # the durable ticket already describes the file now in place
            return ticket


def undo(store, ticket, check=lambda: None):
    with store.lock:
        check()
        with store.db() as db:
            row = db and db.execute("SELECT * FROM restores WHERE ticket=?", (ticket,)).fetchone()
        if not row:
            raise fs.Unsafe("I no longer have the version I would need to undo that.")
        _, key, _, before, chosen, name, parent, placed, original, complete = row
        path, parent, expected = Path(name), tuple(json.loads(parent)), Stamp(*json.loads(placed))
        item = store.get(key)
        if path != item.path and (key, path) not in store.earlier() or fs.folder_key(path.parent) != parent:
            raise fs.Unsafe("The file moved. I've left it alone.")
        copies = {c.id: c for c in store.history(key)}
        actual = fs.present(path, retry=True)
        if actual is None or actual[:4] != expected[:4] or complete and expected != actual:
            raise fs.Unsafe("The file has changed since I put it back. I've left it alone.")
        fs.closed(path)
        if fs.digest(path, actual, check=check) != copies[chosen].hash:
            raise fs.Unsafe("The file has changed since I put it back. I've left it alone.")
        if before is None:
            # We created the file in an empty place. Its contents must still be recoverable.
            store.checked(copies[chosen])
            check()
            fs.closed(path)
            temp = fs.part_name(path.parent)
            rename(path, temp, actual, parent, parent)
            fs.remove_part(temp, actual[:2])
            with store.db() as db:
                db.execute("DELETE FROM restores WHERE ticket=?", (ticket,))
            return "I took the restored copy back out. The saved version is still here."
        with _stage(store, copies[before], path, check) as (temp, staged):
            check()
            fs.install(temp, staged, path, actual, parent)
            _record(store, ticket, key, path, staged, copies[before], original, undo=True)
        return "I've put back the file as it was before the restore."


def outstanding(store, since):
    """Tickets survive loss of the separate deeds list. Never infer a completed operation from a name."""
    from datetime import datetime

    try:
        with store.db() as db:
            rows = db.execute("SELECT * FROM restores WHERE at>? ORDER BY at", (since,)).fetchall() if db else []
    except (OSError, sqlite3.Error, fs.Unsafe, ValueError, TypeError):
        return []
    result = []
    for ticket, key, at, _, chosen, name, parent, placed, original, done in rows:
        try:
            when = datetime.fromisoformat(at)
            if not done:
                path, staged = Path(name), Stamp(*json.loads(placed))
                actual = fs.present(path, retry=True)
                if not actual or actual[:4] != staged[:4] or fs.folder_key(path.parent) != tuple(json.loads(parent)):
                    continue
                copies = {c.id: c for c in store.history(key)}
                result.append((ticket, at))  # undo will verify the contents as well
                _record(store, ticket, key, path, staged, copies[chosen], original, at=when)
            else:
                result.append((ticket, at))
        except (OSError, sqlite3.Error, fs.Unsafe, ValueError, TypeError, KeyError):
            continue
    return result
