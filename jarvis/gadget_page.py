"""The page of a little tool Jarvis has built (gadgets.py), and the box it runs in.

What is inside is code a model wrote, so it is given nothing to do harm with, however it came to be there:

- It is shown in a frame of its own, with no address of its own (sandbox), so it can't read his display, his other pages, cookies or files.
- POLICY lets the page load nothing from anywhere and connect to nothing. Only two scripts may run in it, known by their fingerprints: ours, and
  the one that was read through here. Nothing can be added to it afterwards, whatever is typed into the tool.
- A frame may still send itself to another address, and what it knows along with it. So it lies in a second frame (framed), whose own policy allows
  no page at all in there, and which only passes messages on. LEFT: before the browser refuses such a page it may already look up the name of the site,
  so code written to do so could get a few words out inside a made-up name. read() refuses whatever plainly tries.
- Ours runs first and takes away what the policy says nothing about, such as calls between browsers. A page the tool makes in itself hasn't had ours,
  and there the tool's script ends at its first words (GUARD).
- The code is read through (read) for anything it has no use for in there, which also catches a tool that couldn't work. It is no wall: words can be split.
- All it can do is ask the display to keep what was typed into it (jarvis.save), say how tall it is, and say that it
  went wrong. What was kept is never told to a model. The words of an error are, but only once the user asks for it to be mended.

try_out() opens it out of sight first, in a browser with no internet, and has it check a sum of its own.
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
import tempfile
import time
from functools import lru_cache
from html import escape
from html.parser import HTMLParser
from pathlib import Path

MOST = {"body": 60_000, "css": 40_000, "js": 90_000}
MOST_KEPT = 20_000      # letters of what was typed into one
TRY_SECONDS = 12
WIDTH = 620             # as narrow as the display may show it

_TAGS = frozenset("div span p h2 h3 h4 b strong i em small sub sup br hr ul ol li dl dt dd table thead tbody tfoot tr th td caption colgroup col label button input select option optgroup textarea output fieldset legend "
                  "details summary section article header footer main aside nav figure figcaption canvas progress meter pre code kbd time abbr mark datalist template "
                  "svg g path circle ellipse rect line polyline polygon text tspan defs lineargradient radialgradient stop clippath mask symbol use title desc".split())
_VOID = frozenset("br hr input col".split())
_INPUTS = frozenset("text number range checkbox radio date time month week datetime-local color search button reset".split())
_NO_JS = (  # what a tool has no use for, and what to say of it
    (r"\b(?:fetch|sendBeacon|importScripts)\s*\(|\b(?:XMLHttpRequest|WebSocket|WebTransport|EventSource|RTC[A-Z]\w+)\b|\bnew\s+(?:Shared)?Worker\b", "nothing can be loaded or sent"),
    (r"\bimport\s*\(|^\s*(?:import\b\s*[{*'\"\w]|export\b)", "it must be one plain script, with no modules"),
    (r"\beval\s*\(|\bnew\s+Function\b|\bFunction\s*\(|\bset(?:Timeout|Interval)\s*\(\s*['\"`]", "code can't be made from text"),
    (r"\b(?:localStorage|sessionStorage|indexedDB)\b|\b(?:document\s*\.\s*cookie|caches\s*\.)", "there is no storage: use jarvis.kept and jarvis.save"),
    (r"(?<![\w.$])(?:alert|confirm|prompt)\s*\(", "alert, confirm and prompt don't work: write it on the page"),
    (r"(?:\b(?:window|document|self|globalThis)\s*\.\s*location|(?<![\w.$'\"-])location\s*(?:\.\s*(?:href|assign|replace|reload|search|hash)|=(?!=)))", "it can't go to another page"),
    (r"\bwindow\s*\.\s*(?:open|top|parent|opener|frames)\b|\bpostMessage\b|\bdocument\s*\.\s*(?:write|domain|open)\b|\bnavigator\s*\.", "it can't reach anything outside itself"),
    (r"createElement(?:NS)?\s*\([^)]*['\"`](?:script|iframe|object|embed|link|meta|base|form|a|img|video|audio|frame|style)['\"`]", "it can't make that kind of element"),
    (r"<\s*/?\s*(?:script|iframe|object|embed|link|meta|base|form)\b", "it can't make that kind of element"),
)
_ADDRESS = re.compile(r"\b(?:https?|wss?|ftp|file)://(?!www\.w3\.org/)|\bjavascript:\w", re.I)


class CantUse(ValueError):
    """What is wrong with a tool a model wrote, in words for that model."""


class _Markup(HTMLParser):
    """Goes through the markup and refuses what has no place in it."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.open: list[str] = []
        self.ids: set[str] = set()

    def handle_starttag(self, tag, attrs):
        if tag not in _TAGS:
            raise CantUse(f"<{tag}> can't be used in the body")
        for name, value in attrs:
            value = value or ""
            if name.startswith("on"):
                raise CantUse(f"{name}= doesn't work: listen for it in the script")
            if name in ("src", "srcset", "srcdoc", "action", "formaction", "data", "ping", "background", "poster", "target", "download") or name in ("href", "xlink:href") and not value.startswith("#"):
                raise CantUse(f"{name}= can't be used, as nothing can be loaded or opened")
            if name == "style" and _bad_css(value):
                raise CantUse("a style can't load anything")
            if name == "id":
                if value in self.ids:
                    raise CantUse(f'the id "{value}" is there twice')
                self.ids.add(value)
        if tag == "input" and (dict(attrs).get("type") or "text").lower() not in _INPUTS:
            raise CantUse(f'an input of type "{dict(attrs).get("type")}" can\'t be used')
        if tag not in _VOID:
            self.open.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in _VOID and self.open:
            self.open.pop()

    def handle_endtag(self, tag):
        if tag in _VOID:
            return
        if tag in ("li", "p", "tr", "td", "th", "dt", "dd", "option", "thead", "tbody", "tfoot"):  # may be left open
            while self.open and self.open[-1] != tag and self.open[-1] in ("li", "p", "tr", "td", "th", "dt", "dd", "option", "thead", "tbody", "tfoot"):
                self.open.pop()
        while self.open and self.open[-1] != tag and self.open[-1] in ("li", "p", "option", "dt", "dd", "td", "th", "tr", "thead", "tbody", "tfoot"):
            self.open.pop()
        if not self.open or self.open.pop() != tag:
            raise CantUse(f"</{tag}> closes nothing that is open")

    def handle_decl(self, decl):
        raise CantUse("body is only what goes in the page, with no doctype")

    unknown_decl = handle_decl

    def handle_comment(self, data):
        raise CantUse("leave out the comments in body")

    handle_pi = handle_comment


def _bad_css(css: str) -> bool:
    plain = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    return bool(re.search(r"@import|@font-face|@namespace|url\s*\(|image-set\s*\(|\bsrc\s*\(|expression\s*\(|\\|<", plain, re.I))


def read(got: dict) -> dict:
    """{"body", "css", "js"} of what a model wrote, if it can be used. Raises CantUse."""
    parts = {}
    for name, most in MOST.items():
        text = got.get(name)
        if not isinstance(text, str):
            raise CantUse(f"{name} is missing")
        text = re.sub(r"\A\s*```\w*\s*\n|\n\s*```\s*\Z", "", text.replace("\r\n", "\n").replace("\r", "\n").replace("\0", "")).strip()
        if len(text) > most:
            raise CantUse(f"{name} is longer than {most} letters")
        parts[name] = text
    if not parts["body"] or not parts["js"]:
        raise CantUse("it needs both a body and a script")
    markup = _Markup()
    markup.feed(parts["body"])
    markup.close()
    if parts["body"].count("<") and markup.rawdata:
        raise CantUse("the markup stops in the middle of a tag")
    left = [t for t in markup.open if t not in ("li", "p", "td", "th", "tr", "tbody", "option", "dt", "dd")]
    if left:
        raise CantUse(f"<{left[-1]}> is never closed")
    if _bad_css(parts["css"]):
        raise CantUse("css can't load anything, and has no use for @import, @font-face, url(), a backslash or a tag")
    js = parts["js"]
    for rx, why in _NO_JS:
        if m := re.search(rx, js, re.M):
            raise CantUse(f"the script has {m[0].strip()[:40]!r} in it: {why}")
    for text in parts.values():
        if m := _ADDRESS.search(text):
            raise CantUse(f"there is an address in it ({text[m.start():m.start() + 40]!r}), and nothing can be loaded or opened")
    if not re.search(r"\bfunction\s+check\s*\(|\bcheck\s*=[^=]", js):
        raise CantUse("function check() is missing")
    return parts


# ---------- the page ----------
STYLE = """@font-face{font-family:Saira;src:url(data:font/woff2;base64,%FONT%) format("woff2");font-weight:100 900;font-stretch:50% 125%}
:root{--ink:#f6ecdc;--soft:#b3a48c;--rule:rgba(255,190,100,.2);--wash:rgba(255,190,100,.11);--theme:#f7b548;--good:#8fe3a8;--bad:#ff6a5a;--bg:#04060b;color-scheme:dark;font-size:17px}
*{box-sizing:border-box}[hidden]{display:none!important}
html{background:transparent}body{margin:0;color:var(--ink);font:400 1rem/1.45 Saira,"Segoe UI",sans-serif;font-stretch:88%;overflow-wrap:break-word}
#tool{display:flow-root;padding:4px 6px 14px 4px}
h2,h3,h4,p,ul,ol,dl,dd,figure,fieldset{margin:0;padding:0;border:0}ul,ol{padding-left:1.2em}h2{font-size:1.35rem;font-weight:500}h3{font-size:1.1rem;font-weight:500;color:var(--theme)}h4{font-size:1rem;font-weight:600}
small{color:var(--soft);font-size:.88rem}hr{border:0;border-top:1px solid var(--rule);margin:14px 0}
label{color:var(--soft)}
input,select,textarea,button{font:inherit;font-stretch:inherit;color:inherit}
input:not([type=checkbox],[type=radio],[type=range],[type=color],[type=button],[type=reset]),select,textarea{background:rgba(0,0,0,.35);border:0;border-bottom:1px solid var(--soft);padding:7px 10px;min-width:0;max-width:100%;font-variant-numeric:tabular-nums}
select option{background:#14110d;color:var(--ink)}
input[type=checkbox],input[type=radio],input[type=range],progress,meter{accent-color:var(--theme)}input[type=checkbox],input[type=radio]{width:1.15em;height:1.15em}
input::placeholder,textarea::placeholder{color:var(--soft);opacity:.7}
button,input[type=button],input[type=reset]{background:none;border:1px solid var(--rule);padding:7px 16px;cursor:pointer}
button:hover{background:var(--wash)}button:active{scale:.97}button.main{background:var(--theme);border-color:var(--theme);color:var(--bg);font-weight:600}button:disabled{opacity:.4;cursor:default}
button[aria-pressed=true]{border-color:var(--theme);color:var(--theme)}
:focus-visible{outline:2px solid var(--theme);outline-offset:2px}
table{width:100%;border-collapse:collapse}th{text-align:left;font-weight:400;color:var(--soft);font-size:.88rem}th,td{padding:6px 10px 6px 0;border-bottom:1px solid var(--rule)}td input{width:100%}
.row{display:flex;flex-wrap:wrap;gap:12px;align-items:center}.cols{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:16px 24px}.stack{display:grid;gap:12px}
.field{display:grid;gap:4px}.result{padding:14px 0}.big{font-size:3.4rem;line-height:1.05;font-weight:500;color:var(--theme);font-variant-numeric:tabular-nums}
.soft{color:var(--soft)}.good{color:var(--good)}.bad{color:var(--bad)}
canvas,svg{max-width:100%}svg:not([fill]){fill:none;stroke:currentColor}
@media (prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
"""

# Ours, before the tool's own script: what it may use, and what it may not.
FIRST = r"""(() => {
  "use strict";
  const up = window.parent, tell = up.postMessage.bind(up), said = document.getElementById("kept").textContent, most = %MOST%;
  const gone = ["fetch", "XMLHttpRequest", "WebSocket", "WebSocketStream", "WebTransport", "EventSource", "Worker", "SharedWorker", "RTCPeerConnection", "webkitRTCPeerConnection", "RTCDataChannel", "RTCIceTransport",
    "RTCDtlsTransport", "open", "alert", "confirm", "prompt", "print", "PresentationRequest", "PaymentRequest", "Notification", "BroadcastChannel", "navigation", "speechSynthesis", "webkitSpeechRecognition", "SpeechRecognition", "webkit", "postMessage"];
  for (const name of gone) try { Object.defineProperty(window, name, { value: undefined, writable: false, configurable: false }); } catch { }
  try { Navigator.prototype.sendBeacon = undefined; } catch { }
  // What has a page or an address of its own is taken out as soon as it is put in. (Another script wouldn't run: the policy knows only these.)
  const NOT = "iframe, frame, object, embed, portal, fencedframe, link, meta, base, form, a[href], area[href]";
  const make = Document.prototype.createElement, makeNS = Document.prototype.createElementNS, bad = /^(?:.*:)?(?:iframe|frame|object|embed|portal|fencedframe|link|meta|base|script|form)$/i;
  const only = (f) => function (...a) { if (a.some((x) => typeof x === "string" && bad.test(x))) throw new Error("that element can't be made"); return f.apply(this, a); };
  Document.prototype.createElement = only(make); Document.prototype.createElementNS = only(makeNS);
  new MutationObserver((all) => { for (const m of all) for (const n of m.addedNodes) if (n.nodeType === 1) { if (n.matches(NOT)) n.remove(); else n.querySelectorAll(NOT).forEach((x) => x.remove()); } }).observe(document, { childList: true, subtree: true });
  let kept = {};
  try { kept = JSON.parse(said) ?? {}; } catch { }
  Object.defineProperty(window, "jarvis", { value: Object.freeze({ kept, save(what) {
    const text = JSON.stringify(what);
    if (text === undefined || text.length > most) throw new Error("jarvis.save: that is too much to keep");
    tell({ save: text }, "*");
  } }) });
  let broke = 0;
  const wrong = (what) => { if (broke++ < 3) tell({ broke: String(what).slice(0, 300) }, "*"); };
  addEventListener("error", (e) => wrong(e.message + (e.lineno ? ` (line ${e.lineno})` : "")));
  addEventListener("unhandledrejection", (e) => wrong(e.reason && e.reason.message || e.reason));
  addEventListener("securitypolicyviolation", (e) => wrong(`not allowed: ${e.effectiveDirective}`));
  addEventListener("submit", (e) => e.preventDefault(), true);
  addEventListener("keydown", (e) => { if (e.key === "Escape" && !e.defaultPrevented) tell({ esc: true }, "*"); });
  addEventListener("message", (e) => {
    if (e.source !== up || !e.data || !e.data.look) return;
    e.stopImmediatePropagation();
    for (const [k, v] of Object.entries(e.data.look)) if (/^--[a-z]+$/.test(k)) document.documentElement.style.setProperty(k, v);
    document.documentElement.style.fontSize = `${Number(e.data.size) || 17}px`;
  });
  addEventListener("DOMContentLoaded", () => {
    const box = document.getElementById("tool");
    new ResizeObserver(() => tell({ tall: Math.ceil(box.getBoundingClientRect().height) }, "*")).observe(box);
  });
})();"""

# Ours, after it, only when it is tried out.
LAST = r"""(async () => {
  const up = window.parent, wait = (ms) => new Promise((r) => setTimeout(r, ms));
  let wrong = "";
  await wait(300);
  if (document.getElementById("kept").dataset.check === "yes") try { wrong = await check() || ""; } catch (e) { wrong = "check() stopped: " + (e && e.message || e); }
  await wait(700);
  const box = document.getElementById("tool");
  up.postMessage({ tried: { wrong: String(wrong).slice(0, 500), wide: Math.max(box.scrollWidth, document.documentElement.scrollWidth) - innerWidth, tall: box.offsetHeight, text: box.innerText.trim().length } }, "*");
})();"""


@lru_cache(1)
def _style() -> str:
    font = Path(__file__).resolve().parent / "hud" / "static" / "saira.woff2"
    return STYLE.replace("%FONT%", base64.b64encode(font.read_bytes()).decode())


FIRST = FIRST.replace("%MOST%", str(MOST_KEPT))


# In front of the tool's own script, on the same line so that errors keep theirs.
GUARD = "if(window.RTCPeerConnection)throw 0;"

# The page around it, which passes on what is said either way and lets nothing else be opened in there.
RELAY = """(() => {
  "use strict";
  const up = window.parent, box = document.querySelector("iframe");
  addEventListener("message", (e) => { if (e.source === box.contentWindow) up.postMessage(e.data, "*"); else if (e.source === up) box.contentWindow.postMessage(e.data, "*"); });
})();"""


def _print(script: str) -> str:
    return f"'sha256-{base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()}'"


def _policy(js: str, trying: bool = False) -> str:
    return ("default-src 'none'; script-src " + " ".join(_print(s) for s in ((FIRST, GUARD + js, LAST) if trying else (FIRST, GUARD + js))) +
            "; style-src 'unsafe-inline'; font-src data:; img-src data:; connect-src 'none'; frame-src 'none'; child-src 'none'; worker-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'")


def policy(js: str) -> str:
    """The header the page is served with. sandbox: even opened by itself, it is nobody's page."""
    return "sandbox allow-scripts; " + _policy(js).replace("script-src ", f"script-src {_print(RELAY)} ")  # what is inside has to pass this one too


def framed(parts: dict, kept: str = "") -> str:
    """The page the display opens: the tool's own in a frame that can't go anywhere."""
    return ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><style>:root{color-scheme:dark}html,body{height:100%;margin:0;background:transparent;overflow:hidden}iframe{display:block;width:100%;height:100%;border:0}</style></head>'
            f'<body><iframe sandbox="allow-scripts" referrerpolicy="no-referrer" title="The tool" srcdoc="{escape(page(parts, kept))}"></iframe><script>{RELAY}</script></body></html>')


# No address is looked up for it in advance either, and it gets none of the computer's senses.
HEADERS = {"X_DNS_Prefetch_Control": "off", "Referrer_Policy": "no-referrer",
           "Permissions_Policy": ", ".join(f"{x}=()" for x in "camera microphone geolocation display-capture clipboard-read clipboard-write usb serial hid midi payment publickey-credentials-get screen-wake-lock fullscreen".split())}


def page(parts: dict, kept: str = "", *, trying: bool = False, check: bool = False) -> str:
    """The whole page. kept: what was typed into it before, as JSON."""
    js = parts["js"]
    if re.search(r"</script|<!--", js, re.I) or re.search(r"</style", parts["css"], re.I):
        raise CantUse("a script or a style can't have the end of one in it")
    data = (kept or "{}").replace("<", "\\u003c")
    return (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="{_policy(js, trying)}"><meta name="viewport" content="width=device-width">'
            f"<style>{_style()}</style><style>{parts['css']}</style></head><body>"
            f'<script type="application/json" id="kept"{" data-check=yes" if check else ""}>{data}</script><script>{FIRST}</script><div id="tool">{parts["body"]}</div><script>{GUARD}{js}</script>{f"<script>{LAST}</script>" if trying else ""}</body></html>')


def where(parts: dict, wrong: str) -> str:
    """An error, with the line it is on counted from the start of the script, as whoever wrote that sees it."""
    before = page(parts).partition(f"<script>{GUARD}{parts['js']}")[0].count("\n")
    return re.sub(r"\(line (\d+)\)$", lambda m: f"(line {int(m[1]) - before} of the script)" if int(m[1]) > before else "", wrong).strip()


# ---------- trying it out ----------
_AROUND = """<!DOCTYPE html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'nonce-around' HASHES; img-src data:; font-src data:">
<iframe id="box" sandbox="allow-scripts" width="WIDTH" height="700"></iframe><script nonce="around">
window.got = { broke: [], saved: "", tried: null }, box = document.getElementById("box");
addEventListener("message", (e) => { if (e.source !== box.contentWindow || !e.data) return;
  if (e.data.broke) got.broke.push(e.data.broke); if (e.data.save) got.saved = e.data.save;
  if (e.data.tried) got.tried = e.data.tried; });
box.srcdoc = decodeURIComponent(escape(atob("PAGE")));
</script>"""


class NoBrowser(Exception):
    """There is no browser here to try it in, or it wouldn't start."""


_HIDDEN = ("--host-resolver-rules=MAP * ~NOTFOUND", "--disable-background-networking", "--disable-extensions", "--disable-gpu")
_TOLD = 'JSON.stringify(window.got && got.tried ? got : null)'


def _open_hidden(page, file: Path, around: str) -> dict | None:
    """What came of a page opened out of sight. None: it never got to the end."""
    from .own_chrome import ChromeError, PageError

    file.write_text(around, encoding="utf-8")
    until = time.monotonic() + TRY_SECONDS
    try:
        page.ws.settimeout(TRY_SECONDS)
        page.go(file.as_uri())
        while time.monotonic() < until:
            try:
                if got := json.loads(page.eval(_TOLD) or "null"):
                    return got
            except PageError:  # it is only just opening
                pass
            time.sleep(0.15)
    except (OSError, ChromeError) as e:
        raise NoBrowser(str(e)) from e
    except Exception as e:
        if type(e).__name__ != "WebSocketTimeoutException":
            raise
    return None


def try_out(parts: dict, kept: str = "", *, chrome: str | None = None, flags: tuple = ()) -> None:
    """Open it out of sight, have it check itself, and open it again with what it kept then, and with what the user has in it (kept).
    Raises CantUse, with what is wrong, or NoBrowser."""
    from .own_chrome import ChromeError, OwnChrome

    hashes = " ".join(_print(s) for s in (FIRST, GUARD + parts["js"], LAST))  # what is in the frame has to pass the policy around it too
    with tempfile.TemporaryDirectory(prefix="jarvis-tool-", ignore_cleanup_errors=True) as folder:
        browser = OwnChrome(Path(folder) / "chrome", chrome, (*_HIDDEN, *flags))  # one of its own, with nobody signed in to anything

        def go(had: str, check: bool = False) -> dict:
            inside = base64.b64encode(page(parts, had, trying=True, check=check).encode()).decode()
            got = _open_hidden(tab, Path(folder) / "try.html", _AROUND.replace("HASHES", hashes).replace("WIDTH", str(WIDTH)).replace("PAGE", inside))
            if got is None:
                raise CantUse("it hangs: something in it never ends")
            return got
        try:
            with browser.page() as tab:
                _tried(parts, go, kept)
        except (ChromeError, OSError) as e:
            raise NoBrowser(str(e)) from e


def _tried(parts: dict, go, kept: str):
    first = go("", check=True)
    if first["broke"]:
        raise CantUse(f"an error when it ran: {where(parts, first['broke'][0])}")
    tried = first["tried"]
    if tried["wrong"]:
        raise CantUse(f"check() found: {tried['wrong']}")
    if tried["tall"] < 40 or not tried["text"]:
        raise CantUse("nothing is to be seen in it")
    if tried["wide"] > 4:
        raise CantUse(f"it is {tried['wide']} pixels wider than the {WIDTH} it has")
    if first["saved"] and (again := go(first["saved"]))["broke"]:
        raise CantUse(f"an error when it was opened again with what it had saved itself: {where(parts, again['broke'][0])}")
    if kept and kept != "{}" and go(kept)["broke"]:  # what the user typed is in that error, perhaps, so it isn't passed on
        raise CantUse("an error when it was opened with what the version before had saved: it must cope with that")
