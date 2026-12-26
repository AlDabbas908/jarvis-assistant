"""The settings of a computer that new_pc.py carries to another one: which there are, how each is read, and how it is set.

LOOKS is the whole list. Only what is in it is ever read or changed, and only to a value it allows, so a setup that came as a file can do
no more than what stands here. All of it is the user's own on both systems: nothing needs an administrator, and nothing is about security,
sign-ins or privacy.
"""
from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass

from .actions.pc import ActionError
from .desktop_look import System
from .mac import IS_MAC

_ADVANCED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced"
_THEME = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
_TAG = re.compile(r"[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8}){0,3}")
_OFF_ON = {0: False, 1: True}
_ON_OFF = {0: True, 1: False}
_SPI = {"mouse_speed": (0x70, 0x71), "scroll_lines": (0x68, 0x69), "key_speed": (0x0A, 0x0B), "key_delay": (0x16, 0x17)}  # SystemParametersInfo: get, set
_IDLE = {"screen": ("SUB_VIDEO", "VIDEOIDLE", "monitor-timeout-ac"), "sleep": ("SUB_SLEEP", "STANDBYIDLE", "standby-timeout-ac")}


class Computer:
    system = ""

    def way(self, key: str, how: tuple) -> tuple:
        """How a setting is read and written here."""
        return how

    def told(self, changed: set):
        """These have been changed."""


class Windows(Computer):
    """What Windows keeps for this user."""
    system = "win"

    def dark(self, to=None):
        return System().dark() if to is None else System().set_dark(to)

    def registry(self, path: str, name: str, to: int | None = None) -> int | None:
        import winreg

        if to is not None:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, path) as key:
                winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, to)
            return None
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
                return int(winreg.QueryValueEx(key, name)[0])
        except (OSError, ValueError, TypeError):
            return None  # never changed

    def parameter(self, what: str, to: int | None = None) -> int | None:
        import ctypes

        ask = ctypes.windll.user32.SystemParametersInfoW
        look, put = _SPI[what]
        if to is None:
            got = ctypes.c_uint()
            return got.value if ask(look, 0, ctypes.byref(got), 0) else None
        by_pointer = what == "mouse_speed"
        if not ask(put, 0 if by_pointer else to, ctypes.c_void_p(to if by_pointer else 0), 3):  # kept, and everyone is told
            raise ActionError("Windows wouldn't take it.")

    def precision(self, to: bool | None = None) -> bool | None:
        """The mouse's "enhance pointer precision"."""
        import ctypes

        ask, three = ctypes.windll.user32.SystemParametersInfoW, (ctypes.c_int * 3)()
        if to is None:
            return bool(three[2]) if ask(0x03, 0, three, 0) else None
        three[:] = (6, 10, 1) if to else (0, 0, 0)
        if not ask(0x04, 0, three, 3):
            raise ActionError("Windows wouldn't take it.")

    def idle(self, what: str, to: int | None = None) -> int | None:
        """Minutes until the screen or the computer goes to sleep while plugged in. 0 is never."""
        group, name, change = _IDLE[what]
        if to is not None:
            self._run("powercfg", "/change", change, str(to))
            return None
        said = re.findall(r"0x([0-9a-fA-F]{8})\b", self._run("powercfg", "/q", "SCHEME_CURRENT", group, name))
        return int(said[-2], 16) // 60 if len(said) >= 2 else None  # the last two are plugged in and on battery, in any language

    def languages(self, to: list | None = None) -> list | None:
        """What can be typed in, as "en-GB", in order."""
        now = [t for t in self._run("powershell", "-NoProfile", "-NonInteractive", "-Command", "(Get-WinUserLanguageList).LanguageTag -join ','").strip().split(",") if _TAG.fullmatch(t)]
        if to is None:
            return now or None
        if not now or not all(_TAG.fullmatch(t) for t in to):
            raise ActionError("Windows wouldn't tell me its languages.")
        more, less = [t for t in to if t not in now], [t for t in now if t not in to]
        steps = ["$l = Get-WinUserLanguageList", *(f"$l.Add('{t}')" for t in more), *(f"$l.RemoveAll({{param($x) $x.LanguageTag -eq '{t}'}}) | Out-Null" for t in less),
                 "Set-WinUserLanguageList $l -Force -WarningAction SilentlyContinue"]
        self._run("powershell", "-NoProfile", "-NonInteractive", "-Command", "; ".join(steps))

    @staticmethod
    def _run(*args) -> str:
        try:
            done = subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=30, stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.TimeoutExpired) as e:
            raise ActionError("Windows didn't answer.") from e
        if done.returncode:
            raise ActionError("Windows wouldn't take it.")
        return done.stdout

    def told(self, changed: set):
        """The taskbar and the folders look again. Some of it only shows after signing out."""
        import ctypes

        if changed:
            ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x1A, 0, ctypes.c_wchar_p("TraySettings"), 2, 500, ctypes.byref(ctypes.c_size_t()))
            ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)


class Mac(Computer):
    """What macOS keeps for this user, through its own `defaults`."""
    system = "mac"

    def dark(self, to=None):
        return System().dark() if to is None else System().set_dark(to)

    def default(self, domain: str, key: str, kind: str, to=None):
        """kind: bool, int, float or string."""
        if to is not None:
            self._run("defaults", "write", domain, key, f"-{kind}", str(to).lower() if kind == "bool" else str(to))
            return None
        try:
            said = self._run("defaults", "read", domain, key).strip()
        except ActionError:
            return None  # never changed
        try:
            return {"bool": lambda s: s in ("1", "true", "YES"), "int": int, "float": float, "string": str}[kind](said)
        except ValueError:
            return None

    def tap(self, to: bool | None = None) -> bool | None:
        """Tap to click: the built-in trackpad, one over Bluetooth, and what the programs go by."""
        if to is None:
            return bool(self.default("com.apple.AppleMultitouchTrackpad", "Clicking", "bool"))
        for domain in ("com.apple.AppleMultitouchTrackpad", "com.apple.driver.AppleBluetoothMultitouch.trackpad"):
            self.default(domain, "Clicking", "bool", to)
        self._run("defaults", "-currentHost", "write", "NSGlobalDomain", "com.apple.mouse.tapBehavior", "-int", str(int(to)))

    @staticmethod
    def _run(*args) -> str:
        try:
            done = subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=15, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise ActionError("macOS didn't answer.") from e
        if done.returncode:
            raise ActionError("macOS wouldn't take it.")
        return done.stdout

    def told(self, changed: set):
        for program, keys in (("Dock", _DOCK), ("Finder", _FINDER)):
            if changed & keys:
                try:
                    self._run("killall", program)  # it comes back by itself, with the new settings
                except ActionError:
                    pass


@dataclass(frozen=True)
class Look:
    key: str
    title: str
    fits: object                 # whether a value is one of those it may have
    win: tuple | None = None     # (read(windows), write(windows, value)), or None where there is no such thing
    mac: tuple | None = None
    says: object = None          # a value in words. Without it, on or off

    def on(self, computer):
        how = self.win if computer.system == "win" else self.mac
        return how and computer.way(self.key, how)

    def words(self, value) -> str:
        return f"{self.title}: {self.says(value) if self.says else 'on' if value else 'off'}"


def _a_switch(v) -> bool:
    return type(v) is bool


def _between(low, high):
    return lambda v: type(v) in (int, float) and low <= v <= high


def _one_of(*those):
    return lambda v: type(v) in (str, int) and v in those


def _reg(path: str, name: str, means: dict, usual=None) -> tuple:
    """A number in the registry. means: what each stands for. usual: what it is when it was never touched."""
    back = {v: k for k, v in means.items()}

    def read(w):
        got = w.registry(path, name)
        return usual if got is None else means.get(got)
    return read, lambda w, v: w.registry(path, name, back[v])


def _spi(what: str) -> tuple:
    return lambda w: w.parameter(what), lambda w, v: w.parameter(what, v)


def _plist(domain: str, key: str, kind: str, usual=None) -> tuple:
    def read(m):
        got = m.default(domain, key, kind)
        return usual if got is None else got
    return read, lambda m, v: m.default(domain, key, kind, v)


def _minutes(n) -> str:
    return "never" if not n else f"after {n} minute{'s' * (n != 1)}"


_dark = (lambda c: c.dark(), lambda c, v: c.dark(v))
_G = "NSGlobalDomain"
_speed = lambda v: f"{v:g}"  # noqa: E731
LOOKS = (
    Look("dark", "Dark mode", _a_switch, _dark, _dark),
    Look("file_endings", "File endings, such as .pdf, shown", _a_switch, _reg(_ADVANCED, "HideFileExt", _ON_OFF, False), _plist(_G, "AppleShowAllExtensions", "bool", False)),
    Look("hidden_files", "Hidden files shown", _a_switch, _reg(_ADVANCED, "Hidden", {1: True, 2: False}, False), _plist("com.apple.finder", "AppleShowAllFiles", "bool", False)),
    # Windows
    Look("see_through", "See-through windows", _a_switch, _reg(_THEME, "EnableTransparency", _OFF_ON, True)),
    Look("taskbar", "Taskbar icons", _one_of("left", "centre"), _reg(_ADVANCED, "TaskbarAl", {0: "left", 1: "centre"}), says=lambda v: "on the left" if v == "left" else "in the middle"),
    Look("task_view", "Task view button on the taskbar", _a_switch, _reg(_ADVANCED, "ShowTaskViewButton", _OFF_ON)),
    Look("taskbar_search", "Search on the taskbar", _one_of("hidden", "icon", "box", "icon and label"),
         _reg(r"Software\Microsoft\Windows\CurrentVersion\Search", "SearchboxTaskbarMode", {0: "hidden", 1: "icon", 2: "box", 3: "icon and label"}), says=str),
    Look("clock_seconds", "Seconds in the clock", _a_switch, _reg(_ADVANCED, "ShowSecondsInSystemClock", _OFF_ON, False)),
    Look("folders_open_at", "File Explorer opens at", _one_of("This PC", "Home", "Downloads"), _reg(_ADVANCED, "LaunchTo", {1: "This PC", 2: "Home", 3: "Downloads"}), says=str),
    Look("clipboard_history", "Clipboard history (Windows+V)", _a_switch, _reg(r"Software\Microsoft\Clipboard", "EnableClipboardHistory", _OFF_ON, False)),
    Look("game_mode", "Windows' own Game Mode", _a_switch, _reg(r"Software\Microsoft\GameBar", "AutoGameModeEnabled", _OFF_ON, True)),
    Look("mouse_speed", "Mouse speed", lambda v: type(v) is int and 1 <= v <= 20, _spi("mouse_speed"), says=lambda v: f"{v} of 20"),
    Look("mouse_precision", "Enhance pointer precision", _a_switch, (lambda w: w.precision(), lambda w, v: w.precision(v))),
    Look("scroll_lines", "Lines at each turn of the wheel", lambda v: type(v) is int and 1 <= v <= 100, _spi("scroll_lines"), says=str),
    Look("key_speed", "Key repeat speed", lambda v: type(v) is int and 0 <= v <= 31, _spi("key_speed"), says=lambda v: f"{v} of 31"),
    Look("key_delay", "Wait before a key repeats", lambda v: type(v) is int and 0 <= v <= 3, _spi("key_delay"), says=lambda v: ("shortest", "short", "long", "longest")[v]),
    Look("screen_off", "Screen off when plugged in", lambda v: type(v) is int and 0 <= v <= 600, (lambda w: w.idle("screen"), lambda w, v: w.idle("screen", v)), says=_minutes),
    Look("sleep", "Sleep when plugged in", lambda v: type(v) is int and 0 <= v <= 600, (lambda w: w.idle("sleep"), lambda w, v: w.idle("sleep", v)), says=_minutes),
    Look("languages", "Keyboard languages", lambda v: type(v) is list and 1 <= len(v) <= 12 and all(type(t) is str and _TAG.fullmatch(t) for t in v),
         (lambda w: w.languages(), lambda w, v: w.languages(v)), says=", ".join),
    # Mac
    Look("dock_hides", "Dock hides by itself", _a_switch, mac=_plist("com.apple.dock", "autohide", "bool", False)),
    Look("dock_side", "Dock", _one_of("left", "bottom", "right"), mac=_plist("com.apple.dock", "orientation", "string", "bottom"), says=lambda v: "at the bottom" if v == "bottom" else f"on the {v}"),
    Look("dock_size", "Dock size", _between(16, 128), mac=_plist("com.apple.dock", "tilesize", "float"), says=lambda v: f"{v:.0f}"),
    Look("dock_grows", "Dock icons grow under the pointer", _a_switch, mac=_plist("com.apple.dock", "magnification", "bool", False)),
    Look("dock_recents", "Recent apps in the Dock", _a_switch, mac=_plist("com.apple.dock", "show-recents", "bool", True)),
    Look("finder_path", "Path at the bottom of Finder", _a_switch, mac=_plist("com.apple.finder", "ShowPathbar", "bool", False)),
    Look("finder_status", "Status at the bottom of Finder", _a_switch, mac=_plist("com.apple.finder", "ShowStatusBar", "bool", False)),
    Look("finder_view", "Finder shows files as", _one_of("icnv", "Nlsv", "clmv", "glyv"), mac=_plist("com.apple.finder", "FXPreferredViewStyle", "string"),
         says=lambda v: {"icnv": "icons", "Nlsv": "a list", "clmv": "columns", "glyv": "a gallery"}[v]),
    Look("natural_scrolling", "Natural scrolling", _a_switch, mac=_plist(_G, "com.apple.swipescrolldirection", "bool", True)),
    Look("tap_to_click", "Tap to click", _a_switch, mac=(lambda m: m.tap(), lambda m, v: m.tap(v))),
    Look("mac_mouse_speed", "Mouse speed", _between(0, 5), mac=_plist(_G, "com.apple.mouse.scaling", "float"), says=_speed),
    Look("mac_trackpad_speed", "Trackpad speed", _between(0, 5), mac=_plist(_G, "com.apple.trackpad.scaling", "float"), says=_speed),
    Look("mac_key_repeat", "Key repeat", lambda v: type(v) is int and 1 <= v <= 300, mac=_plist(_G, "KeyRepeat", "int"), says=str),
    Look("mac_key_delay", "Wait before a key repeats", lambda v: type(v) is int and 5 <= v <= 300, mac=_plist(_G, "InitialKeyRepeat", "int"), says=str),
)
BY_KEY = {x.key: x for x in LOOKS}
_DOCK, _FINDER = {x.key for x in LOOKS if x.key.startswith("dock")}, {x.key for x in LOOKS if x.key.startswith("finder")} | {"file_endings", "hidden_files"}

# Of his own settings (settings.py), those that are about taste. Not his ears, which go by the microphone, nor what he may do or keep.
HIS_OWN = ("user_name", "user_real_name", "hud.city", "hud.units", "quiz.level", "debate.level", "presenting.level", "known_as", "starts_as", "voice.kokoro_voice", "voice.speech_speed", "personality.humour",
           "hud.colour", "hud.form", "hud.sounds", "hud.fullscreen", "hud.entrance", "hud.orb", "hud.orb_corner", "headsup.event_minutes", "headsup.quiet_from", "headsup.quiet_until",
           "hud.easy.captions", "hud.easy.text_size", "hud.easy.contrast", "hud.easy.movement")


# What the user wrote themselves in those. It gets into his prompts and emails, so nothing but a name is taken from elsewhere.
_WRITTEN = {"user_name", "user_real_name", "hud.city", "known_as"}
_A_NAME = re.compile(r"[^\W\d_](?:[^\W\d_]|['’-])*(?:\.? [^\W\d_](?:[^\W\d_]|['’-])*){0,3}\.?")


def his_fits(key: str, value) -> bool:
    """Whether one of his own settings may come from another computer with this value. Its own limits are checked by settings.py."""
    if key == "voice.kokoro_voice" and value == "recorded":  # the recording stays where it was made
        return False
    if key not in HIS_OWN or type(value) not in (bool, int, float, str):
        return False
    return type(value) is str and len(value) <= 40 and (not value or bool(_A_NAME.fullmatch(value))) if key in _WRITTEN else not isinstance(value, str) or len(value) <= 40


def this_computer():
    import sys

    return Mac() if IS_MAC else Windows() if sys.platform == "win32" else None


def read(computer) -> dict:
    """Every setting that can be told here: {key: value}."""
    found = {}
    for look in LOOKS:
        if not computer or not look.on(computer):
            continue
        try:
            value = look.on(computer)[0](computer)
        except (ActionError, OSError, ValueError, TypeError, AttributeError) as e:
            print(f"(a setting couldn't be read: {look.key}: {e.__class__.__name__})")
            continue
        if value is not None and look.fits(value):
            found[look.key] = value
    return found


def wanted(theirs: dict, computer, now: dict) -> dict:
    """What of another computer's settings would change something here. Keyboard languages are only ever added."""
    out = {}
    for key, value in theirs.items():
        look = BY_KEY.get(key)
        if not look or not computer or not look.on(computer) or key not in now and key in ("languages",) or not look.fits(value):
            continue
        if key == "languages":
            value = [*now[key], *(t for t in value if t not in now[key])][:12]
        if value != now.get(key):
            out[key] = value
    return out


def write(computer, values: dict) -> tuple[dict, list[str]]:
    """Set them. (what each that took was before and is now: {key: [was, now]}, the titles of those that didn't take)."""
    done, not_done = {}, []
    for key, value in values.items():
        look = BY_KEY.get(key)
        how = look and look.on(computer)
        if not how or not look.fits(value):
            continue
        try:
            was = how[0](computer)
            how[1](computer, value)
            done[key] = [was, value]
        except (ActionError, OSError, ValueError, TypeError, AttributeError, KeyError) as e:
            print(f"(a setting couldn't be changed: {key}: {e.__class__.__name__})")
            not_done.append(look.title)
    if done:
        try:
            computer.told(set(done))
        except (OSError, AttributeError):
            pass
    return done, not_done
