"""“Are my IAs backed up?” He sees to it that the user's IAs, and what they name, have a second copy, warns when one doesn't, and gets a lost file back.

- What: IA drafts that are surely the user's, files and folders they name, and what they asked to keep versions of. Older versions
  (versions.py) are on the same disk as the file, so they are no second copy.
- Where: the folder of a cloud drive the user has, or another disk. Nothing is copied before they have said yes to the place, as in a
  cloud it leaves this computer. A file that is in a cloud drive's folder already has its second copy there.
- When: a few minutes after a file was saved, while the place can be reached. Never during a game or while saving battery.
- He only says a file is safe if he has seen the copy: written, read back and the same. For a cloud he says if it hasn't been uploaded.
- He offers it by himself twice at most, and never again after a no. Once it is set up he speaks up when copies fall behind.
- Nothing is ever deleted or replaced on the user's side, and no copy is deleted because a file went missing.

Kept in workspace/.jarvis_backups.json, and beside the copies (backup_store.py).
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import stat
import threading
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from pathlib import Path

from . import failures
from . import file_io
from . import backup_places as where, corrections, version_fs as fs
from .actions.pc import ActionError
from .actions.runner import ANOTHER_STEP, confirm_reply
from .backup_store import Full, Shelf, Trouble, relative
from .backup_words import Request, understand
from .conversation import unkept
from .downloads_fs import protected
from .files import _BUILT, _JUNK, BACKUP_FOLDER, File
from .version_watch import drafts, indexed
from .version_words import Match, matching, pick

EVERY = 600.0             # seconds between looks
SETTLE = 240.0            # after he starts
REST = 90.0               # a file saved this recently may still be being worked on
MOST_FILES = 20_000
VERIFY = 50 * 1024**2     # read again at each look, the longest unchecked first
VERIFY_AFTER = 30 * 86400.0
OFFER_AFTER = timedelta(days=1)      # an IA that is only here, before he offers
OFFER_AGAIN = timedelta(days=14)
OFFERS = 2
UNSEEN = timedelta(days=30)           # a stick that has stayed away so long can have gone bad or got lost
UPLOAD_SLOW = timedelta(days=2)
CHANGED = "What I back up has changed since, so I've left it."
_COPIED, _AWAY, _CLOUD, _WAITING, _UNSURE, _BEHIND, _NONE = "copied", "away", "cloud", "waiting", "unsure", "behind", "none"


@dataclass
class Outcome:
    copied: int = 0
    left: list = field(default_factory=list)   # (path, why)
    trouble: str = ""                          # why the rest wasn't even tried
    there: bool = True


@dataclass
class Answer:
    say: str
    yes: object = None
    other: object = None      # takes what was said instead of a yes, gives what to run or None
    needs: bool = False       # only that will do
    refused: object = None
    card: dict | None = None
    deed: tuple = ()          # what, how, why


def _gb(n: float) -> str:
    return f"{n / 1024**3:.1f} GB" if n >= 1024**3 else f"{max(1, round(n / 1024**2))} MB"


def _count(n: int, noun: str = "file") -> str:
    return f"{n} {noun}{'s' * (n != 1)}"


def _list(names: list[str], most: int = 3) -> str:
    names = names if len(names) <= most else [*names[:most - 1], f"{len(names) - most + 1} more"]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


class Backups:
    def __init__(self, brain, now=datetime.now, places=None):
        self.brain, self.now = brain, now
        self.places = places or (lambda: where.all_places())
        settings = brain.cfg.raw.get("backups") or {}
        self.enabled = bool(settings.get("enabled", True))
        self.limit(settings.get("limit_gb", 10))
        self.remind(settings.get("remind_days", 7))
        self.user = brain.cfg.raw.get("user_name", "sir")
        self.workspace = fs.workspace(brain.cfg)
        self.path = self.workspace / ".jarvis_backups.json"
        self.home, self.computer = Path.home(), platform.node().split(".")[0] or "This computer"
        self.kept = self._load()
        self.ready = None                         # says something slow that has finished, set by main
        self.free = lambda: False                 # whether he may bring something up by himself, set by main
        self.offer = lambda text, ask: False      # says it, and calls ask() if it was heard; the same
        self.card = None
        self.busy = False
        self.last = None                          # the file last spoken of, and in which request
        self._guard, self._one = threading.RLock(), threading.Lock()
        self._wake, self._stop = threading.Event(), threading.Event()
        self._report = self._changed = False

    # ---------- what is remembered ----------
    def _load(self) -> dict:
        empty = self._empty()
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            if all(isinstance(d.get(k, v), type(v)) for k, v in empty.items() if v is not None):
                kept = {**empty, **{k: d[k] for k in empty if k in d}}
                place = kept["place"]
                if place is not None and not (isinstance(place, dict) and place.get("kind") in ("cloud", "drive")
                        and all(isinstance(place.get(k), str) and place[k] for k in ("root", "folder", "name", "id"))
                        and Path(place["root"]).is_absolute() and Path(place["folder"]).name == place["folder"] and place["folder"] != ".."):
                    kept["place"] = None  # ask again before making any copies
                kept["chosen"] = {p: c for p, c in kept["chosen"].items() if isinstance(c, dict) and type(c.get("folder")) is bool}
                kept["behind"] = {p: at for p, at in kept["behind"].items() if type(at) in (int, float)}
                kept["left_out"] = [p for p in kept["left_out"] if isinstance(p, str)]
                try:
                    files = {p: Shelf.record(r) for p, r in kept["files"].items()}
                    if all(files.values()):
                        kept["files"] = files
                        return kept
                except (KeyError, ValueError, TypeError, AttributeError, OverflowError):
                    pass
                # Keep the user's choices. Read the index beside the copies when the disk comes back.
                return {**kept, "files": {}, "of": ""}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, AttributeError, RecursionError) as e:
            print(f"[backups] what I back up couldn't be read: {e}")
        return empty

    def _save(self):
        with self._guard:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                new = self.path.with_suffix(".tmp")
                new.write_text(json.dumps(self.kept, ensure_ascii=False), encoding="utf-8")
                os.replace(new, self.path)
            except OSError as e:
                print(f"[backups] {e}")

    def limit(self, gb):
        try:
            self.most = max(1.0, float(gb)) * 1024**3
        except (TypeError, ValueError):
            self.most = 10 * 1024**3

    def remind(self, days):
        try:
            self.every = timedelta(days=max(1.0, float(days)))
        except (TypeError, ValueError):
            self.every = timedelta(days=7)

    def switch(self, on: bool):
        self.enabled = bool(on)
        if on:
            self._wake.set()

    def _chosen(self) -> dict:
        """What the user decides, apart from what came of it: for "undo that"."""
        return json.loads(json.dumps({k: self.kept[k] for k in ("place", "chosen", "left_out", "ias")}))

    def _set(self, was: dict, what: str) -> tuple:
        self._save()
        return what, {"do": "backups", "was": was, "now": self._chosen()}, ""

    def undo(self, how: dict):
        with self._guard:
            if self._chosen() != how["now"]:
                raise ActionError(CHANGED)
            self.kept.update(json.loads(json.dumps(how["was"])))
            self._save()
        self._hurry()
        self._wake.set()
        return "I've put it back to what I backed up before. Copies already made are untouched."

    def _hurry(self):
        """A copy being made goes by what was chosen before, so it stops, and the next look begins afresh."""
        self._changed = True

    # ---------- for the page of what he keeps (known.py) ----------
    def rows(self) -> list[tuple[str, str, str]]:
        """(id, text, when) of each thing chosen, and each file with a record."""
        with self._guard:
            chosen = [(p, f"{Path(p).name}, which you asked me to back up", "") for p in self.kept["chosen"]]
            return chosen + [(p, f"{Path(p).name} in {Path(p).parent.name}", datetime.fromtimestamp(r["at"]).isoformat()) for p, r in self.kept["files"].items() if p not in self.kept["chosen"]]

    def forget(self, paths=None):
        """What is written down here. The copies are the user's own files, in the user's own place, and stay."""
        with self._guard:
            if paths is None:
                self.kept = {**self._empty(), "offers": OFFERS}  # nor does he offer it straight away again
            else:
                for p in paths:
                    self.kept["chosen"].pop(p, None)
                    self.kept["files"].pop(p, None)
                    self.kept["behind"].pop(p, None)
                    if p not in self.kept["left_out"]:
                        self.kept["left_out"].append(p)
            self.last = None
            if paths is None and self.path.exists():
                self.path.unlink()
            elif paths is not None:
                self._save()

    @staticmethod
    def _empty() -> dict:
        return {"place": None, "chosen": {}, "left_out": [], "ias": True, "files": {}, "of": "", "behind": {}, "offers": 0, "offered": "", "warned": "", "ran": ""}

    # ---------- which files ----------
    def _covered(self, path: Path, by_itself: bool) -> bool:
        """The choice nearest to the file counts: a file in a folder may be left out, and the other way round."""
        best, on = -1, by_itself
        for p, yes in [*((p, True) for p in list(self.kept["chosen"])), *((p, False) for p in list(self.kept["left_out"]))]:
            folder = Path(p)
            if path == folder or path.is_relative_to(folder):
                depth = len(folder.parts)
                if depth > best or depth == best and not yes:
                    best, on = depth, yes
        return on

    def _walk(self, folder: Path, check):
        todo = [folder]
        while todo:
            check()
            here = todo.pop()
            code = False
            try:
                with os.scandir(here) as it:
                    entries = list(it)
                code = any(e.name.casefold() in (".git", "package.json", "pyproject.toml") for e in entries)
            except OSError:
                continue
            for e in entries:
                try:
                    st = e.stat(follow_symlinks=False)
                    low, why = e.name.casefold(), protected(e.name, st)
                    if stat.S_ISDIR(st.st_mode):
                        if not why and low not in _JUNK and not (code and low in _BUILT) and e.name != BACKUP_FOLDER and Path(e.path) != self.workspace:
                            todo.append(Path(e.path))
                    elif stat.S_ISREG(st.st_mode) and why in ("", "Only in the cloud") and not fs._TEMP.search(e.name):
                        yield Path(e.path), st
                except OSError:
                    continue

    def _ia_files(self) -> set[Path]:
        try:
            return {p for p, _ in drafts(self.brain, indexed(self.brain.files))}
        except (OSError, fs.Unsafe):
            return set()

    def wanted(self, check=lambda: None) -> dict[Path, os.stat_result]:
        """Every file that is to have a second copy, as it is now."""
        found: dict[Path, os.stat_result] = {}

        def add(path: Path, by_itself=False):
            try:
                st = os.stat(path, follow_symlinks=False)
            except OSError:
                return
            if stat.S_ISREG(st.st_mode) and self._covered(path, by_itself):
                found[path] = st
        folders = []
        for p, c in list(self.kept["chosen"].items()):
            folders.append(Path(p)) if c["folder"] else add(Path(p))
        if self.kept["ias"]:
            for p in self._ia_files():
                add(p, True)
        try:
            for item in self.brain.versions.store.items():
                if item.mode == 1:
                    folders.append(item.path) if item.folder else add(item.path, True)
        except Exception as e:  # a damaged index of versions is told of there
            print(f"[backups] {e.__class__.__name__}")
        for folder in folders:
            named = str(folder) not in self.kept["chosen"]
            for path, st in self._walk(folder, check):
                if len(found) >= MOST_FILES:
                    return found
                if self._covered(path, named):
                    found[path] = st
        return found

    # ---------- the place ----------
    def _shelf(self, places) -> Shelf | None:
        """Where the copies are, if it can be reached. A stick is known by what is on it, not by its letter."""
        kept = self.kept["place"]
        if not kept:
            return None
        folder = Path(kept["root"]) / BACKUP_FOLDER / kept["folder"]
        shelf = Shelf(folder, kept["id"])
        if shelf.there() or self._mended(shelf):
            return self._its_records(shelf)
        for p in places:
            if p.kind != kept["kind"]:
                continue
            shelf = Shelf(p.root / BACKUP_FOLDER / kept["folder"], kept["id"])
            if shelf.there():
                with self._guard:
                    kept["root"] = str(p.root)
                return self._its_records(shelf)
        if kept["kind"] == "cloud" and Path(kept["root"]).is_dir() and not os.path.lexists(folder):
            try:
                self._take(where.Place("cloud", kept["name"], Path(kept["root"]), kept.get("others", False)))  # it was deleted there: begin again
            except Trouble:
                return None
            return Shelf(Path(kept["root"]) / BACKUP_FOLDER / self.kept["place"]["folder"], self.kept["place"]["id"])
        return None

    def _mended(self, shelf: Shelf) -> bool:
        """The list beside the copies was damaged, as by pulling the stick out. What is written here says what they are."""
        if self.kept["of"] != shelf.id or shelf.read() or not any(shelf.has(r) for r in list(self.kept["files"].values())):
            return False
        self._write(shelf)
        return shelf.there()

    def _emptied(self, places) -> where.Place | None:
        """The disk of that name is here, and the copies aren't on it."""
        kept = self.kept["place"]
        return next((p for p in places if p.kind == kept["kind"] == "drive" and p.name == kept["name"]), None) if not self._shelf(places) else None

    def _its_records(self, shelf: Shelf) -> Shelf:
        """After "undo that" the copies are at another place again, and those are written down there."""
        if self.kept["of"] != shelf.id:
            kept = shelf.read() or {"files": {}}
            with self._guard:
                self._records(shelf, kept["files"])
        return shelf

    def _records(self, shelf: Shelf, files: dict):
        # A path no document would have isn't taken from what lies on a disk.
        self.kept["files"], self.kept["of"] = {p: r for p, r in files.items() if self._a_document(p)}, shelf.id

    def _take(self, place: where.Place):
        shelf, files = Shelf.at(place.root, self.computer, self.home)
        with self._guard:
            self.kept["place"] = {"kind": place.kind, "name": place.name, "root": str(place.root), "others": place.others, "folder": shelf.folder.name, "id": shelf.id}
            self._records(shelf, files)  # what is there may be from before he was installed again
            self.kept["behind"] = {}
            self.kept["ran"] = ""

    def _a_document(self, path: str) -> bool:
        p = Path(path)
        if not p.is_absolute() or ".." in p.parts:
            return False
        if not p.is_relative_to(self.home):  # another disk of this computer, and never Windows' own folders
            return os.name == "nt" and bool(re.fullmatch(r"[A-Za-z]:", p.drive)) and p.drive.casefold() != self.home.drive.casefold()
        return not any(x.startswith(".") or x.casefold() in (*_JUNK, "library") for x in p.relative_to(self.home).parts)

    @property
    def _place(self) -> str:
        p = self.kept["place"]
        return where.Place(p["kind"], p["name"], Path(p["root"])).said if p else ""

    # ---------- copying ----------
    def _check(self, copying=False):
        """copying: not on the last of the battery, unless it was asked for. What has no copy is still noticed then."""
        gaming = self.brain.gaming
        if self._stop.is_set() or self._changed or not self.enabled or getattr(gaming, "playing", None) or copying and fs.saving_power():
            raise fs.Paused()

    def run(self, asked=False) -> Outcome:
        """One look at everything, and a copy of what has changed."""
        with self._one:
            return self._run(asked)

    def _run(self, asked) -> Outcome:
        self._changed = False
        out, check = Outcome(), self._check
        check()
        saving = not asked and fs.saving_power()
        places, wanted = self.places(), self.wanted(check)
        shelf = self._shelf(places)
        out.there = shelf is not None
        now, place = self.now(), self.kept["place"]
        files, behind = self.kept["files"], self.kept["behind"]
        total = sum(r["size"] + sum(o["size"] for o in r["older"]) for r in list(files.values()))
        taken = {r["rel"].casefold(): p for p, r in list(files.items())}
        changed, saved, near = False, now, {}
        try:
            for path, st in wanted.items():
                check()
                source, record = str(path), files.get(str(path))
                cloud = where.cloud_of(path, places)
                if protected(path.name, st) == "Only in the cloud" or cloud and (not place or place["kind"] == "cloud"):
                    if cloud and place and where.uploaded(path) is False:
                        behind.setdefault(source, now.timestamp())
                    else:
                        behind.pop(source, None)
                    continue  # it has a second copy where it is, or will have
                if record and (record["size"], record["mtime"]) == (st.st_size, st.st_mtime_ns) and (not shelf or shelf.has(record)):
                    behind.pop(source, None)
                    continue
                with self._guard:
                    behind.setdefault(source, now.timestamp())
                if not shelf or saving:
                    continue
                if not asked and 0 <= now.timestamp() - st.st_mtime < REST:
                    continue
                if place["kind"] == "drive":
                    if path.anchor not in near or os.name != "nt":
                        near[path.anchor] = where.same_disk(path, shelf.folder)
                    if near[path.anchor]:
                        out.left.append((path, "it's on that same disk"))
                        continue
                if total + st.st_size > self.most:
                    out.left.append((path, f"that would be more than the {_gb(self.most)} I may use"))
                    continue
                rel = record["rel"] if record else relative(path, self.home)
                if not record and rel.casefold() in taken:
                    a, dot, b = rel.rpartition(".")
                    mark = hashlib.sha256(source.encode()).hexdigest()[:8]
                    rel = f"{a} {mark}.{b}" if dot and "/" not in b else f"{rel} {mark}"
                try:
                    new = shelf.keep(path, rel, record, now, lambda: self._check(copying=not asked))
                except Full as e:
                    out.trouble = str(e)
                    break
                except (fs.Unsafe, Trouble) as e:
                    out.left.append((path, str(e)[:1].lower() + str(e)[1:].rstrip(".")))
                    continue
                except OSError as e:
                    if not shelf.there():
                        out.trouble, out.there = f"{self._place[:1].upper()}{self._place[1:]} went away while I was copying.", False
                        break
                    out.left.append((path, file_io.message(e, "it's open or I may not read it")))
                    continue
                with self._guard:
                    if self.kept["place"] is not place:
                        return out  # the user has changed the place meanwhile
                    files[source] = new
                    behind.pop(source, None)
                taken[rel.casefold()] = source
                total += st.st_size
                out.copied += new["hash"] != (record or {}).get("hash")
                changed = True
                if (self.now() - saved).total_seconds() > 30:
                    saved = self.now()
                    self._write(shelf)
            if len(wanted) >= MOST_FILES:
                out.trouble = out.trouble or f"I look after {MOST_FILES:,} files at most, and there are more."
            if shelf and out.there and not out.trouble and not saving:
                changed |= self._verify(shelf, now, check)
        finally:
            with self._guard:
                for p in [p for p in behind if Path(p) not in wanted]:
                    del behind[p]
                if shelf and out.there and self.kept["place"] is place:
                    if not out.trouble:
                        self.kept["ran"] = now.isoformat()
                    if changed:
                        self._write(shelf)
            self._save()
        return out

    def _write(self, shelf: Shelf):
        try:
            with self._guard:
                shelf.write(self.kept["files"], self.computer, self.home)
        except OSError as e:
            print(f"[backups] the list beside the copies: {e.__class__.__name__}")

    def _verify(self, shelf, now, check) -> bool:
        """A few of the oldest are read again, as a stick can go bad quietly. One that did is copied afresh at the next look."""
        if self.kept["place"]["kind"] != "drive":
            return False  # reading one there could download it
        left, changed = VERIFY, False
        for source, r in sorted(self.kept["files"].items(), key=lambda kv: kv[1]["checked"]):
            if now.timestamp() - r["checked"] < VERIFY_AFTER or left <= 0:
                break
            left -= max(r["size"], 1)
            try:
                good = shelf.sound(r, check)
            except OSError:
                break
            with self._guard:
                changed = True
                r["checked"] = now.timestamp()
                if not good:
                    r["mtime"], r["hash"] = -1, "0" * 64
        return changed

    # ---------- on a thread of its own ----------
    def start(self, ready):
        self.ready = ready
        self._go()

    def _go(self):
        threading.Thread(target=self._loop, name="backups", daemon=True).start()

    def close(self):
        self._stop.set()
        self._wake.set()

    def _loop(self):
        wait = SETTLE
        while True:
            self._wake.wait(wait)
            self._wake.clear()
            if self._stop.is_set():
                return
            wait, report = EVERY, self._report
            self._report = False
            try:
                if getattr(self.brain, "self_backup", None):
                    self.brain.self_backup.offer()
                if not self.enabled:
                    continue
                if fs.saving_power():
                    wait = 6 * EVERY
                out = self.run(asked=report)
                if report and self.ready:
                    line = self._outcome(out)
                    self.ready(lambda: line)
                self.speak_up()
            except fs.Paused:
                self._report = report or self._report
            except Exception as e:
                print(f"[backups] {e.__class__.__name__}: {e}")
                if report and self.ready:
                    why = failures.caught(e)
                    self.ready(lambda: f"Don't count on those copies yet. {why}")

    def _outcome(self, out: Outcome) -> str:
        if not out.there and not out.trouble:
            return f"I can't see {self._place} now, so nothing was copied. I'll do it once it's back."
        said = f"I've copied {_count(out.copied)} to {self._place}." if out.copied else "" if out.left or out.trouble else "Everything already had its second copy."
        if out.trouble:
            said += f" The rest isn't copied. {out.trouble}"
        elif out.left:
            path, why = out.left[0]
            if not out.copied and why in file_io.MESSAGES.values():
                return why
            more = f", and {len(out.left) - 1} more" if len(out.left) > 1 else ""
            said += f" I couldn't copy {path.name}{more}: {why}."
        return said.strip()

    # ---------- speaking up ----------
    def _quiet(self) -> bool:
        from .headsup import _clock

        c, t = self.brain.cfg.raw.get("headsup") or {}, self.now().time()
        a, b = _clock(c.get("quiet_from", "23:00")), _clock(c.get("quiet_until", "07:00"))
        return a <= t or t < b if a > b else a <= t < b

    def _since(self, key: str) -> timedelta:
        try:
            return self.now() - datetime.fromisoformat(self.kept[key])
        except (ValueError, TypeError):
            return timedelta.max

    def speak_up(self):
        """At most one thing, and only at a good moment."""
        if not self.enabled or self._quiet() or not self.free() or corrections.quiet("backups"):
            return
        if not self.kept["place"]:
            if self.kept["offers"] >= OFFERS or self._since("offered") < OFFER_AGAIN:
                return
            old = [p for p, at in list(self.kept["behind"].items()) if self.now().timestamp() - at >= OFFER_AFTER.total_seconds()]
            found = self.places()
            if not old or not found:
                return  # with nowhere to put one, a warning would be a nag
            names = self._names([Path(p) for p in old])
            question = self._place_question(found, f"{names[:1].upper()}{names[1:]} {'is' if len(old) == 1 else 'are'} only on this computer, {self.user}. ")
            if self.offer(question.say, lambda: self._ask(question)):
                self.kept["offers"] += 1
                self.kept["offered"] = self.now().isoformat()
                self._save()
            return
        if self._since("warned") < self.every:
            return
        line = self._late()
        if line and self.offer(line, None):
            self.kept["warned"] = self.now().isoformat()
            self._save()

    def _late(self) -> str:
        """What has gone without a new copy for too long, or ""."""
        places, now = self.places(), self.now().timestamp()
        waiting = {p: at for p, at in list(self.kept["behind"].items()) if now - at >= UPLOAD_SLOW.total_seconds()}
        slow = [Path(p) for p in waiting if (self.kept["place"]["kind"] == "cloud" and where.cloud_of(Path(p), places))]
        late = {p: at for p, at in waiting.items() if now - at >= self.every.total_seconds() and Path(p) not in slow}
        shelf = self._shelf(places)
        if late:
            names, since = self._names([Path(p) for p in late]), self._when(min(late.values()))
            fix = "" if shelf else " My copies aren't on it any more: say “back up my files” to begin again." if self._emptied(places) else f" I can't see {self._place}, so plug it in when you can." if self.kept["place"]["kind"] == "drive" else f" I can't see {self._place}. Check that it's running."
            return f"{names[:1].upper()}{names[1:]}, {self.user}: changes since {since} have no second copy.{fix or ' Ask me “back up my files” and I will tell you what is in the way.'}"
        if self.kept["place"]["kind"] == "cloud":
            stuck = slow + [Path(p) for p, r in list(self.kept["files"].items()) if shelf and now - r["at"] > UPLOAD_SLOW.total_seconds() and shelf.has(r) and where.uploaded(shelf.files / r["rel"]) is False]
            if stuck:
                return f"{self._place[:1].upper()}{self._place[1:]} hasn't uploaded {self._names(stuck)} yet, {self.user}. Check that you're signed in there and it isn't full."
        if not shelf and self.kept["files"] and self.kept["ran"] and self._since("ran") >= UNSEEN and self._since("warned") >= UNSEEN:
            return f"I haven't seen {self._place} since {self._when(datetime.fromisoformat(self.kept['ran']).timestamp())}, {self.user}, so I can't tell whether your second copies are still good. Let me look at it when you can."
        return ""

    def _names(self, paths: list[Path]) -> str:
        """ "Your Physics and Economics IAs", or file names."""
        from . import ia

        subjects, rest = [], []
        for p in paths:
            f = File(str(p), 0, 0)
            subject = ia.subject_of(f) if ia.about_an_ia(f) else None
            if subject:
                subjects.append(subject)
            else:
                rest.append(p.stem)
        subjects = list(dict.fromkeys(subjects))
        said = [f"your {_list(subjects, 6)} IA{'s' * (len(subjects) != 1)}"] if subjects else []
        if rest:
            said.append(_list(rest) if len(rest) <= 3 else _count(len(rest), "file" if not said else "other file"))
        return " and ".join(said)

    def _when(self, at: float) -> str:
        d, now = datetime.fromtimestamp(at), self.now()
        days = (now.date() - d.date()).days
        return f"today at {d:%H:%M}" if days == 0 else f"yesterday at {d:%H:%M}" if days == 1 else f"{d.day} {d:%B}" + (f" {d.year}" if d.year != now.year else "")

    # ---------- by voice ----------
    def _elsewhere(self) -> bool:
        """Not said by the user at this computer. Looking and copying are fine from there, choosing and restoring aren't."""
        b = self.brain
        return bool(b.on_schedule or b.away_speaker or b.always_allow.standing_in or b.actions and b.actions.last_moment.source == "computer")

    def handle(self, text: str) -> str | None:
        self.card = None
        try:
            req = understand(text, self.now())
        except (OverflowError, ValueError):
            return None
        if not req or "," in req.name or req.name and ANOTHER_STEP.search(req.name):
            return None
        if not req.sure and not self._known(req):
            return None  # "my essay is gone" is only about this if there is a copy of one
        if req.it and not self._it():
            return None
        if self.brain.perhaps_not_me:
            return "I only do that for you, and I'm not sure that was you."
        if self._elsewhere() and (req.action not in ("now", "list", "check") or req.action == "now" and (req.place or not self.kept["place"])):
            return "Ask me about that at this computer."
        if not self.brain.files or not self.brain.actions:
            return "File access is switched off."
        if req.action == "computer":
            return "I back up files and folders you name, not a whole computer with its programs. Say which, such as \"back up my Documents folder\"."
        self.brain.actions.moved_on()
        self.brain.files.moved_on()
        self.brain.actions.trace = []
        if req.action in ("on", "off"):
            return self._switch(req.action == "on")
        if not self.enabled:
            if req.action in ("add", "now", "place"):
                self.brain.settings.change("backups.enabled", True)
            elif req.action != "back" and req.action != "missing":
                return "Backups are switched off. Say \"turn on backups\" to have them again."
        return self._work(lambda: self._do(req))

    def _it(self) -> Path | None:
        if self.last and self.brain.deeds.turn - self.last[1] <= 1:
            return self.last[0]
        found = self.brain.files and self.brain.files.just_found()
        return Path(found.path) if found else None

    def _known(self, req: Request) -> bool:
        if req.ias:
            return bool(self.kept["files"])
        if req.it:
            return bool(self._it())
        listed = [f.path for f in indexed(self.brain.files)] if req.action in ("add", "check") else []
        return bool(self._matching(req.name, [*self.kept["files"], *listed]))

    def _matching(self, name: str, paths, folders=()) -> list[Match]:
        found = matching(name, [Match(Path(p)) for p in paths], self.now())
        if found and re.search(r"\b(?:ia|internal assessment)\b", name) and len(found) > 1:
            ours = self._ia_files()
            found = [m for m in found if m.path in ours] or found
        if not found and folders:
            found = matching(name, [Match(Path(p)) for p in folders], self.now(), True)
        return found

    def _switch(self, on: bool) -> str:
        if self.enabled == on:
            return "Backups are on already." if on else "Backups are off already."
        got = self.brain.settings.change("backups.enabled", on)
        if not got["ok"]:
            return got["why"]
        return "I'll keep second copies again." if on else "I've stopped making second copies. Those I made stay where they are."

    def _work(self, job) -> str:
        """Disks can be slow to answer, so it is done beside the talk, and said later if it takes longer than a moment."""
        if self.busy:
            return "I'm still on the last thing you asked about your backups."
        self.busy = True
        deeds, group = self.brain.deeds, self.brain.deeds.group
        complete, released = threading.Event(), threading.Event()
        result = Answer("I haven't heard back from the backup yet. Check again in a minute.")

        def finish(later=False) -> str:
            self.busy = False
            if result.deed:
                what, how, why = result.deed
                deeds.did(what, how, why=why, group=group)
            if later and result.yes and (group != deeds.group or self.brain.actions.awaiting()):
                return "I have a question about your backups. Ask me again when you like."  # one now would take the answer to something else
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
            except (Trouble, fs.Unsafe) as e:
                result = Answer(str(e))
            except fs.Paused:
                result = Answer("I'll leave that until you've finished your game.")
            except OSError as e:
                result = Answer(file_io.message(e))
            except Exception as e:
                result = Answer(failures.caught(e))
                print(f"[backups] {e.__class__.__name__}")
            finally:
                complete.set()
            if not released.wait(30) or later and not self.ready:
                self.busy = False
            elif later:
                self.ready(lambda: finish(True))
        threading.Thread(target=work, daemon=True, name="Backups").start()
        later = not complete.wait(1.0 if self.ready else 60)
        released.set()
        if later and not self.ready:
            return "The backup job is taking too long. Check the result before trying again."
        return "One moment, I'm looking at your backups." if later else finish()

    def _ask(self, a: Answer):
        hands = self.brain.actions
        hands._ask(a.say, lambda: self._work(a.yes), themselves=True)
        p = hands.pending
        p.refused, p.needs = a.refused, a.needs
        p.adjust = lambda text: "Answer me at this computer." if self._elsewhere() or self.brain.perhaps_not_me else None
        if a.other:
            p.answer = lambda text: None if confirm_reply(text) in ("yes", "no") else (lambda job: job and (lambda: self._work(job)))(a.other(text))

    # ---------- the requests ----------
    def _do(self, req: Request) -> Answer:
        if req.action in ("add", "now", "place"):
            return self._add(req)
        return {"drop": self._drop, "check": self._status, "list": self._all, "back": self._back, "missing": self._missing}[req.action](req)

    def _place_question(self, found, before: str = "", then: Request | None = None) -> Answer:
        first = found[0]
        if first.kind == "cloud":
            what = f"I can keep a second copy in {first.said}, which takes it off this computer and into {'an account your school or work runs' if first.others else 'your own account'}."
        else:
            what = f"I can keep a second copy on {first.said}, whenever it's plugged in."
        others = [p for p in found[1:] if p.name != first.name]
        more = f" Or say \"{others[0].name.removeprefix('the drive ')}\" to use that instead." if others else ""

        def use(p):
            return lambda: self._settle(p, then)

        def other(text):
            t = re.sub(r"^(?:(?:no|yes),? )?(?:(?:use|to|on|in|put it (?:on|in)|make it) )?", "", text.casefold().strip(" .!?"))
            got = where.named(t, found) or [p for p in found if p.name.casefold().removeprefix("the drive ") == t]
            return use(got[0]) if got else None

        def refused():
            self.kept["offers"] = OFFERS
            self._save()
            return f"Very well, {self.user}. Say \"back up my files\" if you change your mind."
        return Answer(f"{before}{what} Shall I?{more}", yes=use(first), other=other, refused=refused)

    def _settle(self, place: where.Place, then: Request | None) -> Answer:
        """The user has said yes to the place."""
        self._hurry()
        with self._one:
            was = self._chosen()
            if place.kind == "cloud" and not place.root.is_dir():
                raise Trouble(f"I can't see {place.said} any more.")
            self._take(place)
            deed = self._set(was, f"started keeping second copies {'in' if place.kind == 'cloud' else 'on'} {place.said}")
        if then and (then.name or then.it):
            a = self._add(replace(then, place=""))
            a.deed = a.deed and (a.deed[0], {**a.deed[1], "was": was}, "") or deed
            return a
        return Answer(self._copying(), deed=deed)

    def _copying(self, what: str = "") -> str:
        n = len(self.wanted())
        if not n:
            return "That's settled. You have no IA drafts I'm sure are yours, so tell me what to back up, such as \"back up my essay\" or \"back up my Physics folder\"."
        self._report = True
        self._wake.set()
        return f"I'm making the second {'copy' if n == 1 else 'copies'} in the background, {_count(n)} in all, and I'll tell you when that's done. After this it goes by itself."

    def _add(self, req: Request) -> Answer:
        places = self.places()
        if req.place:
            meant = where.named(req.place, places)
            said = re.sub(r"^(?:my|the|a) ", "", req.place)
            if meant is None:
                return Answer("I can't keep second copies on another computer or a server yet. A cloud drive on this computer, or a USB stick or other disk, will do.")
            now = self.kept["place"]
            if now and any(p.root == Path(now["root"]) for p in meant) and self._shelf(places):
                req = replace(req, place="")
            elif not meant:
                return Answer(f"I can't see {'your ' + said} here. {self._where_else(places)}")
            else:
                a = self._place_question(meant, f"I keep them in {self._place} now. " if now else "", req)
                if now:
                    a.say = a.say.replace(" Shall I?", " Those I made before stay where they are. Shall I change to that?", 1)
                    a.refused = lambda: "Very well, I'll leave it as it is."
                return a
        if not self.kept["place"]:
            if not places:
                return Answer(f"There's nowhere to put a second copy yet. {self._where_else(places)}")
            return self._place_question(places, then=req)
        if req.action in ("now", "place") or req.ias:
            was = self._chosen()
            deed = ()
            if req.ias and not self.kept["ias"]:
                self.kept["ias"] = True
                deed = self._set(was, "started backing up your IAs")
            if again := self._emptied(places):
                return self._place_question([again], f"{self._place[:1].upper()}{self._place[1:]} is here, but my copies aren't on it any more. ", req)
            if not self._shelf(places):
                return Answer(f"I can't see {self._place}. {'Plug it in and I' if self.kept['place']['kind'] == 'drive' else 'Once it is running I'}'ll copy by myself.", deed=deed)
            return Answer(self._copying(), deed=deed)
        choices = self._to_add(req)
        if not choices:
            return Answer("I couldn't find that. Tell me the name of the file or folder.")
        if len(choices) > 1:
            return self._which(choices, lambda m: self._choose(m))
        return self._choose(choices[0])

    @staticmethod
    def _where_else(places) -> str:
        if places:
            return f"I can use {_list([p.said for p in places])}."
        return "Plug in a USB stick or another disk, or set up OneDrive or iCloud Drive here, then ask me again."

    def _to_add(self, req: Request) -> list[Match]:
        if req.it:
            path = self._it()
            return [Match(path)] if path and path.exists() else []
        name, files = req.name, self.brain.files
        listed = indexed(files, search=True)
        folder = re.fullmatch(r"(?:everything|(?:all )?(?:the |my )?files) (?:in|under|inside) (.+)|(.+? folder)", name)
        folders = [*files.index.folders, *(f.path for f in listed if f.folder)]
        if folder:
            return self._matching_folder(folder[1] or folder[2], folders)
        bare = re.sub(r"^(?:my|the) ", "", name)
        whole = [Path(f) for f in files.index.folders if Path(f).name.casefold() in (bare, bare.removesuffix("s"), bare + "s")]
        if whole:  # "my documents"
            return [Match(whole[0])]
        return self._matching(name, dict.fromkeys(f.path for f in listed if not f.folder), folders)

    def _matching_folder(self, name: str, folders) -> list[Match]:
        return matching(name, [Match(Path(p)) for p in dict.fromkeys(map(str, folders))], self.now(), True)

    def _which(self, choices: list[Match], then) -> Answer:
        choices = tuple(choices[:10])
        return Answer("Which one? " + ", or ".join(m.label() for m in choices[:3]) + "?", yes=lambda: Answer("Which one?"), needs=True,
                      other=lambda text: (lambda m: m and (lambda: then(m)))(pick(text, choices)),
                      card={"title": "Which one?", "text": unkept("\n".join(f"{n}. {m.label()}" for n, m in enumerate(choices, 1))), "key": "backups"})

    def _choose(self, m: Match) -> Answer:
        path, folder = m.path, m.path.is_dir()
        fs.local(path)
        if folder and (path == path.parent or path in (self.home, *self.home.parents)):
            return Answer("That's nearly everything on this computer. Name a folder inside it, such as Documents.")
        if path.is_relative_to(self.workspace) or BACKUP_FOLDER in path.parts:
            return Answer("That's one of my own folders, so I'll leave it out.")
        size = n = 0
        if folder:
            for _, st in self._walk(path, lambda: None):
                size, n = size + st.st_size, n + 1
                if size > self.most or n > MOST_FILES:
                    return Answer(f"{path.name} is too much for me: more than {_gb(self.most) if size > self.most else f'{MOST_FILES:,} files'}. Name a smaller folder in it, or raise the space for backups in my settings.")
        was = self._chosen()
        with self._guard:
            already = self._covered(path, False)
            self.kept["left_out"] = [p for p in self.kept["left_out"] if p != str(path)]
            if not already:
                self.kept["chosen"][str(path)] = {"folder": folder, "at": self.now().isoformat()}
        self.last = path, self.brain.deeds.turn
        what = f"{path.name}{f', {_count(n)}' if folder else ''}"
        cloud = where.cloud_of(path, self.places())
        if cloud and self.kept["place"]["kind"] == "cloud":
            tail = f"It's in {cloud.said} already, which keeps the second copy."
        elif self._shelf(self.places()):
            self._report = True
            self._wake.set()
            tail = "I'm copying now, and I'll tell you when it's done."
        else:
            tail = f"I can't see {self._place} now, so I'll copy it once it's back."
        return Answer(f"I'll keep a second copy of {what}. {tail}", deed=() if already else self._set(was, f"started backing up {path.name}"))

    def _drop(self, req: Request) -> Answer:
        was = self._chosen()
        if req.ias:
            self.kept["ias"] = False
            return Answer("I've stopped backing up your IAs. The copies I made stay where they are.", deed=self._set(was, "stopped backing up your IAs"))
        if req.it:
            found = [Match(self._it())]
        else:
            chosen = self.kept["chosen"]
            name = re.sub(r"^(?:everything|(?:all )?(?:the |my )?files) (?:in|under|inside) ", "", req.name)
            found = self._matching_folder(name, [p for p, c in chosen.items() if c["folder"]]) or self._matching(name, [p for p, c in chosen.items() if not c["folder"]]) or \
                self._matching(name, map(str, self.wanted())) or self._matching_folder(name, [f.path for f in indexed(self.brain.files) if f.folder])
        if not found:
            return Answer("I'm not backing that up.")
        if len(found) > 1:
            return self._which(found, self._leave_out)
        return self._leave_out(found[0])

    def _leave_out(self, m: Match) -> Answer:
        was = self._chosen()
        with self._guard:
            self.kept["chosen"].pop(str(m.path), None)
            if str(m.path) not in self.kept["left_out"]:
                self.kept["left_out"].append(str(m.path))
        return Answer(f"I've stopped backing up {m.path.name}. The copies I made stay where they are.", deed=self._set(was, f"stopped backing up {m.path.name}"))

    # ---------- how it stands ----------
    def _state(self, path: Path, st, shelf, places) -> str:
        place, r = self.kept["place"], self.kept["files"].get(str(path))
        if protected(path.name, st) == "Only in the cloud":
            return _CLOUD
        if where.cloud_of(path, places) and (not place or place["kind"] == "cloud"):
            return {True: _CLOUD, False: _WAITING, None: _UNSURE}[where.uploaded(path)]
        if not r:
            return _NONE
        if (r["size"], r["mtime"]) != (st.st_size, st.st_mtime_ns):
            return _BEHIND
        if not shelf:
            return _AWAY  # there was one
        if not shelf.has(r):
            return _NONE
        if place["kind"] == "cloud":
            return {True: _COPIED, False: _WAITING, None: _UNSURE}[where.uploaded(shelf.files / r["rel"])]
        return _COPIED

    def _status(self, req: Request) -> Answer:
        """ "Is my physics IA backed up?" """
        places = self.places()
        shelf = self._shelf(places)
        if req.ias:
            ours = self._ia_files()
            if not ours:
                return Answer("I don't see any IA drafts I'm sure are yours.")
            return self._sum({p: os.stat(p) for p in ours if p.exists()}, shelf, places)
        if req.it:
            found = [Match(self._it())]
        else:
            listed = indexed(self.brain.files, search=True)
            found = self._to_add(replace(req, action="add"))
            if not found and self._matching(req.name, self.kept["files"]):
                return Answer(f"That file is gone from this computer, and I have a copy of it. Say \"get back {req.name} from the backup\".")
            newest = {f.path: f.modified for f in listed}
            if len(found) > 1:  # versions of one thing: the one being worked on
                found = sorted(found, key=lambda m: -newest.get(str(m.path), 0))[:1]
        if not found:
            return Answer("I couldn't find that file.")
        path = found[0].path
        self.last = path, self.brain.deeds.turn
        if path.is_dir():
            return self._sum(dict(self._walk(path, lambda: None)), shelf, places, path.name)
        state, r = self._state(path, os.stat(path), shelf, places), self.kept["files"].get(str(path))
        if state == _COPIED and shelf and self.kept["place"]["kind"] == "drive" and not shelf.sound(r):
            return Answer(f"The copy of {path.name} on {self._place} is damaged. Say \"back up my files\" and I'll make a new one.")
        cloud = where.cloud_of(path, places)
        at = cloud.said if cloud and not (self.kept["place"] and self.kept["place"]["kind"] == "drive") else self._place
        said = {
            _COPIED: f"Yes, {self.user}. {path.name} has a second copy in {at}, made {self._when(r['at'])}." if r else "",
            _AWAY: f"I made a copy of {path.name} on {at} {self._when(r['at'])}, but I can't see {'my copies there' if self._emptied(places) else 'that'} now, so I can't say it's still good." if r else "",
            _CLOUD: f"Yes, {self.user}. {path.name} is in {at}, and uploaded.",
            _WAITING: f"Not quite. {path.name} is in the folder of {at}, but it hasn't been uploaded yet.",
            _UNSURE: f"{path.name} is in the folder of {at}, but I can't see from here whether it has been uploaded.",
            _BEHIND: f"Only an older one. The copy of {path.name} is from {self._when(r['at'])}, and the file has changed since." if r else "",
            _NONE: f"No, {self.user}. {path.name} is only on this computer. Say \"back it up\" and I'll keep a second copy.",
        }[state]
        return Answer(said)

    def _sum(self, files: dict, shelf, places, called="") -> Answer:
        states = {p: self._state(p, st, shelf, places) for p, st in files.items()}
        good = [p for p, s in states.items() if s in (_COPIED, _CLOUD)]
        bad = [p for p, s in states.items() if s in (_NONE, _BEHIND)]
        between = [p for p, s in states.items() if s in (_WAITING, _UNSURE)]
        away = [p for p, s in states.items() if s == _AWAY]
        gone = [p for p in self.gone() if not called or called in Path(p).parts] if self.kept["place"] else []
        if not files:
            said = "There are no files there to back up."
        elif not bad and not between and not away:
            said = f"Yes, {self.user}. " + (f"All {_count(len(good))} have a second copy." if len(good) > 1 else f"{good[0].name} has a second copy.")
        elif not good and not between and not away:
            said = f"No, {self.user}. " + (f"None of the {_count(len(bad))} has an up-to-date second copy." if len(bad) > 1 else f"{bad[0].name} has no up-to-date second copy.")
        elif away and not good and not between:
            said = f"I made copies of {len(away)} of {_count(len(files))}, but I can't look at them now to say they're still good."
            if bad:
                said += f" {_list([p.name for p in bad])} {'has' if len(bad) == 1 else 'have'} none that's up to date."
        else:
            said = f"{len(good)} of {_count(len(files))} {'has' if len(good) == 1 else 'have'} a second copy."
            if bad:
                said += f" Not {_list([p.name for p in bad])}."
            if between:
                stuck = [p for p in between if states[p] == _WAITING]
                said += f" {_count(len(stuck))} still {'has' if len(stuck) == 1 else 'have'} to be uploaded." if stuck else f" For {_count(len(between))} in a cloud drive's folder, I can't see whether they were uploaded."
        if bad and not self.kept["place"]:
            said += " Say \"back up my files\" and I'll see to it."
        elif self.kept["place"]:
            said += f" I use {self._place}" + ("." if shelf else ", which I can't see now.")
        if gone:
            said += f" {_count(len(gone))} you had {'is' if len(gone) == 1 else 'are'} gone from this computer: ask me \"what's missing from my backup?\""
        words = {_COPIED: "second copy", _AWAY: "has a copy I can't look at now", _CLOUD: "in the cloud", _WAITING: "not uploaded yet", _UNSURE: "can't tell if uploaded", _BEHIND: "changed since its copy", _NONE: "NO second copy"}
        order = [_NONE, _BEHIND, _AWAY, _WAITING, _UNSURE, _COPIED, _CLOUD]
        lines = [f"{p.name}: {words[s]}" for p, s in sorted(states.items(), key=lambda kv: (order.index(kv[1]), kv[0].name.casefold()))[:60]]
        return Answer(said, card={"title": "Second copies", "text": unkept("\n".join(lines)), "key": "backups"} if len(files) > 1 else None)

    def _all(self, req: Request) -> Answer:
        places = self.places()
        files = self.wanted()
        if not files:
            return Answer("I'm not backing anything up yet. Say \"back up my essay\" or \"back up my Physics folder\".")
        a = self._sum(files, self._shelf(places), places)
        if self.kept["ran"]:
            a.say += f" I last looked through it all {self._when(datetime.fromisoformat(self.kept['ran']).timestamp())}."
        return a

    # ---------- getting one back ----------
    def gone(self) -> list[str]:
        """Files with a copy that aren't where they were. Those that were only moved or renamed don't count."""
        lost = [p for p in list(self.kept["files"]) if not os.path.lexists(p)]
        here: dict[tuple, list[str]] = {}
        for f in indexed(self.brain.files, search=True) if lost else ():
            if not f.folder:
                here.setdefault((int(f.modified), f.ext), []).append(f.path)
        return [p for p in sorted(lost) if not any(self._moved(p, to) for to in here.get((self.kept["files"][p]["mtime"] // 10**9, Path(p).suffix.lower()[1:]), ()))]

    def _moved(self, lost: str, to: str) -> bool:
        """Files out of one zip share their time, and the list of files can be older than the loss."""
        was, now = self.kept["files"][lost], self.kept["files"].get(to)
        try:
            return os.stat(to).st_size == was["size"] and (not now or now["hash"] == was["hash"])
        except OSError:
            return False

    def _reach(self) -> Shelf:
        if not self.kept["place"]:
            raise Trouble("I haven't kept any second copies yet, so I can't get anything back.")
        shelf = self._shelf(self.places())
        if not shelf:
            raise Trouble(f"I have it, but I can't see {self._place} now. {'Plug it in' if self.kept['place']['kind'] == 'drive' else 'Start it'} and ask me again.")
        return shelf

    def _missing(self, req: Request) -> Answer:
        gone = self.gone()
        if req.ias:
            from . import ia

            gone = [p for p in gone if ia.about_an_ia(File(p, 0, 0))]
        if not gone:
            return Answer("Nothing that I back up is missing.")
        return self._offer_back(gone)

    def _offer_back(self, gone: list[str]) -> Answer:
        self._reach()
        names = [Path(p).name for p in gone]
        return Answer(f"{_list(names)} {'is' if len(gone) == 1 else 'are'} gone from where {'it was' if len(gone) == 1 else 'they were'}, and I have {'a copy' if len(gone) == 1 else 'copies'}. Shall I put {'it' if len(gone) == 1 else 'them'} back?",
                      yes=lambda: self._put_back(gone), card={"title": "Gone from this computer", "text": unkept("\n".join(names[:60])), "key": "backups"} if len(gone) > 3 else None)

    def _back(self, req: Request) -> Answer:
        files = self.kept["files"]
        if req.it:
            path = str(self._it())
            found = [Match(Path(path))] if path in files else []
        else:
            folders = [p for p, c in self.kept["chosen"].items() if c["folder"]]
            if inside := self._matching_folder(re.sub(r"^(?:everything|(?:all )?(?:the |my )?files) (?:in|from) ", "", req.name), folders):
                gone = [p for p in self.gone() if Path(p).is_relative_to(inside[0].path)]
                return self._offer_back(gone) if gone else Answer(f"Nothing is missing from {inside[0].path.name}.")
            found = self._matching(req.name, files)
        lost = [m for m in found if not m.path.exists()]
        found = lost if lost and not req.until else found
        if not found:
            return self._from_elsewhere(req)
        if len(found) > 1:
            return self._which(found, lambda m: self._put_back([str(m.path)], req.until, req.sure))
        return self._put_back([str(found[0].path)], req.until, req.sure)

    def _put_back(self, paths: list[str], until=None, sure=True) -> Answer:
        shelf, back, failed, made = self._reach(), [], [], []
        if len(paths) == 1 and not until:
            p, r = Path(paths[0]), self.kept["files"][paths[0]]
            if p.exists() and not sure:
                return Answer(f"{p.name} isn't lost: it's in {p.parent.name}. If you want the copy of {self._when(r['at'])} as well, say \"get it back from the backup\".", deed=())
            if p.exists() and os.stat(p).st_size == r["size"] and shelf.has(r) and fs.digest(p, fs.mark(p, inside=True)) == r["hash"]:
                self.last = p, self.brain.deeds.turn
                return Answer(f"{p.name} is still in {p.parent.name}, the same as its copy.")
        for path in paths:
            p = Path(path)
            try:
                parent = p.parent
                if not parent.is_dir():
                    new = [f for f in [parent, *parent.parents] if not f.exists()]
                    parent.mkdir(parents=True, exist_ok=True)
                    made += [str(f) for f in new]
                to, copy = shelf.give_back(self.kept["files"][path], p, until)
                back.append((p, to, copy))
            except Trouble as e:
                failed.append(str(e))
            except OSError:
                failed.append(f"I couldn't write {p.name}.")
        if not back:
            return Answer(failed[0])
        self.brain.files.index.invalidate()
        return Answer(self._returned(back, failed), deed=self._made(back, made))

    def _returned(self, back, failed) -> str:
        if len(back) == 1:
            p, to, copy = back[0]
            self.last = to, self.brain.deeds.turn
            said = f"{p.name} is back in {to.parent.name}, as it was {self._when(copy['at'])}." if to == p else \
                f"There's a {p.name} in {to.parent.name} now, so I've left that and put the copy of {self._when(copy['at'])} beside it, as {to.name}."
        else:
            said = f"{_count(len(back))} are back where they were."
        return said + (f" {_count(len(failed))} didn't work. {failed[0]}" if failed else "")

    def _made(self, back, made) -> tuple:
        from .deeds_kept import made_how

        what = f"got back {_list([p.name for p, _, _ in back])} from the backup"
        if len(back) > 200:
            return what, None, "there were too many to take out again by myself"
        return what, made_how(self.brain, [to for _, to, _ in back], sorted(made, key=len, reverse=True)), ""

    def _from_elsewhere(self, req: Request) -> Answer:
        """Copies from another computer, or from before this one was set up. What is written there about where a file belongs isn't followed."""
        own = (self.kept["place"] or {}).get("id")
        for place in self.places():
            for shelf, kept in Shelf.all(place.root):
                if shelf.id == own or not req.name:
                    continue
                by_path = {str(self.home / r["rel"]): r for r in kept["files"].values()}
                found = self._matching(req.name, by_path)
                if not found:
                    continue

                def give(m, shelf=shelf, by_path=by_path):
                    folder = self._documents() / "From my backup"
                    folder.mkdir(parents=True, exist_ok=True)
                    r = by_path[str(m.path)]
                    to, copy = shelf.give_back(r, folder / r["rel"].rpartition("/")[2], req.until)
                    self.brain.files.index.invalidate()
                    self.last = to, self.brain.deeds.turn
                    return Answer(f"I found it in the backup of {kept['computer']} and put it in {folder.name}, in your Documents, as it was {self._when(copy['at'])}.", deed=self._made([(to, to, copy)], []))
                return self._which(found, give) if len(found) > 1 else give(found[0])
        try:
            store = self.brain.versions.store
            if req.name and any(store.history(m.item.id) for m in matching(req.name, [Match(i.path, i) for i in store.items() if not i.folder], self.now())):
                return Answer(f"It has no second copy, but I kept an older version of it here. Say \"bring back {req.name}\".")
        except Exception as e:
            print(f"[backups] {e.__class__.__name__}")
        return Answer(f"I have no second copy of that. If it was deleted, it may still be in the {'Trash' if os.name != 'nt' else 'Recycle Bin'}.")

    def _documents(self) -> Path:
        return next((Path(f) for f in self.brain.files.index.folders if Path(f).name.casefold() == "documents" and Path(f).is_dir()), self.home / "Documents")

