"""Dark mode and the desktop's picture, with no settings window: "turn on dark mode", "make this my wallpaper".

Windows keeps both in the user's own settings, and is told that they changed. On a Mac, dark mode goes through System Events (macOS
asks once whether he may) and the picture through AppKit. What was there before is written down, so "undo that" brings it back.
"""
from __future__ import annotations

import os
import re
import sys
import uuid
from pathlib import Path

from . import file_io
from .actions.pc import ActionError
from .actions.runner import Action, plain, tidy
from .file_jobs import _THESE, _file, _of_photos
from .mac import IS_MAC, osa

IS_WINDOWS = sys.platform == "win32"
_KEY = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
_MODE = r"(?:the |my )?(?P<which>dark|light|night|black|bright)(?:er)? (?:mode|theme)"
_ON_WHAT = r"(?: (?:on|for) (?:my |the |this )?(?:pc|computer|mac|laptop|windows|system))?"
_DARK = [re.compile(p + _ON_WHAT, re.I) for p in (
    rf"(?:turn|switch|put|set|enable|activate|go|use|change|make)(?: (?:on|to|into|in|back|everything|it|my (?:pc|computer|mac|laptop)|windows|over))* {_MODE}(?: (?P<off>on|off))?",
    rf"(?P<not>turn off|switch off|disable|deactivate|get out of|leave|exit) {_MODE}", rf"{_MODE}(?: (?P<off>on|off))?(?: please)?")]
_IS_IT = re.compile(r"(?:is|am i (?:in|on|using)) (?:my (?:pc|computer|mac) (?:in |on )?)?(?:the )?(?:dark|light) mode(?: on| off)?", re.I)
_PAPER = r"(?:(?:my |the )?(?:desktop )?(?:wall ?paper|(?:desktop|computer|pc|mac|screen) (?:background|picture)|background(?: picture| image)?)|(?:the )?background (?:of|on) my (?:desktop|pc|computer|mac))"
_PICTURE = [re.compile(p, re.I) for p in (
    rf"(?:make|set|use|put|have) (?P<what>.+?) (?:(?:as|to be|for|on) )?{_PAPER}",
    rf"(?:change|set|switch|make) {_PAPER} (?:to|into|as) (?P<what>.+)")]
_PHOTO = re.compile(r"\b(?:photos?|pictures?|images?|pics?|screen ?shots?|wallpapers?|(?:jpe?g|png|heic))\b", re.I)
_SHOWS = {".jpg", ".jpeg", ".png", ".bmp"}  # what every Windows since 7 takes as it is


def understand(text: str) -> tuple[Action, bool] | None:
    said = re.sub(r"^(?:(?:can|could|would) you |i want (?:you to )?|let's |please )+", "", tidy(plain(text)), flags=re.I)
    if _IS_IT.fullmatch(said):
        return Action("desktop_look", target="status"), True
    for p in _DARK:
        m = p.fullmatch(said)
        if m:
            g = m.groupdict()
            dark = m["which"].lower() in ("dark", "night", "black")
            if g.get("not") or (g.get("off") or "").lower() == "off":
                dark = not dark
            return Action("desktop_look", target="dark" if dark else "light"), True
    for p in _PICTURE:
        m = p.fullmatch(said)
        if m and not re.search(r"\b(?:yourself|you|jarvis|colou?r|black|white|blue|red|green|something|music|song|noise)\b", m["what"], re.I) and \
                (_PHOTO.search(m["what"]) or re.fullmatch(_THESE, m["what"], re.I)):
            return Action("desktop_look", target="background", text=m["what"]), bool(_PHOTO.search(m["what"]))
    return None


class System:
    """What Windows or the Mac keeps."""

    def dark(self) -> bool:
        if IS_MAC:
            return osa('tell application "System Events" to return dark mode of appearance preferences') == "true"
        if not IS_WINDOWS:
            raise ActionError("I can only do that on Windows or a Mac.")
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _KEY) as key:
                return winreg.QueryValueEx(key, "AppsUseLightTheme")[0] == 0
        except OSError:  # never changed
            return False

    def set_dark(self, on: bool):
        if IS_MAC:
            osa(f'tell application "System Events" to set dark mode of appearance preferences to {"true" if on else "false"}')
            return
        if not IS_WINDOWS:
            raise ActionError("I can only do that on Windows or a Mac.")
        import ctypes
        import winreg

        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _KEY) as key:
            for name in ("AppsUseLightTheme", "SystemUsesLightTheme"):
                winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, 0 if on else 1)
        # Everything open is told, and a program that has hung isn't waited for.
        ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x1A, 0, ctypes.c_wchar_p("ImmersiveColorSet"), 2, 500, ctypes.byref(ctypes.c_size_t()))

    def picture(self) -> list[str]:
        """The desktop's picture, on a Mac one for each screen."""
        if IS_MAC:
            from AppKit import NSScreen, NSWorkspace

            urls = [NSWorkspace.sharedWorkspace().desktopImageURLForScreen_(s) for s in NSScreen.screens()]
            return [str(u.path()) if u else "" for u in urls]
        if not IS_WINDOWS:
            raise ActionError("I can only do that on Windows or a Mac.")
        import ctypes

        path = ctypes.create_unicode_buffer(1024)
        ctypes.windll.user32.SystemParametersInfoW(0x73, len(path), path, 0)  # SPI_GETDESKWALLPAPER
        return [path.value]

    def set_picture(self, paths: list[str]):
        if IS_MAC:
            from AppKit import NSScreen, NSWorkspace
            from Foundation import NSURL

            for i, screen in enumerate(NSScreen.screens()):
                path = paths[min(i, len(paths) - 1)]
                ok, _ = NSWorkspace.sharedWorkspace().setDesktopImageURL_forScreen_options_error_(NSURL.fileURLWithPath_(path), screen, {}, None) if path else (True, None)
                if not ok:
                    raise ActionError("macOS wouldn't take that picture for the desktop.")
            return
        if not IS_WINDOWS:
            raise ActionError("I can only do that on Windows or a Mac.")
        import ctypes

        if not ctypes.windll.user32.SystemParametersInfoW(20, 0, paths[0], 3):  # SPI_SETDESKWALLPAPER, kept and told to everyone
            raise ActionError("Windows wouldn't take that picture for the desktop.")


class DesktopLook:
    def __init__(self, jobs=None, keep: Path | None = None, user: str = "sir", system=None):
        """jobs: file_jobs.FileJobs, to find the picture. keep: a folder of his own for a copy of it, so that moving the photo doesn't empty the desktop."""
        self.jobs, self.keep, self.user, self.system = jobs, keep, user, system or System()
        self.deeds = None

    def understand(self, text: str) -> Action | None:
        got = understand(text)
        return got[0] if got and (got[1] or self.jobs and self.jobs._selected()) else None

    def act(self, target: str, text: str = "") -> str:
        t = target.strip().lower()
        if t == "status":
            return f"It's in {'dark' if self.system.dark() else 'light'} mode, {self.user}."
        if t in ("dark", "light"):
            was = self.system.dark()
            if was == (t == "dark"):
                return f"It's in {t} mode already, {self.user}."
            self.system.set_dark(t == "dark")
            self._did(f"switched to {t} mode", {"do": "look", "dark": [was, not was]}, f"It's back in {'dark' if was else 'light'} mode.")
            return f"{t.capitalize()} mode, {self.user}."
        if t != "background":
            raise ActionError("I can switch between dark and light mode, or change the picture on your desktop.")
        if self.jobs is None:
            raise ActionError("Working on your files is switched off in my settings.")
        what = re.sub(r"\bwallpapers?\b", "picture", tidy(text), flags=re.I) or "this"
        return self.jobs._find(what, self._background)

    def _background(self, paths: list[Path]) -> str:
        paths = _of_photos(paths)
        if len(paths) != 1:
            raise ActionError("Which one? I can only put up one picture. Select it in its folder, then ask me again." if paths else "That isn't a picture.")
        was = self.system.picture()
        mine = self._copy(paths[0])
        self.system.set_picture([str(mine)])
        self._did(f"put {paths[0].name} on your desktop", {"do": "look", "picture": [was, [str(mine)]]}, "Your old desktop picture is back.")
        return f"Done, {self.user}. {_file(paths[0]).said} is on your desktop."

    def _copy(self, p: Path) -> Path:
        if self.keep is None:
            return p
        self.keep.mkdir(parents=True, exist_ok=True)
        to = self.keep / f"{uuid.uuid4().hex[:8]}{p.suffix.lower() if p.suffix.lower() in _SHOWS or IS_MAC else '.jpg'}"  # a new name each time, or macOS shows the old one
        if to.suffix == p.suffix.lower():
            file_io.copy(p, to)
            return to
        from PIL import Image, ImageOps

        try:
            with Image.open(file_io.ready(p)) as im, file_io.staged(to) as part:
                ImageOps.exif_transpose(im).convert("RGB").save(part, quality=94)
        except (OSError, ValueError, Image.DecompressionBombError) as e:
            raise ActionError(f"I can't use a {p.suffix[1:].upper()} as the desktop picture. A JPG or a PNG works.") from e
        return to

    def back(self, how: dict):
        """For "undo that", as long as nobody has changed it since."""
        if "dark" in how:
            if self.system.dark() != how["dark"][1]:
                raise ActionError("It has been switched since, so I've left it.")
            return self.system.set_dark(how["dark"][0])
        was, now = how["picture"]
        if [os.path.normcase(p) for p in self.system.picture()[:1]] != [os.path.normcase(p) for p in now[:1]]:
            raise ActionError("Your desktop picture has been changed since, so I've left it.")
        if any(p and not os.path.exists(p) for p in was):
            raise ActionError("The old picture isn't on the disk any more, so I've left the new one.")
        self.system.set_picture(was)

    def _did(self, what: str, how: dict, back: str):
        if self.deeds:
            self.deeds.did(what, how, back=back)


def make_desktop_look(cfg, jobs) -> DesktopLook | None:
    if not (cfg.raw.get("desktop_look") or {}).get("enabled", True):
        return None
    return DesktopLook(jobs, cfg.path(cfg.codex.get("workspace", "./workspace")) / "desktop picture", cfg.raw.get("user_name", "sir"))
