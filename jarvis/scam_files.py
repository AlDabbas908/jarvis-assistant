"""Whether something downloaded can be trusted, for scam_check.py: what kind of file it is, where it came from, who signed it, and what the computer's
own virus scanner makes of it. The file is never opened, and never leaves this computer."""
from __future__ import annotations

import base64
import os
import plistlib
import re
import subprocess
from pathlib import Path

from .actions.pc import IS_WINDOWS, NO_WINDOW, ActionError
from .mac import IS_MAC
from .scam_facts import Sign, _DOUBLE, _MACROS, _PAGE_FILE, _PROGRAM, plain_name

SCAN_SECONDS = 90
_PASSING = re.compile(r"^(?:~\$|\.)|\.(?:tmp|crdownload|part|partial|download|ini)$", re.I)
_SIGNED = re.compile(r"\.(?:exe|msi|msix|appx|dll|ps1|cab|cat)$", re.I)


# Honest programs that let somebody else work the computer, which is the first thing a false "support" has people install.
_FROM_AFAR = re.compile(r"any ?desk|team ?viewer|screen ?connect|connect ?wise|rust ?desk|ultra ?viewer|quick ?support|ultra ?vnc|tight ?vnc|real ?vnc|supremo|ammyy|aero ?admin|log ?me ?in|zoho ?assist|splashtop|remote ?pc|net ?support|atera|dw ?service|hoptodesk|getscreen", re.I)


def newest(folder: Path) -> Path | None:
    """The last thing that was downloaded."""
    from .files import _created

    try:
        with os.scandir(folder) as found:
            there = [(_created(e.stat()), e.path) for e in found if not _PASSING.search(e.name) and (e.is_file() or e.name.endswith(".app"))]
    except OSError:
        return None
    return Path(max(there)[1]) if there else None


def came_from(path: Path, itself: bool = False) -> str:
    """The address it was downloaded from, which the browser leaves with the file. "" if nobody noted it.
    itself: only the file's own address, and never the page that led to it: that says nothing of whose the file is."""
    try:
        if IS_WINDOWS:
            with open(f"{path}:Zone.Identifier", encoding="utf-8", errors="replace") as f:
                said = f.read(8000)
            found = dict(re.findall(r"^(HostUrl|ReferrerUrl)=(\S+)", said, re.M))
            return next((u for u in (found.get("HostUrl", ""), "" if itself else found.get("ReferrerUrl", "")) if re.match(r"https?://", u)), "")
        if IS_MAC:
            got = subprocess.run(["/usr/bin/xattr", "-px", "com.apple.metadata:kMDItemWhereFroms", str(path)], capture_output=True, text=True, timeout=10).stdout
            told = plistlib.loads(bytes.fromhex(re.sub(r"\s", "", got))) if got.strip() else []
            return next((str(u) for u in (told[:1] if itself else told) if re.match(r"https?://", str(u))), "")
    except (OSError, ValueError, subprocess.SubprocessError, plistlib.InvalidFileException):
        pass
    return ""


def signature(path: Path, pc) -> tuple[str, str]:
    """(valid, none, broken, unknown or "" if it can't be told, who signed it)."""
    if IS_WINDOWS and _SIGNED.search(path.name):
        # whoever made the file chose its name, so it goes in as letters and digits only
        name = base64.b64encode(str(path).encode("utf-8")).decode()
        try:
            got = pc._powershell(f"$s = Get-AuthenticodeSignature -LiteralPath ([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{name}'))); "
                                 "$s.Status.ToString(); if ($s.SignerCertificate) { $s.SignerCertificate.GetNameInfo('SimpleName', $false) }", timeout=30).splitlines()
        except (ActionError, OSError):
            return "", ""
        how = got[0].strip() if got else ""
        return {"Valid": "valid", "NotSigned": "none", "HashMismatch": "broken", "NotTrusted": "unknown", "UnknownError": "unknown"}.get(how, ""), _who(got[1]) if len(got) > 1 else ""
    if IS_MAC and re.search(r"\.(?:app|pkg|dmg)$", path.name, re.I):
        kind = ["install"] if path.suffix.lower() == ".pkg" else ["open", "--context", "context:primary-signature"] if path.suffix.lower() == ".dmg" else ["execute"]
        try:
            got = subprocess.run(["/usr/sbin/spctl", "--assess", "-vv", "--type", *kind, str(path)], capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            return "", ""
        who = re.search(r"^origin=(?:Developer ID \w+: )?(.+?)(?: \(\w+\))?$", got.stderr, re.M)
        return ("valid" if got.returncode == 0 else "none" if "no usable signature" in got.stderr else "unknown"), _who(who[1]) if who else ""
    return "", ""


def _who(name: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w .,&'-]", " ", name)).strip()[:60]


def _scanner() -> str:
    """Windows Defender's own program for this, the newest there is."""
    kept = Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Microsoft/Windows Defender/Platform"
    number = lambda p: [int(n) for n in re.findall(r"\d+", p.parent.name)]
    try:
        found = sorted(kept.glob("*/MpCmdRun.exe"), key=number)
    except OSError:
        found = []
    usual = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Windows Defender/MpCmdRun.exe"
    return str(found[-1] if found else usual)


def scanned(path: Path, run=subprocess.run) -> bool | None:
    """Whether Windows Defender finds something in it. It only looks, and leaves the file as it is. None: it couldn't."""
    if not IS_WINDOWS:
        return None
    try:
        got = run([_scanner(), "-Scan", "-ScanType", "3", "-File", str(path), "-DisableRemediation"], capture_output=True, text=True, errors="replace", timeout=SCAN_SECONDS, creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return None
    if got.returncode == 0:
        return False
    return True if got.returncode == 2 and re.search(r"found [1-9]\d* threat|LIST OF DETECTED THREATS", got.stdout or "", re.I) else None  # 2 is also how it says that it failed


def of_file(path: Path, pc) -> list[Sign]:
    """What the file itself gives away, best known first."""
    name, out = path.name, []
    program = bool(_PROGRAM.search(name)) or name.lower().endswith(".app")
    if any(c in name for c in "\u202a\u202b\u202d\u202e\u2066\u2067\u2068\u200e\u200f") and program or _DOUBLE.search(name):
        out.append(Sign(3, "Its name is made to hide that it's a program."))
    found = scanned(path)
    if found:
        out.append(Sign(3, "Windows Defender finds something harmful in it."))
    how, who = signature(path, pc)
    if how == "broken":
        out.append(Sign(3, "It was changed after its maker signed it."))
    elif how == "valid":
        out.append(Sign(0, f"It's signed by {who}, and the signature holds." if who else "It's signed, and the signature holds.", good=True))
    elif how == "unknown":
        out.append(Sign(2, "Its signature isn't one this computer trusts."))
    elif how == "none":
        out.append(Sign(1, "Nobody has signed it, so I can't tell who made it."))
    elif program:
        out.append(Sign(1, "It's a program, and I can't tell who made it."))
    if (program or _SIGNED.search(name)) and _FROM_AFAR.search(re.sub(r"[._-]+", " ", f"{name} {who}")):
        out.append(Sign(2, "It lets somebody else control your computer. If a caller or a message told you to install it, don't."))
    if _MACROS.search(name):
        out.append(Sign(1, "It can run commands once it's open, so don't press Enable if it asks."))
    elif _PAGE_FILE.search(name):
        out.append(Sign(1, "It's a web page saved as a file, so don't type a password into it."))
    if found is False:
        out.append(Sign(0, "Windows Defender finds nothing in it.", good=True))
    elif found is None and IS_WINDOWS:
        out.append(Sign(0, "I couldn't get Windows Defender to look at it."))
    return out


def called(path: Path) -> str:
    """The file's name as it may be said and shown, with nothing hidden in it."""
    name = re.sub(r"\s+", " ", re.sub(r"[^\w .,()+-]", " ", path.name)).strip()
    name = f"{name[:26]}...{name[-11:]}" if len(name) > 40 else name  # the end says what kind of file it is
    return f'"{name}"' if name else plain_name(path.suffix) or "it"
