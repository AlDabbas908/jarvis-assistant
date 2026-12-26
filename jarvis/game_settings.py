"""The settings that make a game run smoother: which to change, and changing them so that each can be put back.

- In the game: the settings file that games made with Unreal Engine share (GameUserSettings.ini). Only values already in it are changed,
  only while the game is closed, and never for a game an anti-cheat watches over (that is seen to in game_tuner.py).
- In Windows: the monitor's refresh rate, Game Mode, the power plan, and which of two graphics cards the game gets.

A change is a plain dict: {"in": "file" or "windows", "key", "where", "was", "now", "says"}.
"""
from __future__ import annotations

import os
import re
import stat
import sys
from pathlib import Path

from .actions.pc import ActionError

FILE = "GameUserSettings.ini"
_PROJECT = re.compile(r"^(?P<root>.+[\\/])(?P<name>[^\\/]+)[\\/]Binaries[\\/]Win(?:64|GDK)[\\/][^\\/]+\.exe$", re.I)
_LINE = re.compile(r"^(?P<key>[\w.]+)=(?P<value>[^\r\n]*?)(?P<end>[ \t]*(?:\r?\n)?)$")
_SECTION = re.compile(r"^\s*\[(.+?)\]\s*$")
# What costs the graphics card the most for the least you'd see, first.
CARD = ("ShadowQuality", "GlobalIlluminationQuality", "ReflectionQuality", "EffectsQuality", "PostProcessQuality", "FoliageQuality")
PROCESSOR = ("ViewDistanceQuality", "ShadowQuality", "FoliageQuality", "EffectsQuality")
CALLED = {"ShadowQuality": "shadows", "GlobalIlluminationQuality": "global lighting", "ReflectionQuality": "reflections", "EffectsQuality": "effects",
          "PostProcessQuality": "post-processing", "FoliageQuality": "plants", "ViewDistanceQuality": "view distance", "TextureQuality": "textures"}
STEPS = ("Low", "Medium", "High", "Epic", "Cinematic")
SHARPNESS = 80   # percent of the screen's resolution, when a lot is needed


# ---------- the game's own file ----------
def settings_file(exe: str, local: Path | None = None) -> Path | None:
    """The settings file of the Unreal game this program is, if it is one."""
    m = _PROJECT.match(exe or "")
    if not m or m["name"].lower() == "engine":
        return None
    local = local or Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local")
    found = []
    for home in (local / m["name"], Path(m["root"]) / m["name"]):
        try:
            found += [f for f in (home / "Saved" / "Config").glob(f"Win*/{FILE}") if f.is_file() and not f.is_symlink()]
        except OSError:
            continue
    return max(found, key=lambda f: f.stat().st_mtime, default=None)


def _load(file: Path) -> tuple[list[str], str]:
    """Its lines as they are, and how they are written."""
    data = file.read_bytes()
    code = "utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig" if data[:3] == b"\xef\xbb\xbf" else "utf-8"
    return data.decode(code).splitlines(keepends=True), code


def values(file: Path) -> dict[str, str]:
    """Every "section|key" in the file with its value. A key that is there twice is left out: no telling which counts."""
    found, twice, section = {}, set(), ""
    for line in _load(file)[0]:
        if m := _SECTION.match(line):
            section = m[1]
        elif m := _LINE.match(line):
            at = f"{section}|{m['key']}"
            twice |= {at} & found.keys()
            found[at] = m["value"]
    return {k: v for k, v in found.items() if k not in twice}


def write(file: Path, pairs: list[tuple[str, str, str]]) -> list[str]:
    """Change each (section|key, from, to) that still holds the first value. Which were changed."""
    if file.is_symlink() or not file.is_file():
        raise ActionError("Its settings file isn't where it was.")
    before = file.stat()
    if not before.st_mode & stat.S_IWRITE:
        raise ActionError("Its settings file is locked against changes, so I left it alone.")
    lines, code = _load(file)
    wanted, there = {k: (was, now) for k, was, now in pairs}, values(file)
    section, done = "", []
    for i, line in enumerate(lines):
        if m := _SECTION.match(line):
            section = m[1]
        elif (m := _LINE.match(line)) and (at := f"{section}|{m['key']}") in wanted and there.get(at) == wanted[at][0]:
            lines[i] = f"{m['key']}={wanted[at][1]}{m['end']}"
            done.append(at)
    if done:
        part = file.with_name(file.name + ".jarvis")
        try:
            part.write_bytes("".join(lines).encode(code))
            os.replace(part, file)
        finally:
            part.unlink(missing_ok=True)
    return done


def _change(file: Path, at: str, was: str, now: str, says: str) -> dict:
    return {"in": "file", "where": str(file), "key": at, "was": was, "now": now, "says": says}


def held(look, screen: int) -> int:
    """The frame rate a limit keeps the game at, or 0. It runs evenly there while the graphics card has time to spare: a processor that is too slow doesn't."""
    if not look or look.card is None or look.card > .85 or look.low < .9 * look.fps or look.fps >= screen * .97:
        return 0
    return round(look.fps)


def plan_file(file: Path, look=None, screen: int = 60, card_full: bool = False) -> list[dict]:
    """What to change in it. look: a game_frames.Look, None if it wasn't measured. screen: how many pictures a second the monitor shows."""
    have = values(file)
    fps, share = (look.fps, look.card) if look else (0.0, None)
    limit_at = next((k for k in have if k.endswith("|FrameRateLimit")), "")
    limit = _float(have.get(limit_at))
    if look and limit > 0 and limit < screen * .97 and fps > limit * .95:  # it could do more, and isn't let
        return [_change(file, limit_at, have[limit_at], f"{screen:.6f}", f"frame limit from {limit:.0f} to {screen}")]
    out = []
    sync = next((k for k in have if k.endswith("|bUseVSync")), "")
    if look and fps < screen * .95 and have.get(sync, "").lower() == "true":
        out.append(_change(file, sync, have[sync], "False", "v-sync off, so the picture may tear a little"))
    if look and (held(look, screen) or fps >= screen * .95 and not look.dips):
        return out
    wanted = 60 / fps if 0 < fps < 60 else screen / fps if fps else 1.0
    slow_processor = share is not None and share < .75
    much = 0 < fps < 60 and wanted >= 1.3
    names = PROCESSOR if slow_processor else CARD
    lowered = 0
    for name in names:
        ats = [k for k in have if k.rsplit("|", 1)[1] in (name, f"sg.{name}") and re.fullmatch(r"[0-4]", have[k])]
        now_at = max((int(have[k]) for k in ats), default=0)
        if now_at < 2 or lowered >= (len(names) if much else 4):
            continue
        to = max(1, now_at - (2 if much and name in names[:2] else 1))
        lowered += 1
        for k in ats:
            if int(have[k]) > to:
                out.append(_change(file, k, have[k], str(to), f"{CALLED[name]} from {STEPS[now_at]} to {STEPS[to]}"))
    if card_full:
        for k in have:
            if k.rsplit("|", 1)[1] in ("TextureQuality", "sg.TextureQuality") and re.fullmatch(r"[2-4]", have[k]):
                out.append(_change(file, k, have[k], str(int(have[k]) - 1), f"textures from {STEPS[int(have[k])]} to {STEPS[int(have[k]) - 1]}, as your graphics card's memory is full"))
    sharp = next((k for k in have if k.endswith("|sg.ResolutionQuality")), "")
    if much and not slow_processor and wanted >= 1.5 and _float(have.get(sharp)) > SHARPNESS:
        out.append(_change(file, sharp, have[sharp], f"{SHARPNESS:.6f}" if "." in have[sharp] else str(SHARPNESS), f"drawn at {SHARPNESS} percent of your screen's resolution"))
    return out


def _float(value) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


# ---------- Windows ----------
SAVER, BALANCED = "a1841308-3541-4fab-bc81-f71556f20b4a", "381b4222-f694-41f0-9685-ff5bb260df2e"
_GAME_BAR = r"Software\Microsoft\GameBar"
_CARDS = r"Software\Microsoft\DirectX\UserGpuPreferences"
_BIG = re.compile(r"NVIDIA|GeForce|Quadro|Radeon(?:\(TM\))? (?:RX|Pro)|Intel(?:\(R\))? Arc(?:\(TM\))? [AB]\d", re.I)


def plan_windows(pc, exe: str) -> list[dict]:
    """What in Windows holds this game back. pc: a Windows, or a stand-in."""
    out = []

    def add(key, where, was, now, says):
        out.append({"in": "windows", "key": key, "where": where, "was": was, "now": now, "says": says})
    monitor = pc.monitor()
    if monitor and monitor[2] >= monitor[1] * 1.15:
        add("refresh", monitor[0], monitor[1], monitor[2], f"your monitor from {monitor[1]} to {monitor[2]} hertz, which it can do")
    if pc.read("game_mode", "") == 0:
        add("game_mode", "", 0, 1, "Windows' own Game Mode on")
    if pc.read("power", "") == SAVER:
        add("power", "", SAVER, BALANCED, "the power plan from Power saver to Balanced")
    cards = set(pc.cards())
    if exe and re.match(r"^[A-Za-z]:\\", exe) and any(_BIG.search(c) for c in cards) and any(not _BIG.search(c) for c in cards):
        was = pc.read("card", exe)
        if "GpuPreference=2;" not in (was or ""):
            rest = re.sub(r"GpuPreference=\d+;", "", was or "")
            add("card", exe, was, "GpuPreference=2;" + rest, "the game on your faster graphics card")
    return out


class Windows:
    """The few settings of Windows this touches, all of them this account's own. read() and set() take the keys of a change."""

    here = sys.platform == "win32"

    def monitor(self) -> tuple[str, int, int] | None:
        """(which, its refresh rate, the best it can do at this resolution) of the monitor the window in front is on."""
        name = self._monitor_in_front()
        now = self._mode(name, -1) if name else None
        if not now or now.dmDisplayFrequency < 24:
            return None
        best, i = now.dmDisplayFrequency, 0
        while mode := self._mode(name, i):
            i += 1
            if (mode.dmPelsWidth, mode.dmPelsHeight, mode.dmBitsPerPel) == (now.dmPelsWidth, now.dmPelsHeight, now.dmBitsPerPel):
                best = max(best, mode.dmDisplayFrequency)
        return name, now.dmDisplayFrequency, best

    def _monitor_in_front(self) -> str:
        import ctypes
        from ctypes import wintypes

        class Info(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD), ("szDevice", wintypes.WCHAR * 32)]
        user = ctypes.WinDLL("user32")
        user.GetForegroundWindow.restype = wintypes.HWND
        user.MonitorFromWindow.restype, user.MonitorFromWindow.argtypes = wintypes.HMONITOR, [wintypes.HWND, wintypes.DWORD]
        user.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(Info)]
        info = Info(cbSize=ctypes.sizeof(Info))
        return info.szDevice if user.GetMonitorInfoW(user.MonitorFromWindow(user.GetForegroundWindow(), 1), ctypes.byref(info)) else ""

    @staticmethod
    def _mode(name: str, which: int):
        """One of the monitor's modes. -1 is the one it is in. None when there are no more."""
        import ctypes
        from ctypes import wintypes

        mode = _devmode()
        user = ctypes.WinDLL("user32")
        user.EnumDisplaySettingsW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_void_p]
        return mode if user.EnumDisplaySettingsW(name, which & 0xFFFFFFFF, ctypes.byref(mode)) else None

    def cards(self) -> list[str]:
        import ctypes
        from ctypes import wintypes

        class Device(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("DeviceName", wintypes.WCHAR * 32), ("DeviceString", wintypes.WCHAR * 128), ("StateFlags", wintypes.DWORD),
                        ("DeviceID", wintypes.WCHAR * 128), ("DeviceKey", wintypes.WCHAR * 128)]
        user, found, i = ctypes.WinDLL("user32"), [], 0
        user.EnumDisplayDevicesW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(Device), wintypes.DWORD]
        while user.EnumDisplayDevicesW(None, i, ctypes.byref(d := Device(cb=ctypes.sizeof(Device))), 0):
            i += 1
            if re.search(r"NVIDIA|AMD|Radeon|Intel", d.DeviceString) and d.DeviceID.upper().startswith("PCI"):  # no virtual ones
                found.append(d.DeviceString)
        return list(dict.fromkeys(found))

    def read(self, key: str, where: str):
        if key == "refresh":
            mode = self._mode(where, -1)
            return mode.dmDisplayFrequency if mode else None
        if key == "power":
            return self._plan()
        import winreg

        path, name = (_GAME_BAR, "AutoGameModeEnabled") if key == "game_mode" else (_CARDS, where)
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as k:
                return winreg.QueryValueEx(k, name)[0]
        except OSError:
            return None

    def set(self, key: str, where: str, value):
        if key == "refresh":
            return self._refresh(where, int(value))
        if key == "power":
            return self._plan(str(value))
        import winreg

        path, name = (_GAME_BAR, "AutoGameModeEnabled") if key == "game_mode" else (_CARDS, where)
        try:
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE) as k:
                if value is None:
                    winreg.DeleteValue(k, name)
                else:
                    winreg.SetValueEx(k, name, 0, winreg.REG_DWORD if key == "game_mode" else winreg.REG_SZ, value)
        except OSError as e:
            raise ActionError("Windows wouldn't let me change that.") from e

    @staticmethod
    def _plan(to: str = "") -> str | None:
        """The power plan in use, or have this one used."""
        import ctypes
        import uuid

        power = ctypes.WinDLL("powrprof")
        if to:
            guid = (ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID(to).bytes_le)
            if power.PowerSetActiveScheme(None, ctypes.byref(guid)):
                raise ActionError("Windows wouldn't change the power plan.")
            return to
        at = ctypes.c_void_p()
        if power.PowerGetActiveScheme(None, ctypes.byref(at)):
            return None
        try:
            return str(uuid.UUID(bytes_le=ctypes.string_at(at, 16)))
        finally:
            kernel = ctypes.WinDLL("kernel32")
            kernel.LocalFree.argtypes = [ctypes.c_void_p]
            kernel.LocalFree(at)

    def _refresh(self, name: str, hertz: int):
        import ctypes
        from ctypes import wintypes

        mode = self._mode(name, -1)
        if not mode:
            raise ActionError("That monitor isn't connected any more.")
        mode.dmDisplayFrequency, mode.dmFields = hertz, 0x400000  # only the refresh rate
        user = ctypes.WinDLL("user32")
        user.ChangeDisplaySettingsExW.argtypes = [wintypes.LPCWSTR, ctypes.c_void_p, wintypes.HWND, wintypes.DWORD, ctypes.c_void_p]
        # Tried first (2), then done and kept (1).
        if user.ChangeDisplaySettingsExW(name, ctypes.byref(mode), None, 2, None) or user.ChangeDisplaySettingsExW(name, ctypes.byref(mode), None, 1, None):
            raise ActionError("Your monitor wouldn't take that refresh rate.")


def _devmode():
    import ctypes
    from ctypes import wintypes

    class DevMode(ctypes.Structure):  # as Windows lays it out for a display
        _fields_ = [("dmDeviceName", wintypes.WCHAR * 32), ("dmSpecVersion", wintypes.WORD), ("dmDriverVersion", wintypes.WORD), ("dmSize", wintypes.WORD),
                    ("dmDriverExtra", wintypes.WORD), ("dmFields", wintypes.DWORD), ("dmPosition", wintypes.LONG * 2), ("dmDisplayOrientation", wintypes.DWORD),
                    ("dmDisplayFixedOutput", wintypes.DWORD), ("dmColor", ctypes.c_short), ("dmDuplex", ctypes.c_short), ("dmYResolution", ctypes.c_short),
                    ("dmTTOption", ctypes.c_short), ("dmCollate", ctypes.c_short), ("dmFormName", wintypes.WCHAR * 32), ("dmLogPixels", wintypes.WORD),
                    ("dmBitsPerPel", wintypes.DWORD), ("dmPelsWidth", wintypes.DWORD), ("dmPelsHeight", wintypes.DWORD), ("dmDisplayFlags", wintypes.DWORD),
                    ("dmDisplayFrequency", wintypes.DWORD), ("dmRest", wintypes.DWORD * 8)]
    mode = DevMode()
    mode.dmSize = ctypes.sizeof(DevMode)
    return mode


# ---------- what only the user can change ----------
def by_hand(card: str = "", memory_gb: float = 0) -> list[str]:
    """What helps most in a game's own menu, for this graphics card, best first."""
    scaler = "DLSS" if re.search(r"\bRTX\b", card) else "FSR" if re.search(r"Radeon|AMD", card) else "XeSS" if re.search(r"\bArc\b", card) else "FSR or XeSS"
    out = [f"{scaler}, if the game has it: Quality", "Ray tracing: off, or one step down", "Shadows: one step down", "Volumetric fog and clouds: one step down", "Reflections: one step down"]
    if 0 < memory_gb < 9:
        out.append("Textures: High at most, as your graphics card has " + f"{memory_gb:.0f} GB of memory")
    return out
