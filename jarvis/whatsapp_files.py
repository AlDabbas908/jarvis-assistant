"""Files in a WhatsApp chat: taking one that was sent there onto this computer, and sending one of the user's with a message.

On the real page (2026-12-29) a document is downloaded from its message's menu, whose arrow is only there with the mouse over the message.
Clicking the document itself does nothing. A file to send goes in through the paperclip and what it offers: dropped on the chat, as a
program can do it, WhatsApp doesn't take it, or Chrome stops. Chrome puts what comes in a folder of ours, and it is moved from there
under the name the chat shows.

What is assumed besides, tried against the stand-in page only:

* A document's bubble has a button to download it, or downloads when it is clicked itself, as for anyone using the page.
* A photo that has loaded is an <img> with an address in the page (blob:). One that hasn't has a button that fetches it.

Neither tells whoever sent it anything that opening the chat doesn't. Nothing saved is ever opened from here.
"""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import tempfile
import time
from pathlib import Path

from . import file_io
from .file_work import CantDo, publish
from . import arabic_names
from .own_chrome import ChromeError, PageError
from .whatsapp_audio import VOICE

SECONDS = 90       # for one file to come
STARTS = 12        # for it to begin
MAX_PHOTO = 30 * 1024 * 1024
MOST = 10          # files taken at once
LOOK_BACK = 120    # messages gone through to find one
JUST_NOW = 30      # of them, for "all" that was just sent
TOO_BIG = 100_000_000  # for one that is sent

_FIND = "const id = ID, bubble = [...document.querySelectorAll('#main [data-id]')].filter(e => e.dataset.id === id).pop();" + VOICE
# Where to click to have it downloaded: the button for it, or the document itself. Never the picture of a photo, which opens it.
_BUTTON = "(() => {" + _FIND + r"""
  if (!bubble) return null;
  const seen = e => { const b = e.getBoundingClientRect(); return b.width > 0 && b.height > 0; };
  const says = e => [e.title, e.getAttribute('aria-label'), e.dataset.icon, e.dataset.testid, e.matches('title') ? e.textContent : ''].join(' ');
  const all = ownParts(bubble, 'button, [role="button"], [title], [aria-label], [data-icon], [data-testid], svg title');
  let found = all.filter(e => /\bdownload\b/i.test(says(e))).map(e => e.closest('button, [role="button"]') || e.closest('svg') || e).find(e => bubble.contains(e) && seen(e));
  if (!found && DOCUMENT) found = all.filter(e => /document-thumb/.test(e.dataset.testid || '')).map(e => e.closest('[role="button"], button') || e).find(e => bubble.contains(e) && seen(e));
  if (!found) return null;
  found.scrollIntoView({block: 'center'});
  const b = found.getBoundingClientRect(), x = b.left + b.width / 2, y = b.top + b.height / 2, at = document.elementFromPoint(x, y);
  return {x, y, clear: !!at && (found.contains(at) || at.contains(found) && bubble.contains(at))}; })()"""
# The arrow that opens a message's menu, and Download in it: never another of its items, as they delete, report and forward.
_ARROW = "(() => {" + _FIND + r"""
  const all = bubble ? ownParts(bubble, '[data-testid="icon-down-context"], [data-icon*="down-context"], [aria-label^="Context menu" i]') : [];
  const e = all.find(e => e.getBoundingClientRect().width > 0); if (!e) return null;
  const b = e.getBoundingClientRect(), x = b.left + b.width / 2, y = b.top + b.height / 2, at = document.elementFromPoint(x, y);
  return {x, y, clear: !!at && (e.contains(at) || at.contains(e) && bubble.contains(at))}; })()"""
_MENU = "!!document.querySelector('[role=\"menu\"] [role=\"menuitem\"]')"
_ITEM = r"""(() => {
  const found = [...document.querySelectorAll('[role="menuitem"]')].filter(e => (e.getAttribute('aria-label') || e.innerText).trim().toLowerCase() === NAME);
  if (found.length !== 1) return null;
  const b = found[0].getBoundingClientRect(), x = b.left + b.width / 2, y = b.top + b.height / 2, at = document.elementFromPoint(x, y);
  return {x, y, clear: b.width > 0 && found[0].contains(at)}; })()"""
_PHOTO = "(async () => {" + _FIND + r"""
  if (!bubble) return null;
  const all = ownParts(bubble, 'img').filter(i => i.src.startsWith('blob:' + location.origin + '/') && i.naturalWidth >= 100);
  const best = all.sort((a, b) => b.naturalWidth * b.naturalHeight - a.naturalWidth * a.naturalHeight)[0];
  if (!best) return null;
  try {
    const b = await (await fetch(best.src, {signal: AbortSignal.timeout(8000)})).blob();
    if (b.size > LIMIT || !/^image\//.test(b.type)) return null;
    return await new Promise(done => { const r = new FileReader(); r.onload = () => done([b.type, r.result.split(',')[1]]); r.onerror = () => done(null); r.readAsDataURL(b); });
  } catch { return null; } })()"""
# What the bubble is made of, with none of its words, for the log when it couldn't be had.
_MADE_OF = "(() => {" + _FIND + r"""return bubble ? [...bubble.querySelectorAll('button, [role], [data-testid], [data-icon], img')].slice(0, 30)
  .map(e => e.tagName.toLowerCase() + ['role', 'data-testid', 'data-icon'].map(a => /^[\w-]{1,40}$/.test(e.getAttribute(a) || '') ? `[${a}=${e.getAttribute(a)}]` : '').join('')).join(' ') : 'gone'; })()"""


def _code(js: str, key: str, document: bool = False) -> str:
    return js.replace("const id = ID", f"const id = {json.dumps(key)}", 1).replace("DOCUMENT", json.dumps(document)).replace("LIMIT", str(MAX_PHOTO))


def _item(name: str) -> str:
    """The one item of an open menu that is called just this."""
    return _ITEM.replace("NAME", json.dumps(name), 1)


def _press(page, at: dict):
    for kind in ("mousePressed", "mouseReleased"):
        page.call("Input.dispatchMouseEvent", type=kind, x=at["x"], y=at["y"], button="left", clickCount=1)


def _still(page, js: str) -> dict | None:
    """Where that is, once it has stopped moving and nothing covers it."""
    was = None
    for _ in range(12):
        at = page.eval(js)
        if at and at == was and at["clear"]:
            return at
        was = at
        time.sleep(0.15)
    return None


_AS_MEDIA = {".jpg", ".jpeg", ".png", ".mp4", ".mov"}  # what plays or shows in the chat itself, as it did when dropped
_CLIP = """(() => { const e = document.querySelector('#main footer [aria-label="Attach"], #main [aria-label="Attach"]'); if (!e) return null;
  const b = e.getBoundingClientRect(), x = b.left + b.width / 2, y = b.top + b.height / 2, at = document.elementFromPoint(x, y);
  return {x, y, clear: b.width > 0 && !!at && (e.contains(at) || at.contains(e) && !!at.closest('footer'))}; })()"""


def attach(page, file) -> bool:
    """Choose this file for the open chat with the paperclip, which only puts up WhatsApp's preview of it. False if there is no paperclip."""
    clip = _still(page, _CLIP)
    if not clip:
        return False
    page.chooser = None
    page.call("Page.enable")
    page.call("Page.setInterceptFileChooserDialog", enabled=True)  # else a window to choose a file in
    try:
        _press(page, clip)
        item = _still(page, _item("photos & videos" if Path(file).suffix.lower() in _AS_MEDIA else "document"))
        if item:
            _press(page, item)
            until = time.time() + 5
            while page.chooser is None and time.time() < until:
                time.sleep(0.1)
                page.eval("0")  # what the page tells comes in with an answer
        if page.chooser is None:
            raise ChromeError("WhatsApp didn't let me choose the file, so nothing was sent.")
        page.call("DOM.setFileInputFiles", files=[os.fspath(file)], backendNodeId=page.chooser["backendNodeId"])
        return True
    finally:
        page.call("Page.setInterceptFileChooserDialog", enabled=False)
        page.call("Page.disable")


def _from_menu(page, key: str) -> bool:
    """Choose Download in the menu of a document's message. False if it has none."""
    over = _still(page, _code(_BUTTON, key, True))
    if not over or page.eval(_MENU):
        return False
    page.call("Input.dispatchMouseEvent", type="mouseMoved", x=over["x"], y=over["y"])
    arrow = _still(page, _code(_ARROW, key))
    if not arrow:
        return False
    page.call("Input.dispatchMouseEvent", type="mouseMoved", x=arrow["x"], y=arrow["y"])
    _press(page, arrow)
    at = _still(page, _item("download"))
    if at:
        _press(page, at)
    elif page.eval(_MENU):
        for kind in ("rawKeyDown", "keyUp"):
            page.call("Input.dispatchKeyEvent", type=kind, key="Escape", windowsVirtualKeyCode=27)
    return bool(at)


def _click(page, key: str, document: bool) -> bool:
    at = page.eval(_code(_BUTTON, key, document))
    if at and not at["clear"]:  # it was still moving into place
        time.sleep(0.4)
        at = page.eval(_code(_BUTTON, key, document))
    if not at or not at["clear"]:
        return False
    _press(page, at)
    return True


def _come(folder: Path) -> Path | None:
    """The file Chrome has put in this empty folder, once all of it is there."""
    began, was = time.time(), None
    while time.time() - began < SECONDS:
        there = list(folder.iterdir())
        if not there and time.time() - began > STARTS:
            return None
        done = [p for p in there if p.suffix not in (".crdownload", ".tmp")]
        now = done and len(there) == 1 and (done[0], done[0].stat().st_size)
        if now and now == was:
            return done[0]
        was = now
        time.sleep(0.3)
    return None


def _put(folder: Path, name: str) -> Path:
    from .actions.outlook import _file_name, _free

    folder.mkdir(parents=True, exist_ok=True)
    return _free(folder / _file_name(name))


def _photo(page, message: dict, folder: Path) -> Path | None:
    got = page.eval(_code(_PHOTO, message["id"]))
    if not got and _click(page, message["id"], False):
        until = time.time() + 20
        while not got and time.time() < until:
            time.sleep(0.4)
            got = page.eval(_code(_PHOTO, message["id"]))
    if not got:
        return None
    kind = {"image/png": ".png", "image/webp": ".webp", "image/gif": ".gif"}.get(got[0], ".jpg")
    path = _put(folder, f"Photo from {'you' if message['mine'] else message['who']}{kind}")
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        part = Path(tmp) / "photo"
        part.write_bytes(base64.b64decode(got[1], validate=True))
        publish(part, path)
    return path


def fetch(page, message: dict, folder: Path) -> Path | None:
    """Save what this message of the open chat holds in `folder`, never over another file. None if it couldn't be had."""
    try:
        if message.get("photo"):
            path = _photo(page, message, folder)
        else:
            with tempfile.TemporaryDirectory(prefix="jarvis-wa-", ignore_cleanup_errors=True) as inbox:
                page.call("Browser.setDownloadBehavior", behavior="allow", downloadPath=inbox)
                try:
                    came = _come(Path(inbox)) if _from_menu(page, message["id"]) or _click(page, message["id"], True) else None
                finally:
                    page.call("Browser.setDownloadBehavior", behavior="deny")
                path = None
                if came:
                    path = _put(folder, message["file"] if Path(message["file"]).suffix else came.name)
                    with tempfile.TemporaryDirectory(dir=folder) as tmp:
                        part = Path(tmp) / "document"
                        shutil.move(came, part)
                        publish(part, path)
        return path
    except OSError as e:
        if kind := file_io.reason(e):
            raise file_io.Problem(kind) from None
        return None
    except (PageError, ValueError, CantDo) as e:
        print(f"[whatsapp] a file couldn't be taken: {e.__class__.__name__}")
        return None


def is_photo(words: str) -> bool:
    return bool(re.fullmatch(r"(?:the |a |all |all the |last |latest |new )*(?:photos?|pictures?|images?|pics?)", words.strip(), re.I))


def is_all(words: str) -> bool:
    return bool(re.search(r"\ball\b|\bboth\b", words, re.I) or re.fullmatch(r"(?:the )?(?:files|documents|photos|pictures|images|pics)", words.strip(), re.I))


_NO_NAME = {"the", "a", "an", "my", "his", "her", "their", "all", "both", "file", "files", "document", "documents", "doc", "last", "latest", "newest", "new", "it", "that", "this", "one", "just", "sent"}


def choose(messages: list[dict], words: str) -> tuple[list[dict], bool]:
    """(the messages whose files are meant, oldest first; whether to stop looking further back). words: of the file's name, photo, all, or nothing for the
    newest. What the others sent comes before what the user did."""
    photos, every = is_photo(words), is_all(words)
    want = [] if photos else [w for w in re.findall(r"\w+", arabic_names.key(words)) if w not in _NO_NAME]
    there = [m for m in messages if (m.get("photo") if photos else m.get("file"))]
    if want:
        there = [m for m in there if all(w in arabic_names.key(m["file"]) for w in want)]
    if every and not want:
        recent = {m["id"] for m in messages[-JUST_NOW:]}
        found = [m for m in there if m["id"] in recent and not m["mine"]][-MOST:]
        return found or [m for m in there if not m["mine"]][-1:], bool(found) and len(messages) >= JUST_NOW or len(messages) >= LOOK_BACK
    theirs = [m for m in there if not m["mine"]]
    found = (theirs or (there if len(messages) >= LOOK_BACK or want else []))[-(MOST if every else 1):]
    return found, bool(theirs or want and there) or len(messages) >= LOOK_BACK


class PartlyGone(ChromeError):
    """Some of it has been sent, and the rest hasn't."""


def send_with(whatsapp, phone: str, name: str, text: str, files, still=None, *, direct="") -> str:
    """The files, one by one, and then the words, to a number or to the chat of that name. How far the last of it got, as WhatsApp.send
    says. Raises what that raises when nothing has gone, and PartlyGone when some of it has."""
    gone, sure = [], {"still": still} if still else {}  # still: whether the chat by that name is the right one
    if direct:
        sure["direct"] = direct
    for file in files:
        try:
            got = whatsapp.send_file(phone, file) if phone else whatsapp.send_file_to(name, file, **sure)
        except ChromeError as e:
            if not gone:
                raise
            raise PartlyGone(f"{' and '.join(gone)} went, but {Path(file).name} and what you wrote didn't.") from e
        if got in ("failed", ""):
            if gone or not got:
                raise PartlyGone(f"I can't tell whether {Path(file).name} went, so I stopped there. Have a look at the chat before I send any of it again.")
            return got
        gone.append(Path(file).name)
    try:
        got = whatsapp.send(phone, text) if phone else whatsapp.send_to(name, text, **sure)
    except ChromeError as e:
        if not gone:
            raise
        print(f"[whatsapp] the words after a file: {e}")
        raise PartlyGone(f"{' and '.join(gone)} went, but what you wrote with it didn't.") from e
    if gone and got in ("failed", ""):
        raise PartlyGone(f"{' and '.join(gone)} went, but {'WhatsApp could not send' if got else 'I cannot tell whether it sent'} what you wrote with it.")
    return got


def send_recording(whatsapp, person, folder: Path, data: bytes) -> str:
    """Chrome's trusted file drop needs a path. Create it only after yes and undo."""
    import io
    import secrets

    import av

    with av.open(io.BytesIO(data), format="ogg") as sound:
        seconds = sound.duration / av.time_base
    if seconds <= 0 or folder.is_symlink() or folder.is_junction() or any(folder.iterdir()):
        raise ChromeError("I couldn't prepare the recording.")
    path = folder / f"voice-{secrets.token_hex(8)}.ogg"
    with path.open("xb") as f:
        f.write(data)
    try:
        if person["phone"]:
            return whatsapp.send_file(person["phone"], path, recording=seconds)
        if chat := person.get("chat_id"):
            return whatsapp.send_file_to(person["whatsapp"], path, lambda r: r["id"] == chat, recording=seconds)
        return whatsapp.send_file_to(person["whatsapp"], path, recording=seconds)
    finally:
        path.unlink(missing_ok=True)
