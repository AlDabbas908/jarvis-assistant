"""Local photo comparisons. Only the current directory walk can nominate a file.
Cache measurements by file identity, never paths to follow or full images.
"""
from __future__ import annotations

from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass
from functools import lru_cache
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
from typing import NamedTuple

from . import downloads_fs as fs, photo_index, screenshot_reader, version_fs

CACHE = ".jarvis_photo_review"
DATABASE = "review.sqlite3"
SIDE = set(".mov .mp4 .aae .xmp .dng .raw .cr2 .cr3 .crw .arw .nef .nrw .orf .raf .rw2 .pef .srw .heic .heif".split())
EDIT = re.compile(r"(?:[ _.-]+(?:edit(?:ed)?|retouched|adjusted|modified|enhanced|original)(?:[ _.-]*\d+)?)$", re.I)
COPY = re.compile(r"(?:\s*\(\d+\)|[ _.-]+(?:copy|small|resized|thumb|compressed)\d*)$", re.I)
FAVOURITE = re.compile(r"(?:^|[ _.-])(?:favou?rites?|starred)(?:$|[ _.-])", re.I)


def folder(path):
    """Check the whole chain, including a library or link above an explicitly named folder."""
    if any(p.casefold().endswith((".photoslibrary", ".photolibrary")) for p in path.parts):
        raise OSError("Photos library")
    key = version_fs.folder_key(path)
    if sys.platform == "darwin" and hasattr(os, "ST_LOCAL") and not os.statvfs(path).f_flag & os.ST_LOCAL:
        raise OSError("network folder")
    return key


def database(directory):
    version_fs.parents(directory)
    directory.mkdir(mode=0o700, exist_ok=True)
    fs.directory(directory, trash=True)
    for tail in ("", "-journal", "-wal", "-shm"):
        path = directory / (DATABASE + tail)
        try:
            fs.stamp(path)
        except FileNotFoundError:
            pass
    return directory / DATABASE


def family(path):
    stem = re.sub(r"^img_e(?=\d)", "img_", path.stem.casefold())
    return EDIT.sub("", stem)


def companions(parent, wait):
    """Protect both sides of Live Photos, edits (including iPhone IMG_E…) and RAW pairs.
    Even an offline companion counts. Don't open or stat it.
    """
    originals, edits, paired = set(), set(), set()
    with os.scandir(parent) as entries:
        for item in entries:
            wait()
            # iCloud sometimes represents an offline companion as .IMG_1234.MOV.icloud.
            name = item.name
            if name.casefold().endswith(".icloud"):
                name = name[:-7].lstrip(".")
            path = Path(name)
            ext = path.suffix.casefold()
            if ext in SIDE:
                paired.add(family(path))
            elif ext in photo_index.TYPES:
                key = family(path)
                (originals if key == path.stem.casefold() else edits).add(key)
    return paired | (originals & edits)


def candidates(root, wait):
    device, _ = folder(root)
    todo = [root]
    while todo:
        wait()
        parent = todo.pop()
        try:
            key = folder(parent)
            if key[0] != device:
                continue
            paired = companions(parent, wait)
            with os.scandir(parent) as entries:
                for item in entries:
                    wait()
                    path = Path(item.path)
                    try:
                        if item.is_dir(follow_symlinks=False):
                            if not fs.protected(item.name, item.stat(follow_symlinks=False)):
                                todo.append(path)
                        elif path.suffix.casefold() in photo_index.TYPES and family(path) not in paired:
                            mark = fs.stamp(path)
                            if mark.device == device and 0 < mark.size <= 50_000_000:
                                yield path, key, mark
                    except OSError:
                        continue
        except (OSError, version_fs.Unsafe):
            if parent == root:
                raise


class Features(NamedTuple):
    digest: str
    width: int
    height: int
    day: str
    captured: bool
    place: str
    stars: int
    sharpness: float
    problem: str
    hashes: tuple[int, ...]
    pattern: bytes


@dataclass(frozen=True, slots=True, eq=False)
class Photo:
    path: Path
    parent: tuple
    mark: fs.Stamp
    info: Features

    def rank(self):
        f = self.info
        favourite = f.stars > 0 or any(FAVOURITE.search(s) for s in self.path.parts)
        edited = family(self.path) != self.path.stem.casefold()
        original = not COPY.search(self.path.stem)
        # Reward detail as well as pixels. A large, soft re-export shouldn't win on area alone.
        detail = (f.width * f.height) ** .5 * (1 + min(f.sharpness, 40) / 20)
        return (favourite, f.stars, bool(edited), not f.problem, f.captured + bool(f.place), original,
                detail, self.mark.size, -self.mark.modified, str(self.path))


@dataclass(frozen=True, slots=True)
class Group:
    label: str
    photos: tuple[Photo, ...]
    best: Photo | None  # A single black or blurry picture isn't a set of doubles.


def _place(meta):
    """Only numeric coordinates. Never look up the address or pass EXIF strings to the display."""
    try:
        gps = meta.get_ifd(0x8825)
        def degrees(key, positive, negative, bound):
            d, m, s = map(float, gps[key])
            value = d + m / 60 + s / 3600
            if not 0 <= value <= bound or gps[key - 1] not in (positive, negative):
                raise ValueError
            return value if gps[key - 1] == positive else -value

        return f"{degrees(2, 'N', 'S', 90):.4f}, {degrees(4, 'E', 'W', 180):.4f}"
    except (KeyError, ValueError, TypeError, ArithmeticError):
        return ""


def quality(image):
    """Measure focus on a common scale. Look for a sharp subject anywhere in the frame.
    Smooth skies have little edge energy. Dark scenes are too noisy to judge reliably.
    """
    import numpy as np

    grey = np.asarray(image, dtype=np.float32)
    centre = grey[1:-1, 1:-1]
    dx, dy = grey[1:-1, 2:] - centre, grey[2:, 1:-1] - centre
    lap = np.abs(dx + dy + grey[1:-1, :-2] + grey[:-2, 1:-1] - 2 * centre)
    sharp = float(np.sqrt(np.mean(lap * lap)))
    if grey.max() <= 6:
        return sharp, "Black"
    if grey.mean() < 48 or grey.std() < 22 or min(image.size) < 80:
        return sharp, ""
    edges = float(np.mean(dx * dx + dy * dy)) ** .5
    # Defocus spreads a real edge over many pixels. Even a small sharp foreground vetoes it.
    blurred = edges > 1.3 and sharp < .75 * edges and np.count_nonzero(lap > 24) < 8
    return sharp, "Possibly blurry" if blurred else ""


@lru_cache(maxsize=1)
def _cosines():
    import numpy as np
    return np.cos(np.pi / 24 * np.outer(np.arange(8), np.arange(24) + .5))


def signature(rgb, grey):
    """Low-frequency perceptual hash at each quarter turn, plus a small colour check.
    Median thresholding ignores exposure. Don't match featureless pictures by appearance.
    """
    import numpy as np
    from PIL import Image

    small = np.asarray(grey.resize((24, 24), Image.Resampling.LANCZOS))
    if small.std() < 9:
        return (), b""
    basis = _cosines()
    coeff = basis @ small @ basis.T
    flip = np.where(np.arange(8) % 2, -1, 1)
    hashes = []
    for rotated in (coeff, coeff.T * flip[:, None], coeff * flip * flip[:, None], coeff.T * flip):
        bits = rotated.ravel()[1:]
        hashes.append(int.from_bytes(np.packbits(bits > np.median(bits)), "big"))
    pattern = rgb.resize((16, 16), Image.Resampling.BOX).tobytes()
    return tuple(hashes), pattern


def inspect(path, mark):
    from PIL import Image, ImageOps

    try:
        raw = screenshot_reader.pixels(path, mark)
        with Image.open(io.BytesIO(raw)) as image:
            if min(image.size) < 16 or image.width * image.height > 80_000_000 or getattr(image, "is_animated", False):
                return None
            meta = image.getexif()
            day = photo_index.taken(image, mark).isoformat()
            captured = bool(meta.get(36867) or meta.get_ifd(0x8769).get(36867) or meta.get(306))
            place = _place(meta)
            stars = min(5, max(0, int(meta.get(18246, 0)), round(int(meta.get(18249, 0)) / 20)))
            w, h = image.size
            if meta.get(274) in (5, 6, 7, 8):
                w, h = h, w
            image.draft("RGB", (320, 320))
            image.thumbnail((320, 320))
            rgb = ImageOps.exif_transpose(image).convert("RGB")
            grey = rgb.convert("L")
            sharp, problem = quality(grey)
            hashes, pattern = signature(rgb, grey)
            return Features(hashlib.sha256(raw).hexdigest(), w, h, day, captured, place, stars, sharp, problem, hashes, pattern)
    except Exception:  # a damaged file, decoder or EXIF record
        return None


def _similar(a, b, turn):
    """Require the layout and colour to agree, not just a hash collision or the same skyline."""
    import numpy as np

    ratio = a.width / a.height * (b.width / b.height if turn % 2 else b.height / b.width)
    if not .88 < ratio < 1.14:
        return False
    x = np.rot90(np.frombuffer(a.pattern, np.uint8).reshape(16, 16, 3), turn).astype(np.float32)
    y = np.frombuffer(b.pattern, np.uint8).reshape(16, 16, 3).astype(np.float32)
    x, y = x / max(1, x.mean()), y / max(1, y.mean())
    delta = np.abs(x - y)
    return delta.mean() < .145 * (x.std() + y.std()) and delta.max() < 1.15


def bands(value):
    # Disjoint slices of a 63-bit hash. Ignore the padding bit.
    for offset in range(1, 61, 12):
        yield offset, (value >> offset) & 4095


def groups(photos, wait):
    """One anchor per scene, no transitive chains. Exact lookup stays constant time even
    with thousands of copies. Cap crowded buckets to bound work on repetitive images.
    """
    exact, buckets, sets, singles = {}, defaultdict(list), [], []
    # Prefer a full-size anchor. Filesystem enumeration order can otherwise change the sets.
    for photo in sorted(photos, key=lambda p: (-p.info.width * p.info.height, str(p.path))):
        wait()
        f = photo.info
        if f.problem:
            singles.append(Group(f.problem, (photo,), None))
        group = exact.get(f.digest)
        if group is None:
            for turn, value in enumerate(f.hashes):
                seen = set()
                for band in bands(value):
                    for i in buckets.get(band, ()):
                        if i in seen:
                            continue
                        seen.add(i)
                        other = sets[i][0].info
                        if (value ^ other.hashes[0]).bit_count() <= 12 and _similar(f, other, turn):
                            group = sets[i]
                            break
                    if group is not None:
                        break
                if group is not None:
                    break
            if group is None:
                group = []
                if f.hashes:
                    for band in bands(f.hashes[0]):
                        bucket = buckets[band]
                        if len(bucket) < 64:
                            bucket.append(len(sets))
                sets.append(group)
            exact[f.digest] = group
        group.append(photo)
    result, paired = [], set()
    for group in sets:
        wait()
        if len(group) > 1:
            # An exported edit can be in a different album from its original.
            originals = {p.path.stem.casefold() for p in group}
            pairs = {family(p.path) for p in group if family(p.path) != p.path.stem.casefold()} & originals
            if pairs:
                paired.update(p for p in group if family(p.path) in pairs)
                group = [p for p in group if family(p.path) not in pairs]
                if len(group) < 2:
                    continue
            label = "Exact copies" if all(p.info.digest == group[0].info.digest for p in group) else "Similar photos"
            result.append(Group(label, tuple(sorted(group, key=lambda p: str(p.path))), max(group, key=Photo.rank)))
    return result + [g for g in singles if g.photos[0] not in paired]


def scan(root, directory, wait, progress):
    """Checkpoint while walking. On resume, re-enumerate to exclude missing and changed files."""
    with closing(sqlite3.connect(database(directory))) as db:
        db.execute("PRAGMA secure_delete=ON")
        db.execute("CREATE TABLE IF NOT EXISTS measurements (id TEXT PRIMARY KEY, features TEXT, pattern BLOB)")
        db.execute("CREATE TEMP TABLE seen (id TEXT PRIMARY KEY)")

        def photos():
            for n, (path, parent, mark) in enumerate(candidates(root, wait), 1):
                key = hashlib.sha256(os.fsencode(path) + repr(mark).encode()).hexdigest()
                row = db.execute("SELECT features,pattern FROM measurements WHERE id=?", (key,)).fetchone()
                if row:
                    info = Features(*json.loads(row[0]), row[1])
                else:
                    info = inspect(path, mark)
                    if info:
                        db.execute("INSERT INTO measurements VALUES (?,?,?)", (key, json.dumps(info[:-1]), info.pattern))
                if info:
                    db.execute("INSERT OR IGNORE INTO seen VALUES (?)", (key,))
                    yield Photo(path, parent, mark, info)
                progress(n)
                if not n % 32:
                    db.commit()

        try:
            result = groups(photos(), wait)
            db.execute("DELETE FROM measurements WHERE id NOT IN (SELECT id FROM seen)")
            return result
        finally:
            db.commit()
