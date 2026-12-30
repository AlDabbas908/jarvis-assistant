"""“Sort my screenshots” and “find the screenshot with the bus times”. Only redacted text and local move tickets are kept.

Two things, each with a yes of its own: sorting names and moves new pictures, and searching reads all of them where they are."""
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
from .conversation import cut, unkept
from .screenshot_store import IN_PLACE, Store

ASK = "Shall I read each new screenshot on this computer, rename it and put it in a folder?"
UNAVAILABLE = "I couldn't read the screenshot text here. I'll use the app name when I have it, and the date."
COVERED = "You're sharing your screen, so I won't put a screenshot on it. Ask me again when you're done."
POLL = 4
RESCAN = 60           # seconds between looks for pictures that came without the folder changing
STILL_WANTED = 3600   # seconds after which a picture that turns up is no longer worth saying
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
        self.batch, self.stuck = 0, 0   # how many older ones a yes was given for, and looks in a row that moved none of them
        self.busy = False               # there is more to do at once, so the watcher doesn't wait
        self.queue, self.failed = [], set()  # what is still to be read where it is, newest last, and what couldn't be
        self.scanned, self.seen = float("-inf"), None
        self.unable = False
        self.roots, self.polled = (float("-inf"), []), float("-inf")
        self.wanted = self.found = None  # (what was asked for, when, on which day)
        self.since = self.looking = 0
        try:
            initial = (brain.cfg.raw.get("screenshot_brain") or {}).get("enabled", False)
            kept = self.store.setting("since", None)
            if kept is None and initial:
                kept = self.now().timestamp()
                self.store.set("since", kept)
            self.since = kept or 0
            self.looking = self.store.setting("looking")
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
            self.since = self.looking = 0

    def start(self, notify):
        self.notify = notify
        atexit.register(self.close)
        self._start()

    def _start(self):
        if not (self.since or self.looking) or not self.notify or not self.brain.files or self.thread and self.thread.is_alive():
            return
        stop = self.stop = threading.Event()

        def work():
            reader.background()
            while not stop.wait(min(POLL, .2) if self.busy else POLL):
                self.busy = False
                due = self.batch or time.monotonic() - self.polled >= POLL
                if due:
                    self.polled = time.monotonic()
                for step in (self.poll, self.look) if due else (self.look,):
                    try:
                        line = step()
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

    def _roots(self):
        if time.monotonic() - self.roots[0] >= RESCAN:
            self.roots = time.monotonic(), self.folders()  # a Mac starts a program to say it
        return self.roots[1]

    def _candidates(self, old=False):
        for root in self._roots():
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
                if self.batch and (not self.old or self.stuck >= 5):
                    return self._old_done()
                self.stuck += 1
                ignored = self.store.restored() | self.store.known()[1]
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
                    if self.old.pop(path, None):
                        self.stuck, self.busy = 0, True
                    self.waiting.pop(path, None)
                    self.brain.deeds.did("sorted a screenshot", {"do": "screenshots", "ticket": ticket}, tag=ticket, group=ticket)
                    if not raw and not self.store.setting("warned"):
                        self.store.set("warned", 1)
                        return UNAVAILABLE
                    return ""
            return ""
        finally:
            self.polling.release()

    def _old_done(self):
        left, done = len(self.old), self.batch - len(self.old)
        self.batch = self.stuck = 0
        self.old.clear()
        rest = f" I left {left} where {'it was' if left == 1 else 'they were'}." if left else ""
        if not done:
            return "I couldn't move any of the older screenshots."
        return f"I've sorted {done} older screenshot{'s' if done != 1 else ''}.{rest} Say “put my screenshots back” to undo that."

    def _in_place(self):
        """(born, path, identity) of each screenshot that could be read where it is and hasn't been. Nothing is opened."""
        known, left_out = self.store.known() if self.store.path.exists() else ({}, set())
        restored = self.store.restored() if self.since else set()
        found = {}
        for root in self._roots():
            try:
                version_fs.folder_key(root)
                places = [root, *(p for p in root.iterdir() if p.is_dir() and not p.is_symlink())]
            except (OSError, version_fs.Unsafe):
                continue
            for place in places:
                try:
                    version_fs.folder_key(place)
                    for path in place.iterdir():
                        if path.suffix.casefold() not in reader.EXTENSIONS:
                            continue
                        try:
                            st = path.lstat()
                            identity = f"{st.st_dev}:{st.st_ino}:{getattr(st, 'st_birthtime_ns', 0)}"  # as version_fs.identity has it
                            if known.get(str(path)) == identity or identity in left_out or identity in self.failed or fs.protected(path.name, st) or not reader.is_one(path):
                                continue
                            born = getattr(st, "st_birthtime", st.st_ctime if sys.platform == "win32" else st.st_mtime)
                            if place == root and self.since and born >= self.since and identity not in restored and reader.system_named(path):
                                continue  # sorting reads that one
                            found[identity] = (born, path, identity)
                        except OSError:
                            continue
                except (OSError, version_fs.Unsafe):
                    continue
        return sorted(found.values())

    def _changed(self):
        now = []
        for root in self._roots():
            try:
                now.append(root.stat().st_mtime_ns)
            except OSError:
                now.append(0)
        return now

    def look(self):
        """Read one screenshot where it is, the newest first. Tests drive this by hand."""
        if not self.looking or self.unable or self._pause() or not self.polling.acquire(False):
            return ""
        try:
            with self.lock:
                looking = self.looking
                if not looking:
                    return ""
                changed = self._changed()  # also while others wait: a new one comes first, while the app it was taken in is known
                if changed != self.seen or not self.queue and time.monotonic() - self.scanned >= RESCAN:
                    self.queue, self.seen, self.scanned = self._in_place(), changed, time.monotonic()
                if not self.queue:
                    return self._read_all()
                born, path, identity = self.queue.pop()
                self.busy = True
            app = ""
            if 0 <= self.now().timestamp() - born < 12:
                try:
                    app = self.app()
                except (ImportError, OSError):
                    pass
                if words.blocked(app):
                    self.store.leave_out(identity)
                    return ""
            try:
                version_fs.parents(path)
                mark = fs.stamp(path)
                if version_fs.identity(mark) != identity or 0 <= time.time() - mark.modified / 1e9 < 2:
                    self.seen = self.busy = None  # still being written: looked for again next time
                    return ""
                fs.available(path)
                data = reader.pixels(path, mark) if 0 < mark.size <= 64 * 1024**2 else None
            except (OSError, version_fs.Unsafe):
                data = None
            try:
                raw = self.read(data) if data else None
            except Exception:
                raw = None
            with self.lock:
                if self.looking != looking:
                    return ""
                if raw is None:
                    self.failed.add(identity)
                    if data and len(self.failed) >= 3 and not self.store.known()[0]:
                        self.unable, self.wanted, self.queue = True, None, []
                        return "I couldn't read the writing in your screenshots here. The computer's own text reader isn't working."
                    return ""
                title, _, text = words.describe(raw, app)
                ticket = self.store.add(path, identity, born, f"{title} ({path.name})", text)
                if self._still_wanted() and self._matching(self.wanted[0], self.wanted[2], ticket)[:2] == ([ticket], False):
                    return self._turned_up()
            return ""
        finally:
            self.polling.release()

    def _still_wanted(self):
        if self.wanted and time.monotonic() - self.wanted[1] > STILL_WANTED:
            self.wanted = None
        return self.wanted

    def _turned_up(self):
        self.found, self.wanted = (self.wanted[0], time.monotonic(), self.wanted[2]), None
        return "I've found a screenshot that fits. Say “show me that screenshot” to see it."

    def _read_all(self):
        """Everything has been read. The answer to what was asked for meanwhile, if it hasn't been found."""
        if not self._still_wanted():
            return ""
        if self._matching(self.wanted[0], self.wanted[2])[0]:
            return self._turned_up()
        self.wanted = None
        left = f" There {'was one' if len(self.failed) == 1 else f'were {len(self.failed)}'} I couldn't read." if self.failed else ""
        return "I've read all your screenshots, and none of them matches." + left

    def _matching(self, what, now, ticket=None):
        """(tickets, whether they are only pictures with that kind of secret in them, the rows)"""
        items = self.store.entries(ticket)
        if found := words.matches(what, items, now):
            return found, False, items
        return words.with_secrets(what, items, now), True, items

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
            self.store.forget(keys, for_good=True)
            if keys is None:
                self.old.clear()
                self.waiting.clear()
                self.batch = 0
                self._look_no_more()  # or he would read them all again
            self._clear()

    def _clear(self):
        self.last, self.choices, self.card = None, [], None
        if self.brain.stage:
            self.brain.stage.forget_card("screenshots")

    def _look_no_more(self):
        self.looking, self.queue, self.wanted, self.found, self.seen = 0, [], None, None, None
        self.failed.clear()
        if self.store.path.exists():
            self.store.set("looking", 0)

    def _look_through(self, what=""):
        """Ask to read them where they are, and then go on with `what`."""
        if sys.platform not in ("darwin", "win32"):
            return "I can search screenshots on Windows and Mac."
        n = len(self._in_place())
        if not n and not self.since:
            return "I couldn't find any screenshots on this computer."

        def begin():
            with self.lock:
                self.store.set("looking", 1)
                self.looking, self.unable, self.seen = self.now().timestamp(), False, None
                self.wanted = (what, time.monotonic(), self.now()) if what else None
                self._start()
                return self._reading() + (" I'll tell you when I find it." if what else " Ask me for one whenever you like.")

        them = "your screenshot" if n == 1 else f"your {n} screenshots" if n else "your screenshots"
        return self._ask(f"I can read {them} on this computer, and new ones as you take them. Nothing is moved or sent anywhere. Shall I?", begin)

    def _reading(self):
        return "I'll read them once you're out of the game or the battery isn't low." if self._pause() else "I'm reading them now, newest first."

    def covered(self):
        share, stage = getattr(self.brain, "screen_share", None), self.brain.stage
        return bool(share and share.on or stage and stage.presenting)

    def _switch(self, on):
        with self.lock:
            since = self.now().timestamp() if on else 0
            if on:
                self.store.set("since", since)
            self.since = since
            self.old.clear()
            self.waiting.clear()
            self.batch = 0
            self.seen = None
            if on:
                self._start()
                old = sum(born < since for _, _, born in self._candidates(True))
                return "I'll sort new screenshots, sir." + (f" For the {old} already there, say “sort my old screenshots too”." if old else "")
            self.close()
            self.thread = None
            self._clear()
            self._start()  # searching goes on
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
                if self.covered():
                    return COVERED
                rows = self.store.entries(ticket) if self.since or self.looking else []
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
        if action == "found" and not (self.found and time.monotonic() - self.found[1] < STILL_WANTED):
            return None
        if action == "before" and not self._recent() and not (
                self.sorted_turn is not None and self.brain.deeds.turn <= self.sorted_turn + 1 and self.brain.deeds.items and
                not self.brain.deeds.items[-1].undone and (self.brain.deeds.items[-1].how or {}).get("do") == "screenshots"):
            return None
        if self.brain.pipelines and (self.brain.pipelines.match(text) or self.brain.pipelines.teaching(text)):
            return None
        if not self._here():
            return "Ask me about screenshots on this computer."
        if not self.brain.actions or not self.brain.files and action not in ("off", "unlook"):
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
        from .known import _day
        if action in ("find", "found", "pick", "before", "original") and self.covered():
            return COVERED
        if action == "unlook":
            if not self.looking:
                return "I'm not reading your screenshots." if not self.since else "I only read the ones I sort. Say “stop sorting my screenshots” to end that."
            self._look_no_more()
            self.store.forget_read()
            self._clear()
            return "I've stopped, and forgotten what I had read in them. The pictures are where they were."
        if action == "look":
            return self._look_through() if not self.looking else "I already do. Ask me for the one you want."
        if action == "off":
            return self._switch(False) if self.since else "Screenshot sorting is off."
        if action == "undo":
            self.old.clear()
            self.waiting.clear()
            self.batch = 0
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
                if ticket.startswith(IN_PLACE):
                    return "I haven't renamed that one."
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
        if not self.since and action in ("on", "old"):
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
            ignored = self.store.restored() | self.store.known()[1]
            batch = {p: m for p, m, born in self._candidates(True) if born < self.since and version_fs.identity(m) not in ignored}
            if not batch:
                return "There are no older screenshots to sort."

            def approve():
                with self.lock:
                    self.old.update(batch)
                    self.batch, self.stuck, self.busy = len(self.old), 0, True
                return "I'll sort those screenshots as they settle."

            return self._ask(f"I found {len(batch)} older screenshot{'s' if len(batch) != 1 else ''}. Shall I sort them?", approve)
        if action == "read":
            rows = self.store.entries(self.last[0])
            return unkept(cut(rows[0]["text"], 1500, "… That's only the start of it.")) if rows and rows[0]["text"] else "There's no text I can read from that one."
        if action in ("find", "found"):
            now = self.now()
            if action == "found":
                (what, _, now), self.found = self.found, None
            try:
                words.matches(what, [], now)  # a date that can't be is said before anything is asked
                if not self.since and not self.looking:
                    return self._look_through(what)
                self.choices, secret, items = self._matching(what, now)
            except (ValueError, OverflowError):
                return "I couldn't make out that date."
            if not self.choices:
                self._clear()
                left = len(self._in_place())
                if left and not self.looking:
                    return f"It isn't among the ones I've sorted. {self._look_through(what)}"
                if left and not self.unable:
                    self.wanted, self.seen = (what, time.monotonic(), now), None
                    return f"I haven't found it yet, but there {'is one' if left == 1 else f'are {left}'} I haven't read. {self._reading()} I'll tell you if it turns up."
                return "I couldn't find a screenshot that matches."
            self.wanted = None
            by_id = {r["ticket"]: r for r in items}
            if secret:
                self._show("With a password, code or card number in them", "\n".join(f"{i}. {by_id[k]['name']}, {_day(by_id[k]['at'])}" for i, k in enumerate(self.choices, 1)))
                return "I keep no words from pictures with a password or code in them, so I can't tell which it is, but I know which ones have one. " + self._offer(self.choices[0])
            if len(self.choices) == 1:
                best = by_id[self.choices[0]]
                self._show("Matching screenshot", best["name"] + "\n" + best["text"][:300])
            else:
                self._show("Matching screenshots", "\n".join(f"{i}. {by_id[k]['name']}, {_day(by_id[k]['at'])}" for i, k in enumerate(self.choices, 1)))
            return self._offer(self.choices[0])
        if what >= len(self.choices):
            return "There aren't that many matches."
        rows = self.store.entries(self.choices[what])
        if rows:
            self._show("Selected screenshot", rows[0]["name"])
        return self._offer(self.choices[what])
