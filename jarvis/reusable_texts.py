"""Named texts to use again. Only the user's request is parsed. A text never becomes a command."""
from __future__ import annotations

import json
import re
import threading
import weakref
from datetime import date, datetime
from difflib import SequenceMatcher
from pathlib import Path

from . import copied, study_store, text_gaps
from .actions.boxes import Seen, make_boxes
from .actions.pc import ActionError
from .actions.runner import _as_text, confirm_reply, plain
from .conversation import unkept
from .dictation import punctuate
from .mac.native import exe_of
from .personality import normalize
from .selection import make_desk, off_limits
from .shared import _key
from .signing import sign

_SAVE = re.compile(r"save (this|what i (?:just )?(?:copied|selected|highlighted)|my clipboard|(?:the|my|this) selection|(?:the |my |this )?(?:selected |copied |highlighted )?text|what i dictate) as my (.+)", re.I)
_LIST = re.compile(r"what texts (?:have i|did i) saved?|(?:show(?: me)?|list|open) my (?:saved|reusable) texts")
_USE = re.compile(r"(?:(paste|change|delete)|write (.{1,70}?)) my (.+)", re.I)
_RESERVED = re.compile(r"\b(?:signatures?|tricks?|clipboard|notes?|password manager)\b|\bi (?:just )?copied\b", re.I)
_BLOCKED = re.compile(r"\b(?:terminal|powershell|command prompt|putty|conemu(?:64)?|cmder|wezterm|alacritty|git bash|1password|bitwarden|dashlane|keepass(?:xc)?|lastpass|passwords?|keychain access|proton pass|nordpass)\b", re.I)
_CANCEL = {"cancel", "cancel it", "never mind", "nevermind", "stop", "forget it", "leave it", "don't", "skip", "nothing"}
_PRIVATE = "I won't keep or paste passwords, sign-in codes, card numbers or keys."
_CHANGED = "That text has changed since you asked. Please try again."
_HERE = "Saved texts are only for when you're at the computer."
_NAME = re.compile(r"[\w][\w '’.-]{0,79}")


def key(name):
    return _key(normalize(name))


def valid(item):
    """Check local and incoming records alike. Never accept raw markup or arbitrary link schemes."""
    try:
        name, parts = item["name"], item["parts"]
        if set(item) != {"name", "parts"} or not _NAME.fullmatch(name) or text_gaps.unsafe(name):
            return False
        if not isinstance(parts, list) or not 0 < len(parts) <= text_gaps.MAX_CHANGE:
            return False
        fields = {}
        for p in parts:
            if not isinstance(p["bold"], bool) or not isinstance(p["link"], str) or p["link"] and not text_gaps.safe_link(p["link"]):
                return False
            if "gap" in p:
                if set(p) != {"gap", "bold", "link"} or not _NAME.fullmatch(p["gap"]):
                    return False
                fields[p["gap"]] = "[" + p["gap"] + "]"
            elif set(p) != {"text", "bold", "link"} or not isinstance(p["text"], str):
                return False
        return not text_gaps.unsafe(text_gaps.render(parts, fields)[0])
    except (KeyError, TypeError, ValueError):
        return False


class Texts:
    def __init__(self, path: Path, runner, desk, *, style="system", today=date.today, copies=None, boxes=None):
        self.path, self.runner, self.desk = path, runner, desk
        self.style, self.today, self.copies, self.boxes = style, today, copies, boxes
        self._lock = threading.RLock()
        self.last = self.undo = self.card = None
        self.cleared = lambda: None
        self._asked = lambda: None
        self.at = None
        self._bytes, self._items = None, {}
        try:
            self._bytes = path.read_bytes()
            items = json.loads(self._bytes)
            if not isinstance(items, dict) or not all(valid(v) and key(v["name"]) == k for k, v in items.items()):
                raise ValueError
            self._items = items
        except FileNotFoundError:
            pass
        except (OSError, ValueError, RecursionError):
            self._items = None  # an unreadable file is never a request to forget everything on both PCs

    def shareable(self):
        with self._lock:
            return self._items.copy() if self._items is not None else None

    def take_in(self, changes):
        with self._lock:
            if self._items is None:
                raise OSError("Couldn't read saved texts")
            items = self._items.copy()
            for k, item in changes.items():
                if item is None:
                    items.pop(k, None)
                elif valid(item) and k == key(item["name"]):
                    items[k] = item
                else:
                    raise ValueError("Invalid saved text")
            if items != self._items:
                self._bytes = study_store.save(self.path, self._bytes, items)
                self._items = items
                self.undo = None
                if self.last in changes:
                    self.last = None
                self.card = None
                self.cleared()

    def rows(self):
        items = self.shareable()
        if items is None:
            raise OSError("Couldn't read saved texts")
        return sorted(items.items(), key=lambda pair: pair[1]["name"].casefold())

    def _commit(self, k, old, new):
        with self._lock:
            if self._items.get(k) != old:
                return _CHANGED
            try:
                self.take_in({k: new})
            except (ValueError, OSError):
                return "I couldn't save that change. I've left your texts alone."
            self.runner.deeds.did("changed a saved text", {"do": "saved_text", "key": k, "was": old, "now": new},
                                  kept=False, back="Your old text is back." if old else "That saved text is gone.")
            if not new:
                return "Deleted that saved text."
            if old:
                self.undo = k, new, old
            self.last = k
            return f"Saved your {unkept(new['name'])}." + (" Say “undo that” to put the old one back." if old else "")

    def _ask(self, question, run=None, *, answer=None):
        """Free answers belong to this question alone. Only an ordinary yes can replace or delete."""
        if self.runner.awaiting() and self.runner.pending.sending:
            return "Please finish with the waiting message first."
        said = self.runner._ask(question, run, themselves=True)
        self.runner.bind_message()
        p = self.runner.pending
        self._asked = weakref.ref(p)
        if answer:
            p.needs = True
            def reply(words):
                if normalize(words).removesuffix(" please") in _CANCEL or not words.strip():
                    return lambda: "Cancelled."
                return lambda: answer(words)
            p.answer = reply
        return said

    def waiting(self):
        p = self._asked()
        return bool(p and p is self.runner.pending and self.runner.awaiting() and not p.parked)

    def taking_words(self):
        return self.waiting() and self.runner.pending.needs

    def answer(self, words, here):
        if not here:
            self.runner.moved_on()
            return _HERE
        self.runner.trace = []
        return self.runner.answer_pending(words) or "Cancelled."

    def _list(self):
        rows = self.rows()
        self.last = rows[0][0] if len(rows) == 1 else None
        if not rows:
            return "You haven't saved any reusable texts yet."
        names = [item["name"] for _, item in rows]
        lines = []
        for n, (_, item) in enumerate(rows, 1):
            fields = ", ".join(dict.fromkeys(p["gap"] for p in item["parts"] if "gap" in p))
            line = item["name"] + (f" ({fields})" if fields else "")
            lines.append(f"{n}. {unkept(line)}")
        self.card = dict(title="Saved texts", key="reusable_texts", kind="reusable_texts", text="\n\n".join(lines), private=True)
        return f"You've saved {len(rows)}. " + unkept(", ".join(names[:5])) + ("." if len(rows) <= 5 else ". The rest are on my display.")

    def handle(self, text, here, recent):
        self.card = None
        if not recent:
            self.last = self.undo = None
        t = plain(text)
        words = normalize(t)
        if _LIST.fullmatch(words):
            return self._list() if here else _HERE
        if self.undo and words in ("undo", "undo that", "undo it"):
            if not here:
                return _HERE
            return self.runner.deeds.undo_last()
        if m := _SAVE.fullmatch(t):
            if _RESERVED.search(m[2]):
                return None
            if not here:
                return _HERE
            if not _NAME.fullmatch(m[2]) or text_gaps.unsafe(m[2]):
                return "I need a short, non-secret name for that text."
            source = m[1].lower()
            return self._save(m[2], "dictate" if "dictate" in source else "copy" if "copied" in source or "clipboard" in source else "selection")
        if self.last and words in ("delete it", "delete that text"):
            return self._use("delete", self.last, "", "", None) if here else _HERE
        m = _USE.fullmatch(t)
        if not m or _RESERVED.search(m[3]) or copied.parse(t, datetime.now()):
            return None
        verb, who, what = (m[1] or "write").lower(), m[2] or "", m[3]
        if who and (not _NAME.fullmatch(who) or text_gaps.unsafe(who)):
            return None
        items = self.shareable()
        if items is None:
            return "I couldn't read your saved texts." if verb == "paste" else None
        name, tail = what, ""
        if key(name) not in items and verb in ("paste", "write"):
            split = re.split(r",?\s+(?=(?:for|to|on|with) )", what, maxsplit=1, flags=re.I)
            if len(split) > 1:
                name, tail = split
        wanted = normalize(name)
        if not wanted or len(wanted) > 80:
            return None
        matches = []
        for k, item in items.items():
            n = normalize(item["name"])
            if wanted == n or (not re.search(r"\d", wanted) and (
                    n.startswith(wanted + " ") or SequenceMatcher(None, wanted, n).ratio() >= 0.85)):
                matches.append(k)
        if not matches:
            if verb == "paste" and (wanted.endswith(" email") or wanted.startswith("saved text ")):
                return "I don't have a saved text by that name."
            return None
        if not here:
            return _HERE
        if verb == "write" and (not self.runner.outlook or getattr(self.runner.outlook, "has_draft", False)):
            return "I can't start a new mail draft just now."
        window = self._window() if verb == "paste" else None

        def use(k):
            return self._use(verb, k, who, tail, window)

        if len(matches) == 1 and key(name) in matches:
            return use(matches[0])
        if len(matches) == 1:
            return self._ask(f"Did you mean your {unkept(items[matches[0]]['name'])}?", lambda: use(matches[0]))

        def choose(reply):
            answer = normalize(reply).removeprefix("the ").removesuffix(" one")
            for n, k in enumerate(matches, 1):
                if key(reply) == k or answer in (str(n), {1: "first", 2: "second", 3: "third"}.get(n), f"number {n}"):
                    return use(k)
            return "I couldn't tell which one you meant. I've left them alone."

        names = ", ".join(unkept(items[k]["name"]) for k in matches[:5])
        return self._ask(f"Which saved text did you mean, {names}?", answer=choose)

    def _window(self):
        if not self.desk:
            raise ActionError(_HERE)
        window, title, program = self.desk.front()
        app = program.lower().removesuffix(".exe")
        if (not window or not app or title in ("Jarvis", "Jarvis at work") or off_limits(program)
                or off_limits(exe_of(app)) or _BLOCKED.search(f"{title} {app}")):
            raise ActionError("Choose a text box outside terminals and password managers first.")
        if self.copies and self.copies.window and self.copies.window.front()[2]:
            raise ActionError("Click in the box you want to use first.")
        if self.copies and f"{app}.exe" in copied.BROWSERS | {"safari.exe"} and self.copies._page(window, title) is None:
            raise ActionError("I leave private, sign-in and payment pages alone.")
        return window, title, program

    def _save(self, name, source):
        items = self.shareable()
        if items is None:
            return "I couldn't read your saved texts. I've left them alone."
        k = key(name)
        old = items.get(k)
        if source == "dictate":
            return self._dictate(name, old)
        window = self._window()
        text, html = self.desk.read_text(source == "selection")
        if self.desk.front() != window:
            return "The window changed. I didn't save anything."
        if not text.strip():
            if source == "copy":
                return "There's no text I can save on the clipboard."
            return self._dictate(name, old, "I couldn't see a selection. ")
        return self._prepare(name, old, text, html)

    def _dictate(self, name, old, lead=""):
        def dictated(words):
            if normalize(words) in ("use what i copied", "what i copied", "my clipboard"):
                return self._save(name, "copy")
            return self._prepare(name, old, punctuate(words), "")
        return self._ask(f"{lead}What should your {unkept(name)} say?", answer=dictated)

    def _prepare(self, name, old, text, html):
        if len(text) > text_gaps.MAX_CHANGE:
            return "That's too long to save as a reusable text."
        if text_gaps.unsafe(text):
            return _PRIVATE
        choices, gaps = iter(text_gaps.offers(text).items()), []

        def offer():
            for label, spots in choices:
                def decide(words):
                    yes = confirm_reply(words)
                    if yes == "yes":
                        gaps.extend(spots)
                    elif yes != "no":
                        return "I didn't save it."
                    return offer()
                return self._ask(f"Shall I leave the {unkept(label)} open?", answer=decide)
            item = dict(name=name, parts=text_gaps.pieces(text, html, gaps))

            def save():
                return self._commit(key(name), old, item)

            return self._ask(f"Shall I replace your saved {unkept(name)}?", save) if old else save()
        return offer()

    def _use(self, verb, k, who, tail, window):
        item = self.shareable().get(k)
        if not item:
            return _CHANGED
        self.last = k
        name, parts = item["name"], item["parts"]
        if verb == "delete":
            return self._ask(f"Shall I delete your saved {unkept(name)}?", lambda: self._commit(k, item, None))
        if verb == "change":
            return self._save(name, "selection")
        fields = list(dict.fromkeys(p["gap"] for p in parts if "gap" in p))
        answers = {}
        given = re.findall(r"\b(for|on|to|with) (.+?)(?=,?\s+(?:for|on|to|with) |$)", tail, re.I)
        for prep, value in given:
            value = value.strip(" ,")
            if prep.lower() in ("for", "on"):
                label = next((f for f in fields if f not in answers and text_gaps.is_date(f)), None)
            elif prep.lower() == "to":
                label = next((f for f in fields if f not in answers and (f.endswith("name") or f in ("recipient", "teacher", "person", "to", "الاسم"))), None)
            else:
                label = next((f for f in fields if value.lower().startswith(f + " ")), None)
                if label:
                    value = value[len(label):].strip()
            if not label:
                return "That doesn't match an open space in your saved text."
            answers[label] = value
        if who:
            for label in ("name", "recipient", "recipient name", "to"):
                if label in fields:
                    answers.setdefault(label, who)
                    break

        def fill():
            filled = {}
            for field in fields:
                value = answers.get(field, "")
                if not value:
                    def take(words):
                        if confirm_reply(words) in ("no", "yes") or normalize(words) in ("i don't know", "leave it blank"):
                            return "Cancelled."
                        answers[field] = words.strip()
                        return fill()
                    return self._ask(f"What should I put for the {unkept(field)}?", answer=take)
                if text_gaps.unsafe(value):
                    return _PRIVATE
                if text_gaps.is_date(field):
                    value = text_gaps.as_date(value, self.today(), self.style)
                    if not value:
                        return "I couldn't tell which date you meant. I've left it."
                filled[field] = value
            if self.shareable().get(k) != item:
                return _CHANGED
            text, html = text_gaps.render(parts, filled)
            if text_gaps.unsafe(text):
                return _PRIVATE
            return self._draft(who, name, text) if who else self._paste(window, text, html)
        return fill()

    def _paste(self, window, text, html):
        if self._window() != window:
            return "The window changed. I didn't paste anything."
        seen = Seen(*window)
        try:
            before = self.boxes.now_typed(seen) if self.boxes else None
            accepted = self.desk.paste_text(text, html, window)
        except (ActionError, OSError):
            return "I couldn't paste it there. Check the box and try again."
        if accepted is False:
            return "The app wouldn't take the paste."
        if self.boxes and self.desk.front() == window:
            after = self.boxes.now_typed(seen)
            if after is not None:
                if text in after:
                    return "Pasted. Nothing was sent."
                if before == after:
                    return "The box didn't change. It looks as though the app refused Paste."
        return "I used Paste. Nothing was sent."

    def _draft(self, who, name, text):
        """Use the regular signer, draft, second look, send question and last-moment stop.
        Keep the body out of redrafting, style learning and automatic sending."""
        a = self.runner
        if not a.outlook or getattr(a.outlook, "has_draft", False):
            return "I can't start a new mail draft just now."
        a.heard = f"Write {who} my {name}"
        # A sign-off in copied material cannot change the user's saved signature.
        a.signer.new_email()
        body = sign(text, a.signer.name())
        try:
            msg = a.outlook.draft(who, name, body)
            a.last_draft = _as_text(who, name, body)
            _, question = a._maybe_send(unkept(msg), show=True)
            if a.pending and a.pending.sending:
                a.pending.detail = ""
                a.pending.question = f"Shall I send the saved text to {who}?"
                a.bind_message()
            return unkept(question)
        except (ActionError, OSError):
            return "I couldn't prepare that email. Nothing was sent."
        finally:
            a.last_draft, a.drafted_at = "", 0.0


def make_texts(cfg, runner, selection, copies):
    options = cfg.raw.get("reusable_texts") or {}
    if not options.get("enabled", True):
        return None
    desk = getattr(selection, "desk", None) or getattr(copies, "desk", None) or make_desk(runner.pc)
    path = cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_reusable_texts.json"
    return Texts(path, runner, desk, style=options.get("date_format", "system"), copies=copies, boxes=make_boxes(runner.pc))
