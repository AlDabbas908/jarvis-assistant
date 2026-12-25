"""“How did my essay look yesterday?” The working document is never the one opened for a look back."""
from __future__ import annotations

import atexit
import re
import sqlite3
import threading
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

from . import version_fs as fs, version_restore as back
from .actions.pc import ActionError
from .actions.runner import confirm_reply, plain
from .conversation import unkept
from .files import ANSWER_SECONDS
from .version_diff import compare, size
from .version_store import Store
from .version_watch import Watcher, current, drafts, follow, indexed, observed
from .version_words import Match, matching, pick, understand


@dataclass
class Answer:
    say: str
    card: dict | None = None
    yes: object = None
    choices: tuple = ()
    deed: tuple = ()


def _card(title, lines):
    return {"title": title, "text": unkept("\n".join(lines)[:11_800]), "key": "versions"}


class Versions:
    def __init__(self, brain, now=datetime.now):
        self.brain, self.now = brain, now
        settings = brain.cfg.raw.get("versions") or {}
        self.enabled = settings.get("enabled", True)
        try:
            limit = max(1, int(settings.get("limit_mb", 2048)))
        except (TypeError, ValueError):
            limit = 2048
        self.store = Store(fs.workspace(brain.cfg) / "versions", limit * 1024**2, now)
        self.watcher = Watcher(brain, self.store)
        self.watcher.enabled = self.enabled
        self.card, self.ready, self.last = None, None, None
        self.busy = False
        self.previews = {}
        if brain.deeds.path:
            self._recover(brain.deeds)

    def _recover(self, deeds):
        from .deeds import Deed, KEEP

        known = {d.tag for d in deeds.items}
        for ticket, at in back.outstanding(self.store, (deeds.now() - KEEP).isoformat()):
            if ticket not in known:
                deeds.items.append(Deed(at, "put back a saved file version", ticket, {"do": "versions", "ticket": ticket}, tag=ticket))
        deeds.items.sort(key=lambda d: d.at)

    def start(self, ready):
        self.ready = ready
        atexit.register(self.close)
        self.switch(self.enabled)

    def switch(self, on):
        self.enabled = self.watcher.enabled = on
        self.watcher.waiting.clear()
        if on:
            self.watcher.paused = False
            if self.ready and self.brain.files:
                self.watcher.start(lambda line: self.ready(lambda: line))

    def limit(self, mb):
        self.store.limit = int(mb) * 1024**2
        self.watcher.thinned = None  # do the thinning away from the voice loop

    def close(self):
        self.watcher.stopped.set()
        self._clear()

    def _clear(self, keys=None):
        self.card = None
        for path, (key, token) in list(self.previews.items()):
            if keys is None or key in keys:
                fs.discard(path, token)
                self.previews.pop(path)
        if self.last and (keys is None or self.last[0].item.id in keys):
            self.last = None
        if self.brain.stage:
            self.brain.stage.forget_card("versions")

    def rows(self):
        from .known import _row

        with self.store.db() as db:
            if not db:
                return []
            rows = db.execute("""SELECT i.id, i.path, i.reason, COUNT(c.id), COALESCE(SUM(c.size),0)
                                 FROM items i LEFT JOIN copies c ON i.id=c.item GROUP BY i.id ORDER BY i.path""")
            return [_row(key, f"{Path(path).name} — {Path(path).parent.name}",
                         "Folder" if reason == "folder" else f"{n} saved, {size(total)}") for key, path, reason, n, total in rows]

    def forget(self, keys=None):
        with self.store.lock:
            if keys is None:
                self.watcher.paused = True
                self.store.wipe()
            else:
                self.store.delete(keys, forget=True)
            self._clear(keys)

    def handle(self, text):
        self.card = None
        try:
            request = understand(text, self.now(), self.store.titles)
        except (OverflowError, ValueError):
            return "I couldn't make out that date."
        if not request or self.brain.always_allow.standing_in:
            return None
        if request.action == "restore" and not (request.name or request.until or request.previous or request.original or self._recent()):
            return None  # bare "bring it back" can reopen a window or redo an undo
        if request.previous and not request.name and "version" not in text.casefold() and not self._recent(1):
            return None  # "the one before that" is about something else he showed or said
        if not re.search(r"\bversions?\b|\bhow did .+ look\b|\bwhat did .+ look like\b", text, re.I) and not self._meant(request):
            return None  # "open the essay from yesterday" is about files, "what's changed since Monday?" about anything
        if not self._here():
            return "Ask me about file versions on this computer."
        if not self.brain.files or not self.brain.actions:
            return "File access is switched off."
        if not self.enabled:
            return "File versions are switched off in my privacy settings."
        self.brain.actions.moved_on()
        self.brain.files.moved_on()
        self.brain.actions.trace = []
        return self._work(lambda: self._request(request))

    def _meant(self, request):
        """Whether words that don't speak of versions are still about one: he was just shown it, or keeps that file."""
        if request.action not in ("show", "diff", "restore"):
            return True
        if request.original or self._recent() and (not request.name or request.action != "show"):
            return True
        if not self.enabled:
            return False
        try:
            items = [i for i in self.store.items() if not i.folder]
            known = {i.id: i for i in items}
            kept = [Match(i.path, i) for i in items] + [Match(known[key].path, known[key], path) for key, path in self.store.earlier() if key in known]
        except (sqlite3.Error, OSError, fs.Unsafe):
            return bool(request.name)  # it says so itself
        if request.name:
            return bool(matching(request.name, kept, self.now()))
        found = self.brain.files and self.brain.files.just_found()
        return bool(found and any(m.path == Path(found.path) for m in kept))

    def _here(self):
        b = self.brain
        return not (b.on_schedule or b.away_speaker or b.perhaps_not_me or b.always_allow.standing_in or b.actions and b.actions.last_moment.source == "computer")

    def _work(self, job, undo=None):
        """As for Downloads, arm a question only when the voice loop can actually say it."""
        if not self.enabled:
            if undo:
                raise ActionError("File versions are switched off.")
            return "File versions are switched off."
        if self.busy:
            if undo:
                raise ActionError("I'm still checking a version. Try again in a moment.")
            return "I'm still checking a version."
        self.busy = True
        deeds, group = self.brain.deeds, self.brain.deeds.group
        complete, released = threading.Event(), threading.Event()
        result = None

        def finish(later=False):
            self.busy = False
            if isinstance(result, str):
                if undo and not later:
                    raise ActionError(result)
                return result
            if undo and later:
                deeds.taken_back(undo["ticket"])
                deeds._save()
            if result.deed:
                what, how, why = result.deed
                deeds.did(what, how, why=why, tag=how["ticket"] if how else "", group=group)
            if later:
                if not self._here() or not self.enabled:
                    return ""
                if group != deeds.group or self.brain.actions.awaiting():
                    return "" if result.yes else result.say
            self.card = result.card
            if self.card and self.brain.stage:
                self.brain.stage.put_up(**self.card)
            if result.yes:
                self._ask(result)
            return result.say

        def work():
            nonlocal result
            try:
                result = job()
            except fs.Unsafe as e:
                result = str(e)
            except fs.Paused:
                result = "I'll leave the file alone while you're playing or saving battery."
            except sqlite3.Error:
                result = "I couldn't use the version index. Check the disk and free space."
            except PermissionError:
                result = "I couldn't access the file. Close it and check its permissions."
            except FileNotFoundError:
                result = "I couldn't find the file or its saved copy."
            except Exception:
                result = "I couldn't check that version. Check the disk and free space."
            finally:
                complete.set()
            released.wait()
            if later:
                self.ready(lambda: finish(True))

        threading.Thread(target=work, daemon=True, name="File versions").start()
        later = not complete.wait(.25 if self.ready else None)
        released.set()
        if not later:
            return finish()
        if undo:
            raise ActionError("I'm checking the file before I undo that.")
        return "I'm checking your file versions."

    def _ask(self, result):
        hands = self.brain.actions
        hands._ask(result.say, lambda: self._work(result.yes), themselves=True)
        pending = hands.pending

        def adjust(text):
            if self.brain.always_allow.standing_in or not self._here():
                return "Answer me on this computer."
            if confirm_reply(text, asked=result.say) == "yes":
                if result.choices or not re.fullmatch(r"yes|yep|yeah|sure|ok(?:ay)?|go ahead|do it|please do|yes (?:please|do it|go ahead)", plain(text).casefold()):
                    return result.say
            return None

        pending.adjust = adjust
        if result.choices:
            def choose(text):
                option = pick(text, result.choices)
                return (lambda: self._work(lambda: result.yes(option))) if option else None
            pending.answer, pending.needs = choose, True

    def _recent(self, turns=2):
        """What was just shown or compared, unless something else has been asked since."""
        if self.last and (self.now() - self.last[2]).total_seconds() < ANSWER_SECONDS and self.brain.deeds.turn - self.last[3] <= turns:
            return self.last

    def _request(self, req):
        store, files = self.store, self.brain.files
        items = store.items()
        if req.action == "list":
            folders = [i for i in items if i.folder]
            active = [i for i in items if i.active(folders)]
            if not active:
                return Answer("I'm not keeping versions of any files yet.")
            lines = [f"{i.path} ({'folder' if i.folder else i.reason or 'file'})" for i in active]
            names = ", ".join(i.path.name for i in active[:3])
            more = f" and {len(active) - 3} more" if len(active) > 3 else ""
            return Answer(f"I'm keeping versions of {names}{more}.", _card("Keeping versions", lines))

        listed = indexed(files, search=bool(req.name and req.action not in ("stop", "delete")))
        present = follow(store, items, listed)
        by_id = {i.id: i for i in items if i.folder == req.folder}
        choices = [Match(i.path, i) for i in by_id.values() if req.action != "keep" or present.get(i.id)]
        previous = self._recent()
        if not req.name:
            if previous and previous[0].item.id in by_id:
                item = by_id[previous[0].item.id]
                choices = [Match(item.path, item, previous[0].original)]
            elif found := files.just_found():
                path = Path(found.path)
                choices = [m for m in choices if m.path == path] or [Match(path)]
        else:
            if req.action not in ("stop", "delete"):
                known = {m.path for m in choices}
                for f in listed:
                    if f.folder == req.folder:
                        path = Path(f.path)
                        if path not in known and not path.is_relative_to(store.root) and (f.folder or fs.supported(path)):
                            choices.append(Match(path))
                            known.add(path)
                if req.folder:
                    choices.extend(Match(path) for path in files.index.folders if path not in known)
            choices = matching(req.name, choices, self.now(), req.folder)
            if re.search(r"\b(?:ia|internal assessment)\b", req.name) and len(choices) > 1:
                ours = {p for p, _ in drafts(self.brain, listed)}
                names = {m.path.name.casefold() for m in choices if m.path in ours or m.item and m.item.reason == "IA"}
                choices = [m for m in choices if m.path.name.casefold() in names] or choices
        if (not choices and req.name and req.action != "keep") or req.original:
            aliases = [Match(by_id[key].path, by_id[key], path) for key, path in store.earlier() if key in by_id]
            choices = matching(req.name, aliases, self.now(), req.folder) if req.name and not req.original else [
                m for m in aliases if any(c.item == m.item for c in choices)]
        if not choices:
            if req.action in ("show", "diff", "restore", "history"):
                return Answer("I haven't kept a version of that. Name the file and I can keep versions from now on.")
            return Answer("I couldn't find that folder." if req.folder else "I couldn't find that file.")
        if len(choices) > 1:
            choices = tuple(choices[:10])
            if len({m.label() for m in choices}) != len(choices):
                choices = tuple(replace(m, detail=self._location(m, choices, present)) for m in choices)
            labels = [f"{n}. {m.label()}" for n, m in enumerate(choices, 1)]
            return Answer("Which one? " + ", or ".join(m.label() for m in choices[:3]) + "?",
                          _card("Which one?", labels), lambda m: self._selected(req, m), choices)
        return self._selected(req, choices[0])

    def _location(self, match, options, present):
        path = match.original or match.path
        others = [m.original or m.path for m in options if m is not match]
        if path in others and match.item:
            if present.get(match.item.id):
                return f"{path.parent.name}, the current file"
            copies = self.store.history(match.item.id)
            return f"{path.parent.name}, last saved {copies[0].when:%d %b %Y at %H:%M}" if copies else f"{path.parent.name}, no longer there"
        for depth in range(1, len(path.parts)):
            if all(path.parts[-depth - 1:] != other.parts[-depth - 1:] for other in others):
                return " / ".join(path.parent.parts[-depth:])
        return str(path.parent)

    def _selected(self, req, match):
        item = match.item
        if req.action in ("keep", "stop"):
            return self._switch(match, req.folder, req.action == "keep")
        if req.action == "delete":
            return self._delete(match)
        copies = self.store.history(item.id) if item else []
        if not copies:
            if item and item.active([i for i in self.store.items() if i.folder]):
                return Answer("I haven't saved a version yet. I'll keep one when the file settles.")
            identity = fs.identity(fs.mark(match.path))
            return Answer(f"I haven't kept versions of {match.path.name}. Shall I keep them from now on?",
                          yes=lambda: self._switch(match, False, True, identity))
        if req.action == "history":
            lines = [f"{c.when:%d %b %Y, %H:%M}   {size(c.size)}" for c in copies]
            return Answer(f"I have {len(copies)} saved for {match.path.name}.", _card("Saved versions", lines))
        recent = self._recent()
        last = recent[1] if recent and recent[0].item.id == item.id else None
        if req.until:
            copies = [c for c in copies if c.when < req.until]
        elif req.previous:
            if last:
                copies = [c for c in copies if c.id < last.id]
            else:
                item, stamp = current(self.store, item, indexed(self.brain.files))
                if stamp and fs.digest(match.path, stamp) == copies[0].hash:
                    copies = copies[1:]
        elif last and req.action == "restore" and not req.name:
            copies = [c for c in copies if c.id == last.id]
        if not copies:
            return Answer("I haven't kept a version from that far back.")
        copy = copies[0]
        if req.action == "restore":
            self.watcher.check()
            p = back.plan(self.store, item, copy, match.original, listed=indexed(self.brain.files))
            return Answer(p.question(), p.difference.card, lambda: self._put_back(p))
        saved = self.store.checked(copy)
        if req.action == "diff":
            item, stamp = current(self.store, item, indexed(self.brain.files))
            if not stamp:
                raise fs.Unsafe("I can't see the current file to compare it. Try again after saving.")
            diff = compare(saved, copy, match.path, stamp)
            self.last = match, copy, self.now(), self.brain.deeds.turn
            return Answer(f"Since {copy.when:%d %b at %H:%M}. {diff.summary}", diff.card)
        path, token = fs.preview(saved, copy.hash, match.path, copy.when, self.brain.files.opener)
        self.last = match, copy, self.now(), self.brain.deeds.turn
        self.previews[path] = item.id, token
        return Answer(f"Opening a read-only copy of {match.path.name} from {copy.when:%d %b %Y at %H:%M}.")

    def _switch(self, match, folder, on, identity=None):
        item, store = match.item, self.store
        mode = 1 if on else -1
        with store.lock:
            if item and store.get(item.id) != item:
                raise fs.Unsafe("The file changed. Please ask me again.")
            if item and item.mode == mode:
                return Answer("I'm already keeping those." if on else "I've already stopped.")
            was = item.mode if item else -1
            if item:
                if on and not observed(item, item.path):
                    raise fs.Unsafe("That's no longer the same file. Please ask me again.")
                store.switch(item.id, mode, was)
            else:
                item = store.track(match.path, "folder" if folder else "", mode, expected=identity)
            self.watcher.paused = False
        target = f"the files in {item.path.name}" if folder else item.path.name
        how = {"do": "versions", "ticket": item.id, "was": was, "mode": mode}
        if on:
            return Answer(f"I'll keep versions of {target} once saved and at rest.", deed=("started keeping file versions", how, ""))
        return Answer(f"I've stopped keeping versions of {target}. The old copies are still here.", deed=("stopped keeping file versions", how, ""))

    def _delete(self, match):
        store, item = self.store, match.item
        items = [i for i in store.items() if not i.folder and i.path.is_relative_to(item.path)] if item.folder else [item]
        expected = {i.id: [c.id for c in store.history(i.id)] for i in items}
        count = sum(map(len, expected.values()))
        if not count:
            return Answer("There are no saved versions of that.")

        def yes():
            store.delete(expected, expected=expected)
            self._clear(expected)
            return Answer("Deleted the saved versions. Your files are untouched.",
                          deed=("deleted saved versions", None, "you asked me to forget those copies permanently"))

        return Answer(f"Permanently delete {count} saved {'version' if count == 1 else 'versions'} of {match.label()}? I can't undo this. Shall I delete them?", yes=yes)

    def _put_back(self, plan):
        ticket = back.restore(self.store, plan, self.watcher.check)
        self.brain.files.index.invalidate()
        self.last = None
        return Answer("I've put it back. You can say undo that.", deed=("put back a saved file version", {"do": "versions", "ticket": ticket}, ""))

    def undo(self, how):
        if not self._here():
            raise ActionError("Ask me to undo that on this computer.")
        def take_back():
            if "mode" in how:
                self.store.switch(how["ticket"], how["was"], how["mode"])
                return Answer("I've put the version setting back. Saved copies are untouched.")
            line = back.undo(self.store, how["ticket"], self.watcher.check)
            self.brain.files.index.invalidate()
            return Answer(line)

        return self._work(take_back, undo=how)
