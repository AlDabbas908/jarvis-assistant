"""A month of receipts from one mailbox. Orders owns the only reader and serialises both kinds of look.

There is no scheduled job here. Once asked, a month can also be brought up to date by a matching
Orders look. Changing or deleting permission invalidates even a result already on its way back.
"""
from __future__ import annotations

import copy
import json
import re
import threading
import time
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path

from . import file_io
from .actions.pc import ActionError
from .conversation import unkept
from .orders import MOST_USED, _ADDRESS, _NoMailbox, _host
from .receipt_mail import Reading
from .receipts import SORTS, can_count, fingerprint, intact, name, purchases
from .spending_card import Report
from .spending_words import SCOPE, Query, correction, permission, said, understand

_SETTINGS = {"mailbox": "", "active": False, "declined": "", "omit": [], "shops": {}, "types": {}, "confirmed": {}}
_LIMIT = "Your ChatGPT plan is nearly used up, so I haven't looked."
_FAILED = "I couldn't check those receipts just now."
_WHICH = "Type “look for my receipts in” followed by the email address connected to your ChatGPT."
_SAVED = "I couldn't save the change on this computer."
_DAMAGED = "I can't read my saved receipts, so I've left the file alone."


def _start(month: date):
    return datetime.combine(month, datetime.min.time())


def _end(month: date):
    return _start((month + timedelta(days=32)).replace(day=1))


class Spending:
    def __init__(self, orders, path: Path | None = None, *, brain=None, clock=time.monotonic):
        self.orders, self.path, self.brain, self.clock = orders, path, brain, clock
        self.now = orders.now if orders else datetime.now
        self.settings = copy.deepcopy(_SETTINGS)
        self.months: dict[str, dict] = {}
        self.tell = lambda text: None  # one short line when ready, never figures
        self.card = self.report = self._offer = self._pick = None
        self.aloud = self.trouble = ""
        self._until, self._row, self._token, self._generation = 0, 0, 0, 0
        self._worker = None
        self._lock = threading.RLock()
        self._load()
        if orders:
            orders.spending = self

    @property
    def stage(self):
        return getattr(self.brain, "stage", None)

    def _private(self):
        return not (getattr(getattr(self.brain, "show_off", None), "covered", False) or getattr(self.stage, "presenting", False)
                    or getattr(getattr(self.stage, "lock", None), "up", False))

    # ---------- kept in one place ----------
    def _load(self):
        try:
            if not self.path or not self.path.exists():
                return
            data = json.loads(self.path.read_text(encoding="utf-8"))
            settings = {k: data["settings"].get(k, default) for k, default in self.settings.items()}
            if not all(isinstance(v, type(_SETTINGS[k])) for k, v in settings.items()):
                raise ValueError
            if settings["mailbox"] and not (re.fullmatch(_ADDRESS, settings["mailbox"]) and _host(settings["mailbox"])):
                raise ValueError
            if any(c not in SORTS for c in [*settings["shops"].values(), *settings["types"].values()]):
                raise ValueError
            keys = [*settings["shops"], *settings["types"], *settings["omit"], *settings["confirmed"], *settings["confirmed"].values()]
            if any(not re.fullmatch(r"[a-f0-9]{32}", k) for k in keys):
                raise ValueError
            months = dict(data["months"])
            if not settings["mailbox"] and (settings["active"] or months):
                raise ValueError
            for key, value in months.items():
                day = date.fromisoformat(key)
                if day.day != 1 or not _start(day) <= datetime.fromisoformat(value["through"]) <= _end(day):
                    raise ValueError
                if not isinstance(value["missing"], list) or not isinstance(value["events"], list) or not isinstance(value["more"], bool):
                    raise ValueError
                if any(not re.fullmatch(r"[a-f0-9]{32}", k) for k in value["missing"]):
                    raise ValueError
                for group in ("events", "review"):
                    for r in value.get(group, []):
                        if not intact(r, pending=group == "review"):
                            raise ValueError
                        date.fromisoformat(r["day"])
                        datetime.fromisoformat(r["at"])
            self.settings, self.months = settings, months
        except (ValueError, KeyError, TypeError, OSError, AttributeError):
            self.trouble = _DAMAGED

    def _save(self):
        if self.path:
            if not self.months and self.settings == _SETTINGS:
                self.path.unlink(missing_ok=True)
                return
            self.path.parent.mkdir(parents=True, exist_ok=True)
            new = self.path.with_name(self.path.name + ".new")
            try:
                new.write_text(json.dumps({"settings": self.settings, "months": self.months}, ensure_ascii=False), encoding="utf-8")
                new.replace(self.path)
            finally:
                new.unlink(missing_ok=True)

    def _forget_card(self):
        self.card = self.report = self._pick = self._offer = None
        self.aloud, self._row = "", 0
        if self.stage:
            self.stage.forget_card("spending")

    def wipe(self):
        with self._lock:
            self._token += 1
            self._generation += 1
            self.settings, self.months, self.trouble = copy.deepcopy(_SETTINGS), {}, ""
            self._forget_card()
            if self.path:
                self.path.unlink(missing_ok=True)
                self.path.with_name(self.path.name + ".new").unlink(missing_ok=True)

    def snapshot(self):
        with self._lock:
            return self._generation, copy.deepcopy(self.settings)

    def _set(self, **changes):
        before = self.settings
        self.settings = {**before, **changes}
        try:
            self._save()
        except OSError:
            self.settings = before
            raise

    def restore(self, was, left):
        with self._lock:
            if self.snapshot() != left:
                raise ActionError("Your receipt settings have changed since.")
            self._token += 1
            if not was[1]["mailbox"]:
                self.months = {}
            self._set(**was[1])
            if self.settings["active"] and self.report and self._private():
                self._show(self.report.query)
                if self.stage:
                    self.stage.put_up(**self.card)
            else:
                self._forget_card()

    # ---------- the part of the mailbox to read ----------
    def _here(self):
        return self._private() and not self.orders.hold() and not self.orders._stop.is_set()

    def _allowed(self):
        return self._here() and self.orders.used() < MOST_USED

    def _through(self, month):
        info = self.months.get(month.isoformat())
        return datetime.fromisoformat(info["through"]) if info else _start(month)

    def window(self, asked, now, orders_address, since):
        """Called inside Orders._looking, so a second request can see if the first already covered it."""
        with self._lock:
            box = self.settings["mailbox"]
            if not box or not self.settings["active"]:
                return None
            today = now.date().replace(day=1)
            month, token = asked or (today, self._token)
            start, end = self._through(month), min(now.replace(microsecond=0), _end(month))
            if token != self._token or start >= end:
                return None
            both = box == orders_address and month == today and since is not None and since >= start
            if not asked and (not both or month.isoformat() not in self.months):
                return None
            if not self._allowed():
                return None
            info = self.months.get(month.isoformat(), {})
            known = [e["id"] for group in ("events", "review") for e in info.get(group, [])] + info.get("missing", [])
            bus = getattr(self.stage, "bus", None)
            show = getattr(bus, "show_number", None)

            def live():
                return (self._token == token and self.settings["active"] and self.settings["mailbox"] == box
                        and getattr(bus, "show_number", None) == show and self._here())
            return Reading(box, start, end, token, both, known, live)

    def take(self, reading: Reading, proposals: list):
        events, missing, review = reading.checked(proposals)
        key = reading.start.date().replace(day=1).isoformat()
        with self._lock:
            if not reading.live():
                return
            before = self.months
            old = before.get(key, {})
            # Remember an exact sender for subsequent verified receipts, never for another row already on the card.
            for r in review:
                if r["why"] == "sender" and r["sender"] in self.settings["confirmed"].values():
                    r["remembered"] = True
            self.months = {**before, key: {"through": reading.end.isoformat(), "events": old.get("events", []) + events,
                                           "review": old.get("review", []) + review,
                                           "missing": old.get("missing", []) + missing, "more": reading.more or old.get("more", False)}}
            try:
                self._save()
            except OSError:
                self.months = before
                raise

    def _needed(self, q: Query):
        now = self.now()
        for month in [q.month] + ([q.previous] if q.compare else []):
            through = self._through(month)
            if through < _end(month) and (month.isoformat() not in self.months or now >= _end(month) or now - through >= self.orders.every):
                yield month

    def _rows(self, review=None):
        events = [r for info in self.months.values() for r in info["events"]]
        omit, shops, types = set(self.settings["omit"]), self.settings["shops"], self.settings["types"]
        confirmed = self.settings["confirmed"]
        for key, info in self.months.items():
            for r in info.get("review", []):
                if can_count(r) and (confirmed.get(r["id"]) == r["sender"] or r.get("remembered") and r["sender"] in confirmed.values()):
                    events.append(r)
                elif review is not None:
                    review.append({**r, "category": shops.get(fingerprint(name(r["shop"])), r["category"])})
            if review is not None:
                # Older files and unreadable plugin results have only a fingerprint and a month.
                review.extend({"id": k, "why": "unread", "day": key[:7], "at": "", "shop": "Unknown shop", "category": "", "amount": 0}
                              for k in info["missing"])
        all_rows = purchases(events, review=review, confirmed=confirmed)
        for r in all_rows:
            default = shops.get(fingerprint(name(r["shop"])), r["category"])
            r["category"] = next((types[i] for i in r["ids"] if i in types), default)
        return [r for r in all_rows if omit.isdisjoint(r["ids"])]

    def _show(self, q: Query, note=""):
        review = []
        rows = self._rows(review)
        omit = set(self.settings["omit"])
        self.report = Report(q, rows, self.months, [r for r in review if r["id"] not in omit])
        self.card = self.report.card(note)
        self._until, self._row, self._pick = self.clock() + 180, 0, None
        if q.aloud:
            self.aloud = unkept(self.report.aloud())
        details = " ".join(self.report.notes)
        return " ".join(filter(None, ("Your spending is on the card." if self.stage else "I've added up the receipts. Say “read the totals aloud” to hear them.", note, details)))

    def _ask(self, q: Query):
        if self._worker and self._worker.is_alive():
            return "I'm still working on your receipts."
        if self.trouble:
            why, self.trouble = self.trouble, ""
            return why
        needed = list(self._needed(q))
        notice = ""
        if needed and not self._allowed():
            notice = _LIMIT if self.orders.used() >= MOST_USED else "I can't check your mailbox just now."
            if q.month.isoformat() not in self.months:
                return notice
            needed = []
        if not needed and not q.sheet:
            return self._show(q, notice)
        group = getattr(getattr(self.brain, "deeds", None), "group", "")
        self._worker = threading.Thread(target=self._work, args=(q, needed, self._token, group, notice), name="receipts", daemon=True)
        self._worker.start()
        if q.sheet:
            return notice + " I'll use the receipts I already have." if notice else "I'll put those receipts in a spreadsheet."
        return f"I'm checking {needed[0]:%B}'s receipts." + (" Ask me to read the totals aloud when I'm done." if q.aloud else "")

    def _work(self, q: Query, needed, token, group, notice):
        try:
            for month in needed:
                if not self._allowed():
                    break
                self.orders.look(receipts=(month, token))
                if month.isoformat() not in self.months:
                    break
            if q.month.isoformat() not in self.months:
                return self._done(token, _LIMIT if self.orders.used() >= MOST_USED else _FAILED)
            with self._lock:
                if token != self._token or not self._private():
                    return
                if q.compare and q.previous.isoformat() not in self.months and self.orders.used() >= MOST_USED:
                    notice = _LIMIT
                words = self._show(replace(q, aloud=False, sheet=False), notice)
                report = self.report
                if self.stage:
                    self.stage.put_up(**self.card)
            if q.sheet:
                if not report.rows and not report.then:
                    return self._done(token, " ".join(["There are no counted purchases to put in a spreadsheet.", *report.notes]))
                writer = getattr(getattr(self.brain, "maker", None), "writer", None)
                folder = getattr(writer, "folder", None) or self.path.parent
                made = report.write(folder, valid=lambda: token == self._token and self._here())
                if self.brain:
                    self.brain.deeds.finished("made your spending spreadsheet", [str(made)], group=group)
                words = " ".join([f"I saved {made.name} in {folder.name}.", *report.notes])
            self._done(token, words)
        except _NoMailbox:
            self._done(token, "I couldn't verify that mailbox through your ChatGPT mail plugin.")
        except ImportError:
            self._done(token, "I need XlsxWriter to make a spreadsheet on this computer.")
        except Exception as e:
            self._done(token, file_io.message(e, "I couldn't save that spreadsheet.") if q.sheet else _FAILED)

    def _done(self, token, words):
        if token == self._token and self._private() and not self.orders._stop.is_set():
            try:
                self.tell(words)
            except Exception:
                self.trouble = "I couldn't tell you when the receipts were ready."

    # ---------- by voice ----------
    def begin(self, text: str):
        """Even an intervening request answered by another feature ends a question about access."""
        offer = self._offer
        if offer and (self.clock() >= offer[2] or not permission(said(text), True)):
            self._offer = None
        if self.report and self.clock() < self._until:
            t = said(text)
            if not (correction(t) or understand(t, self.now().date(), self.report.query) or t in ("undo that", "undo")):
                self._until, self._pick = 0, None

    def _which(self, q):
        other = self.orders.settings["mailbox"]
        if not other or fingerprint(other) == self.settings["declined"] or self.settings["mailbox"]:
            self._offer = ("", q, self.clock() + 75)
            return _WHICH
        self._offer = (other, q, self.clock() + 75)
        return "May I use the mailbox you chose for orders to add up your receipts too?"

    def _permit(self, what, address):
        offer, self._offer = self._offer, None
        if what == "stop":
            self._set(active=False)
            self._token += 1
            self._forget_card()
            return "I've stopped looking for receipts. You can delete what I kept under What I know about you."
        if what == "answer":
            if address == "no" and not (offer and offer[0]):
                return "I won't look."
            if not offer or not offer[0] or self.orders.settings["mailbox"] != offer[0]:
                return _WHICH
            if address == "no":
                self._set(declined=fingerprint(offer[0]))
                return "I won't use that mailbox for spending."
            address = offer[0]
        if not re.fullmatch(_ADDRESS, address) or not _host(address):
            return _WHICH
        if self.settings["mailbox"] and address != self.settings["mailbox"]:
            return "Delete Spending under What I know about you before choosing a different mailbox."
        first = not self.settings["mailbox"]
        self._set(mailbox=address, active=True, declined="")
        return (SCOPE + " " if first else "") + self._ask(offer[1] if offer else Query(self.now().date().replace(day=1)))

    def _count(self, n, shop):
        review, offset = self.report.review, len(self.report.rows)
        if not review:
            return "There aren't any receipts waiting to be counted."
        if shop:
            matches = [i for i, r in enumerate(review, offset + 1)
                       if name(shop) == name(r["shop"]) or re.search(rf"\b{re.escape(shop)}\b", r["shop"], re.I)]
            if not matches:
                return "I couldn't find that shop under Not counted."
            n = matches[0] if len(matches) == 1 else 0
        elif not n:
            n = self._row or (offset + 1 if len(review) == 1 else 0)
        if not n:
            self._pick = "count"
            return "Which row under Not counted?"
        if not offset < n <= offset + len(review):
            return "Choose a row under Not counted."
        row = review[n - offset - 1]
        self._pick = None
        if not can_count(row):
            return "I can't count it without a verified shop, amount and currency."
        self._set(confirmed={**self.settings["confirmed"], row["id"]: row["sender"]})
        self._show(replace(self.report.query, aloud=False))
        return "I've counted it and I'll remember that sender. Say “undo that” to take it back."

    def _change(self, n, change):
        rows = self.report.rows
        change = change or self._pick
        if change and change.startswith("count"):
            return self._count(n, change[5:].strip())
        if not rows and not self.report.review:
            return "There are no purchases on that card."
        n = n or self._row
        if not n and len(rows) == 1:
            n = 1
        if not n and self.report.query.biggest and len(self.report.units) == 1 and (big := self.report.biggest[self.report.units[0]]):
            n = rows.index(big[0]) + 1
        if not n:
            self._pick = change
            return "Which row on the spending card?"
        if not 1 <= n <= len(rows) + len(self.report.review):
            return "I can't find that row on the spending card."
        if not change:
            self._row = n
            if n > len(rows):
                return f"Row {n}. Say “that one's fine” to count it." if can_count(self.report.review[n - len(rows) - 1]) else "I couldn't verify that receipt."
            return f"Row {n}. What would you like to change?"
        if n > len(rows):
            if change in SORTS:
                return "I can change the category once it's counted."
            row = {"ids": [self.report.review[n - len(rows) - 1]["id"]]}
        else:
            row = rows[n - 1]
        if change in SORTS:
            shop = name(row["shop"])
            if any(r["category"] != row["category"] and name(r["shop"]) == shop for r in self._rows()):
                self._set(types={**self.settings["types"], **dict.fromkeys(row["ids"], change)})
                answer = f"I've counted just that purchase as {change}."
            else:
                self._set(shops={**self.settings["shops"], fingerprint(shop): change})
                answer = f"I'll count that shop as {change}."
        else:
            self._set(omit=[*self.settings["omit"], *row["ids"]])
            answer = "I've left just that purchase out."
        self._show(replace(self.report.query, aloud=False))
        return answer + " Say “undo that” to put it back."

    def handle(self, text: str, *, here=True) -> str | None:
        with self._lock:
            self.card, self.aloud = None, ""
            self.begin(text)
            t = said(text)
            last = self.report.query if self.report and self.clock() < self._until else None
            permit = permission(t, bool(self._offer))
            change = correction(t) if last else None
            if change == (0, "fine"):
                change = (0, "count") if self._row or self._pick == "count" else None
            q = understand(t, self.now().date(), last)
            if not permit and not change and q is None:
                return None
            if not self._private():
                self._offer = None
                return "That will have to wait."
            if not here:
                self._offer = None
                return "Ask me yourself at this computer for that."
            if isinstance(q, str):
                return q
            if self.trouble == _DAMAGED:
                return self.trouble
            if not self.orders or not self.orders.codex:
                return "I need ChatGPT and the orders reader switched on to check receipts."
            try:
                if permit:
                    return self._permit(*permit)
                if change:
                    return self._change(*change)
                if not self.settings["active"]:
                    return self._which(q)
                return self._ask(q)
            except OSError:
                return _SAVED
            except (ValueError, TypeError, KeyError, AttributeError):
                return _FAILED


def make_spending(cfg, brain):
    workspace = cfg.path(cfg.codex.get("workspace", "./workspace"))
    return Spending(brain.orders, workspace / ".jarvis_spending.json", brain=brain)
