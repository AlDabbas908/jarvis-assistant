"""Which apps macOS lets use the camera and the microphone, and taking that away again.

macOS keeps the list to apps with Full Disk Access. That is a lot to give for a list, so he never asks for it: without it he opens the page in
System Settings, which shows the same. Taking an app off needs no more than its name: `tccutil reset`, which has the app ask again the next
time. Letting one in is for the user alone, and so is everything about the location.
"""
from __future__ import annotations

import os
import plistlib
import sqlite3
import subprocess
from pathlib import Path

from ..actions.pc import ActionError
from ..app_icon import BUNDLE
from ..privacy_switches import HIMSELF, THINGS, App, Thing

_CALLED = {"camera": "Camera", "microphone": "Microphone"}
LISTS = (Path("~/Library/Application Support/com.apple.TCC/TCC.db"), Path("/Library/Application Support/com.apple.TCC/TCC.db"))
_ALLOWED = (2, 3)  # 3: only some of it


def bundle_of(app: str) -> str | None:
    """The name macOS knows an app by ("us.zoom.xos"), from where it is."""
    try:
        with (Path(app) / "Contents/Info.plist").open("rb") as f:
            return plistlib.load(f).get("CFBundleIdentifier") or None
    except (OSError, ValueError, plistlib.InvalidFileException):
        return None


def _tccutil(service: str, bundle: str) -> bool:
    try:
        return subprocess.run(["tccutil", "reset", service, bundle], capture_output=True, timeout=20).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


class MacSwitches:
    system = "macOS"
    tells_use = False
    can_allow = False

    def __init__(self, pc, lists=LISTS, reset=_tccutil, mine=None):
        self.pc, self.lists, self.reset = pc, lists, reset
        self.mine = mine or {"com.apple.Terminal", BUNDLE, os.environ.get("__CFBundleIdentifier") or BUNDLE}

    def _rows(self, thing: str) -> list[tuple[str, int]] | None:
        """(app, how it is allowed) for each, or None if macOS won't show the list."""
        found = {}
        for i, file in enumerate(self.lists):
            try:
                db = sqlite3.connect(file.expanduser().as_uri() + "?mode=ro", uri=True, timeout=2)
                try:
                    found.update(db.execute("SELECT client, auth_value FROM access WHERE service = ?", ("kTCCService" + _CALLED[thing],)).fetchall())
                finally:
                    db.close()
            except (OSError, sqlite3.Error):
                if i == 0:  # the user's own, where these two are
                    return None
        return list(found.items())

    def _installed(self) -> dict[str, str]:
        return {b: a["Name"] for a in self.pc.apps() if (b := bundle_of(str(a.get("AppID", ""))))}

    def read(self) -> dict[str, Thing]:
        rows = {t: self._rows(t) for t in _CALLED}
        names = self._installed() if any(rows.values()) else {}
        out = {}
        for t in THINGS:
            apps = [App(HIMSELF if c in self.mine else names.get(c) or Path(c).name.rsplit(".", 1)[-1], (c,), may in _ALLOWED, True, me=c in self.mine) for c, may in rows.get(t) or ()]
            out[t] = Thing(t, True, None, tuple(sorted(apps, key=lambda a: a.name.casefold())), listed=rows.get(t) is not None)
        return out

    def find(self, name: str, match) -> App | None:
        """An app by name when there is no list to look in. match(name, names) gives the one that is meant."""
        apps = {a["Name"]: str(a["AppID"]) for a in self.pc.apps()}
        said = match(name, list(apps))
        bundle = bundle_of(apps[said]) if said else None
        return App(said, (bundle,), True, True, me=bundle in self.mine) if bundle else None

    def set(self, thing: str, keys: tuple[str, ...], on: bool) -> list[list]:
        if on or thing not in _CALLED or not keys or not all(keys):  # with no app named it would be every app, him among them
            raise ActionError(f"Only you can change that on a Mac. It's in System Settings, Privacy and Security, {thing.capitalize() if thing != 'location' else 'Location Services'}.")
        for key in keys:
            if "/" in key or not self.reset(_CALLED[thing], key):
                raise ActionError("macOS wouldn't take that app off the list.")
        left = self._rows(thing)
        if left and any(c in keys and may in _ALLOWED for c, may in left):
            raise ActionError("macOS didn't take that app off the list.")
        return []  # nothing he could put back

    def open_page(self, thing: str):
        from .pc import _PRIVACY

        page = {"camera": "Privacy_Camera", "microphone": "Privacy_Microphone", "location": "Privacy_LocationServices"}[thing]
        self.pc._open(f"x-apple.systempreferences:{_PRIVACY}?{page}")
