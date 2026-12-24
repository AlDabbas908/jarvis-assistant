"""What is filling the disks. Adds up every folder and sorts it into things a person would name: a game, an
app's data, "your Downloads folder". It only reads names and sizes. Nothing is ever opened, moved or deleted.

A big disk takes a minute or two, so it runs in the background and the totals are kept (workspace/.jarvis_storage.json).
"""
from __future__ import annotations

import heapq
import json
import os
import re
import sys
import threading
import time
from pathlib import Path

CLOUD_ONLY = 0x1000 | 0x40000 | 0x400000   # attributes of a file that is in OneDrive and not on this disk
LINKS = {0xA0000003, 0xA000000C}           # a junction or a link: what it points to is counted where it really is
MOUNTED = {"/System/Volumes", "/Volumes"}   # on a Mac: this disk a second time, and the other ones
SF_DATALESS = 0x40000000                   # and what is only in iCloud
WORKERS = 6
BIG_FILE = 2 ** 30
STORES = {"epic games", "xboxgames", "riot games", "gog games", "ea games", "origin games", "ubisoft games", "rockstar games", "battlestate games"}
MEMORY_FILES = {"pagefile.sys", "swapfile.sys", "hiberfil.sys"}


def thing(parts: tuple[str, ...], user: str = "") -> str | None:
    """What a folder belongs to, from its path below the drive. None: look inside, it's a mixture.
    user: the name of the user's own folder in Users."""
    low = tuple(p.lower() for p in parts)
    if not low:
        return None
    if "steamapps" in low:
        after = parts[low.index("steamapps") + 1:]
        if not after or after[0].lower() == "common" and len(after) == 1:
            return None
        return f"{after[1]} (game)" if after[0].lower() == "common" else \
            "Steam's unfinished downloads" if after[0].lower() == "downloading" else "Steam's own files"
    if low[-1] in STORES:
        return None
    if len(low) > 1 and low[-2] in STORES:
        return None if low[-1] == "launcher" and len(low) > 5 else f"{parts[-1]} (game)"
    if "steam" in low[-1] and len(low) <= 3 and low[0] != "users":
        return None
    first = low[0]
    if first == "windows":
        return "Windows"
    if first == "windows.old":
        return "the previous Windows"
    if first == "$recycle.bin":
        return "the Recycle Bin"
    if first == "system volume information":
        return "restore points"
    if first in ("program files", "program files (x86)", "programdata"):
        return None if len(low) == 1 else parts[1]
    if first == "users":
        if len(low) == 1:
            return None
        if low[1] != user.lower():
            return "files shared by everyone" if low[1] == "public" else f"{parts[1]}'s files"
        if len(low) == 2:
            return None
        if low[2].startswith("."):
            return f"{parts[2].strip('.')}'s data"
        if low[2] != "appdata":
            return f"your {parts[2]} folder"
        if len(low) <= 4:
            return None
        if low[4] == "temp":
            return "temporary files"
        if low[4] in ("packages", "programs"):
            if len(low) == 5:
                return None
            name = parts[5].split("_")[0].split(".")[-1] if low[4] == "packages" else parts[5]
            return f"{name}'s data"
        return f"{parts[4]}'s data"
    return f"the {parts[0]} folder"


def add_up(root: str, *, home: str = "", temp: str = "", stop=lambda: False, progress=None, workers: int = WORKERS) -> dict:
    """{"things": {name: [bytes, folder, {part: bytes}]}, "files": [[bytes, path], ...]} for one drive.
    home: the user's own folder. temp: where temporary files go."""
    user = os.path.basename(os.path.normpath(home)) if home else ""
    temp = os.path.normcase(os.path.normpath(temp)) if temp else ""
    # folder, its parts below the drive, what it belongs to (name, where that starts), which part of that
    todo: list[tuple[str, tuple, tuple[str, str] | None, str]] = [(root, (), None, "")]
    ready, waiting = threading.Condition(), [0]
    done: list[tuple[dict, list]] = []

    def work():
        things: dict[tuple[str, str], list] = {}
        files: list[tuple[int, str]] = []

        def count(owner, part, size):
            t = things.setdefault(owner, [0, {}])
            t[0] += size
            if part:
                t[1][part] = t[1].get(part, 0) + size
        while True:
            with ready:
                while not todo and waiting[0]:
                    ready.wait()
                if not todo or stop():
                    ready.notify_all()
                    break
                batch = [todo.pop() for _ in range(min(len(todo), 32))]
                waiting[0] += 1
            found, total = [], 0
            for folder, parts, owner, part in batch:
                loose = 0
                try:
                    with os.scandir(folder) as entries:
                        for e in entries:
                            try:
                                s = e.stat(follow_symlinks=False)
                                inside = e.is_dir(follow_symlinks=False)
                            except OSError:
                                continue
                            attributes = getattr(s, "st_file_attributes", 0)
                            if getattr(s, "st_reparse_tag", 0) in LINKS or e.is_symlink() or e.path in MOUNTED or getattr(s, "st_flags", 0) & SF_DATALESS:
                                continue
                            if inside:
                                if owner:
                                    found.append((e.path, (), owner, part or e.name))
                                    continue
                                below = (*parts, e.name)
                                its = "temporary files" if temp and os.path.normcase(e.path) == temp else thing(below, user)
                                found.append((e.path, (), (its, e.path), "") if its else (e.path, below, None, ""))
                            elif not attributes & CLOUD_ONLY:
                                loose += s.st_size
                                if s.st_size >= BIG_FILE:
                                    files.append((s.st_size, e.path))
                                if not parts and not owner and e.name.lower() in MEMORY_FILES:
                                    loose -= s.st_size
                                    count(("Windows' memory files", folder), "", s.st_size)
                except OSError:  # not ours to look in, or gone
                    pass
                if loose:
                    count(owner or (f"loose files in {parts[-1]}" if parts else "loose files", folder), part, loose)
                    total += loose
            if progress:
                progress(total)
            with ready:
                todo.extend(found)
                waiting[0] -= 1
                ready.notify_all()
        with ready:
            done.append((things, files))
    crew = [threading.Thread(target=work, daemon=True) for _ in range(workers)]
    for t in crew:
        t.start()
    for t in crew:
        t.join()
    places: dict[tuple[str, str], list] = {}
    for some, _ in done:
        for owner, (size, parts) in some.items():
            t = places.setdefault(owner, [0, {}])
            t[0] += size
            for p, n in parts.items():
                t[1][p] = t[1].get(p, 0) + n
    things: dict[str, list] = {}  # an app's Local and Roaming data is one thing, found where most of it is
    for (name, where), (size, parts) in sorted(places.items(), key=lambda kv: -kv[1][0]):
        t = things.setdefault(name, [0, where, {}])
        t[0] += size
        for p, n in parts.items():
            t[2][p] = t[2].get(p, 0) + n
    top = heapq.nlargest(40, things.items(), key=lambda kv: kv[1][0])
    return {"things": {name: [size, where, dict(heapq.nlargest(5, parts.items(), key=lambda kv: kv[1]))]
                       for name, (size, where, parts) in top if size},
            "files": [list(f) for f in heapq.nlargest(15, (f for _, some in done for f in some))
                      if os.path.basename(f[1]).lower() not in MEMORY_FILES]}


class Storage:
    """The totals, kept between runs and worked out again when asked for."""

    def __init__(self, path: Path | None = None, *, adder=add_up, clock=time.time):
        self.path, self.adder, self.clock = path, adder, clock
        self.drives: dict[str, dict] = {}  # "C" -> add_up's answer, with "at"
        self.seen = 0  # bytes counted so far by the one running
        self.busy = threading.Event()
        self.scan = None
        self.on_jobs = lambda: None
        self._finished = threading.Event()
        self._lock = threading.Lock()
        try:
            saved = json.loads(path.read_text(encoding="utf-8")) if path and path.exists() else {}
            self.drives = {k: d for k, d in saved.items() if {"at", "things", "files"} <= d.keys()}
        except (OSError, ValueError, AttributeError):
            pass

    def age(self, names) -> float | None:
        """Seconds since these drives were added up; None if one never was."""
        return max((self.clock() - self.drives[n]["at"] for n in names), default=None) if all(n in self.drives for n in names) else None

    def start(self, disks, then=None, gently: bool = False) -> bool:
        """Add these disks up on a thread of its own, then call then(). False if that is under way already.
        gently: leave the disk to whatever else wants it (a game)."""
        with self._lock:
            if self.busy.is_set():
                return False
            self.busy.set()
            self._finished.clear()
            self.seen = 0
            disks = list(disks)
            self.scan = job = {"state": "running", "began": self.clock(), "finished": 0, "total": len(disks)}
            self.on_jobs()

        def count(n):
            self.seen += n
            if self.clock() - job.get("reported", job["began"]) >= 2:
                job["reported"] = self.clock()
                self.on_jobs()

        def go():
            found_all = {}
            try:
                for d in disks:
                    found = self.adder(d.root, home=str(Path.home()), temp=os.environ.get("TEMP", "") if sys.platform == "win32" else "",
                                       progress=count, stop=lambda: job["state"] == "stopped", **({"workers": 1} if gently else {}))
                    if job["state"] == "stopped":
                        return
                    found_all[d.name] = {**found, "at": self.clock()}
                    job["finished"] += 1
                    self.on_jobs()
                with self._lock:
                    if job["state"] == "stopped":
                        return
                    self.drives.update(found_all)
                    self._save()
                    job.update(state="done", ended=self.clock())
            except Exception as e:
                print(f"[storage] {e.__class__.__name__}: {e}")
                if job["state"] != "stopped":
                    job.update(state="failed", ended=self.clock())
                then_ = None
            else:
                then_ = then
            finally:
                self.busy.clear()
                self._finished.set()
                self.on_jobs()
            if then_:
                then_()
        threading.Thread(target=go, name="storage", daemon=True).start()
        return True

    def wait(self, seconds: float) -> bool:
        return self._finished.wait(seconds)

    def _save(self):
        if self.path:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.path.write_text(json.dumps(self.drives), encoding="utf-8")
            except OSError as e:
                print(f"(storage totals couldn't be saved: {e})")


def spoken(name: str) -> str:
    """ "Red Dead Redemption 2 (game)" -> "Red Dead Redemption 2"."""
    return re.sub(r" \(game\)$", "", name)
