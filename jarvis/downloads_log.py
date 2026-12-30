"""The durable side of a deed that tidied a folder. One FULL commit can cover thousands of imminent renames.

The ordinary deeds list contains only a ticket. If power went out before even that was saved,
the ticket can be reconstructed from here. The paths themselves stay in this local undo journal.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path


def _workspace(cfg):
    return cfg.path(cfg.codex.get("workspace", "./workspace"))


def journal(deeds) -> Path:
    path = deeds.path or _workspace(deeds.brain.cfg) / ".jarvis_deeds.json"
    return path.with_suffix(".downloads.sqlite3")


def outstanding(path: Path, since: str):
    """(ticket, when, which folder) of each tidy-up that can still be undone."""
    if not path.is_file():
        return []
    try:
        with closing(sqlite3.connect(path)) as db:
            rows = db.execute("SELECT ticket, started, data FROM tidy WHERE started > ? ORDER BY started", (since,)).fetchall()
            return [(ticket, at, json.loads(data).get("called", "Downloads")) for ticket, at, data in rows]
    except (sqlite3.Error, ValueError):
        return []


def forget_undo(path: Path, tickets):
    if path.is_file():
        with closing(sqlite3.connect(path)) as db, db:
            db.executemany("DELETE FROM tidy WHERE ticket=?", ((t,) for t in tickets))


class Journal:
    def __init__(self, path, ticket):
        self.path, self.ticket = path, ticket

    def begin(self, at: str, since: str, data: dict):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("CREATE TABLE IF NOT EXISTS tidy (ticket TEXT PRIMARY KEY, started TEXT, data TEXT)")
            db.execute("DELETE FROM tidy WHERE started <= ?", (since,))
            db.execute("INSERT INTO tidy VALUES (?, ?, ?)", (self.ticket, at, json.dumps(data)))
            db.commit()

    def read(self):
        if not self.path.is_file():
            raise OSError("missing journal")
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT data FROM tidy WHERE ticket = ?", (self.ticket,)).fetchone()
            if not row:
                raise OSError("unknown tidy-up")
            return json.loads(row[0])

    def save(self, data):
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("PRAGMA synchronous=FULL")
            if data["files"] or data["made"]:
                changed = db.execute("UPDATE tidy SET data = ? WHERE ticket = ?", (json.dumps(data), self.ticket))
            else:
                changed = db.execute("DELETE FROM tidy WHERE ticket = ?", (self.ticket,))
            if not changed.rowcount:
                raise OSError("unknown tidy-up")
            db.commit()
