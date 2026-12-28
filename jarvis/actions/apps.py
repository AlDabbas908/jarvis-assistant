"""Find the app, folder, setting or website the user means by name ("open spotify")."""
from __future__ import annotations

import difflib
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

# Short names people say, mapped to the name Windows lists the app under.
APP_ALIASES = {
    "word": "Word", "excel": "Excel", "powerpoint": "PowerPoint", "outlook": "Outlook",
    "onenote": "OneNote", "teams": "Microsoft Teams", "chrome": "Google Chrome",
    "google chrome": "Google Chrome", "edge": "Microsoft Edge", "firefox": "Firefox",
    "file explorer": "File Explorer", "explorer": "File Explorer", "files": "File Explorer",
    "my files": "File Explorer", "calculator": "Calculator", "calc": "Calculator",
    "notepad": "Notepad", "paint": "Paint", "camera": "Camera", "photos": "Photos",
    "settings": "Settings", "windows settings": "Settings", "task manager": "Task Manager", "terminal": "Terminal",
    "command prompt": "Command Prompt", "cmd": "Command Prompt", "powershell": "Windows PowerShell",
    "control panel": "Control Panel", "snipping tool": "Snipping Tool", "clock": "Clock",
    "store": "Microsoft Store", "microsoft store": "Microsoft Store", "vs code": "Visual Studio Code",
    "vscode": "Visual Studio Code", "code": "Visual Studio Code", "whatsapp": "WhatsApp",
}

# Fallback commands when an app isn't in the Start menu list (built into Windows).
BUILTIN = {
    "File Explorer": "explorer.exe", "Calculator": "calc.exe", "Notepad": "notepad.exe",
    "Paint": "mspaint.exe", "Task Manager": "taskmgr.exe", "Command Prompt": "cmd.exe",
    "Windows PowerShell": "powershell.exe", "Control Panel": "control.exe",
    "Settings": "ms-settings:", "Snipping Tool": "ms-screenclip:", "Camera": "microsoft.windows.camera:",
    "Microsoft Store": "ms-windows-store:", "Clock": "ms-clock:", "Photos": "ms-photos:",
    "Outlook": "outlook.exe",
}

WEBSITES = {
    "youtube": "https://www.youtube.com", "google": "https://www.google.com",
    "gmail": "https://mail.google.com", "chatgpt": "https://chatgpt.com",
    "netflix": "https://www.netflix.com", "github": "https://github.com",
    "instagram": "https://www.instagram.com", "facebook": "https://www.facebook.com",
    "twitter": "https://x.com", "x": "https://x.com", "reddit": "https://www.reddit.com",
    "google maps": "https://maps.google.com", "maps": "https://maps.google.com",
    "google translate": "https://translate.google.com", "translate": "https://translate.google.com",
    "classroom": "https://classroom.google.com", "google classroom": "https://classroom.google.com",
    "google drive": "https://drive.google.com", "drive": "https://drive.google.com",
    "outlook web": "https://outlook.office.com/mail/", "outlook online": "https://outlook.office.com/mail/",
    "amazon": "https://www.amazon.com", "wikipedia": "https://www.wikipedia.org",
    "linkedin": "https://www.linkedin.com", "tiktok": "https://www.tiktok.com",
    "twitch": "https://www.twitch.tv", "whatsapp web": "https://web.whatsapp.com",
    "spotify web": "https://open.spotify.com", "toddle": "https://web.toddleapp.com",
}

# explorer.exe understands these shell: names, and follows OneDrive folder moves.
FOLDERS = {
    "downloads": "shell:Downloads", "download": "shell:Downloads",
    "documents": "shell:Personal", "document": "shell:Personal", "my documents": "shell:Personal",
    "desktop": "shell:Desktop", "pictures": "shell:My Pictures", "photos folder": "shell:My Pictures",
    "music": "shell:My Music", "videos": "shell:My Video", "screenshots": "shell:Screenshots",
    "recycle bin": "shell:RecycleBinFolder", "bin": "shell:RecycleBinFolder", "trash": "shell:RecycleBinFolder",
    "this pc": "shell:MyComputerFolder", "my computer": "shell:MyComputerFolder", "home": "shell:Profile",
}

SETTINGS = {
    "wifi": "network-wifi", "wi fi": "network-wifi", "network": "network", "internet": "network",
    "bluetooth": "bluetooth", "display": "display", "screen": "display", "brightness": "display", "sound": "sound",
    "audio": "sound", "apps": "appsfeatures", "update": "windowsupdate", "windows update": "windowsupdate",
    "updates": "windowsupdate", "battery": "batterysaver", "power": "powersleep",
    "notifications": "notifications", "privacy": "privacy", "storage": "storagesense",
    "mouse": "mousetouchpad", "keyboard": "typing", "wallpaper": "personalization-background",
    "background": "personalization-background", "personalization": "personalization",
    "default apps": "defaultapps", "accounts": "yourinfo", "time": "dateandtime",
    "date and time": "dateandtime", "language": "regionlanguage", "printers": "printers",
    "camera": "privacy-webcam", "microphone": "privacy-microphone", "mic": "privacy-microphone",
    "dynamic lighting": "personalization-lighting",
}


VAULT_ALIASES = {"econ": "economics", "comp sci": "computer science", "cs": "computer science", "maths": "math aa", "math": "math aa",
                 "business": "business management", "chem": "chemistry", "bio": "biology", "arabic": "arabic b", "ee": "extended essay",
                 "gp": "global politics", "theory of knowledge": "tok"}


def _norm(name: str) -> str:
    name = name.lower().replace("&", " and ")
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s+#]", " ", name)).strip()


def find_app(query: str, apps: list[dict]) -> dict | None:
    """Best match for `query` among Start menu apps ({"Name", "AppID"}), or None."""
    q = _norm(APP_ALIASES.get(_norm(query), query))
    if not q:
        return None
    named = [(a, _norm(a.get("Name", ""))) for a in apps if a.get("Name")]
    for a, n in named:  # exact name
        if n == q:
            return a
    # Name starts with the words said ("spotify" -> "Spotify Music"); shortest wins.
    starts = [(len(n), a) for a, n in named if n.startswith(q + " ")]
    if starts:
        return min(starts, key=lambda t: t[0])[1]
    # The words said appear whole in the name ("word" -> "Microsoft Word").
    whole = [(len(n), a) for a, n in named if re.search(rf"\b{re.escape(q)}\b", n)]
    if whole and len(q) >= 3:
        return min(whole, key=lambda t: t[0])[1]
    # The maker said first, where the Start menu leaves it out ("Microsoft Word" -> "Word").
    maker, _, rest = q.partition(" ")
    if maker in ("microsoft", "ms", "google", "adobe") and rest:
        for a, n in named:
            if n == rest:
                return a
    close = difflib.get_close_matches(q, [n for _, n in named], n=1, cutoff=0.82)
    if close:
        return next(a for a, n in named if n == close[0])
    return None


_SPELT = {"youtube": "YouTube", "chatgpt": "ChatGPT", "github": "GitHub", "linkedin": "LinkedIn", "tiktok": "TikTok"}


def _consonants(word: str) -> Counter:
    return Counter(re.sub(r"[^a-z]|[aeiouyhw]", "", re.sub(r"(.)\1", r"\1", word)))


def closest(query: str, apps: list[dict], least: float = 0.75, sites: bool = True) -> str | None:
    """The app or site that sounds most like a name that wasn't found ("Taldun" -> "Toddle"),
    for "Did you mean ...?". None when nothing is close. least: how alike they must be. sites: whether it may be a site."""
    q = re.sub(r" (web ?site|site|web app|app)$", "", _norm(query))
    if len(q) < 4 or len(q.split()) > 3:
        return None
    known = {n: _SPELT.get(n, n.title()) for n in WEBSITES if len(n) > 3} if sites else {}
    known.update({n: name for n, name in APP_ALIASES.items() if len(n) > 3 and find_app(name, apps)})
    known.update({_norm(a["Name"]): a["Name"] for a in apps if len(_norm(a.get("Name") or "")) > 3})
    best, score = None, least
    for n, name in known.items():
        if n[0] != q[0] or (q.startswith(n) and len(q) - len(n) > 2):
            continue  # "Photoshop" is a name of its own, not Photos misheard
        a, b = _consonants(q), _consonants(n)
        shared = 2 * sum((a & b).values()) / (sum((a + b).values()) or 1)
        s = max(difflib.SequenceMatcher(None, q, n).ratio(), 0.9 * shared if sum(b.values()) > 2 else 0)
        if s >= score:
            best, score = name, s + 1e-6
    return best


def _obsidian_list() -> Path:
    settings = Path.home() / "Library/Application Support" if sys.platform == "darwin" else Path(os.environ.get("APPDATA") or "-")
    return settings / "obsidian" / "obsidian.json"


def obsidian_has(folder: Path, listed: Path | None = None) -> bool:
    """Whether Obsidian has opened this folder as a vault, as it only takes links to those."""
    try:
        vaults = json.loads((listed or _obsidian_list()).read_text(encoding="utf-8"))["vaults"]
        return any(os.path.normcase(os.path.normpath(v["path"])) == os.path.normcase(os.path.normpath(folder)) for v in vaults.values())
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False


def find_vault(query: str, listed: Path | None = None) -> tuple[str, str] | None:
    """(name, address) of the Obsidian vault meant by "my physics vault" or "economics notes"."""
    m = re.fullmatch(r"(?:my |the )?(.+?)(?: (?:obsidian )?vault| notes| obsidian(?: notes)?)(?: in obsidian)?", _norm(query))
    listed = listed or _obsidian_list()
    if not m:
        return None
    try:
        vaults = json.loads(listed.read_text(encoding="utf-8"))["vaults"]
        known = {_norm(re.split(r"[\\/]", v["path"].rstrip("\\/"))[-1]): i for i, v in vaults.items()}
        names = {_norm(n): n for n in (re.split(r"[\\/]", v["path"].rstrip("\\/"))[-1] for v in vaults.values())}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    q = VAULT_ALIASES.get(m[1], m[1])
    found = q if q in known else next((n for n in sorted(known, key=len) if n.startswith(q + " ")), None) or \
        next(iter(difflib.get_close_matches(q, known, n=1, cutoff=0.85)), None)
    return (names[found], f"obsidian://open?vault={known[found]}") if found else None


def find_website(query: str) -> str | None:
    q = _norm(query)
    q = re.sub(r"\b(website|site|web site|dot com)\b|(?<=\w) (web )?app$", "", q).strip()
    if q in WEBSITES:
        return WEBSITES[q]
    raw = query.strip().lower()
    if re.fullmatch(r"(https?://)?[\w-]+(\.[\w-]+)+(/\S*)?", raw):  # "bbc.co.uk", "https://x.com/a"
        return raw if raw.startswith("http") else "https://" + raw
    return None


def find_folder(query: str) -> str | None:
    q = re.sub(r"\b(my|the|folder)\b", "", _norm(query)).strip()
    return FOLDERS.get(q) or FOLDERS.get(_norm(query))


def find_setting(query: str) -> str | None:
    """ "wifi settings" -> "ms-settings:network-wifi"; plain "settings" -> the Settings app."""
    q = _norm(query)
    m = re.fullmatch(r"(?:the )?(.+?) settings?", q) or re.fullmatch(r"settings? (?:for )?(.+)", q)
    if m:
        page = SETTINGS.get(m.group(1)) or SETTINGS.get(re.sub(r"^(my|windows|pc|computer|laptop) ", "", m.group(1)))
        return "ms-settings:" + page if page else None
    return None
