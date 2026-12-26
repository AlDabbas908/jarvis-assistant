"""The files of a mod (mods.py): looking them over, putting them into a game, taking them out so that it is as it was, and copies of what the game saved.

- A mod is unpacked beside everything else first. If anything in it isn't what a mod for that game is made of, such as a program to start, all of it is refused.
- What he puts in is written down with its sum, and what lay there before is kept. Taking out deletes only what is still as he put it, and a file that has changed
  since goes to `out` in his own folder instead.
- Nothing is ever written outside the game's own folder, whatever a pack calls its files, and not through a link that leads out of it.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import uuid
import zipfile
from datetime import datetime
from pathlib import Path, PurePosixPath

from .actions.pc import NO_WINDOW, ActionError
from .mod_games import Game

MANY = 20_000              # files in one mod
LARGEST = 6 << 30          # bytes of one, unpacked
SPARE = 2 << 30            # bytes that stay free on the disk
SAVES_MOST = 20 << 30      # bytes of saves he copies
COPIES = 5                 # copies of one game's saves: the first ever and the newest
MARK = "%Y-%m-%d %H-%M-%S"
# Nothing a mod has any need of, whatever game it is for.
_PROGRAM = re.compile(r"\.(?:exe|msi|msix|appx|bat|cmd|com|scr|pif|ps1|psm1|vbs|vbe|js|jse|wsf|wsh|hta|cpl|lnk|url|reg|scf|inf|application|gadget|msc|jnlp|iso|img|vhdx?|command|pkg|dmg|app)$", re.I)
_IGNORED = re.compile(r"(?:^|/)(?:__MACOSX/|\.DS_Store$|Thumbs\.db$|desktop\.ini$)|\.(?:sh|so|dylib)$", re.I)   # for other computers. What a mod says about itself is harmless
_ABOUT = re.compile(r"\.(?:txt|md|png|jpe?g|webp|gif|pdf|html?|rtf|docx?)$|(?:^|/)(?:licen[cs]e|readme|changelog)[^/]*$", re.I)
_RESERVED = re.compile(r"(?:con|prn|aux|nul|com\d|lpt\d)(?:\..*)?", re.I)
_JAR = {"fabric.mod.json": "fabric", "quilt.mod.json": "quilt", "META-INF/neoforge.mods.toml": "neoforge", "META-INF/mods.toml": "forge", "mcmod.info": "forge"}
_PAKS = (".pak", ".ucas", ".utoc", ".sig")
_NOT_SAVES = re.compile(r"^(?:Player(?:-prev)?\.log|output_log\.txt|Crashes|Unity|Temp|.*\.log|session\.lock)$", re.I)


def sum_of(file: Path) -> str:
    with file.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def safe(name: str) -> str:
    """The name of a file in a pack as a plain way down from the top, or raises."""
    way = name.replace("\\", "/")
    parts = [p for p in PurePosixPath(way).parts if p != "."]
    if way.startswith("/") or not parts or len(way) > 240 or any(p == ".." or re.search(r"[:*?\"<>|\x00-\x1f]", p) or p != p.rstrip(". ") or _RESERVED.fullmatch(p) for p in parts):
        raise ActionError("It has files that want to go outside the game's folder, so I've left it.")
    return "/".join(parts)


def _refuse(why: str):
    raise ActionError(f"{why} A mod has no need of that, so I've left it.")


def _look(name: str, head: bytes):
    """Refuse a program, also one under another name."""
    if _PROGRAM.search(name):
        _refuse(f"There's a program in it, {PurePosixPath(name).name[:40]}.")
    if head[:2] == b"MZ" and not name.lower().endswith(".dll"):
        _refuse(f"{PurePosixPath(name).name[:40]} in it is really a program.")


# ---------- unpacking ----------
def unpack(file: Path, into: Path, tar=None) -> Path:
    """Everything in the pack, in a new folder. Raises where anything about it is wrong."""
    with file.open("rb") as f:
        head = f.read(8)
    into.mkdir(parents=True)
    try:
        if head[:4] == b"PK\x03\x04":
            _unzip(file, into)
        elif head[:6] == b"7z\xbc\xaf\x27\x1c" or head[:4] == b"Rar!":
            _untar(file, into, tar or _tar())
        else:
            raise ActionError("That file isn't a mod I can open. I take zip, 7z, rar and jar files.")
    except zipfile.BadZipFile as e:
        raise ActionError("That file is damaged, so I've left it. Download it again.") from e
    return into


def _unzip(file: Path, into: Path):
    with zipfile.ZipFile(file) as z:
        found = [i for i in z.infolist() if not i.is_dir() and not _IGNORED.search(i.filename)]
        if len(found) > MANY or sum(i.file_size for i in found) > LARGEST:
            raise ActionError("There's far more in that file than a mod should have, so I've left it.")
        _room(into, sum(i.file_size for i in found))
        seen = set()
        for i in found:
            name = safe(i.filename)
            if i.flag_bits & 1:
                raise ActionError("That file is locked with a password, so I can't look inside. I've left it.")
            if stat.S_ISLNK(i.external_attr >> 16) or name.lower() in seen:
                raise ActionError("It has files that aren't what they seem, so I've left it.")
            seen.add(name.lower())
            to = into / name
            to.parent.mkdir(parents=True, exist_ok=True)
            left = i.file_size
            with z.open(i) as src, to.open("wb") as out:
                first = True
                while part := src.read(1 << 18):
                    if first:
                        _look(name, part)
                        first = False
                    left -= len(part)
                    if left < 0:
                        raise ActionError("That file isn't what it says it is, so I've left it.")
                    out.write(part)
                if first:
                    _look(name, b"")


def _tar() -> str:
    """The unpacker that comes with Windows and macOS, which also reads 7z and rar."""
    found = os.path.join(os.environ.get("SystemRoot") or r"C:\Windows", r"System32\tar.exe") if sys.platform == "win32" else "/usr/bin/bsdtar" if os.path.exists("/usr/bin/bsdtar") else "/usr/bin/tar"
    return found


def _untar(file: Path, into: Path, tar: str):
    def run(*args) -> str:
        try:
            got = subprocess.run([tar, *args], capture_output=True, text=True, errors="replace", timeout=300, creationflags=NO_WINDOW, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError) as e:
            raise ActionError("I couldn't open that file. If the site has it as a zip, take that one.") from e
        if got.returncode:
            raise ActionError("I couldn't open that file. If the site has it as a zip, take that one.")
        return got.stdout
    listed = run("-tvf", str(file)).splitlines()
    sizes = [int(m[1]) for x in listed if (m := re.match(r"-\S*\s+\d+\s+\S+\s+\S+\s+(\d+)\s", x))]
    if any(not re.match(r"[-d]", x) for x in listed):
        raise ActionError("It has files that aren't what they seem, so I've left it.")
    if len(sizes) != sum(x.startswith("-") for x in listed) or len(listed) > MANY or sum(sizes) > LARGEST:
        raise ActionError("There's far more in that file than a mod should have, or I can't tell, so I've left it.")
    names = [n.rstrip("/") for n in run("-tf", str(file)).splitlines()]
    for n in names:
        safe(n)
    _room(into, sum(sizes))
    run("-xf", str(file), "-C", str(into), "--no-same-permissions")
    for at, folders, files in os.walk(into):
        for f in [*folders, *files]:
            path = Path(at) / f
            if path.is_symlink() or getattr(path, "is_junction", lambda: False)() or not (path.is_dir() or path.is_file()):
                raise ActionError("It has files that aren't what they seem, so I've left it.")
        for f in files:
            path = Path(at) / f
            name = safe(path.relative_to(into).as_posix())
            if _IGNORED.search(name):
                path.unlink()
                continue
            with path.open("rb") as h:
                _look(name, h.read(2))


def _room(at: Path, size: int):
    if shutil.disk_usage(at if at.exists() else at.parent).free < size + SPARE:
        raise ActionError("There isn't enough room left on the disk, so I've changed nothing.")


def _files(top: Path) -> list[str]:
    return sorted(p.relative_to(top).as_posix() for p in top.rglob("*") if p.is_file())


# ---------- what goes where ----------
def jar_of(file: Path) -> tuple[set[str], str]:
    """(what loads this Minecraft mod, what it calls itself). Raises if it isn't one."""
    try:
        with zipfile.ZipFile(file) as z:
            names = z.namelist()
            for n in names:
                if _PROGRAM.search(n) and not n.lower().endswith(".js"):  # some have scripts for Minecraft itself
                    _refuse(f"There's a program in it, {PurePosixPath(n).name[:40]}.")
            loaders = {v for k, v in _JAR.items() if k in names}
            id = ""
            for n in ("fabric.mod.json", "quilt.mod.json"):
                if n in names and z.getinfo(n).file_size < 1 << 20:
                    d = json.loads(z.read(n).decode("utf-8", "replace"), strict=False)
                    id = id or str((d.get("quilt_loader") or d).get("id") or "")
            for n in ("META-INF/neoforge.mods.toml", "META-INF/mods.toml"):
                if not id and n in names and z.getinfo(n).file_size < 1 << 20 and (m := re.search(r"^\s*modId\s*=\s*[\"']([\w.-]+)[\"']", z.read(n).decode("utf-8", "replace"), re.M)):
                    id = m[1]
    except (zipfile.BadZipFile, OSError, ValueError, AttributeError, KeyError, RuntimeError) as e:
        raise ActionError("That file isn't a Minecraft mod I can read, so I've left it.") from e
    if not loaders:
        raise ActionError("That file isn't a mod for Minecraft: Java Edition, so I've left it.")
    if "fabric" in loaders:
        loaders.add("quilt")  # which loads those too
    return loaders, id


def for_minecraft(file: Path, name: str, kind: str = "mod") -> list[tuple[Path, str]]:
    """Where the one file goes. A mod must have been read by jar_of() before."""
    name = safe(PurePosixPath(name.replace("\\", "/")).name)
    if kind == "mod":
        return [(file, f"mods/{name if name.lower().endswith('.jar') else name + '.jar'}")]
    with zipfile.ZipFile(file) as z:
        names = z.namelist()
        if any(_PROGRAM.search(n) or n.lower().endswith((".dll", ".jar", ".class")) for n in names):
            _refuse("There's a program in it.")
        if not any(re.match(r"(?:[^/]+/)?(?:pack\.mcmeta$|shaders/)", n) for n in names):
            raise ActionError("That file isn't a resource pack or a shader pack, so I've left it.")
    return [(file, f"{'resourcepacks' if kind == 'resourcepack' else 'shaderpacks'}/{name if name.lower().endswith('.zip') else name + '.zip'}")]


def for_bepinex(top: Path, id: str, game: Game, root: str = "") -> list[tuple[Path, str]]:
    """Where each file goes, the way Thunderstore's own app does it. root: for what loads the mods, the folder in the pack that goes into the game as it is."""
    if root:
        base = top / root
        found = [(base / f, f) for f in _files(base)] if base.is_dir() else []
        if not any(d.lower().startswith("bepinex/core/") for _, d in found):
            raise ActionError("What loads the mods isn't in the pack it should be in, so I've put nothing in.")
        return found
    usual = next((r for r in game.rules if r.get("isDefaultLocation")), game.rules[0])
    out: dict[str, Path] = {}

    def to(rule: dict, file: Path, rest: str):
        way = rule["route"] if rule["trackingMethod"] in ("none", "state") else f"{rule['route']}/{id}"
        out.setdefault(f"{way}/{rest}", file)

    def walk(at: Path, rule: dict):
        for f in sorted(at.iterdir()):
            if f.is_file():
                if f.name.lower() in game.skip:
                    continue
                by_end = [r for r in game.rules for e in r.get("defaultFileExtensions") or [] if f.name.lower().endswith(str(e).lower())]
                to(max(by_end, key=lambda r: max(len(e) for e in r["defaultFileExtensions"])) if by_end else rule, f, f.name)
                continue
            own = next((r for r in game.rules if r["route"].rsplit("/", 1)[-1].lower() == f.name.lower()), None)
            if own:
                for x in _files(f):
                    to(own, f / x, x)
            else:
                walk(f, rule)
    walk(top, usual)
    found = [(src, dest) for dest, src in out.items()]
    if not any(not _ABOUT.search(d) and not d.endswith("/manifest.json") for _, d in found):
        raise ActionError("There's nothing in that file for the game, so I've left it.")
    return found


def for_stardew(top: Path) -> tuple[list[tuple[Path, str]], list[str]]:
    """(where each file goes, what the mods in it are called). Every folder with a manifest is a mod for SMAPI."""
    tops, names = [], []
    for m in sorted(top.rglob("manifest.json"), key=lambda p: len(p.parts)):
        if any(t in m.parents for t in tops) or m.parent == top and any(p.is_dir() and (p / "manifest.json").exists() for p in top.iterdir()):
            continue
        try:
            d = json.loads(re.sub(r"(?m)^\s*//.*$", "", m.read_text(encoding="utf-8-sig", errors="replace")))
        except ValueError:
            continue
        if isinstance(d, dict) and any(k.lower() == "uniqueid" for k in d):
            tops.append(m.parent)
            names.append(str(next((v for k, v in d.items() if k.lower() == "name"), "")) or m.parent.name)
    if not tops:
        raise ActionError("That file isn't a mod for SMAPI, which loads mods into Stardew Valley, so I've left it.")
    found = []
    for t, name in zip(tops, names):
        folder = safe(re.sub(r"[^\w .()\[\]-]", "", name).strip(" .") or "Mod") if t == top else t.name
        found += [(t / f, f"Mods/{folder}/{f}") for f in _files(t)]
    return found, names


def for_unreal(top: Path) -> list[tuple[Path, str]]:
    found = []
    for f in _files(top):
        if f.lower().endswith(_PAKS):
            found.append((top / f, f"Content/Paks/~mods/{PurePosixPath(f).name}"))
        elif not _ABOUT.search(f):
            raise ActionError("There's more in that mod than a .pak file, and I don't know where the rest goes, so I've left it.")
    if not any(d.lower().endswith(".pak") for _, d in found):
        raise ActionError("There's no .pak file in it, so I don't know how it goes into the game. I've left it.")
    if len({d.lower() for _, d in found}) != len(found):
        raise ActionError("That file has several versions of the mod in it, and I can't tell which one you want, so I've left it.")
    return found


# ---------- in and out ----------
def _inside(root: Path, name: str) -> Path:
    """The place itself, once it is certain that it lies in the game's folder."""
    to = root / safe(name)
    if to.is_symlink() or not to.parent.resolve().is_relative_to(root.resolve()):
        raise ActionError("Part of the game's folder leads somewhere else, so I've put nothing in.")
    return to


def put_in(root: Path, pairs: list[tuple[Path, str]], old: Path, theirs: dict[str, str], note=lambda what: None) -> dict:
    """Copy the files in, all or none. old: where what lay there before is kept. theirs: files of his other mods there, with their names.
    note(what) comes before the first of them is written, so that it can be taken out even if the computer goes off halfway.
    What to write down: {"files": [{"path", "sha", "was"}], "dirs": [...]}."""
    files, dirs, todo = [], {}, []
    what = {"files": files, "dirs": []}
    _room(root, sum(s.stat().st_size for s, _ in pairs))
    try:
        for src, name in pairs:
            to, sha, was = _inside(root, name), sum_of(src), ""
            if to.is_dir():
                raise ActionError("There's a folder where one of its files should go, so I've put nothing in.")
            if to.exists():
                if sum_of(to) == sha:
                    if name.lower() in theirs:  # both have it, so it stays until neither is there
                        files.append({"path": name, "sha": sha, "was": ""})
                    continue  # there already, and not his to take out
                if name.lower() in theirs:
                    raise ActionError(f"It brings its own version of a file from {theirs[name.lower()]}, so the two don't go together. I've put nothing in.")
                old.mkdir(parents=True, exist_ok=True)
                was = uuid.uuid4().hex
                shutil.copy2(to, old / was)
            for p in to.parents:
                if p == root or p.exists():
                    break
                dirs[p.relative_to(root).as_posix()] = True
            files.append({"path": name, "sha": sha, "was": was})
            todo.append((src, to))
        what["dirs"] = sorted(dirs, key=len)
        note(what)
        for src, to in todo:
            to.parent.mkdir(parents=True, exist_ok=True)
            part = to.with_name(to.name + ".jarvis")
            try:
                shutil.copyfile(src, part)
                part.replace(to)
            finally:
                part.unlink(missing_ok=True)
    except BaseException as e:
        if not take_out(root, what, old, old / "changed", set(theirs))[1] and not (old / "changed").exists():
            shutil.rmtree(old, ignore_errors=True)
        if isinstance(e, PermissionError):
            raise ActionError("Windows doesn't let me write in the game's folder, so I've put nothing in.") from e
        if isinstance(e, OSError):
            raise ActionError("I couldn't copy it into the game, so I've put nothing in.") from e
        raise
    return what


def take_out(root: Path, what: dict, old: Path, out: Path, others=frozenset()) -> tuple[int, int]:
    """Take those files out and put back what lay there before. others: files another of his mods needs as well.
    What is dealt with goes from what["files"], so that doing it again only does the rest. (how many had changed since and went to `out`, how many couldn't be taken out)."""
    changed, left = 0, []
    for f in reversed(what["files"]):
        if f["path"].lower() in others:
            continue
        try:
            to, kept = _inside(root, f["path"]), old / f["was"] if f.get("was") else None
            if kept and not kept.is_file():
                kept = None
            if to.is_file():
                now = sum_of(to)
                if now == f["sha"]:
                    to.unlink()
                elif kept and sum_of(kept) == now:  # what lay there before is there: it never went in, or is out again
                    kept.unlink()
                    continue
                else:
                    keep = out / safe(f["path"])
                    keep.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(to, _free(keep))
                    changed += 1
            if kept:
                to.parent.mkdir(parents=True, exist_ok=True)
                part = to.with_name(to.name + ".jarvis")
                shutil.copy2(kept, part)
                part.replace(to)
                kept.unlink()
        except (OSError, ActionError):
            left.insert(0, f)
    what["files"][:] = left
    for d in sorted(what.get("dirs") or (), key=len, reverse=True):
        try:
            _inside(root, d).rmdir()  # only an empty one goes
        except (OSError, ActionError):
            pass
    return changed, len(left)


def _free(path: Path) -> Path:
    n, to = 1, path
    while to.exists():
        n += 1
        to = path.with_name(f"{path.stem} ({n}){path.suffix}")
    return to


# ---------- what the game saved ----------
def _skipped(place: Path, name: str) -> bool:
    """What isn't worth copying. Only at the top of the folder a game made with Unity has: anywhere else it may be what somebody called their world."""
    return "LocalLow" in place.parts and bool(_NOT_SAVES.match(name))


def _size(place: Path) -> int:
    total = 0
    for at, folders, files in os.walk(place):
        if Path(at) == place:
            folders[:], files = [f for f in folders if not _skipped(place, f)], [f for f in files if not _skipped(place, f)]
        total += sum(os.lstat(os.path.join(at, f)).st_size for f in files)
        if total > SAVES_MOST:
            break
    return total


def has_saves(game: Game) -> bool:
    for s in game.saves:
        try:
            if any(not _skipped(s, f.name) for f in s.iterdir()):
                return True
        except OSError:
            continue
    return False


def _leave(place: Path):
    return lambda at, names: [n for n in names if Path(at) == place and _skipped(place, n) or os.path.islink(os.path.join(at, n))]


def copy_saves(game: Game, into: Path, now: datetime) -> dict | None:
    """A copy of everything the game saved, or None if there is nothing. {"at", "folder", "places": [[place, name in the copy]]}."""
    there = [s for s in dict.fromkeys(game.saves) if s.is_dir() and not s.is_symlink()]
    if not there or not has_saves(game):
        return None
    try:
        size = sum(_size(s) for s in there)
        if size > SAVES_MOST:
            raise ActionError(f"What {game.name} saved is more than {SAVES_MOST >> 30} gigabytes, too much for me to copy, so I've changed nothing.")
        into.mkdir(parents=True, exist_ok=True)
        _room(into, size)
        to = _free(into / now.strftime(MARK))
        part, places = to.with_name("." + to.name), []
        shutil.rmtree(part, ignore_errors=True)
        try:
            for n, s in enumerate(there):
                shutil.copytree(s, part / str(n), ignore=_leave(s))
                places.append([str(s), str(n)])
            part.replace(to)
        finally:
            shutil.rmtree(part, ignore_errors=True)
    except (OSError, shutil.Error) as e:
        raise ActionError(f"I couldn't copy what {game.name} saved, so I've changed nothing.") from e
    return {"at": now.isoformat(), "folder": to.name, "places": places}


def put_saves_back(copy: dict, kept: Path, places: tuple, out: Path):
    """Put that copy where the saves are. What is there now goes to `out`, and nothing changes unless all of it can."""
    allowed, moved = {str(p) for p in places}, []
    todo = [(Path(p), kept / copy["folder"] / n) for p, n in copy["places"]]
    if not todo or any(str(p) not in allowed or not n.is_dir() for p, n in todo):
        raise ActionError("That copy isn't there any more, or the game keeps its saves somewhere else now, so I've changed nothing.")
    new = [(p, p.with_name(p.name + ".jarvis-new"), n) for p, n in todo]
    try:
        for p, part, n in new:
            shutil.rmtree(part, ignore_errors=True)
            p.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(n, part)
        for i, (p, part, _) in enumerate(new):
            before = p.with_name(p.name + ".jarvis-old")
            if before.exists():  # from the last time, when it couldn't be moved away: that is somebody's saves too
                out.mkdir(parents=True, exist_ok=True)
                shutil.move(before, _free(out / f"{i} from the time before"))
            if p.exists():
                p.rename(before)
            moved.append((p, before))
            part.rename(p)
    except (OSError, shutil.Error) as e:
        for p, before in reversed(moved):
            if before.exists():
                shutil.rmtree(p, ignore_errors=True)
                before.rename(p)
        raise ActionError("I couldn't put them back, perhaps as something still has them open. They're as they were.") from e
    finally:
        for _, part, _ in new:
            shutil.rmtree(part, ignore_errors=True)
    for n, (_, before) in enumerate(moved):
        if before.exists():
            out.mkdir(parents=True, exist_ok=True)
            try:
                shutil.move(before, _free(out / str(n)))
            except (OSError, shutil.Error):
                pass  # it stays beside the saves, which is better than gone
