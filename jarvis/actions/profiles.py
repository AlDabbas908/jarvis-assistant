"""The user's own browser profiles, by the names they say ("open Toddle in my school profile").

A shared PC can have several people's school accounts in Chrome. So a profile is set in
config.yaml by the account it is signed in to, which belongs to one person, and it is never
guessed: if no profile here has that account, Jarvis says so instead of opening someone else's.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from ..mac import IS_MAC
from . import apps as names

# Browser: its user data folder (under %LOCALAPPDATA%) and program (under Program Files or %LOCALAPPDATA%).
BROWSERS = {
    "chrome": (r"Google\Chrome\User Data", r"Google\Chrome\Application\chrome.exe"),
    "edge": (r"Microsoft\Edge\User Data", r"Microsoft\Edge\Application\msedge.exe"),
    "brave": (r"BraveSoftware\Brave-Browser\User Data", r"BraveSoftware\Brave-Browser\Application\brave.exe"),
}
_ON_A_MAC = {"chrome": ("Google/Chrome", "Google Chrome"), "edge": ("Microsoft Edge", "Microsoft Edge"),
             "brave": ("BraveSoftware/Brave-Browser", "Brave Browser")}  # its data folder and its app
_OWN = r"(?:my |the |your |(?:the )?user(?:'? ?s)? )?"  # a model may write "the user's school profile"
_KIND = r"(?:(?:google |chrome |edge |browser )?(?:profile|account)|chrome|edge|browser)"


@dataclass
class Profile:
    name: str               # what the user calls it: "school"
    account: str            # the email address it is signed in to
    browser: str = "chrome"
    sites: tuple[str, ...] = ()  # opened in this profile even when it isn't mentioned


class Profiles:
    def __init__(self, profiles: list[Profile] = ()):
        self.all = list(profiles)

    @classmethod
    def from_config(cls, section: dict | None) -> "Profiles":
        out = []
        for name, p in (section or {}).items():
            account = str((p or {}).get("account", "")).strip().lower()
            browser = str((p or {}).get("browser", "chrome")).lower()
            if "@" not in account:
                raise ValueError(f"actions: profiles: {name}: needs account, the email address it is signed in to.")
            if browser not in BROWSERS:
                raise ValueError(f"actions: profiles: {name}: browser must be one of {sorted(BROWSERS)}.")
            out.append(Profile(names._norm(str(name)), account, browser,
                               tuple(str(s).lower().strip() for s in p.get("sites") or [])))
        return cls(out)

    def match(self, what: str) -> tuple[Profile, str] | None:
        """(profile, address or "") for "school profile", "Toddle in my school profile" or "school Gmail"."""
        q = re.sub(r" (web ?site|site)$", "", names._norm(what))
        for p in self.all:
            n = re.escape(p.name)
            if re.fullmatch(rf"{_OWN}{n} {_KIND}|(?:google )?(?:chrome|edge|browser) (?:in|on|with|using|as) {_OWN}{n}(?: {_KIND})?", q):
                return p, ""
            m = re.fullmatch(rf"(.+?) (?:in|on|with|using|from) {_OWN}{n} {_KIND}", q)
            # The address as it was said: _norm would take the dots out of it.
            said = re.split(r"\s+(?:in|on|with|using|from)\s+", what.strip(), maxsplit=1, flags=re.I)[0]
            url = (names.find_website(m.group(1)) or names.find_website(said)) if m else None
            if not m and (m := re.fullmatch(rf"{_OWN}{n} (.+)", q)):
                url = names.find_website(m.group(1))
            if url:
                return p, url
        return None

    def for_url(self, url: str) -> Profile | None:
        host = (urlsplit(url).hostname or "").lower()
        return next((p for p in self.all for s in p.sites if host == s or host.endswith("." + s)), None)

    def about(self) -> str:
        """For the models: which profiles are the user's, and that no other will do."""
        if not self.all:
            return ""
        mine = "; ".join(f"\"{p.name}\" is the {p.browser.title()} profile signed in as {p.account}"
                         + (f" (used for {', '.join(p.sites)})" if p.sites else "") for p in self.all)
        return (f"The user's own browser profiles: {mine}. Other profiles on this PC, even with the same school or "
                "name on them, belong to other people: never open or switch to one of those instead.")


def find_profile(p: Profile, data: Path) -> str | None:
    """The folder name ("Profile 4") of the browser profile signed in to the account."""
    try:
        cache = json.loads((data / "Local State").read_text(encoding="utf-8"))["profile"]["info_cache"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return next((folder for folder, info in cache.items()
                 if str((info or {}).get("user_name", "")).lower() == p.account), None)


def command(p: Profile, url: str = "") -> list[str] | None:
    """The command that opens `url`, or a new window, in the profile. None if it isn't on this PC."""
    if IS_MAC:
        folder, name = _ON_A_MAC[p.browser]
        found = find_profile(p, Path.home() / "Library/Application Support" / folder)
        exe = next((e for root in ("/Applications", "~/Applications") if (e := Path(root).expanduser() / f"{name}.app/Contents/MacOS/{name}").exists()), None)
        return [str(exe), f"--profile-directory={found}", *([url] if url else [])] if found and exe else None
    data, program = BROWSERS[p.browser]
    local = os.environ.get("LOCALAPPDATA", "")
    folder = find_profile(p, Path(local) / data)
    exe = next((e for root in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")
                if (e := Path(os.environ.get(root, "")) / program).exists()), None)
    return [str(exe), f"--profile-directory={folder}", *([url] if url else [])] if folder and exe else None


def open_in(p: Profile, url: str = "") -> None:
    from .pc import ActionError

    args = command(p, url)
    if not args:
        raise ActionError(f"I can't find your {p.name} profile in {p.browser.title()} on this PC, so I haven't opened anyone else's.")
    try:
        subprocess.Popen(args)
    except OSError as e:
        raise ActionError(f"{p.browser.title()} wouldn't open: {e.strerror or e}.") from e
