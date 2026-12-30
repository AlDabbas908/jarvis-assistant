"""Only this journal knows which files the bytes belong to. A name is never a file ID."""
from __future__ import annotations

import json
import re
import sqlite3
import threading
import uuid
from calendar import monthrange
from collections import Counter
from contextlib import closing, contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path

from . import file_io
from . import version_fs as fs
from .downloads_fs import Stamp, rename

_SCHEMA = """
CREATE TABLE items (id TEXT PRIMARY KEY, path TEXT NOT NULL, identity TEXT UNIQUE, reason TEXT, mode INTEGER, stamp TEXT);
CREATE INDEX locations ON items(path);
CREATE TABLE earlier (item TEXT REFERENCES items ON DELETE CASCADE, path TEXT, PRIMARY KEY(item, path));
CREATE TABLE copies (id INTEGER PRIMARY KEY AUTOINCREMENT, item TEXT REFERENCES items ON DELETE CASCADE,
                     at REAL, hash TEXT, size INTEGER);
CREATE INDEX history ON copies(item, id);
CREATE INDEX content ON copies(hash);
CREATE TABLE pending (hash TEXT PRIMARY KEY);
CREATE TRIGGER releasing AFTER DELETE ON copies BEGIN
    INSERT OR IGNORE INTO pending VALUES (OLD.hash);
END;
CREATE TABLE restores (ticket TEXT PRIMARY KEY, item TEXT REFERENCES items ON DELETE CASCADE, at TEXT,
                       before INTEGER REFERENCES copies ON DELETE CASCADE, chosen INTEGER REFERENCES copies ON DELETE CASCADE,
                       path TEXT, parent TEXT, placed TEXT, original INTEGER, complete INTEGER);
CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT);
PRAGMA user_version=1;
"""


@dataclass(frozen=True)
class Item:
    id: str
    path: Path
    identity: str
    reason: str
    mode: int  # named explicitly, automatic, or stopped (1, 0, -1)
    stamp: Stamp | None

    @property
    def folder(self):
        return self.reason == "folder"

    def active(self, folders):
        if self.mode:
            return self.mode > 0
        return covered(self.path, folders, self.reason)


def covered(path, folders, reason):
    """A more specific choice wins, including 'stop keeping versions of this folder'."""
    rule = max((f for f in folders if path.is_relative_to(f.path)), key=lambda f: len(f.path.parts), default=None)
    return rule.mode > 0 if rule else reason in ("IA", "revision")


@dataclass(frozen=True)
class Copy:
    id: int
    item: str
    at: float
    hash: str
    size: int

    @property
    def when(self):
        return datetime.fromtimestamp(self.at)


class Limit(fs.Unsafe):
    def __init__(self):
        super().__init__("There's no room for another version without losing the only copy of a file.")


def handover(folder):
    """On removal give the user a readable key to the copies, even without Jarvis or SQLite."""
    try:
        index = folder / "index.sqlite3"
        fs.mark(index, inside=True)
        with closing(sqlite3.connect(index.as_uri() + "?mode=ro", uri=True)) as db:
            rows = db.execute("""SELECT i.path, c.at, c.hash FROM copies c JOIN items i ON i.id=c.item
                                 ORDER BY i.path, c.at DESC""").fetchall()
        with file_io.writing(folder / "Finding a version.txt", encoding="utf-8") as guide:
            guide.write("Find the name and date below. Copy the file in objects to a new folder and give the copy its original name, including the extension.\n")
            for name, at, fingerprint in rows:
                guide.write(f"\n{Path(name).name}   {datetime.fromtimestamp(at):%Y-%m-%d %H:%M:%S}\n{name}\nobjects/{fingerprint}\n")
    except (OSError, sqlite3.Error, fs.Unsafe, ValueError, OverflowError, TypeError):
        pass  # even an unreadable journal belongs to them


def _item(row):
    key, path, identity, reason, mode, stamp = row
    path = Path(path)
    fs.local(path)
    if reason not in ("", "folder", "IA", "revision") or mode not in (1, 0, -1) or reason != "folder" and not fs.supported(path, existing=True):
        raise fs.Unsafe("The version index is damaged. I've left your files alone.")
    return Item(key, path, identity, reason, mode, Stamp(*json.loads(stamp)) if stamp else None)


def _discardable(copies, now, limit, pinned, *, admitting):
    """Newest first. Count each blob once, even if two files share a week's worth of history."""
    seen, days, weeks, old, extra = set(), set(), set(), [], []
    counts = Counter(c.hash for c in copies)
    size = sum({c.hash: c.size for c in copies}.values())
    reached = size >= limit
    year, month = divmod(now.year * 12 + now.month - 3, 12)
    cutoff = now.replace(year=year, month=month + 1, day=min(now.day, monthrange(year, month + 1)[1]))
    protected = set()
    for c in copies:
        date = c.when.date()
        bucket = days if c.when >= cutoff else weeks
        key = (c.item, date if bucket is days else date.isocalendar()[:2])
        if c.item in seen and c.id not in pinned:
            if now - c.when > timedelta(days=2) and key in bucket:
                old.append(c)
                counts[c.hash] -= 1
                if not counts[c.hash]:
                    size -= c.size
            else:
                extra.append(c)
        else:
            protected.add(c.hash)
        bucket.add(key)
        seen.add(c.item)
    for c in reversed(extra):
        if size <= limit:
            break
        if c.hash in protected:  # throwing away this reference wouldn't free any space
            continue
        counts[c.hash] -= 1
        if not counts[c.hash]:
            size -= c.size
        old.append(c)
    if size > limit and admitting:
        raise Limit()
    return old, reached


class Store:
    def __init__(self, root, limit=2 * 1024**3, now=datetime.now):
        self.root, self.limit, self.now = Path(root), limit, now
        self.index, self.objects = self.root / "index.sqlite3", self.root / "objects"
        self.lock = threading.RLock()
        self._thinned = None
        self._checked = False
        self.titles = set()

    def _titles(self, db):
        """The voice loop can recognise a known title without opening the journal or walking a folder."""
        rows = db.execute("SELECT path FROM items WHERE reason!='folder' UNION SELECT path FROM earlier")
        self.titles = {Path(name).stem.casefold() for name, in rows}

    @contextmanager
    def db(self, create=False):
        """No standing connection, so removing the store also works on Windows."""
        with self.lock:
            fs.local(self.root)
            if not self.root.exists() and not create:
                yield None
                return
            if create:
                self.root.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                fs.parents(self.root)
                self.root.mkdir(mode=0o700, exist_ok=True)
            fs.folder_key(self.root)
            new = not self.index.exists()
            if new and any(self.root.iterdir()):
                raise fs.Unsafe("I can't read the version index. I've left the copies alone.")
            if new and not create:
                yield None
                return
            if not new:
                fs.mark(self.index, inside=True)
            with closing(sqlite3.connect(self.index)) as db:
                db.execute("PRAGMA foreign_keys=ON")
                db.execute("PRAGMA trusted_schema=OFF")
                db.execute("PRAGMA synchronous=FULL")
                db.execute("PRAGMA secure_delete=ON")
                if new:
                    db.executescript("BEGIN;\n" + _SCHEMA + "COMMIT;")
                if db.execute("PRAGMA user_version").fetchone()[0] != 1:
                    raise fs.Unsafe("I can't read the version index. I've left the copies alone.")
                if not self._checked:
                    if db.execute("PRAGMA quick_check").fetchone() != ("ok",) or db.execute("PRAGMA foreign_key_check").fetchone():
                        raise fs.Unsafe("The version index is damaged. I've left the copies alone.")
                    self._titles(db)
                    self._checked = True
                if not self.objects.exists() and not db.execute("SELECT 1 FROM copies LIMIT 1").fetchone():
                    self.objects.mkdir(mode=0o700)
                fs.folder_key(self.objects)
                with db:
                    yield db

    def items(self):
        with self.db() as db:
            return [_item(r) for r in db.execute("SELECT * FROM items ORDER BY path")] if db else []

    def get(self, key):
        with self.db() as db:
            row = db and db.execute("SELECT * FROM items WHERE id=?", (key,)).fetchone()
            if not row:
                raise fs.Unsafe("I no longer have that file's history.")
            return _item(row)

    def earlier(self):
        with self.db() as db:
            return [(key, Path(path)) for key, path in db.execute("SELECT * FROM earlier")] if db else []

    def track(self, path, reason="", mode=0, *, expected=None):
        """Keep the old location too, for a request to put a renamed document back there."""
        path = Path(path)
        fs.local(path)
        if path.is_relative_to(self.root) or self.root.is_relative_to(path):
            raise fs.Unsafe("I can't keep versions of the store itself.")
        if reason == "folder":
            identity = "folder:" + ":".join(map(str, fs.folder_key(path)))
        else:
            identity = fs.identity(fs.mark(path))
        if expected is not None and identity != expected:
            raise fs.Unsafe("That's no longer the same file. Please ask me again.")
        with self.db(True) as db:
            row = db.execute("SELECT * FROM items WHERE identity=?", (identity,)).fetchone()
            if row:
                was = _item(row)
                if was.path != path or str(was.path) != str(path):
                    db.execute("INSERT OR IGNORE INTO earlier VALUES (?, ?)", (was.id, str(was.path)))
                mode = mode or was.mode
                reason = was.reason or reason
                db.execute("UPDATE items SET path=?, mode=?, reason=? WHERE id=?", (str(path), mode, reason, was.id))
                key = was.id
            else:
                if reason != "folder" and db.execute("SELECT 1 FROM items WHERE path=?", (str(path),)).fetchone():
                    raise fs.Unsafe("The file changed. Please ask me again.")
                key = uuid.uuid4().hex
                db.execute("INSERT INTO items VALUES (?, ?, ?, ?, ?, NULL)", (key, str(path), identity, reason, mode))
        if reason != "folder":
            self.titles.add(path.stem.casefold())
        return self.get(key)

    def saved_again(self, item, stamp):
        """After ruling out a move, bind the new file ID to the history, never to a restore ticket."""
        identity = fs.identity(stamp)
        with self.db() as db:
            row = db and db.execute("SELECT * FROM items WHERE id=?", (item.id,)).fetchone()
            if not row or item.folder or fs.mark(item.path) != stamp:
                raise fs.Unsafe("The file changed. Please ask me again.")
            found = _item(row)
            if found.path == item.path and found.identity == identity:
                return found  # the poll and a spoken request noticed the same save
            if found != item or not db.execute("""UPDATE items SET identity=?, stamp=NULL WHERE id=? AND identity=?
                                                  AND NOT EXISTS (SELECT 1 FROM items WHERE identity=?)""",
                                               (identity, item.id, item.identity, identity)).rowcount:
                raise fs.Unsafe("The file changed. Please ask me again.")
            return replace(item, identity=identity, stamp=None)

    def switch(self, key, mode, was):
        with self.db() as db:
            if not db or not db.execute("UPDATE items SET mode=? WHERE id=? AND mode=?", (mode, key, was)).rowcount:
                raise fs.Unsafe("What's being kept has changed. Please ask me again.")

    def history(self, key):
        with self.db() as db:
            return [Copy(*r) for r in db.execute("SELECT * FROM copies WHERE item=? ORDER BY id DESC", (key,))] if db else []

    def blob(self, fingerprint):
        if not re.fullmatch("[0-9a-f]{64}", fingerprint):
            raise fs.Unsafe("The version index is damaged.")
        return self.objects / fingerprint

    def checked(self, copy):
        path = self.blob(copy.hash)
        try:
            stamp = fs.mark(path, inside=True)
        except FileNotFoundError:
            raise fs.Damaged() from None
        if stamp.size != copy.size or fs.digest(path, stamp) != copy.hash:
            raise fs.Damaged()
        return path

    def capture(self, item, expected, check=lambda: None, *, protect=None):
        """Write and verify the blob first. Commit the index before collecting anything it replaced."""
        with self.lock:
            if self.get(item.id) != item or fs.identity(expected) != item.identity:
                raise fs.Unsafe("The file changed. Please ask me again.")
            try:
                if expected.size > self.limit:
                    raise Limit()
                with fs.staged_copy(self.objects, item.path, expected, check) as (temp, fingerprint, copied):
                    blob = self.blob(fingerprint)
                    if blob.exists():
                        if fs.digest(blob, fs.mark(blob, inside=True), check=check) != fingerprint:
                            raise fs.Damaged()
                    else:
                        # If interrupted between publishing the bytes and committing their first
                        # reference, we know precisely which object can be collected on restart.
                        with self.db() as db:
                            db.execute("INSERT OR IGNORE INTO pending VALUES (?)", (fingerprint,))
                        key = fs.folder_key(self.objects)
                        rename(temp, blob, copied, key, key)
                    try:
                        with self.db() as db:
                            check()
                            if fs.mark(item.path) != expected:
                                raise fs.Unsafe("The file changed while I was copying it.")
                            last = db.execute("SELECT * FROM copies WHERE item=? ORDER BY id DESC LIMIT 1", (item.id,)).fetchone()
                            if not last or last[3] != fingerprint:
                                row = (item.id, self.now().timestamp(), fingerprint, expected.size)
                                cursor = db.execute("INSERT INTO copies(item, at, hash, size) VALUES (?, ?, ?, ?)", row)
                                last = (cursor.lastrowid, *row)
                            db.execute("UPDATE items SET stamp=? WHERE id=?", (json.dumps(expected), item.id))
                            db.execute("DELETE FROM pending WHERE hash=?", (fingerprint,))
                            # Most days only the sum is needed, not every timestamp in the history.
                            total = db.execute("SELECT SUM(size) FROM (SELECT size FROM copies GROUP BY hash)").fetchone()[0]
                            due = self._thinned != self.now().date() or total >= self.limit
                            removed = self._thin(db, protect, admitting=True) if due else set()
                        self._thinned = self.now().date()
                    except Exception:
                        self._collect({fingerprint})
                        raise
                    self._collect(removed)
                    return Copy(*last)
            except Limit:
                with self.db() as db:
                    self._warn(db)
                raise

    @staticmethod
    def _warn(db):
        db.execute("INSERT OR IGNORE INTO settings VALUES ('limit', 'pending')")

    def notice(self):
        with self.db() as db:
            if db and db.execute("UPDATE settings SET value='said' WHERE key='limit' AND value='pending'").rowcount:
                return "Your file versions reached their space limit. I thin the oldest first and keep each file's last copy."
        return ""

    def _thin(self, db, protect=None, *, admitting=False):
        from .deeds import KEEP
        now = self.now()
        db.execute("DELETE FROM restores WHERE at < ?", ((now - KEEP).isoformat(),))
        pinned = {n for row in db.execute("SELECT before, chosen FROM restores") for n in row}
        copies = [Copy(*r) for r in db.execute("SELECT * FROM copies ORDER BY at DESC, id DESC")]
        old, reached = _discardable(copies, now, self.limit, pinned | {protect}, admitting=admitting)
        if reached:
            self._warn(db)
        db.executemany("DELETE FROM copies WHERE id=?", [(c.id,) for c in old])
        return {c.hash for c in old}

    def thin(self, check=lambda: None):
        with self.lock:
            with self.db() as db:
                if not db:
                    return
                self._thin(db)
                removed = {h for h, in db.execute("SELECT hash FROM pending")}
            self._thinned = self.now().date()
            self._collect(removed)
            for path in self.objects.iterdir():
                check()
                if re.fullmatch(r"jarvis-[a-f0-9]{32}\.part", path.name) and self.now().timestamp() - path.lstat().st_mtime > 86400:
                    path.unlink(missing_ok=True)

    def forget_undo(self, tickets):
        with self.db() as db:
            if db:
                db.executemany("DELETE FROM restores WHERE ticket=?", [(t,) for t in tickets])

    def wipe(self):
        """Only names owned by this store. An unexpected file in the folder is left alone."""
        with self.lock:
            with self.db() as db:
                if not db:
                    return
            for blob in self.objects.iterdir():
                if re.fullmatch(r"[a-f0-9]{64}|jarvis-[a-f0-9]{32}\.part", blob.name):
                    blob.unlink()
            self.index.unlink()
            self.objects.rmdir()
            self.root.rmdir()
            self.titles.clear()
            self._checked, self._thinned = False, None

    def _collect(self, hashes):
        if hashes:
            with self.db() as db:
                for fingerprint in hashes:
                    if not db.execute("SELECT 1 FROM copies WHERE hash=? LIMIT 1", (fingerprint,)).fetchone():
                        self.blob(fingerprint).unlink(missing_ok=True)
                    db.execute("DELETE FROM pending WHERE hash=?", (fingerprint,))

    def delete(self, keys, *, forget=False, expected=None):
        """Voice deletes the copies, not the request to keep future changes. Known can forget both."""
        with self.lock:
            with self.db() as db:
                if not db:
                    return
                removed = set()
                for key in keys:
                    rows = db.execute("SELECT id, hash FROM copies WHERE item=? ORDER BY id DESC", (key,)).fetchall()
                    if expected is not None and [n for n, _ in rows] != expected[key]:
                        raise fs.Unsafe("The versions have changed since I asked. I've left them alone.")
                    removed.update(h for _, h in rows)
                    if forget:
                        db.execute("DELETE FROM items WHERE id=?", (key,))
                    else:
                        db.execute("DELETE FROM copies WHERE item=?", (key,))
                if forget:
                    self._titles(db)
            self._collect(removed)
