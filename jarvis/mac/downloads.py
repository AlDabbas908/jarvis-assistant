"""Check for open documents without opening them. Ask the Mac itself to put an item in the Trash."""
from __future__ import annotations

import ctypes
import errno
import os
from pathlib import Path


def finder_info(path) -> bytes:
    """What the Finder keeps about a file, b"" if nothing. Python's os.getxattr is only there on Linux."""
    get = ctypes.CDLL(None, use_errno=True).getxattr
    get.restype, get.argtypes = ctypes.c_ssize_t, (ctypes.c_char_p, ctypes.c_char_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint32, ctypes.c_int)
    info = ctypes.create_string_buffer(32)
    size = get(os.fsencode(path), b"com.apple.FinderInfo", info, 32, 0, 1)  # XATTR_NOFOLLOW
    if size >= 0:
        return info.raw[:size]
    if (wrong := ctypes.get_errno()) in (errno.ENOTSUP, 93):  # 93: ENOATTR
        return b""
    raise OSError(wrong, os.strerror(wrong), str(path))


def available(path):
    proc = ctypes.CDLL("/usr/lib/libproc.dylib")
    pid = ctypes.c_int()
    if proc.proc_listpidspath(1, 0, os.fsencode(path), 0, ctypes.byref(pid), ctypes.sizeof(pid)) != 0:
        raise OSError("in use")
    info = finder_info(path)
    if len(info) >= 10 and info[8] & 0xC0:  # alias or invisible
        raise OSError("Finder alias or hidden")


def recycle(path):
    from Foundation import NSFileManager, NSURL

    url = NSURL.fileURLWithPath_(str(path))
    ok, result, error = NSFileManager.defaultManager().trashItemAtURL_resultingItemURL_error_(url, None, None)
    if not ok or not result:
        raise OSError("Trash unavailable")
    return Path(result.path())
