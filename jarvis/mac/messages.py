"""One-to-one Apple Messages. Automation can send without permission to read chat.db."""
from __future__ import annotations

import hashlib
import re
import sqlite3
import threading
import time
from contextlib import closing
from pathlib import Path

from . import ask_to_allow, osa
from ..actions.pc import ActionError
from ..conversation import cut, unkept
from ..later import Marks
from ..secrets_out import without_secrets

NO_MAC = "I need a Mac running Jarvis for Messages. You can ask me to use WhatsApp instead."
SEND = """set addressToUse to item 1 of argv
set wordsToSend to item 2 of argv
tell application "Messages"
    set myAccount to first account whose service type is iMessage
    set targetPerson to participant addressToUse of myAccount
    send wordsToSend to targetPerson
end tell"""

# A group can have just one remaining member. Require both the direct chat style
# and exactly one participant. Never fall back to looking at all messages.
DIRECT = """
    FROM message m
    JOIN chat_message_join j ON j.message_id = m.ROWID
    JOIN chat c ON c.ROWID = j.chat_id
    JOIN chat_handle_join p ON p.chat_id = c.ROWID
    JOIN handle h ON h.ROWID = p.handle_id
    WHERE c.style = 45 AND (SELECT count(*) FROM chat_handle_join WHERE chat_id = c.ROWID) = 1
"""
_PRIVATE = re.compile(r"\b(?:codes?|pass\s*(?:words?|codes?)|pin|otp|2fa|mfa|bank\w*|verif\w*|authenticat\w*|sign[ -]?in|log[ -]?in|one[ -]?time|security|do not share)\b", re.I)


def sensitive(text):
    # Check the whole message before shortening it. Cover unlabelled and spaced digits too.
    return bool(_PRIVATE.search(text) or sum(c.isdigit() for c in text) >= 4 or without_secrets(text) != text)


def _body(text, archive):
    """Recent macOS versions sometimes leave text NULL. Read only the length-prefixed
    UTF-8 NSString, never instantiate objects from somebody else's archive."""
    if isinstance(text, str) and text:
        return text
    if not isinstance(archive, bytes):
        return ""
    _, marker, tail = archive.partition(b"NSString\x01\x94\x84\x01+")
    if not marker or not tail:
        return ""
    n, data = tail[0], tail[1:]
    if n in (0x81, 0x82):
        width = 2 if n == 0x81 else 4
        n, data = int.from_bytes(data[:width], "little"), data[width:]
    if n > len(data):
        return ""
    try:
        return data[:n].decode("utf-8")
    except UnicodeDecodeError:
        return ""


def _archive(db):
    return "m.attributedBody" if any(col[1] == "attributedBody" for col in db.execute("PRAGMA table_info(message)")) else "NULL"


class MacMessages:
    def __init__(self, path=None, run=osa, sleep=time.sleep, *, marks=None):
        self.path = path or Path.home() / "Library/Messages/chat.db"
        self.run, self.sleep = run, sleep
        self.reading = False
        self.reader = None
        self._lock = threading.Lock()
        self._attempts = Marks(marks)

    def _open(self):
        if not self.reading:
            raise PermissionError()
        db = sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)
        deadline = time.monotonic() + 5
        db.set_progress_handler(lambda: int(time.monotonic() > deadline), 2000)
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 2 * 1024 * 1024)
        return db

    def unread(self, contacts):
        try:
            with closing(self._open()) as db:
                archive = _archive(db)
                rows = db.execute(f"SELECT h.id, m.text, {archive}" + DIRECT + """
                    AND m.is_from_me = 0 AND m.is_read = 0 AND m.handle_id = h.ROWID
                    ORDER BY m.ROWID DESC LIMIT 10""").fetchall()
        except (sqlite3.Error, OSError):
            self.reading = False
            return ask_to_allow("read Messages", "Full Disk Access") + " You can still send texts."
        if not rows:
            return "No new one-to-one texts."
        known = contacts.all()
        lines = []
        for address, text, archive in rows:
            names = [p.name for p in known if p.phone and "+" + p.phone == address]
            who = names[0] if len(names) == 1 else "an unknown sender"
            body = _body(text, archive)
            if not body:
                body = "Open Messages to see this one."
            elif sensitive(body):
                body = "I've left out a private text."
            lines.append(f"From {who}: {cut(body, 1500, '… That is only the start of it.')}")
        return unkept("\n".join(lines))

    def _last(self):
        if self.reading:
            try:
                with closing(self._open()) as db:
                    return db.execute("SELECT coalesce(max(ROWID), 0) FROM message").fetchone()[0]
            except (OSError, sqlite3.Error):
                pass
        return None

    def _check(self, before, address, text):
        if before is None:
            return ""
        try:
            with closing(self._open()) as db:
                archive = _archive(db)
                for delay in (0, .25, .75, 1.5):
                    if delay:
                        self.sleep(delay)
                    rows = db.execute(f"SELECT m.text, {archive}, m.is_sent, m.error" + DIRECT + """
                        AND m.is_from_me = 1 AND m.ROWID > ? AND h.id = ?""", (before, address))
                    for words, blob, sent, error in rows:
                        if _body(words, blob) == text:
                            if error:
                                return "failed"
                            if sent:
                                return "sent"
        except (OSError, sqlite3.Error):
            pass
        return ""

    def send(self, phone, text, *, ready=lambda: True):
        """A timeout can occur after send. Poll for evidence, never submit again."""
        if not re.fullmatch(r"[1-9][0-9]{8,14}", phone) or not text.strip() or without_secrets(str(text)) != str(text):
            raise ActionError("I need one number and a message I can safely read back.")
        address = "+" + phone
        if not self._lock.acquire(blocking=False):
            raise ActionError("Messages is still handling another text. Ask again when it finishes.")
        try:
            # Claim before the Apple event, even across restarts. Save no words or number.
            key = hashlib.sha256(f"{address}\n{text}".encode()).hexdigest()
            try:
                self._attempts.tidy(keep=600)
                if not self._attempts.take(key):
                    return "again"
            except OSError as e:
                raise ActionError("I couldn't record the attempt, so I haven't sent it.") from e
            before = self._last()
            if not ready():
                self._attempts.let_go(key)
                raise ActionError("The device or contact changed. I haven't sent the text.")
            try:
                self.run(SEND, address, str(text))
            except ActionError as exc:
                if "Automation" in str(exc):  # macOS refused the Apple event
                    self._attempts.let_go(key)
                    raise
                return self._check(before, address, text)
            except OSError:
                return self._check(before, address, text)
            return self._check(before, address, text) or ("given" if before is None else "")  # it may not read there, and took it without an error
        finally:
            self._lock.release()
