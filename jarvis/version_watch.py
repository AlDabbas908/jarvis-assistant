"""A quiet poll of named paths. Reuse the file searcher's existing listing, never start another PC-wide walk."""
from __future__ import annotations

import errno
import os
import re
import stat
import threading
from pathlib import Path

from . import ia, version_fs as fs
from .downloads_fs import protected
from .files import File
from .version_store import covered

POLL = 90
REST = 90
_EDIT = re.compile(r"\b(?:revise|rewrite|rework|reword|redraft|edit|improve|shorten|proofread|humanize|humanise)\b", re.I)


def indexed(files, *, search=False):
    if not files:
        return ()
    index = files.index
    for path in index.folders:
        fs.local(path)
    return index.files(fresh=True) if search else index.listed()


def drafts(brain, listed):
    """A teacher's example and an unconfirmed guess by IAs are neither of them ours."""
    ias = getattr(brain, "ias", None)
    if ias:
        candidates = [f for f in listed if f.ext in ia._DRAFTS and ia.about_an_ia(f)]
        for subject in {ia.subject_of(f) for f in candidates} - {None}:
            for f in ias._candidates(subject, candidates):
                if ias._sure(subject, f):
                    yield Path(f.path), "IA"


def revisions(brain):
    """Use finished editing jobs, never an instruction or an arbitrary path supplied in their output."""
    for part in ("skills", "plugins", "reviser"):
        worker = getattr(brain, part, None)
        for job in list(getattr(worker, "jobs", ())):
            if job.get("state") != "done":
                continue
            if part == "reviser":
                for field in ("source", "path", "file", "result"):
                    if isinstance(job.get(field), str) and job[field]:
                        yield Path(job[field]), "revision"
                continue
            words = job.get("said") or ()
            if not words or not _EDIT.search(words[-1]) or not job.get("folder") or not getattr(worker, "folder", None):
                continue
            folder = Path(job["folder"])
            if not folder.is_relative_to(worker.folder):
                continue
            for name in job.get("files") or []:
                if Path(name).is_relative_to(folder) and ".." not in Path(name).parts:
                    yield Path(name), "revision"


def _inside(folder, check):
    todo = [folder]
    while todo:
        check()
        here = todo.pop()
        try:
            fs.folder_key(here)
            with os.scandir(here) as entries:
                for n, e in enumerate(entries):
                    if n % 64 == 0:
                        check()
                    try:
                        st = e.stat(follow_symlinks=False)
                        if protected(e.name, st):
                            continue
                        if stat.S_ISDIR(st.st_mode):
                            todo.append(Path(e.path))
                        elif stat.S_ISREG(st.st_mode) and fs.supported(Path(e.path)):
                            yield Path(e.path)
                    except OSError:
                        continue
        except (OSError, fs.Unsafe):
            continue


def _moved(item, listed, check, *, missing=False):
    """The old name may even exist again. Accept only the old volume, ID and birth date."""
    # A save or rename in its own directory can precede the next search by hours.
    swapping = False
    try:
        parent = item.path.parent
        fs.folder_key(parent)
        inode = int(item.identity.split(":")[2 if item.folder else 1])
        with os.scandir(parent) as entries:
            for n, e in enumerate(entries):
                if n % 64 == 0:
                    check()
                path = Path(e.path)
                if path == item.path:
                    continue
                leftover = not item.folder and not fs.supported(path)
                if leftover and not (missing and e.name.casefold().startswith(("~wrl", ".sb-"))):
                    continue
                try:
                    if e.inode() != inode:
                        continue
                    if leftover:
                        swapping = True
                    elif observed(item, path):
                        return path
                except (OSError, fs.Unsafe):
                    continue  # a disappearing neighbour mustn't hide a real rename later in the directory
    except (OSError, fs.Unsafe):
        pass
    born = int(item.identity.split(":")[-1]) / 1e9 if not item.folder else 0
    for n, f in enumerate(listed):
        if n % 256 == 0:
            check()
        if f.folder != item.folder or born and f.created and abs(born - f.created) > .001:
            continue
        path = Path(f.path)
        if path == item.path or not f.folder and not fs.supported(path):
            continue
        try:
            if observed(item, path):
                return path
        except (OSError, fs.Unsafe):
            continue
    if swapping:
        raise fs.Unsafe("That file is still being saved. Try again in a moment.")


def observed(item, path):
    if item.folder:
        return item.identity == "folder:" + ":".join(map(str, fs.folder_key(path)))
    mark = fs.mark(path)
    return mark if fs.identity(mark) == item.identity else None


def _locate(store, item, listed, check, *, retry=False):
    """A genuine rename wins. Otherwise an editor can swap in a new file at this very name."""
    try:
        mark = observed(item, item.path) if item.folder else fs.present(item.path, retry=retry)
        if mark and (item.folder or fs.identity(mark) == item.identity):
            return item, mark, None
    except (OSError, fs.Unsafe):
        if retry:
            raise
        mark = None
    moved = _moved(item, listed, check, missing=retry and not mark)
    if mark and not moved:
        check()
        item = store.saved_again(item, mark)
    return item, mark, moved


def current(store, item, listed=()):
    """Recheck the selected name before a comparison or a question, never after a yes."""
    item, mark, moved = _locate(store, item, listed, lambda: None, retry=True)
    if moved:
        raise fs.Unsafe("The file moved. Please ask me again.")
    return item, mark


def follow(store, items, listed, check=lambda: None):
    """Reuse the observations for the poll. Don't stat every file a second time."""
    marks, replacements = {}, []
    for n, item in enumerate(items):
        check()
        try:
            items[n], mark, moved = _locate(store, item, listed, check)
            if moved:
                items[n] = store.track(moved, item.reason, expected=item.identity)
                if mark and item.mode == 1:
                    replacements.append((item.path, mark))
                mark = observed(item, moved)
            if mark:
                marks[item.id] = mark
        except (OSError, fs.Unsafe):
            continue
    if replacements:
        # The user named this file and their original still exists under a different name.
        known = {i.identity for i in store.items()}
        for path, mark in replacements:
            check()
            if fs.identity(mark) in known:
                continue
            try:
                new = store.track(path, mode=1, expected=fs.identity(mark))
            except (OSError, fs.Unsafe):
                continue
            items.append(new)
            marks[new.id] = mark
    return marks


class Watcher:
    def __init__(self, brain, store):
        self.brain, self.store = brain, store
        self.waiting = {}
        self.thinned = None
        self.stopped = threading.Event()
        self.started = False
        self.enabled = True
        self.paused = False
        self.warned = ""

    def check(self):
        if not self.enabled or self.paused or self.stopped.is_set() or getattr(self.brain.gaming, "playing", None) or fs.saving_power():
            raise fs.Paused()

    def start(self, say):
        if self.started:
            return
        self.started = True

        def work():
            while not self.stopped.wait(POLL):
                line = self.poll()
                if line:
                    say(line)

        threading.Thread(target=work, daemon=True, name="Older versions").start()

    def poll(self):
        if not self.enabled or self.paused or not self.brain.files:
            return ""
        try:
            self.check()
            self._look()
            self.check()
            self.warned = ""
            return self.store.notice()
        except fs.Paused:
            self.waiting.clear()
            return ""
        except fs.Unsafe as e:
            message = str(e)
        except OSError as e:
            message = ("The disk is full. I couldn't keep another version." if e.errno == errno.ENOSPC else
                       "I couldn't save a file version. Check the folder permissions.")
        except Exception:
            message = "I couldn't check your older versions. Check the version store and free space."
        if self.warned == message:
            return ""
        self.warned = message
        return message

    def _look(self):
        store, now = self.store, self.store.now()
        listed = indexed(self.brain.files)
        items = store.items()
        ias = self.brain.ias
        if ias and ias.kept["not"]:
            for item in items:
                if item.reason == "IA" and item.mode == 0:
                    f = File(str(item.path), 0, 0)
                    if ia.family(f) in ias.kept["not"].get(ia.subject_of(f), []):
                        store.switch(item.id, -1, 0)
            items = store.items()
        stopped = {item.path for item in items if item.mode < 0}
        folders = [f for f in items if f.folder]
        items = [i for i in items if i.active(folders)]
        marks = follow(store, items, listed, self.check)
        # Reserve the name even if the two renames straddle discovery in this poll.
        by_path = {item.path: item for item in items}
        folders = [f for f in folders if f.mode < 0] + [f for f in items if f.folder]

        def discover(path, reason):
            self.check()
            if path in by_path or path in stopped or not fs.supported(path) or path.is_relative_to(store.root) or not covered(path, folders, reason):
                return
            try:
                item = store.track(path, reason)
                marks[item.id] = observed(item, path)
            except (OSError, fs.Unsafe):
                return
            by_path[path] = item
            items.append(item)

        for path, reason in drafts(self.brain, listed):
            discover(path, reason)
        for path, reason in revisions(self.brain):
            discover(path, reason)
        for folder in folders:
            try:
                if marks.get(folder.id):
                    for path in _inside(folder.path, self.check):
                        discover(path, "")
            except (OSError, fs.Unsafe):
                continue
        waiting, denied = {}, None
        for item in items:
            self.check()
            if item.folder or not item.active(folders):
                continue
            try:
                mark = marks.get(item.id)
                if not mark or mark == item.stamp:
                    continue
                old, since = self.waiting.get(item.id, (None, now))
                if old != mark:
                    since = now
                if (now - since).total_seconds() < REST:
                    waiting[item.id] = mark, since
                    continue
                if os.name != "nt":
                    fs.closed(item.path)
                store.capture(item, mark, self.check)
            except fs.Damaged:
                raise
            except OSError as e:
                if e.errno == errno.ENOSPC:
                    raise
                if isinstance(e, PermissionError) and getattr(e, "winerror", 0) != 32:
                    # One unreadable document must not prevent the rest of the folder being saved.
                    denied = e
                    waiting[item.id] = mark, since
            except fs.Unsafe:
                continue  # still being written, off disk, or no longer there
        self.waiting = waiting
        if self.thinned != now.date():
            store.thin(self.check)
            self.thinned = now.date()
        if denied:
            raise denied
