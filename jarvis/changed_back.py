"""Putting back what changed on this PC, as far as that is safe: a program that now starts with it, the power plan, a screen's mode, a proxy.

Each of these is one switch the user has in Windows too, and going back is the same switch the other way, so "undo that" can turn it once more.
Uninstalling a program, a driver or a Windows update isn't among them: that can't be taken back, so he only opens the page where the user can.
Nothing is changed that has been changed again since, and each one is read again afterwards.
"""
from __future__ import annotations

import re
import subprocess
from datetime import datetime, timezone

from .actions.pc import ActionError
from .pc_state import _PROXY, APPROVED, NO_WINDOW, Change, same_mode, screen_modes, switched_off

SINCE = "That has been changed again since, so I've left it."
_GUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
_MODE = re.compile(r"(\d{3,5}) by (\d{3,5}) at (\d{2,3}) hertz")
# Where Windows keeps the rest. The user does it there.
PAGES = {"windows": ("ms-settings:windowsupdate-history", "Settings, Windows Update, Update history, Uninstall updates"),
         "driver": ("devmgmt.msc", "Device Manager, the device's Properties, Driver, Roll Back"),
         "program": ("ms-settings:appsfeatures", "Settings, Apps"), "app": ("ms-settings:appsfeatures", "Settings, Apps"),
         "starts": ("ms-settings:startupapps", "Task Manager, Startup")}


def question(c: Change) -> str:
    """What he asks before putting it back, or "" if that is for the user."""
    if c.back:
        return ""
    if c.kind == "starts" and c.what == "on" and c.key.startswith("HKCU|"):  # one for every user of the PC needs an administrator
        return f"Shall I stop {c.name} starting with your PC?"
    if c.kind != "setting":
        return ""
    if c.key == "power" and _GUID.fullmatch(c.was.partition("|")[2]):
        return f"Shall I go back to {_plan(c.was)}?"
    if c.key.startswith("screen ") and _MODE.fullmatch(c.was):
        return f"Shall I set it back to {c.was}?"
    if c.key in ("proxy", "proxy script") and (c.was, c.now) == ("off", "on"):
        return f"Shall I switch {c.name} off again?"
    return ""


def _plan(value: str) -> str:
    return f"the {value.partition('|')[0]} plan"


def where(c: Change) -> str:
    """For the display: how it can be put back."""
    if c.back:
        return "Put back"
    if question(c):
        return "I can"
    if c.kind == "windows" and c.what != "added" or c.kind != "starts" and c.what == "removed" or c.kind in ("program", "app") and c.what == "updated":
        return ""
    return PAGES[c.kind][1] if c.kind in PAGES and not (c.kind == "starts" and c.what == "off") else ""


class Back:
    def __init__(self, registry, run=subprocess.run, screens=screen_modes):
        self.registry, self.run, self.screens = registry, run, screens

    def put(self, c: Change) -> tuple[str, dict]:
        """Put it back as it was. (what he did, for after "I ...", and how to undo that)"""
        if not question(c):
            raise ActionError("That one I can't put back.")
        if c.kind == "starts":
            return f"stopped {c.name} starting with your PC", self.start(c.key, on=False)
        if c.key == "power":
            self.power(c.was, was=c.now)
            return f"put your power plan back to {c.was.partition('|')[0]}", {"power": c.now, "was": c.was}
        if c.key.startswith("screen "):
            self.screen(c.key[7:], c.was, was=c.now)
            return f"set your screen back to {c.was}", {"screen": c.key[7:], "to": c.now, "was": c.was}
        script = c.key == "proxy script"
        return f"switched {c.name} off", self.proxy("AutoConfigURL" if script else "ProxyEnable", None if script else 0)

    def undo(self, how: dict):
        if "start" in how:
            self._approve(how["start"], bytes.fromhex(how["raw"]) if how.get("raw") else None, expect=False)
        elif "power" in how:
            self.power(how["power"], was=how["was"])
        elif "screen" in how:
            self.screen(how["screen"], how["to"], was=how["was"])
        else:
            if self.registry.values("HKCU", _PROXY).get(how["proxy"]):
                raise ActionError(SINCE)
            self.registry.put("HKCU", _PROXY, how["proxy"], how["to"])
            _tell_programs()

    # ---------- one of each ----------
    def start(self, key: str, on: bool) -> dict:
        """The switch in Task Manager's Startup list, by the key it has in pc_state.starts()."""
        hive, group, name = key.split("|", 2)
        was = self.registry.values(hive, f"{APPROVED}\\{group}").get(name)
        if switched_off(was) is not on:
            raise ActionError(SINCE)
        now = int((datetime.now(timezone.utc) - datetime(1601, 1, 1, tzinfo=timezone.utc)).total_seconds() * 10 ** 7)
        self._approve(key, b"\x02" + bytes(11) if on else b"\x03\0\0\0" + now.to_bytes(8, "little"), expect=not on)
        return {"start": key, "raw": was.hex() if isinstance(was, bytes) else ""}

    def _approve(self, key: str, raw: bytes | None, expect: bool):
        """expect: whether it is on now."""
        hive, group, name = key.split("|", 2)
        where_ = f"{APPROVED}\\{group}"
        if switched_off(self.registry.values(hive, where_).get(name)) is expect:
            raise ActionError(SINCE)
        try:
            self.registry.put(hive, where_, name, raw)
        except PermissionError as e:
            raise ActionError("It starts for everyone who uses this PC, so Windows wants an administrator to change that. It's in Task Manager, under Startup.") from e
        if switched_off(self.registry.values(hive, where_).get(name)) is not switched_off(raw):
            raise ActionError("Windows didn't take that. You can switch it in Task Manager, under Startup.")

    def _scheme(self) -> str:
        from .pc_state import _POWER

        return str(self.registry.values("HKLM", _POWER).get("ActivePowerScheme") or "").casefold()

    def power(self, to: str, was: str):
        guid = to.partition("|")[2]
        if not _GUID.fullmatch(guid) or self._scheme() != was.partition("|")[2]:
            raise ActionError(SINCE)
        self.run(["powercfg", "/setactive", guid], capture_output=True, timeout=15, creationflags=NO_WINDOW)
        if self._scheme() != guid:
            raise ActionError("Windows wouldn't change the power plan. That plan may be gone, or an app on this PC may be holding it.")

    def screen(self, device: str, to: str, was: str):
        if not same_mode(self.screens().get(device), was):
            raise ActionError(SINCE)
        w, h, hertz = map(int, _MODE.fullmatch(to).groups())
        set_screen(device.partition("|")[0], w, h, hertz)
        if not same_mode(self.screens().get(device), to):
            raise ActionError("Windows wouldn't give your screen that mode.")

    def proxy(self, name: str, to) -> dict:
        was = self.registry.values("HKCU", _PROXY).get(name)
        if not was:
            raise ActionError(SINCE)
        self.registry.put("HKCU", _PROXY, name, to)
        if self.registry.values("HKCU", _PROXY).get(name):
            raise ActionError("Windows didn't take that. It's in Settings, Network, Proxy.")
        _tell_programs()
        return {"proxy": name, "to": was}


def set_screen(device: str, w: int, h: int, hertz: int):
    """Only a mode this screen says it has, and that Windows says would work."""
    import win32api
    import win32con

    i = 0
    while True:
        try:
            m = win32api.EnumDisplaySettings(device, i)
        except Exception as e:
            raise ActionError("Your screen doesn't offer that mode any more.") from e
        if (m.PelsWidth, m.PelsHeight, m.DisplayFrequency) == (w, h, hertz) and m.BitsPerPel == 32:
            break
        i += 1
    m.Fields = win32con.DM_PELSWIDTH | win32con.DM_PELSHEIGHT | win32con.DM_DISPLAYFREQUENCY
    if win32api.ChangeDisplaySettingsEx(device, m, win32con.CDS_TEST) != win32con.DISP_CHANGE_SUCCESSFUL or \
            win32api.ChangeDisplaySettingsEx(device, m, win32con.CDS_UPDATEREGISTRY) != win32con.DISP_CHANGE_SUCCESSFUL:
        raise ActionError("Windows wouldn't give your screen that mode.")


def _tell_programs():
    """So that open programs look at the proxy again."""
    try:
        import ctypes

        for option in (39, 37):  # the settings changed, and read them again
            ctypes.windll.wininet.InternetSetOptionW(0, option, 0, 0)
    except (AttributeError, OSError):
        pass
