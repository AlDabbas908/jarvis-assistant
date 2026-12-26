"""Runs the tests of a fix he made for himself shut in: python fix_guard.py strict|loose <its folder> <his own folder> <the user's home> -- what pytest gets (fixes.py)

They run on the user's computer before the user has seen the fix, so Python itself is made to refuse, at each of these, whatever the code in it says:

- in both: writing, moving or deleting anything outside the fix's own folder, and reaching another computer.
- strict, for the new test, which a model wrote: also starting any program, reaching this computer's own servers, and reading what is in the user's home or his own folder.

The tests he came with start programs of their own, and those are not held. A fix can't change what they are started with (fix_rules.py).
This is a fence and no vault: it holds what is written in Python, which with fix_rules.py is all a fix can be. It stays outside the copy, where a fix can't reach it.
"""
from __future__ import annotations

import os
import re
import sys
import threading
import time
from urllib.parse import urlsplit
from urllib.request import url2pathname

_WRITES = {"os.remove": 1, "os.rename": 2, "os.mkdir": 1, "os.rmdir": 1, "os.link": 2, "os.symlink": 2, "os.chmod": 1, "os.chown": 1, "os.truncate": 1, "os.utime": 1, "os.setxattr": 1, "os.removexattr": 1, "os.chflags": 1, "os.mkfifo": 1, "shutil.rmtree": 1}  # and how many of its first words are places
_LISTS = {"os.listdir", "os.scandir"}
_STARTS = ("subprocess.", "os.system", "os.exec", "os.posix_spawn", "os.spawn", "os.fork", "os.startfile", "os.kill", "pty.", "_winapi.CreateProcess", "_winapi.OpenProcess", "_winapi.TerminateProcess")
# What a library of the system could do in Python's place. Asked for by number, it could be any of them.
_NATIVE = re.compile(r"_*(?:w?system|w?popen|w?exec|execl|spawn|posix_spawn|v?fork|kill|WinExec|CreateProcess|ShellExecute|OpenProcess|TerminateProcess|LoadLibrary|w?f?open|creat|unlink|remove|rename|rmdir|write|send|connect|socket|"
                     r"CreateFile|WriteFile|DeleteFile|MoveFile|CopyFile|RemoveDirectory|WSA|Reg(?:Set|Create|Delete)|URLDownload|Internet|WinHttp|SendInput|keybd_event|mouse_event)\w*", re.I)
_REGISTRY = ("winreg.CreateKey", "winreg.SetValue", "winreg.DeleteKey", "winreg.DeleteValue", "winreg.SaveKey", "winreg.LoadKey")
# The null device (and a terminal, where it is a file), by its whole name and nothing that only looks like it. On Windows pytest opens it by the second of these, before anything else.
# Each counts only where it is one: elsewhere it would be a file of that name.
_NOWHERE = {"nul", r"\\.\nul"} if os.name == "nt" else {"/dev/null", "/dev/tty"}
_HERE = {"localhost", "127.0.0.1", "::1", "", None}


def _plain(p) -> str:
    """A place as an ordinary str. One of a class of its own could say something else each time it is asked."""
    p = os.fspath(p)
    return str.__str__(p) if isinstance(p, str) else bytes.decode(p, sys.getfilesystemencoding(), sys.getfilesystemencodeerrors())


def _nowhere(p) -> bool:
    return (_plain(p).lower() if os.name == "nt" else _plain(p)) in _NOWHERE


def hold(strict: bool, folder: str, root: str, home: str, refused=lambda: None):
    """From now on, in this program, for good: there is no way to take it off again. refused: told each time something was."""
    real, fold = os.path.realpath, os.path.normcase
    inside = lambda at, top: at == top or at.startswith(top.rstrip(os.sep) + os.sep)
    own, private = fold(real(folder)), [fold(real(p)) for p in (root, home)]
    # Python and its packages may lie in the user's home, or in his folder.
    code = [p for p in {fold(real(p)) for p in (*sys.path[1:], sys.prefix, sys.base_prefix, sys.exec_prefix, os.path.dirname(os.__file__)) if p} if p not in private and not any(inside(q, p) for q in private)]
    at_work = threading.local()

    def place(p) -> str:
        return fold(real(_plain(p)))

    def refuse(what: str):
        refused()
        raise PermissionError(f"A fix may not do this while it is tested: {what}")

    def look(event: str, args: tuple):
        if event == "open":
            p, mode, flags = args
            if isinstance(p, int) or p is None:
                return
            writes = isinstance(mode, str) and any(c in mode for c in "wax+") or isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)
            at = place(p)
            if writes and not inside(at, own) and not _nowhere(p):
                refuse(f"writing {at}")
            if strict and not writes and not inside(at, own) and any(inside(at, q) for q in private) and not any(inside(at, c) for c in code):
                refuse(f"reading {at}")
        elif event in _WRITES:
            for p in args[:_WRITES[event]]:
                if not isinstance(p, int) and not inside(at := place(p), own):
                    # What is deleted by a folder that is held open (shutil.rmtree) is named from there.
                    base = event in ("os.remove", "os.rmdir") and next((d for d in args[_WRITES[event]:] if isinstance(d, int) and d > 2), None)
                    if not base or os.path.isabs(_plain(p)):
                        refuse(f"{event} {at}")
        elif event in ("sqlite3.connect", "shelve.open", "dbm.open") and args and isinstance(args[0], (str, bytes, os.PathLike)):
            name = _plain(args[0])
            if name.startswith("file:"):  # an address, whose place would otherwise be taken for one in this folder
                name = url2pathname(urlsplit(name).path) or "/"
            if name != ":memory:" and name and not inside(place(name), own):
                refuse(f"opening {name}")
        elif event in ("socket.connect", "socket.sendto", "socket.sendmsg", "socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr"):
            named = event.startswith("socket.get")
            to = args[0] if named else args[1]
            host = to[0] if isinstance(to, tuple) and to else to
            host = host.decode("ascii", "replace") if isinstance(host, bytes) else host
            if strict and not named or not (host in _HERE or isinstance(host, str) and (host.startswith("127.") or os.sep in host)):
                refuse(f"reaching {host}")
        elif event.startswith(_REGISTRY):
            refuse(event)
        elif strict:
            if event.startswith(_STARTS):
                refuse(event)
            if event == "ctypes.dlsym" and (not isinstance(args[1], (str, bytes)) or _NATIVE.fullmatch(os.fsdecode(args[1]))):
                refuse(f"calling {args[1]}")
            if event in _LISTS and args and isinstance(args[0], (str, bytes, os.PathLike)):
                at = place(args[0])
                if not inside(at, own) and any(inside(at, q) for q in private) and not any(inside(at, c) for c in code):
                    refuse(f"looking in {at}")

    def hook(event: str, args: tuple):
        if getattr(at_work, "on", False):  # its own looking
            return
        at_work.on = True
        try:
            look(event, args)
        finally:
            at_work.on = False
    sys.addaudithook(hook)


def _not_alone():
    """End with the Jarvis that started this: the tests would go on for an hour after he was closed, and hold on to their folder."""
    try:
        import psutil
        him = psutil.Process(os.getppid())
    except Exception:
        return

    def watch():
        while him.is_running():
            time.sleep(3)
        os._exit(3)
    threading.Thread(target=watch, daemon=True).start()


def main(argv: list[str]) -> int:
    how, folder, root, home, _, *rest = argv
    sys.path[0] = os.getcwd()  # as with -m, and not the folder this file is in
    if hasattr(os, "nice"):
        os.nice(10)
    _not_alone()
    import pytest

    hold(how == "strict", folder, root, home)
    return int(pytest.main(rest))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
