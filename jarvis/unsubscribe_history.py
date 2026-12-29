"""Local receipts. Commit a unique claim *before* any contact, including an Outlook Send."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
from contextlib import closing

_LOCK = threading.RLock()
FILE = ".jarvis_newsletters.sqlite"


def identity(*parts):
    # No message text, address, subject, token, or unsubscribe URL in the database.
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


class History:
    def __init__(self, cfg):
        self.path = cfg.path(cfg.codex.get("workspace", "./workspace")) / FILE if cfg else None
        self._temporary = {}  # a runner without a workspace

    def records(self):
        with _LOCK:
            if self.path is None:
                return self._temporary.copy()
            if not self.path.exists():
                return {}
            with closing(sqlite3.connect(self.path)) as db:
                return {key: (state, at) for key, state, at in db.execute("SELECT id, state, stamp FROM receipts")}

    def claim(self, key, state="unknown"):
        with _LOCK:
            at = time.time()
            if self.path is None:
                if key in self._temporary:
                    return False
                self._temporary[key] = state, at
                return True
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute("CREATE TABLE IF NOT EXISTS receipts (id TEXT PRIMARY KEY, state TEXT NOT NULL, stamp REAL NOT NULL)")
                return db.execute("INSERT OR IGNORE INTO receipts VALUES (?, ?, ?)", (key, state, at)).rowcount == 1

    def result(self, key, state):
        with _LOCK:
            if self.path is None:
                self._temporary[key] = state, self._temporary[key][1]
            else:
                with closing(sqlite3.connect(self.path)) as db, db:
                    db.execute("UPDATE receipts SET state=? WHERE id=? AND state='unknown'", (state, key))

    def forget(self):
        with _LOCK:
            if self.path is None:
                self._temporary.clear()
            else:
                self.path.unlink(missing_ok=True)


def history(brain):
    if not hasattr(brain, "newsletter_history"):
        brain.newsletter_history = History(getattr(brain, "cfg", None))
    return brain.newsletter_history
