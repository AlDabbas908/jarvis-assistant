"""What can be known for certain about a link, an email or a message, for scam_check.py: whose address it really is, how new it is, whether it is on a
list of dangerous sites, and what an email's own label says of where it came from.

These are rules and look-ups, not a model, so nothing a scammer writes can talk them round. A link is never opened: only the name of its site is looked
up (never the rest, which can tell the sender that somebody read it), in the public register of names and in Cloudflare's list. The one exception is a
short link: the shortening service, and nobody else, is asked where it leads.

Each thing found is a Sign. weight 3 is enough by itself, 2 is a warning, 1 a small thing, 0 only worth knowing, and `good` speaks for it.
"""
from __future__ import annotations

import base64
import http.client
import ipaddress
import json
import re
import socket
import ssl
import unicodedata
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from urllib.parse import parse_qs, parse_qsl, unquote, urlsplit

from .orders import KNOWN, SENDS_FOR_SHOPS, _FREE

PATIENCE = 6                 # seconds for each register
NEW, YOUNG, OLD, SETTLED = 45, 180, 730, 3650   # days
MOST_LINKS = 6               # different sites of an email that are looked up in the registers. The addresses of all are judged


@dataclass
class Sign:
    weight: int
    said: str                # a whole sentence, fit to be said. Never a stranger's own words, only names and addresses made plain
    good: bool = False


# ---------- whose address it is ----------
# Where each is really found, beyond where it writes from.
_MORE = {
    "amazon": ("amazon.com.au", "amazon.co.jp", "amazon.in", "amazon.nl", "amazon.pl", "amazon.se", "amazon.com.tr", "amazon.com.mx", "amazon.com.br", "amazon.sg", "amazon.com.be", "amazon.jobs"),
    "apple": ("icloud.com", "me.com"), "paypal": ("paypalobjects.com", "paypal-community.com", "paypal.co.uk"), "disney": ("shopdisney.com", "disneystore.com"), "steam": ("steamcommunity.com",), "microsoft": ("live.com", "office.com", "microsoftonline.com", "outlook.com", "bing.com", "windows.com", "skype.com", "microsoft365.com", "office365.com", "microsoftstore.com", "cloud.microsoft", "microsoft"), "google": ("gmail.com", "youtube.com", "android.com", "google.jo", "googleapis.com", "gstatic.com", "chrome.com", "google.co.uk", "google.org", "google"),
    "chatgpt": ("chatgpt.com",), "openai": ("chatgpt.com",), "claude": ("claude.ai",), "anthropic": ("claude.ai",), "ebay": ("ebay.de", "ebay.fr", "ebay.com.au"), "aliexpress": ("aliexpress.us",),
    "ikea": ("ikea.jo",), "dhl": ("dhl.express",), "discord": ("discord.gg",),
    "facebook": ("facebook.com", "facebookmail.com", "fb.com", "meta.com"), "instagram": ("instagram.com",), "whatsapp": ("whatsapp.com", "wa.me"), "tiktok": ("tiktok.com",), "snapchat": ("snapchat.com",),
    "telegram": ("telegram.org", "t.me"), "twitter": ("twitter.com", "x.com"), "linkedin": ("linkedin.com",), "reddit": ("reddit.com",), "roblox": ("roblox.com",), "epic games": ("epicgames.com",),
    "rockstar": ("rockstargames.com",), "nintendo": ("nintendo.com",), "samsung": ("samsung.com",), "hsbc": ("hsbc.com", "hsbc.co.uk"), "revolut": ("revolut.com",), "wise": ("wise.com",), "visa": ("visa.com",),
    "mastercard": ("mastercard.com",), "western union": ("westernunion.com",), "moneygram": ("moneygram.com",), "binance": ("binance.com",), "coinbase": ("coinbase.com",), "dropbox": ("dropbox.com",), "github": ("github.com",),
    "booking.com": ("booking.com",), "airbnb": ("airbnb.com",), "etsy": ("etsy.com",), "walmart": ("walmart.com",), "arab bank": ("arabbank.com", "arabbank.jo"), "zain": ("zain.com",), "orange": ("orange.com", "orange.jo"),
    "umniah": ("umniah.com",), "careem": ("careem.com",), "talabat": ("talabat.com",), "wikipedia": ("wikipedia.org", "wikimedia.org"), "bbc": ("bbc.com", "bbc.co.uk"), "toddle": ("toddleapp.com",), "zoom": ("zoom.us", "zoom.com"),
}
HOMES = {name: tuple(dict.fromkeys((*KNOWN.get(name, ()), *_MORE.get(name, ())))) for name in dict.fromkeys((*KNOWN, *_MORE))}
# Also plain words, so the name alone in an address or a sender says little.
_WORDS = {"apple", "noon", "steam", "orange", "visa", "wise", "claude", "canva", "stripe", "ups", "discord", "zoom", "toddle", "rockstar", "booking.com", "evri", "zain"}
NAMED = {"epic games": "Epic Games", "whatsapp": "WhatsApp", "paypal": "PayPal", "youtube": "YouTube", "ebay": "eBay", "dhl": "DHL", "ups": "UPS", "usps": "USPS", "dpd": "DPD", "smsa": "SMSA", "ikea": "IKEA", "icloud": "iCloud", "linkedin": "LinkedIn",
         "tiktok": "TikTok", "hsbc": "HSBC", "openai": "OpenAI", "chatgpt": "ChatGPT", "github": "GitHub", "aliexpress": "AliExpress", "fedex": "FedEx", "playstation": "PlayStation", "bbc": "BBC", "booking.com": "Booking.com", "moneygram": "MoneyGram", "airbnb": "Airbnb"}
# The site is real, and what stands there is put up by anybody.
ANYONES = ("sites.google.com", "docs.google.com", "forms.gle", "drive.google.com", "script.google.com", "storage.googleapis.com", "firebaseapp.com", "web.app", "blogspot.com", "github.io", "githubusercontent.com", "gitlab.io", "pages.dev", "workers.dev", "r2.dev", "netlify.app",
           "vercel.app", "herokuapp.com", "onrender.com", "wixsite.com", "wixstudio.com", "weebly.com", "webflow.io", "wordpress.com", "myshopify.com", "square.site", "godaddysites.com", "notion.site", "carrd.co", "glitch.me", "replit.app", "framer.app", "azurewebsites.net",
           "blob.core.windows.net", "amazonaws.com", "cloudfront.net", "forms.office.com", "sharepoint.com", "1drv.ms", "dropbox.com", "dropboxusercontent.com", "mediafire.com", "mega.nz", "wetransfer.com", "typeform.com", "jotform.com", "linktr.ee", "telegra.ph", "canva.site", "github.com",
           "discordapp.com/attachments", "cdn.discordapp.com", "paypal.me", "ngrok.io", "ngrok-free.app", "trycloudflare.com", "duckdns.org", "sway.office.com", "sway.cloud.microsoft", "forms.microsoft.com", "forms.cloud.microsoft", "onedrive.live.com", "canva.com/design", "express.adobe.com", "googleusercontent.com",
           "mystrikingly.com", "web.core.windows.net", "azureedge.net", "azurefd.net", "sites.google", "appspot.com", "surge.sh", "tumblr.com", "jimdosite.com", "webador.com", "byethost.com", "000webhostapp.com")
# Names that are sold one level down, as if they were a country's: anybody can have paypal.sa.com.
SOLD = ("sa.com", "uk.com", "us.com", "eu.com", "de.com", "gb.com", "gb.net", "uk.net", "co.com", "jpn.com", "za.com", "ru.com", "cn.com", "br.com", "in.net", "se.net", "se.com", "hu.net", "jp.net", "gr.com", "it.com", "mex.com", "africa.com", "us.org", "ae.org", "co.nl", "co.no", "com.de", "com.se", "za.bz")
# Countries whose endings are sold to anybody in the world, so a company's name before one says nothing.
_OPEN = ("co", "me", "io", "ai", "cc", "tv", "ly", "gg", "to", "tk", "ml", "ga", "cf", "gq", "ws", "pw", "su", "la", "vc", "ru", "cn", "st", "sh", "ac", "in", "us", "eu", "fm", "im", "gl", "am", "nu", "bz", "ms", "mn", "sc", "cx", "gd", "is")
# Real senders through which anybody can have something written: an invoice, a share, a listing, an invitation.
RELAYS = ("paypal", "stripe", "google", "youtube", "microsoft", "dropbox", "canva", "github", "booking.com", "facebook", "instagram", "linkedin", "discord", "ebay", "airbnb", "zoom", "apple", "icloud", "etsy", "adobe", "telegram")
_SENDS_ON = re.compile(r"^/(?:url|redirect\w*|linkfilter|redir|l\.php|ck/a|away(?:\.php)?|leaving|out|exit)/?$", re.I)
MARKETS = ("amazon", "ebay", "aliexpress", "temu", "etsy", "facebook", "instagram", "walmart", "noon")   # the site is real, and the seller can be anybody
TALK = ("t.me", "wa.me", "discord.gg", "telegram.org", "discord.com", "instagram.com", "facebook.com", "tiktok.com", "x.com", "twitter.com", "youtube.com", "reddit.com", "linkedin.com", "snapchat.com")
SHORTENERS = ("bit.ly", "tinyurl.com", "t.co", "goo.gl", "ow.ly", "is.gd", "v.gd", "buff.ly", "cutt.ly", "rebrand.ly", "shorturl.at", "tiny.cc", "rb.gy", "t.ly", "s.id", "lnkd.in", "bl.ink", "amzn.to", "a.co", "youtu.be", "qr.co", "short.gy", "dub.sh", "u.to", "clck.ru")
_BAIT = re.compile(r"secur\w*|log-?in|sign-?in|verif\w*|support|help|service\w*|account\w*|pay\w*|bill\w*|invoice|refund\w*|update\w*|confirm\w*|unlock|recover\w*|wallet|bank\w*|alert\w*|customer\w*|deliver\w*|track\w*|parcel\w*|package\w*|post\w*|customs|gift\w*|prize|reward\w*|bonus|promo\w*|sale\w*|outlet|discount\w*|"
                   r"official|shop|store|online|free|win\w*|claim\w*|id|auth\w*|web|my|app|team|center|centre|renew\w*|subscri\w*|giveaway|nitro|robux|airdrop|jo|uae|ksa")
_SECOND = ("co", "com", "net", "org", "gov", "edu", "ac", "sch", "mil", "or", "ne", "gob", "gouv", "ltd", "plc", "me", "nom", "info", "biz")
_RUNS = re.compile(r"\.(?:exe|msi|scr|bat|cmd|ps1|vbs|js|jse|wsf|hta|jar|apk|dmg|pkg|iso|img|lnk|reg|appx|msix)$", re.I)


def owned(host: str) -> str:
    """The part of a name that somebody had to register: shop.co.uk for www.shop.co.uk."""
    parts = host.strip(".").split(".")
    three = len(parts) > 2 and (len(parts[-1]) == 2 and parts[-2] in _SECOND or ".".join(parts[-2:]) in SOLD)
    return ".".join(parts[-3:] if three else parts[-2:])


def within(host: str, homes) -> bool:
    return any(host == h or host.endswith(f".{h}") for h in homes)


def by_anyone(host: str, path: str = "") -> str:
    """The well known place that a page is on, if anybody can put one up there, or ""."""
    if m := re.search(r"(?:^|\.)(blogspot\.[a-z]{2,3}(?:\.[a-z]{2})?)$", host):
        return m[1]
    return next((a for a in ANYONES if (f"{host}{path}/".startswith((f"{a}/", f"www.{a}/")) if "/" in a else within(host, (a,)))), "")


def whose(host: str) -> str:
    """The company a name really belongs to, of those known here, or ""."""
    return next((name for name, homes in HOMES.items() if within(host, homes)), "")


def title(name: str) -> str:
    return NAMED.get(name) or name.title()


def plain_name(host: str) -> str:
    """A site's name, fit to be said and shown."""
    return re.sub(r"[^\w.-]", "", host)[:80]


_ALIKE = str.maketrans({"0": "o", "1": "l", "3": "e", "5": "s", "а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "у": "y", "х": "x", "і": "i", "ѕ": "s", "ј": "j", "ԁ": "d", "ո": "n", "ν": "v", "ο": "o", "α": "a", "ρ": "p", "τ": "t", "ı": "i", "ɑ": "a", "ɡ": "g", "ӏ": "l", "к": "k", "м": "m", "т": "t", "в": "b", "н": "h"})


def _looks(label: str) -> str:
    """How a name looks at a glance, with letters made to look like others taken for those."""
    t = "".join(c for c in unicodedata.normalize("NFKD", label.lower()) if not unicodedata.combining(c)).translate(_ALIKE)
    return t.replace("rn", "m").replace("vv", "w")


def _one_off(a: str, b: str) -> bool:
    """Whether one letter more, less, changed or swapped makes one word the other."""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        d = [i for i in range(len(a)) if a[i] != b[i]]
        return len(d) == 1 or len(d) == 2 and d[1] == d[0] + 1 and a[d[0]] == b[d[1]] and a[d[1]] == b[d[0]]
    a, b = sorted((a, b), key=len)
    return any(b[:i] + b[i + 1:] == a for i in range(len(b)))


@dataclass
class Link:
    url: str
    host: str = ""           # with its foreign letters shown
    ascii: str = ""          # as computers write it, which is what is looked up
    trouble: str = ""        # why it can't be judged: broken, private or not_web
    bare: bool = False       # it was written without http or https


def _onward(host: str, path: str, query: str) -> str:
    """Where a well known site's own way of sending people on would send them, or ""."""
    if not whose(host):
        return ""
    if m := re.match(r"/amp/s/([^/?#]+\.[^?#]+)", path):
        return f"https://{m[1]}"
    if _SENDS_ON.match(path):
        for _, v in parse_qsl(query):
            if v.startswith("a1"):  # how Bing writes it
                try:
                    v = base64.urlsafe_b64decode(v[2:] + "=" * (-len(v[2:]) % 4)).decode()
                except ValueError:
                    continue
            if re.match(r"(?:https?:)?//[^/]", v, re.I):
                return v if v[0] != "/" else f"https:{v}"
    return ""


def _number(host: str):
    """The address a bare number stands for, also written as browsers take it: 2130706433 or 0x7f.1."""
    try:
        return ipaddress.ip_address(host)
    except ValueError:
        pass
    try:
        return ipaddress.ip_address(socket.inet_aton(host)) if re.fullmatch(r"(?:0x[0-9a-f]*|\d+)(?:\.(?:0x[0-9a-f]*|\d+)){0,3}", host) else None
    except (OSError, ValueError):
        return None


def read_link(url: str) -> Link:
    """An address taken apart. Those wrapped by Outlook, or sent on by Google, Facebook and the like, are taken out of their wrapping."""
    url = url.strip().strip("<>\"'").rstrip(").,;!")
    for _ in range(4):
        if not re.match(r"[a-z][a-z0-9+.-]*:", url, re.I) or re.match(r"[\w.-]+\.[a-z]{2,}:\d", url, re.I):
            url, bare = f"http://{url}", True  # nobody said which, so nothing is made of it being http
        else:
            bare = False
        try:
            u = urlsplit(url)
            host = (u.hostname or "").rstrip(".").lower()
        except ValueError:
            return Link(url, trouble="broken")
        q = parse_qs(u.query)
        inner = None
        if host.endswith("safelinks.protection.outlook.com"):
            inner = q.get("url")
        elif re.fullmatch(r"(?:www\.)?google\.[a-z.]{2,6}", host) and u.path == "/url":
            inner = q.get("q") or q.get("url")
        elif host in ("l.facebook.com", "lm.facebook.com", "l.instagram.com", "l.messenger.com"):
            inner = q.get("u")
        elif on := _onward(host, u.path, u.query):
            inner = [on]
        if not inner or not re.match(r"https?://", inner[0], re.I):
            break
        url = inner[0]
    if u.scheme.lower() not in ("http", "https"):
        return Link(url, trouble="not_web")
    if not host:
        return Link(url, trouble="broken")
    if ip := _number(host):
        return Link(url, str(ip), str(ip), "" if ip.is_global else "private")
    try:
        name = host.encode("ascii").decode() if host.isascii() else host.encode("idna").decode()
        shown = name.encode().decode("idna") if "xn--" in name else name
    except (UnicodeError, ValueError):
        return Link(url, trouble="broken")
    if not re.fullmatch(r"[a-z0-9_-]+(?:\.[a-z0-9_-]+)*", name) or len(name) > 253:
        return Link(url, trouble="broken")
    if "." not in name or name.endswith((".local", ".localhost", ".internal", ".lan", ".home", ".arpa")):
        return Link(url, shown, name, "private")
    return Link(url, shown, name, bare=bare)


def of_address(link: Link) -> list[Sign]:
    """What a link's address alone gives away."""
    out: list[Sign] = []
    host, site = link.ascii, owned(link.ascii)
    u = urlsplit(link.url)
    if "@" in u.netloc:
        out.append(Sign(3, f"The address is made to look like another one: what counts is after the at sign, and that's {plain_name(link.host)}."))
    if _number(host):
        return [*out, Sign(2, "Its address is a bare number, where a real company has a name.")]
    if on := by_anyone(host, u.path):
        out.append(Sign(1, f"It's on {on.split('/')[0]}, where anybody can put up a page, so the name in the address proves nothing."))
        labels = host[:-len(on)].strip(".") if "/" not in on else ""
        said = _claims(re.split(r"[.-]", _looks(labels))) if labels else ""
        if said:
            out.append(Sign(2, f"It has {title(said)}'s name in it, which isn't where {title(said)} keeps its site."))
        return out + _of_path(u)
    real = whose(host)
    if real:
        out.append(Sign(0, f"The address really is {title(real)}'s, {plain_name(owned(host))}.", good=True))
        if real in MARKETS:
            out.append(Sign(0, "The seller there can still be anybody, so pay only through the site itself."))
        elif within(host, TALK):
            out.append(Sign(0, "What people write or offer there can still be a scam."))
        for _, v in parse_qsl(u.query):
            to = read_link(v) if re.match(r"(?:https?:)?//[^/]", v, re.I) else None
            if to and not to.trouble and (by_anyone(to.ascii) or not whose(to.ascii)):
                out.append(Sign(1, f"It can send you on to {plain_name(owned(to.host))}."))
                break
        return out + _of_path(u)
    label = site.split(".")[0]
    shown = owned(link.host).split(".")[0]
    foreign = not shown.isascii()
    exact = next((n for n in HOMES if label == n.replace(" ", "")), "")
    alike = next((n for n in HOMES if n.replace(" ", "") in (_looks(shown), _looks(shown).replace("-", "")) and _looks(shown) != label), "") if len(shown) > 2 else ""
    if alike:
        out.append(Sign(3, f"The address is written to look like {title(alike)}'s, with other letters in it. It isn't theirs."))
    elif foreign and any(c.isascii() and c.isalpha() for c in shown):
        out.append(Sign(2, "The address mixes our letters with foreign ones, which is how addresses are faked."))
    elif any("." in h and f".{h}." in f".{host[:-len(site)]}" for homes in HOMES.values() for h in homes) or not exact and any("." in h and f".{h}." in f".{host}" for homes in HOMES.values() for h in homes):
        out.append(Sign(3, f"The address starts like a well known one, but the site is really {plain_name(site)}."))
    else:
        parts = [p for p in re.split(r"[.-]", host[:-len(site)] + label) if p]
        bait = sum(bool(_BAIT.fullmatch(p)) for p in parts)
        joined = _run_together(label.replace("-", ""))  # "paypalsecure"
        said = _claims(parts) or joined
        near = next((n for n in HOMES if len(n) > 5 and n not in _WORDS and _one_off(label, n)), "") if label not in _REAL_WORDS else ""
        ending = site[len(label) + 1:]
        if exact and len(ending.split(".")[-1]) == 2 and ending.split(".")[-1] not in _OPEN and ending not in SOLD:
            out.append(Sign(0, f"It may well be {title(exact)}'s for that country, but I don't know {plain_name(site)}, so I can't confirm it."))
        elif exact:
            out.append(Sign(1 if exact in _WORDS else 2, f"It's called {title(exact)}, but {plain_name(site)} isn't an address of theirs that I know."))
        elif said and (bait or joined or said not in _WORDS):
            sure = bool(bait or joined) if said not in _WORDS else bait > 1
            out.append(Sign(3 if sure else 2, f"It uses {title(said)}'s name, but {plain_name(site)} isn't {title(said)}'s."))
        elif near:
            out.append(Sign(2, f"The address is one letter away from {title(near)}'s."))
    if u.scheme.lower() == "http" and not link.bare:
        out.append(Sign(1, "It isn't encrypted, so anything typed there can be read on the way."))
    return out + _of_path(u)


_REAL_WORDS = {"cloud", "finance", "career", "careers", "discords", "samsun"}  # one letter from a company's name, and words of their own


def _claims(parts: list[str]) -> str:
    """The company one of these words names."""
    parts = [_looks(p) for p in parts]
    return next((n for n in HOMES if (" " in n and n.replace(" ", "") in parts) or n in parts), "")


def _run_together(label: str) -> str:
    """The company in a name like "paypalsecure", where the rest is what such sites are called."""
    for n in HOMES:
        at = label.find(n) if len(n) > 3 else -1
        if at >= 0 and label != n and all(not x or _BAIT.fullmatch(x) for x in (label[:at], label[at + len(n):])):
            return n
    return ""


def _of_path(u) -> list[Sign]:
    return [Sign(1, "The link doesn't show a page. It fetches a program.")] if _RUNS.search(unquote(u.path)) and "." in u.path else []


# ---------- what the registers say ----------
class _NoFollowing(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def _get(url: str, accept: str) -> dict | None:
    """JSON from one of the registers. None: there is no such name. OSError or ValueError: it couldn't be asked."""
    req = urllib.request.Request(url, headers={"Accept": accept, "User-Agent": "Mozilla/5.0 (compatible; a personal assistant)"})
    try:
        with urllib.request.urlopen(req, timeout=PATIENCE) as r:
            return json.loads(r.read(400_000))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


@dataclass
class Record:
    """What is known of a site's name. None: couldn't be found out."""
    exists: bool | None = None
    listed: bool | None = None      # on the list of dangerous sites
    since: datetime | None = None


def askable(host: str) -> str:
    """As much of a name as may be asked about: "u48213.mail.example.com" could tell its sender who is asking, "mail.example.com" can't."""
    site = by_anyone(host) or owned(host)
    kept: list[str] = []
    if by_anyone(host) and host != site:
        return host  # the first part is the page itself there
    for label in reversed(host[:-len(site)].strip(".").split(".")):
        if not label or len(label) > 15 or any(c.isdigit() for c in label):
            break
        kept.insert(0, label)
    return ".".join([*kept, site])


class Registers:
    def __init__(self, get=_get):
        self.get, self._kept = get, {}

    def look(self, host: str) -> Record:
        """What the list and the register of names have on `host`. Only the name is sent, and without the parts that can be made up for one reader."""
        host = askable(host)
        if host in self._kept:
            return self._kept[host]
        with ThreadPoolExecutor(3) as pool:
            safe, there, age = pool.submit(self._listed, host), pool.submit(self._exists, host), pool.submit(self._since, owned(host))
            it = Record(there.result(), safe.result(), age.result())
        if it.listed and it.exists is not True:
            it.listed = None  # a name that nobody can find is given the same answer
        if it.exists is False and host != owned(host):
            it.exists = self._exists(owned(host))  # part of it was left out, or only its own part is gone
        if it.exists is not None and it.listed is not None:
            if len(self._kept) > 200:
                self._kept.clear()
            self._kept[host] = it
        return it

    def _answers(self, at: str, host: str) -> dict:
        return self.get(f"https://{at}/dns-query?name={host}&type=A", "application/dns-json") or {}

    def _listed(self, host: str) -> bool | None:
        """Cloudflare's 1.1.1.2 answers 0.0.0.0 for sites it knows to spread malware or phishing."""
        try:
            got = self._answers("security.cloudflare-dns.com", host)
            if got.get("Status") not in (0, 3):
                return None
            return any(a.get("data") == "0.0.0.0" for a in got.get("Answer") or [] if isinstance(a, dict))
        except (OSError, ValueError, AttributeError, http.client.HTTPException):
            return None

    def _exists(self, host: str) -> bool | None:
        try:
            return {0: True, 3: False}.get(self._answers("cloudflare-dns.com", host).get("Status"))
        except (OSError, ValueError, AttributeError, http.client.HTTPException):
            return None

    def _since(self, site: str) -> datetime | None:
        """When the name was first registered. Many countries' registers, Jordan's too, don't tell."""
        try:
            got = self.get(f"https://rdap.org/domain/{site}", "application/rdap+json") or {}
            when = next((str(e.get("eventDate")) for e in got.get("events") or [] if e.get("eventAction") == "registration"), "")
            at = datetime.fromisoformat(when.replace("Z", "+00:00"))
            return at if at.tzinfo else at.replace(tzinfo=timezone.utc)
        except (OSError, ValueError, AttributeError, TypeError, http.client.HTTPException):
            return None


def leads_to(link: Link, opener=None) -> str:
    """Where a short link goes, from the service that made it. That service is asked and nobody else. "" if it doesn't say."""
    opener = opener or urllib.request.build_opener(_NoFollowing(), urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    u = urlsplit(link.url)
    try:
        opener.open(urllib.request.Request(f"https://{link.ascii}{u.path}{'?' + u.query if u.query else ''}", method="HEAD", headers={"User-Agent": "Mozilla/5.0 (compatible; a personal assistant)"}), timeout=PATIENCE).close()
    except urllib.error.HTTPError as e:
        to = e.headers.get("Location") or ""
        return to if e.code in (301, 302, 303, 307, 308) and re.match(r"https?://", to, re.I) else ""
    except (OSError, ValueError, http.client.HTTPException):
        pass
    return ""


def _ago(days: int) -> str:
    return "today" if days < 1 else "yesterday" if days < 2 else f"{days} days ago" if days < 60 else f"{days // 30} months ago"


def of_record(rec: Record, host: str, now: datetime | None = None) -> list[Sign]:
    out = []
    if rec.listed:
        out.append(Sign(3, "It's on Cloudflare's list of dangerous sites."))
    if rec.exists is False:
        out.append(Sign(1, "There's no such site, or not any more. Scam sites are often gone within days."))
    if rec.since and not by_anyone(host):
        days = ((now or datetime.now(timezone.utc)) - rec.since).days
        if days < NEW:
            out.append(Sign(2, f"Its address was only registered {_ago(days)}."))
        elif days < YOUNG:
            out.append(Sign(1, f"Its address is quite new, registered {_ago(days)}."))
        elif days > OLD:
            out.append(Sign(0, f"Its address has been registered since {rec.since.year}.", good=True))
    return out


@dataclass
class Site:
    link: Link
    signs: list[Sign]
    record: Record = field(default_factory=Record)
    real: str = ""           # the company whose it is


def of_site(url: str, registers: Registers, expand=leads_to) -> Site:
    """All that can be told of a link without opening it."""
    link, extra = read_link(url), []
    for _ in range(3):
        if link.trouble or not within(link.ascii, SHORTENERS):
            break
        to = expand(link)
        if not to:
            return Site(link, [*extra, Sign(1, "It's a short link, and I couldn't find out where it leads.")])
        short, link = link, read_link(to)
        if owned(link.ascii) != owned(short.ascii):
            extra = [Sign(0, f"The short link leads to {plain_name(link.host)}.")]
    if link.trouble:
        return Site(link, extra)
    signs = of_address(link)
    rec = registers.look(link.ascii) if not _number(link.ascii) else Record()
    if rec.since and (datetime.now(timezone.utc) - rec.since).days > SETTLED:
        signs = [s for s in signs if "one letter away" not in s.said]  # a name of its own for ten years isn't waiting for somebody's slip
    return Site(link, [*extra, *signs, *of_record(rec, link.ascii)], rec, "" if by_anyone(link.ascii, urlsplit(link.url).path) else whose(link.ascii))


# ---------- an email ----------
_URL = re.compile(r"(?:https?://|www\.)[^\s<>\"'\u200b]{3,2000}", re.I)
_BARE = re.compile(r"(?<![\w@.-])(?:[a-z0-9][a-z0-9-]{0,62}\.)+(?:com|net|org|co|jo|ae|sa|io|shop|store|xyz|top|info|online|site|app|me|ly|uk|de|vip|live|link|click|club|cc|biz|gg|to)\b(?:/[^\s<>\"']*)?", re.I)
_OFFICIAL = re.compile(r"(?:the|from|by|via|team|support|service|services|security|billing|payments?|account|accounts|customer|care|help|desk|no-?reply|notifications?|alerts?|info|inc|ltd|llc|corp|official|express|delivery|jordan|uae|middle|east|online|com|store|shop|pay|prime|id|rewards?|orders?|shipping|tracking|bank|mail|email|center|centre|admin|update|updates)", re.I)
_PROGRAM = re.compile(r"\.(?:exe|scr|pif|com|bat|cmd|ps1|vbs|vbe|js|jse|wsf|hta|msi|jar|lnk|iso|img|vhd|reg|cpl|apk|dmg|pkg|appx|msix|chm)$", re.I)
_MACROS = re.compile(r"\.(?:docm|xlsm|pptm|dotm|xltm|xlam|xll|xlsb|one)$", re.I)
_PAGE_FILE = re.compile(r"\.(?:html?|shtml|svg|mht)$", re.I)
_DOUBLE = re.compile(r"\.(?:pdf|docx?|xlsx?|pptx?|jpe?g|png|gif|txt|mp[34]|zip)[ ._]*\.(?:exe|scr|pif|com|bat|cmd|ps1|vbs|js|jse|wsf|hta|msi|jar|lnk|html?|apk)$", re.I)


def links_in(text: str) -> list[str]:
    """The web addresses in some words, with or without http in front."""
    return list(dict.fromkeys([*_URL.findall(text), *_BARE.findall(_URL.sub(" ", text))]))


def _host_of(address: str) -> str:
    m = re.search(r"@([\w.-]+\.[\w-]{2,})>?\s*$", (address or "").strip().lower())
    return m[1].strip(".") if m else ""


def claimed_by(name: str) -> tuple[str, bool]:
    """(the company a sender's name says it is, whether it says nothing else). "Apple Tree Nursery" may be just that."""
    low = _looks(name) if not name.isascii() else name.lower()
    for n in HOMES:
        m = re.search(rf"(?<![a-z0-9]){re.escape(n)}(?![a-z0-9])", low)
        if m:
            rest = re.findall(r"[a-z]+", low[:m.start()] + " " + low[m.end():])
            only = all(_OFFICIAL.fullmatch(w) for w in rest)
            if only or n not in _WORDS:
                return n, only
    return "", False


def passed(headers: str) -> tuple[str, str]:
    """(what the mail server that took the email in found: "pass", "fail" or "", the name it was about).

    Anybody can write such a line into the email they send. A pass counts only if it names the server that the topmost Received line says took the email in,
    or if it is as Outlook.com and Exchange write it, and theirs is that server: they take such lines out of what comes in."""
    text = re.sub(r"\n[ \t]+", " ", (headers or "").replace("\r\n", "\n"))
    m = re.search(r"^Authentication-Results:(.*)", text, re.I | re.M)
    if not m:
        return "", ""
    said = re.search(r"\bdmarc=(\w+)", m[1], re.I)
    about = re.search(r"\bheader\.from=([\w.-]+)", m[1], re.I)
    how = {"pass": "pass", "bestguesspass": "pass", "fail": "fail"}.get(said[1].lower(), "") if said else ""
    if how == "pass":
        by = re.search(r"^Received:.*?\bby ([\w.:-]+)", text, re.I | re.M)
        by, who = by[1].lower().rstrip(".") if by else "", re.match(r"\s*([\w.-]+)\s*(?:\d+\s*)?;", m[1])
        who = who[1].lower().rstrip(".") if who else ""
        mine = bool(by) and (who == by or who == "mx.google.com" and by.startswith("2002:a05:"))  # Google's own numbers
        theirs = not who and within(by, ("outlook.com",)) and "compauth=" in m[1] and re.search(r"^X-MS-Exchange-Organization-", text, re.I | re.M)
        if not mine and not theirs:
            how = ""
    return how, about[1].lower().strip(".") if about else ""


def of_attachment(name: str) -> list[Sign]:
    name = str(name)
    if any(unicodedata.category(c) == "Cf" for c in name) or _DOUBLE.search(name):
        return [Sign(3, "It carries a file whose name is made to hide that it's a program.")]
    if _PROGRAM.search(name):
        return [Sign(3, "It carries a program, and nobody honest sends those by email.")]
    if _MACROS.search(name):
        return [Sign(2, "It carries a file that can run commands once it's open.")]
    if _PAGE_FILE.search(name):
        return [Sign(2, "It carries a web page as a file, which is a common way to steal passwords.")]
    return []


def of_email(mail: dict) -> tuple[list[Sign], str]:
    """(what the email's own label gives away, the company it is really from or ""). mail: sender, address, reply_to, headers, files."""
    out: list[Sign] = []
    host = _host_of(mail.get("address"))
    how, about = passed(mail.get("headers"))
    how = how if not about or owned(about) == owned(host) else ""
    claims, only = claimed_by(str(mail.get("sender") or ""))
    free, real = bool(_FREE.fullmatch(host)), ""
    if not host:
        out.append(Sign(1, "I can't see the address it was sent from."))
    elif not host.isascii() or "xn--" in host:
        out.append(Sign(2, "The sender's address has foreign letters in it, which is how addresses are faked."))
    elif claims and not within(host, HOMES[claims]) or claims and free:
        if within(host, SENDS_FOR_SHOPS):
            out.append(Sign(1, f"It says it's from {title(claims)}, but it was sent through {plain_name(owned(host))}, which any shop can use."))
        else:
            out.append(Sign(3 if only else 2, f"It says it's from {title(claims)}, but it came from {'a private address at ' if free else ''}{plain_name(host)}, which isn't theirs."))
    elif not free and whose(host):
        real = whose(host)
    if real and how == "fail":
        out.append(Sign(3, f"It has {title(real)}'s address on it, but your mail server's check says it wasn't sent by them."))
        real = ""
    elif real and how == "pass":
        out.append(Sign(0, f"It really was sent from {title(real)}'s own address, {plain_name(host)}.", good=True))
    elif real:
        out.append(Sign(0, f"The sender's address is {title(real)}'s, but that can be forged and I couldn't see your mail server's check."))
        real = ""
    elif how == "fail":
        out.append(Sign(2, "Your mail server's check says it may not come from the address it shows."))
    if not claims and host.isascii() and "xn--" not in host and host and not free and not real:
        out += [s for s in of_address(Link(f"https://{host}", host, host)) if s.weight > 1]
    back = _host_of(mail.get("reply_to"))
    if back and host and owned(back) != owned(host) and not within(back, SENDS_FOR_SHOPS):
        out.append(Sign(2 if _FREE.fullmatch(back) else 1, f"An answer wouldn't go to the sender, but to an address at {plain_name(back)}."))
    if real in RELAYS:
        out.append(Sign(0, f"Scammers can have real {title(real)} emails sent with their own words in them, so don't call a number in it or pay a request you didn't expect."))
    for name in mail.get("files") or []:
        out += [s for s in of_attachment(name) if s not in out]
    return out, real


def shown_elsewhere(links: list[tuple[str, str]], real: str = "") -> list[Sign]:
    """Links whose words are the address of a company they don't go to. links: (the words, where it goes). real: who sent the email, whose own links
    may well go through somebody who counts the clicks."""
    for words, url in links:
        m = re.fullmatch(r"\s*(?:https?://)?((?:[a-z0-9-]+\.)+[a-z]{2,})(?:/\S*)?\s*", words or "", re.I)
        to = read_link(url)
        if m and not to.trouble and (said := whose(m[1].lower())) and said != real and whose(to.ascii) != said:
            return [Sign(2, f"One of its links reads {plain_name(m[1].lower())}, but goes to {plain_name(owned(to.host))}.")]
    return []


_BLANK = r"[\s\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180e\u200b-\u200f\u2028-\u202e\u2060-\u206f\u2800\u3164\ufeff\uffa0]"


def tidy(words: str) -> str:
    """Words without the invisible letters and long gaps that can push what matters out of sight."""
    kept = "".join(c for c in words if unicodedata.category(c) != "Cf")
    return re.sub(rf"\n{_BLANK}*\n", "\n\n", re.sub(rf"(?:(?!\n){_BLANK})+", " ", kept)).strip()


def hidden_gap(words: str) -> list[Sign]:
    """A long stretch of nothing. The blanks that shops put after an email's first line are far shorter."""
    return [Sign(1, "It has a very long stretch of blanks in it, which can be there to hide the rest from whoever checks it.")] if re.search(rf"{_BLANK}{{1500,}}", words) else []
