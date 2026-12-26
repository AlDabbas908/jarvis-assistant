"""The on-computer screenshot index and its undo tickets. Downloads does the exclusive rename and journals it first."""
from __future__ import annotations

import sqlite3
import uuid
from contextlib import closing, contextmanager
from pathlib import Path

from . import downloads_fs as fs, downloads_moves as moves, downloads_plan as plan, version_fs
from .downloads_log import Journal, outstanding

FILE = ".jarvis_screenshots.sqlite3"
IN_PLACE = "read-"  # how the ticket of a picture that was read, but not moved, begins


class Store:
    def __init__(self, workspace):
        self.path = workspace / FILE

    @contextmanager
    def db(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA secure_delete=ON")
            db.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value REAL)")
            db.execute("""CREATE TABLE IF NOT EXISTS shots (ticket TEXT PRIMARY KEY, path TEXT UNIQUE, name TEXT,
                       at REAL, text TEXT, identity TEXT)""")
            db.execute("CREATE TABLE IF NOT EXISTS restored (identity TEXT PRIMARY KEY)")
            db.execute("CREATE TABLE IF NOT EXISTS left_out (identity TEXT PRIMARY KEY)")
            yield db

    def setting(self, key, default=0):
        if self.path.exists():
            with self.db() as db:
                row = db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
                if row:
                    return row[0]
        return default

    def set(self, key, value):
        with self.db() as db:
            db.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (key, value))

    def restored(self):
        with self.db() as db:
            return {r[0] for r in db.execute("SELECT identity FROM restored")}

    def known(self):
        """{path: identity} as written down, unchecked, and the pictures that are never to be read."""
        with self.db() as db:
            return dict(db.execute("SELECT path, identity FROM shots").fetchall()), {r[0] for r in db.execute("SELECT identity FROM left_out")}

    def add(self, path, identity, at, name, text):
        """A picture that was read where it is. It has no journal, as nothing was moved."""
        ticket = IN_PLACE + uuid.uuid4().hex
        with self.db() as db:
            db.execute("INSERT OR REPLACE INTO shots VALUES (?,?,?,?,?,?)", (ticket, str(path), name, at, text, identity))
        return ticket

    def leave_out(self, identity):
        with self.db() as db:
            db.execute("INSERT OR IGNORE INTO left_out VALUES (?)", (identity,))

    def forget_read(self):
        """Everything known of the pictures that were read where they are. What sorting needs stays, and so does which ones never to read."""
        if self.path.exists():
            with self.db() as db:
                db.execute("DELETE FROM shots WHERE ticket LIKE ?", (IN_PLACE + "%",))

    def entries(self, ticket=None, *, including_unavailable=False):
        if not self.path.exists():
            return []
        with self.db() as db:
            rows = db.execute("SELECT * FROM shots ORDER BY at DESC" if ticket is None else "SELECT * FROM shots WHERE ticket=?",
                              () if ticket is None else (ticket,)).fetchall()
            present = []
            for r in rows:
                path = Path(r["path"])
                try:
                    version_fs.parents(path)
                    if version_fs.identity(fs.stamp(path)) == r["identity"]:
                        present.append(r)
                        continue
                except FileNotFoundError:
                    pass
                except (OSError, version_fs.Unsafe):
                    if including_unavailable:
                        present.append(r)
                    continue  # inaccessible for now
                db.execute("DELETE FROM shots WHERE ticket=?", (r["ticket"],))
            return present

    def forget(self, keys=None, *, for_good=False):
        """`for_good`: the user deleted these, so the pictures aren't read again."""
        if not self.path.exists():
            return
        with self.db() as db:
            if keys is None:
                db.execute("DELETE FROM shots")
                db.execute("DELETE FROM restored")
                db.execute("DELETE FROM left_out")
                if db.execute("SELECT 1 FROM sqlite_master WHERE name='tidy'").fetchone():
                    db.execute("DELETE FROM tidy")
                return
            keys = list(keys)
            if for_good:
                db.executemany("INSERT OR IGNORE INTO left_out SELECT identity FROM shots WHERE ticket=?", ((k,) for k in keys))
            db.executemany("DELETE FROM shots WHERE ticket=?", ((k,) for k in keys))
            self._drop_journals(db, keys)

    @staticmethod
    def _drop_journals(db, keys):
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='tidy'").fetchone():
            db.executemany("DELETE FROM tidy WHERE ticket=?", ((k,) for k in keys))

    def forget_undo(self, keys):
        if self.path.exists():
            with self.db() as db:
                self._drop_journals(db, keys)

    def tickets(self, since=""):
        return outstanding(self.path, since)

    def move(self, path, mark, at, title, folder, text, now):
        root = path.parent
        key = version_fs.folder_key(root)
        try:
            group = fs.directory(root / folder)
        except FileNotFoundError:
            group = None
        # Leave room in both encodings for the suffix and a clash number.
        name = f"{title} - {at:%Y-%m-%d}{path.suffix}"
        name = plan._target(root, folder, group, name, set())
        move = plan.Move(path.name, mark, folder, folder, name)
        todo = plan.Plan(key, {folder: group}, {path.name: move}, [], [], [], set(), [], str(root), "screenshots")
        ticket = uuid.uuid4().hex
        with self.db() as db:
            # Before the rename: after a crash entries() accepts only the expected destination and file ID.
            db.execute("INSERT OR REPLACE INTO shots VALUES (?,?,?,?,?,?)",
                       (ticket, str(root / folder / name), name, at.timestamp(), text, version_fs.identity(mark)))
        log = Journal(self.path, ticket)
        if not moves.arrange(todo, log, now.isoformat(), "").done:
            self.forget([ticket])
            return None
        return ticket

    def original(self, ticket):
        log = Journal(self.path, ticket)
        return next(iter(log.read()["files"]), "")

    def undo(self, ticket):
        log = Journal(self.path, ticket)
        data = log.read()
        # Remember identity first: a restart between undo and cleanup must not sort it again.
        with self.db() as db:
            db.executemany("INSERT OR IGNORE INTO restored VALUES (?)",
                           ((version_fs.identity(fs.Stamp(*r["mark"])),) for r in data["files"].values()))
        version_fs.folder_key(Path(data["where"]))
        result = moves.undo(log)
        if result.left:
            return False
        self.forget([ticket])
        return True
