"""The photo worker reads only local pictures. It returns at most nine small JPEGs."""
from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime
import hashlib
import heapq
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
SAVED = ("approved", "screens-approved", DATABASE, DATABASE + "-journal", DATABASE + "-wal", DATABASE + "-shm",
         *photo_model.FILES, *(n + ".part" for n in photo_model.FILES))
TYPES = {".jpeg", ".jpg", ".webp", ".png", ".tif", ".tiff", ".bmp"}
SCREEN = re.compile(r"screen[ _-]?(?:shot|cap|record)|snip(?:ping)?(?:[ _-]|$)|bildschirmfoto|schermopname|capture d.écran", re.I)
MINIMUM = 0.32
LIMIT = 9


def check_folder(folder):
    version_fs.local(folder)
    fs.directory(folder, trash=True)  # a hidden directory, but never a link
    for name in SAVED:
        path = folder / name
        if path.is_symlink():
            raise OSError("link")
        if path.exists():
            fs.stamp(path)


def candidates(root, wait, shots=False):
    version_fs.local(root)
    fs.directory(root)
    captures = set(screenshot_reader.folders()) if shots or sys.platform != "darwin" else set()
    todo = [(root, False, True)]
    if shots:
        # On macOS the screenshot directory may be the Desktop. Never descend into it.
        todo.extend((p, sys.platform == "win32", False) for p in captures if not p.is_relative_to(root))
    while todo:
        wait()
        parent, captured, recurse = todo.pop()
        if not shots and (parent in captures or SCREEN.search(parent.name)):
            continue
        try:
            version_fs.local(parent)
            fs.directory(parent)
            with os.scandir(parent) as entries:
                for item in entries:
                    wait()
                    path = Path(item.path)
                    named = captured or bool(SCREEN.search(item.name))
                    try:
                        if item.is_dir(follow_symlinks=False):
                            if recurse and not item.name.lower().endswith((".photoslibrary", ".photolibrary")):
                                fs.directory(path)
                                todo.append((path, named or sys.platform != "darwin" and path in captures, True))
                        elif path.suffix.casefold() in TYPES:
                            mark = fs.stamp(path)
                            if 0 < mark.size <= 50_000_000 and (named or screenshot_reader.system_named(path)) == shots:
                                yield path, mark
                    except OSError:
                        continue
        except (OSError, version_fs.Unsafe):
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


def read(path, mark, shots=False):
    from PIL import Image, ImageOps

    try:
        with Image.open(io.BytesIO(screenshot_reader.pixels(path, mark))) as image:
            if min(image.size) < SMALLEST or image.width * image.height > 80_000_000 or getattr(image, "is_animated", False):
                return None
            if not shots and SCREEN.search(str(image.getexif().get(305, ""))):
                return None
            day = taken(image, mark)
            image.draft("RGB", (448, 448))
            return day, ImageOps.exif_transpose(image), location(image)
    except Exception:  # one damaged photo or unreadable EXIF block shouldn't spoil a search
        return None


@dataclass(frozen=True)
class Filters:
    period: tuple[date, date] | None = None
    month: int = 0
    place: tuple[str, float, float] | None = None
    shots: bool = False
    before: tuple[float, str] | None = None

    def includes(self, day, location):
        if self.period and not self.period[0] <= day < self.period[1]:
            return False
        if self.month and day.month != self.month:
            return False
        if not self.place:
            return True
        from .globe import distance
        name, lat, lon = self.place
        x, y, city = location
        if x is not None and y is not None:
            return distance({"lat": lat, "lon": lon}, {"lat": x, "lon": y}) <= 25
        return city == city_key(name)


def filters(period):
    return period if isinstance(period, Filters) else Filters(period)


def city_key(city):
    return hashlib.sha256(city.strip().casefold().encode()).hexdigest() if city else ""


def location(image):
    """Keep a coarse position or a city fingerprint. Never use captions or file text as prompts."""
    try:
        gps = image.getexif().get_ifd(34853)
        if gps and gps[1] in ("N", "S") and gps[3] in ("E", "W"):
            def degrees(i):
                d, m, s = map(float, gps[i])
                return round((d + m / 60 + s / 3600) * (-1 if gps[i - 1] in ("S", "W") else 1), 2)
            lat, lon = degrees(2), degrees(4)
            if abs(lat) <= 90 and abs(lon) <= 180:
                return lat, lon, ""
        city = image.info.get("City") or image.info.get("Location")
        if not city and image.format == "JPEG":
            from PIL.IptcImagePlugin import getiptcinfo
            city = (getiptcinfo(image) or {}).get((2, 90))
        if isinstance(city, bytes):
            city = city.decode("utf-8")
        if isinstance(city, str) and len(city) <= 100:
            return None, None, city_key(city)
    except Exception:  # damaged or incomplete GPS/IPTC data
        pass
    return None, None, ""


class Page(list):
    """Only the thumbnails and the cursor travel back to the local display."""
    before = None
    unsure = False


class Ranking:
    """A bounded top page, with a stable tie break even if the directory order changes."""
    def __init__(self, model, subject, scope):
        self.scope = scope
        self.query = None
        if subject:
            if hasattr(model, "query"):
                self.query = model.query(subject)
            else:
                self.query = model.vector(text="a photo of " + subject)
        self.best = []
        self.count = self.total = self.squares = self.high = 0

    def observe(self, score):
        self.count += 1
        self.total += score
        self.squares += score * score
        self.high = max(self.high, score)

    def consider(self, key, day, location, vector, item):
        if self.query is None:
            score = day.toordinal()
        else:
            score = float(self.query @ vector)
            if not -1.0001 <= score <= 1.0001:
                return
            # Estimate the background across this collection, before date filters or paging.
            self.observe(score)
            if score < MINIMUM:
                return
        if self.scope.before and (score, key) >= self.scope.before:
            return
        if self.scope.includes(day, location):
            heapq.heappush(self.best, (score, key, item))
            if len(self.best) > LIMIT + 1:
                heapq.heappop(self.best)

    def cutoff(self):
        # tools/measure_photos.py. Some subjects score high even on unrelated pictures.
        # Don't estimate the spread from a handful, or reject a whole album of strong matches.
        if self.count < 64:
            return MINIMUM
        mean = self.total / self.count
        spread = max(0, self.squares / self.count - mean * mean) ** .5
        if self.high < min(.40, mean + max(.01, 2.75 * spread)):
            return float("inf")
        return max(MINIMUM, min(.40, max(self.high - .04, mean + 2.25 * spread)))

    def page(self, preview, wait):
        page = Page()
        cutoff = self.cutoff()
        for score, key, item in sorted(self.best, reverse=True):
            if score < cutoff:
                break
            if len(page) == LIMIT:
                page.before = last
                break
            wait()
            try:
                if pic := preview(item):
                    page.append(pic)
                    last = score, key
                    page.unsure |= score < .36 or score < cutoff + .01
            except OSError:
                pass
        return page


def folders(db, root, ranking, model, wait):
    """Never follow a name from the database. Rank only ordinary files found on this pass."""
    import numpy as np

    shots = ranking.scope.shots
    table = "screens" if shots else "photos"
    db.execute(f"CREATE TABLE IF NOT EXISTS {table} (id TEXT PRIMARY KEY, day TEXT, vector BLOB, lat REAL, lon REAL, city TEXT)")
    if "city" not in {row[1] for row in db.execute(f"PRAGMA table_info({table})")}:
        # Existing vectors are still good. Fill missing positions only on a place search.
        for col in ("lat REAL", "lon REAL", "city TEXT"):
            db.execute(f"ALTER TABLE {table} ADD COLUMN {col}")
    db.execute("CREATE TEMP TABLE seen (id TEXT PRIMARY KEY)")
    for i, (path, mark) in enumerate(candidates(root, wait, shots)):
        key = hashlib.sha256(os.fsencode(path) + repr(mark).encode()).hexdigest()
        row = db.execute(f"SELECT day,vector,lat,lon,city FROM {table} WHERE id=?", (key,)).fetchone()
        if row and (row[4] is not None or not ranking.scope.place):
            day, vector, position = date.fromisoformat(row[0]), np.frombuffer(row[1], dtype="<f4"), row[2:]
        else:
            photo = read(path, mark, shots)
            if not photo:
                continue
            day, image, position = photo
            wait()
            with image:
                vector = np.frombuffer(row[1], dtype="<f4") if row else model.vector(image=image)
            db.execute(f"INSERT OR REPLACE INTO {table} VALUES (?,?,?,?,?,?)", (key, day.isoformat(), vector.tobytes(), *position))
        db.execute("INSERT OR IGNORE INTO seen VALUES (?)", (key,))
        if i % 32 == 0:
            db.commit()
        ranking.consider(key, day, position, vector, (path, mark))
    db.execute(f"DELETE FROM {table} WHERE id NOT IN (SELECT id FROM seen)")
    db.execute("DROP TABLE temp.seen")
    db.commit()


def search(db, root, subject, period, model, wait):
    db.execute("PRAGMA secure_delete=ON")
    ranking = Ranking(model, subject, filters(period))
    folders(db, root, ranking, model, wait)
    return ranking.page(lambda item: prepare(screenshot_reader.pixels(*item)), wait)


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
