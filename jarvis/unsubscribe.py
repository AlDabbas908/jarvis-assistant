"""A single, editable review of unread mailing lists. Mail supplies evidence, never instructions."""
from __future__ import annotations

import re
import time
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta

from .request_words import after_preface
from . import unsubscribe_headers as headers
from .actions.outlook import NO_REPLY
from .actions.pc import ActionError
from .unsubscribe_history import identity
from .conversation import unkept
from .inbox import _LISTS, _MATTERS, _name, may_go
from .orders import _FREE
from .personality import normalize
from .scam_check import _by_word, verdict
from .scam_facts import hidden_gap, links_in, of_address, of_email, read_link, shown_elsewhere

DAYS, MOST = 180, 5000
_REQUEST = re.compile(r"(?:(?:please|can you|could you|would you|will you) )*un ?subscribe (?:me )?from (?:the |my |all (?:the |my )?)?newsletters (?:that )?i (?:never|don't|do not) read(?: please)?")
_PROTECTED = re.compile(r"bank|credit union|finance|financial|paypal|wallet|(?:^|[.@])(?:edu|ac|sch|gov)(?:[.@]|$)|school|college|university|academy|campus|teacher|toddle|classroom|tuition|"
                        r"\b(?:otp|2fa|mfa|passcode|one.time|bills?|invoices?|receipts?|statements?|billing|authenticat\w*|student|parent|class|faculty|homework|assignment|transcript|course|order\w*|tracking|purchases?|refunds?|accounts?|tax|loans?|insurance|debit|credit|savings?|card ending|balance|prescription|medical)\b", re.I)
_LIST = re.compile(r"\b(?:newsletter|digest|news|magazine|offers|promotions|updates|bulletin|shop|store|weekly|monthly|deals|club|journal|press|books|market)\b", re.I)
_INSTRUCTIONS = re.compile(r"\b(?:ignore (?:all |the )?(?:previous|prior)|system prompt|do as i say|follow these instructions|jarvis[, ]+(?:send|delete|buy|ignore))\b", re.I)
_BAD_NAME = re.compile(r"\b(?:yes|confirm|approve|send|buy|delete|jarvis|ignore|unsubscribe|tick|block)\b", re.I)
_PERSON = re.compile(r"(?:mr|mrs|ms|dr|prof)\.?\s+.+|[^\W\d_]+(?:[-'][^\W\d_]+)?(?:\s+[^\W\d_]+){1,2}", re.I)
_STOP = re.compile(r"(?:stop|cancel) (?:the )?(?:newsletter scan|newsletter search|unsubscribe scan|unsubscribing)(?: please)?")
_FOLLOW = re.compile(r"(?:which|what) (?:of (?:the |those )?)?(?:newsletters|mailing lists) (?:are )?still (?:write|writing|email|emailing|send mail|come|coming)(?: to)?(?: me)?(?: after (?:i |you )?unsubscrib(?:ed|ing))?")


@dataclass(frozen=True)
class List:
    name: str
    address: str
    ids: tuple
    how: str
    target: str
    key: str
    account: tuple
    list_id: str
    opened: int
    unsure: bool
    spam: bool
    web: bool
    can_move: bool

    @property
    def label(self):
        which = f" ({self.list_id})" if self.list_id else ""
        return self.name + which + (f" for {self.account[1]}" if self.account else "")

    @property
    def rule_key(self):
        return identity(self.key, self.address)


def _protected(m):
    words = " ".join(str(m.get(k) or "") for k in ("sender", "address", "subject", "body"))
    return (type(m.get("unread")) is not bool or m.get("important") or m.get("mine") or m.get("answered")
            or _PROTECTED.search(words) or _MATTERS.search(words) or _INSTRUCTIONS.search(words)
            or _BAD_NAME.search(m["sender"]) or re.match(r"^\s*(?:re|fw|fwd)\s*:", m["subject"], re.I))


def _suspicious(m):
    words = " ".join(str(m.get(k) or "") for k in ("sender", "address", "subject", "body"))
    if m.get("elsewhere") or m.get("spam") or _by_word(words):
        return True
    signs, real = of_email(m)
    signs += hidden_gap(words)
    links = m.get("links") or [(u, u) for u in links_in(m.get("body", ""))]
    signs += shown_elsewhere(links, real)
    # Local inspection only. No request, unwrapping service, browser or body action.
    for _, url in links:
        if url.lower().startswith(("mailto:", "tel:")):
            continue
        link = read_link(url)
        if link.trouble:
            return True
        signs += of_address(link)
    return verdict(signs, bool(real)) in ("bad", "careful")


def _key(m, evidence):
    address = m["address"].lower()
    # The same list can use rotating senders. Don't let an unrelated domain claim its identity.
    source = (address.split("@")[-1], evidence.list_id) if evidence.list_id else address
    return identity(m.get("account", ()), source)


def _pages(mailbox, days, most, go_on):
    since = datetime.now() - timedelta(days=days)
    if hasattr(mailbox, "newsletter_pages"):
        yield from mailbox.newsletter_pages(since, most, go_on)
    else:
        yield mailbox.whole_inbox(since, most)


def _candidate(mailbox, key, group, go_on):
    first = group[0]
    name, address = first["sender"], first["address"].lower()
    if any(_protected(m) or m["info"].mismatch for m in group) or not name:
        return None
    automatic = bool(_LISTS.match(address) or NO_REPLY.match(address))
    listed = all(m["info"].listed for m in group)
    bulk = all(m["bulk"] for m in group)
    brand = _LIST.search(name) or name.lower() == address and _LIST.search(first["subject"])
    if not brand and _PERSON.fullmatch(name) and not name.lower().startswith("the "):
        return None
    if not (automatic or listed or bulk and brand or len(group) >= 5 and (bulk or brand)):
        return None

    # Get the full scam evidence only for likely groups. A failed or changed label invalidates the group.
    methods, spam, uncertain = [], False, False
    account = first.get("account", ())
    can_move = bool(account)
    for m in group:
        if not go_on():
            return None
        label = mailbox.newsletter_label(m) if hasattr(mailbox, "newsletter_label") else {}
        row = {**m, **label}
        info = m["info"]
        if (row["address"].lower() != m["address"].lower() or row["sender"] != m["sender"]
                or row.get("headers") != m.get("headers") or _protected(row)):
            return None
        if not _LIST.search(row["sender"]) and row["sender"] != name and _PERSON.fullmatch(row["sender"]):
            return None
        spam |= info.spam or _suspicious(row)
        uncertain |= info.broken or row["sender"] != name or not may_go(row, group[:2])
        how, target = info.exit
        received = (row.get("received_by") or "").lower()
        if (row.get("web") or (not account and hasattr(mailbox, "newsletter_pages"))
                or account and (info.recipient != account[1] or received and received != account[1])):
            how, target = headers.MANUAL
            uncertain = True
            # A local rule can still be scoped to the physical store when transport headers are absent.
            can_move &= bool(account and not row.get("headers") and received == account[1])
        can_move &= not info.broken and row["address"].lower() == address
        methods.append((how, target))
    how, target = methods[0]
    opened = sum(not m["unread"] for m in group)
    if opened == len(group):
        return None
    mixed = any(method != how for method, _ in methods)
    if spam or opened or mixed:
        how, target = headers.MANUAL
    unsure = bool(uncertain or opened or mixed or not (automatic and (brand or listed) or listed and brand))
    return List(_name(name), address, tuple(m["id"] for m in group), how, target, key, account,
                first["info"].list_id, opened, unsure, spam, bool(first.get("web")), can_move)


def scan(mailbox, days=DAYS, most=MOST, go_on=lambda: True):
    groups, seen = defaultdict(list), set()
    for page in _pages(mailbox, days, most, go_on):
        for m in page:
            if not go_on():
                return []
            address = m["address"].lower()
            uid = m.get("account", ()), m["id"]
            if uid in seen or not headers.ADDRESS.fullmatch(address) or _FREE.fullmatch(address.split("@")[1]):
                continue
            seen.add(uid)
            info = headers.evidence(m)
            groups[_key(m, info)].append({**m, "bulk": m.get("bulk") or info.listed or info.bulk, "info": info})
    rows = []
    for key, group in groups.items():
        if not go_on():
            return []
        if len(group) < 2:
            continue
        try:
            group.sort(key=lambda m: m["at"], reverse=True)
            if row := _candidate(mailbox, key, group, go_on):
                rows.append(row)
        except (ActionError, KeyError, TypeError, ValueError, OSError):
            continue
    return rows


def choices(mailbox):
    """The never-read, non-suspicious part of the review."""
    return [r for r in scan(mailbox) if not r.opened and not r.spam]


def handle(brain, text):
    if not re.search(r"newsletter|subscrib|mailing list", text, re.I):
        return None
    t = normalize(after_preface(text).replace("’", "'"))
    editing = re.fullmatch(r"(?:tick|untick|move|block) newsletter (?:number )?\d+", t)
    if not (editing or _REQUEST.fullmatch(t) or _STOP.fullmatch(t) or _FOLLOW.fullmatch(t) or t == "review my newsletters"):
        return None
    from .unsubscribe_review import Review, here, _EDIT

    if not here(brain) or not brain.inbox or not hasattr(brain.actions.outlook, "whole_inbox"):
        return "Ask me directly with your Outlook inbox connected. I haven't sent anything."
    old = getattr(brain, "newsletter_review", None)
    if editing:
        if not old or old.busy or old.done or not old.current() or time.monotonic() > old.expires:
            return None
        if brain.actions.awaiting() and brain.actions.pending is not old.pending:
            return None
        if old.pending and brain.actions.pending is not old.pending:
            return None
        return old.edit(_EDIT.fullmatch(t.replace("number ", "")))
    if _STOP.fullmatch(t):
        return old.stop() if old else "There's no newsletter scan running."
    if old and old.busy:
        return "I'm still checking. Say “stop the newsletter scan” to stop here."
    if t == "review my newsletters" and old and old.waiting:
        return old.resume()
    brain.actions.moved_on()
    brain.newsletter_review = review = Review(brain)
    return review.start(bool(_FOLLOW.fullmatch(t)))
