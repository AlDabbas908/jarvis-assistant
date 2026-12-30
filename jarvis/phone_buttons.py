"""The user's own phrases on paired pages. No shortcut keys or actions of their own."""
from __future__ import annotations

import json
import re
import secrets
from contextvars import ContextVar
from textwrap import shorten

from .request_words import after_preface
from .actions.yes_no import HANDING_IN, confirm_reply
from .conversation import unkept
from .phone_outbox import valid_id
from .phone_places import save_private

MAX = 8
# Only set by the paired page worker, never by a model or by a shortcut.
pressed = ContextVar("pressed", default="")
removing = ContextVar("removing", default="")

# Unquoted speech must be a request, not "put my physics IA on my phone".
_PUT = re.compile(r"""(?:please )?put (?:["'“‘](.+)["'”’]|((?:lock|unlock|open|close|shut down|turn|play|pause|stop|start|show|tell|read|check|what|how|when|where|send|call|set|remind)\b.+)) (?:as a button )?on my (?:i?phone|ipad)(?: called (.+))?""", re.I)
_ADD = re.compile(r"(?:add|make)(?: me)? a (?:phone button|button on my (?:i?phone|ipad)) (?:for|to) (.+)", re.I)
_OFF = re.compile(r"take (?:that|this|the last) (?:phone )?button off|(?:remove|delete) (?:that|this|the last) phone button", re.I)
_NAMED = re.compile(r"(remove|delete|move) (?:the |my )?phone button (?:called )?(.+?)(?: to (?:position )?([1-8]))?", re.I)
_ROUTINE = re.compile(r"what time is it|what day is it|what(?:'s| is) (?:the |my )?(?:weather|date|time|schedule)(?: today)?|lock my (?:pc|computer)|open spotify|pause the music", re.I)


def clean(value, maximum):
    if not isinstance(value, str) or not value.isprintable():
        return ""
    return value.strip() if len(value.strip()) <= maximum else ""


def request(text):
    return bool(text and not any(confirm_reply(text, sending, asked) in ("yes", "no")
                                 for sending, asked in ((True, HANDING_IN), (True, ""), (False, ""))))


class Buttons:
    def __init__(self, phone):
        self.phone = phone
        self.deeds = None
        self.file = phone.file.with_name(".jarvis_phone_buttons.json")
        self.enabled = True
        self.items = []
        self.suggested = False
        self.counts, self.last, self.taps = {}, {}, {}
        self.revision = secrets.token_hex(8)
        try:
            if self.file.is_symlink() or self.file.stat().st_size > 32000:
                return
            data = json.loads(self.file.read_text(encoding="utf-8"))
            rows = data["buttons"]
            if (isinstance(rows, list) and len(rows) <= MAX and all(isinstance(r, dict) and set(r) == {"id", "label", "text"}
                    and valid_id(r["id"]) and clean(r["label"], 32) and request(clean(r["text"], 240)) for r in rows)
                    and len({r["id"] for r in rows}) == len(rows)):
                self.items = rows
                self.suggested = data.get("suggested") is True
        except (OSError, KeyError, ValueError, TypeError):
            pass

    def _page(self, mark):
        return not getattr(getattr(self.phone, "guest", None), "on", False) and any(not p.get("button") and (not mark or p["key"] == mark) for p in self.phone.phones)

    def _save(self, items, suggested=None):
        if suggested is None:
            suggested = self.suggested
        save_private(self.file, {"buttons": items, "suggested": suggested})
        self.items, self.suggested = items, suggested
        self.revision = secrets.token_hex(8)

    def rows(self):
        with self.phone._lock:
            rows = [(r["id"], f'{r["label"]} — {r["text"]}') for r in self.items]
            if self.suggested:
                rows.append(("suggested", "Already suggested a phone button"))
            return rows

    def drop(self, ids):
        with self.phone._lock:
            self._save([r for r in self.items if r["id"] not in ids], self.suggested and "suggested" not in ids)
            self.counts.clear()

    def state(self, mark):
        with self.phone._lock:
            if self.enabled and mark and self._page(mark):
                return {"items": self.items, "revision": self.revision}

    def edit(self, mark, sent):
        """Only addition, naming and order. Removal always goes through the conversation."""
        with self.phone._lock:
            state = self.state(mark)
            if not state:
                return 403, {"error": "Buttons unavailable."}
            if sent.get("revision") != self.revision:
                return 409, {**state, "error": "Buttons changed. Check the list and try again."}
            try:
                message = self._change(mark, sent)
            except OSError:
                return 503, {"error": "Couldn't save these buttons."}
            if message:
                return 400, {"error": message}
            return 200, self.state(mark)

    def _change(self, mark, sent):
        rows = list(self.items)
        how, label = sent.get("do"), clean(sent.get("label"), 32)
        if how == "add":
            if len(rows) >= MAX:
                return "All eight buttons are in use. Remove one first."
            text = clean(sent.get("text"), 240)
            if not request(text):
                return "Use a request of up to 240 characters. Answer a question in person."
            if any(r["text"].casefold() == text.casefold() for r in rows):
                return "That request already has a button."
            if not sent.get("label"):
                label = shorten(text, 32, placeholder=" …") if " " in text[:30] else "My button"
            row = {"text": text, "id": secrets.token_hex(16), "label": label}
            rows.append(row)
        elif how in ("rename", "move"):
            row = next((r for r in rows if r["id"] == sent.get("id")), None)
            if not row:
                return "I couldn't find that phone button."
            if how == "rename":
                rows[rows.index(row)] = dict(row, label=label)
            else:
                pos = sent.get("to")
                if type(pos) is not int or not 0 <= pos < len(rows):
                    return "Choose a place in the list."
                rows.remove(row)
                rows.insert(pos, row)
        else:
            return "Unknown button change."
        if any(not r["label"] for r in rows) or len({r["label"].casefold() for r in rows}) != len(rows):
            return "Choose a different name, up to 32 characters."
        self._changed(rows)
        self.last[mark] = row["id"]

    def _changed(self, rows):
        from .deed_changes import buttons_changed

        before = self.items
        self._save(rows)
        buttons_changed(self.deeds, before, rows)

    def press(self, mark, token, text):
        """Verify the exact words on the page after outbox review. Never substitute other words."""
        with self.phone._lock:
            if not (self.enabled and self._page(mark) and any(r["id"] == token and r["text"] == text for r in self.items)):
                return "This button changed. Check your phone buttons."
            key, now = (mark, token), self.phone.clock()
            self.taps = {k: t for k, t in self.taps.items() if now - t < 1.2}
            if key in self.taps:
                return "Already pressed."
            self.taps[key] = now
            self.last[mark] = token
            return ""

    def suggest(self, text):
        """Count only a small fixed vocabulary in memory. Never mine conversation or file text."""
        words = text.strip(" .?!") if text else ""
        if not self.enabled or self.suggested or not _ROUTINE.fullmatch(words):
            return
        with self.phone._lock:
            if self.suggested or len(self.items) >= MAX or any(r["text"].strip(" .?!").casefold() == words.casefold() for r in self.items):
                return
            key = words.casefold()
            self.counts[key] = self.counts.get(key, 0) + 1
            if self.counts[key] == 3:
                try:
                    self._save(self.items, True)
                except OSError:
                    return
                return words

    def handle(self, brain, text):
        self.deeds = brain.deeds
        words = after_preface(text).strip(" .?!")
        put, add, named = _PUT.fullmatch(words), _ADD.fullmatch(words), _NAMED.fullmatch(words)
        if not (put or add or named or _OFF.fullmatch(words)):
            return None
        mark = getattr(brain.away_speaker, "page_mark", "")
        if (brain.on_schedule or brain.perhaps_not_me or brain.always_allow.standing_in or brain.away_speaker and not mark
                or not mark and brain.actions.last_moment.source == "computer"):
            return "Set up buttons yourself at the computer or on a connected phone."
        with self.phone._lock:
            if not self.enabled or not self._page(mark):
                return "Phone buttons need a connected phone or iPad."
            if put or add:
                phrase = (put[1] or put[2]) if put else add[1]
                label = put[3] if put else None
                return self._by_voice(mark, {"do": "add", "text": phrase, "label": label}, "Added your button on the phone and iPad.")
            if named:
                row = next((r for r in self.items if r["label"].casefold() == named[2].casefold()), None)
            else:
                token = removing.get() or self.last.get(mark)
                row = next((r for r in self.items if r["id"] == token), None)
                if not token and len(self.items) == 1:
                    row = self.items[0]
            if not row:
                return "I couldn't tell which one. Say remove phone button followed by its name."
            if named and named[1].lower() == "move":
                if not named[3]:
                    return "Say the name and the position to move it to."
                return self._by_voice(mark, {"do": "move", "id": row["id"], "to": int(named[3]) - 1}, "Moved your phone button.")

            def remove():
                with self.phone._lock:
                    if (not self._page(mark) or row not in self.items or brain.on_schedule or brain.perhaps_not_me
                            or mark != getattr(brain.away_speaker, "page_mark", "") or not mark and brain.away_speaker):
                        return "Nothing removed. Ask again from the same place."
                    try:
                        self._changed([r for r in self.items if r["id"] != row["id"]])
                        self.counts.clear()
                    except OSError:
                        return "I couldn't remove that button."
                    return "Removed that button from the phone and iPad."

            question = brain.actions._ask("Remove this button from your phone and iPad?", remove, themselves=True)
            return f'{unkept(row["label"])}. {question}'

    def _by_voice(self, mark, change, success):
        try:
            return self._change(mark, change) or success
        except OSError:
            return "I couldn't save that button."
