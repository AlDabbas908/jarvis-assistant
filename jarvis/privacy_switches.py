"""Which apps Windows lets use the camera, the microphone and the location, when each last did, and the switches for them.

These are the ones on Settings, Privacy & security. Windows keeps them for each user, and no administrator is needed:
- An app from the Store has a switch of its own.
- All desktop programs (Discord, Chrome, Zoom, and Jarvis himself) share one. There is no switch for just one of them, and Windows only
  notes the ones that have used it, and when. The test versions of Windows from the end of 2026 have one for each: `each_has_one`.
- One switch is above them all.
What was written is read again afterwards, and only what is really there is said to be done.
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass

from .actions.pc import ActionError

THINGS = ("camera", "microphone", "location")
ALL, DESKTOP = "", "NonPackaged"     # the switch above them all, and the one the desktop programs share
_ROOT = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore"
_CALLED = {"camera": "webcam", "microphone": "microphone", "location": "location"}
_NAMES = {"javaw": "Java", "java": "Java", "msedge": "Microsoft Edge", "msedgewebview2": "Web pages inside other apps", "chrome": "Google Chrome", "steamwebhelper": "Steam", "python": "Python",
          "pythonw": "Python", "nvcontainer": "NVIDIA's app", "obs64": "OBS Studio", "rundll32": "A part of Windows", "svchost": "A part of Windows", "explorer": "Windows' own desktop"}
HIMSELF = "Jarvis"


@dataclass(frozen=True)
class App:
    name: str
    keys: tuple[str, ...]       # what the system knows it by: several, when each version of it was noted on its own
    allowed: bool
    own: bool                   # it has a switch of its own
    last: float | None = None   # when it last used it, in seconds since 1970. None: never, or it can't be told
    now: bool = False           # it is using it at this moment
    me: bool = False            # it is Jarvis


@dataclass(frozen=True)
class Thing:
    name: str                   # one of THINGS
    on: bool                    # the switch above them all
    desktop: bool | None        # the one desktop programs share, None where there is no such switch
    apps: tuple[App, ...] = ()
    whole: bool = False         # it is off for the whole computer, which only an administrator can change
    listed: bool = True         # False: the system won't say which apps


def each_has_one(build: int, revision: int) -> bool:
    """Whether this Windows can have a switch for each desktop program: from 26220.9836 (October 2026) and 26340.9233 on. It came to some computers later than others."""
    return build == 26220 and revision >= 9836 or build == 26340 and revision >= 9233 or build > 26340


def _exe(path: str) -> str:
    return re.split(r"[\\/]", path)[-1]


def app_name(path: str, described: str = "") -> str:
    """What to call a desktop program."""
    stem = re.sub(r"\.exe$", "", _exe(path), flags=re.I)
    if known := _NAMES.get(stem.casefold()):
        return known
    name = described or re.sub(r"-Win(?:64|32|GDK)-Shipping$", "", stem, flags=re.I).replace("_", " ")
    return name[:1].upper() + name[1:] if name.islower() else name


def store_name(family: str, apps: list[dict]) -> str:
    """What to call an app from the Store: its name in the Start menu, else what can be made of "Microsoft.WindowsCamera_8wekyb3d8bbwe"."""
    mine = [a["Name"] for a in apps if str(a.get("AppID", "")).casefold().startswith(family.casefold() + "!") and a.get("Name")]
    if mine:
        return min(mine, key=len)
    last = family.partition("_")[0].rsplit(".", 1)[-1]
    if last == "immersivecontrolpanel":
        return "Windows Settings"
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", last)


class Registry:
    """The few things done with the registry. Paths are below HKEY_CURRENT_USER, unless `whole`."""

    def value(self, path: str, name: str, whole: bool = False):
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE if whole else winreg.HKEY_CURRENT_USER, path) as key:
                return winreg.QueryValueEx(key, name)[0]
        except OSError:
            return None

    def below(self, path: str) -> list[str]:
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
                return [winreg.EnumKey(key, i) for i in range(winreg.QueryInfoKey(key)[0])]
        except OSError:
            return []

    def write(self, path: str, name: str, to: str | None):
        """Only where there is a key already: an app that isn't there gets no switch from him."""
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE) as key:
            if to is None:
                winreg.DeleteValue(key, name)
            else:
                winreg.SetValueEx(key, name, 0, winreg.REG_SZ, to)


def _seconds(filetime) -> float | None:
    return int(filetime) / 10_000_000 - 11_644_473_600 if filetime else None


def _running() -> set[str]:
    import psutil

    found = set()
    for p in psutil.process_iter():
        try:
            found.add(p.exe().casefold())
        except (psutil.Error, OSError):
            pass
    return found


def _my_programs() -> set[str]:
    """The Python he runs in. One in a folder of its own (a venv) starts the real one, and that is the one Windows sees."""
    mine = {p for p in (sys.executable, getattr(sys, "_base_executable", "")) if p}
    return {re.sub(r"pythonw?\.exe$", exe, p, flags=re.I).casefold() for p in mine for exe in ("python.exe", "pythonw.exe")}


class WindowsSwitches:
    system = "Windows"
    tells_use = True            # it says when an app last used something
    can_allow = True            # an app can be let in again from here
    pages = {"camera": "privacy-webcam", "microphone": "privacy-microphone", "location": "privacy-location"}

    def __init__(self, pc, registry=None, running=_running, mine=None, version=None, describe=None):
        self.pc, self.registry, self.running = pc, registry or Registry(), running
        self.mine = _my_programs() if mine is None else mine
        self.version, self.describe = version, describe or _described

    def _path(self, thing: str, key: str = ALL) -> str:
        return "\\".join(p for p in (_ROOT, _CALLED[thing], key) if p)

    def _each(self) -> bool:
        if self.version is None:
            v = sys.getwindowsversion()  # type: ignore[attr-defined]
            here = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion"
            self.version = v.build, int(self.registry.value(here, "UBR", whole=True) or 0)
        return each_has_one(*self.version)

    def read(self) -> dict[str, Thing]:
        running, start = self.running(), self.pc.apps()
        return {t: self._read(t, running, start) for t in THINGS}

    def _used(self, path: str, running: set[str] | None) -> tuple[float | None, bool]:
        """When it was last used, and whether it is now. running: None for an app from the Store, whose program isn't named here.
        One that crashed, or was updated meanwhile, can look as if it had never stopped, so it also has to be running."""
        began, ended = (self.registry.value(path, "LastUsedTime" + w) for w in ("Start", "Stop"))
        now = bool(began) and ended == 0 and (running is None or path.rsplit("\\", 1)[-1].replace("#", "\\").casefold() in running)
        return _seconds(ended or began), now

    def _read(self, thing: str, running: set[str], start: list[dict]) -> Thing:
        path, value = self._path(thing), self.registry.value
        whole = value(path, "Value", whole=True) == "Deny"
        on = not whole and value(path, "Value") != "Deny"
        desktop = value(self._path(thing, DESKTOP), "Value") != "Deny"
        apps = []
        for family in self.registry.below(path):
            if family == DESKTOP:
                continue
            may, (last, now) = value(f"{path}\\{family}", "Value"), self._used(f"{path}\\{family}", None)
            if may is not None:  # without one it is a part of Windows, which has no switch
                apps.append(App(store_name(family, start), (family,), may == "Allow", True, last, now and on))
        each, groups = self._each(), {}
        for key in self.registry.below(self._path(thing, DESKTOP)):
            program = key.replace("#", "\\")
            me = program.casefold() in self.mine
            groups.setdefault((me, _exe(program).casefold()), []).append(f"{DESKTOP}\\{key}")
        for (me, _), keys in groups.items():
            used = {k: self._used(f"{path}\\{k}", running) for k in keys}
            newest = max(keys, key=lambda k: used[k][0] or 0)
            said = [value(f"{path}\\{k}", "Value") for k in keys]
            own = each and any(v is not None for v in said)
            program = newest.partition("\\")[2].replace("#", "\\")
            apps.append(App(HIMSELF if me else app_name(program, self.describe(program)), tuple(keys), desktop and not (own and all(v != "Allow" for v in said)), own,
                            used[newest][0], any(now for _, now in used.values()) and on, me))
        return Thing(thing, on, desktop, tuple(sorted(apps, key=lambda a: (a.last is None, -(a.last or 0), a.name.casefold()))), whole)

    # ---------- the switches ----------
    def set(self, thing: str, keys: tuple[str, ...], on: bool) -> list[list]:
        """Turn the switches with these keys on or off. Gives [thing, key, what it was, what it is] for each, for put_back."""
        done = []
        for key in keys:
            was, to = self.registry.value(self._path(thing, key), "Value"), "Allow" if on else "Deny"
            if key.startswith(DESKTOP + "\\") and was is None or was == to:
                continue
            try:
                self._write(thing, key, to)
            except ActionError:
                if done:
                    self.put_back(done)
                raise
            done.append([thing, key, was, to])
        return done

    def _write(self, thing: str, key: str, to: str | None):
        path = self._path(thing, key)
        try:
            self.registry.write(path, "Value", to)
        except OSError as e:
            raise ActionError(f"Windows wouldn't let me change the {thing} switch.") from e
        if self.registry.value(path, "Value") != to:
            raise ActionError(f"Windows didn't keep the change to the {thing} switch.")

    def same(self, changes: list[list]) -> bool:
        """Whether they are all still as he left them."""
        return all(self.registry.value(self._path(thing, key), "Value") == now for thing, key, _, now in changes)

    def put_back(self, changes: list[list]):
        for thing, key, was, _ in reversed(changes):
            self._write(thing, key, was)

    def open_page(self, thing: str):
        self.pc._start("ms-settings:" + self.pages[thing])


def _described(path: str) -> str:
    from . import games
    from .readings import _description

    try:
        return games.game_name(path, "", (), games.also, games.not_games) or _description(path)
    except Exception:
        return ""
