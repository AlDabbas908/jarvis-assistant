"""From pictures taken all round a thing to its shape: the part of scan.py that is all sums. No model makes anything up here.

1. Where the phone was for each picture, from what the pictures have in common (COLMAP, BSD, https://github.com/colmap/colmap). That takes something
   to hold on to, so a plain table with a plain thing on it doesn't work, and the thing has to stand still.
2. What of each picture is the thing (U2-Net, as for taking a background out of a photo), and which plane it stands on.
3. All that no picture shows to be empty is taken to be the thing. That gives a closed shape, without its hollows.
4. The hollows: the pictures are laid over each other at each depth, and where they agree is where the surface is. Where they don't, as on
   anything plain, shiny or see-through, it stays as in 3.

It runs as a program of its own (python -m jarvis.scan_shape), as it takes all the computer has for a minute or more, and can be stopped at any time.
"""
from __future__ import annotations

import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import numpy as np

FEWEST = 12          # pictures whose place has to be known
SHARE = 0.5          # and how much of all pictures that has to be
FEATURES = 3000      # looked for in each picture
WORK = 640           # pixels across, for step 4
GRID = 150           # little cubes along its longest side
SEEN_AS_IT = 0.86    # how many of the pictures have to agree that something is part of it: outlines are now and then wrong
DEEP = 0.28          # how far under the outlines a hollow is looked for, of its longest side
STEPS = 34
NEIGHBOURS = 6
ALIKE = 0.62         # how well pictures have to agree before a depth counts


class CantScan(Exception):
    """Why there is no shape, by one word that scan.py has a sentence for: lost, nothing, oneside."""


@dataclass
class View:
    name: str
    turn: np.ndarray     # world to camera
    move: np.ndarray
    f: float             # of the picture as step 1 had it, in pixels
    k: float             # how its lens bends
    size: tuple          # across, down
    mask: np.ndarray | None = None   # how surely each point is the thing, 0 to 1, small

    @property
    def at(self):
        return -self.turn.T @ self.move

    def see(self, p):
        """Points in the world as (across, down) from 0 to 1, and how far in front."""
        q = p @ self.turn.T.astype(p.dtype) + self.move.astype(p.dtype)
        z = np.where(q[..., 2] > 1e-6, q[..., 2], np.inf)
        x, y = q[..., 0] / z, q[..., 1] / z
        bend = 1 + self.k * (x * x + y * y)
        return x * bend * self.f / self.size[0] + 0.5, y * bend * self.f / self.size[1] + 0.5, q[..., 2]

    def rays(self, u, v):
        """The other way: the direction each place of the picture looks in, in the world, one unit deep."""
        x, y = (u - 0.5) * self.size[0] / self.f, (v - 0.5) * self.size[1] / self.f
        a, b = x, y
        for _ in range(4):
            bend = 1 + self.k * (a * a + b * b)
            a, b = x / bend, y / bend
        return np.stack([a, b, np.ones_like(a)], -1) @ self.turn


# ---------- 1. where the phone was ----------
def places(pictures: Path, work: Path, film: bool, say=lambda *a: None) -> tuple[list[View], np.ndarray]:
    """film: they come in order, so only neighbours and every now and then a far one have to be compared."""
    import pycolmap

    pycolmap.logging.minloglevel = 3
    pycolmap.set_random_seed(0)
    names, db = sorted(p.name for p in pictures.glob("*.jpg")), work / "seen.db"
    db.unlink(missing_ok=True)
    look = pycolmap.FeatureExtractionOptions()
    look.sift.max_num_features, look.sift.first_octave = FEATURES, 0
    pycolmap.extract_features(db, pictures, names, camera_mode=pycolmap.CameraMode.SINGLE, extraction_options=look, reader_options=pycolmap.ImageReaderOptions(camera_model="SIMPLE_RADIAL"))
    say("places", 0.15)
    if film:
        n, pairs = len(names), []
        for i in range(n):
            pairs += [(names[i], names[j]) for j in range(i + 1, n) if j - i <= 7 or (j - i) % 5 == i % 5]
        (work / "pairs.txt").write_text("\n".join(" ".join(p) for p in pairs))
        pycolmap.match_image_pairs(db, pairing_options=pycolmap.ImportedPairingOptions(match_list_path=str(work / "pairs.txt")))
    else:
        pycolmap.match_exhaustive(db)
    say("places", 0.6)
    (work / "places").mkdir(exist_ok=True)
    how = pycolmap.IncrementalPipelineOptions()
    how.random_seed = 0
    found = pycolmap.incremental_mapping(db, pictures, work / "places", how)
    best = max(found.values(), key=lambda r: r.num_reg_images(), default=None)
    if best is None or best.num_reg_images() < max(FEWEST, SHARE * len(names)):
        raise CantScan("lost")
    views = []
    for im in best.images.values():
        if not im.has_pose:
            continue
        cam, pose = best.cameras[im.camera_id], im.cam_from_world().matrix()
        views.append(View(im.name, pose[:, :3], pose[:, 3], float(cam.params[0]), float(cam.params[3]), (cam.width, cam.height)))
    points = np.array([p.xyz for p in best.points3D.values() if p.error < 2 and p.track.length() >= 3])
    return sorted(views, key=lambda v: v.name), points


# ---------- 2. what is the thing, and what does it stand on ----------
def outlines(views: list[View], pictures: Path, model: Path, say=lambda *a: None):
    from PIL import Image

    from .u2net import Outliner
    find = Outliner(model)

    def one(v):
        with Image.open(pictures / v.name) as im:
            v.mask = find(im)
    with ThreadPoolExecutor(2) as pool:
        for i, _ in enumerate(pool.map(one, views)):
            say("outlines", (i + 1) / len(views))


def _read(picture, u, v, outside=0.0):
    """A small picture at places from 0 to 1, in between its points too."""
    from scipy.ndimage import map_coordinates
    h, w = picture.shape
    return map_coordinates(picture, [v * h - 0.5, u * w - 0.5], order=1, mode="constant", cval=outside)


def middle(views) -> np.ndarray:
    """The point that all of them look at."""
    a, b = np.zeros((3, 3)), np.zeros(3)
    for v in views:
        m = np.clip(v.mask - 0.5, 0, 1)
        if m.sum() < 1:
            continue
        ys, xs = np.mgrid[:m.shape[0], :m.shape[1]]
        way = v.rays(np.array((m * (xs + 0.5)).sum() / m.sum() / m.shape[1]), np.array((m * (ys + 0.5)).sum() / m.sum() / m.shape[0]))
        way /= np.linalg.norm(way)
        flat = np.eye(3) - np.outer(way, way)
        a, b = a + flat, b + flat @ v.at
    if np.linalg.cond(a) > 1e6:
        raise CantScan("nothing")
    return np.linalg.solve(a, b)


def table(views, points, mid) -> tuple[np.ndarray, float]:
    """(up, height): the plane that it stands on, with the phone on its upper side. up . p = height on it."""
    eyes = np.array([v.at for v in views])
    far = np.median(np.linalg.norm(eyes - mid, axis=1))
    wide = far * np.median([np.sqrt((v.mask > 0.5).mean() * v.size[0] * v.size[1]) / v.f for v in views])  # roughly as big as the thing is
    near = points[np.linalg.norm(points - mid, axis=1) < max(2.5 * wide, 0.5 * far)]
    if len(near) < 60:
        raise CantScan("lost")
    pick, best = np.random.default_rng(1), (0, None, None)
    thin = far * 0.006
    # what is not the thing itself has more to say on the plane
    inside = np.mean([_read(v.mask, *v.see(near)[:2]) for v in views], axis=0)
    weight = np.where(inside > 0.6, 0.15, 1.0) * np.exp(-0.5 * (np.linalg.norm(near - mid, axis=1) / (0.9 * wide)) ** 2)  # what it stands on is right beside it: the floor may have more to see
    for _ in range(1500):
        p = near[pick.choice(len(near), 3, replace=False)]
        up = np.cross(p[1] - p[0], p[2] - p[0])
        long = np.linalg.norm(up)
        if long < 1e-9:
            continue
        up /= long
        d = up @ p[0]
        above = (eyes @ up - d)
        if (above > 0).mean() < 0.5:
            up, d, above = -up, -d, -above
        if (above > 0.05 * far).mean() < 0.9 or up @ mid - d < -0.05 * far:  # the phone goes over the table, never under it
            continue
        got = (weight * (np.abs(near @ up - d) < thin)).sum()
        if got > best[0]:
            best = (got, up, d)
    if best[1] is None:
        raise CantScan("lost")
    _, up, d = best
    # it may stand on something that stands on that, such as a board on a carpet: the highest level right beside it that has enough on it
    aside = near - mid
    beside = near[(inside < 0.4) & (np.linalg.norm(aside - np.outer(aside @ up, up), axis=1) < 0.95 * wide)]
    levels = np.sort(beside @ up - d)
    on = np.searchsorted(levels, levels + 2 * thin) - np.arange(len(levels))
    if len(levels) and len(tops := np.flatnonzero(on >= max(25, 0.3 * on.max()))) and levels[tops[-1]] > 4 * thin:
        d += levels[tops[-1]] + thin
        near = beside
    for _ in range(3):
        here = near[np.abs(near @ up - d) < thin]
        c = here.mean(axis=0)
        new = np.linalg.svd(here - c, full_matrices=False)[2][2]
        up = new if new @ up > 0 else -new
        d = up @ c
    return up, d


# ---------- 3. what no picture shows to be empty ----------
@dataclass
class Block:
    """A block of little cubes standing on the table. `to` turns the block's own axes (x, up, z) into the world's."""
    low: np.ndarray
    step: float
    shape: tuple
    to: np.ndarray

    def points(self):
        g = np.stack(np.meshgrid(*[np.arange(n, dtype=np.float32) for n in self.shape], indexing="ij"), -1).reshape(-1, 3)
        return ((g * self.step + self.low) @ self.to.T).astype(np.float32)


def _votes(views, p) -> np.ndarray:
    """How many of the pictures that have a place in them show the thing there."""
    def one(v):
        u, w, z = v.see(p)
        inside = (u > 0.004) & (u < 0.996) & (w > 0.004) & (w < 0.996) & (z > 0)
        return np.where(inside, _read(v.mask, u, w) > 0.5, False), inside
    yes, seen = np.zeros(len(p), np.float32), np.zeros(len(p), np.float32)
    with ThreadPoolExecutor() as pool:
        for a, b in pool.map(one, views):
            yes += a
            seen += b
    return np.where(seen >= max(4, 0.25 * len(views)), yes / np.maximum(seen, 1), 0)


def _biggest(full):
    from scipy.ndimage import label
    names, n = label(full)
    if not n:
        raise CantScan("nothing")
    return names == 1 + np.argmax(np.bincount(names.ravel())[1:])


def carve(views, mid, up, height) -> tuple[Block, np.ndarray]:
    side = np.cross(up, [1.0, 0, 0] if abs(up[0]) < 0.8 else [0, 0, 1.0])
    side /= np.linalg.norm(side)
    to = np.stack([side, up, np.cross(side, up)], 1)
    c, far = mid @ to, np.median([np.linalg.norm(v.at - mid) for v in views])
    low, high = c - 0.9 * far, c + 0.9 * far
    low[1], high[1] = height, height + 1.6 * far
    for n in (56, 72, GRID):  # closer and closer round it
        step = float((high - low).max() / n)
        block = Block(low, step, tuple(int(np.ceil(v)) + 1 for v in (high - low) / step), to)
        full = _biggest((_votes(views, block.points()) >= SEEN_AS_IT).reshape(block.shape))
        on = np.argwhere(full)
        low, high = low + (on.min(0) - 2.5) * step, low + (on.max(0) + 2.5) * step
        low[1] = max(low[1], height)
    if full.sum() < 300:
        raise CantScan("nothing")
    return block, full


# ---------- 4. its hollows ----------
def _depths(v, block, full, wide, high):
    """How far off the shape of step 3 is at each point of a picture of it, or inf."""
    from scipy.ndimage import binary_erosion, gaussian_filter, minimum_filter
    skin = full & ~binary_erosion(full, border_value=0)
    p = (np.argwhere(skin) * block.step + block.low) @ block.to.T
    u, w, z = v.see(p)
    x, y = (u * wide).astype(int), (w * high).astype(int)
    ok = (x >= 0) & (x < wide) & (y >= 0) & (y < high) & (z > 0)
    out = np.full((high, wide), np.inf, np.float32)
    np.minimum.at(out, (y[ok], x[ok]), z[ok].astype(np.float32))
    size = int(np.ceil(block.step * v.f * wide / v.size[0] / np.median(z))) * 2 + 1
    out = minimum_filter(out, size)
    on = np.isfinite(out)
    soft, much = gaussian_filter(np.where(on, out, 0), size / 2), gaussian_filter(on.astype(np.float32), size / 2)
    return np.where(on, soft / np.maximum(much, 1e-6), np.inf)


def _surface(i, views, grey, block, full, longest):
    """Where picture i and its neighbours agree that the surface is: (how far off, how surely), 0 for how surely where they don't."""
    from scipy.ndimage import median_filter, uniform_filter
    v, mine = views[i], grey[i]
    high, wide = mine.shape
    base = _depths(v, block, full, wide, high)
    on = np.isfinite(base)
    ys, xs = np.nonzero(on)
    if len(ys) < 50:
        return None
    y0, y1, x0, x1 = max(0, ys.min() - 4), min(high, ys.max() + 5), max(0, xs.min() - 4), min(wide, xs.max() + 5)
    cut = np.s_[y0:y1, x0:x1]
    on, start = on[cut], np.where(on, base, np.median(base[on]))[cut]
    u, w = np.meshgrid((np.arange(x0, x1) + 0.5) / wide, (np.arange(y0, y1) + 0.5) / high)
    rays = v.rays(u, w).astype(np.float32)
    eye = v.at.astype(np.float32)
    # neighbours far enough to the side to tell depths apart, and near enough to look alike
    ways = np.array([o.turn[2] for o in views])
    lean = np.degrees(np.arccos(np.clip(ways @ v.turn[2], -1, 1)))
    gaps = np.array([np.linalg.norm(o.at - v.at) for o in views]) / np.median(start)
    cost = np.abs(lean - 13) + np.where(gaps < 0.07, 90, 0) + np.where(np.arange(len(views)) == i, 999, 0)
    beside = [j for j in np.argsort(cost)[:NEIGHBOURS] if lean[j] < 32 and cost[j] < 60]
    if len(beside) < 2:
        return None
    size = 7
    a = mine[cut]
    am = uniform_filter(a, size)
    av = uniform_filter(a * a, size) - am * am
    offs = np.linspace(-0.03, DEEP, STEPS, dtype=np.float32) * longest
    alike = np.empty((STEPS, *a.shape), np.float32)
    keep = max(2, (len(beside) + 1) // 2)
    for s, off in enumerate(offs):
        p = eye + rays * (start + off)[..., None]
        each = []
        for j in beside:
            x, y, _ = views[j].see(p)
            b = _read(grey[j], x, y, -1.0)
            bm = uniform_filter(b, size)
            bv = uniform_filter(b * b, size) - bm * bm
            both = uniform_filter(a * b, size) - am * bm
            each.append(both / np.sqrt(np.maximum(av, 2e-5) * np.maximum(bv, 2e-5)))
        alike[s] = np.partition(np.stack(each), len(each) - keep, axis=0)[-keep:].mean(axis=0)  # some of them have something in the way
    alike = uniform_filter(alike, (1, 3, 3))
    best = alike.argmax(axis=0)
    top = np.take_along_axis(alike, best[None], 0)[0]
    l, r = (np.take_along_axis(alike, np.clip(best + k, 0, STEPS - 1)[None], 0)[0] for k in (-1, 1))
    bow = l - 2 * top + r
    fine = np.where((best > 0) & (best < STEPS - 1) & (bow < -1e-6), 0.5 * (l - r) / np.where(bow < -1e-6, bow, -1), 0)
    depth = start + offs[0] + (best + np.clip(fine, -0.5, 0.5)) * (offs[1] - offs[0])
    # a second depth that is nearly as good means that it can't be told, as on something plain or with stripes
    away = np.abs(np.arange(STEPS)[:, None, None] - best[None]) > 3
    second = np.where(away, alike, -1).max(axis=0)
    sure = on & (top > ALIKE) & (top - second > 0.06) & (av > 4e-5) & (np.abs(depth - median_filter(depth, 5)) < 0.02 * longest)
    out, much = np.zeros((high, wide), np.float32), np.zeros((high, wide), np.float32)
    out[cut], much[cut] = depth, np.where(sure, top, 0)
    return out, much, beside


def _at(picture, u, v):
    """The nearest point of a picture at places from 0 to 1, and 0 outside it."""
    h, w = picture.shape
    x, y = np.clip((u * w).astype(int), 0, w - 1), np.clip((v * h).astype(int), 0, h - 1)
    return np.where((u > 0) & (u < 1) & (v > 0) & (v < 1), picture[y, x], 0)


def _borne_out(i, views, seen, longest):
    """How surely, with 0 where fewer than two other pictures came to the same place by themselves."""
    if seen[i] is None:
        return None
    depth, much, beside = seen[i]
    ys, xs = np.nonzero(much)
    p = views[i].at + views[i].rays((xs + 0.5) / much.shape[1], (ys + 0.5) / much.shape[0]) * depth[ys, xs, None]
    same = np.zeros(len(ys), int)
    for j in beside:
        if seen[j] is None:
            continue
        u, w, z = views[j].see(p)
        same += (_at(seen[j][1], u, w) > 0) & (np.abs(_at(seen[j][0], u, w) - z) < 0.012 * longest)
    out = np.zeros_like(much)
    out[ys, xs] = np.where(same >= 2, much[ys, xs], 0)
    return out


def measure(views, pictures: Path, block, full, say=lambda *a: None) -> list:
    """For each picture how far off the surface is, and how surely."""
    from PIL import Image

    def small(v):
        with Image.open(pictures / v.name) as im:
            k = WORK / max(im.size)
            return np.asarray(im.convert("L").resize((round(im.width * k), round(im.height * k)), Image.Resampling.LANCZOS), np.float32) / 255
    longest = float(np.ptp(np.argwhere(full), axis=0).max() * block.step)
    with ThreadPoolExecutor() as pool:
        grey = list(pool.map(small, views))
        seen = []
        for i, one in enumerate(pool.map(lambda i: _surface(i, views, grey, block, full, longest), range(len(views)))):
            seen.append(one)
            say("surface", 0.9 * (i + 1) / len(views))
        sure = list(pool.map(lambda i: _borne_out(i, views, seen, longest), range(len(views))))
    return [s and (s[0], m) for s, m in zip(seen, sure)]


def hollow(views, seen, block, full) -> tuple[np.ndarray, float]:
    """The shape as a field, more than 0 inside and in cubes from its surface, and how much of its surface was really measured."""
    from scipy.ndimage import distance_transform_edt, gaussian_filter
    outline = distance_transform_edt(full) - distance_transform_edt(~full)
    outline = gaussian_filter(np.where(outline > 0, outline - 0.5, outline + 0.5).astype(np.float32), 0.8)
    band = 3.0
    near = outline > -2.5
    p = ((np.argwhere(near) * block.step + block.low) @ block.to.T).astype(np.float32)

    def fuse(i):
        if seen[i] is None:
            return None
        depth, much = seen[i]
        u, w, z = views[i].see(p)
        c = _at(much, u, w)
        inside = (z - _at(depth, u, w)) / block.step   # behind the surface is inside
        c = np.where(inside > band, 0, c)         # what is far behind it, this picture can't tell
        return np.clip(inside, -band, band) * c, c
    total, weight = np.zeros(len(p), np.float32), np.zeros(len(p), np.float32)
    with ThreadPoolExecutor() as pool:
        for got in pool.map(fuse, range(len(views))):
            if got:
                total += got[0]
                weight += got[1]
    fields = np.zeros((2, *full.shape), np.float32)
    fields[0][near], fields[1][near] = total, weight
    total, weight = (gaussian_filter(x, 0.8) for x in fields)   # what is measured beside a gap fills it, and one odd point is lost in the others
    prior = 0.5
    first = np.clip(outline, -band, band)
    out = np.minimum((total + prior * first) / (weight + prior), np.clip(outline + 0.5, -band, band))
    out = gaussian_filter(np.where(near, out, -band), 0.5).astype(np.float32)
    out = np.where(_biggest(out > 0) | (out <= 0), out, -0.5)
    skin = np.abs(outline) < 1
    return out, float((weight[skin] > 1).mean()) if skin.any() else 0.0


# ---------- the field as triangles ----------
_CORNERS = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]])
_TETS = [(0, 5, 1, 6), (0, 1, 2, 6), (0, 2, 3, 6), (0, 3, 7, 6), (0, 7, 4, 6), (0, 4, 5, 6)]


def surface(field: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Its surface at 0, closed: each cube is six pyramids, and each of those is cut in one or two triangles (marching tetrahedra)."""
    f = np.pad(field, 1, constant_values=-3.0)
    f = np.where(np.abs(f) < 1e-4, 1e-4, f)
    shape, flat = np.array(f.shape), f.ravel()
    inside = f > 0
    some = np.zeros(shape - 1, int)
    for c in _CORNERS:
        some += inside[tuple(slice(c[i], shape[i] - 1 + c[i]) for i in range(3))]
    cubes = np.argwhere((some > 0) & (some < 8))
    hop = np.array([shape[1] * shape[2], shape[2], 1])
    ids = (cubes[:, None] + _CORNERS[None]) @ hop
    where, tri = np.stack(np.unravel_index(ids, f.shape), -1), []

    def facing(rows, x, y, z):  # out of the thing, told by which way round the pyramid's corners go
        turned = np.einsum("ij,ij->i", np.cross(x, y), z) < 0
        rows[turned] = rows[turned][:, [0, 1, 4, 5, 2, 3]]
        tri.append(rows)
    for t in _TETS:
        four, at = ids[:, t], where[:, t]
        on = flat[four] > 0
        n, order = on.sum(1), np.argsort(~on, axis=1, kind="stable")   # those inside first
        four, at = np.take_along_axis(four, order, 1), np.take_along_axis(at, order[..., None], 1)
        for k in (1, 2, 3):
            (a, b, c, d), (pa, pb, pc, pd) = four[n == k].T, at[n == k].transpose(1, 0, 2)
            if k == 1:
                facing(np.stack([a, b, a, c, a, d], 1), pb - pa, pc - pa, pd - pa)
            elif k == 3:
                facing(np.stack([d, a, d, c, d, b], 1), pa - pd, pb - pd, pc - pd)
            else:
                facing(np.stack([a, c, a, d, b, d], 1), pd - pc, pb - pa, pc - pa)
                facing(np.stack([a, c, b, d, b, c], 1), pd - pc, pb - pa, pc - pa)
    ends = np.concatenate(tri).reshape(-1, 2)
    ends.sort(axis=1)
    key, back = np.unique(ends[:, 0] * flat.size + ends[:, 1], return_inverse=True)
    a, b = key // flat.size, key % flat.size
    pa, pb = (np.stack(np.unravel_index(i, f.shape), 1).astype(float) for i in (a, b))
    t = flat[a] / (flat[a] - flat[b])
    return pa + t[:, None] * (pb - pa) - 1, back.reshape(-1, 3)


# ---------- its colours, and all of it ----------
MOST_FACES = 36_000


def colours(p, facing, views, pictures: Path, block, full) -> np.ndarray:
    """What colour the thing is at each of those points, 0 to 1: from the pictures that see it, most from those that look straight at it."""
    from PIL import Image
    longest = float(np.ptp(np.argwhere(full), axis=0).max() * block.step)

    def one(v):
        with Image.open(pictures / v.name) as im:
            k = WORK / max(im.size)
            a = np.asarray(im.convert("RGB").resize((round(im.width * k), round(im.height * k)), Image.Resampling.LANCZOS), np.float32) / 255
        u, w, z = v.see(p)
        depth = _depths(v, block, full, a.shape[1], a.shape[0])
        d = _at(np.where(np.isfinite(depth), depth, 0), u, w)
        to = v.at - p
        straight = np.clip((to * facing).sum(1) / np.linalg.norm(to, axis=1), 0, 1)
        much = np.where((d > 0) & (np.abs(d - z) < 0.025 * longest), straight ** 3, 0) + 1e-6 * straight
        return np.stack([_read(a[..., c], u, w) for c in range(3)], 1) * much[:, None], much
    total, weight = np.zeros((len(p), 3)), np.zeros(len(p))
    with ThreadPoolExecutor() as pool:
        for a, b in pool.map(one, views):
            total += a
            weight += b
    return np.clip(total / np.maximum(weight, 1e-9)[:, None], 0, 1).astype(np.float32)


def solid(field, step):
    """The field as one closed Manifold, y up from 0, with no more faces than can be drawn and printed at ease."""
    import manifold3d as m
    v, tri = surface(field)
    whole = m.Manifold(m.Mesh(vert_properties=(v * step).astype(np.float32), tri_verts=tri.astype(np.uint32)))
    if whole.status() != m.Error.NoError or whole.is_empty():
        raise CantScan("nothing")
    whole = max(whole.decompose(), key=lambda x: x.volume())
    off = 0.15 * step
    while (out := whole.simplify(off)).num_tri() > MOST_FACES:
        off *= 1.4
    return out


def _faced(p, first) -> np.ndarray:
    """The points turned about y so that the thing stands square, with the side that was filmed first to the front (z)."""
    flat, turns = p[:, [0, 2]], np.radians(np.arange(0, 90, 1.0))

    def spun(a):
        return flat @ np.array([[np.cos(a), np.sin(a)], [-np.sin(a), np.cos(a)]])
    room = [float(np.prod(np.ptp(spun(a), axis=0))) for a in turns]
    front = np.arctan2(first[0], first[1])          # turning by this brings the first picture's side to z
    a = front
    if min(room) < 0.9 * max(room):                 # it has sides at all
        a = turns[int(np.argmin(room))]
        a += np.round((front - a) / (np.pi / 2)) * np.pi / 2
    out = p.copy()
    out[:, [0, 2]] = spun(a)
    return out


def scan(pictures: Path, work: Path, model: Path, film: bool = True, say=lambda *a: None) -> dict:
    """All of it. Writes work/shape.npz: points (its height is 1, and it stands on y 0), faces, colours. What it gives says how well it went."""
    views, points = places(pictures, work, film, say)
    outlines(views, pictures, model, say)
    views = [v for v in views if 0.002 < (v.mask > 0.5).mean() < 0.9]
    if len(views) < FEWEST:
        raise CantScan("nothing")
    mid = middle(views)
    up, height = table(views, points, mid)
    ways = np.array([v.at - mid for v in views]) - np.outer(np.array([v.at - mid for v in views]) @ up, up)
    side = ways[0] / np.linalg.norm(ways[0])
    round_ = np.sort(np.degrees(np.arctan2(ways @ np.cross(up, side), ways @ side)))
    gap = float(np.diff(np.append(round_, round_[0] + 360)).max())   # the widest side that was not filmed
    if gap > 200:
        raise CantScan("oneside")
    rise = np.array([v.at - mid for v in views])
    lowest = float(np.percentile(np.degrees(np.arcsin((rise @ up) / np.linalg.norm(rise, axis=1))), 10))  # how far from above even the lowest pictures are
    say("shape", 0.1)
    block, full = carve(views, mid, up, height)
    say("shape", 1.0)
    seen = measure(views, pictures, block, full, say)
    field, measured = hollow(views, seen, block, full)
    made = solid(field, block.step)
    mesh = made.calculate_normals(180).to_mesh()
    row = np.asarray(mesh.vert_properties).astype(float)
    p, n, tri = row[:, :3], row[:, 3:6], np.asarray(mesh.tri_verts)
    say("surface", 0.96)
    paint = colours((p + block.low) @ block.to.T, n @ block.to.T, views, pictures, block, field > 0)
    p = _faced(p, ((views[0].at - mid) @ block.to)[[0, 2]])
    low, high = p.min(0), p.max(0)
    p = (p - [(low[0] + high[0]) / 2, low[1], (low[2] + high[2]) / 2]) / (high[1] - low[1])
    np.savez_compressed(work / "shape.npz", points=p.astype(np.float32), faces=tri.astype(np.uint32), colours=(paint * 255).round().astype(np.uint8))
    size = (high - low) / (high[1] - low[1])
    return {"measured": round(measured, 3), "gap": round(gap), "low": round(lowest), "pictures": len(views), "size": [round(float(x), 4) for x in size]}


def main(folder: str, model: str):
    work = Path(folder)
    if hasattr(os, "nice"):  # on Windows scan.py starts it that way
        os.nice(10)

    def say(at, part):
        print(json.dumps({"at": at, "part": round(float(part), 3)}), flush=True)
    try:
        out = scan(work / "pictures", work, Path(model), say=say)
    except CantScan as e:
        out = {"error": str(e)}
    print(json.dumps({"done": out}), flush=True)


if __name__ == "__main__":
    main(*sys.argv[1:3])
