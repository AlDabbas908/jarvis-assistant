"""Receive an outbox item once, even if the reply was lost or two tabs came back at once."""
from __future__ import annotations

import re
import secrets

from .actions.yes_no import HANDING_IN, confirm_reply

OLD = 10 * 60
KEPT = 1000  # receipts for each page. A message is tried again within hours, not after a thousand others
# Only a fresh question can go straight through. Commands and uncertain cases wait for a tap.
_QUESTION = re.compile(r"(?:what time is it|what day is it|what(?:'s| is) (?:the )?(?:time|date|weather)(?: today)?|weather)[?.!]*", re.I)
_ACTION = re.compile(r"\b(?:send|share|submit|hand in|post|upload|forward|reply|email|e-mail|message|text|whatsapp|buy|purchase|pay|order|checkout|check out|book|bid|delete|remove|empty|throw|trash|erase|wipe|clear|cancel|unsubscribe|transfer|publish|install|run|approve|confirm|click|sign|change|move|close|shut|restart|and then)\b", re.I)


def question(text, age):
    from .repeats import sends

    if age >= OLD or age < -60:
        return "This was waiting on your phone. Still ask Jarvis?"
    if not _QUESTION.fullmatch(text) or _ACTION.search(text) or sends(text):
        return "Hand this request to Jarvis now?"
    return ""


class Outbox:
    def __init__(self, phone):
        self.phone = phone
        self.checks = {}  # short-lived questions. Only a fresh tap on that page can answer one.

    def accept(self, mark, sent, limit):
        """Return None to take this turn. Otherwise give the page a receipt or a question."""
        token, text, made = (sent.get(k) for k in ("id", "text", "made"))
        if (not isinstance(token, str) or not re.fullmatch("[0-9a-f]{32}", token)
                or not isinstance(text, str) or not text.strip() or len(text) > limit
                or type(made) is not int or not 0 < made < 10**15):
            return 400, {"error": "invalid outbox item"}
        now = self.phone.clock()
        with self.phone._lock:
            page = next((p for p in self.phone.phones if p["key"] == mark and not p.get("button")), None)
            if not page:
                return 401, {"error": "not connected"}
            receipts = page.setdefault("received", [])
            if token in receipts:
                return 200, {"received": True}
            age = now - made / 1000
            if sent.get("waiting") is not False:  # one typed just now is live, whatever the phone's clock says
                # A stored "yes" must never settle a different question asked while the phone was away.
                # The live conversation can interpret "delete the draft" as a refusal too.
                # A named command gets a fresh question here instead of being mistaken for a bare reply.
                reply = confirm_reply(text, sending=True) or confirm_reply(text)
                if confirm_reply(text, sending=True, asked=HANDING_IN) == "yes" or reply and (not _ACTION.match(text.strip()) or re.fullmatch(r"(?:send|submit|delete|buy|post)(?: it| that)?[.! ]*", text.strip(), re.I)):
                    return 409, {"repeat": "Please answer in the live conversation. An old reply could answer the wrong question."}
                if ask := question(text.strip(), age):
                    key = mark, token
                    self.checks = {k: v for k, v in self.checks.items() if v[0] > now}
                    check = self.checks.get(key)
                    if not check or check[1:] != (text, made, sent.get("yes")):
                        ticket = secrets.token_urlsafe(24)
                        self.checks[key] = now + 120, text, made, ticket
                        return 409, {"ask": ask, "ticket": ticket}
                    del self.checks[key]
            # Write only random ids, under the same lock as pairing. Once accepted, even a restart
            # between execution and acknowledgement mustn't turn a retry into a second request.
            receipts.append(token)
            dropped, receipts[:] = receipts[:-KEPT], receipts[-KEPT:]
            try:
                self.phone._save()
            except OSError:
                receipts[:] = dropped + receipts[:-1]
                return 503, {"error": "couldn't keep receipt"}
