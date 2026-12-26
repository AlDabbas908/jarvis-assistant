"""“Sort my screenshots” and “find the screenshot with the bus times”. Only redacted text and local move tickets are kept."""
from __future__ import annotations

import atexit
import os
import re
import sqlite3
import sys
import threading
import time
from datetime import datetime

from . import downloads_fs as fs, screenshot_reader as reader, screenshot_words as words, version_fs
from .actions.pc import ActionError
from .actions.runner import confirm_reply, plain
from .conversation import unkept
from .screenshot_store import Store

ASK = "Shall I read each new screenshot on this computer, rename it and put it in a folder?"
UNAVAILABLE = "I couldn't read the screenshot text here. I'll use the app name when I have it, and the date."
POLL = 4
DISK = "I couldn't use the screenshot index. Check the disk and folder permissions."


class Screenshots:
    def __init__(self, brain, *, folders=reader.folders, read=reader.read, app=reader.front_app, now=datetime.now):
        self.brain, self.folders, self.read, self.app, self.now = brain, folders, read, app, now
        self.store = Store(version_fs.workspace(brain.cfg))
        self.lock, self.polling = threading.RLock(), threading.Lock()
        self.stop = threading.Event()
        self.thread = self.notify = None
        self.waiting, self.old = {}, {}
        self.last, self.choices, self.card = None, [], None
        self.sorted_turn = None
        self.pruned = 0
        self.since = 0
        try:
            initial = (brain.cfg.raw.get("screenshot_brain") or {}).get("enabled", False)
            kept = self.store.setting("since", None)
            if kept is None and initial:
                kept = self.now().timestamp()
                self.store.set("since", kept)
            self.since = kept or 0
            if brain.deeds.path:
                from .deeds import Deed, KEEP
                known = {d.tag for d in brain.deeds.items}
                for ticket, at, _ in self.store.tickets((self.now() - KEEP).isoformat()):
                    if ticket not in known:
                        brain.deeds.items.append(Deed(at, "sorted a screenshot", ticket, {"do": "screenshots", "ticket": ticket}, tag=ticket))
                brain.deeds.items.sort(key=lambda d: d.at)
                if brain.deeds.items and (brain.deeds.items[-1].how or {}).get("do") == "screenshots":
                    self.sorted_turn = brain.deeds.turn
        except (OSError, sqlite3.Error):
            self.since = 0

    def start(self, notify):
        self.notify = notify
        atexit.register(self.close)
        self._start()

    def _start(self):
        if not self.since or not self.notify or not self.brain.files or self.thread and self.thread.is_alive():
            return
        stop = self.stop = threading.Event()

        def work():
            reader.background()
            while not stop.wait(POLL):
                try:
                    line = self.poll()
                    if line and not stop.is_set():
                        self.notify(line)
                except (OSError, sqlite3.Error, version_fs.Unsafe):
                    continue

        self.thread = threading.Thread(target=work, daemon=True, name="Sort screenshots")
        self.thread.start()

    def close(self):
        self.stop.set()

    def _pause(self):
        return not self.brain.files or getattr(self.brain.gaming, "playing", None) or version_fs.saving_power() or reader.low_battery()

    def _candidates(self, old=False):
        for root in self.folders():
            try:
                version_fs.folder_key(root)
                for path in root.iterdir():
                    if path.suffix.casefold() not in reader.EXTENSIONS:
                        continue
                    try:
                        st = path.lstat()
                        born = getattr(st, "st_birthtime", st.st_ctime if sys.platform == "win32" else st.st_mtime)
                        if not old and born < self.since and path not in self.old:
                            continue
                        if not fs.protected(path.name, st) and reader.system_named(path):
                            yield path, fs.stamp(path, st), born
                    except OSError:
                        continue
            except (OSError, version_fs.Unsafe):
                continue

    def poll(self):
        """Observe two unchanged stamps, then read at most one settled screenshot. Tests drive this by hand."""
        if not self.since or self._pause() or not self.polling.acquire(False):
            return ""
        try:
            with self.lock:
                since = self.since
                if not since:
                    return ""
                if time.monotonic() >= self.pruned:
                    self.store.entries()
                    self.pruned = time.monotonic() + 300
                ignored = self.store.restored()
                previous, self.waiting = self.waiting, {}
                ready = []
                for path, mark, born in self._candidates():
                    if born < since and self.old.get(path) != mark or version_fs.identity(mark) in ignored:
                        continue
                    if not mark.size or not os.access(path, os.W_OK) or not os.access(path.parent, os.W_OK):
                        continue
                    was = previous.get(path)
                    app = was[1] if was else ""
                    if not was and 0 <= self.now().timestamp() - born < 12:
                        try:
                            app = self.app()
                        except (ImportError, OSError):
                            app = ""
                    self.waiting[path] = (mark, app)
                    if was and was[0] == mark and self.now().timestamp() - mark.modified / 1e9 >= 2 and not words.blocked(app):
                        ready.append((path, mark, born, app))
            for path, mark, born, app in ready:
                if self.since != since or self._pause():
                    break
                try:
                    fs.available(path)
                    data = reader.pixels(path, mark) if mark.size <= 64 * 1024**2 else None
                except OSError:
                    continue
                if self.since != since:
                    return ""
                try:
                    raw = self.read(data) if data else None
                except Exception:
                    raw = None
                title, folder, text = words.describe(raw or "", app)
                with self.lock:
                    if self.since != since or self._pause() or self.waiting.get(path) != (mark, app):
                        return ""
                    try:
                        ticket = self.store.move(path, mark, datetime.fromtimestamp(born), title, folder, text, self.now())
                    except OSError:
                        continue
                    if not ticket:
                        continue
                    self.sorted_turn = self.brain.deeds.turn
                    self.old.pop(path, None)
                    self.waiting.pop(path, None)
                    self.brain.deeds.did("sorted a screenshot", {"do": "screenshots", "ticket": ticket}, tag=ticket, group=ticket)
                    if not raw and not self.store.setting("warned"):
                        self.store.set("warned", 1)
                        return UNAVAILABLE
                    return ""
            return ""
        finally:
            self.polling.release()

    def rows(self):
        from .known import _day, _row
        with self.lock:
            return [_row(r["ticket"], r["name"], _day(r["at"])) for r in self.store.entries(including_unavailable=True)]

    def forget(self, keys=None):
        with self.lock:
            if keys is None and self.since:
                # Forget work already waiting, including the IDs that stop restored pictures being sorted again.
                self.since = self.now().timestamp()
                self.store.set("since", self.since)
            self.store.forget(keys)
            if keys is None:
                self.old.clear()
                self.waiting.clear()
            self._clear()

    def _clear(self):
        self.last, self.choices, self.card = None, [], None
        if self.brain.stage:
            self.brain.stage.forget_card("screenshots")

    def _switch(self, on):
        with self.lock:
            since = self.now().timestamp() if on else 0
            if on:
                self.store.set("since", since)
            self.since = since
            self.old.clear()
            self.waiting.clear()
            if on:
                self._start()
                return "I'll sort new screenshots, sir."
            self.close()
            self.thread = None
            self._clear()
            try:
                self.store.set("since", 0)
            except (OSError, sqlite3.Error):
                return "I've stopped for now, but I couldn't save the switch for next time."
            return "I've stopped sorting screenshots, sir."

    def _here(self):
        b = self.brain
        return not (b.away_speaker or b.on_schedule or b.perhaps_not_me or b.always_allow.standing_in or
                    b.actions and b.actions.last_moment.source == "computer")

    def _ask(self, question, run):
        hands = self.brain.actions
        def confirmed():
            if not self._here():
                return "Answer me on this computer."
            try:
                return run()
            except (OSError, sqlite3.Error, version_fs.Unsafe):
                return DISK

        hands._ask(question, confirmed, themselves=True)

        def adjust(text):
            if confirm_reply(text, asked=question) == "yes" and not re.fullmatch(r"yes(?: please)?|yep|yeah|sure|ok(?:ay)?|go ahead|do it|please do", plain(text).casefold()):
                return question
            return None

        hands.pending.adjust = adjust
        return question

    def _show(self, title, text):
        self.card = {"title": title, "text": unkept(text), "key": "screenshots", "private": True}
        if self.brain.stage:
            self.brain.stage.put_up(**self.card)

    def _recent(self):
        return self.last and self.brain.deeds.turn <= self.last[1] + 1 and time.monotonic() - self.last[2] < 90

    def _offer(self, ticket):
        rows = self.store.entries(ticket)
        if not rows:
            return "That screenshot is no longer there."
        self.last = (ticket, self.brain.deeds.turn, time.monotonic())
        def open_it():
            with self.lock:
                rows = self.store.entries(ticket) if self.since else []
                if not rows:
                    return "That screenshot is no longer available."
                try:
                    self.brain.files.opener(rows[0]["path"])
                except (OSError, ActionError):
                    return "I couldn't open that screenshot."
                self.last = (ticket, self.brain.deeds.turn, time.monotonic())
                return "Opening that screenshot, sir."

        question = "Shall I open the first one?" if len(self.choices) > 1 and ticket == self.choices[0] else "Shall I open that screenshot?"
        return self._ask(question, open_it)

    def undo(self, how):
        if not self._here():
            raise ActionError("Ask me to put screenshots back on this computer.")
        with self.lock:
            try:
                if self.store.undo(how["ticket"]):
                    self._clear()
                    return "The screenshot is back under its old name."
            except (OSError, sqlite3.Error, version_fs.Unsafe):
                pass
            raise ActionError("I couldn't put that screenshot back. Check that it hasn't changed and its old name is free.")

    def handle(self, text):
        action, what = words.command(text)
        if not action or action in ("pick", "read") and not self._recent():
            return None
        if action == "before" and not self._recent() and not (
                self.sorted_turn is not None and self.brain.deeds.turn <= self.sorted_turn + 1 and self.brain.deeds.items and
                not self.brain.deeds.items[-1].undone and (self.brain.deeds.items[-1].how or {}).get("do") == "screenshots"):
            return None
        if self.brain.pipelines and (self.brain.pipelines.match(text) or self.brain.pipelines.teaching(text)):
            return None
        if not self._here():
            return "Ask me about screenshots on this computer."
        if not self.brain.actions or not self.brain.files and action != "off":
            return "File access is switched off."
        with self.lock:
            self.brain.actions.moved_on()
            self.brain.actions.trace = []
            if self.brain.files:
                self.brain.files.moved_on()
            self.card = None
            try:
                return self._request(action, what)
            except (OSError, sqlite3.Error, version_fs.Unsafe):
                return DISK

    def _request(self, action, what):
        if action == "off":
            return self._switch(False) if self.since else "Screenshot sorting is off."
        if action == "undo":
            self.old.clear()
            self.waiting.clear()
            count = left = 0
            for ticket, _, _ in reversed(self.store.tickets()):
                try:
                    self.undo({"ticket": ticket})
                    self.brain.deeds.taken_back(tag=ticket)
                    count += 1
                except ActionError:
                    left += 1
            if count:
                self.brain.deeds._save()
            return (f"I put {count} back." if count else "There were none I could put back.") + (f" I left {left} in place." if left else "")
        if action in ("before", "original"):
            if self._recent():
                ticket = self.last[0]
            elif tickets := self.store.tickets():
                ticket = tickets[-1][0]
            else:
                return "I haven't kept an old screenshot name."
            try:
                name = self.store.original(ticket)
            except OSError:
                return "I haven't kept its old name."
            self._show("Original screenshot name", name)
            return "I've put its old name on the screen."
        if not self.since:
            if sys.platform not in ("darwin", "win32"):
                return "I can sort screenshots on Windows and Mac."

            def enable():
                with self.lock:
                    said = self._switch(True)
                    return self._request("old", "") if action == "old" else said

            return self._ask(ASK, enable)
        if action == "on":
            return "I'm already sorting new screenshots."
        if action == "old":
            ignored = self.store.restored()
            batch = {p: m for p, m, born in self._candidates(True) if born < self.since and version_fs.identity(m) not in ignored}
            if not batch:
                return "There are no older screenshots to sort."

            def approve():
                with self.lock:
                    self.old.update(batch)
                return "I'll sort those screenshots as they settle."

            return self._ask(f"I found {len(batch)} older screenshot{'s' if len(batch) != 1 else ''}. Shall I sort them?", approve)
        if action == "read":
            rows = self.store.entries(self.last[0])
            return unkept(rows[0]["text"][:1500]) if rows and rows[0]["text"] else "There's no text I can read from that one."
        if action == "find":
            items = self.store.entries()
            try:
                self.choices = words.matches(what, items, self.now())
            except (ValueError, OverflowError):
                return "I couldn't make out that date."
            if not self.choices:
                self._clear()
                return "I couldn't find a screenshot that matches."
            by_id = {r["ticket"]: r for r in items}
            if len(self.choices) == 1:
                best = by_id[self.choices[0]]
                self._show("Matching screenshot", best["name"] + "\n" + best["text"][:300])
            else:
                self._show("Matching screenshots", "\n".join(f"{i}. {by_id[k]['name']}" for i, k in enumerate(self.choices, 1)))
            return self._offer(self.choices[0])
        if what >= len(self.choices):
            return "There aren't that many matches."
        rows = self.store.entries(self.choices[what])
        if rows:
            self._show("Selected screenshot", rows[0]["name"])
        return self._offer(self.choices[what])
