"""Check for open documents without opening them. Ask the Mac itself to put an item in the Trash."""
import ctypes
import errno
import os
from pathlib import Path


def available(path):
    proc = ctypes.CDLL("/usr/lib/libproc.dylib")
    pid = ctypes.c_int()
    if proc.proc_listpidspath(1, 0, os.fsencode(path), 0, ctypes.byref(pid), ctypes.sizeof(pid)) != 0:
        raise OSError("in use")
    try:
        info = os.getxattr(path, "com.apple.FinderInfo", follow_symlinks=False)
    except OSError as e:
        if e.errno not in (errno.ENOATTR, errno.ENOTSUP):
            raise
    else:
        if len(info) >= 10 and info[8] & 0xC0:  # alias or invisible
            raise OSError("Finder alias or hidden")


def recycle(path):
    from Foundation import NSFileManager, NSURL

    url = NSURL.fileURLWithPath_(str(path))
    ok, result, error = NSFileManager.defaultManager().trashItemAtURL_resultingItemURL_error_(url, None, None)
    if not ok or not result:
        raise OSError("Trash unavailable")
    return Path(result.path())
