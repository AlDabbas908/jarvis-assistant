"""An iPhone decides where it is. The only input here is one of four labels, never a request to Jarvis."""
from __future__ import annotations

import hashlib
import json
import math
import os
import stat
import sys
import tempfile
from pathlib import Path

from .conversation import shown, unkept
from .hud import STATIC
from .phone_button import SHOWN_FOR, kind
from .places import WORDS

FILE = STATIC / "phone" / "jarvis-places.shortcut"
NAME = "/Tell%20Jarvis%20where%20I%20am.shortcut"
GAP = 600


def local_record(workspace: Path) -> Path:
    """Separate installations have separate records, outside the model and shared-memory folders."""
    root = Path.home() / {"win32": "AppData/Local", "darwin": "Library/Application Support"}.get(sys.platform, ".local/state")
    slot = hashlib.sha256(os.fsencode(workspace.absolute())).hexdigest()[:24]
    return root / "Jarvis" / "Places" / (slot + ".json")


def save_private(path: Path, data: dict):
    """Publish a complete, owner-only file without following a predictable .new link."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if path.parent.is_symlink() or path.parent.is_junction():
        raise OSError("Not an ordinary storage directory")
    out = tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False)
    try:
        with out:
            json.dump(data, out)
        os.replace(out.name, path)
    finally:
        Path(out.name).unlink(missing_ok=True)


class Places:
    def __init__(self, phone, path=None):
        self.phone = phone
        self.enabled = True
        self.legacy = phone.file.with_name(".jarvis_last_place.json")
        self.path = path or self.legacy
        self.last = None
        self._recent = {}  # interleaved repeats, in memory only
        self._asked = float("-inf")
        self._which = ""
        self.brain = None
        self.reminders = self.reactions = self.briefing = None
        self._load()

    def there(self) -> bool:
        if self.enabled:
            try:
                with FILE.open("rb") as f:
                    return f.read(4) == b"AEA1"  # never serve an unsigned binary plist
            except OSError:
                pass
        return False

    @property
    def ready(self):
        return self.there()

    def _load(self):
        try:
            path = self.path if self.path.exists() else self.legacy
            st = path.lstat()
            if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_size > 2048:
                return
            last = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(last, dict) or last.get("word") not in tuple(WORDS):
                return
            at = last.get("at")
            if type(at) not in (float, int) or not math.isfinite(at) or not 0 <= at <= 253402214400:
                return
            self.last = {"word": last["word"], "at": at}
            self._recent[last["word"]] = at
        except (OSError, ValueError, OverflowError):
            return

    def forget(self):
        with self.phone._lock:
            self.path.unlink(missing_ok=True)
            if self.legacy != self.path:
                self.legacy.unlink(missing_ok=True)
            self.last = None
            self._recent.clear()

    def new_key(self, mark):
        key = self.phone.button.new_key(mark, "place")
        if key:
            self._asked = float("-inf")
        return key

    def steps(self, word=""):
        if not self.there():
            return "Place alerts aren't available on this computer yet."
        if not any(p.get("name") == "iPhone" and not p.get("button") for p in self.phone.phones):
            return "Say connect my phone first, then set up my places."
        if word and any(word in p.get("places", []) for p in self.phone.phones if kind(p) == "place"):
            return ""
        self._asked, self._which = self.phone.clock(), word or "home"
        return "Open Jarvis on your iPhone for the steps and tap Try it."

    def missing(self, word):
        steps = self.steps(word)
        if not steps:
            return ""
        again = " Then ask me again." if self.there() else ""
        return f"I haven't seen “{word}” set up. {steps}{again}"

    def shown(self):
        return self._which if self.phone.clock() - self._asked < SHOWN_FOR else ""

    def confirm_cancel(self, question, remove):
        """An arrival, a schedule and a different screen can never answer this."""
        from .personality import normalize

        b = self.brain
        runner = b.actions
        page = getattr(b.away_speaker, "page_mark", "")
        def allowed():
            if not runner or b.on_schedule or b.perhaps_not_me or b.always_allow.standing_in or runner._locked():
                return False
            if not page:
                return not b._from_elsewhere()
            return (getattr(b.away_speaker, "page_mark", "") == page and
                    any(p["key"] == page and not p.get("button") for p in self.phone.phones))

        refusal = "Nothing cancelled. Please ask again with the computer unlocked."
        if not allowed():
            return refusal

        approved = False
        def check(text):
            nonlocal approved
            approved = runner.pending is pending and allowed() and normalize(text) in ("yes", "yes please")

        def go():
            nonlocal approved
            if not approved or not allowed():
                return refusal
            approved = False
            return remove()

        runner._ask(question, go, themselves=True)
        runner.bind_message()
        pending = runner.pending
        pending.adjust = check
        return question

    def receive(self, mark, sent):
        """Claim an event under the same lock as key replacement. Never feed the phone's input to a turn."""
        phone = self.phone
        with phone._lock:
            mine = next((p for p in phone.phones if p["key"] == mark and kind(p) == "place"), None)
            if not mine or not self.there():
                return {"error": "not connected"}, 401
            word = sent.get("place")
            if len(sent) != 1 or not isinstance(word, str) or word not in WORDS:
                return {"error": "unknown place"}, 400
            now = phone.clock()
            if word not in mine.setdefault("places", []):
                mine["places"] = sorted([*mine["places"], word])  # setup flags, never the order of visits
                mine["tried"] = True
                phone._save()
            if word == self._which:
                self._asked = float("-inf")
            self._recent = {k: at for k, at in self._recent.items() if 0 <= now - at < GAP}
            if word in self._recent:
                return {"ok": True, "repeat": True}, 200
            last = {"word": word, "at": now}
            try:
                save_private(self.path, last)
            except OSError:
                return {"error": "couldn't keep the event"}, 503
            self._recent[word] = now
            self.last = last

        # Calendar and school lookups can outlive the pairing. Never hold the phone
        # lock across them, or consume a reminder for a revoked shortcut.
        rules = self.reactions.place_rules(word) if self.reactions else []
        if rules:
            brief = unkept("I couldn't check your day." if word == "car" else "I couldn't check what's due.")
            if self.briefing:
                try:
                    brief = self.briefing.for_place(school=word == "school")
                except Exception:
                    pass  # the reminder can still be delivered

        with phone._lock:
            if not any(p is mine for p in phone.phones) or not self.there():
                return {"error": "not connected"}, 401
            lines = self.reminders.arrived(word) if self.reminders else []
            if rules and self.reactions.arrived(word, rules):
                if word == "car":
                    return phone.car.brief(brief, lines), 200
                lines.append(brief)
        return {"ok": True, **({"note": shown(" ".join(lines))} if lines else {})}, 200
