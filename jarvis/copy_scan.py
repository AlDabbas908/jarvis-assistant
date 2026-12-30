"""Find exact copies across local folders. Only sizes and file identities are needed for the first pass."""
from __future__ import annotations

from collections import defaultdict
from contextlib import contextmanager
from dataclasses import dataclass, replace
import hashlib
import os
from pathlib import Path
import re
import stat
import sys

from . import backup_places, config, downloads_fs as fs, downloads_plan, file_moves, files, storage, vault_index, version_fs

# Refuse an explicitly named child of one of these just as we would refuse to descend into it.
SYSTEM = files._JUNK | storage.STORES | {
    "windows", "windows.old", "winnt", "system", "system32", "program files", "program files (x86)", "programdata",
    "applications", "library", "program files (arm)", "programs", "program files (x64)", "steamapps", "windowsapps", "recovery", "lost+found", files.BACKUP_FOLDER.casefold(),
}
SYSTEM_PATHS = {Path(p) for p in ("/bin", "/boot", "/dev", "/etc", "/proc", "/sbin", "/sys", "/usr", "/opt", "/var")}
PACKAGES = (".app", ".bundle", ".framework", ".plugin", ".kext", ".photoslibrary", ".photolibrary", ".musiclibrary",
            ".tvlibrary", ".git", ".xcodeproj", ".vmwarevm", ".pvm")
SYNC = re.compile(r"(?:one ?drive|drop ?box|i ?cloud(?: ?drive)?|google ?(?:drive|photos)|my drive|cloudstorage|mobile documents|"
                  r"nextcloud|owncloud|box(?: sync| drive)?|syncthing|megasync|resilio sync|proton drive|pcloud drive|seafile|synology ?drive)(?:$|[ _-])", re.I)
MARKERS = (".git", ".obsidian", ".stfolder", ".stignore", ".sync", ".dropbox", ".dropbox.cache", ".owncloudsync.log",
           ".sync_journal.db", ".csync_journal.db", ".resilio", ".syncignore", ".gitmodules", "pyvenv.cfg", "package.json", "pyproject.toml", "Cargo.toml")
PROGRAMS = files.PROGRAMS | downloads_plan.KINDS["Installers"] | set(
    "com scr dll sys drv ocx cpl msp appinstaller appxbundle ps1xml psm1 vbs vbe wsf wsh js jse mjs hta reg py pyw pyc "
    "sh bash zsh command tool run appimage deb rpm pl rb dylib so class applescript scpt workflow action app".split())
ERRORS = (OSError, version_fs.Unsafe)


def _managed(st):
    return getattr(st, "st_reparse_tag", 0) or getattr(st, "st_file_attributes", 0) & (0x400 | 0x80000 | 0x100000)  # reparse point, pinned, unpinned


def _exists(path):
    try:
        path.lstat()  # even a dangling marker disqualifies the folder
        return True
    except FileNotFoundError:
        return False


def _key(path):
    return tuple(downloads_plan._key(p) for p in path.parts)


class Scope:
    def __init__(self, cfg):
        extra = (cfg.raw.get("double_files") or {}).get("exclude", [])
        roots = [config.ROOT, cfg.folder, version_fs.workspace(cfg), vault_index.own_folder(cfg), *vault_index.note_folders(cfg),
                 *file_moves._guarded()[0], *(cfg.path(p) for p in extra),
                 *(p.root for p in backup_places.all_places() if p.kind == "cloud")]
        roots.extend(Path(os.environ[k]) for k in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial") if os.environ.get(k))
        self.excluded = {_key(p) for p in roots if p}

    def folder(self, path):
        version_fs.local(path)
        if path == path.parent or Path.home().is_relative_to(path):
            raise OSError("not a personal folder")
        for parent in (*reversed(path.parents), path):
            if parent == parent.parent:
                continue
            name = parent.name.casefold()
            if os.name == "nt":
                fs.child(parent.parent, parent.name)  # no reserved names, trailing dots or alternate streams
                if re.search(r"~[0-9]+(?:\.|$)", name):
                    raise OSError("short name")
            if (name in SYSTEM or name.endswith(PACKAGES) or SYNC.match(name) or _key(parent) in self.excluded
                    or parent in SYSTEM_PATHS):
                raise OSError("protected folder")
            st = parent.lstat()
            if not stat.S_ISDIR(st.st_mode) or not st.st_ino or fs.protected(name, st) or _managed(st):
                raise OSError("not an ordinary folder")
            if sys.platform == "darwin" and not os.statvfs(parent).f_flag & getattr(os, "ST_LOCAL", 0x1000):
                raise OSError("network folder")
            if sys.platform in ("darwin", "win32") and backup_places.uploaded(parent) is not None:
                raise OSError("not local")
            if any(_exists(parent / n) for n in MARKERS) or (_exists(parent / "HEAD") and _exists(parent / "objects")):
                raise OSError("managed folder")
        return st.st_dev, st.st_ino


@dataclass(frozen=True, slots=True)
class File:
    path: Path
    parent: tuple[int, int]
    mark: fs.Stamp
    downloaded: bool
    digest: str = ""

    def rank(self):
        stem = self.path.stem
        copied = bool(downloads_plan._COPY.search(stem) or re.search(r"نسخة|(?:^|\s)copy$", stem, re.I))
        generic = bool(re.fullmatch(r"(?:untitled|document|download|file|img|dsc)?[\d _-]*", stem, re.I))
        return self.downloaded, self.mark.modified, (copied, generic), str(self.path)

    def check(self, scope):
        if scope.folder(self.path.parent) != self.parent or _stamp(self.path, self.path.lstat()) != self.mark:
            raise OSError("file or folder changed")


def reason(group):
    first, second = (p.rank() for p in group[:2])
    for a, b, why in zip(first, second, ("outside Downloads", "older modification date", "clearer name")):
        if a != b:
            return why
    return "same priority, first by path"


def _stamp(path, st):
    if (_managed(st) or path.name.casefold() in storage.MEMORY_FILES
            or path.suffix[1:].casefold() in PROGRAMS or os.name != "nt" and st.st_mode & 0o111
            or downloads_plan._reason(path, st, float("inf"))):
        raise OSError("protected file")
    if sys.platform == "darwin":
        fs.available(path)  # includes Finder aliases without an extension
    return fs.stamp(path, st)


@dataclass
class Scan:
    groups: tuple = ()
    cloud: int = 0
    folders: int = 0
    skipped: int = 0


def walk(roots, scope, result, check, *, named=""):
    """Look for a named folder without triggering the wider, ordinary file index."""
    seen, visited = set(), set()
    todo = [(p, None) for p in roots]
    while todo:
        check()
        parent, device = todo.pop()
        try:
            key = scope.folder(parent)
            if key in visited or device is not None and device != key[0]:
                continue
            visited.add(key)
            with fs.guard(parent, key) as fd, os.scandir(parent if fd is None else fd) as entries:
                result.folders += 1
                if named and downloads_plan._key(parent.name) == named:
                    yield parent
                for item in entries:
                    check()
                    path = parent / item.name
                    try:
                        if named and not item.is_dir(follow_symlinks=False):
                            continue
                        st = path.lstat() if fd is None else item.stat(follow_symlinks=False)
                        if fs.protected(item.name, st) == "Only in the cloud":
                            result.cloud += int(not stat.S_ISDIR(st.st_mode))
                        elif stat.S_ISDIR(st.st_mode):
                            if not fs.protected(item.name, st) and not _managed(st):
                                todo.append((path, key[0]))
                        elif stat.S_ISREG(st.st_mode) and st.st_dev == key[0]:
                            mark = _stamp(path, st)
                            if mark[:2] not in seen:
                                seen.add(mark[:2])
                                yield path, key, mark
                    except OSError:
                        continue
        except ERRORS:
            result.skipped += 1


@contextmanager
def reading(file, scope):
    file.check(scope)
    with fs.guard(file.path.parent, file.parent) as fd:
        if fd is None:
            with version_fs.reading(file.path, file.mark) as stream:
                yield stream
        else:
            # Read relative to the guarded directory, even if an ancestor is renamed during the comparison.
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
            with os.fdopen(os.open(file.path.name, flags, dir_fd=fd), "rb") as stream:
                if fs.stamp(file.path, os.fstat(stream.fileno())) != file.mark:
                    raise OSError("file replaced")
                yield stream
        file.check(scope)


def equal(a, b, scope, check=lambda: None, *, fingerprint=None):
    if a.mark.size != b.mark.size or a.mark[:2] == b.mark[:2]:
        return False
    with reading(a, scope) as left, reading(b, scope) as right:
        remaining = a.mark.size
        while remaining:
            check()
            n = min(remaining, version_fs.CHUNK)
            block = left.read(n)
            if len(block) != n or block != right.read(n):
                return False
            if fingerprint is not None:
                fingerprint.update(block)
            remaining -= n
        return not (left.read(1) or right.read(1))


def scan(roots, downloads, scope, check=lambda: None):
    result = Scan()
    sizes = defaultdict(list)
    for path, key, mark in walk(roots, scope, result, check):
        sizes[mark.size].append(File(path, key, mark, path.is_relative_to(downloads)))
    groups = []
    for size, items in sizes.items():
        if len(items) < 2 or not size:  # empty files are alike in nothing but that
            continue
        # Narrow large same-size buckets in linear time. A digest alone never proves a match.
        buckets = defaultdict(list)
        for file in items:
            check()
            try:
                if len(items) == 2:
                    digest = None
                else:
                    with reading(file, scope) as stream:
                        digest = version_fs.fingerprint(stream, size, check=check)
                for group in buckets[digest]:
                    # For pairs, collect recovery evidence during the byte comparison.
                    # Larger buckets already have a digest. Neither replaces comparing.
                    fingerprint = hashlib.sha256() if digest is None else None
                    if equal(file, group[0], scope, check, fingerprint=fingerprint):
                        proof = fingerprint.hexdigest() if fingerprint else digest
                        if len(group) == 1:
                            group[0] = replace(group[0], digest=proof)
                        group.append(replace(file, digest=proof))
                        break
                else:
                    buckets[digest].append([file])
            except ERRORS:
                result.skipped += 1
        for sets in buckets.values():
            groups.extend(tuple(sorted(g, key=File.rank)) for g in sets if len(g) > 1)
    result.groups = tuple(sorted(groups, key=lambda g: (-(len(g) - 1) * g[0].mark.size, g[0].rank())))
    return result
