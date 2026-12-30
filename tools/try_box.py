"""What WhatsApp's own message box makes of several lines, on the real page. Sends nothing: Enter is never pressed without Shift, and the box is emptied after.
python -I tools/try_box.py <checkout> <his chrome folder> <whose box to look at, nothing typed> <the user's own chat, to type in>"""
import json
import re
import sys
import time
from pathlib import Path
from types import SimpleNamespace

checkout, folder, look, own = sys.argv[1:5]
sys.path.insert(0, checkout)
from jarvis.chats import Chats  # noqa: E402
from jarvis.own_chrome import ChromeError, OwnChrome  # noqa: E402
from jarvis.whatsapp import FOCUS, STATE, WhatsApp  # noqa: E402

BOX = """(() => { const b = document.querySelector('#main footer [contenteditable="true"]'); return b ? [b.innerText, b.innerHTML.replace(/ (class|style)="[^"]*"/g, '')] : null; })()"""
CLEAR = """(() => { const b = document.querySelector('#main footer [contenteditable="true"]'); b.focus(); const r = document.createRange(); r.selectNodeContents(b); const s = getSelection(); s.removeAllRanges(); s.addRange(r); return true; })()"""
PASTE = """(text => { const b = document.querySelector('#main footer [contenteditable="true"]'); b.focus(); const d = new DataTransfer(); d.setData('text/plain', text);
  return b.dispatchEvent(new ClipboardEvent('paste', {clipboardData: d, bubbles: true, cancelable: true})); })"""
TEXTS = {"dashes": "Test:\n- one\n- two\n\nEnd", "stars": "Test:\n* one\n* two\nEnd", "numbers": "Test:\n1. one\n2. two\nEnd", "bold": "*Test*\n*one:* two _three_\n\nEnd", "quote": "Test\n> one\nEnd",
         "dots": "Test:\n\u2022 one\n\u2022 two\nEnd", "first": "- one\n- two"}
mask = lambda s: re.sub(r"\d", "9", re.sub(r"[^\W\d_]", "x", s))
chrome = OwnChrome(Path(folder))
w = WhatsApp(chrome)
chats = Chats(SimpleNamespace(whatsapp=w, runner=SimpleNamespace(display=None, user="x"), contacts=SimpleNamespace(find=lambda n: []), right=SimpleNamespace(has=lambda *a: False)))


def row(who):
    found = [r for r in chats.find(who, "voice")[0] if not r["group"]]
    print(len(found), "chats fit")
    return found[0] if len(found) == 1 else None


def empty(page, ways):
    for way in range(4):
        if not page.eval(STATE)["flat"]:
            break
        page.eval(CLEAR)
        time.sleep(0.2)
        w._key(page, "Backspace", 8)
        time.sleep(0.4)
    else:
        way = 4
    now = page.eval(BOX)
    print(f"  {ways} emptied after {way} presses:", json.dumps(now[0]), now[1][:200], flush=True)
    return not page.eval(STATE)["flat"]


try:
    if r := row(look):
        with w._list_page() as page:
            w._search(page, r["name"])
            w._open(page, r["name"], r["id"], False, reading=True)
            time.sleep(1.5)
            now = page.eval(BOX)
            print("left in the box:", len(now[0]), json.dumps(mask(now[0])), "\n  html:", re.sub(r">([^<]+)<", lambda m: f">{mask(m[1])}<", now[1])[:3000], flush=True)
    if own != "-" and (r := row(own)):
        with w._list_page() as page:
            w._search(page, r["name"])
            w._open(page, r["name"], r["id"], False, reading=True)
            time.sleep(1.5)
            if page.eval(STATE)["flat"]:
                sys.exit("something is written there already: nothing typed")
            print("the open chat is the user's own:", page.eval("/message yourself|\\(you\\)/i.test((document.querySelector('#main header') || {}).innerText || '')"))
            if not page.eval("/message yourself|\\(you\\)/i.test((document.querySelector('#main header') || {}).innerText || '')"):
                sys.exit("not the user's own chat: nothing typed")
            for name, text in TEXTS.items():
                for how in ("typed", "pasted"):
                    page.eval(FOCUS)
                    w._type(page, text) if how == "typed" else page.eval(f"{PASTE}({json.dumps(text)})")
                    time.sleep(0.6)
                    now = page.eval(BOX)
                    print(name, how, json.dumps(now[0]), "\n   ", now[1][:900], flush=True)
                    if not empty(page, how):
                        sys.exit("could not empty it")
except ChromeError as e:
    print("failed:", type(e).__name__, e)
finally:
    chrome.let_go()
