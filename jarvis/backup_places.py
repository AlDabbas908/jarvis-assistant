"""Where a second copy can go: another disk, or the folder of a cloud drive the user already has. Nothing is signed in to or uploaded here.

A partition of the disk the files are on is no second place, so it is never offered: that disk failing takes both.
"""
from __future__ import annotations

import json
import os
import plistlib
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Place:
    kind: str   # "drive" or "cloud"
    name: str   # as it is said: "OneDrive", "the drive SANDISK"
    root: Path
    others: bool = False  # a school's or an employer's, so somebody else runs it

    @property
    def said(self) -> str:
        return ("your " if self.kind == "cloud" else "") + self.name


def all_places(*, writable=True) -> list[Place]:
    """Connected places, including read-only disks only when comparing folders."""
    found = _windows() if sys.platform == "win32" else _mac() if sys.platform == "darwin" else []
    kept, seen = [], set()
    for p in found:
        key = os.path.normcase(str(p.root))
        try:
            if key not in seen and p.root.is_dir() and (not writable or os.access(p.root, os.W_OK)):
                seen.add(key)
                kept.append(p)
        except OSError:
            continue
    return sorted(kept, key=lambda p: (p.kind != "cloud", p.others))


def cloud_of(path: Path, places) -> Place | None:
    """The cloud drive whose folder this file is in already."""
    return next((p for p in places if p.kind == "cloud" and path.is_relative_to(p.root)), None)


def same_disk(a: Path, b: Path) -> bool:
    """True also when it can't be told, as nothing may be called safe on a guess."""
    if sys.platform == "win32":
        one, two = _disk_number(a.drive), _disk_number(b.drive)
        return one is None or two is None or one == two
    try:
        return a.stat().st_dev == b.stat().st_dev
    except OSError:
        return True


# ---------- Windows ----------
def _windows() -> list[Place]:
    import ctypes
    import winreg

    found = []
    for name, label, others in (("OneDriveConsumer", "OneDrive", False), ("OneDriveCommercial", "school or work OneDrive", True), ("OneDrive", "OneDrive", False)):
        if os.environ.get(name):
            found.append(Place("cloud", label, Path(os.environ[name]), others))
    found.sort(key=lambda p: not p.others)  # %OneDrive% may be the school's too: its own name for that comes first
    for base in ("APPDATA", "LOCALAPPDATA"):
        try:
            for account, d in json.loads((Path(os.environ[base]) / "Dropbox" / "info.json").read_text(encoding="utf-8")).items():
                found.append(Place("cloud", "Dropbox" if account == "personal" else "work Dropbox", Path(d["path"]), account != "personal"))
        except (KeyError, OSError, ValueError, TypeError, AttributeError):
            pass
    found.append(Place("cloud", "iCloud Drive", Path.home() / "iCloudDrive"))
    kernel = ctypes.windll.kernel32
    was = ctypes.c_uint32()
    kernel.SetThreadErrorMode(1, ctypes.byref(was))  # no "insert a disk" window for an empty card reader
    try:
        letters = kernel.GetLogicalDrives()
        for i in range(26):
            root = f"{chr(65 + i)}:\\"
            if not letters >> i & 1 or kernel.GetDriveTypeW(root) not in (2, 3):
                continue
            label = ctypes.create_unicode_buffer(261)
            if not kernel.GetVolumeInformationW(root, label, 261, None, None, None, None, 0):
                continue  # empty, or locked
            if "google drive" in label.value.casefold():
                found.append(Place("cloud", "Google Drive", Path(root) / "My Drive"))
            elif not same_disk(Path(root), Path.home()):
                found.append(Place("drive", f"the drive {label.value or chr(65 + i)}", Path(root)))
    finally:
        kernel.SetThreadErrorMode(was, None)
    return found


def _disk_number(drive: str) -> int | None:
    """Which physical disk a letter is on. Asking needs no administrator."""
    import ctypes
    from ctypes import wintypes as w

    if not re.fullmatch(r"[A-Za-z]:", drive):
        return None
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.argtypes, kernel.CreateFileW.restype = (w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE), w.HANDLE
    kernel.DeviceIoControl.argtypes = w.HANDLE, w.DWORD, w.LPVOID, w.DWORD, w.LPVOID, w.DWORD, w.LPVOID, w.LPVOID
    kernel.CloseHandle.argtypes = (w.HANDLE,)
    handle = kernel.CreateFileW(rf"\\.\{drive}", 0, 3, None, 3, 0, None)
    if handle == w.HANDLE(-1).value:
        return None
    try:
        out, got = (w.DWORD * 3)(), w.DWORD()  # STORAGE_DEVICE_NUMBER: type, number, partition
        if not kernel.DeviceIoControl(handle, 0x2D1080, None, 0, out, ctypes.sizeof(out), ctypes.byref(got), None):
            return None
        return out[1] if out[1] != 0xFFFFFFFF else None
    finally:
        kernel.CloseHandle(handle)


# ---------- the Mac ----------
def _mac() -> list[Place]:
    library = Path.home() / "Library"
    found = [Place("cloud", "iCloud Drive", library / "Mobile Documents/com~apple~CloudDocs")]
    try:
        for folder in sorted((library / "CloudStorage").iterdir()):
            brand, _, account = folder.name.partition("-")
            if brand == "GoogleDrive":
                found.append(Place("cloud", "Google Drive", folder / "My Drive"))
            elif brand == "OneDrive":
                own = account in ("", "Personal")
                found.append(Place("cloud", "OneDrive" if own else "school or work OneDrive", folder, not own))
            elif brand == "Dropbox":
                found.append(Place("cloud", "Dropbox", folder))
    except OSError:
        pass
    try:
        volumes = [v for v in Path("/Volumes").iterdir() if not v.is_symlink() and v.is_mount()]
    except OSError:
        volumes = []
    for v in volumes:
        try:
            out = subprocess.run(["/usr/sbin/diskutil", "info", "-plist", str(v)], capture_output=True, timeout=10, check=True).stdout
            about = plistlib.loads(out)
        except (OSError, subprocess.SubprocessError, plistlib.InvalidFileException, ValueError):
            continue  # a network share is no disk to it
        if about.get("Internal") is False and about.get("BusProtocol") != "Disk Image":
            found.append(Place("drive", f"the drive {v.name}", v))
    return found


# ---------- whether the cloud has it ----------
def uploaded(path: Path) -> bool | None:
    """Whether what is in the cloud drive's folder has reached the cloud. None: this drive doesn't tell."""
    try:
        if sys.platform == "win32":
            return _placeholder(path)
        if sys.platform == "darwin":
            from Foundation import NSURL

            url = NSURL.fileURLWithPath_(str(path))
            ok, ours, _ = url.getResourceValue_forKey_error_(None, "NSURLIsUbiquitousItemKey", None)
            if not ok or not ours:
                return None
            ok, there, _ = url.getResourceValue_forKey_error_(None, "NSURLUbiquitousItemIsUploadedKey", None)
            return bool(there) if ok and there is not None else None
    except (OSError, ImportError, AttributeError, ValueError):
        pass
    return None


def _placeholder(path: Path) -> bool | None:
    """OneDrive, iCloud and Dropbox tell Windows for each file whether it is the same in the cloud."""
    import ctypes
    from ctypes import wintypes as w

    kernel, found = ctypes.WinDLL("kernel32", use_last_error=True), w.WIN32_FIND_DATAW()
    kernel.FindFirstFileW.argtypes, kernel.FindFirstFileW.restype = (w.LPCWSTR, w.LPVOID), w.HANDLE
    kernel.FindClose.argtypes = (w.HANDLE,)
    handle = kernel.FindFirstFileW(str(path), ctypes.byref(found))
    if handle == w.HANDLE(-1).value:
        return None
    kernel.FindClose(handle)
    state = ctypes.WinDLL("cldapi").CfGetPlaceholderStateFromAttributeTag
    state.argtypes, state.restype = (w.DWORD, w.DWORD), w.DWORD
    got = state(found.dwFileAttributes, found.dwReserved0)
    if got in (0, 0xFFFFFFFF):
        return None
    return bool(got & 8)  # CF_PLACEHOLDER_STATE_IN_SYNC


# ---------- by its spoken name ----------
_BRANDS = (("onedrive", r"one ?drive"), ("google drive", r"google ?drive|g ?drive"), ("dropbox", r"drop ?box"), ("icloud drive", r"i ?cloud(?: drive)?"))
SPOKEN = (r"(?:" + "|".join(rx for _, rx in _BRANDS) + r"|(?:the )?cloud|(?:usb|memory|flash|thumb|external|hard|portable|backup|other|second|[a-z])(?: hard)? (?:stick|drive|disk|key|ssd)|usb|ssd|sd card|"
          r"drive [a-z]|other computer|mac(?:book)?|other pc|laptop|nas|server)")


def named(said: str, places) -> list[Place] | None:
    """Those the words can mean, none of which may be there. None: a kind of place he can't use."""
    t = re.sub(r"^(?:my|the|a|an|your) ", "", said.casefold().strip())
    if re.fullmatch(r"other computer|mac(?:book)?|other pc|laptop|nas|server", t):
        return None
    for brand, rx in _BRANDS:
        if re.fullmatch(rx, t):
            return [p for p in places if p.kind == "cloud" and brand in p.name.casefold()]
    if t in ("cloud",):
        return [p for p in places if p.kind == "cloud"]
    if m := re.fullmatch(r"([a-z]) drive|drive ([a-z])", t):
        return [p for p in places if p.kind == "drive" and p.root.drive.casefold() == f"{m[1] or m[2]}:"]
    called = [p for p in places if p.name.casefold().removeprefix("the drive ") == re.sub(r" (?:stick|drive|disk|key)$", "", t)]
    if called:
        return called
    return [p for p in places if p.kind == "drive"] if re.fullmatch(SPOKEN, t) else []
