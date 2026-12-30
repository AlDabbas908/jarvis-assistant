"""The Syncthing on this computer, as far as Jarvis needs it: one private folder of his, between two computers.

It is asked through its own local web address, with the key from its own settings file. Nothing here touches the
folders the user already has in it. What the folder is for is in shared.py.
"""
from __future__ import annotations

import json
import os
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

OURS = "jarvis-memory-"  # how the ids of his folders start
SECONDS = 4


class NoSyncthing(RuntimeError):
    """Speakable: why it can't be used."""


def settings_file() -> Path | None:
    home = Path.home()
    if sys.platform == "darwin":
        places = [home / "Library/Application Support/Syncthing"]
    elif os.name == "nt":
        places = [Path(os.environ.get("LOCALAPPDATA") or home / "AppData/Local") / "Syncthing"]
    else:
        places = [home / ".local/state/syncthing", home / ".config/syncthing"]
    return next((p / "config.xml" for p in places if (p / "config.xml").is_file()), None)


class Syncthing:
    def __init__(self, file: Path | None = None):
        file = file or settings_file()
        if not file:
            raise NoSyncthing("I can't find Syncthing on this computer, and that's what carries my memory across.")
        try:
            gui = ET.parse(file).getroot().find("gui")
            address, self._key = (gui.findtext("address") or "").strip(), (gui.findtext("apikey") or "").strip()
        except (OSError, ET.ParseError, AttributeError) as e:
            raise NoSyncthing("I couldn't read Syncthing's settings.") from e
        host, _, port = address.rpartition(":")
        if not port.isdigit() or not self._key:
            raise NoSyncthing("Syncthing's own page is switched off, and I need it to set this up.")
        self._url = f"http{'s' if gui.get('tls') == 'true' else ''}://{'127.0.0.1' if host in ('', '0.0.0.0', '[::]', 'localhost') else host}:{port}"
        # Its certificate is one it made for itself. That is only let pass on this computer.
        here = host in ("", "0.0.0.0", "[::]", "localhost", "[::1]") or host.startswith("127.")
        handlers = [urllib.request.ProxyHandler({})]
        if self._url.startswith("https") and here:
            handlers.append(urllib.request.HTTPSHandler(context=ssl._create_unverified_context()))
        self._open = urllib.request.build_opener(*handlers).open

    def _ask(self, path: str, method: str = "GET", body=None):
        r = urllib.request.Request(f"{self._url}/rest/{path}", method=method, data=None if body is None else json.dumps(body).encode(),
                                   headers={"X-API-Key": self._key, "Content-Type": "application/json"})
        try:
            with self._open(r, timeout=SECONDS) as answer:
                raw = answer.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            raise NoSyncthing(f"Syncthing said no to that ({e.code}).") from e
        except OSError as e:
            raise NoSyncthing("Syncthing isn't running on this computer. Start it, then ask me again.") from e
        try:
            return json.loads(raw) if raw.strip() else {}
        except ValueError as e:
            raise NoSyncthing("Syncthing gave me an answer I couldn't read.") from e

    def me(self) -> str:
        return self._ask("system/status")["myID"]

    def others(self) -> list[dict]:
        """The other computers it knows: {id, name, connected}, the connected ones first."""
        me = self.me()
        on = (self._ask("system/connections") or {}).get("connections") or {}
        found = [{"id": d["deviceID"], "name": d.get("name") or d["deviceID"][:7], "connected": bool((on.get(d["deviceID"]) or {}).get("connected"))}
                 for d in self._ask("config/devices") or [] if d["deviceID"] != me]
        return sorted(found, key=lambda d: (not d["connected"], d["name"].lower()))

    def offered(self) -> list[dict]:
        """Folders of his that another computer wants to share with this one: {folder, id, name}."""
        names = {d["id"]: d["name"] for d in self.others()}
        return [{"folder": folder, "id": by, "name": names[by]} for folder, d in (self._ask("cluster/pending/folders") or {}).items()
                if folder.startswith(OURS) for by in d.get("offeredBy") or {} if by in names]

    def share(self, folder: str, path: Path, other: str):
        """Make a folder that is kept the same on this computer and that one, and on no other."""
        base = self._ask("config/defaults/folder") or {}
        self._ask("config/folders", "POST", {
            **base, "id": folder, "label": "Jarvis's memory (private)", "path": str(path), "type": "sendreceive", "paused": False,
            "devices": [{"deviceID": self.me()}, {"deviceID": other}], "fsWatcherEnabled": True, "fsWatcherDelayS": 1, "rescanIntervalS": 60,
            "versioning": {"type": ""}})  # no old copies: what is forgotten is to be gone

    def with_whom(self, folder: str) -> list[str] | None:
        """The ids of the other computers a folder is shared with. None if there is no such folder."""
        there = self._ask(f"config/folders/{urllib.parse.quote(folder)}")
        if there is None:
            return None
        me = self.me()
        return [d["deviceID"] for d in there.get("devices") or [] if d["deviceID"] != me]

    def common(self, other: str) -> dict[str, str]:
        """Existing user folders shared with this device. Only the id is common to the two paths."""
        return {f["id"]: f["path"] for f in self._ask("config/folders") or []
                if not f["id"].startswith(OURS) and not f.get("paused") and f.get("type") == "sendreceive"
                and any(d["deviceID"] == other for d in f.get("devices") or [])}

    def scan(self, folder: str):
        """Something in the folder has just changed: pass it on now, rather than when that is noticed."""
        self._ask(f"db/scan?folder={urllib.parse.quote(folder)}", "POST")

    def drop(self, folder: str):
        """Stop sharing a folder. The files stay where they are."""
        self._ask(f"config/folders/{urllib.parse.quote(folder)}", "DELETE")
