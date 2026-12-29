"""Apple's shortcuts command. Only the user can approve a particular name and identifier together."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .. import programs, study_store
from ..actions.pc import ActionError
from ..conversation import unkept
from ..downloads_fs import downloads

CLI = "/usr/bin/shortcuts"
_IDENTIFIED = re.compile(r"(.+) \(([\da-fA-F]{8}(?:-[\da-fA-F]{4}){3}-[\da-fA-F]{12})\)")
_ASK_AGAIN = re.compile(r"send|share|post|publish|mail|message|text|buy|pay|order|purchase|delete|remove|erase|trash|submit|hand.?in", re.I)


@dataclass(frozen=True)
class Shortcut:
    name: str
    id: str


def _call(*args, timeout=8):
    try:
        result = subprocess.run([CLI, *args], stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise ActionError("Shortcuts took too long. It may still be waiting for you on the Mac. I won't try again.") from None
    except OSError:
        raise ActionError("I couldn't open Shortcuts. It needs macOS 12 or later.") from None
    if result.returncode:
        raise ActionError("Shortcuts didn't finish successfully. Check the Shortcuts app for a question or permission.")
    return result.stdout


def _output(path: Path) -> str:
    """Keep a returned file in Downloads without executing it or using any name supplied by the shortcut."""
    if path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1 or not path.stat().st_size:
        return ""
    with path.open("rb") as src:
        head = src.read(16)
        suffix = next((ext for magic, ext in ((b"\x89PNG", ".png"), (b"\xff\xd8\xff", ".jpg"), (b"%PDF-", ".pdf")) if head.startswith(magic)), ".bin")
        src.seek(0)
        if suffix == ".bin" and path.stat().st_size <= 4096:
            try:
                return " It returned " + unkept(src.read().decode("utf-8"))
            except UnicodeError:
                src.seek(0)
        with tempfile.NamedTemporaryFile(dir=downloads(), prefix="Shortcut-", suffix=suffix, delete=False) as out:
            shutil.copyfileobj(src, out)
            return f" I saved the result in Downloads as {Path(out.name).name}."


def run(item: Shortcut, value: str = "", *, focus=False) -> str:
    try:
        with tempfile.TemporaryDirectory() as tmp:
            source, result = Path(tmp) / "input.txt", Path(tmp) / "output"
            options = []
            if value:
                source.write_text(value, encoding="utf-8")
                options += ["--input-path", str(source)]
            options += ["--output-path", str(result)]
            # Swift ArgumentParser treats a leading dash as an option, even inside a single argument.
            args = [*options, "--", item.name] if item.name.startswith("-") else [item.name, *options]
            _call("run", *args, timeout=10 if focus else 90)
            return "" if focus else f"Finished {unkept(item.name)}." + _output(result)
    except OSError:
        raise ActionError("I couldn't handle the shortcut's files. Check Shortcuts before trying again.") from None


class Shortcuts:
    def __init__(self, workspace: Path):
        self.file = workspace / ".jarvis_shortcuts.json"

    def _read(self):
        try:
            if self.file.is_symlink():
                raise OSError
            raw = self.file.read_bytes()
            data = json.loads(raw)
        except FileNotFoundError:
            return None, {}
        except (ValueError, OSError):
            raise ActionError("I couldn't read your shortcut permissions.") from None
        if not isinstance(data, dict) or not all(isinstance(v, str) for v in data.values()):
            raise ActionError("I couldn't read your shortcut permissions.")
        return raw, data

    def approvals(self) -> dict:
        return self._read()[1]

    def _save(self, original, saved):
        try:
            study_store.save(self.file, original, saved)
        except OSError:
            raise ActionError("I couldn't save your shortcut permissions.") from None

    def drop(self, ids):
        original, saved = self._read()
        if ids:
            self._save(original, {k: v for k, v in saved.items() if k not in ids})

    def listing(self) -> str:
        names = _call("list").decode("utf-8", "replace").splitlines()
        if not names:
            return "There are no shortcuts on this Mac."
        text = ", ".join(names)
        return "Your shortcuts are " + unkept(text[:4000]) + ("… See Shortcuts for the rest." if len(text) > 4000 else ".")

    def items(self) -> list[Shortcut]:
        rows = _call("list", "--show-identifiers").decode("utf-8", "replace").splitlines()
        out = []
        for row in rows:
            match = _IDENTIFIED.fullmatch(row)
            if not match or len(match[1]) > 500 or "�" in match[1]:
                raise ActionError("I couldn't check the shortcut identifiers, so I haven't run anything.")
            out.append(Shortcut(match[1], match[2]))
        return out

    def find(self, name: str) -> list[Shortcut]:
        key = programs.joined(name)
        if not key or len(name) > 500:
            return []
        items = self.items()
        exact = [s for s in items if programs.joined(s.name) == key]
        return exact or [s for s in items if len(key) >= 3 and programs.joined(s.name).startswith(key)]

    def approved(self, item: Shortcut) -> bool:
        return self.approvals().get(item.id) == item.name and not _ASK_AGAIN.search(item.name)

    def checked(self, item: Shortcut, value="", *, agreed=False, focus=False) -> str:
        # A yes may come much later. A new shortcut with the old name must never inherit it.
        same = [s for s in self.items() if s.name.casefold() == item.name.casefold()]
        if same != [item]:
            raise ActionError("The shortcut changed or another has the same name. Check it in Shortcuts and ask again.")
        if agreed:
            original, saved = self._read()
            self._save(original, {**saved, item.id: item.name})
        elif not self.approved(item):
            raise ActionError("That shortcut needs your permission first.")
        return run(item, value, focus=focus)

    def request(self, item, ask, value="", *, focus=False, finished, exact=True):
        def start(agreed=False):
            result = self.checked(item, value, agreed=agreed, focus=focus)
            return finished(result)

        if exact and self.approved(item) and (focus or not value):
            return start()
        link = " with the current link" if value and not focus else ""
        remember = "Check what it does first." if _ASK_AGAIN.search(item.name) else (
            "I'll remember this shortcut. Only approve it if it asks before sending, buying, deleting or submitting.")
        return ask(f"{remember} Run “{unkept(item.name)}”{link}?", lambda: start(True))
