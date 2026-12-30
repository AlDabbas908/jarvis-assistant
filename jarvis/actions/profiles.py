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

from .. import failures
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
    folder: str = ""        # for one that isn't signed in to any account


ANY_PROFILE = "a browser profile"
PICK_A_PROFILE = re.compile(rf"(?:open|choose|pick|select|switch|change)(?: me)? (?:a|another|a different|one of my) {_KIND.replace('|chrome|edge|browser', '')}|"
                            r"open (?:up )?(?:google )?(?:chrome|edge|brave) and (?:let me )?(?:choose|pick|select) (?:a|my|the) profile|"
                            r"(?:what|which|list|show me) (?:my |the )?(?:chrome |edge |browser )?profiles(?: (?:do i have|are there|have i got))?(?: in (?:chrome|edge|brave))?")
_NAMED = re.compile(rf"(?:(?P<site>.+?) (?:in|on|with|using|from) )?{_OWN}(?P<name>(?!(?:the|my|a|an|this|that|his|her|their)\b)[\w+# ]+?) (?:(?:google )?(?P<browser>chrome|edge|brave|browser) )?profile")


@dataclass
class Unset:
    """A profile that was asked for and that nobody has said is the user's."""
    name: str
    browser: str
    found: list             # of Profile
    site: str = ""
    url: str = ""
    any: bool = False       # no name was said


class Profiles:
    def __init__(self, profiles: list[Profile] = (), kept: Path | None = None):
        """kept: where the ones the user has said are theirs are remembered."""
        self.all, self.kept, self.there = list(profiles), kept, There()
        try:
            said = json.loads(kept.read_text(encoding="utf-8")) if kept else []
            self.all += [Profile(p["name"], p["account"], p["browser"], (), p["folder"]) for p in said
                         if p["browser"] in BROWSERS and p["name"] not in {q.name for q in self.all}]
        except (OSError, ValueError, KeyError, TypeError):
            pass  # none yet

    def keep(self, p: Profile):
        """The user has said that this one is theirs, so it is opened without asking from now on."""
        if any(q.name == p.name for q in self.all):
            return  # that name is another one's: this was for once
        self.all.append(p)
        if self.kept:
            try:
                before = json.loads(self.kept.read_text(encoding="utf-8")) if self.kept.exists() else []
                self.kept.write_text(json.dumps([*before, {"name": p.name, "account": p.account, "browser": p.browser, "folder": p.folder}], indent=1), encoding="utf-8")
            except (OSError, ValueError):
                pass  # still remembered until he's closed

    def unset(self, what: str) -> Unset | None:
        """What was asked for, if it is a browser profile by its own name, or any at all, that isn't known to be the user's."""
        q = names._norm(what)
        if q == ANY_PROFILE:
            browser = self.there.browser()
            found = self.there.all(browser)
            return Unset("", browser, found, any=True) if found else None
        m = _NAMED.fullmatch(re.sub(r" (web ?site|site)$", "", q))
        if not m or self.match(what):
            return None
        said = re.split(r"\s+(?:in|on|with|using|from)\s+", what.strip(), maxsplit=1, flags=re.I)[0] if m["site"] else ""
        bare = re.fullmatch(r"(?:google )?(chrome|edge|brave|browser)", m["site"] or "")
        url = "" if not m["site"] or bare else names.find_website(m["site"]) or names.find_website(said)
        if url is None:
            return None  # "the photo on my Instagram profile"
        browser = next((b for b in (m["browser"], bare and bare[1]) if b in BROWSERS), None) or self.there.browser()
        if not self.there.all(browser):
            return None
        return Unset(m["name"], browser, self.there.named(m["name"], browser), said if url else "", url or "")

    @classmethod
    def from_config(cls, section: dict | None, kept: Path | None = None) -> "Profiles":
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
        return cls(out, kept)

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
        mine = "; ".join(f"\"{p.name}\" is the {p.browser.title()} profile {f'signed in as {p.account}' if p.account else 'that has no account'}"
                         + (f" (used for {', '.join(p.sites)})" if p.sites else "") for p in self.all)
        return (f"The user's own browser profiles: {mine}. Other profiles on this PC, even with the same school or "
                "name on them, belong to other people: never open or switch to one of those instead. If the user "
                "names another one, use open with its name and nothing else: they are then asked whether it is theirs.")


class There:
    """The profiles there are in the browsers on this computer, whoever's they are."""

    def all(self, browser: str) -> list[Profile]:
        return [Profile(names._norm(str((info or {}).get("name") or folder)), str((info or {}).get("user_name") or "").lower(), browser, (), folder)
                for folder, info in _cache(data_folder(browser)).items()]

    def browser(self) -> str:
        """Chrome, unless only another one has any."""
        return next((b for b in BROWSERS if self.all(b)), "chrome")

    def named(self, name: str, browser: str) -> list[Profile]:
        """By the name it has in the browser, else by a word of it, else by the start of the address."""
        all_ = self.all(browser)
        for fits in (lambda p: p.name == name, lambda p: f" {name} " in f" {p.name} ", lambda p: p.account and name.replace(" ", "") == p.account.split("@")[0]):
            if (found := [p for p in all_ if fits(p)]):
                return found
        return []

    @staticmethod
    def called(found: list[Profile]) -> list[str]:
        """What to call each: its name, with its address where two have the same."""
        every = [p.name for p in found]
        return [f"{p.name}, signed in as {p.account}," if every.count(p.name) > 1 and p.account else p.name for p in found]

    def picked(self, said: str, found: list[Profile]) -> Profile | None:
        q = re.sub(rf"^(?:(?:open|use|pick|the|my|um|uh|ok|okay|yes) )+|(?: (?:please|one|{_KIND}))+$", "", names._norm(said))
        first = q.split(" ")[0] if q else ""
        if q in _ORDER or first == "number" and q.split(" ")[-1] in _ORDER:
            n = _ORDER[q.split(" ")[-1]]
            return found[n] if n < len(found) else None
        fits = [p for p in found if p.name == q] or [p for p in found if q and f" {q} " in f" {p.name} "] or \
            [p for p in found if p.account and p.account in said.lower() or q and q.replace(" ", "") == p.account.split("@")[0]]
        return fits[0] if len(fits) == 1 else None


_ORDER = {w: n for n, ws in enumerate(("first 1 one", "second 2 two", "third 3 three", "fourth 4 four", "fifth 5 five", "sixth 6 six", "seventh 7 seven",
                                       "eighth 8 eight", "ninth 9 nine", "tenth 10 ten")) for w in ws.split()} | {"last": -1}


def _cache(data: Path) -> dict:
    try:
        cache = json.loads((data / "Local State").read_text(encoding="utf-8"))["profile"]["info_cache"]
        return cache if isinstance(cache, dict) else {}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def data_folder(browser: str) -> Path:
    if IS_MAC:
        return Path.home() / "Library/Application Support" / _ON_A_MAC[browser][0]
    return Path(os.environ.get("LOCALAPPDATA", "")) / BROWSERS[browser][0]


def find_profile(p: Profile, data: Path) -> str | None:
    """The folder name ("Profile 4") of the browser profile signed in to the account."""
    cache = _cache(data)
    if p.folder in cache and str((cache[p.folder] or {}).get("user_name", "")).lower() == p.account:
        return p.folder
    if not p.account:
        return None
    return next((folder for folder, info in cache.items()
                 if str((info or {}).get("user_name", "")).lower() == p.account), None)


def command(p: Profile, url: str = "") -> list[str] | None:
    """The command that opens `url`, or a new window, in the profile. None if it isn't on this PC."""
    if IS_MAC:
        name = _ON_A_MAC[p.browser][1]
        found = find_profile(p, data_folder(p.browser))
        exe = next((e for root in ("/Applications", "~/Applications") if (e := Path(root).expanduser() / f"{name}.app/Contents/MacOS/{name}").exists()), None)
        return [str(exe), f"--profile-directory={found}", *([url] if url else [])] if found and exe else None
    program = BROWSERS[p.browser][1]
    folder = find_profile(p, data_folder(p.browser))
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
        raise ActionError(f"{p.browser.title()} wouldn't open. {failures.caught(e)}") from e
