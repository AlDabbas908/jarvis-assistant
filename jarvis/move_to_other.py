"""Review a PC ↔ Mac move here. Only this computer's user can agree, including when bringing work back."""
from __future__ import annotations

import hmac
import json
import re
import secrets
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

from . import file_io
from .actions.pc import ActionError
from .conversation import shown, unkept
from .move_list import Inventory, fingerprint, size
from .move_transfer import Transfer, check
from .other_computer import CantDo, MISSED_FOR, Offline, _request, move_request
from .syncthing import NoSyncthing
from .tab_cleaner import how_many, label, plain_answer, words

_KEY = "move-to-other"
_LEAVE = re.compile(r"(?:(?:yes|ok|okay|yeah),? (?:but )?)?(?:leave out|skip|exclude|don't move|except(?: for)?|leave) (?:the )?(.+?)(?: out)?")
_NUMBERS = {"one": 1, "first": 1, "two": 2, "second": 2, "three": 3, "third": 3, "four": 4, "fourth": 4,
            "five": 5, "fifth": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
_CHANGED = "The list changed. I haven't moved anything new. Ask me again to review the new list."
_RETRY = "Say “resume the move” to review what's left without opening anything twice."


def without(items, said):
    """Return the selected rows after a numbered or named omission. Never guess at a partial match."""
    what = _LEAVE.fullmatch(words(said))[1]
    if what in ("tabs", "pages", "files", "documents"):
        return [d for d in items if ("url" in d) != (what in ("tabs", "pages"))]
    out = set()
    for part in re.split(r", *| and ", what):
        number = re.sub(r"^(?:numbers?|items?|tabs?|pages?|files?) | (?:one|tab|page|file)$", "", part)
        n = int(number) if re.fullmatch(r"\d{1,3}", number) else _NUMBERS.get(number)
        if n and 1 <= n <= len(items):
            out.add(n - 1)
            continue
        fits = {i for i, d in enumerate(items) if part in {d["app"].casefold(), d.get("title", "").casefold(),
                d.get("name", "").casefold(), Path(d.get("name", "")).stem.casefold()}}
        if not fits or not part:
            return None
        out.update(fits)
    return [d for i, d in enumerate(items) if i not in out]


@dataclass
class Plan:
    trip: str
    link: str
    pull: bool
    digest: str
    items: list
    unsaved: list
    missed: bool
    retry: bool = False


class MoveToOther:
    def __init__(self, brain, other):
        self.brain, self.other = brain, other
        self.eyes = Inventory(brain, other)
        self.transfer = Transfer(other, self.eyes)
        self.file = self.eyes.workspace / ".jarvis_move.json"
        self.big = int((brain.cfg.raw.get("move_to_other") or {}).get("large_mb", 25)) * 1_000_000
        self.offered = self.interrupted = None
        self.next_check = 0
        self.reminded = False
        self.waiting = self._load()

    def _today(self):
        return datetime.fromtimestamp(self.other.clock()).date().isoformat()

    def _load(self):
        try:
            if self.file.exists():
                saved = json.loads(self.file.read_text(encoding="utf-8"))
                if saved["day"] == self._today() and (self.other.link or {}).get("key"):
                    if hmac.compare_digest(saved["seal"], self.other._seal(fingerprint([saved["day"], saved["plan"]]))):
                        return saved
                self.file.unlink()
        except (KeyError, TypeError, OSError, ValueError):
            pass
        return None

    def forget(self):
        self.waiting = self.offered = self.interrupted = None
        self.file.unlink(missing_ok=True)
        if self.brain.stage:
            self.brain.stage.forget_card(_KEY)

    def _link(self):
        o = self.other
        if not o.link or not o.link.get("work") or not o.link.get("key") or not o._them or not o._only_them():
            o.ready()  # the existing explanation when linking is incomplete
            raise CantDo("I can't verify the link.")
        return o._seal(f"move {o.me} {o._them} {o.link['other']}")

    def _local(self):
        b = self.brain
        return not (b.away_speaker or b.on_schedule or b.perhaps_not_me or b.always_allow.standing_in
                    or getattr(self.other.from_there, "on", False) or b.actions.last_moment.source == "computer")

    def _keep(self, plan):
        saved = {"day": self._today(), "plan": vars(plan)}
        saved["seal"] = self.other._seal(fingerprint([saved["day"], saved["plan"]]))
        self.file.parent.mkdir(parents=True, exist_ok=True)
        file_io.write(self.file, json.dumps(saved), replace=True)
        self.waiting, self.reminded, self.next_check = saved, False, 0
        return "I'll let you know when it's on today. I'll show you the list again before anything goes."

    def check_later(self):
        """Never put an old request back on the wire. Offer a fresh review when the peer is reachable."""
        now = self.other.clock()
        if now < self.next_check:
            return
        self.next_check = now + 20
        if self.interrupted and now >= self.interrupted[0]:
            self.interrupted = None
        for key, receipt in list(self.transfer.receipts.items()):
            if now >= receipt.until:
                self.transfer.receipts.pop(key, None)
        if not self.waiting:
            return
        if self.waiting["day"] != self._today() or not self.other.link:
            self.forget()
            return
        if not self.reminded and not self.other.hold():
            try:
                self.other.ready()
                if self._link() != self.waiting["plan"]["link"]:
                    self.forget()
                    return
            except (NoSyncthing, CantDo):
                return
            self.reminded = True
            self.other.announce("Your other computer is ready. Say “resume the move” to review it.")

    def answers(self, text):
        a = self.brain.actions
        return a.awaiting() and a.pending.about == _KEY and _LEAVE.fullmatch(words(text))

    def begin(self, text):
        a = self.brain.actions
        if a.pending and a.pending.about == _KEY and not self.answers(text) and not plain_answer(text):
            a.moved_on()

    def handle(self, text):
        kind = move_request(_request(text).casefold(), self.other.shared.mac)
        if not kind:
            return None
        if not self._local():
            return "Ask me at one of your linked computers so I can show you the list."
        self.brain.actions.moved_on()
        try:
            link = self._link()
            if kind == "resume":
                return self._resume(link)
            self.interrupted = None
            offline = ""
            try:
                self.other.ready()
            except Offline as e:
                offline = str(e)
            trip = secrets.token_hex(8)
            if kind == "bring":
                if offline:
                    return self._review(Plan(trip, link, True, "", [], [], False), offline)
                return self._list(trip, link)
            review = self.eyes.look().review()
            return self._review(Plan(trip, link, False, fingerprint(review), **review), offline)
        except (CantDo, NoSyncthing) as e:
            return str(e)
        except (ActionError, KeyError, ValueError, OSError, RuntimeError, ImportError):
            return "I couldn't check the whole list. Nothing moved."

    def _resume(self, link):
        self.other.ready()
        if self.interrupted and self.other.clock() < self.interrupted[0]:
            plan = self.interrupted[1]
        elif self.waiting and self.waiting["day"] == self._today():
            plan = Plan(**self.waiting["plan"])
        else:
            return "I don't have a move waiting. Ask me for a new one."
        if plan.link != link:
            return "That was for a different link. Ask me for a new list."
        if not plan.digest:
            return self._list(plan.trip, link)
        return self._review(plan)

    def _list(self, trip, link):
        def received(done):
            if done.get("failed") or not done.get("review"):
                return "I couldn't see what was open there."
            review = done["review"]
            return self._review(Plan(trip, link, True, fingerprint(review), **review))
        return self.other._send("move", received, op="list", trip=trip)

    def _review(self, plan, offline=""):
        stage, a = self.brain.stage, self.brain.actions
        items = plan.items
        if not stage or stage.presenting or stage.shared:
            return "I need a private display to show the list. Nothing moved."
        body, lead, total = [], [], 0
        for i, d in enumerate(items, 1):
            if "url" in d:
                line = f"{label(d['title'])} · {label(d['url'])}"
            else:
                line = f"{label(d['name'])} · {size(d['size'])}"
                if d["root"]:
                    line += " · shared, open in place"
                else:
                    total += d["size"]
                    line += " · copy"
            body.append(f"{i}. `{line}` · {label(d['app'])}" + (" · in front" if d["front"] else ""))
        if plan.unsaved:
            body.append("\nLeft open — save first")
            body.extend(f"- `{label(s)}`" for s in plan.unsaved)
            lead.append(f"Please save {unkept(', '.join(plan.unsaved))} first if you want to include them. I've left them open.")
        if plan.missed:
            body.append("I left out protected pages and anything I couldn't check.")
        if not items and not (offline and plan.pull):
            return " ".join(lead + ["I found no saved documents or ordinary pages I could move."])
        if plan.retry:
            body.append("\nAnything already opened in this move will be skipped.")
        elif items:
            body.append("\nSay “leave out number two” or “skip the files”, then check the list again. Nothing closes.")
        else:
            body.append("I can check what's open there once it's back online today.")
        title = "Bring work here" if plan.pull else f"Move work to {self.other.them}"
        contents = shown("\n".join(body))
        stage.put_up(title, unkept(contents), kind="tabs", key=_KEY, private=True)
        card = stage.card
        if not card or card.get("text") != contents or card.get("key") != _KEY or "card" not in stage.open:
            return "I couldn't show you the complete list. Nothing moved."
        if items:
            lead.append(f"I've listed {how_many(len(items), 'item')} on your display." + ("" if plan.retry else " You can leave things out."))
        if offline:
            question = "Shall I keep this list here until it's on today?" if items else "Shall I remind you when it's on today?"
            lead.insert(0, offline)
        else:
            where = "here" if plan.pull else f"on {self.other.them}"
            amount = f"copy {size(total)} and " if total and total >= self.big else ""
            question = f"Shall I {amount}open {'the rest' if plan.retry else 'these'} {where}?"
        agreed = False

        def current():
            return (self._local() and stage.card is card and not stage.presenting and not stage.shared and "card" in stage.open
                    and card["text"] == contents and self.brain.history and self.brain.history.last().endswith(question))

        def adjust(text):
            nonlocal agreed
            if not current():
                a._drop_pending()
                return "That review is no longer current. Nothing moved."
            if self.answers(text):
                selected = without(items, text)
                if selected is None or plan.retry:
                    return "I couldn't make that change. " + question
                a._drop_pending()
                if not selected:
                    stage.forget_card(_KEY)
                    return "Nothing left to move."
                return self._review(replace(plan, items=selected), offline)
            agreed = plain_answer(text) == "yes" and not re.search(r"\b(close|shut|delete|discard)\b", words(text))
            if not agreed:
                stage.forget_card(_KEY)
            return None

        def run():
            nonlocal agreed
            if not agreed or not current():
                return "That review is no longer current. Nothing moved."
            agreed = False
            stage.forget_card(_KEY)
            try:
                if self._link() != plan.link:
                    return "The computer link changed. Nothing moved."
                if offline:
                    return self._keep(plan)
                return self._go(plan)
            except Offline as e:
                return self._review(plan, str(e))
            except (CantDo, NoSyncthing) as e:
                return str(e)
            except (ActionError, OSError, KeyError, ValueError, RuntimeError):
                return "I couldn't verify the move. Please check both computers."

        a._ask(question, run, about=_KEY, themselves=True)
        a.pending.adjust = adjust
        return " ".join([*lead, question])

    def _go(self, plan):
        o = self.other
        o.ready()
        check(plan.items)
        if self.waiting and self.waiting["plan"]["trip"] == plan.trip:
            self.waiting = None
            self.file.unlink(missing_ok=True)

        def report(done):
            self.transfer.expected = None
            if done.get("lost"):
                self.interrupted = o.clock() + MISSED_FOR, replace(plan, retry=True)
                return "I didn't hear how far the move got. " + _RETRY
            if done.get("changed"):
                return _CHANGED
            if not done.get("moved"):
                self.interrupted = o.clock() + MISSED_FOR, replace(plan, retry=True)
                return "I couldn't finish the move. " + _RETRY
            self.interrupted = None
            where = "here" if plan.pull else f"on {o.them}"
            said = f"Your work is open {where}. Nothing closed."
            if done["copies"]:
                said += " The copies are in a new Work folder in Downloads."
            if done["pages"]:
                said += " A page is asking you to sign in." if done.get("signin") else " You may need to sign in again. I only moved the web addresses."
            if not done["focus"]:
                said += " I couldn't bring your original tab to the front."
            return said

        if plan.pull:
            self.transfer.expected = plan.trip, fingerprint(plan.items)
            return o._send("move", report, op="bring", trip=plan.trip, digest=plan.digest,
                           versions=[d["version"] for d in plan.items], retry=plan.retry)
        work = self.eyes.look()
        if plan.digest != fingerprint(work.review()) or [item for item in work.items if item in plan.items] != plan.items:
            return _CHANGED
        return self.transfer.send(work, plan.items, plan.trip, report, plan.link, retry=plan.retry)

    def returning(self, message):
        return self.transfer.returning(message)

    def receive(self, m):
        """The only incoming operations. Never interpret a title or a filename as something the user said."""
        o = self.other
        try:
            if o.visiting() or not re.fullmatch("[0-9a-f]{16}", m["trip"]) or self.brain.stage and (self.brain.stage.presenting or self.brain.stage.shared):
                raise CantDo("I can't move work right now.")
            if m["op"] == "open":
                return self.transfer.receive(m)
            if m["op"] == "list":
                review = self.eyes.look().review()
                o.ready()
                self.transfer._check_guest()
                self.offered = m["trip"], fingerprint(review), o.clock() + MISSED_FOR, self._link()
                return {"review": review}
            if m["op"] == "bring" and self.offered and self.offered[:2] == (m["trip"], m["digest"]) and o.clock() < self.offered[2]:
                work = self.eyes.look()
                items = [d for d in work.items if d["version"] in m["versions"]]
                if fingerprint(work.review()) != m["digest"] or [d["version"] for d in items] != m["versions"]:
                    return {"changed": True}
                result = []
                self.transfer.send(work, items, m["trip"], result.append, self.offered[3], back=True, retry=m["retry"])
                if result:
                    return {k: v for k, v in result[0].items() if k in ("moved", "copies", "pages", "focus", "signin")}
        except (ActionError, OSError, NoSyncthing, KeyError, TypeError, ValueError, RuntimeError):
            pass  # never log a path, URL, title or raw OS error
        raise CantDo("I couldn't verify this move.")
