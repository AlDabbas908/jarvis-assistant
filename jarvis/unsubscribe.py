"""A single, editable review of unread mailing lists. Mail supplies evidence, never instructions."""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta

from . import unsubscribe_headers as headers
from .actions.outlook import NO_REPLY
from .actions.pc import ActionError
from .actions.yes_no import confirm_reply
from .inbox import _LISTS, _MATTERS, _name, may_go
from .orders import _FREE
from .personality import normalize
from .scam_check import _by_word, verdict
from .scam_facts import hidden_gap, links_in, of_address, of_email, read_link, shown_elsewhere

DAYS, MOST = 90, 150  # Outlook goes through no more than that in one go (FAR_BACK)
_REQUEST = re.compile(r"(?:please )?unsubscribe (?:me )?from (?:the |my |all (?:the |my )?)?newsletters (?:that )?i (?:never|don't|do not) read(?: please)?")
_PROTECTED = re.compile(r"bank|credit union|finance|financial|paypal|wallet|(?:^|[.@])(?:edu|ac|sch|gov)(?:[.@]|$)|school|college|university|academy|campus|teacher|toddle|classroom|tuition|"
                        r"\b(?:student|parent|class|faculty|homework|assignment|transcript|course|order\w*|tracking|purchases?|refunds?|accounts?|tax|loans?|insurance|debit|credit|savings?|card ending|balance|prescription|medical)\b", re.I)
_LIST = re.compile(r"\b(?:newsletter|digest|news|magazine|offers|promotions|updates|bulletin|shop|store|weekly|monthly|deals|club|journal|press|books|market)\b", re.I)
_INSTRUCTIONS = re.compile(r"\b(?:ignore (?:all |the )?(?:previous|prior)|system prompt|do as i say|follow these instructions|jarvis[, ]+(?:send|delete|buy|ignore))\b", re.I)
_CUT = re.compile(r"(?:not|except|leave out|skip|keep|remove) (?:the )?(.+?)(?: please)?")


@dataclass(frozen=True)
class List:
    name: str
    address: str
    ids: tuple
    how: str
    target: str

    def line(self):
        what = "yours to do" if self.how == "manual" else "one click" if self.how == "post" else f"email {self.target}"
        return f"{self.name} ({self.address}) — {len(self.ids)} received, 0 read — {what}"


def _safe(m, group):
    words = " ".join(str(m.get(k) or "") for k in ("sender", "address", "subject", "body"))
    if (m.get("unread") is not True or m.get("elsewhere") or not may_go(m, group) or _PROTECTED.search(words)
            or _MATTERS.search(words) or _INSTRUCTIONS.search(words) or _by_word(words)):
        return False
    signs, real = of_email(m)
    signs += hidden_gap(words)
    links = m.get("links") or [(u, u) for u in links_in(m.get("body", ""))]
    signs += shown_elsewhere(links, real)
    # Use the scam check's local tests. Don't visit, unwrap through a service or act on a body link.
    for _, url in links:
        if url.lower().startswith(("mailto:", "tel:")):
            continue
        link = read_link(url)
        if link.trouble:
            return False
        signs += of_address(link)
    return verdict(signs, bool(real)) not in ("bad", "careful")


def choices(mailbox):
    groups = defaultdict(list)
    for m in mailbox.whole_inbox(datetime.now() - timedelta(days=DAYS), MOST):
        groups[m["address"].strip().lower()].append(m)
    result = []
    for address, group in groups.items():
        automated = _LISTS.match(address) or (NO_REPLY.match(address) and all(m.get("bulk") for m in group))
        if len(group) < 2 or not headers.ADDRESS.fullmatch(address) or not automated or _FREE.fullmatch(address.split("@")[1]):
            continue
        # No sender with even one read, reply, personal conversation or important message qualifies.
        if not all(m.get("unread") is True and not (m.get("mine") or m.get("answered") or m.get("important")) for m in group):
            continue
        try:
            details = []
            for m in group:
                label = mailbox.newsletter_label(m) if hasattr(mailbox, "newsletter_label") else {}
                row = {**m, **label}
                name = row["sender"]
                if re.search(r"\b(?:yes|confirm|approve|send|buy|delete|jarvis|ignore|unsubscribe)\b", name, re.I):
                    break
                if not _LIST.search(name) and not (name.lower() == address and _LIST.search(row["subject"])):
                    break
                if row["address"].lower() != address or not _safe(row, group):
                    break
                details.append(row)
            else:
                how, target = headers.method(details[0])
                if any(headers.method(m)[0] != how or m["sender"] != details[0]["sender"] for m in details[1:]):
                    how, target = headers.MANUAL
                result.append(List(_name(details[0]["sender"]), address, tuple(m["id"] for m in group), how, target))
        except (ActionError, KeyError, TypeError, ValueError, OSError):
            continue  # changed since the list was read, or impossible to check
    return result


def _match(what, row):
    plain = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
    word = plain(what)
    return bool(word and (word == plain(row.address) or word in plain(row.name) or word in plain(row.address.split("@")[1].split(".")[0])))


def _here(brain):
    return not (brain.on_schedule or getattr(brain, "away_speaker", None) or getattr(brain, "perhaps_not_me", False)
                or getattr(getattr(brain, "always_allow", None), "standing_in", False)
                or brain.actions.last_moment.source == "computer" or brain.actions._locked())


class Review:
    def __init__(self, brain):
        self.brain, self.runner = brain, brain.actions
        self.mailbox = self.runner.outlook
        self.done = False
        self.approved = None

    def show(self, rows):
        self.approved = None
        runner = self.runner
        if runner.pending and runner.pending.about == "the newsletters on the unsubscribe card":
            runner.pending = None  # don't discard an unrelated Outlook draft when editing this card
        if not rows:
            return "There's nothing left on that list. I haven't sent anything."
        actions = [r for r in rows if r.how != "manual"]
        lines = [r.line() for r in rows]
        note = "This can't be undone." if actions else "These are yours to do."
        if runner.display:
            runner.display.put_up("Newsletters you never read", "\n\n".join([f"Last {DAYS} days, up to {MOST} messages.", *lines, note]),
                                  key="unsubscribe", private=True)
        if not actions:
            return "These are yours to do. " + ". ".join(r.name for r in rows) + ". I haven't sent anything."
        names = ", ".join(r.name for r in actions)
        emails = [r.target for r in actions if r.how == "email"]
        detail = " I'll email " + " and ".join(emails) + " with “unsubscribe” as the subject and message." if emails else ""
        manual = [r.name for r in rows if r.how == "manual"]
        left = " Yours to do are " + ", ".join(manual) + "." if manual else ""
        question = f"Unsubscribe from {names}?{detail}{left} This can't be undone. Shall I go ahead?"
        said = runner._ask(question, lambda: self.finish(actions), about="the newsletters on the unsubscribe card", themselves=True)

        unresolved = False

        def adjust(text):
            nonlocal unresolved
            t = normalize(text)
            if cut := _CUT.fullmatch(t):
                matching = [row for row in rows if _match(cut[1], row)]
                if len(matching) != 1:
                    unresolved = True
                    return "Which sender should I leave out? Say not, then the full name."
                return self.show([row for row in rows if row != matching[0]])
            if confirm_reply(text, asked=question) == "yes":
                if unresolved:
                    return "I still need to know which sender to leave out. Nothing sent."
                if t not in ("yes", "yes please"):
                    return "Please say yes or no to the list."
                if runner.pending is pending and _here(self.brain):
                    self.approved = actions

        pending = runner.pending
        pending.adjust = adjust
        return said

    def finish(self, approved):
        if self.done or self.approved is not approved or not _here(self.brain) or self.runner.outlook is not self.mailbox:
            return "I can't use that list now. Nothing sent."
        self.done = True
        try:
            current = choices(self.mailbox)
        except Exception:
            return "I couldn't check the inbox again. Nothing sent."
        sent, left = [], []
        for row in approved:
            if row not in current or not _here(self.brain) or self.runner.outlook is not self.mailbox:
                left.append(row.name)
                continue
            try:
                if row.how == "post":
                    if not headers.post(row.target):
                        left.append(row.name)
                        continue
                elif row.how == "email":
                    self.mailbox.unsubscribe_email(row.target)
                sent.append(row.name)
            except Exception:
                left.append(row.name)  # the request may have gone. Never retry it or use a different method.
        return " ".join(filter(None, ("Unsubscribe requests sent for " + ", ".join(sent) + "." if sent else "",
                                      "Check these yourself before trying again. I couldn't confirm " + ", ".join(left) + "." if left else "")))


def handle(brain, text):
    if "unsubscribe" not in text.lower() or not _REQUEST.fullmatch(normalize(text.replace("’", "'"))):
        return None
    if not _here(brain) or not brain.inbox or not hasattr(brain.actions.outlook, "whole_inbox"):
        return "Ask me directly with your Outlook inbox connected. I haven't sent anything."
    brain.actions.moved_on()
    review = Review(brain)
    try:
        rows = choices(review.mailbox)
    except Exception:
        return "I couldn't check your inbox just now. Nothing sent."
    return review.show(rows) if rows else f"I found no newsletters to unsubscribe from among the last {MOST} emails in {DAYS} days."
