"""Back yourself up. All choices and all password entry stay on this computer."""
from __future__ import annotations

import hashlib
import os
import re
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

import yaml

from .request_words import after_preface
from . import backup_data as data, backup_restore as restore, locked_backup as disk, version_fs as fs
from .actions.pc import ActionError
from .actions.runner import Action, Plan, tidy
from .backup_store import Trouble
from .conversation import unkept
from .hud.backup import screen
from .personality import normalize

_NAME = re.compile(r"Jarvis \d{8}-\d{6} [a-f0-9]{32}\.jarvis-backup")
_BACK = r"(?:back yourself up|back up yourself|make a backup of yourself)"
_HERE = "Please do that yourself at this computer, unlocked and with screen sharing off."
_CANCEL = "Cancelled. I've left it alone."
_FAILED = "I couldn't finish that backup operation. Check the window, the drive and the free space."
_SUNDAY = "It's Sunday. Make a locked backup now? You'll type the password on screen."
_WARNING = "Type a new password here. Don't say it aloud. I can't recover it if you forget it. " + disk.WEAK
_KEEP = " Keep three Sunday copies and delete the oldest after the next one checks out?"


def understand(text, recent=False):
    t = normalize(tidy(after_preface(text)))
    if re.fullmatch(_BACK + r"(?: (?:to|on|onto|in) (?:my |a |the )?(?:usb(?: stick| drive)?|synced folder|folder))?", t):
        return "save"
    if re.fullmatch(r"(?:put yourself back|restore yourself) from (?:the |my |a |that )?back ?up|restore yourself", t):
        return "restore"
    if re.fullmatch(_BACK + r" every sunday|every sunday " + _BACK, t) or recent and t == "do it every sunday":
        return "schedule"
    if re.fullmatch(r"stop (?:backing yourself up(?: every sunday)?|your sunday backups)", t):
        return "stop"


class SelfBackup:
    def __init__(self, brain, now=datetime.now):
        self.brain, self.now, self.screen = brain, now, screen
        self.enabled = (brain.cfg.raw.get("self_backup") or {}).get("enabled", True)
        self.path = fs.workspace(brain.cfg) / ".jarvis_self_backup.json"
        self._guard = threading.RLock()
        self._last, self._aside, self._offered = None, [], None
        self.weekly = self._load()

    def _load(self):
        try:
            d = disk.document(disk.read(self.path, 16384))
            fs.local(Path(d["folder"]))
            if (isinstance(d["last"], str) and type(d["disk"]) is list and len(d["disk"]) == 2
                    and isinstance(d["copies"], list) and len(d["copies"]) <= 3
                    and all(_NAME.fullmatch(c["name"]) and re.fullmatch("[a-f0-9]{64}", c["hash"]) for c in d["copies"])):
                return d
        except (KeyError, TypeError, ValueError, RecursionError, OSError, fs.Unsafe, Trouble):
            pass
        return None

    def _save(self, d):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with disk.staged(self.path, disk.encoded(d)) as part:
            os.replace(part, self.path)
        self.weekly = d

    def forget(self, *, undo=True):
        with self._guard:
            if self.path.parent.exists():
                fs.parents(self.path)
                self.path.unlink(missing_ok=True)
            self.weekly = self._last = None
            if undo:
                self._aside = []

    def here(self):
        b = self.brain
        if getattr(getattr(b, "guest", None), "on", False) or not b.actions or b.actions.last_moment.source not in ("", "voice", "typed"):
            return False
        return not (b.perhaps_not_me or b.backups._elsewhere() or b.actions._locked()
                    or b.screen_share and b.screen_share.on or b.show_off and b.show_off.covered)

    def _safe(self, work):
        if not self.here():
            return _HERE
        try:
            with self._guard:
                return work()
        except Trouble as e:
            return str(e)
        except (OSError, ValueError, TypeError, KeyError, ActionError, fs.Unsafe, RecursionError, yaml.YAMLError):
            return _FAILED

    def _ask(self, question, work):
        hands = self.brain.actions
        hands._ask(question, lambda: self._safe(work), themselves=True)
        hands.pending.adjust = lambda text: None if self.here() else _HERE
        return question

    def handle(self, text):
        b = self.brain
        if not b.actions:
            return None
        last = self._last
        recent = last and time.monotonic() < last[0] and b.deeds.turn <= last[1] + 1
        do = understand(text, recent)
        if not do or b.quizzing() or b.noting() or b.pipelines and (b.pipelines.match(text) or b.pipelines.teaching(text)):
            return None
        if not self.here():
            return _HERE
        if not self.enabled:
            return "Backing myself up is switched off in my settings."
        b.actions.trace = []
        b.actions.moved_on()
        if do == "restore":
            return self._safe(self._open)
        if do == "stop":
            if not self.weekly:
                return "I don't have a Sunday backup scheduled."
            return self._ask("Stop my Sunday backups? The copies stay where they are.", self._stop)
        return self._safe(lambda: self._place(do, last[2] if recent and do == "schedule" else None))

    def _stop(self):
        self.forget(undo=False)
        return "I've stopped my Sunday backups."

    def _place(self, do, place):
        if not place:
            folder = self.screen("folder")
            if not folder:
                return _CANCEL
            place = {"folder": folder, "disk": list(map(str, fs.folder_key(Path(folder)))), "copies": [], "last": ""}
        if do == "schedule":
            if self.weekly and self.weekly["folder"] == place["folder"] and self.weekly.get("disk") == place["disk"]:
                place = self.weekly
            return self._ask("Ask for a password here every Sunday to back myself up in that folder?" + _KEEP,
                             lambda: self._schedule(place))
        return self._ask("Write a locked backup in that folder? A synced folder may upload it. Type the password on screen after you say yes.",
                         lambda: self._write(place))

    def _schedule(self, place):
        self._folder(place)
        self._save(place)
        return "I'll ask here each Sunday. I'll keep the last three Sunday backups."

    @staticmethod
    def _folder(place):
        folder = Path(place["folder"])
        if list(map(str, fs.folder_key(folder))) != place["disk"]:
            raise Trouble("That's a different drive or folder. Choose the folder again.")
        return folder

    def offer(self):
        """Called by the existing backup worker. No unattended actions or passwords."""
        day, copies = self.now().date(), self.brain.backups
        place = self.weekly
        if not (self.enabled and place and day.weekday() == 6 and place["last"] != day.isoformat()
                and self._offered != day and copies.free() and self.here()):
            return
        question = _SUNDAY + (" This will delete the oldest Sunday copy once the new one checks out." if len(place["copies"]) == 3 else "")
        def ask():
            if self.here() and self.weekly is place:
                self._ask(question, lambda: self._write(place, weekly=True))
        if copies.offer(question, ask):
            self._offered = day

    def _write(self, place, weekly=False):
        folder = self._folder(place)
        values = self.screen("new", f"{_WARNING}\n\nDestination\n{folder}")
        if not values:
            return _CANCEL
        if len(values) != 2 or values[0] != values[1]:
            return "The passwords didn't match. No backup was made."
        if not disk.strong(values[0]):
            return disk.WEAK
        now = self.now()
        if not self.here() or weekly and self.weekly is not place:
            return _CANCEL
        saved = data.collect(self.brain, now)
        blob = disk.seal(saved, values[0])
        del values
        name = f"Jarvis {now:%Y%m%d-%H%M%S} {uuid.uuid4().hex}.jarvis-backup"
        digest = disk.write(self._folder(place) / name, blob)
        if weekly:
            copies = [*place["copies"], {"name": name, "hash": digest}]
            try:
                self._save(dict(place, copies=copies[-3:], last=now.date().isoformat()))
                if len(copies) > 3:
                    old = self._folder(place) / copies[0]["name"]
                    if hashlib.sha256(disk.read(old)).hexdigest() != copies[0]["hash"]:
                        raise Trouble("The old file changed.")
                    old.unlink()
            except (OSError, Trouble, fs.Unsafe):
                return "The backup is safe. I couldn't rotate the copies, so I've left the old ones alone."
        self._last = time.monotonic() + 120, self.brain.deeds.turn, place
        left = f" I left out {saved['skipped']} private or unsupported entries." if saved["skipped"] else ""
        return f"I've backed myself up in one locked file.{left}"

    def _open(self):
        path = self.screen("file")
        if not path:
            return _CANCEL
        blob = disk.read(Path(path))
        password = self.screen("unlock", "Type the backup password here. Don't say it aloud. I can't recover a forgotten password.")
        if not password or not self.here():
            return _CANCEL
        unlocked = disk.unlock(blob, password[0])
        del password, blob
        label, kinds = data.inspect(self.brain, unlocked)
        choices = {k: f"{data.LABEL[k]} ({len(rows)})" for k, rows in kinds.items()}
        selected = self.screen("choose", label + "\n\nUntick anything to leave out. Only restore files you trust.", choices)
        if not selected or not self.here():
            return _CANCEL
        changes = restore.plan(self.brain, {k: kinds[k] for k in selected})
        return self._confirm(changes)

    def _confirm(self, changes):
        if not changes:
            return "Everything selected is already here."
        parts = ", ".join(data.LABEL[c.kind] for c in changes)
        conflicts = [data.LABEL[c.kind] for c in changes if c.conflicts]
        warning = f" This replaces entries here that may be newer in {', '.join(conflicts)}." if conflicts else ""
        if self.brain.shared and self.brain.shared.on:
            warning += " Shared changes will also go to your other computer."
        if any(c.kind == "character" for c in changes):
            warning += " I'll keep the character's own words out of prompts and speech."
        question = self._ask(f"Put back {parts}?{warning} I'll keep what you have now for undo until you close me. Go ahead?",
                             lambda: self._restore(changes))
        self.brain.actions.pending.adjust = lambda text: self._narrow(text, changes)
        return question

    def _narrow(self, text, changes):
        """A qualified yes must never count as consent to the whole selection."""
        if not self.here():
            return _HERE
        m = re.fullmatch(r"(?:yes |yes but |but )?(skip|leave out|without|except|only|just) (?:the |my )?(.+)", normalize(tidy(text)))
        if not m:
            return None
        names = {data.LABEL[c.kind].lower(): {c.kind} for c in changes}
        names.update({"notes": {"notes", "my_notes"}, "reminders": {"reminders", "repeats"}, "pipelines": {"routines"}})
        wanted = names.get(m[2])
        if not wanted or not any(c.kind in wanted for c in changes):
            return "That isn't in this selection. Say cancel to choose again."
        smaller = [c for c in changes if (c.kind in wanted) == (m[1] in ("only", "just"))]
        if not smaller:
            self.brain.actions.moved_on()
            return _CANCEL
        return self._confirm(smaller)

    def _restore(self, changes):
        restore.apply(changes)
        self._aside = [c.reverse() for c in changes]
        b = self.brain
        b.deeds.did("restored my backup", {"do": "self_backup"}, kept=False, tag="self_backup")
        b.deeds._settled()   # one deed, not a second undo or log entry for each note
        if b.shared:
            b.shared.soon()
        settings = " Restart me to use the restored settings." if any(c.kind == "settings" for c in changes) else ""
        return 'Restored. Say “undo that” before closing me to go back.' + settings

    def undo(self):
        with self._guard:
            if not self.here() or not self._aside:
                raise ActionError("I can only undo this here, before I'm closed.")
            try:
                restore.apply(self._aside)
            except (OSError, Trouble, fs.Unsafe):
                raise ActionError("I couldn't safely undo that restore. Check for newer changes or a full disk.") from None
            self._aside = []
            if self.brain.shared:
                self.brain.shared.soon()
            return "You're back to how things were before the restore."

    def run_trick(self, p):
        """No implicit triggers or approval. Show the exact steps, then also ask as usual."""
        if not self.here():
            return _HERE
        hands = self.brain.actions
        try:
            checked = data.trick({"name": p.name, "triggers": p.triggers, "steps": p.steps})
        except (ValueError, KeyError, TypeError, data.pipeline_files.NotThis):
            return "I can't safely run this restored trick."
        words = []
        for s in checked.steps:
            if s["tool"] in data.ASK_AGAIN:
                words.append(" ".join([s["tool"].replace("_", " "), *(s[k] for k in ("target", "to", "text") if k in s)]))
            else:
                words.extend(data.pipeline_files.in_words([s]))

        def run():
            said = hands.run(Plan(actions=[Action.from_dict(s) for s in checked.steps], or_nothing=True))
            if hands.pending:
                hands.pending.themselves, hands.pending.allow = True, ""
                hands.pending.question = unkept(hands.pending.question)
            hands.trace = []
            return unkept(said)

        return self._ask(f'This restored trick would do the following. {unkept(". Then ".join(words))}. Run it?', run)
