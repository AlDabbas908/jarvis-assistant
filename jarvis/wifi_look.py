"""Which devices are on the network this computer is on, for wifi_devices.py. It only looks:

- It asks "who has this address?" for each address of the network, which is what any computer asks before it speaks to another. On a Mac an empty
  message to each address has the system ask that.
- It asks all at once "who offers something here?", the question behind every list of printers and TVs, and asks the router what it calls them.
- Nothing is opened, signed in to, tried out or changed on any device, and nothing goes past the router.

`network()` is quick. `about()` says whether it can be a home at all, and is only asked when the user is to be asked.
"""
from __future__ import annotations

import ipaddress
import json
import os
import queue
import random
import re
import socket
import subprocess
import threading
import time
from dataclasses import dataclass

from .wifi_names import SERVICES, Said, announced, called_by, maker, question

LARGEST = 22          # the shortest prefix that can be a home: a thousand addresses. Schools and offices have more
ASK_SECONDS = 9.0     # for all addresses. One where nobody is takes about three
LISTEN = 2.5          # for what the devices announce
_MULTICAST = ("224.0.0.251", 5353)
_NOT_A_DEVICE = re.compile(r"00:00:00:00:00:00|ff:ff:ff:ff:ff:ff|01:00:5e.*|33:33.*")
BIG = "It's far bigger than a home's, more like a school's or an office's"
SIGN_IN = "Everyone signs in to it with a name of their own, as at a school or an office"
OPEN = "It has no password, as in a café or a hotel"
UNSURE = "?"            # how one gets into it couldn't be read, so the user is asked with that said
WORK = "It belongs to an organisation, as this computer sees it"


@dataclass(frozen=True)
class Net:
    id: str          # the router's hardware address: the same whatever the network is called
    router: str
    me: str
    prefix: int
    wifi: bool = True
    index: str = ""  # the system's name for the way in

    @property
    def all(self):
        return ipaddress.ip_network(f"{self.me}/{self.prefix}", strict=False)

    def near(self, ip: str) -> bool:
        try:
            return ipaddress.ip_address(ip) in self.all
        except ValueError:
            return False


@dataclass
class Seen:
    mac: str
    ip: str
    name: str = ""
    kind: str = ""
    maker: str = ""
    sure: bool = False   # the name is what it says of itself, not what the router has it down as


def _mac(raw) -> str:
    """ "0:1a:2b:3:4:5" or six bytes, as "00:1a:2b:03:04:05"."""
    parts = [f"{b:02x}" for b in raw] if isinstance(raw, (bytes, bytearray)) else [p.zfill(2) for p in str(raw).lower().replace("-", ":").split(":")]
    mac = ":".join(parts)
    return mac if re.fullmatch(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}", mac) and not _NOT_A_DEVICE.fullmatch(mac) else ""


def _of_a_home(ip: str) -> bool:
    a = ipaddress.ip_address(ip)
    return any(a in ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))


def _each(job, items, threads: int, seconds: float):
    """job(item) for each, many at once, and no longer than this. The threads don't keep him from closing."""
    todo, stop = queue.SimpleQueue(), time.monotonic() + seconds
    for i in items:
        todo.put(i)

    def work():
        while time.monotonic() < stop:
            try:
                job(todo.get_nowait())
            except queue.Empty:
                return
            except OSError:
                pass
    running = [threading.Thread(target=work, name="wifi look", daemon=True) for _ in range(threads)]
    for t in running:
        t.start()
    for t in running:
        t.join(max(0.0, stop - time.monotonic()))


class Look:
    """What is the same on every system."""

    def network(self) -> Net | None:
        """The home-sized network this computer is on, past any VPN, or None if it isn't on one."""
        raise NotImplementedError

    def about(self, net: Net) -> tuple[str, str]:
        """(what the network is called, why it can't be a home or "")."""
        return "", ""

    def _there(self, net: Net) -> dict[str, str]:
        """{address: hardware address} of what answers now."""
        raise NotImplementedError

    def devices(self, net: Net, named=lambda mac: False) -> list[Seen]:
        """Everything on it but this computer and the router. named(mac): whether its name is known well enough not to ask the router."""
        if net.prefix < LARGEST:
            return []
        heard: list = []
        ears = threading.Thread(target=self._listen, args=(net, heard), name="wifi names", daemon=True)
        ears.start()
        there = self._there(net)
        ears.join(LISTEN + 1)
        mine, found = self._mine() | {net.id}, {}
        for ip, mac in sorted(there.items(), key=lambda kv: ipaddress.ip_address(kv[0])):
            if mac and mac not in mine and ip not in (net.me, net.router):
                found.setdefault(mac, Seen(mac, ip, maker=maker(mac)[0]))  # an extender answers for all behind it, as one
        said = announced(list(heard), net.near)
        for d in found.values():
            d.name, d.kind = said.get(d.ip, Said()).best()
            d.sure, d.kind = bool(d.name), d.kind or maker(d.mac)[1]
        if nameless := [d for d in found.values() if not d.name and not named(d.mac)]:
            for ip, name in self._router_calls(net, [d.ip for d in nameless]).items():
                next(d for d in nameless if d.ip == ip).name = name
        return list(found.values())

    @staticmethod
    def _mine() -> set[str]:
        import psutil

        return {m for all in psutil.net_if_addrs().values() for a in all if (m := _mac(a.address))}

    @staticmethod
    def _listen(net: Net, heard: list):
        """Asks once, of everything near, who offers any of the services, and keeps what comes back in the next seconds."""
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.bind((net.me, 0))
                s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(net.me))
                s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)  # it stays on this network
                ask, stop = question(f"{x}.local" for x in SERVICES), time.monotonic() + LISTEN
                s.sendto(ask, _MULTICAST)
                again = time.monotonic() + 0.8  # one may get lost
                while (left := stop - time.monotonic()) > 0 and len(heard) < 1000:
                    if again and time.monotonic() > again:
                        s.sendto(ask, _MULTICAST)
                        again = 0
                    s.settimeout(min(left, 0.4))
                    try:
                        data, (ip, _) = s.recvfrom(9000)
                    except TimeoutError:
                        continue
                    if net.near(ip):
                        heard.append((ip, data))
        except OSError:
            pass  # names are nice to have

    @staticmethod
    def _router_calls(net: Net, ips: list[str], seconds: float = 1.5) -> dict[str, str]:
        """What the router has them down as."""
        out, asked = {}, dict(zip(random.sample(range(1, 65535), min(len(ips), 1024)), ips))
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.bind((net.me, 0))
                for id, ip in asked.items():
                    s.sendto(question([ipaddress.ip_address(ip).reverse_pointer], id), (net.router, 53))
                stop, waiting = time.monotonic() + seconds, len(asked)
                while waiting and (left := stop - time.monotonic()) > 0:
                    s.settimeout(left)
                    data, who = s.recvfrom(2000)
                    id = int.from_bytes(data[:2], "big")
                    if who[0] == net.router and id in asked:
                        waiting -= 1
                        if name := called_by(data, id):
                            out[asked[id]] = name
        except OSError:
            pass
        return out


# ---------- Windows ----------
class WindowsLook(Look):
    def __init__(self, pc):
        self.pc = pc

    @staticmethod
    def _adapters() -> list[dict]:
        """The ways into a network that are up and have a router, the one Windows likes best first."""
        import ctypes
        from ctypes import wintypes

        class Address(ctypes.Structure):
            _fields_ = [("at", ctypes.c_void_p), ("size", ctypes.c_int)]

        class One(ctypes.Structure):
            """An address of its own, or of its router: they begin alike."""
        One._fields_ = [("length", wintypes.ULONG), ("flags", wintypes.DWORD), ("next", ctypes.POINTER(One)), ("address", Address), ("prefix_from", ctypes.c_int), ("suffix_from", ctypes.c_int),
                        ("state", ctypes.c_int), ("valid", wintypes.ULONG), ("preferred", wintypes.ULONG), ("lease", wintypes.ULONG), ("prefix", ctypes.c_ubyte)]

        class Adapter(ctypes.Structure):
            pass
        Adapter._fields_ = [("length", wintypes.ULONG), ("index", wintypes.DWORD), ("next", ctypes.POINTER(Adapter)), ("name", ctypes.c_char_p), ("unicast", ctypes.POINTER(One)), ("anycast", ctypes.c_void_p),
                            ("multicast", ctypes.c_void_p), ("dns", ctypes.c_void_p), ("suffix", ctypes.c_wchar_p), ("description", ctypes.c_wchar_p), ("friendly", ctypes.c_wchar_p), ("mac", ctypes.c_ubyte * 8),
                            ("mac_size", wintypes.ULONG), ("flags", wintypes.ULONG), ("mtu", wintypes.ULONG), ("type", wintypes.ULONG), ("state", ctypes.c_int), ("index6", wintypes.ULONG), ("zones", wintypes.ULONG * 16),
                            ("prefixes", ctypes.c_void_p), ("sending", ctypes.c_uint64), ("receiving", ctypes.c_uint64), ("wins", ctypes.c_void_p), ("gateway", ctypes.POINTER(One)), ("metric", wintypes.ULONG)]

        def ip(one) -> str:
            raw = ctypes.string_at(one.address.at, one.address.size) if one.address.at else b""
            return socket.inet_ntoa(raw[4:8]) if raw[:2] == b"\x02\0" and len(raw) >= 8 else ""

        def each(first):
            while first:
                yield first.contents
                first = first.contents.next
        ask, size = ctypes.windll.iphlpapi.GetAdaptersAddresses, wintypes.ULONG(16_384)
        ask.argtypes, ask.restype = [wintypes.ULONG, wintypes.ULONG, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(wintypes.ULONG)], wintypes.ULONG
        for _ in range(4):
            room = ctypes.create_string_buffer(size.value)
            failed = ask(socket.AF_INET, 0x80 | 0x02 | 0x04 | 0x08, None, room, ctypes.byref(size))  # with routers, without what isn't needed
            if failed != 111:  # it needs more room than that
                break
        if failed:
            return []
        out = []
        for a in each(ctypes.cast(room, ctypes.POINTER(Adapter))):
            router = next((x for g in each(a.gateway) if (x := ip(g)) and x != "0.0.0.0"), "")
            mine = next(((x, u.prefix) for u in each(a.unicast) if (x := ip(u))), None)
            if a.state == 1 and a.type in (6, 71) and router and mine and not re.search(r"\bTAP\b|TAP-|VPN|WireGuard|Tailscale|VMware|VirtualBox", a.description or "", re.I):  # a cable or Wi-Fi
                out.append({"index": a.index, "me": mine[0], "prefix": mine[1], "router": router, "wifi": a.type == 71, "metric": a.metric})
        return sorted(out, key=lambda a: a["metric"])

    @staticmethod
    def _who_has(ip: str, me: str) -> str:
        """The hardware address of whatever answers to this address on the network, or ""."""
        import ctypes

        number = lambda x: int.from_bytes(socket.inet_aton(x), "little")
        got, size = (ctypes.c_ubyte * 8)(), ctypes.c_ulong(6)
        ask = ctypes.windll.iphlpapi.SendARP
        ask.argtypes, ask.restype = [ctypes.c_ulong, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_void_p], ctypes.c_ulong
        return _mac(bytes(got[:6])) if ask(number(ip), number(me), got, ctypes.byref(size)) == 0 and size.value == 6 else ""

    def network(self) -> Net | None:
        for a in self._adapters():
            if _of_a_home(a["me"]) and (id := self._who_has(a["router"], a["me"])):
                return Net(id, a["router"], a["me"], a["prefix"], a["wifi"], str(a["index"]))
        return None

    def _there(self, net: Net) -> dict[str, str]:
        found = {}

        def ask(ip):
            if mac := self._who_has(ip, net.me):
                found[ip] = mac
        ips = [str(ip) for ip in net.all.hosts() if str(ip) != net.me]
        _each(ask, ips, len(ips) // 2 + 1, ASK_SECONDS)
        return dict(found)

    def about(self, net: Net) -> tuple[str, str]:
        name, kind = "", None
        try:
            out = self.pc._powershell(f"$ErrorActionPreference='SilentlyContinue'; ConvertTo-Json -Compress @(Get-NetConnectionProfile -InterfaceIndex {int(net.index)} | ForEach-Object {{ @{{n=[string]$_.Name; c=[int]$_.NetworkCategory}} }})", 20)
            got = json.loads(out.strip() or "[]")
            name, kind = (got[0]["n"], got[0]["c"]) if got else ("", None)
        except Exception as e:  # it is then only asked without the name
            print(f"[wifi] {e.__class__.__name__}")
        if net.prefix < LARGEST:
            return name, BIG
        if kind == 2:
            return name, WORK
        return name, "" if not net.wifi else self._way_in(name) if name else UNSURE

    def _way_in(self, name: str) -> str:
        """Why it can't be a home by how one gets into it, from what Windows kept of that network. Windows calls the second of a name "Home 2"."""
        xml = self._profile(name) or self._profile(re.sub(r" \d+$", "", name))
        way = re.search(r"<authentication>(\w+)</authentication>", xml)
        if re.search(r"<useOneX>true</useOneX>", xml) or way and way[1] in ("WPA", "WPA2", "WPA3", "WPA3ENT", "WPA3ENT192"):
            return SIGN_IN
        return UNSURE if not way else OPEN if way[1] in ("open", "OWE") and "<encryption>WEP" not in xml else ""

    @staticmethod
    def _profile(name: str) -> str:
        """What Windows keeps of a Wi-Fi network, without its password (which it gives only when asked for)."""
        import ctypes
        from ctypes import wintypes

        class Head(ctypes.Structure):
            _fields_ = [("count", wintypes.DWORD), ("index", wintypes.DWORD)]
        try:
            api = ctypes.windll.wlanapi
        except OSError:  # a computer with no Wi-Fi at all
            return ""
        handle, version, list_, xml = wintypes.HANDLE(), wintypes.DWORD(), ctypes.c_void_p(), ctypes.c_void_p()
        api.WlanFreeMemory.argtypes, api.WlanFreeMemory.restype = [ctypes.c_void_p], None
        api.WlanCloseHandle.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
        api.WlanEnumInterfaces.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p]
        api.WlanGetProfile.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.LPCWSTR, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
        if api.WlanOpenHandle(2, None, ctypes.byref(version), ctypes.byref(handle)):
            return ""
        try:
            if api.WlanEnumInterfaces(handle, None, ctypes.byref(list_)):
                return ""
            try:
                for i in range(ctypes.cast(list_, ctypes.POINTER(Head)).contents.count):
                    one = list_.value + 8 + i * 532  # its number (16 bytes), its description (512) and its state (4)
                    if not api.WlanGetProfile(handle, one, name, None, ctypes.byref(xml), None, None):
                        try:
                            return ctypes.wstring_at(xml.value)
                        finally:
                            api.WlanFreeMemory(xml)
            finally:
                api.WlanFreeMemory(list_)
        finally:
            api.WlanCloseHandle(handle, None)
        return ""


# ---------- a Mac ----------
def _run(*args: str, timeout: float = 8) -> str:
    try:
        return subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=timeout, env={**os.environ, "LC_ALL": "C"}).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


class MacLook(Look):
    """macOS keeps an address for up to twenty minutes after a device has gone, so what left just now is still there."""

    def network(self) -> Net | None:
        for port, device in re.findall(r"Hardware Port: (.+)\nDevice: (en\d+)", _run("networksetup", "-listallhardwareports")):
            me = _run("ipconfig", "getifaddr", device).strip()
            if not me:
                continue
            router, mask = (_run("ipconfig", "getoption", device, what).strip() for what in ("router", "subnet_mask"))
            try:
                if not _of_a_home(me) or not router:
                    continue
                prefix = ipaddress.ip_network(f"0.0.0.0/{mask or '255.255.255.0'}").prefixlen
            except ValueError:
                continue
            id = self._table(_run("arp", "-n", router), device).get(router)
            if not id:  # the system hasn't spoken to it lately
                self._nudge(me, [router])
                time.sleep(0.2)
                id = self._table(_run("arp", "-n", router), device).get(router)
            if id:
                return Net(id, router, me, prefix, port in ("Wi-Fi", "AirPort"), device)
        return None

    @staticmethod
    def _nudge(me: str, ips):
        """An empty message to the port that is there to throw things away. To send it the system asks who has the address."""
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            try:
                s.bind((me, 0))
            except OSError:
                return
            for n, ip in enumerate(ips):
                try:
                    s.sendto(b"", (ip, 9))
                except OSError:
                    pass  # nobody there, it says of the one before
                if n % 32 == 31:
                    time.sleep(0.02)

    @staticmethod
    def _table(text: str, device: str) -> dict[str, str]:
        return {ip: m for ip, mac, on in re.findall(r"\((\d+(?:\.\d+){3})\) at ([0-9a-f:]+) on (\w+)", text) if on == device and (m := _mac(mac))}

    def _there(self, net: Net) -> dict[str, str]:
        ips = [str(ip) for ip in net.all.hosts() if str(ip) != net.me]
        self._nudge(net.me, ips)
        time.sleep(1.5)
        found = self._table(_run("arp", "-an"), net.index)
        self._nudge(net.me, [ip for ip in ips if ip not in found])  # a phone that was napping
        time.sleep(1.5)
        found |= self._table(_run("arp", "-an"), net.index)
        return {ip: mac for ip, mac in found.items() if net.near(ip)}

    def about(self, net: Net) -> tuple[str, str]:
        if net.prefix < LARGEST:
            return "", BIG
        if not net.wifi:
            return "", ""
        try:
            cards = json.loads(_run("system_profiler", "SPAirPortDataType", "-json", timeout=20))["SPAirPortDataType"][0]["spairport_airport_interfaces"]
            now = next(c["spairport_current_network_information"] for c in cards if c.get("_name") == net.index)
        except (ValueError, KeyError, IndexError, StopIteration, TypeError):
            return "", UNSURE
        name, way = str(now.get("_name") or ""), str(now.get("spairport_security_mode") or "").casefold()
        return "" if "redacted" in name else name, SIGN_IN if "enterprise" in way else OPEN if way.endswith(("_none", "_open", "_owe")) or way in ("none", "open") else "" if re.search("personal|wep|psk|sae", way) else UNSURE


def make_look(pc) -> Look | None:
    from .mac import IS_MAC

    return MacLook() if IS_MAC else WindowsLook(pc) if os.name == "nt" else None
