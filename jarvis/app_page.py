"""A little tool as one file that opens without him: what an app of the user's own shows (gadget_apps.py), and what a friend is sent.

It is a web page that holds all it needs, and it runs in the same box as on his display (gadget_page.py), as nobody can say what is in code a
model wrote. The box comes along inside the file, so it is there in any browser, whoever opens it:

- The tool's own page is the one gadget_page.page makes, word for word, in a sealed frame. The page around it is ours, and its policy lets
  nothing be loaded, nothing be sent, and only the scripts known by their fingerprints run.
- All that comes out of the frame is how tall it is, that it went wrong, and what was typed, which AROUND keeps in this browser. Nothing else is listened to.
  LEFT: in a friend's ordinary browser all pages opened from the disk share one place to keep things, so another could read it. The page says so (SHARED).
- What was typed so far is never in a file that is sent (body leaves it out).

A file or a message from a friend is not opened as it is by Jarvis. checked() takes only the name and the three parts of the tool out of it, reads
them through as he does with a model's, and the page is made here afresh. So nothing around the tool in a file from somebody else counts.
"""
from __future__ import annotations

import base64
import json
import re
import zlib
from html import escape

from .gadget_page import MOST, MOST_KEPT, CantUse, _policy, _print, page, read

MARK = "<!-- jarvis-app 1 -->"      # near the start of the file, so that one is known without reading all of it
LARGEST = 3_000_000                 # bytes of such a file
_KEPT = '<script type="application/json" id="kept">'
_DATA = re.compile(r'<script type="application/json" id="jarvis-app">(.*?)</script>', re.S)
_ID = re.compile(r"[0-9a-f]{12}")

STYLE = """:root{color-scheme:dark}*{box-sizing:border-box}html{background:#04060b}
body{margin:0 auto;max-width:1140px;padding:22px 24px 18px;color:#f6ecdc;font:400 17px/1.45 Saira,"Segoe UI",system-ui,sans-serif;font-stretch:88%}
header{display:flex;align-items:center;gap:12px;margin:0 0 18px}header img{width:34px;height:34px}h1{margin:0;font-size:1.35rem;font-weight:500;overflow-wrap:anywhere}
iframe{display:block;width:100%;height:420px;border:0;background:none;color-scheme:dark}
footer{margin-top:18px;color:#b3a48c;font-size:.88rem}footer[data-wrong]{color:#ff9a8a}
"""

AROUND = r"""(() => {
  "use strict";
  const read = (id) => JSON.parse(document.getElementById(id).textContent), box = document.querySelector("iframe"), foot = document.querySelector("footer");
  const app = read("jarvis-app"), inside = read("inside"), most = %MOST%, at = `jarvis app ${app.id}`;
  const mac = window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.keep;  // the app on a Mac keeps it itself
  const fine = (text) => { if (typeof text !== "string" || text.length > most) return false; try { JSON.parse(text); return true; } catch { return false; } };
  const wrong = (what) => { foot.dataset.wrong = "yes"; foot.textContent = what; };
  let kept = fine(app.kept) ? app.kept : "{}", next = null, timer = 0, since = 0;
  try { const had = mac ? window.jarvisKept : localStorage.getItem(at); if (fine(had)) kept = had; } catch { }
  function keep() {
    clearTimeout(timer);
    if (next === null) return;
    const text = next;
    next = null;
    try { if (mac) mac.postMessage(text); else localStorage.setItem(at, text); } catch { wrong("This browser doesn't let it keep what you type, so it will be gone when you close it."); }
  }
  addEventListener("pagehide", keep);
  addEventListener("message", (e) => {
    if (e.source !== box.contentWindow || !e.data || typeof e.data !== "object") return;
    const { save, broke, tall } = e.data;
    if (typeof tall === "number" && tall >= 0) box.style.height = `${Math.min(6000, Math.max(60, Math.ceil(tall)))}px`;
    if (fine(save)) {
      if (next === null) since = Date.now();
      next = save;
      clearTimeout(timer);
      if (mac) keep(); else timer = setTimeout(keep, Date.now() - since > 2000 ? 0 : 300);
    }
    if (typeof broke === "string") wrong("Something in it went wrong. If you made it with Jarvis, open it there and say: it's broken.");
  });
  const font = /@font-face\{[^}]*\}/.exec(inside), style = document.createElement("style");
  if (font) { style.textContent = font[0]; document.head.append(style); }
  box.srcdoc = inside.replace(app.mark, () => app.mark + kept.replace(/</g, "\\u003c") + " ");
})();""".replace("%MOST%", str(MOST_KEPT))


OWN = "It keeps what you type on this computer."
# A browser has one place for all pages opened from the disk, so there another such page could read it.
SHARED = "It keeps what you type in this browser, where other pages saved on this computer could read it."


def _json(x) -> str:
    """As it can stand in a page without ending the script it is in."""
    return json.dumps(x, ensure_ascii=False).replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def standalone(name: str, parts: dict, id: str, icon: bytes, kept: str = "", own: bool = False) -> str:
    """The whole file. icon: a small PNG. own: it opens in a window of its own (gadget_apps.py), so only it can get at what is typed. kept: what was
    typed into it so far, only for the user's own computer."""
    inside = page(parts, " ")   # with room for what was typed, which AROUND puts in
    if not _ID.fullmatch(id):
        raise ValueError(id)
    # The first is ours: all that comes before it is the style, and there is no tag in that.
    inside = inside.replace(_KEPT + " ", _KEPT, 1)
    picture = "data:image/png;base64," + base64.b64encode(icon).decode()
    policy = _policy(parts["js"]).replace("script-src ", f"script-src {_print(AROUND)} ")  # what is in the frame has to pass this one too
    app = {"jarvis_app": 1, "id": id, "name": name, "mark": _KEPT, "kept": kept, "parts": {k: parts[k] for k in MOST}}
    return (f'<!DOCTYPE html>{MARK}<html lang="en"><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="{policy}"><meta name="referrer" content="no-referrer"><meta http-equiv="x-dns-prefetch-control" content="off">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(name)}</title><link rel="icon" type="image/png" href="{picture}"><style>{STYLE}</style></head>'
            f'<body><header><img src="{picture}" alt=""><h1>{escape(name)}</h1></header><main><iframe sandbox="allow-scripts" allow="{_NO_SENSES}" referrerpolicy="no-referrer" title="{escape(name)}"></iframe></main>'
            f"<footer>{OWN if own else SHARED} It can't open your files or anything on the internet. Made with Jarvis.</footer>"
            f'<script type="application/json" id="jarvis-app">{_json(app)}</script><script type="application/json" id="inside">{_json(inside)}</script><script>{AROUND}</script></body></html>')


_NO_SENSES = "; ".join(f"{x} 'none'" for x in "camera microphone geolocation display-capture clipboard-read clipboard-write usb serial hid midi payment publickey-credentials-get screen-wake-lock fullscreen gamepad autoplay".split())


# ---------- to and from a friend ----------
class NotAnApp(ValueError):
    """Why one from somebody else won't be taken, to be said."""


def body(name: str, parts: dict) -> dict:
    """The tool as a message to a friend's Jarvis. Packed, as a message holds little."""
    return {"jarvis_app": 1, "name": name, "packed": base64.b64encode(zlib.compress(json.dumps({k: parts[k] for k in MOST}, ensure_ascii=False).encode(), 9)).decode()}


def of_file(text: str) -> dict:
    """What is in a file, as checked() takes it."""
    if MARK not in text[:200] or not (m := _DATA.search(text)):
        raise NotAnApp("it isn't an app that a Jarvis made")
    try:
        return json.loads(m[1])
    except (ValueError, RecursionError):
        raise NotAnApp("I can't read it") from None


def checked(d) -> tuple[str, dict]:
    """(its name, its parts) of one from anybody at all, or NotAnApp."""
    from .tricks import _SENTENCE

    if not isinstance(d, dict) or d.get("jarvis_app") != 1:
        raise NotAnApp("it isn't an app, or it's from a newer version of me")
    name = " ".join(d["name"].split()) if isinstance(d.get("name"), str) else ""
    # A name is all of a stranger's words that he says, so it has to be one. (Their code goes to a model when the user has it changed: gadgets.py, THEIRS.)
    if not re.fullmatch(r"[^\W_][\w '&%+-]{1,39}", name) or len(name.split()) > 6 or _SENTENCE.search(name):
        raise NotAnApp("what it's called isn't a name")
    parts = d.get("parts")
    if "packed" in d:
        try:
            z = zlib.decompressobj()
            raw = z.decompress(base64.b64decode(str(d["packed"]), validate=True), 4 * sum(MOST.values()))
            if not z.eof:
                raise ValueError("it is longer than one can be")
            parts = json.loads(raw)
        except (ValueError, zlib.error, RecursionError):
            raise NotAnApp("I can't read it") from None
    if not isinstance(parts, dict):
        raise NotAnApp("I can't read it")
    try:
        parts = read(parts)
        page(parts)
    except (CantUse, RecursionError) as e:
        raise NotAnApp("there's something in it that has no place in an app") from e
    return name[:1].upper() + name[1:], parts
