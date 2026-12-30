"""Doing things on a Mac: open apps and sites, type, press keys, volume, media. The same methods as WindowsPC."""
from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path

from .. import my_games
from ..actions import apps as names
from ..actions.pc import EXE_NAMES, ActionError, WindowsPC, pick_window
from . import TERMINAL, ask_to_allow, native, osa

FOLDERS = (Path("/Applications"), Path.home() / "Applications", Path("/System/Applications"), Path("/System/Library/CoreServices/Applications"))
FINDER = Path("/System/Library/CoreServices/Finder.app")

# What the Windows name of something is called here.
ALIASES = {
    "file explorer": "Finder", "explorer": "Finder", "files": "Finder", "my files": "Finder", "notepad": "TextEdit",
    "task manager": "Activity Monitor", "settings": "System Settings", "control panel": "System Settings", "system preferences": "System Settings",
    "command prompt": "Terminal", "cmd": "Terminal", "powershell": "Terminal", "snipping tool": "Screenshot", "store": "App Store",
    "microsoft store": "App Store", "camera": "Photo Booth", "wordpad": "TextEdit",
}
_PLACES = {
    "shell:Downloads": "~/Downloads", "shell:Personal": "~/Documents", "shell:Desktop": "~/Desktop", "shell:My Pictures": "~/Pictures",
    "shell:My Music": "~/Music", "shell:My Video": "~/Movies", "shell:RecycleBinFolder": "~/.Trash", "shell:MyComputerFolder": "/",
    "shell:Profile": "~", "shell:Screenshots": "~/Desktop",
}
_PRIVACY = "com.apple.settings.PrivacySecurity.extension"
_PANES = {
    "network-wifi": "com.apple.wifi-settings-extension", "network": "com.apple.Network-Settings.extension", "bluetooth": "com.apple.BluetoothSettings",
    "display": "com.apple.Displays-Settings.extension", "sound": "com.apple.Sound-Settings.extension",
    "windowsupdate": "com.apple.Software-Update-Settings.extension", "batterysaver": "com.apple.Battery-Settings.extension",
    "powersleep": "com.apple.Battery-Settings.extension", "notifications": "com.apple.Notifications-Settings.extension", "privacy": _PRIVACY,
    "storagesense": "com.apple.settings.Storage", "mousetouchpad": "com.apple.Trackpad-Settings.extension",
    "typing": "com.apple.Keyboard-Settings.extension", "personalization-background": "com.apple.Wallpaper-Settings.extension",
    "personalization": "com.apple.Appearance-Settings.extension", "defaultapps": "com.apple.Desktop-Settings.extension",
    "yourinfo": "com.apple.systempreferences.AppleIDSettings", "dateandtime": "com.apple.Date-Time-Settings.extension",
    "regionlanguage": "com.apple.Localization-Settings.extension", "printers": "com.apple.Print-Scan-Settings.extension",
    "privacy-webcam": _PRIVACY + "?Privacy_Camera", "privacy-microphone": _PRIVACY + "?Privacy_Microphone",
}

_SPELT = {"control": "ctrl", "windows": "win", "command": "cmd", "option": "alt", "opt": "alt", "return": "enter", "escape": "esc",
          "del": "delete", "page up": "pageup", "page down": "pagedown", "print screen": "printscreen", "spacebar": "space"}
# Shortcuts that aren't just Ctrl read as Command.
_SAME_AS = {frozenset(k.split("+")): v.split("+") for k, v in {
    "ctrl+insert": "cmd+c", "shift+insert": "cmd+v", "ctrl+y": "cmd+shift+z", "ctrl+h": "cmd+y", "ctrl+j": "cmd+shift+j", "f5": "cmd+r",
    "ctrl+f5": "cmd+shift+r", "f11": "ctrl+cmd+f", "f2": "enter", "alt+left": "cmd+[", "alt+right": "cmd+]", "alt+f4": "cmd+q", "ctrl+f4": "cmd+w",
    "alt+tab": "cmd+tab", "alt+enter": "cmd+i", "ctrl+home": "cmd+up", "ctrl+end": "cmd+down", "ctrl+left": "alt+left", "ctrl+right": "alt+right",
    "ctrl+shift+left": "alt+shift+left", "ctrl+shift+right": "alt+shift+right", "ctrl+backspace": "alt+backspace", "ctrl+delete": "alt+delete",
    "ctrl+tab": "ctrl+tab", "ctrl+shift+tab": "ctrl+shift+tab", "ctrl+space": "ctrl+space", "ctrl+shift+esc": "cmd+alt+esc",
    "ctrl+alt+delete": "cmd+alt+esc", "printscreen": "cmd+shift+3", "win+printscreen": "cmd+shift+3", "win+shift+s": "cmd+shift+4",
    "win+tab": "ctrl+up", "win+e": "cmd+alt+space", "win": "cmd+space", "win+l": "ctrl+cmd+q", "win+v": "cmd+space",
}.items()}
_ORDER = ("ctrl", "alt", "shift", "cmd")
_LEAVES = ({"cmd", "shift", "q"}, {"cmd", "alt", "shift", "q"})  # signs the user out


def mac_keys(combo: str) -> list[str]:
    """ "ctrl+shift+s" -> ["shift", "cmd", "s"]. A Mac's own shortcuts ("cmd+space", "ctrl+cmd+f") stay as they are."""
    said = combo.lower().strip()
    parts = [p for p in re.split(r"\s*\+\s*|\s+(?:and\s+)?", said) if p]
    keys, i = [], 0
    while i < len(parts):
        two = " ".join(parts[i:i + 2])
        if two in _SPELT and i + 1 < len(parts):
            keys.append(_SPELT[two]); i += 2
        else:
            keys.append(_SPELT.get(parts[i], parts[i])); i += 1
    known = _SAME_AS.get(frozenset(keys))
    if known:
        return known
    if "cmd" not in keys:
        keys = ["cmd" if k in ("ctrl", "win") else k for k in keys]
    keys = ["cmd" if k == "win" else k for k in keys]
    if wrong := next((k for k in keys if k not in native.KEYS and k not in native.MODIFIERS), None):
        raise ActionError(f"I don't know the key {wrong}.")
    if set(keys) in _LEAVES:
        raise ActionError("That would sign you out, so I haven't pressed it.")
    keys = list(dict.fromkeys(keys))
    return sorted((k for k in keys if k in _ORDER), key=_ORDER.index) + [k for k in keys if k not in _ORDER]


def installed(folders=FOLDERS) -> list[dict]:
    """Every app, as {"Name", "AppID"}, where the AppID is its path."""
    found: dict[str, str] = {}
    for folder in folders:
        try:
            inside = sorted(folder.iterdir())
        except OSError:
            continue
        for p in inside:
            if p.suffix == ".app":
                found.setdefault(p.stem, str(p))
            elif not p.name.startswith(".") and p.is_dir():  # Utilities, and folders like "Microsoft Office"
                try:
                    for q in p.glob("*.app"):
                        found.setdefault(q.stem, str(q))
                except OSError:
                    continue
    if FINDER.exists():
        found.setdefault("Finder", str(FINDER))
    return [{"Name": n, "AppID": p} for n, p in found.items()]


def _hosting(pid: int) -> bool:
    """Whether that is the app Jarvis is running in (Terminal), or Jarvis himself."""
    import psutil

    try:
        return pid == os.getpid() or pid in {p.pid for p in psutil.Process().parents()}
    except psutil.Error:
        return False


def own_window(w: dict) -> bool:
    """Jarvis.app, its non-activating panel and the Terminal window with Jarvis in it."""
    if w.get("app") == "Jarvis" or w.get("title") == "Jarvis Quick Ask":
        return True
    return "jarvis" in (w["title"] or "jarvis").lower() and _hosting(w["pid"])


class MacPC(WindowsPC):
    def __init__(self, cache_file: Path | None = None, profiles=None):
        super().__init__(cache_file, profiles)
        self._load_cached_apps()
        threading.Thread(target=self.refresh_apps, daemon=True).start()

    def _need_windows(self):
        """Nothing to check: this is the Mac's own."""

    def _powershell(self, script: str, timeout: float = 15) -> str:
        raise ActionError("I can't do that on a Mac yet.")

    # ---------- apps ----------
    def refresh_apps(self) -> list[dict]:
        with self._apps_lock:
            self._apps = my_games.with_games(installed())
            if self.cache_file:
                try:
                    self.cache_file.parent.mkdir(parents=True, exist_ok=True)
                    self.cache_file.write_text(json.dumps(self._apps), encoding="utf-8")
                except OSError:
                    pass
            return self._apps

    def _listed(self) -> list[dict]:
        return self.apps()

    def _resolve(self, what: str):
        q = names._norm(what)
        found = super()._resolve(ALIASES.get(q, what))
        if found and found[0] == "builtin":  # a part of Windows
            found = None
        if not found and q == "outlook":  # not installed: it is a website too
            found = super()._resolve("outlook web")
        return found

    def _open(self, *args: str):
        try:
            p = subprocess.run(["open", *args], capture_output=True, text=True, timeout=20)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise ActionError("macOS wouldn't open that.") from e
        if p.returncode:
            print(f"[mac] {p.stderr.strip()}")
            raise ActionError("macOS wouldn't open that.")

    def _start(self, target: str):
        """An app, file, folder or address, or one of Windows' own names for a folder or a page of its settings."""
        if target.startswith("ms-settings:"):
            pane = _PANES.get(target.partition(":")[2])
            return self._open(*([f"x-apple.systempreferences:{pane}"] if pane else ["-a", "System Settings"]))
        if target in _PLACES:
            place = _PLACES[target]
            if target == "shell:Screenshots":
                place = str(screenshots())
            return self._open(str(Path(place).expanduser()))
        self._open(target)

    def open(self, what: str) -> str:
        found = self._found(what)
        if found and found[0] in ("app", "folder"):
            self._start(found[2])
            return found[1]
        return super().open(what)

    # ---------- windows ----------
    def windows(self) -> list[tuple[int, str, str]]:
        return [(w["id"], w["title"] or w["app"], native.exe_of(w["app"])) for w in native.on_screen() if not own_window(w)]

    def switch_to(self, title: str) -> bool:
        from ..actions.profiles import open_in

        if (mine := self.profiles.match(title)):
            open_in(*mine)
            return True
        q = names._norm(title)
        here = native.on_screen()
        window = pick_window(ALIASES.get(q, title), [(w["id"], w["title"] or w["app"], native.exe_of(w["app"])) for w in here])
        w = next((w for w in here if w["id"] == window), None)
        if w and w["app"].lower() not in (q, names._norm(names.APP_ALIASES.get(q, q))) and native.may_control():
            self.bring(w)  # one window of several, by its title
            return True
        app = self._running(title)
        if app or w:
            self._open(app[0][2] if app and app[0][2] else "-a", *([] if app and app[0][2] else [w["app"]]))
            return True
        return False

    def bring(self, w: dict):
        """Give a window from native.on_screen the keyboard."""
        window = native.ax_windows(w["pid"]).get(w["id"])
        if window is None:
            raise ActionError("macOS won't let me at that window.")
        native.raise_window(window, w["pid"])

    def close_front(self) -> str:
        from ..actions.windows import BROWSERS, HIS_APP, is_display

        w = next(iter(native.on_screen()), None)
        if not w or own_window(w) or native.exe_of(w["app"]) in BROWSERS | {HIS_APP} and is_display(w["title"]):
            return ""
        window = native.ax_windows(w["pid"]).get(w["id"])
        if window is None or not native.press_close(window):
            raise ActionError("That window won't let me close it.")
        return w["title"] or w["app"]

    def front_title(self) -> str:
        return next((w["title"] for w in native.on_screen()), "")

    def _running(self, name: str) -> list[tuple[int, str, str]]:
        want = names._norm(names.APP_ALIASES.get(names._norm(name), name))
        want = names._norm(ALIASES.get(names._norm(name), want))
        exe = EXE_NAMES.get(want, want).replace(" ", "") + ".exe"
        apps = [a for a in native.running_apps() if not _hosting(a[0])]
        for fits in (lambda n: names._norm(n) == want, lambda n: native.exe_of(n) == exe, lambda n: len(want) >= 4 and names._norm(n).startswith(want + " "),
                     lambda n: names._norm(n) == f"microsoft {want}"):
            if (found := [a for a in apps if fits(a[1]) or a[2] and fits(Path(a[2]).stem)]):  # a[1] is in the Mac's own language
                return found
        return []

    def running(self, name: str) -> list[str]:
        """The names of the running apps the user means. Jarvis's own Chrome isn't one."""
        found = self._running(name)
        if self.own_chrome and self.own_chrome.chrome and found and found[0][1] == Path(self.own_chrome.chrome).name:
            theirs = {p.pid for p in self.own_chrome.others()}
            found = [a for a in found if a[0] in theirs]
        return [a[1] for a in found]

    def close(self, name: str) -> list[str]:
        """Ask the app to quit, so it can still offer to save."""
        wanted = [n for n in self.running(name) if n != "Finder"]
        if not wanted:
            raise ActionError(f"{name} doesn't seem to be running.")
        theirs = {p.pid for p in self.own_chrome.others()} if self.own_chrome and self.own_chrome.chrome else set()
        chrome = Path(self.own_chrome.chrome).name if theirs else None
        for pid, app, _ in self._running(name):
            if app in wanted and (app != chrome or pid in theirs):
                native.quit_app(pid)
        return wanted

    # ---------- keyboard ----------
    def type_text(self, text: str):
        from ..quick_ask import keys_back
        keys_back()
        native.type_text(text)

    def press(self, combo: str):
        from ..quick_ask import keys_back
        keys_back()
        native.press(mac_keys(combo))

    def tap(self, key: str, times: int = 1):
        if key.startswith("volume_"):
            return self.volume(key.removeprefix("volume_"), 2 * times)
        for _ in range(max(1, times)):
            if key.startswith("media_"):
                native.media_key(key.removeprefix("media_"))
            else:
                self.press(key)
            time.sleep(0.02)

    # ---------- system ----------
    def volume(self, how: str, amount: int = 0):
        if how in ("mute", "unmute"):
            return self.set_mute(how == "mute")
        if how not in ("up", "down", "set"):
            raise ActionError(f"I can't turn the volume {how}.")
        now = osa("output volume of (get volume settings)")
        if not now.isdigit():  # "missing value": a monitor or dock with a knob of its own
            raise ActionError("What the sound is coming out of has its own volume, so I can't turn it from here.")
        level = {"up": int(now) + (amount or 10), "down": int(now) - (amount or 10), "set": amount}[how]
        osa(f"set volume output volume {max(0, min(100, int(level)))}" + (" output muted false" if how == "up" else ""))

    def volume_now(self) -> tuple[int, bool] | None:
        try:
            level, _, silent = osa('set v to get volume settings\nreturn (output volume of v as text) & "," & (output muted of v as text)').partition(",")
            return int(level), silent == "true"
        except (ActionError, ValueError):  # its own volume, or none
            return None

    def set_mute(self, silent: bool):
        osa(f"set volume output muted {'true' if silent else 'false'}")

    def media(self, what: str):
        from . import music

        if what not in ("play", "pause", "play_pause", "next", "previous"):
            raise ActionError(f"I can't do {what} on the music.")
        music.media(what)

    def screenshot(self) -> str:
        if not native.may_see():
            raise ActionError(ask_to_allow("see the screen", "Screen Recording"))
        folder = screenshots()
        name = datetime.now().strftime("Screenshot %Y-%m-%d at %H.%M.%S.png")
        subprocess.run(["screencapture", "-x", str(folder / name)], capture_output=True, timeout=20)
        if not (folder / name).exists():
            raise ActionError("macOS wouldn't take the screenshot.")
        return f"your {folder.name} folder"

    def show_desktop(self):
        self._open("-a", "Mission Control", "--args", "1")

    def lock(self):
        try:
            native.lock()
        except (OSError, AttributeError):
            subprocess.run(["pmset", "displaysleepnow"], capture_output=True, timeout=10)

    def locked(self) -> bool:
        try:
            return native.session_state()[0]
        except Exception:
            return False

    def _awake_with(self):
        from ..keep_awake import KeepAwake

        return KeepAwake(native.press, lambda app: self._open("-g", "-a", app), lambda: any(a["Name"] == "Vorssaint" for a in self.apps()))

    def ask_for_control(self) -> str:
        from . import setup

        missing = []
        for allowed, pane, page, ask in ((native.may_control, "Accessibility", "Privacy_Accessibility", setup._keys),
                                         (native.may_see, "Screen Recording", "Privacy_ScreenCapture", setup._screen)):
            if not allowed():
                missing.append((pane, page))
                try:
                    ask()  # this puts Terminal on the list
                except Exception as e:
                    print(f"[mac] {e}")
        if not missing:
            return ""
        self._open(f"x-apple.systempreferences:{_PRIVACY}?{missing[0][1]}")
        return (f"Not yet. macOS wants you to allow it at the Mac itself. In System Settings, Privacy and Security, switch on {TERMINAL} under "
                f"{' and under '.join(pane for pane, _ in missing)}. I've opened the page there. Then quit {TERMINAL} and start me again.")

    def power(self, what: str, after: float = 10):
        """macOS asks each app to quit first, so one with unsaved work can stop it."""
        ask = {"shutdown": "shut down", "restart": "restart", "sign out": "log out"}.get(what)
        if what == "hibernate":
            raise ActionError("A Mac doesn't hibernate. I can put it to sleep instead.")
        if not ask and what != "sleep":
            raise ActionError(f"I don't know how to {what} the PC.")
        if ask:
            osa('tell application "System Events" to get name')  # find out now, not when nobody is listening, if macOS allows it
        self.cancel_power()

        def go():
            try:
                osa(f'tell application "System Events" to {ask}', timeout=120) if ask else subprocess.run(["pmset", "sleepnow"], capture_output=True)
            except ActionError as e:
                print(f"({e})")
        self._leaving = threading.Timer(after, go)
        self._leaving.start()

    def recycle_bin(self) -> tuple[int, int]:
        n = osa('tell application "Finder" to count items of trash')
        size = 0
        try:
            for p in Path("~/.Trash").expanduser().rglob("*"):
                size += p.stat().st_size if p.is_file() and not p.is_symlink() else 0
        except OSError:
            pass  # macOS keeps the folder itself to apps with full access
        return int(n or 0), size

    def empty_recycle_bin(self):
        osa('tell application "Finder" to empty trash', timeout=120)

    # ---------- music ----------
    def play_music(self, what: str, hint: bool = False) -> str:
        from . import music

        return music.play(self, what, hint)

    def spotify_volume_now(self) -> int | None:
        from . import music

        if music.open_("Spotify"):
            level = music.osa('tell application "Spotify" to get sound volume')
            if level and level.isdigit() and int(level) <= 100:
                return int(level)

    def spotify_volume(self, how: str, amount: int = 0) -> int | None:
        from . import music

        return music.volume(how, amount)

    def spotify(self, what: str, text: str = "", to: str = "") -> str:
        from . import music

        return music.do(self, what, text, to)

    def spotify_playing(self) -> bool:
        from . import music

        return music.playing("Spotify")

    def spotify_resume(self):
        from . import music

        music.resume()


def screenshots() -> Path:
    """Where macOS is set to keep screenshots."""
    try:
        out = subprocess.run(["defaults", "read", "com.apple.screencapture", "location"], capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        out = ""
    folder = Path(out).expanduser()
    return folder if out and folder.is_dir() else Path("~/Desktop").expanduser()
