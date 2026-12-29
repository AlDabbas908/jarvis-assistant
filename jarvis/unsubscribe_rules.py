"""Local, narrowly scoped rules for future newsletters. Piggyback on the mail watcher."""
from datetime import datetime, timedelta

from . import unsubscribe_headers as headers
from .unsubscribe import _key, _protected, _suspicious, _LIST, _LISTS, NO_REPLY
from .unsubscribe_history import history, identity


class Rules:
    def __init__(self, brain):
        self.brain = brain
        self.mailbox = brain.actions.outlook

    def _rules(self):
        return {k: v for k, v in history(self.brain).records().items() if v[0] in ("move", "block")}

    def mail_since(self):
        try:
            return datetime.now() - timedelta(days=3) if self._rules() else None
        except Exception:
            return None  # unreadable receipts must never enable a rule

    def mailed(self, found):
        # The heads-up list covers the default store only. Check recent items across *all* stores.
        try:
            rules = self._rules()
            if not rules or self.brain.actions.outlook is not self.mailbox:
                return
            since = datetime.now() - timedelta(days=3)
            for page in self.mailbox.newsletter_pages(since, 100, lambda: True):
                for row in page:
                    if not row["unread"] or _protected(row):
                        continue
                    info = headers.evidence(row)
                    sender = row["address"].lower()
                    key = identity(_key(row, info), sender)
                    if key not in rules or info.mismatch or info.broken:
                        continue
                    how, start = rules[key]
                    if row["at"] <= datetime.fromtimestamp(start) or row["headers"] and info.recipient != row["account"][1]:
                        continue
                    if not (_LISTS.match(sender) or NO_REPLY.match(sender) or info.listed or info.bulk and _LIST.search(row["sender"])):
                        continue
                    label = self.mailbox.newsletter_label(row)
                    if (label["headers"] != row["headers"] or label["address"].lower() != sender or
                            (label.get("received_by") or info.recipient).lower() != row["account"][1] or _protected({**row, **label})):
                        continue
                    if how == "move" and (info.spam or _suspicious(label)):
                        continue
                    if self._rules().get(key) == rules[key]:
                        self.mailbox.move_newsletter(row, junk=how == "block")
        except Exception:
            return  # never log what was in a mail or what Outlook quoted in an error
