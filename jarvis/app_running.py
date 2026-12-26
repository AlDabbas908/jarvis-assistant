"""Whether an app is open, before an update closes it. Its program is often called something else ("OBS Studio" runs as obs64.exe), so it goes by where the
program was started from too: a folder with the app's name, or the one Windows has written down for it.
"""
from __future__ import annotations

import os
import re

from .app_catalogue import App, norm
from .mac import IS_MAC

_NO_WINDOW = re.compile(r"\b(?:runtime|redistributable|codec pack|sdk|jdk|jre)\b", re.I)  # nothing that anyone has open
OPEN, SHUT, UNKNOWN = "open", "shut", "unknown"
# Folders that many programs share. Being in one says nothing.
_SHARED = {"", "programfiles", "programfilesx86", "programdata", "programs", "windows", "system32", "syswow64", "commonfiles", "appdata", "local", "roaming", "localappdata", "packages", "windowsapps", "users",
           "bin", "app", "apps", "applications", "installershield", "installshieldinstallationinformation", "packagecache", "installer", "temp", "microsoft", "google", "adobe", "jetbrains"}


def _parts(path: str) -> list[str]:
    return [p for p in re.split(r"[\\/]+", path.casefold()) if p]


def _words(name: str) -> set[str]:
    split = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", re.sub(r"\([^)]*\)", "", name))
    return set(re.findall(r"[^\W_]+", split.casefold())) - {"the", "for", "and", "edition", "version", "app"}


def paths() -> list[str]:
    """Where each running program was started from."""
    import psutil

    return [p.info["exe"] for p in psutil.process_iter(["exe"]) if p.info.get("exe")]


def written_down() -> list[tuple[str, str]]:
    """What Windows' list of installed apps says: (its name, a folder of its own)."""
    if IS_MAC or os.name != "nt":
        return []
    import winreg

    found, under = [], r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
    for root, view in ((winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_64KEY), (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY), (winreg.HKEY_CURRENT_USER, 0)):
        try:
            key = winreg.OpenKey(root, under, 0, winreg.KEY_READ | view)
        except OSError:
            continue
        with key:
            for i in range(winreg.QueryInfoKey(key)[0]):
                try:
                    with winreg.OpenKey(key, winreg.EnumKey(key, i)) as one:
                        values = {}
                        for what in ("DisplayName", "InstallLocation", "DisplayIcon", "UninstallString"):
                            try:
                                values[what] = str(winreg.QueryValueEx(one, what)[0])
                            except OSError:
                                pass
                except OSError:
                    continue
                found += [(values["DisplayName"], folder) for folder in _folders(values)] if values.get("DisplayName") else []
    return found


def _folders(values: dict) -> list[str]:
    found = [values.get("InstallLocation", "").strip('" ')]
    for what in ("DisplayIcon", "UninstallString"):
        if m := re.match(r'\s*"?([a-z]:\\[^"]*?\.(?:exe|ico|dll))', values.get(what, ""), re.I):
            found.append(m[1].rsplit("\\", 1)[0])
    return [f for f in dict.fromkeys(found) if len(_parts(f)) > 1 and norm(_parts(f)[-1]) not in _SHARED]


class Look:
    """The programs that run just now."""

    def __init__(self, paths, written):
        self.paths, self.written = [_parts(p) for p in paths], written

    def at(self, app: App, bundle: str = "") -> str:
        if app.source == "brew":
            return UNKNOWN if not bundle else OPEN if any(bundle.casefold() in p for p in self.paths) else SHUT
        name, want = norm(app.name), _words(app.name)
        for p in self.paths:
            folders = p[1:-1]
            if len(name) > 2 and any(name in norm(f) for f in folders) or want and want <= set().union(*(_words(f) for f in folders), set()):
                return OPEN
        known = False
        for called, folder in self.written:
            there = norm(called)
            if len(name) > 2 and len(there) > 2 and (there.startswith(name) or name.startswith(there)):
                known, inside = True, _parts(folder)
                if any(p[:len(inside)] == inside for p in self.paths):
                    return OPEN
        return SHUT if known or _NO_WINDOW.search(app.name) else UNKNOWN


def look() -> Look | None:
    """None: it couldn't be found out."""
    try:
        return Look(paths(), written_down())
    except (ImportError, OSError):
        return None
