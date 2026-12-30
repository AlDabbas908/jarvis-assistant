"""A restore is one change, including for "undo that".

Keep the exact local bytes and live values aside in memory, never in the portable file
or deed log. Stage and verify *all* writes and rollback copies before the first swap.
A change during preview (or since restoring, at undo) invalidates the whole operation.
"""
from __future__ import annotations

import os
from contextlib import ExitStack, contextmanager
from copy import deepcopy
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

import yaml

from . import backup_data as data, config, locked_backup as disk, my_notes, notes, shared, version_fs as fs
from .backup_store import Trouble
from .memory import MAX_FACTS, Fact, fact_key
from .pipelines import KEEP_PIPELINES
from .reminders import Reminder

ATTR = {"facts": "facts", "routines": "items", "character": "design", "reminders": "items", "repeats": "items",
        "places": "places", "trackers": "kept", "group_projects": "kept", "bag": "items"}


@dataclass
class State:
    live: object
    raw: bytes | None


@dataclass
class Change:
    kind: str
    it: object
    path: Path | None
    before: State
    after: State
    conflicts: int

    def reverse(self):
        return Change(self.kind, self.it, self.path, self.after, self.before, 0)


def snapshot(key, it, path):
    raw = None
    if path:
        try:
            raw = disk.read(path, disk.LIMIT)
        except FileNotFoundError:
            pass
    live = deepcopy(getattr(it, ATTR[key])) if key in ATTR else None
    return State(live, raw)


def _notes(raw, rows):
    # Keep existing text byte for byte, including comments and edits made by hand.
    old = (raw or b"").decode("utf-8")
    seen = set(old.splitlines())
    added = []
    for v in rows.values():
        line = v["line"]
        if not line.startswith(notes.FROM_BACKUP):
            line = notes.FROM_BACKUP + (v["under"] + " — " if v["under"] else "") + line
        if line not in seen:
            added.append(line)
            seen.add(line)
    gap = "" if not old or old.endswith("\n") else "\n"
    return (old + gap + "\n".join(added) + "\n").encode() if added else raw


def _spoken(it, rows):
    top, old = it.load()
    new = [my_notes.Note(n.at, rows.get(n.at, n.text), n.restored or n.at in rows) for n in old]
    seen = {n.at for n in old}
    new += [my_notes.Note(k, text, restored=True) for k, text in rows.items() if k not in seen]
    result = my_notes.as_file(top, new)
    if {n.at: n.text for n in my_notes.read_file(result)[1]} != {n.at: n.text for n in new}:
        raise Trouble("I couldn't put those spoken notes together safely.")
    return result.encode()


def _settings(it, rows):
    current = config.read_settings(it.cfg.folder)
    for k, v in rows.items():
        more = v
        for part in reversed(k.split(".")):
            more = {part: more}
        current = config.on_top(current, more)
    return yaml.safe_dump(current, allow_unicode=True, sort_keys=False).encode()


def combined(key, it, before, rows):
    """Merge distinct entries. Never import the unshared parts of a local store."""
    old = before.live
    if key == "settings":
        return State(None, _settings(it, rows))
    if key == "notes":
        return State(None, _notes(before.raw, rows))
    if key == "my_notes":
        return State(None, _spoken(it, rows))
    if key == "facts":
        live = [f for f in old if fact_key(f.text) not in rows] + [Fact(**v, item=-1) for v in rows.values()]
        live.sort(key=lambda f: f.at)
        if len(live) > MAX_FACTS:
            raise Trouble("Those memories won't all fit without losing others. Leave memory out or make room first.")
        payload = {"facts": [asdict(f) for f in live], "waiting": it.waiting, "paused": it.paused, "next": it._next, "calls": it._calls}
    elif key == "routines":
        names = {n.casefold() for n in rows}
        live = [p for p in old if p.name.casefold() not in names] + [data.trick(v) for v in rows.values()]
        if len(live) > KEEP_PIPELINES:
            raise Trouble("Those tricks won't all fit. Leave tricks out or make room first.")
        payload = {"pipelines": [asdict(p) for p in live], "watching": it.watching}
    elif key == "reminders":
        live = sorted([*old, *(Reminder(**v, restored=True) for v in rows.values())], key=Reminder.order)
        payload = [asdict(r) for r in live]
    elif key == "repeats":
        live = [j for j in old if j.id not in rows or j.kind not in ("reminder", "alarm")]
        for k, v in rows.items():
            if any(j.id == k for j in live):
                raise Trouble("A reminder clashes with a job on this computer. Leave repeating reminders out.")
            job = it._from(dict(v, id=k, restored=True))
            due = job.after(it.now())
            if not due:
                raise Trouble("A repeating reminder is over. Leave repeating reminders out.")
            job.due = due.isoformat()
            live.append(job)
        payload = [asdict(j) for j in live]
    elif key in ("trackers", "group_projects", "bag", "places"):
        if key != "places":
            rows = {k: dict(v, restored=True) for k, v in rows.items()}
        live = {**old, **rows}
        if key == "places":
            payload = {k: getattr(it, k) for k in ("plans", "found", "told", "auto", "used")}
            payload["places"] = live
        else:
            payload = {ATTR[key]: live}
    elif key == "character":
        live = payload = dict(rows["own"], from_backup=True)
    else:
        raise ValueError
    return State(live, disk.encoded(payload))


@contextmanager
def locked(items):
    with ExitStack() as stack:
        for it in items:
            if lock := getattr(it, "_lock", None):
                if not lock.acquire(timeout=2):
                    raise Trouble("Something here is still changing. Please try again in a moment.")
                stack.callback(lock.release)
        yield


def _over(key, it, v):
    """A reminder whose time has passed, or a fact that is no longer true. Put back, it would ring or go at once, and "undo that" with it."""
    if key == "reminders":
        return Reminder(**v).order() <= it.now().timestamp()
    return key == "facts" and bool(v["until"]) and v["until"] < datetime.now().date().isoformat()


def plan(brain, selected):
    changes = []
    for key, it in data.sources(brain):
        if key not in selected:
            continue
        with locked([it]):
            path = data.path_of(key, it)
            before = snapshot(key, it, path)
            current = data.records(key, it)
            if current is None:
                raise Trouble("I can't read what's here. I've left it alone.")
            rows, bad = data.checked(key, it, selected[key])
            if bad:
                raise Trouble("I can't safely put that back.")
            rows = {k: v for k, v in rows.items() if current.get(k) != v and not _over(key, it, v)}
            if not rows:
                continue
            conflicts = len(current.keys() & rows.keys())
            if key == "routines":
                names = {k.casefold() for k in rows}
                conflicts = sum(p.name.casefold() in names for p in before.live)
            after = combined(key, it, before, rows)
            if after != before:
                changes.append(Change(key, it, path, before, after, conflicts))
    return changes


def _publish(change, state):
    key, it = change.kind, change.it
    if key == "character":
        it._take(state.live)
    elif key in ATTR:
        setattr(it, ATTR[key], deepcopy(state.live))
    if key == "routines":
        it._stamp = None
    elif key == "notes":
        it._mtime = it._before = None
    elif key == "my_notes":
        it._rest, it._this = [], ""
    elif key == "reminders":
        it._changed.set()
    elif key == "repeats":
        it._wake.set()


def _stage(stack, path, raw):
    if raw is None:
        return None
    if len(raw) > disk.LIMIT:
        raise Trouble("The combined file would be too large.")
    return stack.enter_context(disk.staged(path, raw))


def _swap(path, part):
    fs.parents(path)
    if part is None:
        path.unlink()
    else:
        os.replace(part, path)


def apply(changes):
    with locked(c.it for c in changes), ExitStack() as stack:
        staged, done = {}, []
        for c in changes:
            if c.path:
                if c.path in staged:
                    raise Trouble("Two things use the same file here. I've left both alone.")
                if not c.path.parent.exists():
                    # A fresh computer may have no workspace or Documents folder yet.
                    fs.parents(c.path.parent)
                    c.path.parent.mkdir(mode=0o700, exist_ok=True)
                staged[c.path] = (_stage(stack, c.path, c.before.raw), _stage(stack, c.path, c.after.raw))
        try:
            for c in changes:
                if snapshot(c.kind, c.it, c.path) != c.before:
                    raise Trouble("Something here has changed since then. I won't write over it.")
                if c.path:
                    _swap(c.path, staged[c.path][1])
                done.append(c)
            for c in changes:
                _publish(c, c.after)
        except BaseException:
            for c in reversed(done):
                if c.path:
                    _swap(c.path, staged[c.path][0])
                _publish(c, c.before)
            raise
    for c in changes:
        if c.kind == "character":
            # Saving is complete even if the display or speaker has just gone away.
            try:
                c.it.changed()
            except Exception:
                print("(restored character will refresh on restart)")
