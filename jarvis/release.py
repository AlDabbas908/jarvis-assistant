"""A copy of Jarvis put in place by the installer, rather than downloaded with git.

release.json in his folder says so. It holds the version, the repository it was released from and the hash of every file
that came with it, so an update or the uninstaller knows exactly which files are Jarvis's. Everything else in the folder
(settings.yaml, notes.md, vaults, voices, workspace...) belongs to whoever uses him, and is never touched here.

supervisor.py loads this before it changes anything, so it uses nothing but Python's standard library.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parent.parent
NAME = "release.json"
CONFIG = "config.yaml"
AS_IT_CAME = ".release/config.yaml"  # config.yaml as it was released, to see what has been edited in it since


def read(folder: Path) -> dict | None:
    """The release.json of a folder, or None if there is no sound one."""
    try:
        got = json.loads((Path(folder) / NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    ok = isinstance(got, dict) and number(got.get("version")) and re.fullmatch(r"[\w.-]+/[\w.-]+", str(got.get("repository"))) \
        and isinstance(got.get("files"), dict) and all(safe(n) for n in got["files"])
    return got if ok else None


def installed(root: Path = ROOT) -> dict | None:
    """{"version": "1.2.0", "repository": "owner/name", "files": {...}} on an installed copy, None on one from git."""
    return None if (Path(root) / ".git").exists() else read(root)


def number(version) -> tuple[int, ...]:
    """(1, 2, 0) for "1.2.0" or "v1.2.0"; () for anything else."""
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", str(version or ""))
    return tuple(map(int, m.groups())) if m else ()


def safe(name: str) -> bool:
    """A plain path inside the folder, and not one of the places that are the user's."""
    p = PurePosixPath(name)
    return bool(name) and "\\" not in name and ":" not in name and not p.is_absolute() and ".." not in p.parts and str(p) == name \
        and p.parts[0].lower() not in ("workspace", "voices", "vaults", "logs", ".venv", ".python") and name.lower() not in (
            "settings.yaml", "notes.md", "contacts.md", "pipelines.json", NAME)


def hash_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def whole(folder: Path) -> bool:
    """Every file the folder's release.json names is there, just as it was released."""
    got = read(folder)
    try:
        return bool(got) and all(hash_of(Path(folder) / n) == h for n, h in got["files"].items())
    except OSError:
        return False


def copy(root: Path, to: Path):
    """Put aside the version in `root`, to go back to. release.json goes last: without it the copy doesn't count."""
    got = read(root)
    if not got:
        raise OSError("This copy's release.json is missing")
    part = to.with_name(to.name + ".part")
    shutil.rmtree(part, ignore_errors=True)
    kept = {}
    for name in got["files"]:
        if (root / name).is_file():  # one the user deleted stays deleted
            (part / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(root / name, part / name)
            kept[name] = hash_of(part / name)  # as it is now: a file may have been edited by hand
    part.mkdir(parents=True, exist_ok=True)
    (part / NAME).write_text(json.dumps({**got, "files": kept}), encoding="utf-8")
    shutil.rmtree(to, ignore_errors=True)
    os.replace(part, to)


def put(root: Path, version: Path, others=()):
    """Make the files in `root` those of the version kept in `version`. others: folders of versions that may be in place
    in part, after a power cut halfway."""
    new = read(version)
    if not new or not whole(version):
        raise OSError(f"The copy of version {version.name} isn't complete")
    was = {n for folder in (root, *others) for n in (read(folder) or {"files": {}})["files"]}
    for name in new["files"]:
        to = root / name
        to.parent.mkdir(parents=True, exist_ok=True)
        part = to.with_name(to.name + ".new")
        shutil.copyfile(version / name, part)
        if os.name != "nt" and to.suffix in (".command", ".sh"):
            part.chmod(0o755)
        os.replace(part, to)
    clear(root, was - set(new["files"]))
    part = root / (NAME + ".new")
    shutil.copyfile(version / NAME, part)
    os.replace(part, root / NAME)


def clear(root: Path, names):
    """Delete these files of an older version, and the folders that leaves empty."""
    for name in names:
        if not safe(name):
            continue
        at = root / name
        at.unlink(missing_ok=True)
        for folder in at.parents:
            if folder == root or root not in folder.parents:
                break
            shutil.rmtree(folder / "__pycache__", ignore_errors=True)
            try:
                folder.rmdir()
            except OSError:
                break


def keep_edits(root: Path = ROOT) -> list[str]:
    """What the user changed in config.yaml by hand moves to settings.yaml, which updates leave alone, and config.yaml goes
    back to how it came. Returns the settings that moved, like ["voice.speech_speed"]."""
    root = Path(root)
    mine, came = root / CONFIG, root / AS_IT_CAME
    if not mine.is_file() or not came.is_file() or mine.read_bytes() == came.read_bytes():
        return []
    import yaml

    from .config import save_settings

    try:
        own, was = (yaml.safe_load(p.read_text(encoding="utf-8")) or {} for p in (mine, came))
        changed = _changed(own, was) if isinstance(own, dict) else {}
    except (yaml.YAMLError, UnicodeDecodeError) as e:  # nothing could be read from it, Jarvis included
        print(f"config.yaml couldn't be read ({e}), so it is kept as config.yaml.bad.")
        shutil.copyfile(mine, root / "config.yaml.bad")
        changed = {}
    if changed:
        save_settings(changed, root)
    shutil.copyfile(came, mine)
    return list(_named(changed))


def _changed(own: dict, was: dict) -> dict:
    out = {}
    for k, v in own.items():
        if isinstance(v, dict) and isinstance(was.get(k), dict) and was[k]:
            if inner := _changed(v, was[k]):
                out[k] = inner
        elif k not in was or was[k] != v:
            out[k] = v
    return out


def _named(d: dict, at: str = ""):
    for k, v in d.items():
        if isinstance(v, dict) and v:
            yield from _named(v, f"{at}{k}.")
        else:
            yield f"{at}{k}"


# ---------- running ----------
def get_ready(root: Path = ROOT):
    """Before anything else is loaded. An installed copy keeps all he downloads in his own folder, so that removing it
    removes that too."""
    if installed(root):
        os.environ.setdefault("HF_HOME", str(Path(root) / "voices" / "hf"))


def finish(root: Path = ROOT):
    """The installer's last step."""
    if sys.platform == "win32":
        # The Microsoft C++ files that speech needs, where every program run by this Python looks first. Many PCs
        # don't have them, and they can't be installed for everyone without an administrator.
        base = Path(sys.base_prefix)
        for dll in (Path(sys.prefix) / "Scripts").glob("*140*.dll"):
            if not (base / dll.name).exists():
                shutil.copyfile(dll, base / dll.name)
    from . import supervisor

    updates = supervisor.folder(root)
    state = supervisor.read(updates / "state.json")
    if state.get("step"):  # an update was cut off. Going on with it, or undoing it, would take the place of what was just installed
        supervisor.write(updates / "state.json", {**state, "step": None, "job": None})
        (updates / "news.json").unlink(missing_ok=True)
    before = root / ".release" / "before.json"  # what an older version had, if this was put over one
    try:
        was = json.loads(before.read_text(encoding="utf-8")).get("files") or {}
        clear(root, set(was) - set((read(root) or {"files": was})["files"]))
        before.unlink()
    except (OSError, ValueError, AttributeError):
        pass


def main(argv=None) -> int:
    what = (argv or sys.argv[1:] or [""])[0]
    if what == "keep-edits":  # the installer is about to put a newer version over this one
        keep_edits()
        before = ROOT / ".release" / "before.json"
        try:  # one that is there is from an install that was cut off, over a version whose files are still to be cleared away
            was = json.loads(before.read_text(encoding="utf-8")).get("files") or {}
        except (OSError, ValueError, AttributeError):
            was = {}
        if got := read(ROOT):
            before.write_text(json.dumps({"files": {**was, **got["files"]}}), encoding="utf-8")
    elif what == "finish":
        finish()
    else:
        got = installed()
        print(f"Jarvis {got['version']}, released from {got['repository']}." if got else "This copy of Jarvis came from git.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
