"""Files in a WhatsApp chat: taking one that was sent there onto this computer, and sending one of the user's with a message.

What is assumed of WhatsApp Web, tried against the stand-in page only:

* A document's bubble has a button to download it, or downloads when it is clicked itself, as for anyone using the page. Chrome puts
  what comes in a folder of ours, and it is moved from there under the name the chat shows.
* A photo that has loaded is an <img> with an address in the page (blob:). One that hasn't has a button that fetches it.

Neither tells whoever sent it anything that opening the chat doesn't. Nothing saved is ever opened from here.
"""
from __future__ import annotations

import base64
import json
import re
import shutil
import tempfile
import time
from pathlib import Path

from .file_work import CantDo, publish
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


def _click(page, key: str, document: bool) -> bool:
    at = page.eval(_code(_BUTTON, key, document))
    if at and not at["clear"]:  # it was still moving into place
        time.sleep(0.4)
        at = page.eval(_code(_BUTTON, key, document))
    if not at or not at["clear"]:
        return False
    for kind in ("mousePressed", "mouseReleased"):
        page.call("Input.dispatchMouseEvent", type=kind, x=at["x"], y=at["y"], button="left", clickCount=1)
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
                    came = _come(Path(inbox)) if _click(page, message["id"], True) else None
                finally:
                    page.call("Browser.setDownloadBehavior", behavior="deny")
                path = None
                if came:
                    path = _put(folder, message["file"] if Path(message["file"]).suffix else came.name)
                    with tempfile.TemporaryDirectory(dir=folder) as tmp:
                        part = Path(tmp) / "document"
                        shutil.move(came, part)
                        publish(part, path)
        if path is None:
            print(f"[whatsapp] a file couldn't be taken. Its message: {page.eval(_code(_MADE_OF, message['id']))}")
        return path
    except (PageError, OSError, ValueError, CantDo) as e:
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
    want = [] if photos else [w for w in re.findall(r"\w+", words.lower()) if w not in _NO_NAME]
    there = [m for m in messages if (m.get("photo") if photos else m.get("file"))]
    if want:
        there = [m for m in there if all(w in m["file"].lower() for w in want)]
    if every and not want:
        recent = {m["id"] for m in messages[-JUST_NOW:]}
        found = [m for m in there if m["id"] in recent and not m["mine"]][-MOST:]
        return found or [m for m in there if not m["mine"]][-1:], bool(found) and len(messages) >= JUST_NOW or len(messages) >= LOOK_BACK
    theirs = [m for m in there if not m["mine"]]
    found = (theirs or (there if len(messages) >= LOOK_BACK or want else []))[-(MOST if every else 1):]
    return found, bool(theirs or want and there) or len(messages) >= LOOK_BACK


class PartlyGone(ChromeError):
    """Some of it has been sent, and the rest hasn't."""


def send_with(whatsapp, phone: str, name: str, text: str, files, still=None) -> str:
    """The files, one by one, and then the words, to a number or to the chat of that name. How far the last of it got, as WhatsApp.send
    says. Raises what that raises when nothing has gone, and PartlyGone when some of it has."""
    gone, sure = [], {"still": still} if still else {}  # still: whether the chat by that name is the right one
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
        return whatsapp.send_file_to(person["whatsapp"], path, recording=seconds)
    finally:
        path.unlink(missing_ok=True)
