"""What this PC is doing right now, read from Windows (or a Mac): processor, memory, graphics card, disks, programs, network.

Only reads. health.py turns the numbers into something to say. Anything that can't be read (no NVIDIA card, no
pywin32, not Windows) is left out rather than failing.
"""
from __future__ import annotations

import os
import re
import socket
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field

IS_WINDOWS = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"
NO_WINDOW = 0x08000000 if IS_WINDOWS else 0
GB = 2 ** 30
ME = "jarvis"  # the program name this process and its helpers are counted under

# Programs that are part of Windows, or that belong to no window, in words. None of them is ever offered for closing.
SYSTEM = {
    "system": "Windows itself", "secure system": "Windows itself", "registry": "Windows itself", "memory compression": "Windows itself", "svchost.exe": "Windows' own services",
    "msmpeng.exe": "Windows' virus scanner", "dwm.exe": "Windows' own display", "explorer.exe": "File Explorer", "csrss.exe": "Windows itself",
    "searchindexer.exe": "Windows Search", "searchhost.exe": "Windows Search", "searchprotocolhost.exe": "Windows Search",
    "tiworker.exe": "Windows Update", "trustedinstaller.exe": "Windows Update", "mousocoreworker.exe": "Windows Update",
    "wmiprvse.exe": "Windows' own services", "audiodg.exe": "Windows' sound", "vmmem": "a virtual machine", "vmmemwsl": "a virtual machine",
    "vmwp.exe": "a virtual machine", "lsass.exe": "Windows itself", "services.exe": "Windows itself", "wininit.exe": "Windows itself",
    "winlogon.exe": "Windows itself", "ntoskrnl.exe": "Windows itself", "sihost.exe": "Windows itself", "conhost.exe": "Windows itself",
    "shellexperiencehost.exe": "Windows itself", "startmenuexperiencehost.exe": "Windows itself", "lockapp.exe": "Windows itself",
    "windowserver": "macOS's own display", "kernel_task": "macOS itself", "launchd": "macOS itself", "mds_stores": "Spotlight, macOS's search",
    "mds": "Spotlight, macOS's search", "mdworker_shared": "Spotlight, macOS's search", "coreaudiod": "macOS's sound", "backupd": "Time Machine",
    "softwareupdated": "macOS's updates", "finder": "Finder", "dock": "the Dock", "codex": "Codex, which I think with", "terminal": "Terminal, which I run in",
    "codex.exe": "Codex, which I think with", "msedgewebview2.exe": "web views inside other apps", "python.exe": "Python", "pythonw.exe": "Python",
}


@dataclass
class App:
    """A program, with all its processes counted together."""
    name: str               # "chrome.exe"
    label: str = ""         # "Google Chrome"
    cpu: float = 0.0        # share of the whole processor, in percent
    memory: float = 0.0     # bytes
    gpu: float = 0.0        # share of the graphics card, in percent
    game: bool = False
    window: bool = False    # it has a window, so it can be asked to close
    pid: int = 0

    @property
    def closeable(self) -> bool:
        return self.window and not self.game and self.name.lower() not in SYSTEM and self.name != ME


@dataclass
class Card:
    """The graphics card."""
    name: str = ""
    temperature: int | None = None
    limit: int | None = None   # where it starts slowing itself down
    load: float | None = None  # percent
    used: float = 0.0          # its own memory, bytes
    total: float = 0.0
    fan: int | None = None     # percent


@dataclass
class Disk:
    name: str      # "C" (or a path, off Windows)
    root: str
    total: float
    free: float
    busy: float | None = None  # percent of the time

    @property
    def percent(self) -> float:
        return 100 * (1 - self.free / self.total) if self.total else 0.0


@dataclass
class Now:
    cpu: float = 0.0           # percent
    memory: float = 0.0        # percent
    memory_used: float = 0.0   # bytes
    memory_total: float = 0.0
    card: Card | None = None
    disks: list[Disk] = field(default_factory=list)
    apps: list[App] = field(default_factory=list)
    days_on: float = 0.0       # since Windows was last restarted


@dataclass
class Net:
    connected: bool = True     # there is a network at all
    router: bool | None = None  # the router answers (None: couldn't tell)
    online: bool = True        # the outside world answers
    names: bool = True         # site names can be looked up
    sign_in: bool = False      # a hotel or school page is in the way
    ms: float | None = None    # how long an answer takes to start


class Readings:
    def __init__(self):
        self._labels: dict[str, str] = {}
        self._nvml = None
        self._lock = threading.Lock()

    # ---------- the whole picture ----------
    def now(self, seconds: float = 1.0, windows=lambda: []) -> Now:
        """Measured over `seconds`. windows: a function giving (window, title, program) of each open window."""
        import psutil

        gpu = _Counters()
        before, whole, at = self._processes(), psutil.cpu_times(), time.monotonic()
        time.sleep(seconds)
        after, whole2, took = self._processes(), psutil.cpu_times(), time.monotonic() - at
        gpu_by_pid, busy = gpu.read()
        n = self.light(_share(whole, whole2))
        for d in n.disks:
            d.busy = busy.get(d.name)
        n.apps = self._apps(before, after, took, gpu_by_pid)
        try:
            open_ = {program.lower() for _, _, program in windows()}
        except Exception:
            open_ = set()
        self._describe(n.apps, open_)
        return n

    def light(self, cpu: float = 0.0) -> Now:
        """Everything but the programs: cheap enough for once a minute."""
        import psutil

        m = psutil.virtual_memory()
        return Now(cpu=cpu, memory=m.percent, memory_used=m.total - m.available, memory_total=m.total, card=self.card(),
                   disks=self.disks(), days_on=(time.time() - psutil.boot_time()) / 86400)

    def disks(self) -> list[Disk]:
        import psutil

        found = []
        for p in psutil.disk_partitions():
            if IS_WINDOWS and "fixed" not in p.opts or not IS_WINDOWS and p.mountpoint != "/":
                continue
            try:
                u = psutil.disk_usage(p.mountpoint)
            except OSError:  # locked, or gone
                continue
            if u.total > 8 * GB:
                found.append(Disk(p.mountpoint[0].upper() if IS_WINDOWS else p.mountpoint, p.mountpoint, u.total, u.free))
        return found

    # ---------- programs ----------
    @staticmethod
    def _processes() -> dict:
        import psutil

        if IS_WINDOWS and (found := _snapshot()):
            return found
        found = {}
        for p in psutil.process_iter(["name", "ppid", "cpu_times", "memory_info"]):
            i = p.info
            if p.pid and i["cpu_times"]:  # 0 is what Windows calls doing nothing
                found[p.pid] = (_whose(p, i["name"] or ""), i["ppid"], i["cpu_times"].user + i["cpu_times"].system,
                                i["memory_info"].rss if i["memory_info"] else 0)
        return found

    @staticmethod
    def _apps(before: dict, after: dict, took: float, gpu: dict, me: int | None = None, processors: int | None = None) -> list[App]:
        """Processes counted together by program. Jarvis and whatever he started count as him."""
        mine, own = {me or os.getpid()}, me or os.getpid()
        parent = after.get(own, ("", 0, 0, 0))
        if parent[1] in after and after[parent[1]][0].lower().startswith("python"):
            mine.add(parent[1])  # a virtual environment's python.exe starts the real one
        for _ in range(4):
            mine |= {pid for pid, p in after.items() if p[1] in mine}
        apps: dict[str, App] = {}
        room = took * (processors or os.cpu_count() or 1)
        private = {} if isinstance(after, Snapshot) else _private_memory()
        for pid, (name, _, spent, memory) in after.items():
            key = ME if pid in mine else name
            a = apps.setdefault(key.lower(), App(key, pid=pid))
            was = before.get(pid)
            a.cpu += 100 * max(0.0, spent - (was[2] if was and was[0] == name else spent)) / room
            a.memory += private.get(pid, memory)
            a.gpu += gpu.get(pid, 0.0)
        for a in apps.values():
            a.gpu = min(a.gpu, 100.0)
        return sorted(apps.values(), key=lambda a: -a.memory)

    def _describe(self, apps: list[App], windows: set, most: int = 8):
        """Names fit to say for the ones that matter (the `most` highest of each kind), and whether they are games or have a window."""
        big = {id(a) for by in ("cpu", "memory", "gpu") for a in sorted(apps, key=lambda a: -getattr(a, by))[:most]}
        for a in apps:
            a.window = _program(a.name) in windows
            if id(a) not in big:
                a.label = a.label or _plain_name(a.name)
                continue
            path = _path(a.pid)
            a.label = self._label(a.name, path)
            if a.name.lower() not in SYSTEM and a.name != ME:
                a.game = _is_game(path or a.name)

    def _label(self, name: str, path: str) -> str:
        low = name.lower()
        if low == ME:
            return "me"
        if low in SYSTEM:
            return SYSTEM[low]
        if low not in self._labels:
            self._labels[low] = _description(path) or _plain_name(name)
        return self._labels[low]

    # ---------- the graphics card ----------
    def card(self) -> Card | None:
        """From the NVIDIA driver, or None without one."""
        with self._lock:
            try:
                return self._read_card()
            except (OSError, AttributeError):
                self._nvml = False
                return None

    def _read_card(self) -> Card | None:
        import ctypes

        if self._nvml is None:
            lib = ctypes.WinDLL("nvml.dll") if IS_WINDOWS else ctypes.CDLL("libnvidia-ml.so.1")
            self._nvml = lib if lib.nvmlInit_v2() == 0 else False
        n = self._nvml
        handle = ctypes.c_void_p()
        if not n or n.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(handle)):
            return None

        def number(call, *args):
            v = ctypes.c_uint()
            return v.value if call(handle, *args, ctypes.byref(v)) == 0 else None
        name = ctypes.create_string_buffer(96)
        n.nvmlDeviceGetName(handle, name, 96)
        load, memory = (ctypes.c_uint * 2)(), (ctypes.c_ulonglong * 3)()  # (graphics, memory), (total, free, used)
        loaded = n.nvmlDeviceGetUtilizationRates(handle, load) == 0
        known = n.nvmlDeviceGetMemoryInfo(handle, memory) == 0
        return Card(name.value.decode(errors="replace").removeprefix("NVIDIA ").strip(), number(n.nvmlDeviceGetTemperature, 0),
                    number(n.nvmlDeviceGetTemperatureThreshold, 3) or number(n.nvmlDeviceGetTemperatureThreshold, 1),
                    float(load[0]) if loaded else None, memory[2] if known else 0, memory[0] if known else 0,
                    number(n.nvmlDeviceGetFanSpeed))

    # ---------- failing disks ----------
    def failing_disks(self) -> list[str]:
        """Names of the disks that report trouble with themselves. Takes a couple of seconds."""
        if IS_MAC:
            out = subprocess.run(["diskutil", "info", "/"], capture_output=True, text=True, errors="replace", timeout=30).stdout
            return ["inside this Mac"] if re.search(r"SMART Status:\s*Failing", out) else []
        if not IS_WINDOWS:
            return []
        import json

        out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                              "Get-PhysicalDisk | Select-Object FriendlyName, @{n='h';e={[string]$_.HealthStatus}} | ConvertTo-Json -Compress"],
                             capture_output=True, text=True, errors="replace", timeout=60, creationflags=NO_WINDOW).stdout
        found = json.loads(out) if out.strip() else []
        return [str(d.get("FriendlyName") or "one of your disks") for d in ([found] if isinstance(found, dict) else found)
                if str(d.get("h")) in ("Warning", "Unhealthy", "1", "2")]

    def thermal(self) -> int | None:
        """How warm a Mac says it is: 0 for fine, 1 for warm, 2 for hot enough to slow down, 3 for much too hot. None anywhere else."""
        try:
            from Foundation import NSProcessInfo

            return int(NSProcessInfo.processInfo().thermalState())
        except Exception:
            return None

    # ---------- the internet ----------
    def net(self) -> Net:
        """Where the connection stops, if it does. Asks two public name servers and Windows' own test page."""
        gateway = _gateway()
        if gateway == "":
            return Net(connected=False, router=False, online=False, names=False)
        got: dict = {}

        def answer(host):
            for _ in range(2):
                at = time.perf_counter()  # finer than monotonic, which counts in 16 ms steps on Windows
                try:
                    socket.create_connection((host, 443), 2).close()
                except OSError:
                    continue
                took = max(1.0, 1000 * (time.perf_counter() - at))
                got["ms"] = min(got.get("ms", took), took)

        def look_up():
            try:
                got["names"] = bool(socket.getaddrinfo("www.google.com", 443))
            except OSError:
                pass

        def page():
            import urllib.request

            try:
                with urllib.request.urlopen("http://www.msftconnecttest.com/connecttest.txt", timeout=3) as r:
                    got["page"] = r.read(200)
            except (OSError, ValueError):
                pass
        _together([(answer, "1.1.1.1"), (answer, "8.8.8.8"), (look_up,), (page,)], 4.5)
        real = b"Microsoft Connect Test" in got.get("page", b"")
        online = "ms" in got or real
        return Net(online=online, names="names" in got, sign_in=bool(got.get("page")) and not real, ms=got.get("ms"),
                   router=True if online else _pings(gateway) if gateway else None)

    def download_speed(self, seconds: float = 5.0) -> float | None:
        """Megabits a second, by downloading from Cloudflare's speed test for a few seconds. None if it couldn't."""
        import urllib.request

        got, counted_from, stop = 0, None, time.monotonic() + seconds + 1
        try:
            while time.monotonic() < stop:
                ask = urllib.request.Request("https://speed.cloudflare.com/__down?bytes=50000000", headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(ask, timeout=5) as r:
                    while time.monotonic() < stop:
                        piece = r.read(1 << 18)
                        if not piece:
                            break
                        if counted_from is None and time.monotonic() > stop - seconds:
                            counted_from, got = time.monotonic(), 0  # the first second only gets it up to speed
                        got += len(piece)
        except (OSError, ValueError):
            pass
        took = time.monotonic() - counted_from if counted_from else 0
        return got * 8 / 1e6 / took if took > 0.5 and got else None


def _together(jobs, seconds: float):
    """Run each (function, *arguments) on its own thread, and wait this long at most."""
    threads = [threading.Thread(target=j[0], args=j[1:], daemon=True) for j in jobs]
    for t in threads:
        t.start()
    stop = time.monotonic() + seconds
    for t in threads:
        t.join(max(0.0, stop - time.monotonic()))


def _share(a, b) -> float:
    """How busy the processor was between two psutil.cpu_times()."""
    # On Windows "system" already includes the interrupts listed beside it.
    parts = ("user", "system", "idle") if IS_WINDOWS else a._fields
    spent = {f: getattr(b, f) - getattr(a, f) for f in parts}
    total = sum(spent.values())
    return max(0.0, min(100.0, 100 * (1 - spent["idle"] / total))) if total > 0 else 0.0


class _Counters:
    """Windows' performance counters: each process's share of the graphics card, and how busy each disk is."""

    def __init__(self):
        self.query = None
        try:
            import win32pdh

            self.pdh = win32pdh
            self.query = win32pdh.OpenQuery()
            self.gpu = win32pdh.AddEnglishCounter(self.query, r"\GPU Engine(*)\Utilization Percentage")
            self.idle = win32pdh.AddEnglishCounter(self.query, r"\PhysicalDisk(*)\% Idle Time")
            win32pdh.CollectQueryData(self.query)
        except Exception:
            self._close()

    def _close(self):
        if self.query is not None:
            try:
                self.pdh.CloseQuery(self.query)
            except Exception:
                pass
        self.query = None

    def read(self) -> tuple[dict[int, float], dict[str, float]]:
        if self.query is None:
            return {}, {}
        try:
            self.pdh.CollectQueryData(self.query)
            gpu = self.pdh.GetFormattedCounterArray(self.gpu, self.pdh.PDH_FMT_DOUBLE)
            idle = self.pdh.GetFormattedCounterArray(self.idle, self.pdh.PDH_FMT_DOUBLE)
            return by_process(gpu), {letter: max(0.0, 100 - v) for name, v in idle.items() for letter in re.findall(r"([A-Z]):", name)}
        except Exception:
            return {}, {}
        finally:
            self._close()


def by_process(engines: dict[str, float]) -> dict[int, float]:
    """A process's share of the card is its busiest kind of work (3D, video, compute), as Task Manager counts it."""
    kinds: dict[tuple[int, str], float] = {}
    for name, v in engines.items():
        m = re.match(r"pid_(\d+)_.*engtype_(.*)", name)
        if m:
            kinds[int(m[1]), m[2]] = kinds.get((int(m[1]), m[2]), 0.0) + v
    out: dict[int, float] = {}
    for (pid, _), v in kinds.items():
        out[pid] = max(out.get(pid, 0.0), v)
    return out


class Snapshot(dict):
    """What _processes() gives, where the memory is already what each has to itself."""


def _snapshot() -> Snapshot | None:
    """Every process, in one question to Windows. psutil asks for all of them again for each one it may not look into, which
    took most of a second of the processor every minute. None: ask psutil after all."""
    import ctypes
    from ctypes import wintypes

    class Process(ctypes.Structure):  # SYSTEM_PROCESS_INFORMATION, as far as it is needed
        _fields_ = [("next", wintypes.ULONG), ("threads", wintypes.ULONG), ("private", ctypes.c_longlong), ("faults", wintypes.ULONG),
                    ("most_threads", wintypes.ULONG), ("cycles", ctypes.c_ulonglong), ("created", ctypes.c_longlong), ("user", ctypes.c_longlong),
                    ("kernel", ctypes.c_longlong), ("name_bytes", wintypes.USHORT), ("name_room", wintypes.USHORT), ("name", ctypes.c_void_p),
                    ("priority", wintypes.LONG), ("pid", ctypes.c_void_p), ("parent", ctypes.c_void_p)]

    try:
        ask, size, needed = ctypes.WinDLL("ntdll").NtQuerySystemInformation, 1 << 20, wintypes.ULONG()
        for _ in range(5):
            room = ctypes.create_string_buffer(size)
            answer = ask(5, room, wintypes.ULONG(size), ctypes.byref(needed)) & 0xFFFFFFFF  # 5: SystemProcessInformation
            if answer != 0xC0000004:  # it didn't fit
                break
            size = needed.value + (1 << 18)  # more may have started since
        if answer:
            return None
        found, at = Snapshot(), 0
        while True:
            p = Process.from_buffer(room, at)
            if p.pid:  # 0 is what Windows calls doing nothing
                name = ctypes.string_at(p.name, p.name_bytes).decode("utf-16-le", "replace") if p.name else ""
                found[p.pid] = (name, p.parent or 0, (p.user + p.kernel) / 1e7, float(p.private))
            if not p.next:
                return found
            at += p.next
    except (OSError, AttributeError, ValueError):
        return None


def _private_memory() -> dict[int, float]:
    """Memory each process has to itself, as Task Manager shows it; what programs share would be counted many times over."""
    try:
        import win32pdh

        query = win32pdh.OpenQuery()
        try:
            counter = win32pdh.AddEnglishCounter(query, r"\Process V2(*)\Working Set - Private")
            win32pdh.CollectQueryData(query)
            found = win32pdh.GetFormattedCounterArray(counter, win32pdh.PDH_FMT_LARGE)
        finally:
            win32pdh.CloseQuery(query)
        return {int(name.rsplit(":", 1)[1]): v for name, v in found.items() if re.search(r":\d+$", name)}
    except Exception:  # an older Windows
        return {}


def _whose(process, name: str) -> str:
    """A program's name. On a Mac an app's many helpers have names of their own, so they go by the app they are in."""
    if not IS_MAC:
        return name
    import psutil

    try:
        inside = re.search(r"/([^/]+)\.app/", process.exe())
    except (psutil.Error, OSError):  # one of macOS's own
        return name
    return inside[1] if inside else name


def _program(name: str) -> str:
    """As the list of open windows writes it."""
    if IS_MAC:
        from .mac.native import exe_of

        return exe_of(name)
    return name.lower()


def _path(pid: int) -> str:
    import psutil

    try:
        return psutil.Process(pid).exe()
    except (psutil.Error, OSError):
        return ""


def _is_game(path: str) -> bool:
    from . import games

    try:
        known = games._recognised() if IS_WINDOWS else ()
    except Exception:
        known = ()
    return games.game_name(path, "", known, games.also, games.not_games) is not None


def _description(path: str) -> str:
    """What the program calls itself: "Google Chrome" for chrome.exe."""
    try:
        import win32api

        language = win32api.GetFileVersionInfo(path, r"\VarFileInfo\Translation")[0]
        said = win32api.GetFileVersionInfo(path, r"\StringFileInfo\%04X%04X\FileDescription" % language)
    except Exception:
        return ""
    said = re.sub(r"\.exe$|[™®©]", "", (said or "").strip(), flags=re.I).strip()
    return said if 1 < len(said) <= 32 else ""


def _plain_name(name: str) -> str:
    stem = re.sub(r"\.exe$", "", name, flags=re.I)
    return stem[:1].upper() + stem[1:] if stem.islower() else stem


def _gateway() -> str | None:
    """The router's address; "" with no way out at all, None if it can't be told."""
    if IS_MAC:
        try:
            p = subprocess.run(["route", "-n", "get", "1.1.1.1"], capture_output=True, text=True, errors="replace", timeout=4)
        except (OSError, subprocess.SubprocessError):
            return None
        found = re.search(r"gateway:\s*(\S+)", p.stdout)
        return found[1] if found else "" if "not in table" in p.stdout + p.stderr else None  # a VPN has a way out and no router
    if not IS_WINDOWS:
        return None
    import ctypes

    row = (ctypes.c_uint * 14)()
    try:
        failed = ctypes.windll.iphlpapi.GetBestRoute(int.from_bytes(socket.inet_aton("1.1.1.1"), "little"), 0, row)
    except OSError:
        return None
    return "" if failed else socket.inet_ntoa(int(row[3]).to_bytes(4, "little"))


def _pings(address: str) -> bool:
    how = ["-n", "2", "-w", "800"] if IS_WINDOWS else ["-c", "2", "-t", "2"] if IS_MAC else ["-c", "2", "-w", "2"]
    try:
        out = subprocess.run(["ping", *how, address], capture_output=True, timeout=6, creationflags=NO_WINDOW).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return b"TTL=" in out.upper()
