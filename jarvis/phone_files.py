"""An offer on just one paired page. The id is for looking it up, never for getting in."""
from __future__ import annotations

import os
import re
import secrets
import stat
import unicodedata
from pathlib import Path
from urllib.parse import quote

from . import file_io
from .conversation import unkept
from .halfway import changed_mind
from .request_words import after_preface
from .files import ANSWER_SECONDS, OPENABLE, SHOWN, _NO, _NTH, _PICK, parse, words_in
from .other_computer import safe_name
from .secrets_out import without_secrets

DAY = 86400
MAX_TEXT = 32 * 1024 * 1024
GONE = "That file changed or is gone, so select it again."
_SEND = re.compile(r"(?:(?:please|can you|could you|would you) )*(?:send|put|copy) (.+?) (?:to|on|onto) my (?:i ?phone|phone|mobile)(?: please)?")
_GET = re.compile(r"(?:please )?(?:get|fetch|bring) me ((?:my|the) .+?)(?: please)?")
_OTHER = re.compile(r"\b(?:alerts?|reminders?|notifications?|messages?|emails?|calls?|whatsapp|calendar|schedule|weather|news|timers?|alarms?)\b")
_PRIVATE = re.compile(r"password|passwd|passcode|passphrase|signin|login|credential|secret|cookie|keychain|privatekey|apikey|token|recoverycode|backupcode|vaultkey|workspace|bitwarden|lastpass|keepass|browserdata|userdata|appdata|oauth|session|2fa|totp|authenticator|keyring|idrsa")


def private(name):
    plain = unicodedata.normalize("NFKC", name).casefold()
    return name.startswith(".") or _PRIVATE.search(re.sub(r"[\W_]", "", plain)) or without_secrets(name) != name


def stamp(st):
    # Windows gives stat and fstat different meanings for ctime on some Python versions.
    changed = st.st_birthtime_ns if os.name == "nt" and hasattr(st, "st_birthtime_ns") else st.st_ctime_ns
    return [st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, changed]


def sensitive_text(path, also=()):
    # A password export may have an innocent name. Check plain text without keeping it in memory.
    if path.suffix.lower() not in (".txt", ".md", ".csv", ".tsv", ".rtf", ".html", ".htm", ".key", *also):
        return False
    with path.open("rb") as f:
        tail = ""
        remaining = MAX_TEXT
        while chunk := f.read(65536):
            remaining -= len(chunk)
            if remaining < 0:
                return True  # cannot rule out a credential export within the scan budget
            text = tail + chunk.replace(b"\x00", b"").decode("utf-8", "ignore")
            if re.search(r"pass[ _-]?(?:word|phrase|code)|-----BEGIN [\w ]*PRIVATE KEY|(?:sign|log)[ _-]?in\s*[:,=]", text, re.I) or without_secrets(text) != text:
                return True
            tail = text[-256:]
    return False


def allowed(path, workspace, *, inspect=True):
    """Before naming a match, and again when opening it. No alias into a private folder."""
    if path.suffix[1:].lower() not in OPENABLE or any(private(part) for part in path.parts):
        return None
    try:
        real = path.resolve(strict=True)
        if real != path or real.is_relative_to(workspace.resolve()) or any(private(part) for part in real.parts):
            return None
        st = path.lstat()
        if stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and not getattr(st, "st_file_attributes", 0) & 0x406:
            if inspect:
                file_io.ready(path, wait=0)  # never fetch a placeholder during a private match scan
                if sensitive_text(path):
                    return None
            return stamp(st)
    except (OSError, RuntimeError):
        pass


def portion(header, size):
    if header is None:
        return 0, size
    m = re.fullmatch(r"bytes=(\d{0,19})-(\d{0,19})", header.strip(), re.ASCII)
    if not m or not any(m.groups()):
        raise ValueError
    first = int(m[1]) if m[1] else max(0, size - int(m[2]))
    end = min(size, int(m[2]) + 1) if m[1] and m[2] else size
    if first >= end:
        raise ValueError
    return first, end


class PhoneFiles:
    def __init__(self, phone):
        self.phone = phone
        self.choices = None

    def _device(self, mark):
        from .phone import is_pad

        return next((p for p in reversed(self.phone.phones) if not p.get("button")
                     and (p["key"] == mark if mark else not is_pad(p))), None)

    def _live(self, mark):
        device = self._device(mark) if mark else None
        return [f for f in (device or {}).get("files", []) if f["until"] > self.phone.clock()]

    def cards(self, mark):
        with self.phone._lock:
            return [{"id": f["id"], "name": f["name"], "size": f["stamp"][2]} for f in self._live(mark)]

    def handle(self, brain, text):
        source = getattr(brain.away_speaker, "page_mark", "")
        if brain.on_schedule or brain.away_speaker and not source:
            return None
        t = text.lower().strip(" .?!")
        before, self.choices = self.choices, None
        if before and before[0] == source and before[1] > self.phone.clock():
            _, _, mark, found = before
            if _NO.fullmatch(t):
                return "Nothing sent."
            if pick := _PICK.fullmatch(t):
                i = _NTH[pick["nth"]]
                i = 0 if i == "new" else -1 if i == "old" else i
                if i < len(found):
                    return self._ask(brain, source, mark, found[i])
                self.choices = before
                return "Which one of those files?"
            words = set(words_in(t)) - {"the", "one", "with", "in"}
            matches = [item for item in found if words and words <= set(words_in(item["name"]))]
            if len(matches) == 1:
                return self._ask(brain, source, mark, matches[0])
        t = after_preface(t)
        sent = _SEND.fullmatch(t)
        match = sent or (source and _GET.fullmatch(t))
        if not match or _OTHER.search(match[1]):
            return None
        # One unambiguous file per offer. Don't let a fuzzy match choose
        # between alternatives or salvage the first half of a correction.
        if changed_mind(t) or re.search(r"\b(?:and|or|instead|except|not)\b", match[1]):
            return None
        files = brain.files
        if not files:
            return "I can't look for files on this computer."
        want = parse(match[1], files.now(), told=True)
        if not sent and not (want and (want.kind or want.ext or want.soft or re.search(r"\b(?:ia|ee|essay|paper|report|draft|notes)\b", match[1]))):
            return None
        brain.actions.moved_on()
        if not (device := self._device(source)):
            return "Connect your phone first."
        if not want or want.kind == "folder" or private(match[1]):
            return "I can't offer that file."
        want.sure = True
        found = []
        for f in files.matching(want):
            path = Path(f.path)
            if not f.folder and (saved := allowed(path, self.phone.file.parent)):
                found.append({"path": str(path), "name": safe_name(path.name), "stamp": saved})
                if want.latest or len(found) == SHOWN:
                    break
        if not found:
            return "I couldn't find a file I can offer."
        if len(found) > 1:
            self.choices = source, self.phone.clock() + ANSWER_SECONDS, device["key"], found
            return "Which one? " + ". ".join(f"{i}. {unkept(f['name'])} ({f['stamp'][2]:,} bytes)" for i, f in enumerate(found, 1))
        return self._ask(brain, source, device["key"], found[0])

    def _ask(self, brain, source, mark, item):
        phone = self.phone
        device = self._device(mark)
        if not device:
            return "That phone was disconnected."
        where = "this page" if source else f"your most recently used phone ({device['name']})"

        def send():
            if source != getattr(brain.away_speaker, "page_mark", "") or brain.on_schedule or brain.away_speaker and not source:
                return "Ask again from the same place. Nothing sent."
            if allowed(Path(item["path"]), phone.file.parent) != item["stamp"]:
                return GONE
            with phone._lock:
                if not (there := self._device(mark)):
                    return "That phone was disconnected."
                old = self._live(mark)
                offer = dict(item, id=secrets.token_urlsafe(24), until=phone.clock() + DAY)
                there["files"] = [*old, offer]
                try:
                    phone._save()
                except OSError:
                    there["files"] = old
                    return "I couldn't put that on your phone."
            from .deed_changes import offered
            offered(brain, offer)
            phone.stir()
            return "It's on your phone page for 24 hours. Tap Save or share."

        question = brain.actions._ask(f"Send {unkept(item['name'])} ({item['stamp'][2]:,} bytes) to {where} for 24 hours?",
                                  send, about="a file for your phone", sending=True, themselves=True)
        brain.actions.pending.phone_file = True
        brain.actions.bind_message()
        return question

    def stream(self, handler, mark, token):
        with self.phone._lock:
            item = next((f for f in self._live(mark) if f["id"] == token), None)
        missing = lambda: handler._json({"error": GONE}, 404)
        if not item:
            return missing()
        path = Path(item["path"])
        if allowed(path, self.phone.file.parent, inspect=False) != item["stamp"]:
            return missing()
        try:
            opened = path.open("rb")
        except OSError:
            return missing()
        with opened as f:
            if stamp(os.fstat(f.fileno())) != item["stamp"] or not handler._known():
                return missing()
            size = item["stamp"][2]
            header = handler.headers.get("Range")
            try:
                first, end = portion(header, size)
            except ValueError:
                return handler._head(416, "", 0, {"Content-Range": f"bytes */{size}"})
            more = {"Accept-Ranges": "bytes", "Content-Disposition": "attachment; filename*=UTF-8''" + quote(item["name"], safe="")}
            if header:
                more["Content-Range"] = f"bytes {first}-{end-1}/{size}"
            handler._head(206 if header else 200, "application/octet-stream", end - first, more)
            try:
                f.seek(first)
                while first < end and handler._known() and item["until"] > self.phone.clock():
                    chunk = f.read(min(65536, end - first))
                    if not chunk or stamp(os.fstat(f.fileno())) != item["stamp"]:
                        break
                    handler.wfile.write(chunk)
                    first += len(chunk)
            except OSError:
                pass  # the phone hung up
