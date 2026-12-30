"""The boundary of a tidy-up. No following links, crossing volumes, copying or replacing a file."""
from __future__ import annotations

import ctypes
import os
import stat
import sys
from contextlib import contextmanager
from functools import cache
from pathlib import Path
from typing import NamedTuple

from .storage import CLOUD_ONLY


def downloads() -> Path:
    """Only the system Downloads folder, even when Windows has moved it to another drive."""
    if sys.platform == "win32":
        from win32com.shell import shell

        root = Path(shell.SHGetKnownFolderPath(shell.FOLDERID_Downloads, 0, None))
        if not root.is_absolute() or root == root.parent:
            raise OSError("no Downloads folder")
        return root
    return Path.home() / "Downloads"


def child(parent: Path, name: str) -> Path:
    """Even a damaged journal may only name one child."""
    unsafe = os.name == "nt" and (":" in name or name.endswith((" ", ".")) or Path(name).is_reserved())
    if not name or name in (".", "..") or Path(name).name != name or "\0" in name or unsafe:
        raise OSError("bad name")
    return parent / name


def protected(name, st) -> str:
    attrs, flags = getattr(st, "st_file_attributes", 0), getattr(st, "st_flags", 0)
    if attrs & CLOUD_ONLY or flags & 0x40000000 or name.casefold().endswith(".icloud"):  # SF_DATALESS
        return "Only in the cloud"
    tag = getattr(st, "st_reparse_tag", 0)
    kept_here = tag & 0xFFFF0FFF == 0x9000001A  # OneDrive marks its own files and folders so, a Desktop of its included. This one is on the disk too
    if stat.S_ISLNK(st.st_mode) or (attrs & 0x400 or tag) and not kept_here:
        return "Links or junctions"
    if name.startswith(".") or attrs & 6 or flags & 0x8000:  # hidden, system, UF_HIDDEN
        return "Hidden or system files"
    return ""


def directory(path: Path, *, trash=False) -> tuple[int, int]:
    st = path.lstat()
    reason = protected(path.name, st)
    if not stat.S_ISDIR(st.st_mode) or not st.st_ino or reason and not (trash and reason == "Hidden or system files"):
        raise OSError("not an ordinary folder")
    return st.st_dev, st.st_ino


class Stamp(NamedTuple):
    device: int
    inode: int
    size: int
    modified: int
    born: int
    changed: int

    def same_file(self, other: Stamp) -> bool:
        """A rename can change ctime on a Mac."""
        return self[:-1] == other[:-1]


def stamp(path: Path, st=None, *, handle=None) -> Stamp:
    st = st or path.lstat()
    if not stat.S_ISREG(st.st_mode) or not st.st_ino or st.st_nlink != 1 or protected(path.name, st):
        raise OSError("not an ordinary file")
    changed = st.st_ctime_ns
    if sys.platform == "win32":
        # st_ctime on Windows is the creation time. A same-size edit with a restored date must still be noticed.
        if handle is not None:
            changed = _changed(handle)
        else:
            with _handle(path, metadata=True) as info:
                changed = _changed(info)
    return Stamp(st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, getattr(st, "st_birthtime_ns", 0), changed)


@cache
def _kernel():
    from ctypes import wintypes as w

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE
    create.restype = w.HANDLE
    return kernel


def _changed(handle):
    basic = (ctypes.c_longlong * 5)()  # FILE_BASIC_INFO
    if not _kernel().GetFileInformationByHandleEx(handle, 0, ctypes.byref(basic), ctypes.sizeof(basic)):
        raise ctypes.WinError(ctypes.get_last_error())
    return basic[3]


def _open(path, access, sharing):
    from ctypes import wintypes as w

    # OPEN_NO_RECALL, OPEN_REPARSE_POINT, BACKUP_SEMANTICS.
    handle = _kernel().CreateFileW(str(path), access, sharing, None, 3, 0x02300000, None)
    if handle == w.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    return w.HANDLE(handle)


@contextmanager
def _handle(path: Path, folder=False, metadata=False):
    """No data access. Hold a directory in place, or get exclusive permission to rename a file."""
    handle = _open(path, 0x80 if folder or metadata else 0x10080, 7 if metadata else 3 if folder else 0)
    try:
        yield handle
    finally:
        _kernel().CloseHandle(handle)


def read_fd(path, flags, *, editing=False, in_use=False):
    """Read only, without following a swapped link. A document still open in Office may have a writer (in_use), and only
    a live comparison shares with an editor that replaces it (editing). Either must recheck the file's stamp after."""
    if sys.platform != "win32":
        return os.open(path, flags | os.O_NOFOLLOW)
    import msvcrt

    handle = _open(path, 0x80000000, 7 if editing else 3 if in_use else 1)  # GENERIC_READ
    try:
        return msvcrt.open_osfhandle(handle.value, os.O_BINARY | os.O_RDONLY)
    except OSError:
        _kernel().CloseHandle(handle)
        raise


def available(path: Path):
    if sys.platform == "win32":
        with _handle(path):
            pass
    elif sys.platform == "darwin":
        from .mac.downloads import available as check
        check(path)


@contextmanager
def guard(path: Path, key, *, trash=False):
    """Keep a checked directory in place until the operation is over."""
    if sys.platform == "win32":
        with _handle(path, folder=True):
            if directory(path, trash=trash) != key:
                raise OSError("folder changed")
            yield None
    else:
        fd = os.open(path, os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            st = os.fstat(fd)
            if (st.st_dev, st.st_ino) != key or directory(path, trash=trash) != key:
                raise OSError("folder changed")
            yield fd
        finally:
            os.close(fd)


def _windows_rename(src: Path, dest: Path, expected: Stamp, *, replace_locked=False):
    from ctypes import wintypes as w

    class Rename(ctypes.Structure):
        _fields_ = [("replace", w.DWORD), ("parent", w.HANDLE), ("length", w.DWORD), ("name", w.WCHAR * 1)]

    name = str(dest).encode("utf-16-le")
    buf = ctypes.create_string_buffer(ctypes.sizeof(Rename) + len(name))
    Rename.from_buffer(buf).length = len(name)  # ReplaceIfExists is zero
    if replace_locked:  # Only for a restore holding its own checked handle on the destination.
        Rename.from_buffer(buf).replace = 3  # REPLACE_IF_EXISTS | POSIX_SEMANTICS
    ctypes.memmove(ctypes.addressof(buf) + Rename.name.offset, name, len(name))
    with _handle(src) as handle:
        if stamp(src, handle=handle) != expected:
            raise OSError("file changed")
        if not _kernel().SetFileInformationByHandle(handle, 22 if replace_locked else 3, buf, len(buf)):  # FileRenameInfoEx / FileRenameInfo
            raise ctypes.WinError(ctypes.get_last_error())


def rename(src: Path, dest: Path, expected: Stamp, source_key, target_key, *, trash=False, drive_root=False):
    """An exclusive rename, including when someone claims the name after the plan went up."""
    if source_key[0] != expected.device or target_key[0] != expected.device:
        raise OSError("another disk")
    # Only an explicitly requested Windows disk root may have the hidden/system flag at the destination.
    hidden_root = drive_root and sys.platform == "win32" and dest.is_absolute() and dest.parent == Path(dest.anchor)
    with guard(src.parent, source_key, trash=trash) as a, guard(dest.parent, target_key, trash=hidden_root) as b:
        if sys.platform == "win32":
            return _windows_rename(src, dest, expected)
        available(src)
        if stamp(src, os.stat(src.name, dir_fd=a, follow_symlinks=False)) != expected:
            raise OSError("file changed")
        exclusive_rename(src.name, dest.name, a, b)


def exclusive_rename(src, dest, a, b):
    """POSIX rename without replacement, including on drives without hard links."""
    libc = ctypes.CDLL(None, use_errno=True)
    move, exclusive = (libc.renameatx_np, 4) if sys.platform == "darwin" else (libc.renameat2, 1)
    if move(a, os.fsencode(src), b, os.fsencode(dest), exclusive):
        raise OSError(ctypes.get_errno(), "couldn't rename")
