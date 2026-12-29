"""Keep what the user highlighted beside the page it came from. No model reads or writes a quote."""
from __future__ import annotations

import json
import re
import threading
import time
import uuid
from urllib.parse import unquote, urlsplit

from .request_words import after_preface
from . import cite
from .actions.pc import ActionError
from .actions.windows import BROWSERS, web_address
from .actions.yes_no import confirm_reply
from .conversation import unkept
from .in_front import make_in_front
from .personality import normalize
from .secrets_out import without_secrets
from .screen_share import _PRIVATE_WINDOW, private_page
from .whats_open import _NOT_KEPT, _NOT_KEPT_HOST

_PROJECT = r"(?:my |the )?([\w' -]{1,70}?)"
_SAVE = re.compile(rf"(?:save|keep|collect) (?:this|that|the highlighted) (?:quote|quotation|passage|highlight|selection|text) for {_PROJECT}")
_SHOW = re.compile(rf"(?:show|list|bring up) (?:me )?(?:my |the )?(?:sources|quotes|quotations) for {_PROJECT}")
_DROP = re.compile(r"(?:drop|remove|delete) (?:the )?last (?:one|quote|source)")
_PUT = re.compile(r"(?:put|paste|insert|add) (?:them|these|those|the quotes|the sources) (?:in|into|to) (?:my |the )?essay")
_PRIVATE = re.compile(r"\b(?:e-?mail|webmail|mail|gmail|inbox|outlook|messages?|messaging|conversations?|chats?|chatgpt|whatsapp|discord|"
                      r"messenger|telegram|signal|slack|teams|direct|dms?|compose|protonmail|roundcube|icloud mail)\b", re.I)
_AI = re.compile(r"(?:^|\.)(?:claude\.ai|gemini\.google\.com|copilot\.microsoft\.com|poe\.com|character\.ai|grok\.com|t\.me|discord\.gg)$")
_DOC = re.compile(r"https://docs\.google\.com/document/(?:u/\d+/)?d/[\w-]+/edit(?:[?#].*)?")
_EDITORS = {"winword.exe", "pages.exe", "notepad.exe", "textedit.exe", "soffice.bin", "swriter.exe"}
BLOCKED = "I can only collect from a regular web page. I leave private windows, mail and chats alone."
CHANGED = "Something changed since I asked. I've left it alone."


def allowed(address, *, editor=False):
    parts = urlsplit(address)
    host = (parts.hostname or "").lower().rstrip(".")
    decoded = unquote(address)
    if without_secrets(decoded) != decoded or not editor and host in ("docs.google.com", "drive.google.com"):
        return False
    return bool(parts.scheme in ("http", "https") and "." in host and "@" not in parts.netloc and
                not (private_page(decoded) or _NOT_KEPT.search(decoded) or _NOT_KEPT_HOST.search(host)
                     or _AI.search(host) or _PRIVATE.search(decoded)))


def project(name):
    name = re.sub(r" (?:essay|paper|project)$", "", name.strip())
    if name in ("t o k", "theory of knowledge"):
        return "TOK"
    return name.upper() if len(name) <= 4 else name.title()


def essay(items):
    quotes = [f"“{x['quote']}”" + (f" {x['inline']}" if x["inline"] else "") for x in items]
    refs = dict.fromkeys(x["reference"] for x in items)
    return "\n\n".join([*quotes, "References", *refs])


class Sources:
    def __init__(self, brain, keep=True):
        self.b = brain
        self.path = brain.cfg.path(brain.cfg.codex.get("workspace", "./workspace")) / ".jarvis_sources.json" if keep else None
        self.card = self.recent = self.desktop = None
        self._items = []
        self.lock = threading.RLock()

    @property
    def items(self):
        with self.lock:
            if not self.path:
                return self._items
            try:
                rows = json.loads(self.path.read_text(encoding="utf-8"))
            except FileNotFoundError:
                return []
            fields = ("id", "project", "title", "url", "quote", "reference", "inline")
            if not isinstance(rows, list) or any(not isinstance(x, dict) or not all(isinstance(x.get(k), str) for k in fields) for x in rows):
                raise ValueError("unreadable collection")
            return rows

    def _save(self, rows):
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            new = self.path.with_suffix(".tmp")
            new.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
            new.replace(self.path)
        else:
            self._items = rows

    def drop(self, ids):
        with self.lock:
            self._save([x for x in self.items if x["id"] not in ids])
            self.recent = self.card = None
            if self.b.stage:
                self.b.stage.forget_card("sources")

    def _here(self):
        return not (self.b.actions._locked() or self.b._from_elsewhere() or self.b.perhaps_not_me or self.b.always_allow.standing_in)

    def _page(self, desk, *, editor=False):
        """Never use a background tab, copied link or the address-bar fallback for an unidentified window."""
        window, title, exe = desk.front()
        if not window or exe.lower() not in BROWSERS or _PRIVATE_WINDOW.search(title) or _PRIVATE.search(title):
            return
        if not self.desktop:
            front = make_in_front(self.b.actions.pc)
            self.desktop = front.desktop if front else None
        desktop = self.desktop
        w = next((w for w in desktop.windows() if w.id == window and w.exe.lower() == exe.lower() and not w.minimised), None) if desktop else None
        if not w or desktop.is_private(w) is not False:
            return
        page = desktop.page(w)  # only a positively identified normal window
        if not page or _PRIVATE.search(page.title) or _PRIVATE_WINDOW.search(page.title):
            return
        address = web_address(page.address)
        if address and allowed(address, editor=editor) and desk.front() == (window, title, exe):
            return window, address, page.title

    def _collect(self, name):
        desk = self.b.selection.desk if self.b.selection else None
        page = self._page(desk) if desk else None
        if not page:
            return BLOCKED
        quote = desk.selected()
        if not quote or not quote.strip():
            return "Highlight the words on the page first."
        if page != self._page(desk):
            return CHANGED
        _, url, title = page
        c = self.b.citer
        try:
            source = c.look(url, title, allowed=allowed)
        except cite.Trouble:
            return BLOCKED
        if not allowed(source.url):
            return BLOCKED
        ref, inside = cite.write(source, c.style, c.today())
        # Keep a PDF's explicit page number with the original link. Never infer one from the article's page range.
        anchor = re.match(r"page=([1-9]\d*)\b", urlsplit(url).fragment, re.I)
        address = cite.clean(url) + (f"#page={anchor[1]}" if anchor else "")
        row = dict(id=uuid.uuid4().hex, project=name, quote=quote, title=title or source.title, url=address,
                   reference=cite.plain(ref), inline=cite.plain(inside))
        with self.lock:
            self._save([*self.items, row])
        missing = [k for k, v in (("author", source.authors), ("date", source.when), ("title", source.title)) if not v]
        return f"Saved the quote and its {cite.STYLES[c.style]} reference for {name}." + (
            f" I couldn't verify the {' or '.join(missing)}." if missing else "")

    def _for(self, name):
        return [x for x in self.items if x["project"] == name]

    def _show(self, name, rows):
        lines = [f"{i}. {x['title']}\n{x['url']}\n\n“{x['quote']}”\n\n{x['reference']}" for i, x in enumerate(rows, 1)]
        self.card = {"title": f"Sources for {name}", "kind": "sources", "key": "sources", "private": True,
                     "text": unkept("\n\n\n".join(lines))}
        return f"I've put {len(rows)} saved quote{'s' if len(rows) != 1 else ''} for {name} on your display."

    def _target(self, desk):
        window, title, exe = desk.front()
        if not window or not title or _PRIVATE_WINDOW.search(title) or _PRIVATE.search(title):
            return
        if exe.lower() in _EDITORS:
            return window, title, exe.lower()
        page = self._page(desk, editor=True)
        if page and _DOC.fullmatch(page[1]):
            return window, title, page[1]

    def _ask(self, question, name, rows, target=None):
        b = self.b

        def yes():
            if not self._here():
                return CHANGED
            try:
                with self.lock:
                    if self._for(name) != rows:
                        return CHANGED
                    if target is None:
                        self.drop({rows[-1]["id"]})
                        self.recent = name, b.actions.heard, time.monotonic()
                        return f"Dropped the last quote for {name}."
                    desk = b.selection.desk
                    if self._target(desk) != target:
                        return CHANGED
                    if desk.selected():
                        return "Text is highlighted. Click where the quotes should go and ask again."
                    if self._target(desk) != target:
                        return CHANGED
                    desk.paste(essay(rows))
                    return f"Pasted the quotes and references for {name}."
            except (ActionError, OSError, ValueError, AttributeError):
                return "I couldn't finish that. Your saved sources are still here."

        def adjust(reply):
            if confirm_reply(reply, asked=question) == "yes" and not re.fullmatch(r"yes(?: please)?|sure|yeah|yep|go ahead|ok(?:ay)?", normalize(reply)):
                return question

        b.actions._ask(question, yes, themselves=True)
        b.actions.pending.adjust = adjust
        b.actions.bind_message()
        return question

    def handle(self, text):
        self.card = None
        t = cite._TAIL.sub("", cite._LEAD.sub("", normalize(after_preface(text).replace("’", "'"))))
        save, show = _SAVE.fullmatch(t), _SHOW.fullmatch(t)
        if save or show:
            name = project((save or show)[1])
        elif (_DROP.fullmatch(t) or _PUT.fullmatch(t)) and self.recent:
            name, last, at = self.recent
            if time.monotonic() - at > cite.AGAIN or not self.b.history or self.b.history[-1][0] != last:
                return
        else:
            return
        if not self._here():
            return "Please ask about your sources on this computer."
        if self.b.actions.awaiting() and not self.b.actions.pending.parked:
            return "Please answer my last question first."
        self.recent = None
        try:
            if save:
                said = self._collect(name)
                if said.startswith("Saved"):
                    self.recent = name, text, time.monotonic()
                return said
            rows = self._for(name)
            if not rows:
                return f"I have no sources saved for {name}."
            self.recent = name, text, time.monotonic()
            if show:
                return self._show(name, rows)
            if _DROP.fullmatch(t):
                return self._ask(f"Drop the last saved quote and its reference from {name}?", name, rows)
            target = self._target(self.b.selection.desk) if self.b.selection else None
            if not target:
                return "Click in your essay in a text editor, Word or Google Docs, then ask again."
            return self._ask(f"Paste {len(rows)} quote{'s' if len(rows) != 1 else ''} and the references for {name} into {unkept(target[1])}?", name, rows, target)
        except (ActionError, OSError, ValueError, AttributeError):
            return "I couldn't read the selection or save your sources safely."
