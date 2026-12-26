"""The shapes of things the user scanned (scan.py), each in a file of its own beside the designs. A design has one in a line of its own:
"scan scan_0123456789ab at 0 0 0 high height" (workshop_shapes.py). A shape is 1 high there, stands on 0 and has a colour at each point."""
from __future__ import annotations

import re
import shutil
import time
from pathlib import Path

from .solid_shapes import CantBuild

LINE = re.compile(r"\s*(?:cut )?scan scan_([0-9a-f]{12})\b")
YOUNG = 3600            # seconds one is left alone, as the design it is for may be on its way
folder: Path | None = None  # set by scan.py


def scans_in(design: dict) -> set[str]:
    """Which scans a design has in it."""
    return {m[1] for p in design["parts"] for s in p["shapes"] if (m := LINE.match(s))}


def of_scans(design: dict) -> list[bool]:
    """For each of its parts, whether that is a scan."""
    return [any(LINE.match(s) for s in p["shapes"]) for p in design["parts"]]


def keep(name: str, made: Path):
    folder.mkdir(parents=True, exist_ok=True)
    part = folder / f"{name}.part"
    shutil.copyfile(made, part)
    part.replace(folder / f"{name}.npz")


def solid(m, name: str, at, high: float):
    """It as a Manifold, with its colours in 6 to 8 of each point's numbers. (3 to 5 are left for the way it faces, see workshop_solid.drawing.)"""
    import numpy as np

    try:
        with np.load(folder / f"{name}.npz", allow_pickle=False) as kept:
            p, faces, paint = kept["points"], kept["faces"], kept["colours"]
        rows = np.zeros((len(p), 9), np.float32)
        rows[:, :3], rows[:, 6:] = p * high + np.asarray(at, np.float32), paint / 255
        made = m.Manifold(m.Mesh(vert_properties=rows, tri_verts=faces.astype(np.uint32)))
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise CantBuild("the scan in it isn't kept any more") from e
    if made.status() != m.Error.NoError or made.is_empty():
        raise CantBuild("the scan in it can't be used")
    return made


def tidy(used: set[str], gone: set[str] = frozenset()):
    """Delete those that no design has any more. gone: these at once, however new they are."""
    try:
        for f in folder.iterdir() if folder and folder.is_dir() else ():
            if f.suffix in (".npz", ".part") and f.stem not in used and (f.stem in gone or time.time() - f.stat().st_mtime > YOUNG):
                f.unlink()
    except OSError as e:
        print(f"(an old scan couldn't be deleted: {e})")
