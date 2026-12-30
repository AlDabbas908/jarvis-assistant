"""Local file failures and publication of finished files.

Only fetch an explicitly requested input. Indexers, backups and version watchers
keep their own stricter no-download rules. Never put OS text or a path in a reply.
"""
from __future__ import annotations

import errno
import os
import secrets
import shutil
import stat
import sys
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path

from . import downloads_fs

MESSAGES = {
    "locked": "Another app has the file locked, so close it and ask me again.",
    "readonly": "That file or folder is read-only, so save a copy somewhere you can write.",
    "cloud": "That file is still in OneDrive or iCloud, so download it to this device first.",
    "full": "The disk is full, so free up some space.",
    "drive": "The drive is disconnected, so plug it back in.",
    "long": "The file path is too long, so move it closer to the top of the drive.",
    "gone": "That file isn't there any more, so select it in its new location.",
    "changed": "The file changed while I was working, so select it again.",
    "taken": "Someone already used that file name, so choose another name.",
}
CLOUD_WAIT = 2.0
_downloads = threading.BoundedSemaphore(3)


class Problem(OSError):
    def __init__(self, kind):
        self.kind = kind
        super().__init__(MESSAGES[kind])


def reason(error):
    """Recognise native errors even when an encoder has wrapped one."""
    seen = set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        if isinstance(error, Problem):
            return error.kind
        code, win = getattr(error, "errno", None), getattr(error, "winerror", None)
        # Windows translates several unrelated failures to the same errno.
        if win in (32, 33, 167):
            return "locked"
        if win in (39, 112, 1295, 1816):
            return "full"
        if win in (15, 21, 55, 64, 1117, 1167):
            return "drive"
        if win in (362, 388, 389, 393, 426, 4350):
            return "cloud"
        if win == 206 or code == errno.ENAMETOOLONG:
            return "long"
        if win == 19 or code == errno.EROFS:
            return "readonly"
        if code in (errno.EBUSY, getattr(errno, "ETXTBSY", 26), errno.EAGAIN):
            return "locked"
        if code in (errno.ENOSPC, getattr(errno, "EDQUOT", 122)):
            return "full"
        if code in (errno.ENODEV, errno.ENXIO, errno.EIO, getattr(errno, "ESTALE", 116)):
            return "drive"
        if isinstance(error, PermissionError) and str(error.strerror or error).lower() in ("in use", "sharing violation"):
            return "locked"
        if isinstance(error, PermissionError) or win == 5 or code in (errno.EACCES, errno.EPERM):
            return "readonly"
        if isinstance(error, FileNotFoundError) or win in (2, 3) or code in (errno.ENOENT, errno.ENOTDIR):
            filename = getattr(error, "filename", None)
            if filename and _unmounted(Path(os.fsdecode(filename))):
                return "drive"
            return "gone"
        if isinstance(error, FileExistsError):
            return "taken"
        error = error.__cause__ or error.__context__
    return None


def message(error, fallback="I couldn't open that file, so check that you can open it yourself."):
    return MESSAGES.get(reason(error), fallback)


def check_lock(path):
    """Office can leave an owner file without holding a handle (including shortened Word names)."""
    locks = {"~$" + path.name, ".~lock." + path.name + "#"}
    if path.suffix.lower() in {".doc", ".docx", ".docm", ".rtf"}:
        locks.update("~$" + path.name[i:] for i in (1, 2))
    for name in locks:
        if len(name.encode("utf-16-le")) > 510 or os.name != "nt" and len(os.fsencode(name)) > 255:
            continue
        try:
            path.with_name(name).lstat()
        except FileNotFoundError:
            continue
        raise Problem("locked")


def _cloud(path, info):
    return downloads_fs.protected(path.name, info) == "Only in the cloud"


def _fetch(path, stop):
    if sys.platform == "darwin" and not path.exists():
        # Older iCloud Drive versions expose only .<name>.icloud, never its contents.
        from Foundation import NSFileManager, NSURL

        NSFileManager.defaultManager().startDownloadingUbiquitousItemAtURL_error_(NSURL.fileURLWithPath_(str(path)), None)
        while not path.is_file():
            if stop.wait(.05):
                return
    # A short read can fetch just one block on OneDrive. Don't hand a partially
    # hydrated file to a decoder, which could then block on the remaining bytes.
    with path.open("rb") as src:
        while not stop.is_set() and src.read(1024 * 1024):
            pass


def _download(path, wait):
    if wait <= 0 or path.name.lower().endswith(".icloud") or not _downloads.acquire(blocking=False):
        raise Problem("cloud")
    done, stop, failures = threading.Event(), threading.Event(), []

    def fetch():
        try:
            _fetch(path, stop)
            if _cloud(path, path.stat()):
                raise Problem("cloud")
        except Exception as error:
            failures.append(error)
        finally:
            _downloads.release()
            done.set()

    try:
        threading.Thread(target=fetch, daemon=True, name="file download").start()
    except RuntimeError:
        _downloads.release()
        raise Problem("cloud") from None
    if not done.wait(wait):
        stop.set()
        raise Problem("cloud")
    if failures:
        raise Problem(reason(failures[0]) or "cloud") from None


def _unmounted(path):
    if path.drive:
        return not Path(path.anchor).exists()
    if path.parts[:2] == ("/", "Volumes") and len(path.parts) > 2:
        return not Path(*path.parts[:3]).exists()
    return False


def ready(path, *, wait=CLOUD_WAIT, check_office=True):
    """Preflight a chosen input. Read-only inputs are fine. Never open a pipe or a device."""
    path = Path(path)
    try:
        info = path.stat()
    except FileNotFoundError:
        if sys.platform == "darwin" and path.with_name(f".{path.name}.icloud").is_file():
            _download(path, wait)
            info = path.stat()
        elif _unmounted(path):
            raise Problem("drive") from None
        else:
            raise
    if stat.S_ISDIR(info.st_mode):
        return path
    if not stat.S_ISREG(info.st_mode):
        raise PermissionError()
    if check_office and path.suffix.lower() in {".doc", ".docx", ".docm", ".rtf", ".xls", ".xlsx", ".xlsm", ".xlsb", ".ppt", ".pptx", ".pptm"}:
        check_lock(path)
    if _cloud(path, info):
        if path.is_symlink():
            raise Problem("cloud")
        _download(path, wait)
    # Stat succeeds even on a Windows sharing violation. Check the actual handle.
    with path.open("rb"):
        pass
    return path


def _target(path):
    """A writable parent alone must never let a swap bypass a read-only original."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        if sys.platform == "darwin" and path.with_name(f".{path.name}.icloud").is_file():
            raise Problem("cloud") from None
        return None
    if _cloud(path, info):
        raise Problem("cloud")
    if (not stat.S_ISREG(info.st_mode) or not info.st_mode & 0o222
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_READONLY or not os.access(path, os.W_OK)):
        raise Problem("readonly")
    check_lock(path)
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns, stat.S_IMODE(info.st_mode)


def sync(part):
    """Detect delayed disk errors before commit, including on a read-only copy2 result."""
    info = part.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise Problem("changed")
    writable = os.name == "nt" and not info.st_mode & stat.S_IWRITE
    if writable:
        part.chmod(stat.S_IWRITE | stat.S_IREAD)
    try:
        with part.open("rb+" if os.name == "nt" else "rb") as file:
            os.fsync(file.fileno())
    finally:
        if writable:
            part.chmod(info.st_mode)


def publish(part, path, *, replace=False, original=None):
    """Commit a closed, validated sibling. The caller owns cleanup of the staging name."""
    part, path = Path(part), Path(path)
    before = part.lstat()
    sync(part)
    after = part.lstat()
    if not os.path.samestat(before, after) or (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise Problem("changed")
    if replace:
        current = _target(path)
        if current != original:
            raise Problem("changed" if current else "gone")
        if original:
            os.chmod(part, original[-1] & 0o777)
        os.replace(part, path)
    else:
        try:
            claim(part, path)
        except OSError as error:
            if error.errno != errno.ENOSYS:
                raise
            # Only a staged output has a caller that will remove the old name.
            os.link(part, path)


def claim(part, path, *, platform=sys.platform):
    """Give an already synced file a free name. Allows a final authorisation check after sync."""
    if platform == "win32":
        os.rename(part, path)  # on Windows this fails if someone else won the name
    else:
        try:
            # Absolute paths ignore the two directory descriptors.
            downloads_fs.exclusive_rename(part.absolute(), path.absolute(), -1, -1)
        except AttributeError:  # older libc
            raise OSError(errno.ENOSYS, "exclusive rename unavailable") from None


@contextmanager
def staged(path, *, replace=False):
    """Yield a private sibling with the right extension. Only a normal exit publishes it."""
    path = Path(path)
    original = _target(path) if replace else None
    if not replace and sys.platform == "darwin" and path.with_name(f".{path.name}.icloud").is_file():
        raise Problem("cloud")
    if not replace and os.path.lexists(path):
        raise FileExistsError(errno.EEXIST, "already there")
    with temporary(path) as part:
        created = part.lstat()
        yield part
        if not os.path.samestat(created, part.lstat()):
            raise Problem("changed")
        publish(part, path, replace=replace, original=original)


@contextmanager
def temporary(path):
    """A sibling for conditional, multi-file or externally validated output."""
    prefix = ".jarvis-" + path.stem[:20] + "-" if len(str(path)) < 200 else ".jarvis-"
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=prefix, suffix=path.suffix, delete=False) as f:
        part, created = Path(f.name), os.fstat(f.fileno())
    try:
        yield part
    finally:
        try:
            if os.path.samestat(created, part.lstat()):
                part.unlink()
        except FileNotFoundError:
            pass
        except PermissionError:
            # A failed copy2 can leave our temporary file marked read-only on Windows.
            info = part.lstat()
            if os.path.samestat(created, info) and stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and not info.st_mode & stat.S_IWRITE:
                part.chmod(stat.S_IREAD | stat.S_IWRITE)
                part.unlink()
            else:
                raise


@contextmanager
def writing(path, *, replace=False, encoding=None, newline=None):
    with staged(path, replace=replace) as part:
        with part.open("w" if encoding else "wb", encoding=encoding, newline=newline) as out:
            yield out


def write(path, data, *, replace=False, encoding="utf-8", newline=None):
    with staged(path, replace=replace) as part:
        count = part.write_text(data, encoding=encoding, newline=newline) if isinstance(data, str) else part.write_bytes(data)
        if count != len(data):
            raise OSError(errno.ENOSPC, "short write")


def write_in(directory, name, data):
    """Like write(), relative to a held directory descriptor on a Mac, even if the folder moves."""
    part = ".jarvis-" + secrets.token_hex(12)
    fd = os.open(part, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600, dir_fd=directory)
    try:
        with os.fdopen(fd, "wb") as dest:
            if dest.write(data) != len(data):
                raise OSError(errno.ENOSPC, "short write")
            dest.flush()
            os.fsync(dest.fileno())
        downloads_fs.exclusive_rename(part, name, directory, directory)
    finally:
        try:
            os.unlink(part, dir_fd=directory)
        except FileNotFoundError:
            pass


def copy(source, path, *, replace=False):
    source = ready(source)
    before = source.stat()
    with staged(path, replace=replace) as part:
        shutil.copyfile(source, part)
        after = source.stat()

        def stamp(st):
            return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns

        if part.stat().st_size != before.st_size or stamp(before) != stamp(after):
            raise Problem("changed")
