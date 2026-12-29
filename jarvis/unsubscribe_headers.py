"""List evidence and exits from transport headers only. One-click requires the receiving server's verification, never a claim in the body."""
from __future__ import annotations

import http.client
import ipaddress
import re
import socket
import ssl
import threading
from dataclasses import dataclass
from email.parser import HeaderParser
from email.utils import getaddresses
from urllib.parse import urlsplit

from .scam_facts import of_address, passed, read_link, within

ONE_CLICK = "List-Unsubscribe=One-Click"
MANUAL = ("manual", "")
ADDRESS = re.compile(r"[a-z0-9][a-z0-9._+-]{0,127}@(?:[a-z0-9][a-z0-9-]*\.)+[a-z]{2,63}", re.I | re.ASCII)


def _verified(headers, raw, sender, *, one_click=True):
    """Use the receiver's result, as scam_facts.passed does. A bare DKIM-Signature proves nothing.
    Bind the pass to one signature. Ambiguous signatures, unsigned list fields and unknown receivers stay manual.
    """
    domain = sender.split("@")[-1].lower()
    if passed(raw) != ("pass", domain) or len(headers.get_all("Authentication-Results", [])) != 1:
        return False
    auth = headers["Authentication-Results"].strip()
    by = re.search(r"\bby\s+([\w.:-]+)", headers.get("Received", ""), re.I)
    host = by[1].lower().rstrip(".") if by else ""
    google = auth.lower().startswith("mx.google.com;") and (host == "mx.google.com" or host.startswith("2002:a05:"))
    exchange = within(host, ("outlook.com",)) and re.search(r"(?:^|;)\s*compauth=pass\b", auth, re.I)
    if not google and not exchange:
        return False
    results = [part.strip() for part in re.sub(r"\([^()]*\)", "", auth).split(";") if re.match(r"\s*dkim\s*=", part, re.I)]
    if len(results) != 1 or not re.match(r"dkim=pass(?:\s|$)", results[0], re.I):
        return False
    result = results[0]
    domains = re.findall(r"\bheader\.(?:d|i)=(?:[^@\s]*@)?([\w.-]+)(?=\s|$)", result, re.I)
    if not domains or any(d.lower() != domain for d in domains):
        return False
    signatures = headers.get_all("DKIM-Signature", [])
    if len(signatures) != 1:
        return False
    fields = {}
    for part in signatures[0].split(";"):
        if not part.strip():
            continue
        tag, eq, value = part.strip().partition("=")
        if not eq or tag in fields:
            return False
        fields[tag] = "".join(value.split())
    if fields.get("d", "").lower() != domain or not fields.get("s") or not fields.get("b") or not fields.get("bh"):
        return False
    if fields.get("a", "").lower() not in ("rsa-sha256", "ed25519-sha256"):
        return False
    for tag, value in re.findall(r"\bheader\.([sb])=([^\s]+)", result):
        if not (fields[tag] == value if tag == "s" else fields[tag].startswith(value)):
            return False
    signed = set(fields.get("h", "").lower().split(":"))
    return {"from", "list-unsubscribe"} <= signed and (not one_click or "list-unsubscribe-post" in signed)


def endpoint(url):
    if not url.isascii() or re.search(r"[\x00-\x20\x7f\\#]|%(?![0-9a-fA-F]{2})|%0[adAD]", url):
        raise ValueError
    u = urlsplit(url)
    host = u.hostname or ""
    if u.scheme != "https" or u.netloc.lower() not in (host, host + ":443") or u.port not in (443, None):
        raise ValueError
    link = read_link(url)
    if link.trouble or link.ascii != host or link.url != url or any(s.weight for s in of_address(link)):
        raise ValueError
    return host, (u.path or "/") + ("?" + u.query if u.query else "")


@dataclass(frozen=True)
class Evidence:
    list_id: str = ""
    listed: bool = False
    bulk: bool = False
    spam: bool = False
    broken: bool = False
    recipient: str = ""
    exit: tuple = MANUAL
    mismatch: bool = False


def _recipient(headers):
    """Never infer which alias got it from the account's default address. Reject conflicting delivery evidence."""
    found = set()
    for field in ("Delivered-To", "X-Original-To", "Envelope-To", "To"):
        values = headers.get_all(field, [])
        if values:
            addresses = getaddresses(values)
            if len(addresses) != 1 or not ADDRESS.fullmatch(addresses[0][1]):
                return ""
            found.add(addresses[0][1].lower())
    return found.pop() if len(found) == 1 else ""


def _method(headers, raw, sender):
    if len(headers.get_all("List-Unsubscribe", [])) != 1:
        return MANUAL
    if len(headers.get_all("From", [])) != 1 or [a.lower() for _, a in getaddresses([headers["From"]])] != [sender]:
        return MANUAL
    lists = headers["List-Unsubscribe"].strip()
    if not re.fullmatch(r"<[^<>\s]+>(?:\s*,\s*<[^<>\s]+>)*", lists):
        return MANUAL
    links = re.findall(r"<([^<>]+)>", lists)
    urls = [link for link in links if link.lower().startswith("https://")]
    emails = [link for link in links if link.lower().startswith("mailto:")]
    if len(urls) + len(emails) != len(links) or len(urls) > 1 or len(emails) > 1:
        return MANUAL
    domain = sender.split("@")[1]
    if urls and endpoint(urls[0])[0] != domain:
        return MANUAL
    if emails:
        # No URL decoding: a recipient, optionally the one literal subject. No other field, even encoded.
        m = re.fullmatch(r"mailto:([^?#]+)(?:\?subject=unsubscribe)?", emails[0], re.I | re.ASCII)
        if not m or not ADDRESS.fullmatch(m[1]) or ".." in m[1] or ".@" in m[1] or m[1].split("@")[1].lower() != domain:
            return MANUAL
        endpoint("https://" + domain)
        address = m[1]
    post = headers.get_all("List-Unsubscribe-Post", [])
    if post:
        if len(post) == 1 and post[0].strip() == ONE_CLICK and urls and _verified(headers, raw, sender):
            return "post", urls[0]
        return MANUAL  # never fall back from an invalid one-click claim
    if emails and re.match(r"(?:unsub|remove|leave|opt[-_]?out|bounce)", address, re.I) and _verified(headers, raw, sender, one_click=False):
        return "email", address
    return MANUAL


def evidence(mail):
    raw = mail.get("headers") or ""
    if not raw:
        return Evidence()
    if not isinstance(raw, str) or len(raw) > 256_000 or re.search(r"\r(?!\n)|[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", raw):
        return Evidence(broken=True)
    try:
        raw = re.sub(r"\n[ \t]+", " ", raw.replace("\r\n", "\n"))
        h = HeaderParser().parsestr(raw)
        if h.defects or h.get_payload().strip():
            return Evidence(broken=True)
        ids = h.get_all("List-Id", [])
        match = re.fullmatch(r"[^<>]*<([a-z0-9_-]+(?:\.[a-z0-9_-]+)+)>\s*", ids[0], re.I | re.ASCII) if len(ids) == 1 else None
        listed = any(field in h for field in ("List-Id", "List-Unsubscribe", "List-Unsubscribe-Post"))
        bulk = h.get("Precedence", "").strip().lower() in ("bulk", "list", "junk") or "X-Campaign-Id" in h
        failed = any(re.search(r"\b(?:dkim|dmarc|spf|compauth)\s*=\s*(?:fail|softfail|policy|permerror)\b", v, re.I)
                     for v in h.get_all("Authentication-Results", []))
        spam = failed or any(re.match(r"(?:yes|true|1)\b", v.strip(), re.I) for k in ("X-Spam-Flag", "X-Spam-Status", "X-Spam") for v in h.get_all(k, []))
        spam |= any(re.fullmatch(r"(?:[5-9]|[1-9]\d+)", v.strip()) is not None for v in h.get_all("X-MS-Exchange-Organization-SCL", []))
        spam |= any(re.search(r"\b(?:SCL:[5-9]|SFV:SPM|CAT:(?:PHSH|SPM|HSPM))\b", v, re.I) for v in h.get_all("X-Forefront-Antispam-Report", []))
        broken = bool(ids and not match)
        way = MANUAL
        if not spam and not broken and ADDRESS.fullmatch(mail.get("address") or ""):
            try:
                way = _method(h, raw, mail["address"].lower())
            except (ValueError, IndexError, UnicodeError):
                broken = True
        mismatch = "From" in h and [a.lower() for _, a in getaddresses(h.get_all("From"))] != [mail.get("address", "").lower()]
        return Evidence(match[1].lower() if match else "", listed, bulk, spam, broken, _recipient(h), way, mismatch)
    except (ValueError, IndexError, TypeError, KeyError, UnicodeError):
        return Evidence(broken=True)


def method(mail):
    return evidence(mail).exit


def public_address(host):
    addresses = []

    def resolve():
        try:
            addresses.extend(socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM))
        except OSError:
            pass

    worker = threading.Thread(target=resolve, daemon=True)
    worker.start()
    worker.join(10)
    if worker.is_alive():
        raise TimeoutError("Unsubscribe address lookup timed out")
    if not addresses:
        raise ValueError
    for family, _, _, _, addr in addresses:
        ip = ipaddress.ip_address(addr[0])
        if family not in (socket.AF_INET, socket.AF_INET6) or not ip.is_global or ip.is_multicast or ip.is_reserved:
            raise ValueError
        if ip.version == 6 and (ip.ipv4_mapped or ip.sixtofour or ip.teredo or ip in ipaddress.ip_network("64:ff9b::/96")):
            raise ValueError
    return addresses[0][0], addresses[0][4]


def post(url):
    """One POST to the exact address we checked. Keep the hostname for TLS and Host, with no second DNS lookup."""
    host, path = endpoint(url)
    family, address = public_address(host)
    context = ssl.create_default_context()
    connection = http.client.HTTPSConnection(host, timeout=12, context=context)
    connection.auto_open = False
    with socket.socket(family, socket.SOCK_STREAM) as sock:
        sock.settimeout(12)
        sock.connect(address)
        connection.sock = context.wrap_socket(sock, server_hostname=host)
        def expire():
            try:
                connection.sock.shutdown(socket.SHUT_RDWR)
            except (OSError, AttributeError):
                pass

        timer = threading.Timer(20, expire)
        timer.daemon = True
        timer.start()
        try:
            connection.request("POST", path, ONE_CLICK.encode("ascii"), {"Content-Type": "application/x-www-form-urlencoded"})
            with connection.getresponse() as response:
                return 200 <= response.status < 300
        finally:
            timer.cancel()
            connection.close()
