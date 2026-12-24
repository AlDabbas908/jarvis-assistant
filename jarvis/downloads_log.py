"""The durable side of a Downloads deed. One FULL commit can cover thousands of imminent renames.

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
    if not path.is_file():
        return []
    try:
        with closing(sqlite3.connect(path)) as db:
            return db.execute("SELECT ticket, started FROM tidy WHERE started > ? ORDER BY started", (since,)).fetchall()
    except sqlite3.Error:
        return []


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
