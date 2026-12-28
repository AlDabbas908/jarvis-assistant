"""The second copies themselves. They are ordinary files under their own names, so they can be got back by hand when this computer is gone:

    Jarvis backup/<this computer>/Files/...           each file as it was last copied
    Jarvis backup/<this computer>/Older copies/...    what those replaced, thinned out with time
    Jarvis backup/<this computer>/index.json          where each belongs

- A file is copied beside its place, read back and compared before it takes the name. What it replaces is moved aside, not lost.
- Nothing is taken out because it went missing on the computer: that is when it is needed.
- Getting one back never writes over anything.
"""
from __future__ import annotations

import errno
import hashlib
import json
import os
import re
import shutil
import sys
import uuid
from datetime import datetime, timedelta
from pathlib import Path

from . import version_fs as fs
from .files import BACKUP_FOLDER

SPARE = 500 * 1024**2       # left free on the disk
_END = 4102444800.0         # the year 2100
_BAD = re.compile(r'[<>:"|?*\x00-\x1f\\/]')
_PART = re.compile(r"jarvis-[a-f0-9]{32}\.part")
_READ_ME = """These are second copies of files, kept by Jarvis.

Files: each file as it was last copied. Open or copy them as usual.
Older copies: how a file was before that, with the date in its name.

To get one back, copy it out of here, or say to Jarvis: "get back my essay from the backup".
"""


class Trouble(Exception):
    """Speakable: why there is no copy."""


class Full(Trouble):
    """No point in going on to the next file."""


def _long(path: Path) -> str:
    """Windows stops at 260 characters otherwise, and a copy lies deeper than what it is of."""
    return "\\\\?\\" + str(path) if sys.platform == "win32" and len(str(path)) > 230 else str(path)


def _hash(path: Path, check=lambda: None) -> str:
    h = hashlib.sha256()
    with open(_long(path), "rb") as f:
        while block := f.read(fs.CHUNK):
            check()
            h.update(block)
    return h.hexdigest()


def clean(name: str) -> str:
    """A name any disk takes, a USB stick's too."""
    name = _BAD.sub("_", name).rstrip(" .") or "_"
    return "_" + name if re.fullmatch(r"(?:con|prn|aux|nul|com\d|lpt\d)(?:\..*)?", name, re.I) else name


def relative(path: Path, home: Path) -> str:
    """Where a file goes under Files: as below the user's own folder, or below its disk."""
    try:
        parts = path.relative_to(home).parts
    except ValueError:
        parts = (f"Drive {path.drive[0].upper()}" if path.drive else "Computer", *path.parts[1:])
    return "/".join(clean(p) for p in parts)


def thinned(older: list[dict], now: datetime) -> tuple[list[dict], list[dict]]:
    """(kept, to delete), newest first: the last three, then one a day for two weeks, then one a month."""
    keep, drop, days = [], [], set()
    for n, c in enumerate(sorted(older, key=lambda c: -c["at"])):
        at = datetime.fromtimestamp(c["at"])
        slot = at.date() if now - at < timedelta(days=14) else (at.year, at.month)
        (keep if n < 3 or slot not in days else drop).append(c)
        days.add(slot)
    return keep, drop


class Shelf:
    """This computer's folder at one place."""
    def __init__(self, folder: Path, id: str = ""):
        self.folder, self.id, self._tidied = folder, id, set()
        self.files, self.older, self.index = folder / "Files", folder / "Older copies", folder / "index.json"

    # ---------- the folder ----------
    @classmethod
    def at(cls, root: Path, computer: str, home: Path) -> tuple[Shelf, dict]:
        """The one this computer has there already, with its records, or a new one."""
        base = root / BACKUP_FOLDER
        for n in range(1, 50):
            shelf = cls(base / (clean(computer) + (f" {n}" if n > 1 else "")))
            if not os.path.lexists(shelf.folder):
                shelf.id = uuid.uuid4().hex
                try:
                    shelf._make(shelf.folder)
                    (shelf.folder / "Read me.txt").write_text(_READ_ME, encoding="utf-8")
                    shelf.write({}, computer, home)
                except OSError as e:
                    raise Trouble("I can't write there. It may be full or read-only.") from e
                return shelf, {}
            kept = shelf.read()
            if kept and kept["home"] == str(home) and kept["computer"] == computer:
                shelf.id = kept["id"]
                return shelf, kept["files"]
        raise Trouble("I couldn't make a folder for the copies there.")

    @classmethod
    def all(cls, root: Path) -> list[tuple[Shelf, dict]]:
        """Every computer's there, for getting files back on another one."""
        found = []
        try:
            folders = sorted((root / BACKUP_FOLDER).iterdir())
        except OSError:
            return []
        for folder in folders:
            shelf = cls(folder)
            if kept := shelf.read():
                shelf.id = kept["id"]
                found.append((shelf, kept))
        return found

    def read(self) -> dict | None:
        """What is written there. It may be another computer's, or damaged: every name in it is checked."""
        try:
            d = json.loads(self.index.read_text(encoding="utf-8"))
            files = {}
            for source, raw in d["files"].items():
                if r := self.record(raw):
                    files[str(source)] = r
            return {"id": str(d["id"]), "computer": str(d["computer"]), "home": str(d["home"]), "files": files}
        except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
            return None

    @classmethod
    def record(cls, r: dict) -> dict | None:
        """The same checks apply to the index here and the one beside the copies."""
        r = {"rel": str(r["rel"]), "size": int(r["size"]), "mtime": int(r["mtime"]), "hash": str(r["hash"]), "at": float(r["at"]), "checked": float(r.get("checked") or 0),
             "older": [{"rel": str(o["rel"]), "size": int(o["size"]), "hash": str(o["hash"]), "at": float(o["at"])} for o in r["older"]]}
        if abs(r["mtime"]) < 2**63 and 0 <= r["checked"] < _END and all(cls._inside(c["rel"]) and re.fullmatch("[0-9a-f]{64}", c["hash"]) and 0 <= c["at"] < _END and 0 <= c["size"] < 2**63 for c in (r, *r["older"])):
            return r
        return None

    @staticmethod
    def _inside(rel: str) -> bool:
        parts = rel.split("/")
        return bool(rel) and all(p == clean(p) and p not in (".", "..") for p in parts)

    def there(self) -> bool:
        """Whether this is still the same folder: another stick may have the letter now."""
        try:
            return json.loads(self.index.read_text(encoding="utf-8"))["id"] == self.id
        except (OSError, ValueError, KeyError, TypeError):
            return False

    def write(self, files: dict, computer: str, home: Path):
        new = self.folder / f"jarvis-{uuid.uuid4().hex}.part"  # "x" and a name nobody can know: never through a link laid there
        self._tidy(self.folder)
        try:
            with open(new, "x", encoding="utf-8") as f:
                json.dump({"id": self.id, "computer": computer, "home": str(home), "files": files}, f, ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())
            os.replace(new, self.index)
        finally:
            new.unlink(missing_ok=True)

    def _make(self, folder: Path):
        """Never through a link: the copies stay in the place that was agreed to."""
        top = self.folder.parent.parent
        for f in reversed([folder, *folder.parents]):
            if f == top or not f.is_relative_to(top):
                continue
            try:
                os.mkdir(_long(f))
            except FileExistsError:
                pass
            if os.path.islink(_long(f)) or os.path.isjunction(_long(f)) or not os.path.isdir(_long(f)):
                raise Trouble("There's a link inside the backup folder, so I've left it alone.")

    # ---------- copying ----------
    def has(self, copy: dict, base: Path | None = None) -> bool:
        try:
            return os.stat(_long((base or self.files) / copy["rel"])).st_size == copy["size"]
        except OSError:
            return False

    def keep(self, source: Path, rel: str, record: dict | None, now: datetime, check=lambda: None) -> dict:
        """The new record, once a copy of `source` is really there."""
        stamp = fs.mark(source, inside=True)
        same = {"size": stamp.size, "mtime": stamp.modified}
        if record and record["size"] == stamp.size and self.has(record) and fs.digest(source, stamp, check=check) == record["hash"]:
            return {**record, **same}  # saved again, with nothing changed
        if shutil.disk_usage(self.folder).free - stamp.size < SPARE:
            raise Full("There isn't enough room left there.")
        dest = self.files / rel
        self._make(dest.parent)
        self._tidy(dest.parent)
        part = dest.parent / f"jarvis-{uuid.uuid4().hex}.part"
        try:
            with open(_long(part), "xb") as out:
                fingerprint = fs.digest(source, stamp, out, check)
                out.flush()
                os.fsync(out.fileno())
            if _hash(part, check) != fingerprint:
                raise Trouble("The copy didn't come out the same.")
            try:
                os.utime(_long(part), ns=(stamp.modified, stamp.modified))
            except OSError:
                pass  # a stick may not take a date before 1980
            older, aside = list(record["older"]) if record else [], None
            if os.path.lexists(_long(dest)):
                aside = self._aside(dest, rel, record, now)
                older.append(aside)
            try:
                os.replace(_long(part), _long(dest))
            except OSError:
                if aside:
                    os.replace(_long(self.older / aside["rel"]), _long(dest))
                raise
        except OSError as e:
            if e.errno == errno.ENOSPC or getattr(e, "winerror", 0) in (39, 112):
                raise Full("There isn't enough room left there.") from e
            if e.errno == errno.EFBIG or getattr(e, "winerror", 0) == 223:
                raise Trouble("It's too big for that kind of drive.") from e
            raise
        finally:
            try:
                os.unlink(_long(part))
            except OSError:
                pass
        kept, gone = thinned(older, now)
        for c in gone:
            try:
                os.unlink(_long(self.older / c["rel"]))
            except OSError:
                pass
        return {"rel": rel, **same, "hash": fingerprint, "at": now.timestamp(), "checked": now.timestamp(), "older": kept}

    def _aside(self, dest: Path, rel: str, record: dict | None, now: datetime) -> dict:
        st = os.stat(_long(dest))
        at = record["at"] if record else st.st_mtime
        folder, _, name = rel.rpartition("/")
        stem, ext = os.path.splitext(name)
        for n in range(1, 1000):
            called = f"{stem} ({datetime.fromtimestamp(at):%Y-%m-%d %H%M%S}{f' {n}' if n > 1 else ''}){ext}"
            to = f"{folder}/{called}" if folder else called
            if not os.path.lexists(_long(self.older / to)):
                break
        self._make((self.older / to).parent)
        # What the record says it was, so one that went bad since is noticed when it is wanted.
        fingerprint = record["hash"] if record and record["size"] == st.st_size else _hash(dest)
        os.replace(_long(dest), _long(self.older / to))
        return {"rel": to, "size": st.st_size, "hash": fingerprint, "at": at}

    def sound(self, record: dict, check=lambda: None) -> bool:
        """Read the copy itself, not only its name and size."""
        return self.has(record) and _hash(self.files / record["rel"], check) == record["hash"]

    def _tidy(self, folder: Path):
        """Away with a copy that was cut off by pulling the stick out."""
        if folder in self._tidied:
            return
        self._tidied.add(folder)
        try:
            for f in folder.iterdir():
                if _PART.fullmatch(f.name) and datetime.now().timestamp() - f.lstat().st_mtime > 3600:
                    f.unlink()
        except OSError:
            pass

    # ---------- getting one back ----------
    def copies(self, record: dict, until: datetime | None = None) -> list[tuple[dict, Path]]:
        """Newest first."""
        every = [(record, self.files / record["rel"])] + [(o, self.older / o["rel"]) for o in sorted(record["older"], key=lambda o: -o["at"])]
        return [(c, p) for c, p in every if not until or c["at"] < until.timestamp()]

    def give_back(self, record: dict, target: Path, until: datetime | None = None, check=lambda: None) -> tuple[Path, dict]:
        """(where it is now, which copy). The newest one that is whole, under a name of its own if the old one is taken."""
        choices = self.copies(record, until)
        if not choices:
            raise Trouble("I have no copy of it from that far back.")
        for copy, path in choices:
            to = _free(target, copy)
            made = False
            try:
                with open(_long(path), "rb") as src, open(_long(to), "xb") as out:
                    made, h = True, hashlib.sha256()
                    while block := src.read(fs.CHUNK):
                        check()
                        h.update(block)
                        out.write(block)
                    out.flush()
                    os.fsync(out.fileno())
                if h.hexdigest() == copy["hash"] == _hash(to, check):
                    if copy is record:
                        os.utime(_long(to), ns=(record["mtime"], record["mtime"]))
                    return to, copy
            except FileNotFoundError:
                if made:
                    raise
                continue  # that copy has been taken away: an older one may be there
            except BaseException:
                if made:
                    os.unlink(_long(to))
                raise
            os.unlink(_long(to))  # damaged
        raise Trouble("The copies I have of it are damaged or gone, so I've put nothing back.")


def _free(target: Path, copy: dict) -> Path:
    if not os.path.lexists(_long(target)):
        return target
    when = f"{datetime.fromtimestamp(copy['at']):%d %b %H%M}"
    for n in range(1, 1000):
        to = target.with_name(f"{target.stem} (backup from {when}{f', {n}' if n > 1 else ''}){target.suffix}")
        if not os.path.lexists(_long(to)):
            return to
    raise Trouble("There are too many copies of it there already.")
