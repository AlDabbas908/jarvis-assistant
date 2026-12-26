"""How smoothly a game runs, by Windows' own record of every frame it shows.

Intel's PresentMon (free, MIT licence) reads that record, as the frame counter in Windows' Game Bar does. It isn't put into the game,
and nothing is drawn over it. Windows only lets members of "Performance Log Users" read it, so the user is asked once to join that
group, which counts from the next time they sign in. He never runs PresentMon as an administrator.
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
import subprocess
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from .actions.pc import ActionError
from .u2net import _allowed, _Redirects

URL = "https://github.com/GameTechDev/PresentMon/releases/download/v2.6.0/PresentMon-2.6.0-x64.exe"
SIZE = 980320
SHA256 = "b2a706bc6ad475749e3b7e3409263aa1e6906d45bdcf993f6dbc0f660188f1af"  # and signed by Intel
NAME = ".jarvis_presentmon.exe"
SECONDS = 20
FEWEST = 60              # frames, or it says nothing
GROUP = "S-1-5-32-559"   # Performance Log Users, whatever Windows calls it in the user's language
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


@dataclass(frozen=True)
class Look:
    fps: float             # frames a second, on average
    low: float             # and in its slowest hundredth
    card: float | None     # how much of each frame the graphics card was busy, 0 to 1

    @property
    def dips(self) -> bool:
        return self.low < .55 * self.fps


class NotAllowed(Exception):
    """Windows doesn't let this account read frames."""


def read(text: str, pid: int) -> Look | None:
    """PresentMon's table as a Look, or None if there are too few frames in it to tell."""
    chains: dict[str, list[tuple[float, float | None]]] = {}
    for row in csv.DictReader(io.StringIO(text)):
        took, busy = _number(row.get("MsBetweenPresents")), _number(row.get("MsGPUBusy"))
        if row.get("ProcessID") == str(pid) and took and took > 0:
            chains.setdefault(row.get("SwapChainAddress") or "", []).append((took, busy))
    frames = max(chains.values(), key=len, default=[])  # a game can have a second, smaller picture
    if len(frames) < FEWEST:
        return None
    times = sorted(t for t, _ in frames)
    whole, worst = sum(times), times[-max(1, len(times) // 100):]
    known = [(t, b) for t, b in frames if b is not None]
    share = min(1.0, sum(b for _, b in known) / sum(t for t, _ in known)) if len(known) > len(frames) / 2 else None
    return Look(1000 * len(times) / whole, 1000 * len(worst) / sum(worst), share)


def _number(value) -> float | None:
    try:
        n = float(value)
        return n if n == n and n >= 0 else None
    except (TypeError, ValueError):
        return None


class Frames:
    def __init__(self, folder: Path):
        self.file = folder / NAME
        self._running: subprocess.Popen | None = None

    # ---------- the program ----------
    def _ready(self):
        """Have PresentMon there, exactly as Intel published it."""
        if self._is_it():
            return
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            with urllib.request.build_opener(_Redirects()).open(URL, timeout=20) as r:
                data = r.read(SIZE + 1) if _allowed(r.geturl()) else b""
            if hashlib.sha256(data).hexdigest() != SHA256:
                raise ActionError("The program that reads frame rates didn't arrive as Intel published it, so I didn't use it.")
            part = self.file.with_suffix(".part")
            part.write_bytes(data)
            part.replace(self.file)
        except (OSError, RuntimeError, ValueError) as e:
            if isinstance(e, ActionError):
                raise
            raise ActionError("I couldn't download the program that reads frame rates. Try again when you're online.") from e

    def _is_it(self) -> bool:
        try:
            return not self.file.is_symlink() and self.file.stat().st_size == SIZE and hashlib.sha256(self.file.read_bytes()).hexdigest() == SHA256
        except OSError:
            return False

    def measure(self, pid: int, seconds: int = SECONDS) -> Look | None:
        """Watch the game's frames for a while. None if there were too few to see."""
        self._ready()
        try:
            self._running = subprocess.Popen(
                [str(self.file), "--process_id", str(pid), "--output_stdout", "--no_console_stats", "--timed", str(seconds), "--terminate_after_timed",
                 "--session_name", "JarvisGameTuner", "--stop_existing_session", "--no_track_input"],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NO_WINDOW)
            out, err = self._running.communicate(timeout=seconds + 20)
        except subprocess.TimeoutExpired:
            self.close()
            raise ActionError("Windows took too long to tell me about its frames.")
        except OSError as e:
            raise ActionError("I couldn't start the program that reads frame rates.") from e
        finally:
            self._running = None
        if b"access denied" in err:
            raise NotAllowed
        return read(out.decode("utf-8", errors="replace"), pid)

    def close(self):
        if running := self._running:
            try:
                running.kill()
            except OSError:
                pass

    # ---------- being allowed ----------
    def allowed(self) -> bool:
        """Whether Windows lets this account read frames, as it is signed in now."""
        if sys.platform != "win32":
            return False
        import ctypes
        from ctypes import wintypes

        adv, kernel = ctypes.WinDLL("advapi32"), ctypes.WinDLL("kernel32")
        adv.ConvertStringSidToSidW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p)]
        adv.CheckTokenMembership.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.POINTER(wintypes.BOOL)]
        kernel.LocalFree.argtypes = [ctypes.c_void_p]
        for group in (GROUP, "S-1-5-32-544"):  # an administrator only counts here while running as one
            sid, member = ctypes.c_void_p(), wintypes.BOOL()
            if adv.ConvertStringSidToSidW(group, ctypes.byref(sid)):
                fine = adv.CheckTokenMembership(None, sid, ctypes.byref(member))
                kernel.LocalFree(sid)
                if fine and member.value:
                    return True
        return False

    def join(self) -> bool:
        """Have Windows ask the user whether this account may read them. Whether it was added."""
        import ctypes

        folder = ctypes.create_unicode_buffer(260)
        ctypes.WinDLL("kernel32").GetSystemDirectoryW(folder, 260)
        return bool(folder.value) and _elevated(folder.value + r"\net.exe", join_words(*_names()))


def join_words(group: str, user: str) -> str:
    """What net.exe is told. Both names come from Windows, and neither may hold a quote mark there."""
    if not group or not user or re.search(r'["\x00-\x1f]', group + user):
        raise ActionError("I couldn't tell which account to ask Windows about.")
    return f'localgroup "{group}" "{user}" /add'


def _names() -> tuple[str, str]:
    """What Windows calls the group here, and this account."""
    import ctypes
    from ctypes import wintypes

    adv, secur = ctypes.WinDLL("advapi32"), ctypes.WinDLL("secur32")
    adv.ConvertStringSidToSidW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p)]
    adv.LookupAccountSidW.argtypes = [wintypes.LPCWSTR, ctypes.c_void_p, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD), wintypes.LPWSTR,
                                      ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(ctypes.c_int)]
    secur.GetUserNameExW.argtypes = [ctypes.c_int, wintypes.LPWSTR, ctypes.POINTER(wintypes.ULONG)]
    sid, group, where, user = ctypes.c_void_p(), ctypes.create_unicode_buffer(256), ctypes.create_unicode_buffer(256), ctypes.create_unicode_buffer(256)
    n, m, u, kind = wintypes.DWORD(256), wintypes.DWORD(256), wintypes.ULONG(256), ctypes.c_int()
    adv.ConvertStringSidToSidW(GROUP, ctypes.byref(sid))
    adv.LookupAccountSidW(None, sid, group, ctypes.byref(n), where, ctypes.byref(m), ctypes.byref(kind))
    ctypes.WinDLL("kernel32").LocalFree(sid)
    secur.GetUserNameExW(2, user, ctypes.byref(u))  # COMPUTER\name
    return group.value, user.value


def _elevated(program: str, words: str) -> bool:
    """Run one of Windows' own programs after its "Do you want to allow this app...?". False if the user said no or it failed."""
    import ctypes
    from ctypes import wintypes

    class Info(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("fMask", wintypes.ULONG), ("hwnd", wintypes.HWND), ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR),
                    ("lpParameters", wintypes.LPCWSTR), ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
                    ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY), ("dwHotKey", wintypes.DWORD),
                    ("hIcon", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]
    kernel = ctypes.WinDLL("kernel32")
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    info = Info(cbSize=ctypes.sizeof(Info), fMask=0x40, lpVerb="runas", lpFile=program, lpParameters=words, nShow=0)  # 0x40: hand back the process
    if not ctypes.WinDLL("shell32").ShellExecuteExW(ctypes.byref(info)) or not info.hProcess:
        return False
    code = wintypes.DWORD(1)
    try:
        return kernel.WaitForSingleObject(info.hProcess, 30000) == 0 and bool(kernel.GetExitCodeProcess(info.hProcess, ctypes.byref(code))) and code.value == 0
    finally:
        kernel.CloseHandle(info.hProcess)
