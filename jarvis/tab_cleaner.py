"""“Clean up my tabs”, “open my saved tabs”, “bring those tabs back”. Only reviewed lists are kept, on this computer."""
from __future__ import annotations

import json
import os
import re
import threading
import uuid
from collections import Counter, defaultdict
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

from .actions.pc import ActionError
from .actions.runner import plain
from .actions.yes_no import confirm_reply
from .conversation import unkept
from .tab_plan import address, counts, plan, sensitive_title

_START = re.compile(r"(?:(?:clean|tidy|sort|organi[sz]e|group)(?: up| out)?|clean out) (?:all )?my (?:browser |chrome )?tabs(?: up| out)?|(?:i have|i've got|there are) (?:way )?too many tabs(?: open)?|"
                    r"close (?:my|the|all my) (?:duplicate|repeated|double) tabs")
_OPEN = re.compile(r"open (?:(?:my|the) saved tabs|(?:my|the) (shopping|school|videos?|mail and chat|work on [\w.-]+) tabs)( from yesterday)?")
_REST = {"save and close the rest", "save the rest and close them"}
_ONLY = {"only the repeats", "just the repeats"}
_KEY = "saved-browser-tabs"


def words(text):
    return plain(text).casefold().strip(" .!?").strip()


def plain_answer(text):
    """"yes" or "no" said in any of the usual ways and nothing besides. Anything more ends the offer."""
    said = confirm_reply(text)
    return said if said in ("yes", "no") else "no" if words(text) == "cancel" else None


def label(text):
    return re.sub(r"[\x00-\x1f\x7f`\u202a-\u202e\u2066-\u2069]", " ", text).strip()


def reviewable(tab):
    if (tab.url and not address(tab.url)) or sensitive_title(tab.title):
        return replace(tab, title="Protected page", url="", identity="")
    return tab


def how_many(n, noun="tab"):
    return f"{n} {noun}{'' if n == 1 else 's'}"


def on_card(tab):
    location = f"{tab.browser.removesuffix('.exe')}, window {tab.window}, tab {tab.slot}"
    title = label(tab.title) or "Untitled"
    site = f" · `{label(tab.url)}`" if tab.url else ""
    return f"- {location}: `{title}` · {tab.group}{site}"


class TabCleaner:
    def __init__(self, brain, browser, file, now=datetime.now):
        self.brain, self.browser, self.file, self.now = brain, browser, file, now
        self.lock = threading.RLock()
        self.last_list = self.reference = ""
        self.closed = []
        self.edits = set()

    def lists(self):
        try:
            with self.file.open(encoding="utf-8") as f:
                records = json.load(f)
        except FileNotFoundError:
            return []
        if not isinstance(records, list):
            raise ValueError("Unreadable tab lists")
        return records

    def _write(self, records):
        self.file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.file.with_suffix(".tmp")
        try:
            with tmp.open("w", encoding="utf-8") as f:
                json.dump(records, f, ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())
            tmp.replace(self.file)
        finally:
            tmp.unlink(missing_ok=True)

    def forget(self, ids):
        with self.lock:
            self._write([r for r in self.lists() if r["id"] not in ids])
            if self.last_list in ids:
                self.last_list = self.reference = ""
            if self.closed and self.closed[0] in ids:
                self.closed = []
            if self.brain.stage:
                self.brain.stage.forget_card(_KEY)

    def _card(self, title, body):
        stage = self.brain.stage
        if not stage or stage.presenting:
            return False
        stage.put_up(title=title, text=unkept(body), kind="tabs", private=True, key=_KEY)
        return bool("card" in stage.open and stage.card and stage.card.get("key") == _KEY and stage.card.get("title") == title and stage.card.get("text") == body)

    def _last(self):
        return self.brain.history.last() if self.brain.history else ""

    def answers(self, text):
        hands = self.brain.actions
        return (hands.awaiting() and hands.pending.about == _KEY and self._last().endswith(hands.pending.question)
                and words(text) in self.edits)

    def begin(self, text):
        """Even a request another feature answers first ends this particular offer."""
        hands = self.brain.actions
        if not self.reference and not (hands and hands.pending and hands.pending.about == _KEY):
            return
        t = words(text)
        if hands and hands.pending and hands.pending.about == _KEY:
            if t not in self.edits and not plain_answer(text) or not self._last().endswith(hands.pending.question):
                hands.moved_on()
                self.edits.clear()
        if t != "delete that list" or self.reference != self._last():
            self.reference = ""

    def _ask(self, question, run, edits=None):
        hands = self.brain.actions
        edits = edits or {}
        self.edits = set(edits)
        card = self.brain.stage.card
        agreed = False

        def current():
            stage = self.brain.stage
            return stage and not stage.presenting and "card" in stage.open and stage.card is card and self._last().endswith(question)

        def run_once():
            nonlocal agreed
            with self.lock:
                if not agreed or not current():
                    return "I've left your tabs alone."
                agreed = False
                return run()

        def adjust(text):
            nonlocal agreed
            t = words(text)
            if not current():
                hands._drop_pending()
                return "That tab plan is no longer on the display."
            if t in edits:
                edit = edits[t]
                hands._drop_pending()
                return edit()
            answer = plain_answer(text)
            if not answer:
                hands._drop_pending()
                return "I've left your tabs alone."
            agreed = answer == "yes"
            return None

        hands._ask(question, run_once, about=_KEY, themselves=True)
        hands.pending.adjust = adjust
        return question

    def _scan(self):
        if not self.browser:
            return "I can't read browser tabs here, sir."
        tabs, notes = self.browser.scan()
        tabs = [reviewable(t) for t in tabs]
        if not tabs:
            return " ".join(notes) or "I couldn't find any tabs in a window I know is ordinary, sir."
        if self.browser.may_select and any(t.identity and not t.front and not t.url for t in tabs):
            body = counts(tabs) + "\n\nI'll visit background tabs to read their addresses, then return to the selected tab in each window. Nothing closes during this check."
            if not self._card("Check tab addresses", body):
                return "I need the display to show you the tab check, sir."
            question = "May I briefly select the background tabs to check their addresses and then put the selected tabs back?"
            return f"I found {how_many(len(tabs))}, sir. " + self._ask(question, lambda: self._visit(tabs, notes))
        return self._review(tabs, notes)

    def _visit(self, tabs, notes):
        checked, blocked = [], set()
        for tab in tabs:
            window = (tab.browser, tab.window)
            if window in blocked:
                continue
            if not tab.identity:
                checked.append(tab)
                continue
            try:
                current = self.browser.read(tab)
                if current:
                    checked.append(reviewable(current))
            except Exception:
                blocked.add(window)
                notes = [*notes, "I couldn't check every tab."]
        return self._review(checked, notes)

    def _review(self, tabs, notes, rest=False, leave=frozenset()):
        pairs = plan(tabs, rest, leave)
        groups = {t.group for t in tabs}
        keep = {}
        for t in tabs:
            if address(t.url) and t.group not in leave:
                keep.setdefault(t.url, {"title": t.title, "url": t.url, "group": t.group})
        common = [f"{n} in {g}" for g, n in Counter(t.group for t in tabs).most_common(2) if not g.startswith("Work on ")]
        summary = f"I found {how_many(len(tabs))}" + (", including " + " and ".join(common) if common else f" in {how_many(len(groups), 'group')}") + ", sir."
        instructions = "Say yes for this list, “only the repeats”, “leave the shopping ones”, “save and close the rest”, or no."
        lines = [counts(tabs), "", f"Save {len(keep)} distinct addresses before closing.",
                 instructions, *dict.fromkeys(notes)]
        if leave:
            lines.append("Leave open and out of the list: " + ", ".join(sorted(leave)))
        if self.browser.may_select:
            lines.append("Before closing I'll briefly revisit each proposed tab to check its address, then restore the selected tab.")
        if any(not t.front and (t.pinned is None or t.audible is None) for t in tabs):
            lines.append("Tabs whose pin or sound status I can't check stay open.")
        lines.append("\nClose these tabs:")
        for tab, keeper in pairs:
            lines.append(on_card(tab) + (" · repeat" if keeper else " · saved for later"))
        if not pairs:
            lines.append("None.")
        lines.append("\nStay open:")
        closing = {t for t, _ in pairs}
        for tab in tabs:
            if tab in closing:
                continue
            why = [name for name, yes in (("selected", tab.front), ("pinned", tab.pinned), ("playing sound", tab.audible)) if yes]
            if tab.group in leave or not tab.url:
                why.append("outside the list")
            lines.append(on_card(tab) + (" · " + ", ".join(why) if why else ""))
        if not self._card("Your tab plan", "\n".join(lines)):
            return "I couldn't show the whole tab plan, so I've left your tabs alone."
        notice = " ".join(dict.fromkeys(notes))
        if not notice and any(not t.front and t.url and (t.pinned is None or t.audible is None) for t in tabs):
            notice = "I'm keeping tabs whose pin or sound status I can't check, sir."
        if not keep:
            return (notice + " " if notice else "") + "There are no addresses I can safely save, sir."
        edits = {phrase: lambda: self._review(tabs, notes, True, leave) for phrase in _REST}
        edits.update({phrase: lambda: self._review(tabs, notes, False, leave) for phrase in _ONLY})
        for g in groups:
            for suffix in (" ones", " tabs", " tabs alone", " alone", ""):
                edits[f"leave the {g.casefold()}{suffix}"] = lambda g=g: self._review(tabs, notes, rest, leave | {g})
        question = f"Save the list and close the {how_many(len(pairs))} shown?" if pairs else "Save the list and leave all the tabs open?"
        return (notice or summary) + " " + self._ask(question, lambda: self._apply(list(keep.values()), pairs), edits)

    def _apply(self, pages, pairs):
        with self.lock:
            key = uuid.uuid4().hex
            try:
                self._write([*self.lists(), {"id": key, "at": self.now().isoformat(), "pages": pages}])
            except (OSError, ValueError, TypeError):
                return "I couldn't save the tab list, so I've left everything open."
            closed, blocked = [], set()
            removed = defaultdict(list)
            trouble = ""
            for tab, keeper in pairs:
                window = (tab.browser, tab.window)
                if window in blocked:
                    continue
                try:
                    if self.browser.read(tab) != tab:
                        continue
                    if keeper:
                        earlier = removed[(keeper.browser, keeper.window)]
                        slot = keeper.slot - sum(i < keeper.slot for i in earlier)
                        live = self.browser.read(replace(keeper, slot=slot))
                        if not live or live.identity != keeper.identity or live.url != tab.url:
                            continue
                    if self.browser.close(tab):
                        closed.append(tab.url)
                        removed[window].append(tab.slot)
                    else:
                        blocked.add(window)  # a Leave site question might be waiting
                except Exception as e:
                    if isinstance(e, ActionError):
                        trouble = str(e)
                    blocked.add(window)
            if closed:
                self.closed = [key, closed]
                self.brain.deeds.did(f"closed {how_many(len(closed))} you agreed to", {"do": "tabs", "id": key}, tag="tabs", kept=False)
            self.last_list = key
            self.reference = "I've saved the list, sir" + (f" and closed {how_many(len(closed))}." if closed else ".")
            if len(pairs) > len(closed):
                self.reference += f" I skipped {how_many(len(pairs) - len(closed))}."
            if trouble:
                self.reference += " " + trouble
            return self.reference

    def _open(self, urls):
        if not self.browser:
            raise ActionError("I can't open a browser here, sir.")
        self.browser.desktop.open_sites(urls)

    def undo(self, which=""):
        """Open again what was closed last."""
        with self.lock:
            if not self.closed or which and self.closed[0] != which:
                raise ActionError("I haven't closed any tabs to bring back, sir.")
            urls = self.closed[1]
            self._open(urls)
            self.closed = []
            return f"I've brought back {how_many(len(urls))}, sir."

    def handle(self, text):
        t = words(text)
        if t not in {"bring those tabs back", "what tabs did you save", "delete that list"} and not _START.fullmatch(t) and not _OPEN.fullmatch(t):
            return None
        if self.brain.quizzing() or self.brain.noting() or self.brain.pipelines and (self.brain.pipelines.match(text) or self.brain.pipelines.teaching(text)):
            return None
        if t == "delete that list" and not (self.reference and self._last() == self.reference):
            return None
        self.brain.actions.moved_on()
        try:
            if _START.fullmatch(t):
                return self._scan()
            with self.lock:
                if t == "bring those tabs back":
                    said = self.undo()
                    self.brain.deeds.taken_back(tag="tabs")
                    return said
                if t == "delete that list":
                    self.forget({self.last_list})
                    return "I've deleted that tab list, sir."
                m = _OPEN.fullmatch(t)
                yesterday = (self.now().date() - timedelta(days=1)).isoformat() if m and m[2] else ""
                group = ("videos" if m[1] == "video" else m[1] or "") if m else ""
                for record in reversed(self.lists()):
                    if yesterday and record["at"][:10] != yesterday:
                        continue
                    pages = [p for p in record["pages"] if address(p["url"]) and (not group or group == p["group"].casefold())]
                    if not pages:
                        continue
                    if m:
                        self._open([p["url"] for p in pages])
                        said = f"I've opened {how_many(len(pages))} from your saved list, sir."
                    else:
                        body = "\n".join(f"- {label(p['group'])} · `{label(p['title'])}` · `{label(p['url'])}`" for p in pages)
                        if not self._card("Your saved tabs", body):
                            return "I couldn't show the whole saved list on the display, sir."
                        said = f"I've shown the {how_many(len(pages))} in your last list, sir."
                    self.last_list, self.reference = record["id"], said
                    return said
                return "I couldn't find a saved tab list for that, sir."
        except ActionError as e:
            return str(e)
        except (OSError, TypeError, ValueError, KeyError, ImportError, RuntimeError):
            return "I couldn't read or change that tab list, sir."


def make_tab_cleaner(cfg, brain, native):
    if not (cfg.raw.get("tab_cleaner") or {}).get("enabled", True) or not brain.actions:
        return None
    browser = None
    if native:
        from .mac import IS_MAC
        if not getattr(brain.actions.pc, "own_chrome", None):
            from .own_chrome import own_chrome

            brain.actions.pc.own_chrome = own_chrome(cfg)
        if IS_MAC:
            from .mac.desktop import MacDesktop
            from .mac.tab_browser import MacTabs
            browser = MacTabs(MacDesktop(brain.actions.pc))
        else:
            from .actions.windows import Desktop
            from .actions.tab_browser import WindowsTabs
            browser = WindowsTabs(Desktop(brain.actions.pc))
    return TabCleaner(brain, browser, Path(cfg.path(cfg.codex.get("workspace", "./workspace"))) / ".jarvis_tab_lists.json")
