"""How this computer is set up: what is installed and in which version, which drivers, what starts with it, and the settings that are felt.

Only reads. changed.py compares one look with the next. Two kinds of thing come out of it:

- look(): how things are now, as {section: {key: [name, value]}}. A section that couldn't be read whole is left out, so that what
  can't be read is never taken for something that is gone.
- dated(): what the computer itself wrote down with a date, for the time before Jarvis first looked: Windows' own list of its updates, the
  day a program was installed, the day a driver came, and when something was switched off at startup.

Nothing is asked of the internet. Where a program is on the disk, and how it is started, isn't kept.
"""
from __future__ import annotations

import json
import plistlib
import re
import subprocess
import sys
from collections import Counter
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

IS_WINDOWS = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"
NO_WINDOW = 0x08000000 if IS_WINDOWS else 0

_CV = r"Software\Microsoft\Windows\CurrentVersion"
_CV32 = r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion"
_CLASS = r"SYSTEM\CurrentControlSet\Control\Class"
_SERVICES = r"SYSTEM\CurrentControlSet\Services"
_POWER = r"SYSTEM\CurrentControlSet\Control\Power\User\PowerSchemes"
_PROXY = _CV + r"\Internet Settings"
_CONSENT = _CV + r"\CapabilityAccessManager\ConsentStore"
_STORE = r"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\Repository\Packages"
APPROVED = _CV + r"\Explorer\StartupApproved"
MANY_AT_ONCE = 3  # so many programs stamped in the same second is a launcher going over its list, and says nothing about them

# Startup programs: (hive, key they are in, where Task Manager keeps whether they are on)
RUNS = (("HKCU", _CV + r"\Run", "Run"), ("HKLM", _CV + r"\Run", "Run"), ("HKLM", _CV32 + r"\Run", "Run32"))
POWER_NAMES = {"381b4222-f694-41f0-9685-ff5bb260df2e": "Balanced", "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c": "High performance",
               "a1841308-3541-4fab-bc81-f71556f20b4a": "Power saver", "e9a42b02-d5df-448d-aa00-03f14749eb61": "Ultimate Performance"}
_BROWSERS = (("Chrome", "Google Chrome"), ("MSEdge", "Microsoft Edge"), ("Firefox", "Firefox"), ("Brave", "Brave"), ("Opera", "Opera"), ("Vivaldi", "Vivaldi"), ("Arc", "Arc"))


@dataclass
class Change:
    kind: str           # program, game, app (from the Store), driver, windows, starts, service, setting
    what: str           # added, updated, came (added or updated: the computer doesn't say which), removed, on, off, changed, failed
    name: str
    at: str             # when, as datetime.isoformat() has it: the latest it can have been
    was: str = ""
    now: str = ""
    key: str = ""       # which one it is, for putting it back
    after: str = ""     # the look before, if it can have been any time since then
    day: bool = False   # only the day is known
    back: bool = False  # it has been put back since

    @property
    def when(self) -> datetime:
        return datetime.fromisoformat(self.at)

    def kept(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v not in ("", False)}


def label(text) -> str:
    """A name out of the computer's own lists, fit to say and show. Whoever made the program wrote it."""
    text = re.sub(r"[\x00-\x1f\x7f-\x9f`<>|*\[\]\ufffd\u200b-\u200f\u202a-\u202e\u2066-\u2069]", " ", str(text or ""))
    text = re.sub(r"\s*(?:\((?:R|TM|C)\)|[®™©])", "", text, flags=re.I)
    text = " ".join(text.split())
    if len(text) > 60:
        text = text[:61].rsplit(" ", 1)[0][:60]
        text = re.sub(r"\s*\([^)]*$", "", text)  # a bracket that isn't closed any more
    return text.strip()


def spaced(name: str) -> str:
    """ "EpicGamesLauncher" -> "Epic Games Launcher". One of two parts is mostly spelt so on purpose: OneDrive, YouTube."""
    parts = re.findall(r"[A-Z][a-z]+", name)
    return " ".join(parts) if len(parts) > 2 and "".join(parts) == name else name


def unnumbered(name: str, version: str = "") -> str:
    """ "NVIDIA Graphics Driver 621.47" -> "NVIDIA Graphics Driver", so that it is the same program after an update."""
    name = label(name)
    short = name
    if version:
        short = re.sub(rf"(?:\bversion |\bv)?(?<![\w.]){re.escape(version)}(?![\w.])", " ", short, flags=re.I)
    short = re.sub(r"(?:\bversion |\bv)?(?<![\w.])\d+(?:\.\d+)+(?![\w.])", " ", short, flags=re.I)
    short = re.sub(r"\((?:x64|x86|64-bit|32-bit|user|x64 [a-z]{2}-[a-z]{2})\)", " ", short, flags=re.I)
    short = re.sub(r"\s+-\s+[a-z]{2}-[a-z]{2}$", "", short)
    return " ".join(short.split()).strip(" -,") or name


def _newest(a: str, b: str) -> str:
    parts = lambda v: [int(n) for n in re.findall(r"\d+", v)]
    return a if parts(a) >= parts(b) else b


def _filetime(n: int) -> datetime | None:
    """Windows' own count, in tenths of a microsecond since 1601."""
    try:
        at = datetime(1601, 1, 1, tzinfo=timezone.utc) + timedelta(microseconds=n // 10)
        return at.astimezone().replace(tzinfo=None, microsecond=0) if at.year > 2000 else None
    except (OverflowError, OSError, ValueError):
        return None


# ---------- the registry ----------
class Registry:
    """Reads (and for changed_back.py, writes) the registry. A test has one of its own."""

    @staticmethod
    def _hive(hive: str):
        import winreg

        return {"HKCU": winreg.HKEY_CURRENT_USER, "HKLM": winreg.HKEY_LOCAL_MACHINE}[hive]

    @contextmanager
    def _open(self, hive: str, key: str, write: bool = False):
        import winreg

        access = (winreg.KEY_SET_VALUE if write else winreg.KEY_READ) | winreg.KEY_WOW64_64KEY
        with (winreg.CreateKeyEx if write else winreg.OpenKey)(self._hive(hive), key, 0, access) as k:
            yield k

    def values(self, hive: str, key: str) -> dict:
        """{name: value}. A key that isn't there is empty; one that can't be read raises."""
        import winreg

        try:
            with self._open(hive, key) as k:
                return {name: value for name, value, _ in (winreg.EnumValue(k, i) for i in range(winreg.QueryInfoKey(k)[1]))}
        except FileNotFoundError:
            return {}

    def keys(self, hive: str, key: str) -> list[str]:
        import winreg

        try:
            with self._open(hive, key) as k:
                return [winreg.EnumKey(k, i) for i in range(winreg.QueryInfoKey(k)[0])]
        except FileNotFoundError:
            return []

    def written(self, hive: str, key: str) -> datetime | None:
        import winreg

        with self._open(hive, key) as k:
            return _filetime(winreg.QueryInfoKey(k)[2])

    def put(self, hive: str, key: str, name: str, value):
        """value: bytes, a number, words, or None to take it out."""
        import winreg

        with self._open(hive, key, write=True) as k:
            if value is None:
                try:
                    winreg.DeleteValue(k, name)
                except FileNotFoundError:
                    pass
            else:
                kind = winreg.REG_BINARY if isinstance(value, bytes) else winreg.REG_DWORD if isinstance(value, int) else winreg.REG_SZ
                winreg.SetValueEx(k, name, 0, kind, value)


# ---------- Windows ----------
class Windows:
    def __init__(self, registry=None, inf: Path = Path(r"C:\Windows\INF")):
        self.registry, self.inf = registry or Registry(), inf
        self.failed: set[str] = set()  # the kinds of change he couldn't look for just now

    def look(self, playing: bool = False) -> dict:
        """playing: a game is on, which may have a screen mode of its own."""
        found, self.failed = {}, set()
        for name, read in (("programs", self.programs), ("apps", self.apps), ("games", self.games), ("drivers", self.drivers), ("starts", self.starts),
                           ("services", self.services), ("settings", lambda: self.settings(screens=not playing))):
            try:
                found[name] = read()
            except Exception as e:  # whatever is wrong with one list, the others still count
                self.failed.add(name)
                print(f"[what changed] couldn't read {name}: {e.__class__.__name__}: {e}")
        return found

    def _uninstall(self):
        """(name, version, when it was written, the date its installer gave, its folder) of each program in Settings, Apps."""
        rows = []
        for hive, key in (("HKLM", _CV), ("HKLM", _CV32), ("HKCU", _CV)):
            key += r"\Uninstall"
            for sub in self.registry.keys(hive, key):
                if sub.startswith("Steam App "):
                    continue  # see games
                try:
                    v = self.registry.values(hive, f"{key}\\{sub}")
                    at = self.registry.written(hive, f"{key}\\{sub}")
                except OSError:
                    continue
                name = v.get("DisplayName")
                if not name or v.get("SystemComponent") == 1 or v.get("ParentKeyName") or v.get("ReleaseType") in ("Security Update", "Update Rollup", "Hotfix"):
                    continue
                version = label(v.get("DisplayVersion"))
                rows.append((unnumbered(name, version), version, at, str(v.get("InstallDate") or ""), str(v.get("InstallLocation") or "").strip('" ')))
        return rows

    def programs(self) -> dict:
        found: dict = {}
        for name, version, *_ in self._uninstall():
            k = name.casefold()
            found[k] = [name, _newest(version, found[k][1]) if k in found else version]
        return found

    def apps(self) -> dict:
        """From the Store. Microsoft's own come and go with Windows, so they are left out."""
        found = {}
        for full in self.registry.keys("HKCU", _STORE):
            family, _, rest = full.partition("_")
            if not rest or re.match(r"(?:microsoft(?:windows|corporationii)?|windows)\.|[0-9a-f]{8}-[0-9a-f-]{20,}$", family, re.I) or "_neutral_split" in full:
                continue
            name = spaced(re.sub(r"^\w+\.(?=\w)", "", family))
            version = rest.split("_")[0]
            found[family.casefold()] = [label(name), _newest(version, found[family.casefold()][1]) if family.casefold() in found else version]
        return found

    @staticmethod
    def games() -> dict:
        """Steam's, with when each was last updated for a version."""
        from . import my_games

        home, _ = my_games._folders()
        libraries = {str(home).casefold(): home}
        for k, v in my_games._pairs(home / "steamapps" / "libraryfolders.vdf"):
            if k == "path":
                libraries.setdefault(str(Path(v)).casefold(), Path(v))
        found = {}
        for library in libraries.values():
            for file in (library / "steamapps").glob("appmanifest_*.acf") if (library / "steamapps").is_dir() else ():
                game: dict = {}
                for k, v in my_games._pairs(file):
                    game.setdefault(k, v)
                if game.get("appid") and game.get("name") and not my_games._NOT_ONE.match(game["name"]):
                    found[game["appid"]] = [label(game["name"]), game.get("lastupdated") or "0"]
        return found

    def drivers(self) -> dict:
        """Other makers' only: Windows' own change with Windows."""
        found = {}
        for kind in self.registry.keys("HKLM", _CLASS):
            try:
                devices = [d for d in self.registry.keys("HKLM", f"{_CLASS}\\{kind}") if re.fullmatch(r"\d{4}", d)]
            except OSError:
                continue
            for d in devices:
                try:
                    v = self.registry.values("HKLM", f"{_CLASS}\\{kind}\\{d}")
                except OSError:
                    continue
                name, maker, version = label(v.get("DriverDesc")), str(v.get("ProviderName") or ""), str(v.get("DriverVersion") or "")
                if not name or not version or maker.casefold() in ("microsoft", ""):
                    continue
                graphics = kind.casefold() == "{4d36e968-e325-11ce-bfc1-08002be10318}"
                if graphics and maker.casefold().startswith("nvidia"):
                    version = nvidia(version)
                k = f"{'display' if graphics else kind.casefold()}|{name.casefold()}"
                found[k] = [name, _newest(version, found[k][1]) if k in found else version]
        return found

    def _links(self) -> list[tuple[str, Path]]:
        import os

        return [(hive, Path(os.environ[var]) / r"Microsoft\Windows\Start Menu\Programs\Startup") for hive, var in (("HKCU", "APPDATA"), ("HKLM", "ProgramData")) if os.environ.get(var)]

    def starts(self) -> dict:
        """What starts with the computer, and whether that is on: {"HKCU|Run|Steam": ["Steam", "on"]}."""
        found = {}
        for hive, key, group in RUNS:
            off = self.registry.values(hive, f"{APPROVED}\\{group}")
            for name in self.registry.values(hive, key):
                if name:
                    found[f"{hive}|{group}|{name}"] = [start_name(name), "off" if switched_off(off.get(name)) else "on"]
        for hive, folder in self._links():
            off = self.registry.values(hive, APPROVED + r"\StartupFolder")
            for f in sorted(folder.iterdir()) if folder.is_dir() else ():
                if f.name.casefold() != "desktop.ini":
                    found[f"{hive}|StartupFolder|{f.name}"] = [start_name(f.stem), "off" if switched_off(off.get(f.name)) else "on"]
        return found

    def services(self) -> dict:
        """What other programs keep running from when the computer starts."""
        found = {}
        for name in self.registry.keys("HKLM", _SERVICES):
            if re.search(r"_[0-9a-f]{4,8}$", name):
                continue  # one user's copy, called something else at every sign-in
            try:
                v = self.registry.values("HKLM", f"{_SERVICES}\\{name}")
            except OSError:
                continue
            path = str(v.get("ImagePath") or "").strip('"').casefold()
            if v.get("Start") != 2 or not (v.get("Type") or 0) & 0x30 or not path or re.match(r"(?:\\\?\?\\)?(?:%systemroot%|%windir%|[a-z]:\\windows|\\?system32|system32)", path) or r"\windows defender" in path:
                continue
            shown = str(v.get("DisplayName") or "")
            found[re.sub(r"\d+(?:\.\d+)+$", "", name).casefold()] = [label(name if shown.startswith("@") or not shown else shown), "on"]
        return found

    def settings(self, screens: bool = True) -> dict:
        r, found = self.registry, {}
        scheme = str(r.values("HKLM", _POWER).get("ActivePowerScheme") or "").casefold()
        if scheme:
            shown = str(r.values("HKLM", f"{_POWER}\\{scheme}").get("FriendlyName") or "").rsplit(",", 1)[-1]
            found["power"] = ["your power plan", f"{POWER_NAMES.get(scheme) or label(shown) or 'another plan'}|{scheme}"]
        proxy = r.values("HKCU", _PROXY)
        found["proxy"] = ["the internet proxy", "on" if proxy.get("ProxyEnable") else "off"]
        found["proxy script"] = ["the internet proxy script", "on" if proxy.get("AutoConfigURL") else "off"]
        browser = str(r.values("HKCU", r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice").get("ProgId") or "")
        if browser:
            found["browser"] = ["your default browser", next((name for start, name in _BROWSERS if browser.casefold().startswith(start.casefold())), "another browser")]
        for key, name, where, value in (("gpu scheduling", "hardware-accelerated graphics scheduling", r"SYSTEM\CurrentControlSet\Control\GraphicsDrivers", "HwSchMode"),
                                        ("memory integrity", "memory integrity", r"SYSTEM\CurrentControlSet\Control\DeviceGuard\Scenarios\HypervisorEnforcedCodeIntegrity", "Enabled")):
            v = r.values("HKLM", where).get(value)
            if v is not None:
                found[key] = [name, "on" if v == (2 if value == "HwSchMode" else 1) else "off"]
        for what, name in (("microphone", "microphone access for apps"), ("webcam", "camera access for apps")):
            v = r.values("HKCU", f"{_CONSENT}\\{what}").get("Value")
            if v in ("Allow", "Deny"):
                found[what] = [name, "on" if v == "Allow" else "off"]
        version = r.values("HKLM", r"Software\Microsoft\Windows NT\CurrentVersion")
        if version.get("DisplayVersion"):
            build = int(version.get("CurrentBuild") or 0)
            found["windows"] = ["Windows", f"{'11' if build >= 22000 else '10'} {label(version['DisplayVersion'])}"]
        if screens:
            try:
                for device, mode in screen_modes().items():
                    found[f"screen {device}"] = ["your screen", mode]
            except Exception as e:
                print(f"[what changed] couldn't read the screens: {e.__class__.__name__}: {e}")
        return found

    # ---------- with a date ----------
    def dated(self, since: datetime, updates: bool = True) -> list[Change]:
        """updates: also ask Windows for the history of its updates, which starts a program for it."""
        found = []
        for read in (self._dated_programs, self._dated_games, self._dated_drivers, self._dated_starts, *([self.windows_updates] if updates else [])):
            try:
                found += [c for c in read(since) if c.when >= since]
            except Exception as e:
                print(f"[what changed] {read.__name__}: {e.__class__.__name__}: {e}")
                self.failed.add(_READS.get(read.__name__, "updates"))
        named = {c.name.casefold() for c in found if c.kind == "driver" and not c.key.count("|")}
        return [c for c in found if not (c.key.count("|") == 1 and c.name.casefold() in named)]  # NVIDIA's is in the list of programs too

    def _dated_programs(self, since) -> list[Change]:
        rows = self._uninstall()
        together = Counter(at for _, _, at, *_ in rows if at)
        found = {}
        for name, version, at, date, folder in rows:
            day = None
            if re.fullmatch(r"20\d{6}", date):
                try:
                    day = datetime.strptime(date, "%Y%m%d")
                except ValueError:
                    pass
            if day and at and at.date() == day.date():
                when, only_day = at, False
            elif day:
                when, only_day = day, True
            elif at and together[at] < MANY_AT_ONCE:
                when, only_day = at, False
            else:
                continue
            driver = bool(re.search(r"\bdrivers?\b", name, re.I))
            c = Change("driver" if driver else "program", "came" if driver else self._new_or_not(folder, when), name, when.isoformat(), now=version, key=name.casefold(), day=only_day)
            if name.casefold() not in found or found[name.casefold()].at < c.at:
                found[name.casefold()] = c
        return list(found.values())

    @staticmethod
    def _new_or_not(folder: str, when: datetime) -> str:
        """An installer writes the same date for an update, but the folder is as old as the program."""
        try:
            made = datetime.fromtimestamp(Path(folder).stat().st_ctime) if folder else None
        except (OSError, ValueError, OverflowError):
            made = None
        return "came" if made is None else "updated" if made < when - timedelta(days=1) else "added"

    def _dated_games(self, since) -> list[Change]:
        return [Change("game", "updated", name, datetime.fromtimestamp(int(at)).isoformat(), key=id) for id, (name, at) in self.games().items() if at.isdecimal() and int(at) > 10 ** 9]

    def _dated_drivers(self, since) -> list[Change]:
        """Each driver of another maker leaves an oemNN.inf, made at the moment it came."""
        found = {}
        for f in self.inf.glob("oem*.inf"):
            at = datetime.fromtimestamp(f.stat().st_ctime).replace(microsecond=0)
            if at < since:
                continue
            raw = f.read_bytes()[:400_000]
            text = raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8", errors="replace")
            maker, version = _inf(text, "Provider"), re.search(r"^\s*DriverVer\s*=\s*[\d/]+\s*,\s*([\d.]+)", text, re.I | re.M)
            kind = _inf(text, "Class")
            if not maker or maker.casefold().startswith("microsoft"):
                continue
            graphics = kind.casefold() == "display"
            v = version[1] if version else ""
            v = nvidia(v) if graphics and maker.casefold().startswith("nvidia") else v
            name = f"{re.sub(r'[ ,]+(?:Inc|Corporation|Corp|Ltd|LLC|GmbH|Co)[.]?(?=$|[ ,]).*', '', maker, flags=re.I)} {_DEVICES.get(kind.casefold(), 'device')} driver"
            c = Change("driver", "came", label(name), at.isoformat(), now=v, key=f"{'display' if graphics else kind.casefold()}|{name.casefold()}")
            if c.key not in found or found[c.key].at < c.at:
                found[c.key] = c
        return list(found.values())

    def _dated_starts(self, since) -> list[Change]:
        """Windows writes down when something was switched off at startup, not when it was switched on."""
        found, now = [], self.starts()
        for hive in ("HKCU", "HKLM"):
            for group in ("Run", "Run32", "StartupFolder"):
                for name, v in self.registry.values(hive, f"{APPROVED}\\{group}").items():
                    key = f"{hive}|{group}|{name}"
                    at = _filetime(int.from_bytes(v[4:12], "little")) if switched_off(v) and len(v) >= 12 else None
                    if at and key in now:
                        found.append(Change("starts", "off", now[key][0], at.isoformat(), was="on", now="off", key=key))
        return found

    def windows_updates(self, since) -> list[Change]:
        """Windows' own history of its updates. The virus scanner's daily lists are left out."""
        done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _HISTORY], capture_output=True, text=True, encoding="utf-8", errors="replace",
                             timeout=30, creationflags=NO_WINDOW)
        if done.returncode:
            raise OSError(done.stderr.strip()[:200] or "Windows' update history didn't answer")
        rows = json.loads(done.stdout) if done.stdout.strip() else []
        return updates_in([rows] if isinstance(rows, dict) else rows)


_READS = {"_dated_programs": "programs", "_dated_games": "games", "_dated_drivers": "drivers", "_dated_starts": "starts"}
_HISTORY = ("$ErrorActionPreference='Stop'; [Console]::OutputEncoding=[Text.Encoding]::UTF8; $s=(New-Object -ComObject Microsoft.Update.Session).CreateUpdateSearcher(); $n=[Math]::Min($s.GetTotalHistoryCount(),400); "
            "if($n -gt 0){@($s.QueryHistory(0,$n) | Where-Object {$_.Title -and $_.Title -notmatch 'Security Intelligence|Defender|Malicious Software'} | "
            "ForEach-Object {@{t=[string]$_.Title;d=$_.Date.ToString('s');o=[int]$_.Operation;r=[int]$_.ResultCode}}) | ConvertTo-Json -Compress}")
_DEVICES = {"display": "graphics", "media": "sound", "net": "network", "bluetooth": "Bluetooth", "hidclass": "input", "keyboard": "keyboard", "mouse": "mouse", "usb": "USB",
            "printer": "printer", "camera": "camera", "image": "camera", "monitor": "monitor", "system": "system", "audioendpoint": "sound", "softwarecomponent": "software", "extension": "add-on"}


def _inf(text: str, name: str) -> str:
    """A value from an .inf file, which may stand for one of its [Strings]."""
    m = re.search(rf"^\s*{name}\s*=\s*([^;\r\n]+)", text, re.I | re.M)
    value = m[1].strip().strip('"') if m else ""
    if re.fullmatch(r"%[^%]+%", value):
        m = re.search(rf"^\s*{re.escape(value[1:-1])}\s*=\s*\"?([^\";\r\n]+)", text, re.I | re.M)
        value = m[1].strip() if m else ""
    return value


def nvidia(version: str) -> str:
    """As NVIDIA calls it: 32.0.16.2147 is 621.47."""
    digits = "".join(version.split(".")[-2:])[-5:]
    return f"{digits[:3]}.{digits[3:]}" if version.count(".") == 3 and len(digits) == 5 else version


def switched_off(value) -> bool:
    """In Task Manager's list. The first byte is odd then."""
    return bool(isinstance(value, bytes) and value and value[0] & 1)


def start_name(name: str) -> str:
    auto = re.match(r"(GoogleChrome|MicrosoftEdge|Brave|Opera)\w*AutoLaunch", name)
    if auto:
        return {"GoogleChrome": "Google Chrome", "MicrosoftEdge": "Microsoft Edge"}.get(auto[1], auto[1])
    return label(spaced(re.sub(r"(?<=\w)\.(?:exe|lnk)$", "", name, flags=re.I)))


def updates_in(rows: list) -> list[Change]:
    found = []
    for r in rows:
        title = str(r.get("t") or "")
        if not title or re.match(r"9[A-Z0-9]{11}-", title) or re.search(r"Security Intelligence|Defender|Malicious Software", title, re.I):
            continue  # an app from the Store, or the virus scanner
        try:
            at = datetime.fromisoformat(str(r["d"])).replace(tzinfo=timezone.utc).astimezone().replace(tzinfo=None, microsecond=0)  # it counts in UTC
        except (KeyError, ValueError):
            continue
        worked, taken_out = r.get("r") in (2, 3), r.get("o") == 2
        if not worked and r.get("r") != 4:
            continue  # stopped half way, or still going on
        found.append(Change("windows", "failed" if not worked else "removed" if taken_out else "added", update_name(title), at.isoformat(), key=(re.search(r"KB\d+", title) or [""])[0]))
    return found


def update_name(title: str) -> str:
    """ "2026-12 Cumulative Update for Windows 10 Version 22H2 for x64-based Systems (KB5143583)" -> "the December Windows update"."""
    title = label(title)
    m = re.match(r"(20\d\d)-(\d\d) (.+)", title)
    if m and 1 <= int(m[2]) <= 12:
        month = datetime(2000, int(m[2]), 1).strftime("%B")
        what = ".NET" if ".NET" in m[3] else "Windows recovery" if "Recovery" in m[3] else "Windows preview" if "Preview" in m[3] else "Windows security" if "Security Update" in m[3] else "Windows"
        return f"the {month} {what} update"
    if re.match(r"(?:Feature update to )?Windows 1\d.*version", title, re.I):
        return "a new version of Windows"
    return re.sub(r"\s*\(KB\d+\)$", "", title)


# ---------- the screens ----------
def same_mode(a: str, b: str) -> bool:
    """Windows says 59 hertz one day and 60 the next, for the same thing."""
    x, y = (re.findall(r"\d+", v or "") for v in (a, b))
    return len(x) == len(y) == 3 and x[:2] == y[:2] and abs(int(x[2]) - int(y[2])) <= 1


def screen_modes() -> dict[str, str]:
    """{"DISPLAY1|GSM5B09": "2560 by 1440 at 165 hertz"} of each screen in use, with the make of the monitor: Windows may number them differently next time."""
    import win32api
    import win32con

    found, i = {}, 0
    while True:
        try:
            d = win32api.EnumDisplayDevices(None, i)
        except Exception:  # there are no more
            return found
        i += 1
        if d.StateFlags & win32con.DISPLAY_DEVICE_ATTACHED_TO_DESKTOP:
            m = win32api.EnumDisplaySettings(d.DeviceName, win32con.ENUM_CURRENT_SETTINGS)
            if m.DisplayFrequency > 1:  # 0 and 1 stand for whatever the screen likes
                try:
                    monitor = win32api.EnumDisplayDevices(d.DeviceName, 0).DeviceID.split("\\")[1]
                except Exception:  # it doesn't say
                    monitor = ""
                found[f"{d.DeviceName}|{monitor}"] = f"{m.PelsWidth} by {m.PelsHeight} at {m.DisplayFrequency} hertz"


# ---------- a Mac ----------
class Mac:
    """Its own history of installs, the apps, and what starts by itself in the background."""

    def __init__(self, root: Path = Path("/"), home: Path | None = None):
        self.root, self.home = root, home or Path.home()
        self.failed: set[str] = set()

    def look(self, playing: bool = False) -> dict:
        found, self.failed = {}, set()
        for name, read in (("programs", self.programs), ("starts", self.starts)):
            try:
                found[name] = read()
            except Exception as e:
                self.failed.add(name)
                print(f"[what changed] couldn't read {name}: {e.__class__.__name__}: {e}")
        return found

    def programs(self) -> dict:
        found = {}
        for folder in (self.root / "Applications", self.home / "Applications"):
            for app in folder.glob("*.app") if folder.is_dir() else ():
                try:
                    info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
                except (OSError, ValueError, plistlib.InvalidFileException):
                    info = {}
                found[app.stem.casefold()] = [label(app.stem), label(info.get("CFBundleShortVersionString"))]
        return found

    def starts(self) -> dict:
        found = {}
        for where, folder in (("user", self.home), ("all", self.root)):
            for kind in ("LaunchAgents", "LaunchDaemons"):
                place = folder / "Library" / kind
                for f in sorted(place.glob("*.plist")) if place.is_dir() else ():
                    parts = [p for p in f.stem.split(".") if p.casefold() not in ("com", "org", "net", "io", "local", "plist", "app")]
                    found[f"{where}|{kind}|{f.stem}"] = [label(" ".join(parts).replace("-", " ")) or label(f.stem), "on"]
        return found

    def dated(self, since: datetime, updates: bool = True) -> list[Change]:
        try:
            rows = plistlib.loads((self.root / "Library/Receipts/InstallHistory.plist").read_bytes())
        except (OSError, ValueError, plistlib.InvalidFileException) as e:
            print(f"[what changed] couldn't read what was installed: {e.__class__.__name__}: {e}")
            self.failed |= {"updates", "programs"}
            return []
        found: dict = {}
        for r in rows if isinstance(rows, list) else ():
            name, at = label(r.get("displayName")), r.get("date")
            if not name or not isinstance(at, datetime) or re.search(r"XProtect|MRT|Gatekeeper|ConfigData|SecureBoot", name, re.I):
                continue  # macOS's own virus lists
            at = at.replace(tzinfo=timezone.utc).astimezone().replace(tzinfo=None)
            if at >= since:
                own = bool(re.match(r"macOS|Safari|Command Line Tools|Rapid Security", name, re.I))
                c = Change("windows" if own else "program", "came", name, at.isoformat(), now=label(r.get("displayVersion")), key=name.casefold())
                if c.key not in found or found[c.key].at < c.at:
                    found[c.key] = c
        return list(found.values())


def make_state():
    return Windows() if IS_WINDOWS else Mac() if IS_MAC else None
