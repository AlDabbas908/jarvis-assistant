"""Receive an outbox item once, even if the reply was lost or two tabs came back at once."""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import threading
import time
from collections import deque
from contextvars import ContextVar

from .actions.yes_no import HANDING_IN, confirm_reply

OLD = 10 * 60
KEPT = 1000  # receipts for each page. A message is tried again within hours, not after a thousand others
# Only a fresh question can go straight through. Commands and uncertain cases wait for a tap.
_QUESTION = re.compile(r"(?:what time is it|what day is it|what(?:'s| is) (?:the )?(?:time|date|weather)(?: today)?|weather)[?.!]*", re.I)
_ACTION = re.compile(r"\b(?:send|share|submit|hand in|post|upload|forward|reply|email|e-mail|message|text|whatsapp|buy|purchase|pay|order|checkout|check out|book|bid|delete|remove|empty|throw|trash|erase|wipe|clear|cancel|unsubscribe|transfer|publish|install|run|approve|confirm|click|sign|change|move|close|shut|restart|and then)\b", re.I)


def action(text):
    from .repeats import sends

    return bool(_ACTION.search(text) or sends(text))


def question(text, age):
    if age >= OLD or age < -60:
        return "This was waiting on your phone. Still ask Jarvis?"
    if not _QUESTION.fullmatch(text) or action(text):
        return "Hand this request to Jarvis now?"
    return ""


# Set only on a page turn's worker thread. A question number identifies a
# particular Pending, never authorizes anything or extends its lifetime.
page_reply = ContextVar("page_reply", default=None)
REPEAT = "Please answer in the live conversation. An old reply could answer the wrong question."


def private_question(pending, words):
    """Match the exact readback on the live page without keeping mail in the runner's question."""
    from .conversation import shown as visible

    pending.readback = pending.question, hashlib.sha256(visible(words).encode()).digest()


def shown(pending, words, kept=None):
    from .conversation import hidden, shown as visible

    if not pending or pending.parked or not pending.question:
        return ""
    context = page_reply.get()
    if readback := getattr(pending, "readback", None):
        if not context or readback != (pending.question, hashlib.sha256(words.encode()).digest()):
            return ""
    elif visible(pending.question) not in words or kept is not None and hidden(pending.question) not in kept:
        return ""  # quoted, unkept words alone cannot stand in for his question
    if context and isinstance(context[0], str):
        pending.numbered = True
    pending.on_page = pending.question, secrets.token_hex(16)
    return pending.on_page[1]


def matches(pending):
    reply = page_reply.get()
    if reply is None:  # computer or a different, separately checked channel
        return True
    token, allowed = reply
    if isinstance(token, tuple):
        return pending is not None and token[0] is pending and pending.question == token[1] and not getattr(pending, "numbered", False) and allowed()
    return bool(token and pending and not pending.parked and time.time() <= pending.expires
                and getattr(pending, "on_page", None) == (pending.question, token) and allowed())


def valid_id(token):
    return isinstance(token, str) and bool(re.fullmatch("[0-9a-f]{32}", token))


class Answer:
    """A turn outlives any one HTTP connection. Readers have independent cursors."""
    def __init__(self, token, *, private=False):
        self.token = token
        self.ready = threading.Condition()
        self.lines = deque()
        self.start = self.size = 0
        self.finished = None
        self.private = private  # off the record: gone from here once we're back on it

    def record(self, lines):
        try:
            for line in lines:
                if line.strip():
                    self.append(json.loads(line))
        except Exception:
            self.append({"said": {"n": 0, "who": "fault", "text": "I couldn't finish that answer. Check the conversation."}})
            self.append({"done": True})
        finally:
            with self.ready:
                self.finished = time.monotonic()
                self.ready.notify_all()

    def append(self, event):
        said = event.get("said")
        with self.ready:
            self.private |= bool(isinstance(said, dict) and said.get("private") or event.get("off_record"))
            n = self.start + len(self.lines) + 1
            row = json.dumps(dict(event, request=self.token, part=n)).encode() + b"\n"
            self.size += len(row)
            self.lines.append(row)
            # Bound long readings even if every reader has gone away.
            while self.size > 16_000_000 and len(self.lines) > 1:
                self.size -= len(self.lines.popleft())
                self.start += 1
            self.ready.notify_all()

    def read(self, after, allowed):
        while allowed():
            with self.ready:
                i = after - self.start
                if not 0 <= i <= len(self.lines):
                    return
                if i < len(self.lines):
                    line = self.lines[i]
                    after += 1
                elif self.finished is not None:
                    return
                else:
                    if self.ready.wait(5):
                        continue
                    line = b"\n"
            yield line


class Outbox:
    def __init__(self, phone):
        self.phone = phone
        self.checks = {}  # short-lived questions. Only a fresh tap on that page can answer one.
        self.answers = {}
        self.uploads = {}
        self.minutes = 30
        self._cleaning = False

    def clean(self):
        with self.phone._lock:
            self._cleaning = False
            now = time.monotonic()
            pages = {p["key"] for p in self.phone.phones if not p.get("button")}
            self.uploads = {k: v for k, v in self.uploads.items() if k[0] in pages and now - v[0] < OLD}
            self.answers = {k: v for k, v in self.answers.items() if k[0] in pages and
                            (v.finished is None or now - v.finished < self.minutes * 60)}
            self.checks = {k: v for k, v in self.checks.items() if k[0] in pages and v[0] > self.phone.clock()}
            if self.uploads or self.answers or self.checks:
                self._schedule()

    def forget(self, private=False):
        """Answers kept for a page that lost its connection. private: only those from off the record."""
        with self.phone._lock:
            self.answers = {k: v for k, v in self.answers.items() if not v.private and (private or v.finished is None)}

    def _schedule(self):
        if not self._cleaning:
            timer = threading.Timer(60, self.clean)
            timer.daemon = True
            timer.start()
            self._cleaning = True

    def piece(self, mark, token, offset, data, limit):
        """Only append at the expected byte. A lost acknowledgement can repeat a piece."""
        if not valid_id(token) or offset < 0 or not 0 < len(data) <= 128 * 1024 or offset + len(data) > limit:
            return 400, {"error": "invalid piece"}
        with self.phone._lock:
            key = mark, token
            page = next((p for p in self.phone.phones if p["key"] == mark and not p.get("button")), None)
            if not page:
                return 401, {"error": "not connected"}
            if token in page.get("received", []):
                return 200, {"id": token, "received": True}
            if key not in self.uploads and len(self.uploads) >= 4:
                return 503, {"error": "busy"}
            _, buf = self.uploads.get(key, (0, bytearray()))
            if offset == len(buf):
                buf.extend(data)
                self.uploads[key] = time.monotonic(), buf
                self._schedule()
            elif offset < len(buf) and buf[offset:offset + len(data)] != data:
                return 400, {"error": "different piece"}
            return 200, {"id": token, "offset": len(buf)}

    def upload(self, mark, token, digest):
        with self.phone._lock:
            item = self.uploads.get((mark, token))
            if item and hashlib.sha256(item[1]).hexdigest() == digest:
                return bytes(item[1])
        return None

    def replay(self, mark, token, after):
        with self.phone._lock:
            if not valid_id(token) or type(after) is not int or after < 0:
                return 400, {"error": "invalid cursor"}
            page = next((p for p in self.phone.phones if p["key"] == mark and not p.get("button")), None)
            if not page:
                return 401, {"error": "not connected"}
            if token in page.get("received", []):
                answer = self.answers.get((mark, token))
                if answer and after >= answer.start:
                    with answer.ready:
                        if after > answer.start + len(answer.lines):
                            return 400, {"error": "invalid cursor"}
                    return answer
                return 200, {"id": token, "received": True, "expired": True}
            if after:
                return 409, {"id": token, "repeat": "I can't find that answer. Check the conversation."}

    def accept(self, mark, sent, limit, *, resume=False, media=""):
        """Return None to take this turn. Otherwise give the page a receipt or a question."""
        token, text, made = (sent.get(k) for k in ("id", "text", "made"))
        if (not valid_id(token)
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
                return self.replay(mark, token, sent["after"]) if resume else (200, {"received": True})
            age = now - made / 1000
            if sent.get("waiting") is not False:  # one typed just now is live, whatever the phone's clock says
                # A stored "yes" must never settle a different question asked while the phone was away.
                # The live conversation can interpret "delete the draft" as a refusal too.
                # A named command gets a fresh question here instead of being mistaken for a bare reply.
                from .sign_it import _SAVE, _YES, tidy

                reply = confirm_reply(text, sending=True) or confirm_reply(text)
                if (_SAVE.fullmatch(tidy(text)) or _YES.fullmatch(tidy(text))
                        or confirm_reply(text, sending=True, asked=HANDING_IN) == "yes"
                        or reply and (not _ACTION.match(text.strip()) or re.fullmatch(r"(?:send|submit|delete|buy|post)(?: it| that)?[.! ]*", text.strip(), re.I))):
                    return 409, {"repeat": REPEAT}
                if ask := ("Hand this photo or recording to Jarvis now?" if media else question(text.strip(), age)):
                    key = mark, token
                    self.checks = {k: v for k, v in self.checks.items() if v[0] > now}
                    check = self.checks.get(key)
                    if not check or check[1:] != (text, made, media, sent.get("yes")):
                        ticket = secrets.token_urlsafe(24)
                        self.checks[key] = now + 120, text, made, media, ticket
                        self._schedule()
                        return 409, {"ask": ask, "ticket": ticket}
                    del self.checks[key]
            if resume and len(self.answers) >= 16:
                old = next((k for k, v in self.answers.items() if v.finished is not None), None)
                if old is None:
                    return 503, {"error": "busy"}
                del self.answers[old]
            # Write only random ids, under the same lock as pairing. Once accepted, even a restart
            # between execution and acknowledgement mustn't turn a retry into a second request.
            receipts.append(token)
            dropped, receipts[:] = receipts[:-KEPT], receipts[-KEPT:]
            try:
                self.phone._save()
            except OSError:
                receipts[:] = dropped + receipts[:-1]
                return 503, {"error": "couldn't keep receipt"}
            if resume:
                self.uploads.pop((mark, token), None)
                record = getattr(self.phone, "record", None)
                self.answers[mark, token] = Answer(token, private=bool(record and record.on))
                self._schedule()
