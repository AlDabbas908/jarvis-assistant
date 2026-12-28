"""The photo worker reads only local pictures. It returns at most nine small JPEGs."""
from __future__ import annotations

from contextlib import closing
from datetime import date, datetime
import hashlib
import io
import os
from pathlib import Path
import re
import sqlite3
import sys
import time

from . import downloads_fs as fs, photo_model, screenshot_reader, version_fs
from .pictures import prepare, SMALLEST

DATABASE = "photos.sqlite3"
INDEX = ".jarvis_photos"
SAVED = ("approved", DATABASE, DATABASE + "-journal", DATABASE + "-wal", DATABASE + "-shm",
         *photo_model.FILES, *(n + ".part" for n in photo_model.FILES))
TYPES = {".jpeg", ".jpg", ".webp", ".png", ".tif", ".tiff", ".bmp"}
SCREEN = re.compile(r"screen[ _-]?(?:shot|cap|record)|snip(?:ping)?(?:[ _-]|$)|bildschirmfoto|schermopname|capture d.écran", re.I)
MINIMUM = 0.22


def check_folder(folder):
    version_fs.local(folder)
    fs.directory(folder, trash=True)  # a hidden directory, but never a link
    for name in SAVED:
        path = folder / name
        if path.is_symlink():
            raise OSError("link")
        if path.exists():
            fs.stamp(path)


def candidates(root, wait):
    version_fs.local(root)
    fs.directory(root)
    excluded = set(screenshot_reader.folders()) if sys.platform != "darwin" else set()
    todo = [root]
    while todo:
        wait()
        parent = todo.pop()
        if parent in excluded or SCREEN.search(parent.name):
            continue
        try:
            fs.directory(parent)
            with os.scandir(parent) as entries:
                for item in entries:
                    wait()
                    path = Path(item.path)
                    if SCREEN.search(item.name):
                        continue
                    try:
                        if item.is_dir(follow_symlinks=False):
                            fs.directory(path)
                            todo.append(path)
                        elif path.suffix.casefold() in TYPES:
                            mark = fs.stamp(path)
                            if 0 < mark.size <= 50_000_000 and not screenshot_reader.system_named(path):
                                yield path, mark
                    except OSError:
                        continue
        except OSError:
            continue


def taken(image, mark):
    meta = image.getexif()
    for value in (meta.get(36867), meta.get_ifd(0x8769).get(36867), meta.get(306)):
        if value:
            try:
                return datetime.strptime(str(value)[:10], "%Y:%m:%d").date()
            except ValueError:
                pass
    return date.fromtimestamp(mark.modified / 1e9)


def read(path, mark):
    from PIL import Image, ImageOps

    try:
        with Image.open(io.BytesIO(screenshot_reader.pixels(path, mark))) as image:
            if min(image.size) < SMALLEST or image.width * image.height > 80_000_000 or getattr(image, "is_animated", False):
                return None
            if SCREEN.search(str(image.getexif().get(305, ""))):
                return None
            day = taken(image, mark)
            image.draft("RGB", (448, 448))
            return day, ImageOps.exif_transpose(image)
    except Exception:  # one damaged photo or unreadable EXIF block shouldn't spoil a search
        return None


def search(db, root, subject, period, model, wait):
    """Never follow a name from the database. Rank only ordinary files found on this pass."""
    import heapq
    import numpy as np

    query = model.vector(text="a photo of " + subject)
    best = []
    db.execute("PRAGMA secure_delete=ON")
    db.execute("CREATE TABLE IF NOT EXISTS photos (id TEXT PRIMARY KEY, day TEXT, vector BLOB)")
    db.execute("CREATE TEMP TABLE seen (id TEXT PRIMARY KEY)")
    for i, (path, mark) in enumerate(candidates(root, wait)):
        key = hashlib.sha256(os.fsencode(path) + repr(mark).encode()).hexdigest()
        row = db.execute("SELECT day,vector FROM photos WHERE id=?", (key,)).fetchone()
        if row:
            day, vector = date.fromisoformat(row[0]), np.frombuffer(row[1], dtype="<f4")
        else:
            photo = read(path, mark)
            if not photo:
                continue
            day, image = photo
            wait()
            with image:
                vector = model.vector(image=image)
            db.execute("INSERT INTO photos VALUES (?,?,?)", (key, day.isoformat(), vector.tobytes()))
        db.execute("INSERT OR IGNORE INTO seen VALUES (?)", (key,))
        if i % 32 == 0:
            db.commit()
        if period and not period[0] <= day < period[1]:
            continue
        score = float(query @ vector)
        if MINIMUM <= score <= 1.0001:
            heapq.heappush(best, (score, i, path, mark))
            if len(best) > 9:
                heapq.heappop(best)
    db.execute("DELETE FROM photos WHERE id NOT IN (SELECT id FROM seen)")
    db.execute("DROP TABLE temp.seen")
    db.commit()
    found = []
    for score, _, path, mark in sorted(best, reverse=True):
        wait()
        try:
            if pic := prepare(screenshot_reader.pixels(path, mark)):
                found.append(pic)
        except OSError:
            pass
    return found


def worker(pipe, paused, root, folder, subject, period, download):
    """No language model, speech or UI in this process. The parent watches the game and power."""
    def wait():
        while paused.is_set():
            time.sleep(.25)

    try:
        import psutil

        psutil.Process().nice(psutil.IDLE_PRIORITY_CLASS if sys.platform == "win32" else 15)
        wait()
        check_folder(folder)
        model = photo_model.Model(folder, download, wait)
        wait()
        with closing(sqlite3.connect(folder / DATABASE)) as db:
            result = search(db, root, subject, period, model, wait)
        pipe.send(("", result))
    except ImportError:
        pipe.send(("I need ONNX Runtime, tokenizers and the picture tools installed on this computer.", []))
    except Exception:
        pipe.send(("I couldn't search your photos. Check the Pictures folder and the local model download.", []))
    finally:
        pipe.close()
