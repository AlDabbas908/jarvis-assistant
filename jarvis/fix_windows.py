"""Reading what is wrong on Windows, and putting it right, for repairs.py.

Services, devices and network cards can only be changed by an administrator, which Jarvis isn't. For those Windows itself asks the user, in its
own window, about one PowerShell with a command from this file. Only numbers, and a device's id that Windows gave and that is checked, go into one.
"""
from __future__ import annotations

import base64
import json
import os
import re
import socket
import subprocess
import time
from pathlib import Path

from .actions.pc import ActionError
from .repairs import FIXES, StillGoing

NO_WINDOW = 0x08000000
SERVICES = {"printing": "Spooler", "sound": "Audiosrv", "bluetooth": "bthserv"}
# Each ends with the service running, whatever it was before, and with those that lean on it running again.
_AGAIN = "$with = @(Get-Service {0} -DependentServices | Where-Object {{ $_.Status -eq 'Running' }}); Restart-Service {0} -Force; $with | Start-Service -ErrorAction SilentlyContinue"
_RESTART = {
    "printing": _AGAIN.format("Spooler"),
    "sound": "Restart-Service AudioEndpointBuilder -Force; Start-Service Audiosrv",
    "bluetooth": _AGAIN.format("bthserv"),
    "updates": "Restart-Service wuauserv -Force; Restart-Service bits -Force",
}
_CLASSES = {"sound": ("MEDIA", "AudioEndpoint"), "camera": ("Camera", "Image"), "bluetooth": ("Bluetooth",), "screen": ("Monitor", "Display"),
            "any": ("Mouse", "Keyboard", "HIDClass", "USB", "USBDevice", "DiskDrive", "XnaComposite", "XboxComposite", "WPD", "Camera", "Image", "Ports")}
_PAGES = {"printers": "printers", "microphone": "privacy-microphone", "camera": "privacy-webcam", "wifi": "network-wifi", "bluetooth": "bluetooth", "apps": "appsfeatures", "drivers": "windowsupdate-optionalupdates", "clock": "dateandtime"}
_DEVICE_ID = re.compile(r"[\w\\&.{}#+@ -]{3,250}", re.A)
_PROXY = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
_CONSENT = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore"

# Windows' switches for Wi-Fi and Bluetooth, the ones in its quick settings. They only answer to a program that waits the way this does.
_RADIOS = r"""
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[void][Windows.Devices.Radios.Radio,Windows.System.Devices,ContentType=WindowsRuntime]
$as = ([WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($job, $kind) { $t = $as.MakeGenericMethod($kind).Invoke($null, @($job)); [void]$t.Wait(8000); $t.Result }
[void][Windows.Devices.Radios.RadioAccessStatus,Windows.System.Devices,ContentType=WindowsRuntime]
$may = Await ([Windows.Devices.Radios.Radio]::RequestAccessAsync()) ([Windows.Devices.Radios.RadioAccessStatus])
$radios = Await ([Windows.Devices.Radios.Radio]::GetRadiosAsync()) ([System.Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]])
"""
_KINDS = {"wifi": 1, "bluetooth": 3}


class WindowsSide:
    can = frozenset(FIXES)

    def __init__(self, pc):
        self.pc = pc
        self._sound = None

    # ---------- asking Windows ----------
    def _ask(self, script: str, timeout: float = 25) -> list:
        """What a PowerShell script gives, through ConvertTo-Json."""
        out = self.pc._powershell("$ErrorActionPreference='SilentlyContinue'; " + script, timeout).strip()
        got = json.loads(out) if out else []
        return got if isinstance(got, list) else [got]

    def _as_admin(self, script: str, timeout: float = 60):
        """Run a command of this file's with Windows' permission, which the user gives in Windows' own window."""
        import pywintypes
        import win32api
        import win32con
        import win32event
        import win32process
        from win32com.shell import shell, shellcon

        whole = f"$ErrorActionPreference='Stop'; try {{ {script}; exit 0 }} catch {{ exit 1 }}"
        powershell = Path(win32api.GetSystemDirectory()) / "WindowsPowerShell" / "v1.0" / "powershell.exe"  # never one that only goes by the name
        try:
            started = shell.ShellExecuteEx(fMask=shellcon.SEE_MASK_NOCLOSEPROCESS | shellcon.SEE_MASK_NOASYNC, lpVerb="runas", lpFile=str(powershell), nShow=win32con.SW_HIDE,
                                           lpParameters=f"-NoProfile -NonInteractive -EncodedCommand {base64.b64encode(whole.encode('utf-16-le')).decode()}")
        except pywintypes.error as e:
            raise ActionError("Windows didn't get your permission, so nothing has changed." if e.winerror == 1223 else "Windows wouldn't let me do that.") from e
        job = started["hProcess"]
        try:
            if win32event.WaitForSingleObject(job, int(timeout * 1000)) != win32event.WAIT_OBJECT_0:
                raise StillGoing("Windows is still busy with that.")
            if win32process.GetExitCodeProcess(job):
                raise ActionError("Windows tried that, and it didn't work.")
        finally:
            job.Close()

    # ---------- services ----------
    def service(self, name: str) -> str | None:
        import pywintypes
        import win32service
        import win32serviceutil

        try:
            state = win32serviceutil.QueryServiceStatus(SERVICES[name])[1]
        except pywintypes.error:  # not on this computer
            return None
        return "stopped" if state == win32service.SERVICE_STOPPED else "running"

    def restart(self, name: str):
        self._as_admin(_RESTART[name])

    # ---------- printers ----------
    def printers(self) -> list[dict]:
        import win32print

        try:
            usual = win32print.GetDefaultPrinter()
        except Exception:  # there is none
            usual = ""
        found = []
        for p in win32print.EnumPrinters(win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS, None, 2):
            state, jobs = p["Status"], self._jobs(p["pPrinterName"]) if p["cJobs"] else []
            says = state
            for j in jobs:  # an ordinary printer only says so of the document it was printing
                says |= 0x10 if j["status"] & 0x40 else 0
            wrong = {k for k, bits in (("paper", 0x10 | 0x40), ("jam", 0x8), ("open", 0x400000), ("ink", 0x40000), ("attention", 0x100000 | 0x800)) if says & bits}
            found.append({"name": p["pPrinterName"], "driver": p["pDriverName"] or "", "default": p["pPrinterName"] == usual, "off": bool(p["Attributes"] & 0x400 or state & (0x80 | 0x1000)),
                          "paused": bool(state & 0x1), "wrong": wrong, "jobs": jobs})
        return found

    @staticmethod
    def _jobs(printer: str) -> list[dict]:
        import win32print

        h = win32print.OpenPrinter(printer)
        try:
            out = []
            for j in win32print.EnumJobs(h, 0, 200, 1):
                try:
                    since = max(0.0, time.time() - j["Submitted"].timestamp())
                except (KeyError, OSError, ValueError):
                    since = 0.0
                s = j["Status"]
                out.append({"id": j["JobId"], "status": s, "age": since, "printing": bool(s & 0x10), "wrong": bool(s & (0x2 | 0x4 | 0x20 | 0x200))})
            return out
        finally:
            win32print.ClosePrinter(h)

    def _printer(self, name: str, does, access=None):
        import pywintypes
        import win32print

        try:
            h = win32print.OpenPrinter(name, access(win32print)) if access else win32print.OpenPrinter(name)
            try:
                does(win32print, h)
            finally:
                win32print.ClosePrinter(h)
        except pywintypes.error as e:
            raise ActionError("Windows wouldn't let me change that printer. Whoever set it up can.") from e

    def resume(self, name: str):
        self._printer(name, lambda win32print, h: win32print.SetPrinter(h, 0, None, 2),  # PRINTER_CONTROL_RESUME
                      lambda win32print: {"DesiredAccess": win32print.PRINTER_ACCESS_ADMINISTER})

    def clear(self, name: str, jobs: list[int]):
        """Drop these documents, and no others."""
        def drop(win32print, h):
            there = {j["JobId"] for j in win32print.EnumJobs(h, 0, 200, 1)}
            for j in jobs:
                if j in there:
                    win32print.SetJob(h, j, 0, None, 5)  # JOB_CONTROL_DELETE
        self._printer(name, drop)

    def set_usual(self, name: str):
        import win32print

        try:
            win32print.SetDefaultPrinter(name)
        except Exception as e:
            raise ActionError("Windows wouldn't make that the usual printer.") from e

    # ---------- sound ----------
    def _core(self):
        if self._sound is None:
            from .actions.sound import WindowsSound

            self._sound = WindowsSound()
        return self._sound

    def outputs(self) -> list[tuple[str, str]]:
        from .actions.sound import _spoken

        return [(o.id, _spoken(o)) for o in self._core().outputs()]

    def output(self) -> str:
        return self._core().current()

    def level(self) -> tuple[int, bool]:
        return self._core().level()

    def mic_level(self) -> tuple[int, bool] | None:
        """None if there is no microphone."""
        return self._core().mic_level()

    def mute(self, silent: bool):
        self._core().mute(silent)

    def mute_mic(self, silent: bool):
        self._core().mute_mic(silent)

    def turn_up(self, to: int):
        self.pc.volume("set", to)

    def move_sound(self, to: str):
        self._core().switch(to)

    # ---------- what Windows lets apps have ----------
    def blocked(self, what: str) -> bool:
        """Whether the privacy settings keep the microphone or webcam from ordinary programs, for everyone, for this user or for desktop apps."""
        import winreg

        for root, key in ((winreg.HKEY_LOCAL_MACHINE, what), (winreg.HKEY_CURRENT_USER, what), (winreg.HKEY_CURRENT_USER, rf"{what}\NonPackaged")):
            try:
                with winreg.OpenKey(root, rf"{_CONSENT}\{key}") as k:
                    if winreg.QueryValueEx(k, "Value")[0] == "Deny":
                        return True
            except OSError:
                pass
        return False

    def using(self, what: str) -> str:
        """The app that has the webcam now, or ""."""
        import winreg

        for part in ("", r"\NonPackaged"):
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf"{_CONSENT}\{what}{part}") as k:
                    names = [winreg.EnumKey(k, i) for i in range(winreg.QueryInfoKey(k)[0])]
                    for n in names:
                        if n == "NonPackaged":
                            continue
                        with winreg.OpenKey(k, n) as one:
                            try:
                                begun, ended = (winreg.QueryValueEx(one, v)[0] for v in ("LastUsedTimeStart", "LastUsedTimeStop"))
                            except OSError:
                                continue
                        if begun and not ended:
                            exe = n.rsplit("#", 1)[-1] if part else n.split("_")[0].rsplit(".", 1)[-1]
                            if part and not self._runs(exe):  # it was cut off with the camera on, and never said it had finished
                                continue
                            return re.sub(r"\.exe$", "", exe, flags=re.I)
            except OSError:
                pass
        return ""

    @staticmethod
    def _runs(exe: str) -> bool:
        import psutil

        return any((p.info["name"] or "").lower() == exe.lower() for p in psutil.process_iter(["name"]))

    # ---------- radios, network ----------
    def radios(self) -> dict[str, str]:
        """{"wifi": "on" | "off" | "blocked", "bluetooth": ...}, for those there are."""
        got = self._ask(_RADIOS + "ConvertTo-Json -Compress @($radios | ForEach-Object { @{k=[int]$_.Kind; s=[int]$_.State} })")
        names = {v: k for k, v in _KINDS.items()}
        return {names[r["k"]]: {1: "on", 2: "off"}.get(r["s"], "blocked") for r in got if r and r.get("k") in names}

    def radio_on(self, which: str):
        out = self._ask(_RADIOS + f"$r = $radios | Where-Object {{ [int]$_.Kind -eq {_KINDS[which]} }} | Select-Object -First 1; "
                        "$got = Await ($r.SetStateAsync('On')) ([Windows.Devices.Radios.RadioAccessStatus]); ConvertTo-Json -Compress @([int]$got)")
        if out != [1]:
            raise ActionError("Windows wouldn't switch it on. There may be a switch or a key for it on the computer itself.")

    def has_bluetooth(self) -> bool:
        return self._ask("ConvertTo-Json -Compress @(@(Get-CimInstance Win32_PnPEntity -Filter \"PNPClass='Bluetooth'\").Count)") != [0]

    def adapters(self) -> list[dict]:
        got = self._ask("ConvertTo-Json -Compress @(Get-NetAdapter -Physical | ForEach-Object { @{index=[int]$_.InterfaceIndex; name=[string]$_.Name; admin=[int]$_.InterfaceAdminStatus; "
                        "up=[int]$_.InterfaceOperationalStatus; medium=[int]$_.NdisPhysicalMedium} })")
        return [{"index": a["index"], "name": a["name"], "disabled": a["admin"] == 2, "up": a["up"] == 1, "wifi": a["medium"] in (1, 9)} for a in got if a and a["medium"] != 10]  # 10: Bluetooth's own

    def network(self, index: int, restart: bool):
        self._as_admin(f"Get-NetAdapter -InterfaceIndex {int(index)} | {'Restart' if restart else 'Enable'}-NetAdapter -Confirm:$false")

    def net(self):
        from .readings import Readings

        return Readings().net()

    def flush_names(self):
        if subprocess.run(["ipconfig", "/flushdns"], capture_output=True, timeout=15, creationflags=NO_WINDOW).returncode:
            raise ActionError("Windows wouldn't clear them.")

    def proxy(self) -> str:
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _PROXY) as k:
                return str(winreg.QueryValueEx(k, "ProxyServer")[0]) if winreg.QueryValueEx(k, "ProxyEnable")[0] else ""
        except OSError:
            return ""

    @staticmethod
    def proxy_answers(server: str) -> bool:
        """server: "10.0.0.1:8080" or "http=10.0.0.1:8080;https=..."."""
        first = re.sub(r"^\w+=", "", server.split(";")[0]).removeprefix("http://").rstrip("/")
        host, _, port = first.rpartition(":")
        try:
            socket.create_connection((host or first, int(port) if host else 80), 3).close()
            return True
        except (OSError, ValueError):
            return False

    def set_proxy(self, on: bool):
        import ctypes
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _PROXY, 0, winreg.KEY_SET_VALUE) as k:
                winreg.SetValueEx(k, "ProxyEnable", 0, winreg.REG_DWORD, int(on))
        except OSError as e:
            raise ActionError("Windows wouldn't change the proxy. Your school or work may have set it.") from e
        for what in (39, 37):  # programs that are open are told: settings changed, read them again
            ctypes.windll.wininet.InternetSetOptionW(None, what, None, 0)

    # ---------- devices and screens ----------
    def devices(self, kind: str) -> list[dict]:
        """The ones that are plugged in and don't work: id, name and Windows' number for why."""
        classes = ",".join(f"'{c}'" for c in _CLASSES[kind])
        got = self._ask(f"ConvertTo-Json -Compress @(Get-CimInstance Win32_PnPEntity -Filter 'ConfigManagerErrorCode <> 0' | Where-Object {{ $_.PNPClass -in @({classes})"
                        + (" -or -not $_.PNPClass" if kind == "any" else "") + " } | ForEach-Object { @{id=[string]$_.DeviceID; name=[string]$_.Name; code=[int]$_.ConfigManagerErrorCode} })")
        return [{"id": d["id"], "name": re.sub(r"\s+", " ", d["name"])[:60] or "A device", "code": d["code"]} for d in got if d and d["code"] not in (0, 45) and _DEVICE_ID.fullmatch(d["id"])]

    def device(self, which: str, does: str):
        if not _DEVICE_ID.fullmatch(which):
            raise ActionError("I can't tell Windows which device that is.")
        self._as_admin(f"pnputil /{'enable' if does == 'enable' else 'restart'}-device \"{which}\"; if ($LASTEXITCODE -notin 0,3010) {{ throw 'no' }}")

    def find_devices(self):
        self._as_admin("pnputil /scan-devices; if ($LASTEXITCODE) { throw 'no' }")

    def screens(self) -> tuple[int, int]:
        """(in use, connected)."""
        import ctypes
        from ctypes import byref, c_uint32

        used = ctypes.windll.user32.GetSystemMetrics(80)  # SM_CMONITORS
        there = self._ask("ConvertTo-Json -Compress @(@(Get-CimInstance -Namespace root\\wmi WmiMonitorID).Count)")
        paths, modes = c_uint32(), c_uint32()
        ctypes.windll.user32.GetDisplayConfigBufferSizes(2, byref(paths), byref(modes))  # 2: the ones in use. Two that show the same are two here
        return max(used, paths.value), max(used, int(there[0]) if there else 0)

    def extend(self):
        import ctypes

        if ctypes.windll.user32.SetDisplayConfig(0, None, 0, None, 0x80 | 0x4):  # SDC_APPLY, SDC_TOPOLOGY_EXTEND: what Win+P's "Extend" does
            raise ActionError("Windows wouldn't switch to both screens. Press the Windows key and P, and choose Extend.")

    # ---------- the desktop and apps ----------
    def restart_desktop(self):
        import psutil

        mine = psutil.Process().username()
        old = [p for p in psutil.process_iter(["name", "username"]) if (p.info["name"] or "").lower() == "explorer.exe" and p.info["username"] == mine]
        for p in old:
            p.kill()
        psutil.wait_procs(old, 5)
        end = time.monotonic() + 4
        while time.monotonic() < end:  # Windows starts it again by itself, mostly
            if self._runs("explorer.exe"):
                return
            time.sleep(0.3)
        subprocess.Popen(["explorer.exe"])

    def app(self, what: str) -> dict | None:
        import psutil

        from .actions import apps as names
        from .actions.pc import EXE_NAMES, match_processes
        from .readings import SYSTEM

        exes = [e for e in self.pc.running(what) if e.lower() not in SYSTEM]
        found = self.pc.resolve(what)
        if not exes and not (found and found[0] in ("app", "builtin")):
            return None
        pids = [p.pid for p in psutil.process_iter(["name"]) if p.info["name"] in exes and p.pid != os.getpid()]
        if exes:
            his = self.pc._shared(exes)  # Jarvis has a copy of that browser for himself, and his window may be in it
            theirs = self.pc._but_his_window(exes[0], self.pc.own_chrome.others()) or self.pc.own_chrome.others() if his else self.pc._but_his_window(exes[0])
            if theirs is not None:
                pids = [p.pid for t in theirs for p in (t, *t.children(recursive=True))]
        parents = {p.pid: p.info["ppid"] for p in psutil.process_iter(["ppid"])}
        mains = [i for i in pids if parents.get(i) not in pids]
        windows, stuck = _windows_of(set(pids))
        crashed = self._ask("ConvertTo-Json -Compress @(Get-WinEvent -FilterHashtable @{LogName='Application';ProviderName='Application Error';Id=1000;StartTime=(Get-Date).AddHours(-24)} -MaxEvents 60 | "
                            "ForEach-Object { [string]$_.Properties[0].Value })")
        want = names._norm(names.APP_ALIASES.get(names._norm(what), what))
        want = EXE_NAMES.get(want, want).replace(" ", "")
        its = {e.lower() for e in exes} or {e.lower() for e in match_processes(want, [c for c in crashed if isinstance(c, str)])}
        name = found[1] if found and found[0] in ("app", "builtin") else what[:1].upper() + what[1:]
        return {"name": name, "pids": sorted(pids), "mains": sorted(mains), "windows": windows, "stuck": stuck, "crashes": sum(isinstance(c, str) and c.lower() in its for c in crashed)}

    @staticmethod
    def end(pids: list[int]):
        import psutil

        there, denied = [], None
        for pid in pids:
            try:
                p = psutil.Process(pid)
                p.kill()
                there.append(p)
            except psutil.NoSuchProcess:
                pass
            except psutil.AccessDenied as e:
                denied = e
        if denied:
            raise ActionError(f"{'Part of it is closed, but Windows' if there else 'Windows'} won't let me close {'the rest' if there else 'that one'}. It was started by an administrator, so close it in Task Manager.") from denied
        if psutil.wait_procs(there, 5)[1]:
            raise ActionError("It won't close, even by force. Restarting the computer will do it.")

    def open_app(self, what: str):
        self.pc.open(what)

    # ---------- updates and the clock ----------
    def restart_waiting(self) -> bool:
        import winreg

        try:
            winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired").Close()
            return True
        except OSError:
            return False

    def free_space(self) -> int:
        import shutil

        return shutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\").free

    @staticmethod
    def clock_off() -> float | None:
        return clock_off()

    def set_clock(self):
        self._as_admin("Start-Service w32time; foreach ($i in 1..4) { w32tm /resync /force; if (-not $LASTEXITCODE) { break }; Start-Sleep 3 }; if ($LASTEXITCODE) { throw 'no' }")

    def open_settings(self, page: str):
        self.pc._start(f"ms-settings:{_PAGES[page]}")


def clock_off() -> float | None:
    """How many seconds this computer's clock is ahead of the internet's, or None if that can't be told."""
    import urllib.request
    from email.utils import parsedate_to_datetime

    try:
        with urllib.request.urlopen("http://www.msftconnecttest.com/connecttest.txt", timeout=5) as r:
            if b"Microsoft Connect Test" not in r.read(100):
                return None  # a sign-in page
            return time.time() - parsedate_to_datetime(r.headers["Date"]).timestamp()
    except (OSError, ValueError, TypeError):
        return None


def _windows_of(pids: set[int]) -> tuple[int, bool]:
    """(how many windows these have that can be seen, whether one of them isn't answering)."""
    import ctypes

    import win32gui
    import win32process

    user32 = ctypes.WinDLL("user32")
    user32.IsHungAppWindow.argtypes = [ctypes.c_void_p]
    seen, stuck = 0, False

    def one(w, _):
        nonlocal seen, stuck
        if win32process.GetWindowThreadProcessId(w)[1] in pids and win32gui.GetWindowText(w):
            hung = bool(user32.IsHungAppWindow(w))
            stuck = stuck or hung and bool(win32gui.GetWindow(w, 4) == 0)  # not something that belongs to another window
            seen += bool(win32gui.IsWindowVisible(w) or hung)
        return True
    if pids:
        win32gui.EnumWindows(one, None)
    return seen, stuck
