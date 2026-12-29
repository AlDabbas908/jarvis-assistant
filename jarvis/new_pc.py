"""A new computer set up like the old one: "remember this computer", then on the new one "set this computer up like my old PC".

- Remembering is a list: which apps are here, by the ids that winget or Homebrew know them by, and the settings in new_pc_settings.py.
  No files, no passwords, no sign-ins. It is looked at again once a week, so it still holds on the day the old computer dies.
- It gets to the other computer with the rest of what the two share (shared.py), or in a small file on a USB stick.
- Setting up shows the whole list and asks once. The settings change at once and can be undone. The apps go in one after another in the
  background (app_installer.py does that part), wait while a game is on, and go on after a restart.
- A setup is only ever data. Whoever wrote the file, an app in it can be nothing but an official package, shown by its id, and a setting
  only one of those in the list, at a value the list allows (clean).
"""
from __future__ import annotations

import copy
import functools
import json
import re
import socket
import subprocess
import threading
import urllib.request
import uuid
from datetime import datetime, timedelta
from pathlib import Path

from . import new_pc_settings, online
from .actions.pc import ActionError
from .actions.runner import confirm_reply, plain, tidy
from .app_catalogue import STORE_ID, App, norm
from .background import Background
from .config import Route
from .mac import IS_MAC
from .personality import normalize

ROUTE = Route("new_pc", "", "instant", "low", ack=["I'll see what's missing here, {user}.", "Let me compare the two, {user}.", "I'll look at what's on here first, {user}."])
KEY = "new-pc"            # what his question is about, for the actions
TO_ANSWER = 300           # seconds: it is a long list to read
LOOK_AGAIN = timedelta(hours=6)  # after a look that failed
OFFLINE = timedelta(minutes=10)
TIMES_OFFLINE = 36
MOST_STORE = 40           # each of these is asked of the Store
STORE_PAGE = "https://storeedgefd.dsx.mp.microsoft.com/v9.0/packageManifests/"
MOST_APPS, MOST_NAMES, MOST_BYTES = 400, 200, 1_000_000
FILE = "Jarvis setup"     # how his files are called

_IDS = {"winget": re.compile(r"[A-Za-z0-9][\w+-]*(?:\.[\w+-]+)+"), "msstore": STORE_ID, "brew": re.compile(r"[a-z0-9][a-z0-9@+._-]*")}  # none with a slash: that would be somebody's own collection
_SYSTEMS = {"win": "PC", "mac": "Mac"}
# What comes with the computer, or with something else that needs it.
_COMES_WITH = re.compile(r"Microsoft\.(?:Edge(?:\.\w+)?|EdgeWebView2Runtime|OneDrive|AppInstaller|VCRedist\..+|VCLibs\..+|DotNet\..+|UI\.Xaml\..+|WindowsAppRuntime\..+|WindowsTerminal|WindowsSDK\..+|GameInput|Teams\.Free|UpdateHealthTools)|"
                         r"Nvidia\.PhysX.*|Intel\..*Driver.*", re.I)
_NO_APP = re.compile(r"\b(?:drivers?|redistributable|runtime|webview2?|hotfix|chipset|firmware|language pack|update (?:for|health)|\.net|sdk|bonjour|vulkan|physx|frameview|directx|(?:codec|video|image|media) extensions?|experience pack|"
                     r"visual c\+\+|windows (?:security|app|package manager|web experience|subsystem)|microsoft (?:edge|onedrive|store|update)|(?:app|desktop app) installer|xbox (?:identity|tcui|game (?:speech|bar)).*)\b|^(?:jarvis|\{|ms-resource|microsoft\.)", re.I)
# The same app on both, as each side's official source names it (checked against winget's own list and Homebrew's, 2026-12-26).
BOTH = {
    "Spotify.Spotify": "spotify", "Discord.Discord": "discord", "Google.Chrome": "google-chrome", "Mozilla.Firefox": "firefox", "Brave.Brave": "brave-browser", "Opera.Opera": "opera", "VideoLAN.VLC": "vlc",
    "Microsoft.VisualStudioCode": "visual-studio-code", "Notion.Notion": "notion", "Obsidian.Obsidian": "obsidian", "Valve.Steam": "steam", "EpicGames.EpicGamesLauncher": "epic-games", "Zoom.Zoom": "zoom",
    "Figma.Figma": "figma", "OBSProject.OBSStudio": "obs", "Anthropic.Claude": "claude", "OpenAI.ChatGPT": "chatgpt", "OpenAI.Codex": "codex", "SlackTechnologies.Slack": "slack", "Telegram.TelegramDesktop": "telegram-desktop",
    "9NKSQGP7F2NH": "whatsapp", "Dropbox.Dropbox": "dropbox", "Google.GoogleDrive": "google-drive", "Audacity.Audacity": "audacity", "GIMP.GIMP.3": "gimp", "Inkscape.Inkscape": "inkscape", "BlenderFoundation.Blender": "blender",
    "TheDocumentFoundation.LibreOffice": "libreoffice", "Microsoft.Teams": "microsoft-teams", "Microsoft.Office": "microsoft-office", "GitHub.GitHubDesktop": "github", "Docker.DockerDesktop": "docker-desktop",
    "Postman.Postman": "postman", "AgileBits.1Password": "1password", "Bitwarden.Bitwarden": "bitwarden", "HandBrake.HandBrake": "handbrake-app", "qBittorrent.qBittorrent": "qbittorrent", "Logitech.OptionsPlus": "logi-options+",
    "Tailscale.Tailscale": "tailscale-app", "Anki.Anki": "anki", "GeoGebra.Classic": "geogebra", "DigitalScholar.Zotero": "zotero", "PrismLauncher.PrismLauncher": "prismlauncher", "Mojang.MinecraftLauncher": "minecraft",
    "Roblox.Roblox": "roblox", "Adobe.Acrobat.Reader.64-bit": "adobe-acrobat-reader", "NordSecurity.NordVPN": "nordvpn", "Proton.ProtonVPN": "protonvpn", "OpenWhisperSystems.Signal": "signal"}
_BACK = {b: w for w, b in BOTH.items()}

# ---------- what is asked ----------
_BOX = r"(?:pc|computer|laptop|desktop (?:pc|computer)|mac(?: ?book)?(?: air| pro| mini)?|machine|windows (?:pc|computer|laptop))"
_THIS = rf"(?:this|my|the)(?: (?:new|current|other))? {_BOX}"
_THINGS = r"(?:apps?|programs?|software|settings|set ?up|configuration)"
_ALL = rf"(?:(?:all|everything) (?:of )?)?(?:my|the|its|your)? ?{_THINGS}(?:,? (?:and|&) (?:my |the |its |all )?{_THINGS})?"
_TAIL = r"(?: (?:for (?:me|later|my (?:new|next) \w+)|so (?:that )?(?:i|you|we) can .+|in case .+|please|now|again|before i (?:sell|reset|replace|change|get rid of) .+))*"
_REMEMBER = re.compile(rf"(?:remember|save|note(?: down)?|record|memori[sz]e|learn) (?:(?:how )?{_THIS}(?:'s {_THINGS}(?: and {_THINGS})?)?(?: is set up)?|{_ALL}(?: (?:on|of|from) {_THIS})?|(?:what(?:'s| is)|everything) (?:installed )?on {_THIS}|"
                       rf"what (?:apps|programs) (?:i have|are)(?: installed)?(?: on {_THIS})?){_TAIL}")
_TO_FILE = re.compile(rf"(?:save|put|write|export) (?:{_ALL}|{_THIS}(?:'s {_THINGS})?)(?: (?:on|of|from) {_THIS})? (?:to|on|onto|in|into|as) (?:(?P<stick>(?:my|a|the|this)? ?(?:usb|flash|memory|thumb|external)(?: ?(?:stick|drive|key|disk))?|(?:my|a|the) stick)|(?:a|my) (?:set ?up )?file){_TAIL}|"
                      rf"(?:make|give|write|export)(?: me)? (?:a |my )?set ?up file{_TAIL}")
_LIKE = rf"(?: (?:(?:to be |to look |to work )?(?:just |exactly )?(?:like|the same as|to match|from|as)|with everything (?:from|on)) (?P<like>.+))"
_SET_UP = [re.compile(rx) for rx in (
    rf"(?:set ?up|configure) {_THIS}{_LIKE}?", rf"(?:set|get) {_THIS} up{_LIKE}?", rf"help me (?:to )?set ?up (?:{_THIS}|a new {_BOX}){_LIKE}?", rf"new {_BOX} set ?up{_LIKE}?", rf"set ?up a new {_BOX}{_LIKE}?",
    rf"make {_THIS}{_LIKE}", rf"(?:move|migrate|transfer|switch) (?:me|everything|{_ALL}) (?:over )?(?:to|onto|on) {_THIS}{_LIKE}?",
    rf"(?:put|install|get|bring|restore|copy) (?:back )?(?:all )?(?:of )?(?:my|the) (?:old )?{_THINGS}(?: and (?:my )?(?:old )?{_THINGS})?(?: back)?(?: (?:from|on) (?P<from>(?:my|the) .+?))? (?:on|onto|to|over to) {_THIS}",
    rf"(?:put|install|bring|restore) (?:back )?(?:all )?(?:of )?(?:my|the) (?:old )?{_THINGS}(?: and (?:my )?(?:old )?{_THINGS})?(?: back)? from (?P<of>.+)", rf"set ?up {_THIS} from (?:my|the|that|this) (?P<file>(?:set ?up )?file|(?:usb|flash|memory)(?: ?(?:stick|drive))?|stick)")]
_A_FILE = re.compile(r"(?:(?:my|the|that|this|a) )?(?:(?:set ?up )?file|(?:usb|flash|memory|thumb)(?: ?(?:stick|drive|key))?|stick)")
_A_BOX = re.compile(rf"(?:.* )?{_BOX}(?: .*)?|(?:the |my )?(?:old|other|last|previous) one|(?:how )?it was(?: before)?|before")
_SHOW = re.compile(rf"(?:show me|what(?:'s| is| was) in|what do you (?:have|know|remember) (?:of|about)|what have you (?:got|saved|remembered) (?:of|about|for)) (?:my (?:old |other |new )?{_BOX}(?:'s)? set ?up|the set ?up of (?P<whose>.+)|my computers?(?:'s?)? set ?ups?|my computer set ?ups?)|"
                   rf"(?:which|what) (?:apps|programs) (?:were|are|did i have|do i have) on (?P<on>my (?:old|other|last) {_BOX})|(?:which|what) computers do you (?:know|remember)")
_JOB = rf"(?:(?:the |my |your |this )?(?:computer |pc |mac |laptop )?set ?up|setting up (?:{_THIS}|my computer)|installing my apps|the (?:apps|installs))"
_STATUS = re.compile(rf"(?:how(?:'s| is| are) {_JOB}(?: (?:going|coming(?: along| on)?|doing))?|(?:is|are) {_JOB} (?:done|finished|ready)|how far (?:is|are|along is) {_JOB}|(?:is|are) (?:this computer|this pc|this mac|my apps) (?:set up|ready|done|installed))(?: yet| now| so far)*")
_LEFT = re.compile(rf"what(?:'s| is) (?:left|still)(?: (?:left|to do|to set up))* (?:on|for) {_THIS}|what(?:'s| is) left of {_JOB}")
_STOP = re.compile(rf"(?:stop|cancel|pause|abort|call off|quit|end) (?:{_JOB}|installing(?: (?:everything|all of (?:it|them)|my apps|the apps))?)")
_AGAIN = re.compile(rf"(?:try|retry|do|install|carry on with|continue(?: with)?|finish|resume) (?:(?:the ones|the apps|those) that (?:failed|didn't (?:work|go in|install))|the failed (?:ones|apps)|the rest(?: of (?:{_JOB}|the apps|my apps))?|{_JOB})(?: again)?")
_FORGET = re.compile(rf"(?:forget|stop remembering|delete|stop keeping) (?:(?P<this>this {_BOX})(?:'s)?(?: {_THINGS}(?: and {_THINGS})?)?|(?P<old>my (?:old|other) {_BOX}|my (?:mac|pc|laptop))(?:'s)? {_THINGS}(?: and {_THINGS})?|(?P<all>(?:all )?my computer set ?ups?))")
_FIRST = r"(?:(?:(?:hey )?jarvis|yes|yeah|yep|yup|no|ok|okay|sure|alright|fine|but|and|actually|please|go ahead|do (?:it|that|them|all of it)|install (?:it|them|everything)|everything)(?:[,.;]* |[,.;]*$))*"
_LAST = r"(?:,? (?:jarvis|please|then|though|thanks))*"
_ONLY = re.compile(rf"{_FIRST}(?:(?:do |install |change )?(?:only |just )?(?:do |install |change )?(?:the |my )?(?P<only>apps|programs|settings)(?: only)?|(?:leave out|skip|without|not|no|don't (?:do|change|install)|forget)(?: the| my)? (?P<no>apps|programs|settings)){_LAST}")
_ONLY_APP = re.compile(rf"{_FIRST}(?:do |install )?(?:only|just) (?:do |install )?(?P<what>.+?){_LAST}")
_NOT_AT_ALL = re.compile(rf"{_FIRST}(?:(?:leave|skip|drop|forget) (?:it|that|this|them|everything|all of (?:it|them))(?: (?:all|alone|out|be|as it is|there))?|not)(?: (?:for )?(?:now|later|today|yet|tonight))*{_LAST}|{_FIRST}(?:maybe )?later{_LAST}")
_WITHOUT = re.compile(rf"{_FIRST}(?:leave out|leave|skip|without|not|don't install|don't do|drop|remove|take out|except(?: for)?|everything (?:but|except)(?: for)?) (?P<what>.+?)(?: (?:out|alone|off|off the list|please|then|though))*")
_WITHIN = timedelta(minutes=10)  # "do the rest" is about the setup

AT_IT = "Setting up a computer is only for when you're at it, as it may ask you for permission."


def understand(text: str, names=()) -> dict | None:
    """{do: set_up, remember, file, show, status, left, stop, again or forget, and about: whose}. None if it is about something else.
    names: what the known computers are called, as "like" anything else isn't about this."""
    t = normalize(tidy(plain(text)).replace("’", "'"))
    if not t or len(t.split()) > 24:
        return None
    for do, rx in (("status", _STATUS), ("left", _LEFT), ("stop", _STOP), ("again", _AGAIN)):
        if rx.fullmatch(t):
            return {"do": do, "sure": do not in ("again", "status") or bool(re.search(r"set ?up|setting up|apps", t))}
    if m := _TO_FILE.fullmatch(t):
        return {"do": "file", "stick": bool(m["stick"])}
    if _REMEMBER.fullmatch(t) and (re.match(r"remember|memori|learn", t) or re.search(rf"\b(?:{_BOX}|set ?up)\b", t) or re.search(r"\b(?:apps|programs)\b.*\bsettings\b|\bsettings\b.*\b(?:apps|programs)\b", t)):
        return {"do": "remember"}
    if (m := _FORGET.fullmatch(t)) and (not t.startswith("delete") or re.search(r"\bset ?ups?\b", t)):
        return {"do": "forget", "this": bool(m["this"]), "all": bool(m["all"]), "about": m["old"] or ""}
    if m := _SHOW.fullmatch(t):
        return {"do": "show", "about": m["whose"] or m["on"] or ""}
    for rx in _SET_UP:
        if m := rx.fullmatch(t):
            g = m.groupdict()
            about = (g.get("like") or g.get("from") or g.get("of") or "").strip()
            file = bool(g.get("file") or about and _A_FILE.fullmatch(about))
            if not about or file or _A_BOX.fullmatch(about) or about in (normalize(n) for n in names):
                return {"do": "set_up", "about": about, "file": file}
    return None


# ---------- a setup, as it may be kept ----------
def _name(s, most: int = 80) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f`\u200b-\u200f\u202a-\u202e\u2060-\u2069]", " ", str(s))).strip()[:most]


def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", re.sub(r"\((?:x?64|x?86|user|machine|64|32)[^)]*\)|\b(?:v?\d+(?:\.\d+)+|64-bit|32-bit|desktop|app|inc)\b", "", name.lower()))


def clean(raw) -> dict | None:
    """A setup from a file or another computer, with nothing in it but what one can hold. None if it isn't one."""
    if not isinstance(raw, dict) or raw.get("system") not in _SYSTEMS or not isinstance(raw.get("apps"), list):
        return None
    try:
        at = datetime.fromisoformat(str(raw.get("at"))).replace(tzinfo=None).isoformat(timespec="seconds")
    except ValueError:
        return None
    apps, seen = [], set()
    for a in raw["apps"]:
        if not isinstance(a, dict) or not isinstance(a.get("source"), str) or not isinstance(a.get("id"), str):
            continue
        rx = _IDS.get(a["source"])
        if rx and len(a["id"]) <= 120 and rx.fullmatch(a["id"]) and (a["source"], a["id"].lower()) not in seen and len(apps) < MOST_APPS:
            seen.add((a["source"], a["id"].lower()))
            apps.append({"name": _name(a.get("name") or "") or a["id"], "id": a["id"], "source": a["source"]})
    lists = lambda k: raw[k] if isinstance(raw.get(k), dict) else {}
    looks, own = lists("settings"), lists("jarvis")
    names = raw["by_hand"] if isinstance(raw.get("by_hand"), list) else []
    return {"name": _name(raw.get("name") or "", 40) or f"a {_SYSTEMS[raw['system']]}", "system": raw["system"], "at": at, "apps": apps,
            "by_hand": [n for n in (_name(x) for x in names[:MOST_NAMES] if isinstance(x, str)) if n],
            "settings": {k: looks[k] for k, look in new_pc_settings.BY_KEY.items() if k in looks and look.fits(looks[k])},
            "jarvis": {k: own[k] for k in new_pc_settings.HIS_OWN if k in own and new_pc_settings.his_fits(k, own[k])}}


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}{'s' * (n != 1)}"


def _and(parts: list[str]) -> str:
    return " and ".join(parts) if len(parts) < 3 else ", ".join(parts[:-1]) + " and " + parts[-1]


def _few(names: list[str], most: int = 3) -> str:
    return _and(names) if len(names) <= most else ", ".join(names[:most]) + f" and {len(names) - most} more"


def computer_name() -> str:
    if IS_MAC:
        try:
            said = subprocess.run(["scutil", "--get", "ComputerName"], capture_output=True, text=True, timeout=5).stdout.strip()
            if said:
                return said
        except (OSError, subprocess.TimeoutExpired):
            pass
    return socket.gethostname().removesuffix(".local")


def _store_name(id: str) -> str:
    """What the Microsoft Store itself calls the app of that id. "" if it has none."""
    try:
        with urllib.request.urlopen(urllib.request.Request(STORE_PAGE + id, headers={"User-Agent": "Jarvis-voice/1.0"}), timeout=8) as r:
            data = json.loads(r.read(2_000_000)).get("Data") or {}
        return _name(data["Versions"][0]["DefaultLocale"]["PackageName"]) if data.get("PackageIdentifier") == id else ""
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError):
        return ""


class Apps:
    """The apps on this computer, and more of them. All the work is app_installer.py's, and the names are the official list's."""

    def __init__(self, installer=lambda: None, store=_store_name):
        self._installer, self._in_store = installer, functools.lru_cache(200)(store)

    @property
    def it(self):
        got = self._installer()
        if not got:
            raise ActionError("Installing apps is switched off in my settings, and I need it for this.")
        return got

    def installed(self) -> list:
        return self.it.installed()

    def official(self, id: str, source: str):
        """The app of that id, as the official list has it. None if it isn't there (any more)."""
        if source != "msstore":
            return self.it.catalogue.by_id().get(id)
        name = self._in_store(id)
        return App(id, source, name) if name else None

    def matcher(self):
        """(finds an app by its id and source, finds the one app of that name), with the list read once. Names are looked for here only: nobody is told them."""
        ids, names = self.it.catalogue.by_id(), {}
        for a in ids.values():
            names.setdefault(norm(a.name), []).append(a)
        only = lambda found: found[0] if len(found) == 1 else None
        return lambda id, source: self.official(id, source) if source == "msstore" else ids.get(id), lambda name: only(names.get(norm(name), []))

    def install(self, app: dict, stop) -> tuple[str, str]:
        """(done, restart, there, stopped or failed, and why)"""
        there = self.official(app["id"], app["source"])
        if not there:
            return "failed", "it isn't in the official list any more"
        got = self.it.install(there, stop)
        return got.status, got.why


class NewPC(Background):
    NAME, NOUN = "new-pc", "setting up your computer"

    def __init__(self, *, file: Path | None = None, path: Path | None = None, user: str = "sir", apps=None, computer=None, name=computer_name, every_days: float = 7, folders=lambda: [], sticks=lambda: [],
                 quiet_from="23:00", quiet_until="07:00", now=datetime.now):
        """file: what is remembered. path: his jobs. folders(), sticks(): where a setup file may be, the first folder being where one is put."""
        super().__init__(path=path, user=user, quiet_from=quiet_from, quiet_until=quiet_until, now=now)
        self._keep_jobs([j for j in self.jobs if self._saved_job(j, "title") and self._setup_job(j)])
        self.file, self.apps, self.computer, self.name = file, apps or Apps(), computer, name
        self.system = computer.system if computer else "win"
        self.every, self.folders, self.sticks = timedelta(days=every_days), folders, sticks
        self.hands = None                 # the actions, for asking. Set by Brain, as are the next six
        self.settings = lambda: None      # his own settings (settings.py)
        self.game = lambda: ""            # the game that is on
        self.far = lambda: False          # whether what is said comes from the phone or the other computer
        self.picked = lambda: []          # files the user has selected
        self.wrote = lambda what, how=None, **more: None  # deeds.did
        self.told_other = lambda: None    # the other computer is to hear of a change at once (shared.py)
        self.reachable = lambda: online.reachable()
        self.plan: dict | None = None     # what his question is about
        self.me, self.on, self.computers, self._tried = uuid.uuid4().hex[:12], False, {}, None
        self._in_files: list[str] = []    # what the computers in the setup files are called, once he has looked
        self._quit = threading.Event()
        self._read()

    # ---------- what is kept ----------
    @staticmethod
    def _setup_job(job: dict) -> bool:
        if job.get("do") == "look":
            return job["state"] != "done" or isinstance(job.get("n"), list) and len(job["n"]) == 3
        return (job.get("do") == "set_up" and isinstance(job.get("whose"), str) and isinstance(job.get("by_hand"), list)
                and isinstance(job.get("apps"), list) and all(isinstance(a, dict) and all(isinstance(a.get(k), str) for k in ("name", "source", "id", "state")) for a in job["apps"]))

    def _read(self):
        try:
            d = json.loads(self.file.read_text(encoding="utf-8")) if self.file and self.file.exists() else {}
            if re.fullmatch(r"[0-9a-f]{12}", str(d.get("me", ""))):
                self.me = d["me"]
            self.on = d.get("on") is True
            self.computers = {k: s for k, v in (d.get("computers") or {}).items() if (s := clean(v))}
        except (OSError, ValueError, TypeError, AttributeError, RecursionError) as e:
            print(f"(the computers I remember couldn't be read: {e})")

    def _keep(self):
        if not self.file:
            return
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            new = self.file.with_suffix(".part")
            new.write_text(json.dumps({"me": self.me, "on": self.on, "computers": self.computers}, ensure_ascii=False), encoding="utf-8")
            new.replace(self.file)
        except OSError as e:
            print(f"(the computers I remember couldn't be saved: {e})")

    def shareable(self) -> dict:
        with self._lock:
            return copy.deepcopy(self.computers)

    def take_in(self, changes: dict):
        """From the user's other computer (shared.py)."""
        with self._lock:
            for k, v in changes.items():
                if v is None:
                    self.computers.pop(k, None)
                    if k == self.me:
                        self.on = False  # forgotten over there: not to be looked at again next week
                elif k != self.me and re.fullmatch(r"[0-9a-f]{12}", str(k)) and (s := clean(v)):  # only this computer says what is on it
                    self.computers[k] = s
            self._keep()

    def forget(self, ids=None):
        """These computers, or all of them."""
        with self._lock:
            for k in list(self.computers) if ids is None else ids:
                self.computers.pop(k, None)
                if k == self.me:
                    self.on = False
            self._keep()

    # ---------- looking at this computer ----------
    def _look(self) -> dict:
        apps, by_hand = [], []
        for a in self.apps.installed():
            name = _name(a.name or a.id)
            if a.id and not _COMES_WITH.fullmatch(a.id):
                apps.append({"name": name, "id": a.id, "source": a.source})
            elif not a.id and name and not _NO_APP.search(name):
                by_hand.append(name)
        his = self.settings()
        own = {}
        for key in new_pc_settings.HIS_OWN if his else ():
            s = his.find(key)
            if s:
                own[key] = his.value(s)
        apps.sort(key=lambda a: a["name"].lower())
        return clean({"name": self.name(), "system": self.system, "at": self.now().isoformat(timespec="seconds"), "apps": apps, "by_hand": sorted(set(by_hand), key=str.lower),
                      "settings": new_pc_settings.read(self.computer), "jarvis": own})

    def _due(self):
        """Once a week he looks again, by himself and without a word."""
        super()._due()
        mine = self.computers.get(self.me)
        if not self.on or self._closing or self.game() or self.busy() or self._tried and self.now() - self._tried < LOOK_AGAIN:
            return
        if not mine or self.now() - datetime.fromisoformat(mine["at"]) >= self.every:
            self._tried = self.now()
            try:
                found = self._look()
            except (ActionError, ImportError) as e:
                print(f"(couldn't look at this computer's apps: {e})")
                return
            with self._lock:
                if self.on:
                    self.computers[self.me] = found
                    self._keep()
            self.told_other()

    # ---------- by voice ----------
    def understand(self, text: str) -> dict | None:
        return understand(text, [s["name"] for s in self.computers.values()] + self._in_files)

    def handle(self, text: str) -> str | None:
        """What to say, None if it is about something else, or "" if it is setting this computer up, which takes a look first (set_up)."""
        self.card = None
        try:
            if said := self._revise(text):
                return said
            ask = self.understand(text)
            if not ask:
                return None
            if ask["do"] == "set_up":
                return ""
            return getattr(self, f"_do_{ask['do']}")(ask)
        except ActionError as e:
            return str(e)

    def _add(self, **job):
        with self._lock:
            self.jobs.append({"state": "waiting", "asked": self.now().isoformat(timespec="seconds"), "tries": 0, "told": False, **job})
            self._save()
            self._go()

    def _under_way(self, do: str = "set_up") -> dict | None:
        return next((j for j in self.jobs if j["state"] in ("running", "waiting") and j["do"] == do), None)

    def _do_remember(self, ask):
        if self._under_way("look"):
            return f"I'm looking at it now, {self.user}."
        self._add(do="look", title="This computer's apps and settings")
        return f"I'll note down the apps and settings on this computer, {self.user}, and look again once a week. Only names and settings: no files, and no passwords."

    def _do_file(self, ask):
        folder = next(iter(self.folders()), None)
        if ask["stick"]:
            sticks = self.sticks()
            if len(sticks) != 1:
                raise ActionError(f"I can't see a USB stick, {self.user}. Put one in and ask me again." if not sticks else "There are several sticks in. Leave in just the one you want, and ask me again.")
            folder = sticks[0]
        if not folder:
            raise ActionError("I couldn't find a folder to put it in.")
        if self._under_way("look"):
            return f"I'm still looking at this computer, {self.user}. Ask me again in a moment."
        self._add(do="look", title="A file with this computer's setup", folder=str(folder), stick=ask["stick"])
        return f"I'll look at what's on here and write the list, not the apps or your files, to {'the stick' if ask['stick'] else f'a file in your {Path(folder).name} folder'}, {self.user}."

    def _called(self, key: str) -> str:
        """ "your PC", or its name if there are two of a kind."""
        s = self.computers[key]
        if key == self.me:
            return "this computer"
        alike = [k for k, o in self.computers.items() if o["system"] == s["system"] and k != self.me]
        kind = _SYSTEMS[s["system"]]
        return s["name"] if len(alike) > 1 else f"your other {kind}" if s["system"] == self.system else f"your {kind}"

    def _find(self, about: str) -> list[str]:
        """The remembered computers this can mean, the freshest first."""
        others = sorted((k for k in self.computers if k != self.me), key=lambda k: self.computers[k]["at"], reverse=True)
        t = re.sub(r"^(?:my|the|your) ", "", normalize(about))
        named = [k for k in others if t and normalize(self.computers[k]["name"]) in (t, normalize(about))]
        if named:
            return named
        if re.search(r"\bmac", t):
            return [k for k in others if self.computers[k]["system"] == "mac"]
        if re.search(r"\b(?:pc|windows)\b", t):
            return [k for k in others if self.computers[k]["system"] == "win"]
        return others if not t or re.fullmatch(rf"(?:old|other|last|previous|first)?(?: (?:one|{_BOX}))?|{_BOX}|it was", t) else []

    def _in_file(self, about: str = "") -> tuple[Path, dict] | None:
        """The setup file the user means: one they have selected, else on a stick, else in their folders. The newest, going by when it was put there."""
        for p in map(Path, self.picked()):
            if p.suffix.lower() == ".json" and (s := self._open(p)):
                return p, s
        for places in (self.sticks(), self.folders()):
            found = []
            for folder in places:
                try:
                    found += [(p.stat().st_mtime, str(p), p, s) for p in list(Path(folder).glob(f"{FILE}*.json"))[:20] if (s := self._open(p))]
                except OSError:
                    continue
            self._in_files = list(dict.fromkeys([s["name"] for *_, s in found] + self._in_files))[:20]
            if about in [normalize(s["name"]) for *_, s in found]:
                found = [f for f in found if normalize(f[3]["name"]) == about]
            if len(names := list(dict.fromkeys(s["name"] for *_, s in sorted(found, key=lambda f: f[:2], reverse=True)))) > 1:
                raise ActionError(f"There are setup files of {_few(names)}, {self.user}. Which one? Say \"set this computer up like {names[0]}\".")
            if found:
                return max(found, key=lambda f: f[:2])[2:]
        return None

    @staticmethod
    def _open(path: Path) -> dict | None:
        try:
            if path.stat().st_size > MOST_BYTES:
                return None
            s = clean(json.loads(path.read_text(encoding="utf-8")))
            return s if s and datetime.fromisoformat(s["at"]) < datetime.now() + timedelta(days=2) else None
        except (OSError, ValueError, RecursionError):
            return None

    def set_up(self, text: str) -> str:
        """Work out what is missing here, show it, and ask."""
        self.card = None
        try:
            return self._set_up(self.understand(text) or {"about": "", "file": False})
        except ActionError as e:
            return str(e)

    def _set_up(self, ask: dict) -> str:
        if self._under_way():
            return f"I'm at it already, {self.user}. {self.how_far()}"
        ids, path = [] if ask["file"] else self._find(ask["about"]), None
        if len(ids) > 1 and not ask["about"]:
            return f"Like which one, {self.user}: {', or '.join(self.computers[k]['name'] for k in ids[:4])}? Say \"set this computer up like {self.computers[ids[0]]['name']}\"."
        if ids:
            setup, whose = self.computers[ids[0]], self._called(ids[0])
        elif (ask["file"] or not ask["about"] or self._any(ask["about"]) or ask["about"] in map(normalize, self._in_files)) and (got := self._in_file(ask["about"])):
            path, setup = got
            whose = setup["name"]
        elif not ask["file"] and self.me in self.computers and re.search(r"\b(?:was|before)\b", ask["about"]):
            setup, whose = self.computers[self.me], "how it was"
        else:
            return self._how_to(ask)
        here = self.apps.installed()
        now = new_pc_settings.read(self.computer)
        apps, by_hand = self._missing(setup, here)
        looks = new_pc_settings.wanted(setup["settings"], self.computer, now)
        own = self._own_wanted(setup["jarvis"])
        self.plan = {"whose": whose, "at": setup["at"], "file": path.name if path else "", "folder": path.parent.name if path else "", "apps": apps, "by_hand": by_hand, "settings": looks, "own": own}
        if not (apps or looks or own):
            self.card = self._left_card([], by_hand) if by_hand else None
            return f"This computer has everything {whose} had that I can put here, {self.user}." + (f" {_count(len(by_hand), 'app')} you'd have to get yourself, and I've listed {'it' if len(by_hand) == 1 else 'them'}." if by_hand else "")
        return self._ask()

    def _any(self, about: str) -> bool:
        return bool(re.fullmatch(rf"(?:(?:my|the) )?(?:(?:old|other|last|previous) )?(?:one|{_BOX})", about))

    def _how_to(self, ask: dict) -> str:
        self.card = {"title": "Moving to a new computer", "text": "\n".join((
            "**On the old one**", "1. Say “remember this computer”.", "2. Say “save my setup to a USB stick”, or “save my setup to a file” and send yourself that file.", "",
            "**On the new one**", "3. Install me, and put the stick in, or the file in Downloads.", "4. Say “set up this computer”.", "",
            "If both have me already, “share your memory with my other computer” does it without a file."))}
        if ask["file"]:
            return f"I can't find a setup file, {self.user}. It should be on a stick, or in Downloads, Documents or on the desktop, and be called {FILE}."
        about = re.sub(r"\bpc\b", "PC", re.sub(r"\bmac(?=\b|book)", "Mac", re.sub(r"^my ", "your ", ask["about"])))
        return (f"I don't know {about} yet, {self.user}." if about else f"I don't know another computer to go by yet, {self.user}.") + " Tell me \"remember this computer\" on the old one first. The steps are on the screen."

    def _missing(self, setup: dict, here: list) -> tuple[list[dict], list[str]]:
        """(the apps that aren't here, as this system's official source has them, and the names of those it hasn't)"""
        ids, names = {a.id.lower() for a in here if a.id}, {_norm(a.name) for a in here if a.name} - {""}
        apps, by_hand, in_store = [], [n for n in setup["by_hand"] if _norm(n) not in names], 0
        official, named = self.apps.matcher()

        def look(id, source):
            nonlocal in_store
            in_store += source == "msstore"
            return official(id, source) if source != "msstore" or in_store <= MOST_STORE else None
        for a in setup["apps"]:
            if a["id"].lower() in ids or _norm(a["name"]) in names:
                continue
            if setup["system"] == self.system:
                there = look(a["id"], a["source"])
            else:
                other = (_BACK if self.system == "win" else BOTH).get(a["id"])
                there = look(other, "brew" if self.system == "mac" else "winget" if "." in other else "msstore") if other else named(a["name"])
            if not there:
                by_hand.append(a["name"])
            elif there.id.lower() not in ids and _norm(there.name) not in names and not _COMES_WITH.fullmatch(there.id):
                ids.add(there.id.lower())
                apps.append({"name": _name(there.name) or a["name"], "id": there.id, "source": there.source})
        return apps, sorted(set(by_hand), key=str.lower)

    def _own_wanted(self, theirs: dict) -> dict:
        his, out = self.settings(), {}
        for key, value in theirs.items() if his else ():
            s = his.find(key)
            if s and his.value(s) != value:
                try:
                    if his._checked(s, value) == value:
                        out[key] = value
                except ValueError:  # this copy of him has no such voice, say
                    pass
        return out

    # ---------- his question ----------
    def _ask(self) -> str:
        p = self.plan
        self.card = {"title": f"Set up like {p['whose']}", "text": self._listed()}
        does = [f"install {_count(len(p['apps']), 'app')}"] * bool(p["apps"]) + [f"change {_count(len(p['settings']), 'setting')}"] * bool(p["settings"]) + ["set me up as I was there" + (f", calling you {p['own']['user_name']}" if p["own"].get("user_name") else "")] * bool(p["own"])
        at = datetime.fromisoformat(p["at"])
        from_file = f"This is from the file {p['file']}{' in ' + p['folder'] if p['folder'] else ''}, made on {at:%B} {at.day}, {at.year}. Only say yes if that file is yours. " if p["file"] else ""
        more = f"{_count(len(p['by_hand']), 'other')} you'd have to get yourself. " if p["by_hand"] else ""
        question = f"Shall I {_and(does)}?"
        said = f"The list is on the screen, {self.user}. {from_file}{more}You can leave some out. {question}"
        self.hands._ask(question, self._begin, about=KEY, themselves=True, detail=self.card["text"])
        self.hands.pending.adjust = self._revise
        self.hands.pending.expires += max(0, TO_ANSWER - self.hands.confirm_seconds)
        return said

    def _listed(self) -> str:
        p, lines = self.plan, []
        if p["apps"]:
            lines += [f"**Apps to install ({len(p['apps'])})**", *(f"- {a['name']} · `{a['id']}`" + (" · Microsoft Store" if a["source"] == "msstore" else "") for a in p["apps"]), ""]
        if p["settings"]:
            lines += ["**Settings to change**", *(f"- {new_pc_settings.BY_KEY[k].words(v)}" for k, v in p["settings"].items()), ""]
        if p["own"]:
            his = self.settings()
            lines += ["**My own settings**", *(f"- {his.find(k).title}: {_name({True: 'on', False: 'off'}.get(v, v) if type(v) is bool else v)}" for k, v in p["own"].items()), ""]
        if p["by_hand"]:
            lines += ["**Not in the official sources, so yours to get**", *(f"- {n}" for n in p["by_hand"]), ""]
        lines.append("Say yes, or “leave out Steam”, “only the apps”, “only the settings”.")
        return "\n".join(lines)

    def asking(self) -> bool:
        return bool(self.plan and self.hands and self.hands.awaiting() and self.hands.pending.about == KEY)

    def _revise(self, text: str) -> str | None:
        """ "Leave out Steam", "only the settings", while his question is open."""
        if not self.asking():
            return None
        if self.far() and confirm_reply(text, asked=self.hands.pending.question) == "yes":
            return AT_IT
        t, p, changed, unknown = re.sub(r"\s+", " ", text.lower().replace("’", "'")).strip(" .!?"), self.plan, None, []
        if _NOT_AT_ALL.fullmatch(t):
            self.hands._drop_pending()
            return f"Very well, {self.user}. I've left this computer as it is."
        if m := _ONLY.fullmatch(t):
            apps_go = m["only"] == "settings" or m["no"] in ("apps", "programs")
            changed = {**p, "apps": [], "by_hand": []} if apps_go else {**p, "settings": {}, "own": {}}
        elif (m := _WITHOUT.fullmatch(t)) or (m := _ONLY_APP.fullmatch(t)):
            keep, named = m.re is _ONLY_APP, set()
            rows = [("apps", a["id"], a["name"]) for a in p["apps"]] + [("settings", k, new_pc_settings.BY_KEY[k].title) for k in p["settings"]] + [("own", k, self.settings().find(k).title) for k in p["own"]]
            for name in re.split(r" and |, ?", re.sub(r"^(?:for|with) ", "", m["what"])):
                name = re.sub(r"^(?:the|my|your|change|install|do) ", "", name.strip())
                hit = {(part, k) for part, k, title in rows if self._fits(name, title)}
                named |= hit
                unknown += [name] * (not hit)
            if named:
                left = {(part, k) for part, k, _ in rows if ((part, k) in named) == keep}
                changed = {**p, "apps": [a for a in p["apps"] if ("apps", a["id"]) in left], "settings": {k: v for k, v in p["settings"].items() if ("settings", k) in left}, "own": {k: v for k, v in p["own"].items() if ("own", k) in left}}
            elif not keep and all(len(n.split()) <= 4 for n in unknown):
                return f"I can't see {_and(unknown)} on the list. {self.hands.pending.question}"
        if not changed:
            if confirm_reply(text, asked=self.hands.pending.question) == "change":  # "yes, but...": nothing is done that he only half understood
                return f"I didn't follow what to change, {self.user}. Name the apps or settings to leave out. {self.hands.pending.question}"
            return None
        if not (changed["apps"] or changed["settings"] or changed["own"]):
            self.hands._drop_pending()
            return f"Then there's nothing left to do, {self.user}. I've left this computer as it is."
        self.plan = changed
        said = self._ask()
        return f"I can't see {_and(unknown)} on the list. {said}" if unknown else said

    @staticmethod
    def _fits(name: str, title: str) -> bool:
        n, whole = _norm(name), normalize(title)
        return bool(n) and (_norm(title) == n or len(n) > 2 and f" {name} " in f" {whole} ")

    def _begin(self) -> str:
        """The user has said yes."""
        p, self.plan = self.plan, None
        if not p:
            return f"I've lost that list, {self.user}. Ask me again."
        done, not_done = new_pc_settings.write(self.computer, p["settings"]) if p["settings"] else ({}, [])
        his, waits = self.settings(), False
        for key, value in p["own"].items() if his else ():
            was = his.value(his.find(key))
            got = his.change(key, value)
            if got["ok"]:
                done[f"me:{key}"] = [was, value]
                waits = waits or got["waits"]
            else:
                not_done.append(his.find(key).title)
        said = []
        if done:
            self.wrote(f"changed {_count(len(done), 'setting')} to match {p['whose']}", {"do": "new_pc", "was": {k: v[0] for k, v in done.items()}, "now": {k: v[1] for k, v in done.items()}}, back="The settings are as they were.")
            said.append(f"{_count(len(done), 'setting')} {'is' if len(done) == 1 else 'are'} changed. Some show once you've signed out and back in" + (", and some of mine once you say \"restart yourself\"." if waits else "."))
        if not_done:
            said.append(f"I couldn't change {_few(not_done)}.")
        if p["apps"]:
            self._add(do="set_up", title=f"Setting up like {p['whose']}", whose=p["whose"], apps=[{**a, "state": "todo", "why": ""} for a in p["apps"]], by_hand=p["by_hand"], at="", offline=0)
            said.append(f"I'm installing {_count(len(p['apps']), 'app')} now, one at a time. " + ("If one needs your password, I'll list it at the end." if self.system == "mac" else "Windows may ask for permission on the way, and only you can press yes there.")
                        if not self.game() else f"I'll install {_count(len(p['apps']), 'app')} once you're out of the game.")
        return " ".join(said) or f"Nothing needed changing, {self.user}."

    def undo(self, how: dict):
        """For "undo that": the settings, where nobody has changed them since. Apps stay."""
        now = new_pc_settings.read(self.computer)
        back = {k: v for k, v in how["was"].items() if not k.startswith("me:") and v is not None and now.get(k) == how["now"][k]}
        done, _ = new_pc_settings.write(self.computer, back) if back else ({}, [])
        n, his = len(done), self.settings()
        for key, was in how["was"].items() if his else ():
            s = his.find(key.removeprefix("me:")) if key.startswith("me:") else None
            if s and his.value(s) == how["now"][key] and his.change(s.key, was)["ok"]:
                n += 1
        if not n:
            raise ActionError("They have all been changed since, so I've left them.")
        left = len(how["was"]) - n
        return f"{_count(n, 'setting')} {'is' if n == 1 else 'are'} back as before." + (f" I've left {left}, as {'it' if left == 1 else 'they'} changed since or couldn't be put back." if left else "")

    # ---------- the rest that can be asked ----------
    def _last(self) -> dict | None:
        return next((j for j in reversed(self.jobs) if j["do"] == "set_up"), None)

    def how_far(self) -> str:
        job = self._under_way()
        if not job:
            job = self._last()
            return self._told(job) if job else f"I haven't set this computer up, {self.user}. Say \"set this computer up like my old one\"."
        n, of = sum(a["state"] != "todo" for a in job["apps"]), len(job["apps"])
        if job.get("put_off") == "offline":
            return f"{n} of {of} apps are in. The internet is gone, so I'll go on by myself when it's back."
        if self.game():
            return f"{n} of {of} apps are done. The rest waits until you're out of the game."
        return f"{n} of {of} apps are done." + (f" {job['at']} is going in now." if job.get("at") else "")

    def _do_status(self, ask):
        return self.how_far() if self._last() or ask["sure"] else None

    def _do_left(self, ask):
        job = self._last()
        if not job:
            return self.how_far()
        self.card = self._left_card(job["apps"], job["by_hand"])
        return f"It's on the screen, {self.user}: what I couldn't install, and what only you can do." if job["state"] in ("done", "failed") else self.how_far()

    def _do_stop(self, ask):
        with self._lock:
            job = self._under_way()
            if not job:
                return None if not self._last() else f"I'm not installing anything just now, {self.user}."
            left = [a["name"] for a in job["apps"] if a["state"] == "todo"]
            stop = self._stops.get(id(job)) if job["state"] == "running" else None
            job.update(state="done", told=True, stopped=True, ended=self.now().isoformat(timespec="seconds"))
            for k in ("not_before", "put_off"):
                job.pop(k, None)
            self._save()
        if stop:
            stop()
        return f"Stopped, {self.user}. One that had begun still finishes, and {_count(len(left), 'app')} {'is' if len(left) == 1 else 'are'} left. Say \"finish the setup\" to go on."

    def _do_again(self, ask):
        if self._under_way():
            return self.how_far() if ask["sure"] else None
        job = self._last()
        if not job:
            return self.how_far() if ask["sure"] else None
        if not ask["sure"] and (job.get("stopped") or not job.get("ended") or self.now() - datetime.fromisoformat(job["ended"]) > _WITHIN):
            return None  # "do the rest", of something else
        rest = [{**a, "state": "todo", "why": ""} for a in job["apps"] if a["state"] in ("todo", "failed")]
        if not rest:
            return f"They all went in, {self.user}. There's nothing to try again."
        if self.far():
            return AT_IT
        self._add(do="set_up", title=job["title"], whose=job["whose"], apps=rest, by_hand=job["by_hand"], at="", offline=0)
        return f"I'll try {_few([a['name'] for a in rest])} again."

    def _do_show(self, ask):
        if not self.computers:
            return f"I don't remember any computer yet, {self.user}. Say \"remember this computer\"."
        ids = self._find(ask["about"]) if ask["about"] else sorted(self.computers, key=lambda k: k != self.me)
        if not ids:
            return self._how_to({"about": ask["about"], "file": False})
        lines = []
        for k in ids[:6]:
            s = self.computers[k]
            lines += [f"**{s['name']}** ({'this computer' if k == self.me else _SYSTEMS[s['system']]}, seen {datetime.fromisoformat(s['at']):%Y-%m-%d})", *(f"- {a['name']} · `{a['id']}`" for a in s["apps"]),
                      *(f"- {n} · no official package" for n in s["by_hand"]), *(f"- {new_pc_settings.BY_KEY[x].words(v)}" for x, v in s["settings"].items()), ""]
        self.card = {"title": "Computers I remember", "text": "\n".join(lines).strip()}
        first = self.computers[ids[0]]
        return f"I know {_and([self._called(k) for k in ids[:6]])}, {self.user}. " + (f"It has {_count(len(first['apps']) + len(first['by_hand']), 'app')}. " if len(ids) == 1 else "") + "It's on the screen."

    def _do_forget(self, ask):
        ids = list(self.computers) if ask["all"] else [self.me] if ask["this"] else self._find(ask["about"])
        ids = [k for k in ids if k in self.computers]
        if not ids:
            return None if not self.computers else f"I don't remember that one anyway, {self.user}."
        if len(ids) > 1 and not ask["all"]:
            return f"Which one, {self.user}: {', or '.join(self.computers[k]['name'] for k in ids)}? You can also delete them on the page of what I know."
        called = "all your computers" if ask["all"] else self._called(ids[0])

        def go():
            self.forget(ids)
            self.told_other()
            return f"Forgotten, {self.user}: I no longer have the list of {called}."
        return self.hands._ask(f"Shall I forget the apps and settings of {called}?", go, about="forgetting a computer's setup", detail="It can't be brought back unless that computer is looked at again.")

    # ---------- the work ----------
    def _ready(self, job: dict) -> bool:
        return super()._ready(job) and not (job["do"] == "set_up" and self.game())

    def _do(self, job: dict):
        if job["do"] == "look":
            return self._note(job)
        stop = threading.Event()
        self._stopper(job)(stop.set)
        for app in job["apps"]:
            if app["state"] != "todo":
                continue
            while self.game() and not stop.is_set() and not self._quit.is_set():
                stop.wait(3)
            if stop.is_set() or self._quit.is_set() or job.get("stopped"):
                return
            with self._lock:
                job["at"] = app["name"]
                self._save()
            status, why = self.apps.install(app, stop)
            offline = status == "failed" and job.get("offline", 0) < TIMES_OFFLINE and not stop.is_set() and not self.reachable()
            with self._lock:
                if status == "stopped" or status == "failed" and stop.is_set():
                    return
                if offline:
                    job["offline"] = job.get("offline", 0) + 1
                    job["at"] = ""
                    self._put_off(job, self.now() + OFFLINE, "offline")
                    return
                app.update(state={"done": "in", "restart": "restart", "there": "in"}.get(status, "failed"), why=_name(why, 200) if status == "failed" else "")
                self._save()
                if job.get("stopped"):
                    return
        with self._lock:
            job.update(state="done", at="", ended=self.now().isoformat(timespec="seconds"))
            self._save()
        if n := sum(a["state"] != "failed" for a in job["apps"]):
            self.wrote(f"installed {_count(n, 'app')} to match {job['whose']}", None, alone=True, why="apps stay until you uninstall them")

    def _note(self, job: dict):
        found = self._look()
        if job.get("folder"):
            path = self._write(Path(job["folder"]), found)
            job["file"] = str(path)
        with self._lock:
            if not any(j is job for j in self.jobs):
                return
            if not job.get("folder"):
                self.computers[self.me], self.on = found, True
                self._keep()
            job.update(state="done", ended=self.now().isoformat(timespec="seconds"), n=[len(found["apps"]), len(found["by_hand"]), len(found["settings"]) + len(found["jarvis"])])
            self._save()
        if job.get("folder"):
            self.did("wrote this computer's setup to a file", [path])
        else:
            self.wrote("noted down this computer's apps and settings", None, alone=True, why="say \"forget this computer's setup\" for that")
            self.told_other()

    @staticmethod
    def _write(folder: Path, setup: dict) -> Path:
        called = re.sub(r"[^\w -]+", "", setup["name"]).strip() or "computer"
        path = folder / f"{FILE} - {called}.json"
        data = json.dumps(setup, ensure_ascii=False, indent=1).encode()
        try:
            for n in range(1, 10001):
                try:
                    with path.open("xb") as out:
                        out.write(data)
                    return path
                except FileExistsError:
                    path = folder / f"{FILE} - {called} {n + 1}.json"
        except OSError as e:
            raise ActionError(f"I couldn't write to {folder}.") from e
        raise ActionError("Choose another folder for the setup export.")

    def _failed(self, job: dict, e: Exception):
        print(f"[{self.NAME}] {e.__class__.__name__}: {e}")
        with self._lock:
            if job.get("stopped") or not any(j is job for j in self.jobs):
                return
            job.update(state="failed", at="", ended=self.now().isoformat(timespec="seconds"), why=str(e) if isinstance(e, ActionError) else "Something went wrong on my side.")
            self._save()

    def _subject(self, job: dict) -> str:
        return "setting up this computer"

    def _told(self, job: dict) -> str:
        if job["do"] == "look":
            if job["state"] == "failed":
                return f"I couldn't look at this computer's apps, {self.user}. {job['why']}"
            apps, by_hand, settings = job["n"]
            if job.get("file"):
                path = Path(job["file"])
                return f"This computer's setup is {'on the stick' if job.get('stick') else f'in your {path.parent.name} folder'}, called {path.stem}: {_count(apps, 'app')} and {_count(settings, 'setting')}. On the new computer, tell me \"set up this computer\"."
            return f"I know this computer now, {self.user}: {_count(apps, 'app')} I can install again, {_count(settings, 'setting')}" + (f", and {_count(by_hand, 'app')} I could only list" if by_hand else "") + ". To take it to a new one, say \"save my setup to a file\"."
        if job["state"] == "failed":
            return f"I couldn't install your apps, {self.user}. {job['why']} Say \"finish the setup\" to have me go on."
        inside, bad, todo = ([a["name"] for a in job["apps"] if a["state"] in which] for which in (("in", "restart"), ("failed",), ("todo",)))
        said = f"This computer is set up like {job['whose']}, {self.user}: {_count(len(inside), 'app')} {'is' if len(inside) == 1 else 'are'} in." if not todo else f"I was stopped, {self.user}, with {_count(len(inside), 'app')} in and {len(todo)} to go."
        if bad:
            said += f" {_few(bad)} didn't go in."
        if any(a["state"] == "restart" for a in job["apps"]):
            said += " Some of it needs a restart."
        return said + " What's left for you, such as signing in, is on the screen."

    def _left_card(self, apps: list[dict], by_hand: list[str]) -> dict:
        lines = []
        for title, rows in (("Still to be installed", [a["name"] for a in apps if a["state"] == "todo"]), ("Didn't go in", [f"{a['name']}: {a['why'] or 'no reason given'}" for a in apps if a["state"] == "failed"]),
                            ("Need a restart", [a["name"] for a in apps if a["state"] == "restart"]), ("Not in the official sources, so yours to get", by_hand)):
            if rows:
                lines += [f"**{title}**", *(f"- {r}" for r in rows), ""]
        lines += ["**Only you can**", "- Sign in to your apps", "- Bring your files over", "- Have Steam and Epic download your games"]
        return {"title": "What's left on this computer", "text": "\n".join(lines)}

    def _tell(self, job: dict) -> str:
        job["told"] = True
        self._save()
        if job["do"] == "set_up":
            self.card = self._left_card(job["apps"], job["by_hand"])
        return self._told(job)

    def resume(self):
        with self._lock:
            for j in self.jobs:
                if j["state"] == "running":  # he was closed in the middle. What is in is found to be there
                    j.update(state="waiting", tries=0, at="")
            self._save()
            if any(self._ready(j) for j in self.jobs):
                self._go()

    def on_game(self, name: str | None):
        """A game started (its name) or ended (None)."""
        if not name:
            with self._lock:
                if any(self._ready(j) for j in self.jobs):
                    self._go()

    def close(self):
        self._quit.set()
        super().close()


def make_new_pc(cfg, installer=lambda: None, native: bool = True) -> NewPC | None:
    """From `new_pc:` in config.yaml. On when it's missing: nothing is looked at until the user says so."""
    c = cfg.raw.get("new_pc") or {}
    if not c.get("enabled", True):
        return None
    from .file_moves import removable
    from .files import usual_folders

    work = Path(cfg.path(cfg.codex.get("workspace", "./workspace")))
    quiet = cfg.raw.get("headsup") or {}
    order = {"documents": 0, "downloads": 1, "desktop": 2}
    folders = lambda: sorted((f for f in usual_folders() if f.name.lower() in order and f.is_dir()), key=lambda f: order[f.name.lower()])
    return NewPC(file=work / ".jarvis_setups.json", path=work / ".jarvis_new_pc.json", user=str(cfg.raw.get("user_name", "sir")), apps=Apps(installer, *(() if native else (lambda id: "",))), computer=new_pc_settings.this_computer() if native else None,
                 every_days=float(c.get("every_days", 7)), folders=folders, sticks=removable, quiet_from=quiet.get("quiet_from", "23:00"), quiet_until=quiet.get("quiet_until", "07:00"))
