"""What a device on the user's network is called and what it is, for wifi_devices.py: from what it announces itself, from what the router
calls it, and from who made it (wifi_makers.txt, made by tools/wifi_makers.py). No address is ever looked up on the internet.

Whatever a device says of itself is a stranger's words. A name is only ever told or shown as a name: short, one line, letters and digits.
"""
from __future__ import annotations

import re
import struct
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

A, PTR, TXT, SRV = 1, 12, 16, 33
MOST_RECORDS = 200   # in one answer
LONGEST = 32         # of a name

# What devices announce to anyone near, so that a phone finds the printer and the TV, and what it says about them.
SERVICES = {"_companion-link._tcp": "", "_airplay._tcp": "", "_raop._tcp": "", "_device-info._tcp": "", "_googlecast._tcp": "", "_androidtvremote2._tcp": "TV", "_amzn-wplay._tcp": "TV player", "_sonos._tcp": "speaker",
            "_ipp._tcp": "printer", "_ipps._tcp": "printer", "_printer._tcp": "printer", "_pdl-datastream._tcp": "printer", "_scanner._tcp": "printer", "_hap._tcp": "smart home gadget", "_hue._tcp": "smart light",
            "_smb._tcp": "computer", "_workstation._tcp": "computer"}

# By the name it goes by, or the model it gives.
_KINDS = [(re.compile(p, re.I), kind) for p, kind in (
    (r"iphone", "iPhone"), (r"ipad", "iPad"), (r"apple ?tv", "Apple TV"), (r"home ?pod|audioaccessory", "HomePod"), (r"apple ?watch|\bwatch\d", "watch"), (r"mac ?book|imac|mac ?(?:mini|pro|studio)|^mac\d", "Mac"),
    (r"playstation|\bps ?[45]\b", "PlayStation"), (r"xbox", "Xbox"), (r"nintendo", "Nintendo console"), (r"steam ?deck", "games computer"),
    (r"\btab(?:let)?\b", "tablet"), (r"galaxy|pixel \d|\bredmi|\bphone\b|android", "phone"), (r"chromecast|fire ?tv|roku|shield", "TV player"), (r"\btv\b|bravia|web ?os|the frame", "TV"),
    (r"^desktop-|^laptop-|\bpc\b|laptop|windows", "computer"), (r"printer|laserjet|officejet|deskjet|envy|ecotank|pixma", "printer"), (r"\becho\b|alexa|google home|nest (?:mini|audio|hub)|sonos|speaker|soundbar", "speaker"),
    (r"\bcam(?:era)?\b|doorbell", "camera"), (r"vacuum|roomba|roborock", "robot vacuum"), (r"raspberry", "Raspberry Pi"), (r"\bnas\b|synology|diskstation", "storage box"), (r"extender|repeater|\bmesh\b|access ?point", "Wi-Fi box"))]
# Names that thousands of devices have: one of them says nothing about whose it is.
_ANYONES = re.compile(r"(?:my )?(?:apple |samsung |huawei |xiaomi )?(?:iphone|ipad|android|phone|tablet|mac|macbook(?: (?:air|pro))?|laptop|computer|pc|watch|tv|smart ?tv|apple ?watch|unknown|localhost|user|device|esp|espressif|linux|windows|chromecast|homepod|echo)(?: ?\(?\d{1,2}\)?)?|"
                      r"(?:galaxy|redmi|pixel|oppo|vivo|honor|huawei|samsung|xiaomi|sm|rmx|cph)\b.*|android[ -][0-9a-f]+", re.I)
_NO_NAME = re.compile(r"[0-9a-f]{8,}|(?:[0-9a-f]{2}[ :_-]?){6}|(?:[0-9a-f]+[ -]){3,}[0-9a-f]+|[\d ._-]*|(?:ip|host|dhcp|unknown|localhost)[\d ._-]*", re.I)


def clean(name: str) -> str:
    """A name as it may be told and shown, or "" if it is none."""
    name = re.sub(r"\\(\d{3})", " ", str(name)).replace("’", "'").replace("‘", "'")
    if " " not in name.strip():
        name = re.sub(r"[-_]+", "-" if re.match(r"(?:desktop|laptop)-", name, re.I) else " ", name)
    name = re.sub(r"[^\w '&+()-]|_", " ", name)
    name = " ".join(name.split()).strip(" -'")
    if len(name) > LONGEST:
        name = name[:LONGEST].rsplit(" ", 1)[0].strip(" -'(")
    return "" if len(name) < 2 or _NO_NAME.fullmatch(name) else name


def anyones(name: str) -> bool:
    return bool(_ANYONES.fullmatch(name.strip()))


def kind_of(*said: str) -> str:
    return next((kind for text in said if text for p, kind in _KINDS if p.search(text)), "")


# ---------- who made it ----------
@lru_cache(maxsize=1)
def _makers() -> dict[str, tuple[str, str]]:
    out = {}
    for line in (Path(__file__).parent / "wifi_makers.txt").read_text(encoding="utf-8").splitlines():
        name, kind, starts = line.split("|")
        out.update((starts[i:i + 6], (name, kind)) for i in range(0, len(starts), 6))
    return out


def private(mac: str) -> bool:
    """An address the device made up, as phones and laptops do so as not to be followed from place to place."""
    return bool(int(mac[:2], 16) & 2)


def maker(mac: str) -> tuple[str, str]:
    """(who made it, what it surely is), each "" when that can't be told."""
    return ("", "") if private(mac) else _makers().get(mac.replace(":", "")[:6], ("", ""))


# ---------- the questions and answers of DNS, as the router and the devices speak it ----------
def _wire(name: str) -> bytes:
    return b"".join(bytes([len(p)]) + p for p in (x.encode()[:63] for x in name.split(".") if x)) + b"\0"


def question(names, id: int = 0) -> bytes:
    """A question for the names' pointers. It asks for nobody else to be asked, so that the router answers from its own list."""
    names = list(names)
    return struct.pack("!6H", id, 0, len(names), 0, 0, 0) + b"".join(_wire(n) + struct.pack("!2H", PTR, 1) for n in names)


def _name(data: bytes, at: int) -> tuple[tuple[str, ...], int]:
    """The labels of a name and where it ends. A pointer may only point back, so that none goes round for ever."""
    labels, end, before, size = [], None, at, 0
    while True:
        n = data[at]
        if n == 0:
            return tuple(labels), at + 1 if end is None else end
        if n & 0xC0 == 0xC0:
            to = (n & 0x3F) << 8 | data[at + 1]
            end = at + 2 if end is None else end
            if to >= before:
                raise ValueError("a pointer that doesn't point back")
            at = before = to
            continue
        if n & 0xC0 or at + 1 + n > len(data):
            raise ValueError("no name")
        labels.append(data[at + 1:at + 1 + n].decode("utf-8", "replace"))
        size += n + 1
        if size > 255:
            raise ValueError("too long")
        at += 1 + n


def records(data: bytes) -> list[tuple[tuple[str, ...], int, object]]:
    """(name, type, what it says) of each record of an answer, as far as it makes sense."""
    out = []
    try:
        _, flags, asked, *counts = struct.unpack_from("!6H", data)
        if not flags & 0x8000:
            return []
        at = 12
        for _ in range(min(asked, MOST_RECORDS)):
            _, at = _name(data, at)
            at += 4
        for _ in range(min(sum(counts), MOST_RECORDS)):
            name, at = _name(data, at)
            kind, _, _, size = struct.unpack_from("!HHIH", data, at)
            at += 10
            raw = data[at:at + size]
            if len(raw) < size:
                break
            if kind == A and size == 4:
                out.append((name, A, ".".join(map(str, raw))))
            elif kind == PTR:
                out.append((name, PTR, _name(data, at)[0]))
            elif kind == SRV and size > 6:
                out.append((name, SRV, _name(data, at + 6)[0]))
            elif kind == TXT:
                texts, i = {}, 0
                while i < size:
                    key, eq, value = raw[i + 1:i + 1 + raw[i]].partition(b"=")
                    if eq:
                        texts.setdefault(key.decode("utf-8", "replace").lower(), value.decode("utf-8", "replace"))
                    i += 1 + raw[i]
                out.append((name, TXT, texts))
            at += size
    except (IndexError, struct.error, ValueError):
        pass  # what came before the broken part still stands
    return out


@dataclass
class Said:
    """What a device says of itself."""
    name: str = ""
    host: str = ""       # its name on the network, where it gives no better one
    kinds: list = field(default_factory=list)
    model: str = ""

    def best(self) -> tuple[str, str]:
        return self.name or self.host, kind_of(self.model) or next((k for k in self.kinds if k not in ("", "computer")), "") or kind_of(self.name, self.host) or next(iter(k for k in self.kinds if k), "")


def _service(labels: tuple[str, ...]) -> tuple[str, str]:
    """("Living Room TV", "_airplay._tcp") of "Living Room TV._airplay._tcp.local"."""
    for i in range(len(labels) - 2):
        if labels[i].startswith("_") and labels[i + 1].casefold() in ("_tcp", "_udp"):
            return ".".join(labels[:i]), f"{labels[i]}.{labels[i + 1]}".casefold()
    return "", ""


def announced(packets, near) -> dict[str, Said]:
    """By address, what the devices said. packets: (from which address, the answer). near(address): whether that is on this network."""
    out: dict[str, Said] = {}
    for source, data in packets:
        got = records(data)
        at = {tuple(x.casefold() for x in name): ip for name, kind, ip in got if kind == A and near(ip)}
        hosts = {name: to for name, kind, to in got if kind == SRV}
        for full, kind, it in got:
            name, service = _service(it if kind == PTR else full)
            if service not in SERVICES or kind == A:
                continue
            full = it if kind == PTR else full
            host = hosts.get(full, ())
            ip = at.get(tuple(x.casefold() for x in host), source)  # an Apple TV answers for a Mac that is asleep
            if not near(ip):
                continue
            said = out.setdefault(ip, Said())
            said.kinds.append(SERVICES[service])
            said.host = said.host or clean(host[0] if host else "")
            texts = it if kind == TXT else {}
            said.model = said.model or texts.get("model", "")[:60] or texts.get("am", "")[:60] or texts.get("md", "")[:60]
            called = texts.get("fn", "") if service == "_googlecast._tcp" else name.partition("@")[2] if service == "_raop._tcp" else re.sub(r" ?\[[0-9a-f:]+\]$", "", name, flags=re.I)
            said.name = said.name or clean(called)
    return out


def called_by(data: bytes, id: int) -> str:
    """The first part of the name in the router's answer to question `id`, or ""."""
    if len(data) < 2 or int.from_bytes(data[:2], "big") != id:
        return ""
    return next((clean(to[0]) for _, kind, to in records(data) if kind == PTR and to), "")
