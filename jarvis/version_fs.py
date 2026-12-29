"""The only way in or out of the local version store. Never write through a user's file handle."""
from __future__ import annotations

import ctypes
import hashlib
import os
import re
import stat
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from . import downloads_fs as fs

TYPES = {"doc", "docx", "docm", "rtf", "ppt", "pptx", "pptm", "ppsx", "xls", "xlsx", "xlsm", "xlsb", "csv", "pdf", "txt", "md", "markdown"}
_TEMP = re.compile(r"^[.~]|^#|(?:^|[._ -])(?:tmp|temp|partial|part|crdownload|download)\.", re.I)
_BACKUP = re.compile(r"^backup of |[._ -](?:bak|backup|wbk|\(backup\))\.", re.I)
CHUNK = 1024 * 1024


class Unsafe(Exception):
    """Only plain replies, never an OS error with a private path."""


class Damaged(Unsafe):
    def __init__(self):
        super().__init__("A saved version is damaged. I've left your file alone.")


class Paused(Exception):
    pass


def local(path: Path):
    """No network shares, relative paths from a damaged index, or traversal."""
    if not path.is_absolute() or ".." in path.parts or path.drive.startswith("\\\\"):
        raise Unsafe("I can only keep versions on this computer.")
    if sys.platform == "win32" and (":" in str(path)[len(path.drive):] or ctypes.windll.kernel32.GetDriveTypeW(path.anchor) == 4):
        raise Unsafe("I can only keep versions on this computer.")


def workspace(cfg):
    return cfg.path(cfg.codex.get("workspace", "./workspace"))


def saving_power():
    if sys.platform == "win32":
        status = (ctypes.c_ubyte * 12)()
        return not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)) or bool(status[3] & 1)
    if sys.platform == "darwin":
        try:
            from Foundation import NSProcessInfo
            return getattr(NSProcessInfo.processInfo(), "isLowPowerModeEnabled", lambda: False)()
        except ImportError:
            raise Unsafe("I need the Mac system tools to check Low Power Mode before saving versions.") from None
    return False


def supported(path, *, existing=False):
    return not _TEMP.search(path.name) and (existing or not _BACKUP.search(path.name)) and path.suffix.lower()[1:] in TYPES


def parents(path):
    local(path)
    for folder in reversed(path.parents):
        if folder == folder.parent:
            continue
        st = folder.lstat()
        if not stat.S_ISDIR(st.st_mode) or fs.protected(folder.name, st) in ("Links or junctions", "Only in the cloud"):
            raise Unsafe("I can't follow a link or fetch a cloud file for that.")
        if sys.platform == "darwin" and hasattr(os, "ST_LOCAL") and not os.statvfs(folder).f_flag & os.ST_LOCAL:
            raise Unsafe("I can only keep versions on this computer.")


def folder_key(path):
    parents(path)
    return fs.directory(path)


def mark(path, *, inside=False):
    """Check for a placeholder *before* even opening the file for metadata."""
    parents(path)
    if not inside and not supported(path, existing=True):
        raise Unsafe("I keep Word, PowerPoint, Excel, PDF, text and Markdown files.")
    st = path.lstat()
    if fs.protected(path.name, st) == "Only in the cloud":
        raise Unsafe("That file is only in the cloud. I won't download it.")
    return fs.stamp(path, st)


def identity(stamp):
    return f"{stamp.device}:{stamp.inode}:{stamp.born}"


def present(path, *, retry=False):
    """An editor may briefly leave the name empty. Only an explicit request needs to wait for it."""
    for delay in ((0, .04, .1) if retry else (0,)):
        if delay:
            time.sleep(delay)
        try:
            return mark(path)
        except FileNotFoundError:
            pass
    return None


def closed(path, *, absent=False):
    """Office can have a document open without holding a handle to it."""
    locks = {"~$" + path.name, ".~lock." + path.name + "#"}
    if path.suffix.lower() in {".doc", ".docx", ".docm", ".rtf"}:
        locks.update("~$" + path.name[i:] for i in (1, 2))
    try:
        for name in locks:
            if len(name.encode("utf-16-le")) > 510:
                continue
            try:
                path.with_name(name).lstat()
            except FileNotFoundError:
                continue
            raise Unsafe("Close the file first, then ask me again.")
        if not absent:
            fs.available(path)
    except OSError:
        raise Unsafe("Close the file first, then ask me again.") from None


@contextmanager
def reading(path, expected, *, editing=False):
    """Share for reading only unless comparing an open document. Even a same-size change or a rename during the read invalidates it."""
    if mark(path, inside=True) != expected:
        raise Unsafe("The file changed. Please ask me again.")
    opener = (lambda p, flags: fs.read_fd(p, flags, editing=True)) if editing else fs.read_fd
    with open(path, "rb", opener=opener) as f:
        st = os.fstat(f.fileno())
        if (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns) != expected[:4]:
            raise Unsafe("The file changed. Please ask me again.")
        yield f
    if mark(path, inside=True) != expected:
        raise Unsafe("The file changed. Please ask me again.")


def fingerprint(f, size, out=None, check=lambda: None):
    total, h = 0, hashlib.sha256()
    while block := f.read(CHUNK):
        check()
        total += len(block)
        h.update(block)
        if out is not None and out.write(block) != len(block):
            raise OSError("short write")
    if total != size:
        raise Unsafe("The file changed. Please ask me again.")
    return h.hexdigest()


def digest(path, expected, out=None, check=lambda: None):
    check()
    with reading(path, expected) as f:
        return fingerprint(f, expected.size, out, check)


def checked_copy(source, expected, dest, check=lambda: None):
    """The file is not eligible for a journal entry or a rename until read back from disk."""
    parents(dest)
    key = None
    try:
        with open(dest, "xb", opener=lambda p, flags: os.open(p, flags, 0o600)) as out:
            st = os.fstat(out.fileno())
            key = st.st_dev, st.st_ino
            fingerprint = digest(source, expected, out, check)
            out.flush()
            os.fsync(out.fileno())
        copied = mark(dest, inside=True)
        if copied[:2] != key or copied.size != expected.size or digest(dest, copied, check=check) != fingerprint:
            raise Unsafe("The copy didn't check out. I've left your file alone.")
        return fingerprint, copied
    except Exception:
        if key:
            remove_part(dest, key)
        raise


def remove_part(path, key):
    """Another file could have taken the temporary name, even after a successful rename."""
    try:
        parents(path)
        st = path.lstat()
        if (st.st_dev, st.st_ino) == key and stat.S_ISREG(st.st_mode):
            path.unlink()
    except FileNotFoundError:
        pass


def part_name(folder):
    from uuid import uuid4
    local(folder)
    return folder / f"jarvis-{uuid4().hex}.part"


@contextmanager
def staged_copy(folder, source, expected, check=lambda: None):
    path = part_name(folder)
    fingerprint, copied = checked_copy(source, expected, path, check)
    try:
        yield path, fingerprint, copied
    finally:
        remove_part(path, copied[:2])


def install(staged, copied, target, expected, key):
    """An absent file gets an exclusive rename. An existing one gets a single same-directory replacement."""
    if staged.parent != target.parent or folder_key(target.parent) != key or not supported(target, existing=True):
        raise Unsafe("The folder changed. I've left it alone.")
    if expected is None:
        closed(target, absent=True)
        try:
            fs.rename(staged, target, copied, key, key)
        except FileExistsError:
            raise Unsafe("There's another file there. I won't replace it.") from None
        return
    with fs.guard(target.parent, key) as fd:
        if mark(staged, inside=True) != copied or mark(target) != expected:
            raise Unsafe("The file changed since I asked. I've left it alone.")
        closed(target)
        if sys.platform == "win32":
            # No new readers or writers between the last check and the rename.
            handle = fs._open(target, 0x80, 0)
            try:
                if fs.stamp(target, handle=handle) != expected:
                    raise Unsafe("The file changed since I asked. I've left it alone.")
                fs._windows_rename(staged, target, copied, replace_locked=True)
            finally:
                fs._kernel().CloseHandle(handle)
        else:
            if fs.stamp(target, os.stat(target.name, dir_fd=fd, follow_symlinks=False)) != expected:
                raise Unsafe("The file changed since I asked. I've left it alone.")
            os.replace(staged.name, target.name, src_dir_fd=fd, dst_dir_fd=fd)


def preview_folder():
    return Path(tempfile.mkdtemp(prefix="Jarvis-version-")).resolve()


def launch(opener, path):
    opener(str(path))


def preview(source, fingerprint, name, when, opener):
    if not supported(name, existing=True):
        raise Unsafe("I can't open that kind of file as a version.")
    folder = preview_folder()
    path = folder / f"{when:%Y-%m-%d %H%M} READ ONLY - {name.stem[:64]}{name.suffix}"
    token = None
    try:
        found, token = checked_copy(source, mark(source, inside=True), path)
        if found != fingerprint:
            raise Damaged()
        path.chmod(stat.S_IREAD)
        token = mark(path, inside=True)
        try:
            launch(opener, path)
        except Exception:
            raise Unsafe("I couldn't open the read-only copy. Check the program for that file type.") from None
        return path, token
    except Exception:
        discard(path, token)
        raise


def discard(path, token):
    try:
        parents(path)
        if token is not None and path.exists() and not path.is_symlink() and mark(path, inside=True) == token:
            closed(path)
            path.chmod(stat.S_IREAD | stat.S_IWRITE)
            try:
                path.unlink()
            except OSError:
                path.chmod(stat.S_IREAD)
                raise
        path.parent.rmdir()
    except (OSError, Unsafe):
        pass  # still open
