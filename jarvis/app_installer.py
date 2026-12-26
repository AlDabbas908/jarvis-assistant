"""Installing and updating programs through winget on Windows and Homebrew on a Mac. Nothing here speaks or asks: app_manager.py does.

    from jarvis.app_installer import App, Installer
    apps = Installer(catalogue)
    apps.installed()                 # every app here, with its official id where it has one
    apps.updates()                   # what there is a newer version of
    apps.install(App("OBSProject.OBSStudio", "winget"))    # waits until it is done

winget and Homebrew take the file from the maker's own address and check it against the list before it is run. What keeps that check off is never passed on.
One thing at a time: two setups at once get in each other's way, so a second call waits for the first.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from .actions.pc import ActionError
from .app_catalogue import STORE_ID, App, Catalogue, as_installed, valid
from .mac import IS_MAC

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
LONGEST = 45 * 60   # for one app. After that he stops waiting for it, and leaves it be
LISTING = 120
_ONE = threading.Lock()

DONE = "done"          # it is there now, or up to date
RESTART = "restart"    # so it is, once the computer has been restarted
THERE = "there"        # there was nothing to do
STOPPED = "stopped"    # before anything was put on the computer
FAILED = "failed"      # why says it

_OLD_WINGET = "the winget on this PC is too old. Update “App Installer” in the Microsoft Store first"
_THERE = {0x8A15002B, 0x8A15004F, 0x8A150061, 0x8A15010D, 0x8A15010E}
_RESTART = {0x8A150109, 0x8A15010B}
WHY = {
    0x8A150002: _OLD_WINGET, 0x8A150007: _OLD_WINGET,
    0x8A150008: "the download failed", 0x8A15002E: "the download came in damaged",
    0x8A150010: "there is no version of it for this PC", 0x8A150113: "it doesn't run on this PC",
    0x8A150011: "the file didn't match what the list says it should be, so it wasn't run", 0x8A15002D: "the file failed a security check, so it wasn't run",
    0x8A150014: "it isn't in the list any more", 0x8A150017: "it isn't in the list any more",
    0x8A150019: "it needs an administrator", 0x8A15001B: "the Microsoft Store is blocked on this PC", 0x8A15001C: "the Microsoft Store is blocked on this PC", 0x8A15001E: "the Microsoft Store wouldn't install it",
    0x8A15003A: "this PC's rules don't allow it", 0x8A15010F: "this PC's rules don't allow it",
    0x8A150045: "I couldn't reach the list of apps", 0x8A15004B: "I couldn't reach the list of apps",
    0x8A150050: "I can't tell which version is here", 0x8A150101: "it is open. Close it and ask me again", 0x8A150103: "it is open. Close it and ask me again", 0x8A150111: "another program is using it",
    0x8A150102: "another program is being installed just now", 0x8A150104: "something it needs is missing", 0x8A150110: "something it needs couldn't be installed",
    0x8A150105: "the disk is full", 0x8A150106: "there isn't enough memory free", 0x8A150107: "there is no internet",
    0x8A15010A: "the PC has to be restarted first", 0x8A15010C: "the setup was cancelled, or Windows wasn't given permission",
    0x8A150114: "it can't be updated over the old version",
}
_PASSWORD = "it needs your Mac's password, which I don't type. In Terminal, run: brew {verb} --cask {id}"


@dataclass(frozen=True)
class Result:
    app: App
    status: str
    why: str = ""   # finishes "I couldn't install it: "

    @property
    def ok(self) -> bool:
        return self.status in (DONE, RESTART, THERE)


@dataclass(frozen=True)
class Update:
    app: App              # .version is the one that is here
    to: str
    by_itself: bool = False  # it is kept up to date by its own updater, so winget only does it when it is named


@dataclass
class _Ran:
    code: int | None = None       # None: it was stopped or took too long
    lines: list[str] = field(default_factory=list)
    stopped: bool = False


def _lines(text: str) -> list[str]:
    return [s for line in re.split(r"[\r\n]+", re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", text)) if (s := line.strip())]


def _run(command: list[str], stop: threading.Event | None = None, timeout: float = LISTING, env: dict | None = None) -> _Ran:
    """Run it to its end, without a window. stop ends it only while a file is being fetched: a setup that has begun is left to finish."""
    ran, heard = _Ran(), threading.Lock()
    p = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", errors="replace", bufsize=1, creationflags=NO_WINDOW, env=env)

    def listen():
        for line in p.stdout:
            with heard:
                ran.lines += _lines(line)

    listener = threading.Thread(target=listen, name="installer output", daemon=True)
    listener.start()
    until = time.monotonic() + timeout
    while p.poll() is None:
        if stop is not None and stop.is_set():
            with heard:
                fetching = bool(ran.lines) and "://" in ran.lines[-1]  # both print the address first, and then something else once they have the file
            if fetching:
                p.kill()
                ran.stopped = True
                break
        if time.monotonic() > until:
            if timeout <= LISTING:
                p.kill()  # it only looks something up
            return ran
        time.sleep(.05)
    p.wait(10)
    listener.join(2)
    ran.code = None if ran.stopped else p.returncode & 0xFFFFFFFF
    return ran


class Installer:
    def __init__(self, catalogue: Catalogue, run=_run, mac: bool | None = None, tool: str | None = None):
        self.catalogue, self.run = catalogue, run
        self.mac = catalogue.mac if mac is None else mac
        self._tool = tool

    # ---------- the program that does it ----------
    def tool(self) -> str:
        if self._tool:
            return self._tool
        if self.mac:
            there = next((p for p in ("/opt/homebrew/bin/brew", "/usr/local/bin/brew") if Path(p).exists()), None)
            if not there:
                raise ActionError("I need Homebrew for that, and it isn't on this Mac. You can get it from brew.sh.")
        else:
            usual = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft/WindowsApps/winget.exe"
            there = shutil.which("winget") or (str(usual) if os.path.lexists(usual) else None)
            if not there:
                raise ActionError("I need winget for that, and it isn't on this PC. Get “App Installer” from the Microsoft Store and ask me again.")
        self._tool = there
        return there

    def _go(self, *args: str, stop=None, timeout: float = LISTING) -> _Ran:
        env = {**os.environ, "HOMEBREW_NO_ENV_HINTS": "1", "HOMEBREW_NO_ASK": "1", "NONINTERACTIVE": "1", "HOMEBREW_NO_COLOR": "1"} if self.mac else None
        try:
            return self.run([self.tool(), *args], stop=stop, timeout=timeout, env=env)
        except OSError as e:
            raise ActionError(f"I couldn't start {'Homebrew' if self.mac else 'winget'}.") from e

    def _look(self, *args: str, fine=(0,)) -> list[str]:
        ran = self._go(*args)
        if ran.code not in fine:
            raise ActionError(f"{'Homebrew' if self.mac else 'winget'} couldn't tell me which apps are here" + (f": {WHY[ran.code]}." if ran.code in WHY else "."))
        return ran.lines

    # ---------- what is here ----------
    def installed(self) -> list[App]:
        """Every app that is here, by name. One that neither list has gets an id of ""."""
        found = self._on_mac() if self.mac else self._on_windows()
        once: dict[tuple, App] = {}
        for a in found:
            once.setdefault((a.id or a.name.casefold()), a)
        return sorted(once.values(), key=lambda a: a.name.casefold())

    def _on_windows(self) -> list[App]:
        known, found = self.catalogue.by_id(), []
        for line in self._look("list", "--accept-source-agreements", "--disable-interactivity"):
            if row := _row(line, known):
                app, before, after = row
                found.append(as_installed(app, _version(after)))
            elif m := re.search(r"\s(ARP|MSIX)\\(\S+)", line):
                name = line[:m.start()].strip()
                if name and not (m[1] == "MSIX" and re.match(r"(?:Microsoft|Windows|NcsiUwp|c5e2524a|E2A4F912|1527c705)", m[2])):  # a part of Windows, not something anyone installed
                    found.append(App("", "", name.rstrip("… ")))
        return found

    def _on_mac(self) -> list[App]:
        from .mac.pc import installed as bundles

        known = self.catalogue.by_id()
        found, there = [], set()
        for line in self._look("list", "--cask", "--versions"):
            token, _, version = line.partition(" ")
            if token in known:
                found.append(as_installed(known[token], version.split(",")[0]))
        by_bundle = self.catalogue.by_bundle()
        ours = {b for b, a in by_bundle.items() if any(a.id == f.id for f in found)}
        for a in bundles():
            path = Path(a["AppID"])
            if path.name.casefold() in ours | there or path.as_posix().startswith("/System/"):
                continue
            there.add(path.name.casefold())
            app = by_bundle.get(path.name.casefold())
            found.append(as_installed(app, "") if app else App("", "", a["Name"]))
        return found

    def updates(self) -> list[Update]:
        """What winget or Homebrew has a newer version of. An app that Homebrew didn't put there isn't in it: that one sees to itself."""
        known = self.catalogue.by_id()
        if self.mac:
            import json

            text = "\n".join(self._look("outdated", "--cask", "--json=v2", fine=(0, 1)))
            try:
                casks = json.loads(text[text.index("{"):text.rindex("}") + 1])["casks"]
                return [Update(as_installed(known[c["name"]], ", ".join(c.get("installed_versions") or []).split(",")[0]), str(c["current_version"]).split(",")[0])
                        for c in casks if c["name"] in known and not c.get("pinned")]
            except (ValueError, KeyError, TypeError, AttributeError) as e:
                raise ActionError("I couldn't make out what Homebrew said about updates.") from e
        found, tables = {}, 0
        for line in self._look("upgrade", "--source", "winget", "--accept-source-agreements", "--disable-interactivity", fine=(0, 0x8A15002B, 0x8A150014)):
            if re.fullmatch(r"[-─]{10,}", line):
                tables += 1  # the second is of those that have to be named
            elif row := _row(line, known):
                app, _, after = row
                after = after[:-1] if after and after[-1] == "winget" else after
                if len(after) > 1:
                    found.setdefault(app.id, Update(as_installed(app, _version(after[:-1])), after[-1], tables > 1))
        return list(found.values())

    # ---------- putting it there ----------
    def install(self, app: App, stop: threading.Event | None = None) -> Result:
        """Blocks until it is there. One that is here already is left as it is, whatever its version."""
        if self.mac:
            if app.password:
                return Result(app, FAILED, _PASSWORD.format(verb="install", id=app.id))
            return self._change(app, stop, "install", "--cask", app.id)
        return self._change(app, stop, "install", "--no-upgrade", *_exactly(app), "--accept-package-agreements")

    def update(self, app: App, stop: threading.Event | None = None) -> Result:
        if self.mac:
            return self._change(app, stop, "upgrade", "--cask", app.id)
        return self._change(app, stop, "upgrade", *_exactly(app), "--accept-package-agreements")

    def _change(self, app: App, stop, *args: str) -> Result:
        if not valid(app) or (app.source == "brew") != self.mac:
            return Result(app, FAILED, "I have no official source for it here")
        while not _ONE.acquire(timeout=.2):
            if stop is not None and stop.is_set():
                return Result(app, STOPPED)
        try:
            if stop is not None and stop.is_set():
                return Result(app, STOPPED)
            ran = self._go(*args, stop=stop, timeout=LONGEST)
        finally:
            _ONE.release()
        if ran.stopped:
            return Result(app, STOPPED)
        if ran.code is None:
            return Result(app, FAILED, "its setup was still busy after 45 minutes, so I stopped waiting for it")
        return self._brew_came_to(app, args[0], ran) if self.mac else _winget_came_to(app, ran)

    def _brew_came_to(self, app: App, verb: str, ran: _Ran) -> Result:
        said = "\n".join(ran.lines)
        if ran.code == 0:
            return Result(app, THERE if re.search(r"already installed|not upgrading|is up to date", said, re.I) and "successfully" not in said else DONE)
        if re.search(r"^sudo:|a password is required|terminal is required", said, re.M):
            return Result(app, FAILED, _PASSWORD.format(verb=verb, id=app.id))
        if re.search(r"already an App at", said):
            return Result(app, THERE)
        why = ("the file didn't match what the list says it should be, so it wasn't used" if re.search(r"SHA-?256 mismatch|checksum", said, re.I) else
               "the download failed" if re.search(r"Download failed|curl: \(", said) else
               "it needs a newer macOS" if re.search(r"requires? macOS|macOS .* or (?:newer|later)", said) else
               "Homebrew didn't put it here, so it updates itself" if re.search(r"is not installed", said) else "Homebrew gave up on it")
        return Result(app, FAILED, why)


def _exactly(app: App) -> tuple[str, ...]:
    return ("--id", app.id, "--exact", "--source", app.source, "--silent", "--accept-source-agreements", "--disable-interactivity")


def _winget_came_to(app: App, ran: _Ran) -> Result:
    if ran.code == 0:
        return Result(app, DONE)
    if ran.code in _RESTART:
        return Result(app, RESTART)
    if ran.code in _THERE:
        return Result(app, THERE)
    return Result(app, FAILED, WHY.get(ran.code, f"its setup gave up (code 0x{ran.code:08X})"))


def _row(line: str, known: dict[str, App]) -> tuple[App, str, list[str]] | None:
    """An app in one of winget's tables, what stands before its id and what after. The headings are in the PC's own language and the columns shift, so it
    goes by the id, which is one from the list."""
    parts = line.split()
    for i in range(len(parts) - 1, 0, -1):
        word = parts[i]
        app = known.get(word)
        if not app and word.endswith("…") and "." in word:  # an older winget cuts its columns short
            near = [k for k in known if k.startswith(word[:-1])]
            near = near if len(near) == 1 else [k for k in near if known[k].name.casefold() == " ".join(parts[:i]).casefold()]
            app = known[near[0]] if len(near) == 1 else None
        if not app and STORE_ID.fullmatch(word) and any(c.isdigit() for c in word):
            app = App(word, "msstore", " ".join(parts[:i]).rstrip("… "))
        if app:
            return app, " ".join(parts[:i]), re.findall(r"\S+(?: \([^)]*\))*", " ".join(parts[i + 1:]))  # "7.2.5 (51704)" is one version
    return None


def _version(after: list[str]) -> str:
    """ "< 2.36.0" and "2.36.0" are both 2.36.0. "" when winget doesn't know."""
    return next((w for w in after if re.match(r"v?\d", w)), "")
