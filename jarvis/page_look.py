"""Looking at one web page for page_watch.py: its price, whether it can be bought, and its words.

It only ever loads the page, as anyone could without signing in. It says who it is, keeps to what the site's robots.txt
allows, and when a site turns it away it doesn't try to get round that. What the page says comes back as text and numbers:
no model reads it, nothing in it is run here, and nothing on it is ever clicked.

Most shops describe the thing for search engines (schema.org), which gives the price and stock for certain. A page that
doesn't, or that is built by its own scripts, is opened in a hidden Chrome with a profile of its own (not the one Jarvis is
signed in to sites with), and the price is taken from what a person would see: the biggest one near the top.
"""
from __future__ import annotations

import http.client
import ipaddress
import json
import re
import socket
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import unquote, urljoin, urlsplit

from . import slow_internet
from .own_chrome import ChromeError, PageError

AGENT = "JarvisPageWatch"
USER_AGENT = f"Mozilla/5.0 (compatible; {AGENT}/1.0; a personal assistant looking at one page for its user)"
PATIENCE = 20            # seconds for a site to answer
MOST = 5_000_000         # bytes of a page
RULES_LAST = 24 * 3600   # seconds a site's robots.txt is good for
SETTLES = 12             # seconds a page's own scripts get to put the price up
ENOUGH = 400             # letters of text that make it a page rather than an empty shell
BETWEEN = 20.0           # seconds between two pages of one site


class Trouble(Exception):
    """why: not_allowed, blocked, sign_in, gone, offline, busy, private or not_a_page. wait: seconds the site asked for."""

    def __init__(self, why: str, wait: float = 0.0):
        super().__init__(why)
        self.why, self.wait = why, wait


@dataclass
class Seen:
    url: str
    title: str = ""
    price: float | None = None
    currency: str = ""          # JOD, USD...
    more: bool = False          # there are several prices, and this is the lowest
    buy: bool | None = None     # whether it can be bought. None: the page doesn't say
    lines: list[str] = field(default_factory=list)
    how: str = "plain"          # or chrome


# ---------- money ----------
CURRENCIES = {  # code: (how it is said, what people and pages write)
    "JOD": ("dinars", r"jod|jds?|(?:jordanian )?dinars?|د\.?أ\.?|دينار"), "USD": ("dollars", r"us ?\$|\$|usd|(?:us )?dollars?|bucks"),
    "EUR": ("euros", r"€|eur|euros?"), "GBP": ("pounds", r"£|gbp|pounds?|quid"), "AED": ("dirhams", r"aed|dhs?\.?|(?:emirati )?dirhams?|د\.إ\.?|درهم"),
    "SAR": ("riyals", r"sar|(?:saudi )?riyals?|ر\.س\.?|ريال"), "QAR": ("Qatari riyals", r"qar|qatari riyals?"), "EGP": ("Egyptian pounds", r"egp|le|egyptian pounds?"),
    "KWD": ("Kuwaiti dinars", r"kwd|kuwaiti dinars?"), "TRY": ("lira", r"₺|try|lira"), "JPY": ("yen", r"¥|jpy|yen"), "INR": ("rupees", r"₹|inr|rupees?"),
    "CAD": ("Canadian dollars", r"c\$|ca\$|cad|canadian dollars?"), "AUD": ("Australian dollars", r"a\$|au\$|aud|australian dollars?"), "CHF": ("francs", r"chf|(?:swiss )?francs?"),
}
_CODES = [(code, re.compile(rx, re.I)) for code, (_, rx) in CURRENCIES.items()]
MONEY = "|".join(sorted((alt for _, rx in CURRENCIES.values() for alt in [rx]), key=len, reverse=True))
_NUMBER = r"\d{1,2}(?:,\d{2})+,\d{3}(?:\.\d{1,2})?|\d{1,3}(?:[ ,.'\u00a0\u202f]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,3})?"  # the first is how India writes a lakh and more: 1,29,999
_PRICED = re.compile(rf"(?P<a>{MONEY})\s*(?P<n>{_NUMBER})|(?P<n2>{_NUMBER})\s*(?P<b>{MONEY})(?![a-z])", re.I)


def currency(written: str) -> str:
    """The code for "$", "JDs" or "dinars", or ""."""
    said = str(written or "").strip()
    if re.fullmatch(r"[A-Z]{3}", said):
        return said
    return next((code for code, rx in _CODES if rx.fullmatch(said)), "")


def amount(written) -> float | None:
    """The number in "1,299.00", "1.299,00" or 49.9. A shop's nought isn't a price."""
    if isinstance(written, bool):
        return None
    if isinstance(written, (int, float)):
        return float(written) if 0 < written < 1e9 else None
    m = re.search(_NUMBER, str(written or ""))
    if not m:
        return None
    n = re.sub(r"[ '\u00a0\u202f]", "", m.group())
    last = max(n.rfind("."), n.rfind(","))
    if last >= 0:
        whole, part = re.sub(r"[.,]", "", n[:last]), n[last + 1:]
        # "1,299" is a thousand and more. "0.500" is half a dinar, and "1.500" is taken as written, with a point.
        thousands = len(part) == 3 and (n[last] == "," or n.count(".") > 1 or "," in n[:last]) and whole != "0"
        n = whole + part if thousands else f"{whole}.{part}"
    value = float(n)
    return value if 0 < value < 1e9 else None


def money(value: float, code: str = "") -> str:
    """As it is said: "49.99 dinars"."""
    n = f"{value:,.0f}" if value == int(value) else f"{value:,.3f}".rstrip("0") if round(value, 2) != value else f"{value:,.2f}"
    return f"{n} {CURRENCIES[code][0] if code in CURRENCIES else code}".strip()


def price_in(text: str) -> tuple[float, str] | None:
    m = _PRICED.search(text or "")
    value = amount(m["n"] or m["n2"]) if m else None
    return (value, currency(m["a"] or m["b"])) if value else None


# ---------- what the page says, without a browser ----------
_SKIP = {"script", "style", "noscript", "template", "svg", "head", "iframe", "select"}
_AROUND = {"nav", "footer", "aside"}
_BREAKS = {"p", "div", "li", "tr", "br", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "main", "header", "td", "th", "button", "a", "dt", "dd", "ul", "ol", "table", "form", "label", "option"}
_VOID = {"br", "img", "input", "meta", "link", "hr", "source", "wbr", "area", "base", "col", "embed", "track", "param"}


class _Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title, self.meta, self.data, self.lines = "", {}, [], []
        self.props: dict[str, str] = {}   # itemprop, the first of each
        self.password = False
        self._inside: list[str] = []      # open tags whose text isn't the page's own words
        self._text, self._script, self._prop = "", None, None

    def _line(self):
        said = re.sub(r"\s+", " ", self._text).strip()
        if said:
            self.lines.append(said)
        self._text = ""

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        if tag == "meta":
            self.meta.setdefault((a.get("property") or a.get("name") or "").lower(), a.get("content", ""))
        if tag == "input" and a.get("type", "").lower() == "password":
            self.password = True
        prop = a.get("itemprop", "").lower()
        if prop in ("price", "lowprice", "pricecurrency", "availability"):
            said = a.get("content") or a.get("href")
            if said:
                self.props.setdefault(prop, said)
            elif tag not in _VOID:
                self._prop = prop
        if tag == "script" and "ld+json" in a.get("type", "").lower():
            self._script = ""
        if tag == "title" and not self.title and "svg" not in self._inside:
            self._script, self._inside = None, [*self._inside, "title"]
        if tag in _BREAKS:
            self._line()
        if tag in _SKIP | _AROUND:
            self._inside.append(tag)

    def handle_endtag(self, tag):
        if tag == "script" and self._script is not None:
            self.data.append(self._script)
            self._script = None
        if tag in _BREAKS:
            self._line()
        if tag in self._inside:  # one left open inside it goes with it
            del self._inside[len(self._inside) - 1 - self._inside[::-1].index(tag):]
        self._prop = None

    def handle_data(self, data):
        if self._script is not None:
            self._script += data
        elif self._inside and self._inside[-1] == "title":
            self.title += data
        elif self._prop and data.strip():
            self.props.setdefault(self._prop, data.strip())
            self._text += data
        elif not self._inside:
            self._text += data

    def close(self):
        super().close()
        self._line()


def _things(data) -> list[dict]:
    """Every object in a page's schema.org data."""
    out, left = [], [data]
    while left and len(out) < 2000:
        d = left.pop()
        if isinstance(d, dict):
            out.append(d)
            left += d.values()
        elif isinstance(d, list):
            left += d
    return out


def _kinds(d: dict) -> set[str]:
    t = d.get("@type")
    return {str(x).rsplit("/", 1)[-1] for x in (t if isinstance(t, list) else [t])}


def _stock(said) -> bool | None:
    said = re.sub(r"[^a-z]", "", str(said or "").rsplit("/", 1)[-1].lower())
    if said in ("instock", "limitedavailability", "onlineonly", "presale", "preorder", "backorder", "instoreonly"):
        return True
    return False if said in ("outofstock", "soldout", "discontinued", "reserved") else None


def _begun(offer: dict, now: float) -> bool:
    """Whether an offer's sale has started: ticket sites put tomorrow's up as in stock, with the time."""
    from datetime import datetime

    try:
        start = datetime.fromisoformat(str(offer.get("validFrom") or offer.get("availabilityStarts")).replace("Z", "+00:00"))
        return start.timestamp() <= now
    except (ValueError, OverflowError, OSError):
        return True


def _words(text: str) -> set[str]:
    return set(re.findall(r"\w{2,}", str(text).lower()))


_SOLD = {"Product", "ProductGroup", "IndividualProduct", "ProductModel", "Event", "MusicEvent", "SportsEvent", "TheaterEvent", "Festival", "ScreeningEvent", "ComedyEvent",
         "EducationEvent", "Book", "VideoGame", "Vehicle", "Car", "SoftwareApplication", "MobileApplication", "Course", "Hotel", "Trip"}


def described(blocks: list[str], title: str, url: str, now: float | None = None) -> tuple[float | None, str, bool, bool | None]:
    """(price, currency, whether there are dearer ones, whether it can be bought) from the page's schema.org data."""
    now, best = now or time.time(), None
    things = []
    for b in blocks:
        try:
            things += _things(json.loads(re.sub(r"[\x00-\x1f]", " ", b.strip().removeprefix("<!--").removesuffix("-->"))))
        except (ValueError, RecursionError):
            pass
    named = {str(d["@id"]): d for d in things if d.get("@id") and len(d) > 2}
    whole = lambda d: named.get(str(d["@id"]), d) if isinstance(d, dict) and d.get("@id") and len(d) <= 2 else d
    path = unquote(urlsplit(url).path).rstrip("/")
    for d in things:
        if not _kinds(d) & _SOLD:
            continue
        offers = [d.get("offers"), *[v.get("offers") for v in (d.get("hasVariant") or []) if isinstance(v, dict)]] if isinstance(d.get("hasVariant"), list) else [d.get("offers")]
        flat = []
        for o in offers:
            flat += [whole(x) for x in (o if isinstance(o, list) else [o]) if isinstance(whole(x), dict)]
        inner = [whole(x) for o in flat if isinstance(o.get("offers"), list) for x in o["offers"] if isinstance(whole(x), dict)]
        found, stock = [], []
        for o in flat + inner:
            spec = o.get("priceSpecification")
            spec = next((s for s in (spec if isinstance(spec, list) else [spec]) if isinstance(s, dict)), {})
            value = amount(o.get("price")) or amount(o.get("lowPrice")) or amount(spec.get("price"))
            can = _stock(o.get("availability"))
            can = False if can and not _begun(o, now) else can
            stock.append(can)
            if value:
                found.append((value, str(o.get("priceCurrency") or spec.get("priceCurrency") or "").upper(), can, bool(amount(o.get("highPrice")) and amount(o.get("highPrice")) > value)))
        if not found and not any(s is not None for s in stock):
            continue
        there = [f for f in found if f[2] is not False] or found  # what can't be bought has no say in the price
        low = min(there, default=(None, "", None, False), key=lambda f: f[0])
        buy = True if True in stock else False if False in stock else None
        about = unquote(urlsplit(str(d.get("url") or "")).path).rstrip("/")
        own = _words(d.get("name") or "")
        fits = len(own & _words(title)) / len(own) if own else 0  # a page lists other things too, and is named after its own
        rank = (bool(about and about == path), round(fits, 2))
        if best is None or rank > best[0]:
            best = rank, (low[0], low[1], low[3] or len({f[0] for f in there}) > 1, buy)
    return best[1] if best else (None, "", False, None)


BUY = (r"(?:add|put) (?:it )?(?:to|in) (?:my |your |the )?(?:cart|basket|bag|trolley)|buy(?: it)?(?: now| tickets?| online)?|(?:get|find|book|see|select|choose) (?:your )?tickets?|order(?: now)?|pre-?order(?: now)?|"
       r"book(?: now| online)|reserve(?: now)?|check ?out|أضف (?:إلى|الى) (?:السلة|عربة التسوق)|اشتر(?:ي)? الآن|احجز الآن")
NOT_YET = (r"sold out|out of stock|(?:currently |temporarily )?unavailable|not (?:currently )?available|coming soon|no longer available|notify me(?: when .{0,30})?|email me when .{0,30}|join (?:the )?wait(?:ing )?list|"
           r"(?:tickets |sales? |presale |general sale )?(?:go(?:es)?|going|will be) on sale .{0,40}|on sale (?:soon|from|on|in) .{0,40}|sales? (?:opens?|starts?|begins?) .{0,40}|"
           r"نفدت? الكمية|غير متوفر|قريبا")
IN_STOCK = r"in stock(?: ?\(.{1,20}\)| now|,? .{0,30})?|only \d+ left(?: in stock)?.{0,20}|available now|متوفر(?: الآن)?"
_NOT_YET = re.compile(rf"(?:this (?:item|product|event) is |sorry,? )?(?:{NOT_YET})", re.I)
_BLOCKED = re.compile(r"are you a (?:robot|human)|not a robot|captcha|verify(?:ing)? (?:that )?you(?:'re| are) (?:a )?human|access (?:to this page (?:has been|is) )?denied|just a moment|unusual (?:traffic|activity)|"
                      r"pardon our interruption|(?:get )?your identity verified|verify your identity|robot check|attention required|request (?:was )?blocked|enable javascript and cookies|checking your browser|automated access", re.I)
_SIGN_IN = re.compile(r"/(?:log-?in|sign-?in|signon|sso|auth|accounts?/login)(?:[/?.]|$)", re.I)


def tidy_title(title: str) -> str:
    """A page's title without the shop's name on the end, short enough to say."""
    t = re.sub(r"\s+", " ", re.sub(r"[\[\]{}<>\x00-\x1f\ue000\ue001]", " ", title or "")).strip()
    t = re.sub(r"^(?:www\.)?[\w-]+\.(?:com|net|org|co|jo|ae)(?:\.\w\w)?\s?[:|-]\s+", "", t, flags=re.I)  # "Amazon.com: ..."
    parts = [p.strip() for p in re.split(r"\s+[|–—·»-]\s+|\s*:: ?", t) if p.strip()]
    t = parts[0] if parts and len(parts[0]) >= 4 else t
    words = t.split()
    return " ".join(words[:9])[:70].rstrip(" ,;:-")


def read(page: str, url: str, how: str = "plain") -> Seen:
    """What a page's source says."""
    p = _Page()
    p.feed(page)
    p.close()
    title = p.meta.get("og:title") or p.title or p.meta.get("twitter:title", "")
    value, code, more, buy = described(p.data, f"{title} {p.title}", url)
    if value is None:
        value = amount(p.meta.get("product:price:amount") or p.meta.get("og:price:amount") or p.props.get("price") or p.props.get("lowprice"))
        code = p.meta.get("product:price:currency") or p.meta.get("og:price:currency") or p.props.get("pricecurrency", "")
    if buy is None:
        buy = _stock(p.props.get("availability") or p.meta.get("product:availability") or p.meta.get("og:availability"))
    body = sum(map(len, p.lines))
    if value is None and buy is None:
        if body < 3000 and _BLOCKED.search(f"{title} {p.title} {' '.join(p.lines)[:1500]}"):
            raise Trouble("blocked")
        if p.password and body < 3000:
            raise Trouble("sign_in")
    return Seen(url, tidy_title(title), value, currency(code), more, buy, p.lines, how)


# ---------- robots.txt ----------
def allowed(rules: str, path: str) -> tuple[bool, float]:
    """(whether `path` may be read, seconds the site wants between two pages), as RFC 9309 has it: the longest rule that fits wins."""
    groups, names, open_group = [], [], False
    for line in rules.splitlines():
        key, colon, value = line.split("#", 1)[0].partition(":")
        key, value = key.strip().lower(), value.strip()
        if not colon:
            continue
        if key == "user-agent":
            if not open_group:
                names = []
                groups.append((names, []))
            names.append(value.lower())
            open_group = True
        elif key in ("allow", "disallow", "crawl-delay"):
            open_group = False
            if groups:
                groups[-1][1].append((key, value))
    mine = [r for n, rs in groups if AGENT.lower() in n for r in rs] or [r for n, rs in groups if "*" in n for r in rs]
    best, wait = (-1, True), 0.0
    for key, value in mine:
        if key == "crawl-delay":
            wait = float(value) if re.fullmatch(r"\d+(?:\.\d+)?", value) else wait
        elif value:
            rx = "".join(".*" if c == "*" else re.escape(c) for c in value.removesuffix("$")) + ("$" if value.endswith("$") else "")
            if re.match(rx, path) or re.match(rx, unquote(path)):
                best = max(best, (len(value), key == "allow"))
    return best[1], wait


# ---------- fetching ----------
def public(url: str) -> str:
    """The address, if it is an ordinary one on the internet. One of this network's own (a router, say) is nothing to watch."""
    u = urlsplit(url.strip())
    if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password:
        raise Trouble("not_a_page")
    if u.port not in (None, 80, 443) or "." not in u.hostname and ":" not in u.hostname:
        raise Trouble("private")
    try:
        addresses = slow_internet.lookup(lambda: socket.getaddrinfo(u.hostname, u.port or 443, type=socket.SOCK_STREAM), 6)
        found = {a[4][0] for a in addresses}
    except TimeoutError:
        raise Trouble("offline") from None
    except (OSError, UnicodeError):
        if urllib.request.getproxies().get(u.scheme):  # the proxy looks it up
            return url
        raise Trouble("offline") from None
    if any(not ipaddress.ip_address(a.split("%")[0]).is_global for a in found):
        raise Trouble("private")
    return url


class _Follow(urllib.request.HTTPRedirectHandler):
    max_redirections = 6

    def __init__(self, check):
        self.check = check

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self.check(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class Looker:
    def __init__(self, chrome=None, check=public, clock=time.time, sleep=time.sleep):
        """chrome: an OwnChrome with a profile that is signed in to nothing, or None. check(url) raises Trouble for one not to be read."""
        self.chrome, self.check, self.clock, self.sleep = chrome, check, clock, sleep
        self._rules: dict[str, tuple[float, str]] = {}
        self._last: dict[str, float] = {}
        self._lock = threading.Lock()  # one page at a time

    def _get(self, url: str, check, most: int = MOST, *, accept: str = "", pdf: bool = False) -> tuple[str, str, str | bytes]:
        """(where it ended up, what kind of file it is, its text)."""
        opener = urllib.request.build_opener(_Follow(check))
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept or "text/html,application/xhtml+xml,text/plain;q=0.8", "Accept-Language": "en,ar;q=0.6"})
        def read_page():
            with opener.open(req, timeout=PATIENCE) as r:
                raw, kind = slow_internet.body(r, most, html=True), r.headers.get_content_type()
                if pdf and kind == "application/pdf":
                    return r.geturl(), kind, raw
                code = r.headers.get_content_charset() or (re.search(rb"charset=[\"']?([\w-]+)", raw[:3000]) or [b"", b"utf-8"])[1].decode("ascii")
                try:
                    return r.geturl(), kind, raw.decode(code, "replace")
                except LookupError:
                    return r.geturl(), kind, raw.decode("utf-8", "replace")
        try:
            return slow_internet.lookup(read_page, PATIENCE)
        except slow_internet.LoginPage:
            raise Trouble("sign_in") from None
        except urllib.error.HTTPError as e:
            e.close()
            wait = str(e.headers.get("Retry-After") or "") if e.headers else ""
            why = {401: "sign_in", 404: "gone", 410: "gone", 403: "blocked", 429: "busy", 451: "blocked"}.get(e.code, "busy" if e.code >= 500 else "blocked")
            raise Trouble(why, float(wait) if wait.isdigit() else 0.0) from None
        except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError):
            raise Trouble("offline") from None

    def _may(self, url: str) -> float:
        """Raises Trouble if the site's robots.txt says not to. Seconds it wants between pages."""
        self.check(url)
        u = urlsplit(url)
        site = f"{u.scheme}://{u.netloc}"
        at, rules = self._rules.get(site, (0.0, ""))
        if self.clock() - at > RULES_LAST:
            try:
                _, kind, rules = self._get(f"{site}/robots.txt", self.check, 500_000)
                rules = "" if "html" in kind else rules
            except Trouble as e:
                if e.why in ("busy", "offline", "private"):  # it may forbid it: not known, so not now
                    raise
                rules = ""  # there is none
            self._rules[site] = self.clock(), rules
        fine, wait = allowed(rules, (u.path or "/") + (f"?{u.query}" if u.query else ""))
        if not fine:
            raise Trouble("not_allowed")
        return wait

    def look(self, url: str, wants: str = "text", how: str = "") -> Seen:
        """wants: price, buy or text. how: the way it was read before, which is kept to so that two readings can be compared."""
        with self._lock:
            host = urlsplit(url).hostname or ""
            wait = min(max(BETWEEN, self._may(url)), 120)
            left = self._last.get(host, 0.0) + wait - self.clock()
            if 0 < left <= wait:
                self.sleep(left)
            try:
                return self._look(url, wants, how)
            finally:
                self._last[host] = self.clock()

    def _look(self, url: str, wants: str, how: str) -> Seen:
        has = lambda s: {"price": s.price is not None, "buy": s.buy is not None}.get(wants, sum(map(len, s.lines)) >= ENOUGH)
        seen = None
        if how != "chrome" or not self.chrome:
            at, kind, page = self._get(url, self._may)
            if _SIGN_IN.search(urlsplit(at).path) and not _SIGN_IN.search(urlsplit(url).path):
                raise Trouble("sign_in")
            if len(urlsplit(url).path) > 1 and urlsplit(at).path in ("", "/"):
                raise Trouble("gone")  # sent to the front page: what was there isn't any more
            if "html" not in kind and "xml" not in kind and not kind.startswith("text/"):
                raise Trouble("not_a_page")
            seen = read(page, at)
            if has(seen) or how == "plain" and wants == "text" or not self.chrome:
                return seen
        try:
            better = self._in_chrome(url)
        except ChromeError as e:
            print(f"[watching pages] {e}")
            if seen is None:
                raise Trouble("busy") from None
            return seen
        if seen:  # what the source said for certain stands
            better.price, better.currency, better.more = (seen.price, seen.currency, seen.more) if seen.price is not None else (better.price, better.currency, better.more)
            better.buy = seen.buy if seen.buy is not None else better.buy
        return better

    def _in_chrome(self, url: str) -> Seen:
        with self.chrome.page(patient=True) as page:
            try:
                own = page.call("Browser.getVersion").get("userAgent", "")
                page.call("Network.setUserAgentOverride", userAgent=f"{own} {AGENT}/1.0".strip())
                page.call("Page.setDownloadBehavior", behavior="deny")
                page.call("Emulation.setDeviceMetricsOverride", width=1366, height=900, deviceScaleFactor=1, mobile=False)
                page.go(url)
                before, got = None, {}
                for _ in range(SETTLES):
                    self.sleep(1)
                    got = json.loads(page.eval(_SEE) or "{}")
                    now = (got.get("price"), got.get("buy"), len(got.get("text", "")))
                    if now == before and (now[0] or now[1] is not None or now[2] >= ENOUGH):
                        break
                    before = now
            except PageError as e:
                print(f"[watching pages] {e}")
                raise Trouble("busy") from None
        at = str(got.get("url") or url)
        if urlsplit(at).hostname != urlsplit(url).hostname:
            self._may(at)
        seen = read(str(got.get("html") or ""), at, "chrome")
        seen.lines = [x for x in (re.sub(r"\s+", " ", line).strip() for line in str(got.get("text") or "").splitlines()) if x]
        if got.get("password") and seen.price is None and sum(map(len, seen.lines)) < 3000 or _SIGN_IN.search(urlsplit(at).path) and not _SIGN_IN.search(urlsplit(url).path):
            raise Trouble("sign_in")
        if seen.price is None and seen.buy is None and sum(map(len, seen.lines)) < 1500 and _BLOCKED.search(f"{seen.title} {' '.join(seen.lines)}"):
            raise Trouble("blocked")  # its source can be long all the same
        if seen.price is None:
            shown = price_in(str(got.get("price") or ""))
            if shown:
                seen.price, seen.currency = shown
        if seen.buy is None and isinstance(got.get("buy"), bool):
            seen.buy = got["buy"]
        return seen


# What a person would see: the biggest price near the top that isn't crossed out, and a button to buy it that works.
# A row of three or more alike with prices is other things ("customers also bought"): never this one's price, and its
# buttons say nothing about this one once the page says it is sold out. Some shops show $910.00 as "$910", "." and "00".
_SEE = """(() => {
  const money = new RegExp(%s, 'iu'), buy = new RegExp(%s, 'iu'), not = new RegExp(%s, 'iu'), stock = new RegExp(%s, 'iu'), priced = new RegExp(%s, 'iu');
  const shown = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    return r.width > 1 && r.height > 1 && s.visibility !== 'hidden' && s.display !== 'none' && +s.opacity > 0.1; };
  const struck = e => { for (let n = e, i = 0; n && i < 4; n = n.parentElement, i++)
    if (/line-through/.test(getComputedStyle(n).textDecorationLine) || /^(DEL|S|STRIKE)$/.test(n.tagName)) return true; return false; };
  const around = e => !!e.closest('nav,footer,aside');
  const top = e => e.getBoundingClientRect().top + scrollY;
  const said = e => (e.innerText || e.value || e.getAttribute('aria-label') || '').replace(/\\s+/g, ' ').trim();
  const whole = t => t.replace(/(\\d) ?([.,]) ?(\\d{2,3})(?!\\d)/g, '$1$2$3').replace(/(\\d) (\\d{2})$/, '$1.$2');
  const row = new Map(), alike = p => { if (!row.has(p)) { const n = {};
    for (const c of p.children) if (priced.test(c.textContent || '')) { const k = c.tagName + ' ' + (c.classList[0] || ''); n[k] = (n[k] || 0) + 1; }
    row.set(p, n); } return row.get(p); };
  const others = e => { for (let n = e; n.parentElement && n !== document.body; n = n.parentElement)
    if (!/^(TR|TD|SPAN|B|STRONG)$/.test(n.tagName) && alike(n.parentElement)[n.tagName + ' ' + (n.classList[0] || '')] >= 3) return true; return false; };
  let price = '', best = 0, can = false, there = false, no = false;
  const all = [...document.body.querySelectorAll('*')].slice(0, 15000);
  const h1 = [...document.querySelectorAll('h1')].find(shown), from = h1 ? Math.max(0, top(h1) - 500) : 0;
  for (const e of all) {
    if ((e.textContent || '').length > 200 || !shown(e) || around(e)) continue;
    const y = top(e), t = whole(said(e));
    if (!t || t.length > 90 || y > from + 1700) continue;
    if (t.length <= 28 && money.test(t) && !struck(e) && ![...e.children].some(c => money.test(whole(said(c))) && shown(c)) && !others(e)) {
      const size = Math.max(...[e, ...e.querySelectorAll('*')].map(x => parseFloat(getComputedStyle(x).fontSize) || 0));
      if (size > best && y >= from) { best = size; price = t; }
    }
    const button = e.matches('button,a,input[type=submit],input[type=button],[role=button]');
    if (button && t.length <= 40 && buy.test(t) && !e.disabled && e.getAttribute('aria-disabled') !== 'true' && !/disabled/i.test(e.className || '')) others(e) ? there = true : can = true;
    if (t.length <= 45 && stock.test(t) && !others(e)) can = true;
    if (t.length <= 70 && not.test(t) && !others(e)) no = true;
  }
  return JSON.stringify({url: location.href, price, buy: can ? true : no ? false : there ? true : null, password: !!document.querySelector('input[type=password]'),
    text: ((document.querySelector('main,[role=main]') || document.body).innerText || '').slice(0, 400000), html: document.documentElement.outerHTML.slice(0, 5000000)});
})()""" % (json.dumps(rf"^(?:from |now |price:? |only )?(?:(?:{MONEY})\s*(?:{_NUMBER})|(?:{_NUMBER})\s*(?:{MONEY}))$"), json.dumps(rf"^(?:{BUY})\W*$"), json.dumps(rf"^(?:this (?:item|product|event) is |sorry,? )?(?:{NOT_YET})\W*$"), json.dumps(rf"^(?:{IN_STOCK})\W*$"), json.dumps(rf"(?:{MONEY})\s*\d|\d\s*(?:{MONEY})"))
