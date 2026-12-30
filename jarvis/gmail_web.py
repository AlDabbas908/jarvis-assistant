"""Gmail in the same private Chrome as Outlook. Only a confirmed, immutable draft reaches the editor."""
from __future__ import annotations

import re
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import quote_plus

from . import gmail_page
from .actions.outlook import Sending, _clean_body, _when
from .actions.pc import ActionError, WhichOne
from .conversation import shown, unkept
from . import slow_internet
from .own_chrome import ChromeError, PageError, visit
from .web_mail import BrowserMail, KEPT, LOAD_SECONDS, SEND_SECONDS, _at, fits, newest

SITE = "https://mail.google.com"
CHANGED = "Gmail's page looks different from what I know, so I've stopped."
OTHER = "You can use Outlook, or connect the Gmail plugin in ChatGPT."
REFUSED = f"Google won't let my Chrome sign in to Gmail. I've stopped. {OTHER}"
SIGN_IN = ("I've opened Gmail in my own Chrome. Sign in there yourself, close the window and ask me again. "
           "Keep your password and codes to yourself. If Google refuses this browser, stop there. " + OTHER)
STOP = {
    "refused": REFUSED,
    "security": "Google wants a security check. I've stopped. Only you can do that, by hand. " + OTHER,
    "changed": CHANGED,
    "account": "The Gmail account changed, so I've stopped. Check which account is signed in.",
    "draft": "There's already a draft or a window open in Gmail. I've left it alone.",
}
ADDRESS = re.compile(r"[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}")
ID = re.compile(r"[\w:#.-]{1,160}")
UNSURE = "I'm not sure it went. Check Sent in Gmail before sending it again."


class _Out(Exception):
    pass


@dataclass(frozen=True)
class Account:
    index: int
    account: str

    @property
    def label(self):
        return f"Gmail, {self.account}"


class ChooseAccount(Exception):
    def __init__(self, accounts):
        self.accounts = accounts


@dataclass(frozen=True)
class Draft:
    owner: Account
    to: str
    subject: str
    body: str
    thread: str = ""
    message: str = ""
    query: str = ""

    def question(self):
        what = "Reply" if self.message else "Email"
        return unkept(f"From {self.owner.label}. {what} to {self.to}. Subject, {self.subject or 'none'}. {self.body}") + " Shall I send it?"


class Gmail(BrowserMail):
    def __init__(self, chrome, site=SITE, sleep=time.sleep, load_seconds=LOAD_SECONDS, send_seconds=SEND_SECONDS, settle=0.4):
        super().__init__(chrome, site, sleep, load_seconds, send_seconds, settle)
        self.marker = Path(chrome.folder) / "jarvis-gmail.txt"
        self.selected = None
        self._unread = self._read = self._last = None
        self._sending = threading.Lock()
        self.uncertain = lambda check: UNSURE
        self.draft = None
        self._asked = False
        self._choice = None
        self._blocked = ""

    @property
    def set_up(self):
        return self.marker.is_file()

    def _remember(self, status):
        # The Chrome sign-out in known.py removes this too. No addresses or correspondence on disk.
        try:
            self.marker.parent.mkdir(parents=True, exist_ok=True)
            self.marker.write_text(status, encoding="ascii")
        except OSError:
            pass

    def sign_in(self):
        self.selected = self._choice = self._unread = self._read = self.draft = None
        self._blocked = ""
        try:
            # A normal visible window. Never attach to it, even to see when they're done.
            self.chrome.open(self.site + "/mail/u/0/#inbox")
        except ChromeError as e:
            raise ActionError(str(e)) from e
        self._asked = True
        self._remember("requested")
        return SIGN_IN

    def _eval(self, page, op, owner=None, **kwargs):
        result = gmail_page.evaluate(page, self.site, op, **(vars(owner) if owner else {}), **kwargs)
        stop = (result or {}).get("stop")
        if stop == "out":
            raise _Out
        if stop:
            if stop in ("refused", "security"):
                self._blocked, self._unread = STOP[stop], None
            raise ActionError(STOP[stop])
        return result

    def _wait(self, page, op, owner=None, **kwargs):
        # Polling is only for reads. No poll, retry or second gesture can press Send.
        result = self._until(lambda: self._eval(page, op, owner, **kwargs), self.load_seconds)
        if not result:
            raise ActionError(CHANGED)
        return result

    def _visit(self, page, index, fragment="#inbox", owner=None):
        # Start with a new document. A hash change alone can briefly show the old list under the new URL.
        page.call("Page.navigate", url="about:blank")
        visit(page, f"{self.site}/mail/u/{index}/{fragment}")
        return Account(**self._wait(page, "account", owner))

    @contextmanager
    def _page(self, chosen=None, patient=False, ask=True):
        if patient and self._blocked:
            raise ActionError(self._blocked)
        try:
            with slow_internet.application(), self.chrome.page(patient=patient, spare=True) as page:
                page.call("Browser.setDownloadBehavior", behavior="deny")
                if chosen:
                    owner = self._visit(page, chosen.index, owner=chosen)
                else:
                    first = self._visit(page, 0)
                    # Only visit Gmail inboxes. Never open the Google Account menu or its security iframe.
                    try:
                        second = self._visit(page, 1)
                    except _Out:
                        second = None
                    if second and second.account != first.account:
                        if not patient or self._choice not in (first, second):
                            raise ChooseAccount((first, second))
                        owner = self._choice
                    else:
                        self._choice = None
                        owner = first
                    if owner != second:
                        self._visit(page, owner.index, owner=owner)
                if patient and self.selected and self.selected != owner:
                    raise ActionError(STOP["account"])
                if chosen and ask:
                    self._choice = owner
                    self._unread = None
                self.selected = owner
                if not patient:
                    self._blocked, self._asked = "", False
                    self._remember("ready")
                yield page, owner
        except _Out:
            if not ask or patient:
                raise
            if self._asked:
                raise ActionError("Google still hasn't signed me in. If it refused my Chrome, I can't go further. " + OTHER) from None
            raise ActionError(self.sign_in()) from None
        except ChromeError as e:
            raise ActionError(str(e)) from e
        except PageError:
            raise ActionError(CHANGED) from None

    def check(self):
        try:
            with self._page(patient=True, ask=False):
                return True
        except ChooseAccount:
            return True
        except _Out:
            return False

    @staticmethod
    def _route(query="", folder="inbox"):
        if not query:
            return {"hash": "#" + folder, "search": ""}
        words = f"in:{folder} {query}"
        return {"hash": "#search/" + quote_plus(words), "search": words}

    def _rows(self, page, owner, route):
        self._visit(page, owner.index, route["hash"], owner)
        self.sleep(self.settle)
        rows = self._wait(page, "rows", owner, **route)["rows"]
        for row in rows:
            if not ID.fullmatch(row["id"]) or not ADDRESS.fullmatch(row["address"]):
                raise ActionError(CHANGED)
            try:
                row["at"] = datetime.fromisoformat(row["at"]).astimezone().replace(tzinfo=None).isoformat()
            except (ValueError, OverflowError):
                raise ActionError(CHANGED) from None
            row["who"] = shown(row["who"])[:120]
            row["subject"] = shown(row["subject"])[:500]
        if len({r["id"] for r in rows}) != len(rows):
            raise ActionError(CHANGED)
        return newest(rows)

    def _find(self, page, owner, query="", folder="inbox"):
        # Only these operators are ours. The words can't choose a folder or a new URL.
        who, about, topic = query.partition(" about ")
        who = re.sub(r"^from\s+", "", who, flags=re.I)
        terms = " ".join(re.findall(r"[\w@.+-]+", f"{who} {topic}"))
        route = self._route(terms, folder)
        rows = self._rows(page, owner, route)
        if about:
            rows = [r for r in rows if fits({**r, "subject": ""}, who, whole=True)
                    and fits({**r, "who": "", "address": ""}, topic)]
        elif query:
            rows = [r for r in rows if fits(r, who, whole=True)]
        return rows, route

    def _open(self, page, owner, row, route):
        if row["draft"]:
            raise ActionError(STOP["draft"])
        if not self._eval(page, "open", owner, **route, id=row["id"], subject=row["subject"]):
            raise ActionError(CHANGED)
        message = self._wait(page, "message", owner, subject=row["subject"])
        if not ID.fullmatch(message["id"]) or row["last"] and row["last"] != message["id"]:
            raise ActionError(CHANGED)
        return message

    def unread(self, count=5, chosen=None):
        with self._page(chosen) as (page, owner):
            rows = self._rows(page, owner, self._route("is:unread"))
        text = self._summary(len(rows), rows, max(1, min(count, 10)), "I see") if rows else "No unread emails."
        return unkept(f"{owner.label}. {text}")

    def unread_since(self, since, most=40, launch=True):
        if not self.set_up:
            self._unread = self.selected = None
            return None
        if not (self._unread and self._unread[1] == self.selected and time.monotonic() - self._unread[0] < KEPT):
            try:
                with self._page(patient=True) as (page, owner):
                    rows = self._rows(page, owner, self._route("is:unread"))
            except (ActionError, ChooseAccount, _Out):
                return None
            self._unread = time.monotonic(), owner, rows
        _, owner, rows = self._unread
        return [{**r, "id": f"gmail-{owner.index}-{r['id']}", "gmail": owner.account} for r in self._since(rows, since, most)]

    def search(self, query, count=5, where="", chosen=None):
        if where not in ("", "inbox", "sent"):
            raise ActionError("I can search the inbox or Sent in Gmail.")
        with self._page(chosen) as (page, owner):
            rows, _ = self._find(page, owner, query, where or "inbox")
        prefix = "To" if where == "sent" else "From"
        lines = [f"{prefix} {self._said(r)}." for r in rows[:max(1, min(count, 10))]]
        return unkept(f"{owner.label}. " + (" ".join(lines) or "I found no matching emails."))

    def read(self, query="", chosen=None):
        self.forget_read()
        with self._page(chosen) as (page, owner):
            rows, route = self._find(page, owner, query)
            if not rows:
                return unkept(f"{owner.label}. I found no matching email.")
            row = rows[0]
            message = self._open(page, owner, row, route)
            if message["from"] != row["address"]:
                raise ActionError(CHANGED)
        self._read = (owner, query, row["id"], message["id"], time.monotonic())
        self._unread = None
        return unkept(f"{owner.label}. From {row['who']}, {_when(_at(row))}, subject {row['subject'] or 'none'}. "
                      f"It says, {_clean_body(message['text']) or 'no text.'}")

    @property
    def recently_read(self):
        return bool(self._read and time.monotonic() - self._read[-1] < 300 and self.set_up)

    def forget_read(self):
        self._read = None

    def prepare(self, to, subject, body, chosen=None, reply=None):
        self.draft = None
        if not body.strip() or len(body) > 12000 or len(subject) > 500 or '\n' in subject or '\r' in subject:
            raise ActionError("I need a shorter subject and a message I can read back in full.")
        with self._page(chosen) as (page, owner):
            thread = message = query = ""
            if reply is not None:
                query = reply
                recent = self._read if not query and self.recently_read else None
                if recent:
                    if recent[0] != owner:
                        raise ActionError(STOP["account"])
                    query = recent[1]
                rows, route = self._find(page, owner, query)
                if not rows:
                    raise ActionError("I couldn't find that Gmail conversation.")
                row = rows[0]
                thread, to, subject = row["id"], row["address"], row["subject"]
                opened = self._open(page, owner, row, route)
                message = opened["id"]
                if opened["from"] != to or recent and (thread, message) != recent[2:4]:
                    raise ActionError("That conversation changed. Read the latest email first.")
            elif not ADDRESS.fullmatch(to):
                rows, _ = self._find(page, owner, to)
                people = {r["address"]: r["who"] for r in rows if fits({**r, "subject": ""}, to, whole=True)}
                if not to or not people:
                    raise ActionError("I couldn't verify that person in Gmail. Give me one full email address.")
                if len(people) > 1:
                    raise WhichOne(to, list(people.items()))
                to = next(iter(people))
        self.draft = Draft(owner, to.lower(), subject, body.strip(), thread, message, query)
        return self.draft

    def _write(self, page, draft):
        owner = draft.owner
        args = dict(to=draft.to, subject=draft.subject, message=draft.message, body=draft.body)
        if draft.message:
            rows, route = self._find(page, owner, draft.query)
            row = next((r for r in rows if r["id"] == draft.thread), None)
            if not row or row["subject"] != draft.subject or self._open(page, owner, row, route)["id"] != draft.message:
                raise ActionError("That conversation changed. I haven't sent anything.")
            op = "reply"
        else:
            op = "compose"
        if not self._eval(page, op, owner, **args):
            raise ActionError(CHANGED)
        self._wait(page, "ready", owner, **args)
        self.sleep(self.settle)
        if not self._eval(page, "fill", owner, **args):
            raise ActionError(CHANGED)
        self._wait(page, "verify", owner, **args)
        return args

    def _sent(self, page, draft, before, at):
        route = self._route(folder="sent")
        rows = self._rows(page, draft.owner, route)
        for row in rows:
            if row["subject"] != draft.subject or row["address"] != draft.to or _at(row) < at.replace(second=0, microsecond=0):
                continue
            if draft.thread and draft.thread != row["id"]:
                continue
            if row["id"] in before and (not before[row["id"]] or not row["last"] or row["last"] == before[row["id"]]):
                continue
            m = self._open(page, draft.owner, row, route)
            if (m["from"] == draft.owner.account and m["id"] != draft.message and m["text"] == draft.body
                    and (not m["to"] or set(m["to"]) == {draft.to}) and (not row["last"] or m["id"] == row["last"])):
                return True
        return False

    def send(self, draft):
        """Called only from the runner's yes. Consume it before the click, even if the connection dies in the click."""
        with self._sending:
            if draft is not self.draft or draft is None or not self.set_up:
                raise ActionError("That Gmail draft isn't waiting for a yes any more.")
            self.draft = None
            attempted = False

            def uncertain():
                last = self._last

                def check():
                    if self._last is last:
                        try:
                            with self._page(draft.owner, ask=False) as (page, owner):
                                if self._sent(page, draft, before, last.at):
                                    last.state = "sent"
                                    return "I found that email in Sent."
                        except (ActionError, _Out, ChromeError, PageError, OSError):
                            pass
                    return "I still can't confirm it went, so please check Sent in Gmail."
                return self.uncertain(check)

            try:
                with self._page(draft.owner, ask=False) as (page, owner):
                    before = {r["id"]: r["last"] for r in self._rows(page, owner, self._route(folder="sent"))}
                    args = self._write(page, draft)
                    self._last = Sending(draft.to, draft.subject)
                    attempted = True
                    if not self._eval(page, "send", owner, **args):
                        return uncertain()
                    self._unread = self._read = None
                    until = time.monotonic() + self.send_seconds
                    if not self._until(lambda: self._eval(page, "closed", owner), self.send_seconds):
                        return uncertain()
                    while time.monotonic() < until:
                        self.sleep(max(0.3, self.settle * 3))
                        if self._sent(page, draft, before, self._last.at):
                            self._last.state = "sent"
                            break
            except Exception as e:
                if not attempted:
                    if isinstance(e, ActionError):
                        raise
                    raise ActionError("I couldn't verify the Gmail draft. I haven't pressed Send.") from None
            return self.status() if self._last.state == "sent" else uncertain()

    def status(self):
        if not self._last:
            return "I haven't sent anything through Gmail since I started."
        return unkept(f"Sent to {self._last.to}. I saw it in Sent in Gmail.") if self._last.state == "sent" else UNSURE

    def just_sent(self):
        return self._last and datetime.now() - self._last.at < timedelta(minutes=1)
