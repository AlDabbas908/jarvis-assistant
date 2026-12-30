"""Outlook on the PC: read the inbox, draft, reply, send, and the calendar.

Uses the classic Outlook desktop app through COM (pywin32). Outlook objects belong to
the thread that made them, so every call runs on one private Outlook thread.

The "new Outlook" (olk.exe) has no COM interface. Without classic Outlook, Jarvis can
still open a ready-made draft in the default mail app, but can't read the inbox.

Everything happens with no window. An email Jarvis writes is kept in Drafts, unsent, until the user says
yes; "show me the email" opens it. With `show=True` (`actions: show_drafts:`) each one opens by itself.
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import shutil
import tempfile
import threading
import time
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

from .. import arabic_names, clock as timing, corrections, file_io, slow_internet
from ..mail_thread import Sent, automatic
from .pc import IS_WINDOWS, ActionError, NotSent, WhichOne

DELETED, OUTBOX, SENT, INBOX, CALENDAR, DRAFTS = 3, 4, 5, 6, 9, 16
MAIL_ITEM, APPOINTMENT_ITEM = 0, 1
LAST_VERB = "http://schemas.microsoft.com/mapi/proptag/0x10810003"  # what was last done with an email
REPLIED = (102, 103)  # there: a reply, or one to everyone
NO_REPLY = re.compile(r"(?:no|do.?not).?reply|newsletter|notifications?@|mailer-daemon|postmaster", re.I)
LIST_UNSUBSCRIBE = "http://schemas.microsoft.com/mapi/proptag/0x1045001F"
NO_ACCOUNT = ("Classic Outlook isn't set up with an email account on this PC, so I can't read or send "
              "mail through it yet. Open Outlook classic once and sign in, then ask me again.")
NO_CLASSIC = ("I read email and your calendar through the classic Outlook app, and it isn't on this PC. If you have Microsoft 365 or Office, "
              "install classic Outlook, add your account to it, then ask me again. Say run your setup and I'll open its page.")
NEW_OUTLOOK = ("Outlook is switched to New Outlook, which I can't read. Open Outlook, turn off the New Outlook switch at the "
               "top right, then ask me again.")
WONT_START = ("Classic Outlook is on this PC, but it wouldn't start for me. Open it yourself and see whether it asks for something, "
              "then ask me again.")
WITHOUT = (NO_CLASSIC, NEW_OUTLOOK, NO_ACCOUNT)  # there is no Outlook to write an email in
LOST = ("I can't get through to Outlook. It may be closing or starting. Open classic Outlook, "
        "with the New Outlook switch off, then ask me again.")
LATE = "Outlook isn't answering, so please check whether it has a question open."
NOT_DONE = ("Outlook isn't answering, so I haven't done that, and I won't by myself once it wakes up. If it's showing a window or a "
            "question, deal with that first, then ask me again.")
NOT_SENT = "Outlook isn't answering, so that email hasn't gone. I still have it. If Outlook is showing a window or a question, deal with that, then say send it."
CANT_TELL = "Outlook isn't answering, so I can't tell whether that was done. I'll say so when I know. Look in your calendar before asking me again."
STUCK_SECONDS = 3  # what an Outlook that didn't answer last time is given to have come round
PLACES = {"inbox": (INBOX, "your inbox"), "sent": (SENT, "Sent Items"), "outbox": (OUTBOX, "the Outbox"),
          "drafts": (DRAFTS, "Drafts")}
SKIPPED = 30  # meeting requests and other things that aren't emails, gone past to find one that is
FAR_BACK = 150  # emails gone through for those not answered
FAR_ENOUGH = 15  # emails with a name in them looked at, for those from or to that person
SENT_CHECK_SECONDS = 6  # how long to watch for an email to leave before saying it hasn't yet


def _when(dt) -> str:
    """ "at 3:05 PM" today, "yesterday at 9 AM", "on Monday at 9 AM", "on 3 March"."""
    dt = _naive(dt)
    now = timing.now()
    clock = dt.strftime("%I:%M %p").lstrip("0").replace(":00 ", " ")
    days = (now.date() - dt.date()).days
    if days == 0:
        return f"on {timing.named(dt.date())} at {clock}" if now.hour < timing.SMALL_HOURS else f"at {clock}"
    if days == 1:
        return f"yesterday at {clock}"
    if -1 <= days < 7:
        return f"{'tomorrow' if days == -1 else 'on ' + dt.strftime('%A')} at {clock}"
    if days < -1:  # still to come, so the time matters
        return f"on {dt.strftime('%A')}{'' if days > -7 else f' {dt.day} ' + dt.strftime('%B')} at {clock}"
    return f"on {dt.day} {dt.strftime('%B')}"


def _when_on(event) -> str:
    """The same of an event; one that is all day has no time."""
    return re.sub(r" ?\bat [\d:]+ [AP]M$", "", _when(event.Start)) or "today" if event.AllDayEvent else _when(event.Start)


def _clean_body(text: str, limit: int = 700) -> str:
    text = re.sub(r"(?s)\n\s*(From|On .{5,80} wrote):.*", "", text or "")  # drop the quoted thread
    text = re.sub(r"<[^>]+>|https?://\S+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "..."


def _address(entry) -> str:
    """The address as others know it: one in the school's own system is kept under another name."""
    if getattr(entry, "Type", "") == "EX":
        person = entry.GetExchangeUser()
        if person is not None and person.PrimarySmtpAddress:
            return person.PrimarySmtpAddress
    return entry.Address


def _sender(mail) -> str:
    return (getattr(mail, "SenderName", "") or "someone").strip()


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _quoted(text: str) -> str:
    return (text or "").replace("'", "''")


class WhichEvent(ActionError):
    """More than one event fits. `items` are what the answer picks from."""

    def __init__(self, items: list):
        self.items, self.names, self.starts = items, [e.Subject for e in items], [_naive(e.Start) for e in items]
        listed = [f"{e.Subject} {_when(e.Start)}" for e in items]
        super().__init__(f"Which one do you mean: {'; '.join(listed[:-1])}; or {listed[-1]}?")


def _names(mail) -> str:
    """Who an email is to, as said aloud: names as Outlook knows them."""
    people = [mail.Recipients.Item(i).Name for i in range(1, mail.Recipients.Count + 1)]
    return people[0] if len(people) == 1 else f"{', '.join(people[:-1])} and {people[-1]}"


READ_OUT = 45  # words of an email said before asking; a longer one is said in part


def _gist(body: str) -> str:
    """What an email says, to be heard before a yes: without the greeting and the sign-off."""
    lines = [" ".join(x.split()) for x in (body or "").strip().splitlines()]
    if len(lines) > 1 and re.match(r"(?:dear|hi|hello|hey|good (?:morning|afternoon|evening))\b.{0,40}[,!]?$", lines[0], re.I):
        lines = lines[1:]
    for i, line in enumerate(lines):
        if i and re.fullmatch(r"(?:(?:best|kind|warm|many)(?: (?:wishes|regards|thanks))?|regards|thanks(?: again)?|thank you|sincerely|yours \w+|cheers)[,.!]?", line, re.I):
            lines = lines[:i]
            break
    said = " ".join(x if re.search(r"[.!?:;,]$", x) else x + "." for x in lines if x)
    if not said:
        return ""
    words = said.split()
    return f"It says: {said}" if len(words) <= READ_OUT else \
        f"It starts: {' '.join(words[:READ_OUT - 10]).rstrip(',;:.')}... Say show me the email to read it all."


_TITLE = re.compile(r"^(?:ms|mrs|mr|miss|sir|dr|teacher)\b\.? +(?=\S)", re.IGNORECASE)  # nobody's address has it


@dataclass
class Sending:
    """An email Jarvis sent or is about to: enough to look for it afterwards. `before` holds the
    emails with that subject already in each folder, so an older one can't pass for this one."""
    to: str
    subject: str
    at: datetime = field(default_factory=datetime.now)
    folders: dict = field(default_factory=dict)  # "sent"/"outbox" -> [(folder id, store id)]
    before: dict = field(default_factory=dict)  # "sent"/"outbox" -> ids, missing if it couldn't be read
    state: str = "unknown"  # sent, outbox or unknown
    recipients: str = field(default="", repr=False, compare=False)
    follow_up: Sent | None = None  # private, never quote the recipient or subject in a prompt


class _Asked:
    """One thing asked of Outlook, which works through them one by one."""

    def __init__(self):
        self.done = threading.Event()
        self._lock = threading.Lock()
        self._given_up = self._acting = False

    def acting(self):
        """It is about to do what can't be taken back. Raises NotSent if the user has been told that it wasn't done."""
        with self._lock:
            if self._given_up:
                raise NotSent(NOT_DONE)
            self._acting = True

    def give_up(self) -> bool:
        """Whether that is still in time, so that nothing will be done after all."""
        with self._lock:
            self._given_up = not self._acting
            return self._given_up


class Outlook:
    def __init__(self, timeout: float = 25, show: bool = False):
        """show: open each email Jarvis writes in a window, rather than keeping it in Drafts out of sight."""
        self.timeout, self.show = timeout, show
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="outlook",
                                        initializer=_com_init) if IS_WINDOWS else None
        self._now: _Asked | None = None  # what Outlook is at, or was last
        self._stuck: _Asked | None = None  # what it hadn't answered when he stopped waiting
        self.caught_up = lambda text: None  # told what came of something after all, once Outlook answers again
        self._app = None
        self.which: WhichOne | None = None  # the people a name in the email just written fits, when it fits several
        self._draft = None  # the email waiting for "send it"
        self.has_draft = False
        self._shown = None  # the email Jarvis last wrote, kept after a "no" so a change can go into it
        self._kept = None  # (its id, its store's id) while it is only in Drafts, with no window
        self._last_read = ""  # the id of the email last read out
        self.read_at = 0.0  # and when that was
        self._doomed = None  # the email about to be deleted, if the user says yes
        self._found = None  # the event about to be cancelled, if the user says yes
        self._files: list[str] = []  # the names of the files Jarvis put on it
        self._reply_of = ("", "")  # for a reply: the id of the email it answers, and its text before Jarvis's
        self._drafted: Sending | None = None  # that email as it was when it was opened
        self._out: Sending | None = None  # that email too, until it is known what became of it (taste.py)
        self._as_written = ""  # what it said when he had written it, as Outlook gives it back
        self.by_hand: tuple | None = None  # for the email just sent or put by: what he had written, what the user made of it, and to whom
        self._last: Sending | None = None  # the last email Jarvis told Outlook to send
        self.sent_check_seconds = SENT_CHECK_SECONDS
        self.weekend = lambda: 4  # the day it starts, 0 being Monday
        self.last_change: dict | None = None  # the last event or email added, changed or deleted, and how it was (deeds.py)

    # ---------- plumbing ----------
    @slow_internet.waiting()
    def _call(self, fn, *args, late: str = LATE, undone: str = LATE):
        """fn(*args) on the Outlook thread. When Outlook doesn't answer in time, what is asked here is given up, so that it isn't
        done minutes later, when the user has been told it wasn't or has done it themselves. fn says with _acting() that it is about
        to do what can't be taken back. late: what to say when it was past that. undone: when it wasn't, so nothing has happened."""
        if not self._pool:
            raise ActionError("Outlook only works on Windows.")
        from concurrent.futures import TimeoutError as Late

        stuck = self._stuck
        if stuck and not stuck.done.wait(min(STUCK_SECONDS, self.timeout)):
            raise NotSent(undone)  # still at the last one: this would only wait behind it
        self._stuck = None
        asked = _Asked()
        future = self._pool.submit(self._one, asked, fn, *args)
        try:
            return future.result(timeout=self.timeout)
        except Late as e:
            self._stuck = self._now
            if future.cancel() or asked.give_up():
                raise NotSent(undone) from e
            if late != LATE:
                future.add_done_callback(self._after_all)
            raise ActionError(late) from e

    def _one(self, asked: _Asked, fn, *args):
        self._now = asked
        try:
            return self._guard(fn, *args)
        finally:
            asked.done.set()

    def _reading(self, fn, *args):
        """One retry on the same Outlook thread, within the original wait. Never for a change."""
        def read():
            for again in (False, True):
                try:
                    return fn(*args)
                except slow_internet.LoginPage:
                    raise ActionError(slow_internet.SIGN_IN) from None
                except OSError as e:
                    if again or not slow_internet.transient(e) or self._now and self._now._given_up:
                        raise ActionError(slow_internet.FAILED) from None
        return self._call(read)

    @property
    def is_stuck(self) -> bool:
        """Whether it still hasn't come back from what it was last asked."""
        stuck = self._stuck
        return bool(stuck and not stuck.done.is_set())

    def _acting(self):
        """Call it on the Outlook thread just before sending, saving or deleting."""
        if self._now:
            self._now.acting()

    def _after_all(self, future):
        """What he couldn't tell is known now."""
        e = future.exception()
        said = future.result() if e is None else str(e) if isinstance(e, ActionError) else "What you last asked of it failed."
        if said and isinstance(said, str):
            self.caught_up(f"Outlook is answering again. {said}")

    def _guard(self, fn, *args):
        """Run fn on the Outlook thread. If Outlook closes halfway, say that rather than "AttributeError"."""
        try:
            return fn(*args)
        except ActionError:
            raise
        except Exception as e:
            if self._app is not None and not self._alive(self._app):
                self._app = None
                raise ActionError(LOST) from e
            raise

    @staticmethod
    def _alive(app) -> bool:
        """Outlook can close at any time, which leaves a dead connection behind. pywin32 reports
        that as an AttributeError on whatever is asked for next."""
        try:
            app.GetNamespace("MAPI")
            return True
        except Exception:
            return False

    def _outlook(self):
        if self._app is not None and self._alive(self._app):
            return self._app
        lost, self._app = self._app is not None, None
        try:
            import win32com.client  # pywin32
        except ImportError as e:
            raise ActionError("Outlook support needs pywin32. Run pip install pywin32, then restart me.") from e
        problem = _setup_problem()
        if problem:  # without an account Outlook sits on its setup screen and never answers
            raise ActionError(problem)
        error = None
        for wait in (0, 1, 2):  # an Outlook that is still closing refuses, or answers and then goes
            time.sleep(wait)
            try:
                app = win32com.client.Dispatch("Outlook.Application")
            except Exception as e:
                error = e
                continue
            if self._alive(app):
                self._app = app
                return app
            lost = True
        raise ActionError(LOST if lost else WONT_START) from error

    def _running(self):
        """The Outlook that is already open, or None. Never starts it."""
        if self._app is not None and self._alive(self._app):
            return self._app
        try:
            import win32com.client

            try:
                app = win32com.client.GetActiveObject("Outlook.Application")
            except Exception:
                # An Outlook that Jarvis started isn't always listed there. With a window open it is
                # certainly running, and then Dispatch joins it rather than starting another.
                if not _has_window():
                    return None
                app = win32com.client.Dispatch("Outlook.Application")
        except Exception:
            return None
        if not self._alive(app):
            return None
        self._app = app
        return app

    def _keep_open(self):
        """Make sure Outlook has a main window while an email has one. Without it Outlook closes along with
        the email's window when that is sent, which can leave the email in the Outbox."""
        try:
            if self._outlook().Explorers.Count == 0:
                window = self._folder(INBOX).GetExplorer()
                window.Display()
                window.WindowState = 1  # olMinimized
        except ActionError:
            raise
        except Exception:
            pass  # the email matters more than the window

    def _no_window(self) -> bool:
        try:
            return self._outlook().Explorers.Count == 0
        except Exception:
            return False

    @property
    def out_of_sight(self) -> bool:
        """Whether the email Jarvis last wrote is only in Drafts, with no window."""
        return self._kept is not None

    def _catch_up(self, wait: float = 8, settle: float = 2):
        """An Outlook that has only just started shows what it had when it closed. Give it time to
        connect and fetch what is new, so old news isn't passed off as today's."""
        mail = self._outlook().GetNamespace("MAPI")
        until, waited = time.monotonic() + wait, False
        while mail.ExchangeConnectionMode in (300, 400) and time.monotonic() < until:  # not connected yet
            time.sleep(0.25)
            waited = True
        if waited:
            time.sleep(settle)

    @property
    def has_calendar(self) -> bool:
        """Whether there is a calendar to look at. Without one the briefing leaves it out."""
        return True

    def get_ready(self):
        """Connect to Outlook in the background, starting it if it's closed, while an email is still being written."""
        if self._pool and not self.is_stuck:
            self._pool.submit(self._one, _Asked(), self._keep_open if self.show else self._outlook)  # if it fails, showing the email says why

    def _folder(self, which: int):
        return self._outlook().GetNamespace("MAPI").GetDefaultFolder(which)

    def available(self) -> bool:
        try:
            self._call(self._outlook)
            return True
        except Exception:
            return False

    def connection(self) -> int:
        """How Outlook stands with the mail server, starting it if it is closed: 100 and 200 are set to work offline, 300 and 400 not connected."""
        return int(self._call(lambda: self._outlook().GetNamespace("MAPI").ExchangeConnectionMode))

    # ---------- reading ----------
    def unread(self, count: int = 5) -> str:
        return self._reading(self._unread, max(1, min(count or 5, 10)))

    def _unread(self, count: int) -> str:
        items = self._folder(INBOX).Items.Restrict("[UnRead] = True")
        items.Sort("[ReceivedTime]", True)
        total = items.Count
        if not total:
            return "Your inbox is clear. No unread emails."
        lines = []
        for i in range(1, min(total, count) + 1):
            m = items.Item(i)
            lines.append(f"{_sender(m)}, about {m.Subject or 'nothing in particular'}, {_when(m.ReceivedTime)}")
        head = f"You have {_plural(total, 'unread email')}."
        lead = "The latest is from " if len(lines) == 1 else f"The latest {len(lines)}: from "
        return f"{head} {lead}" + "; from ".join(lines) + "."

    def unread_since(self, since: datetime, most: int = 40, launch: bool = True) -> list[dict] | None:
        """Unread emails that came after `since`, newest first, as {id, sender, address, subject, at, important, bulk}.
        bulk: it was sent to a mailing list. launch=False: None if Outlook is closed, rather than starting it."""
        def get():
            if not launch and self._running() is None:
                return None
            self._catch_up()
            items = self._folder(INBOX).Items.Restrict("[UnRead] = True")
            items.Sort("[ReceivedTime]", True)
            found = []
            for i in range(1, min(items.Count, most) + 1):
                m = items.Item(i)
                if getattr(m, "Class", 43) != 43:
                    continue
                at = _naive(m.ReceivedTime)
                if at < since:
                    break
                try:
                    bulk = bool(m.PropertyAccessor.GetProperty(LIST_UNSUBSCRIBE))
                except Exception:  # how Outlook says there isn't one
                    bulk = False
                found.append({"id": m.EntryID, "sender": _sender(m), "address": getattr(m, "SenderEmailAddress", "") or "",
                              "subject": m.Subject or "", "at": at, "important": m.Importance == 2, "bulk": bulk})
            return found
        return self._reading(get)

    def _by_id(self, id: str):
        try:
            return self._outlook().GetNamespace("MAPI").GetItemFromID(id, self._folder(INBOX).StoreID)
        except Exception as e:  # deleted or moved since
            raise ActionError("I can't find that email any more.") from e

    @staticmethod
    def _whole(m, at: datetime | None = None) -> dict:
        return {"id": m.EntryID, "sender": _sender(m), "address": getattr(m, "SenderEmailAddress", "") or "", "subject": m.Subject or "",
                "at": at or _naive(m.ReceivedTime), "body": _clean_body(m.Body, 1500)}

    def newest_email(self, query: str = "") -> dict | None:
        """The newest email that fits, or with no query the one last read out, as `unanswered` gives them. It isn't marked as read."""
        def get():
            if not query and self._last_read:
                return self._whole(self._by_id(self._last_read))
            found = self._find(query, 1)
            return self._whole(found[0]) if found else None
        return self._reading(get)

    def look_into(self, query: str = "", shown: bool = False) -> dict | None:
        """An email with what tells whether it is real: {sender, address, reply_to, subject, body, headers, links, files}. With no query, the one
        that is open or selected if Outlook is `shown`, else the one last read out, else the newest. It isn't opened or marked as read."""
        def get():
            mail = None if query or not shown else self._on_show()
            if mail is None and not query and self._last_read:
                mail = self._by_id(self._last_read)
            if mail is None:
                mail = next(iter(self._find(query, 1)), None)
            return self._label(mail) if mail is not None else None
        return self._call(get)

    def _on_show(self):
        """The received email the user has open in a window of its own if that is in front, else the one selected in the list."""
        app = self._running()
        try:
            window = app.ActiveWindow()
            item = window.CurrentItem if window.Class == 35 else window.Selection.Item(1)  # 35: an email's own window
            return item if item.Class == 43 and item.Sent else None
        except Exception:  # nothing selected, or Outlook isn't open
            return None

    @staticmethod
    def _label(m) -> dict:
        from ..html_links import links

        headers = str(Outlook._prop(m, "http://schemas.microsoft.com/mapi/proptag/0x007D001F") or "")
        try:
            address = _address(m.Sender) or ""
        except Exception:  # sent by nobody Outlook can name
            address = getattr(m, "SenderEmailAddress", "") or ""
        back = re.search(r"^Reply-To:((?:.*(?:\n[ \t].*)*))", headers.replace("\r\n", "\n"), re.I | re.M)
        try:
            files = [str(m.Attachments.Item(i).FileName) for i in range(1, m.Attachments.Count + 1)]
        except Exception:  # one that holds another email has no file name
            files = []
        return {"sender": _sender(m), "address": address, "reply_to": back[1].strip() if back else "", "subject": m.Subject or "", "body": (m.Body or "")[:60_000],
                "headers": headers, "links": links(m.HTMLBody or ""), "files": files}

    def between(self, name: str, most: int = 4) -> list[dict]:
        """The newest emails from someone and those the user wrote to them, at most `most` of each, as {mine, who, subject, at, body}.
        who: the names on it that fit, as two people may have that one. None is marked as read."""
        from ..messages import named

        def get():
            self._catch_up()
            out = []
            for which in (INBOX, SENT):
                got = []
                for m in self._find(name, FAR_ENOUGH, which):
                    who = [n for n in ([_sender(m)] if which == INBOX else [n.strip(" '") for n in (m.To or "").split(";")]) if named(n, name)]
                    if who and len(got) < most:
                        got.append({"mine": which == SENT, "who": who, "subject": m.Subject or "", "at": _naive(m.SentOn if which == SENT else m.ReceivedTime), "body": _clean_body(m.Body, 1500)})
                out += got
            return out
        return self._reading(get)

    # ---------- waiting for a reply to an email we sent (chase_emails.py) ----------
    def _connected(self):
        self._catch_up()
        ns = self._outlook().GetNamespace("MAPI")
        if ns.ExchangeConnectionMode in (100, 200, 300, 400) or getattr(ns, "Offline", False):
            raise ActionError(LOST)

    @staticmethod
    def _sent_to(mail) -> list[Sent]:
        # _talk's fallback to a subject isn't enough evidence here.
        thread = getattr(mail, "ConversationID", "")
        if not mail.Sent or not mail.EntryID or not thread or thread == getattr(mail, "ConversationTopic", None):
            return []
        people = []
        for i in range(1, mail.Recipients.Count + 1):
            person = mail.Recipients.Item(i)
            address = _address(person.AddressEntry).strip()
            if "@" in address and not NO_REPLY.search(address):
                people.append(Sent(thread, person.Name or address, address, mail.Subject or "",
                                   mail.SentOn.replace(tzinfo=None).isoformat(), mail.EntryID))
        return people

    def sent_mail(self) -> list[Sent]:
        """Recent Sent Items, with a separate choice for each recipient."""
        def get():
            self._connected()
            items = self._folder(SENT).Items
            items.Sort("[SentOn]", True)
            return [s for i in range(1, min(items.Count, 50) + 1)
                    if (m := items.Item(i)).Class == 43 for s in self._sent_to(m)]
        return self._reading(get)

    def _original(self, sent: Sent):
        mail = self._by_id(sent.entry)
        if mail.Parent.EntryID != self._folder(SENT).EntryID or sent not in self._sent_to(mail):
            raise ActionError(LOST)
        return mail

    def _response(self, sent: Sent) -> str:
        """Use Outlook's conversation, including read or filed replies. Don't infer silence from a truncated inbox."""
        original = self._original(sent)
        thread = original.GetConversation()
        message_id = self._prop(original, "http://schemas.microsoft.com/mapi/proptag/0x1035001F")
        if thread is None:
            return "unknown"
        remaining = list(thread.GetRootItems())
        seen, result = set(), "waiting"
        while remaining:
            item = remaining.pop()
            if item.EntryID in seen:
                continue
            seen.add(item.EntryID)
            remaining.extend(thread.GetChildren(item) or ())
            if item.EntryID == sent.entry or item.Class != 43 or item.ConversationID != sent.conversation or not item.Sent:
                continue
            if item.Parent.EntryID == self._folder(SENT).EntryID:
                if item.SentOn.replace(tzinfo=None) >= sent.at:
                    result = "another"  # still have to find the original
                continue
            if item.ReceivedTime.replace(tzinfo=None) < sent.at:
                continue
            sender = _address(item.Sender) if item.SenderEmailType == "EX" else item.SenderEmailAddress
            parent = self._prop(item, "http://schemas.microsoft.com/mapi/proptag/0x1042001F")
            if sender.lower() != sent.address.lower():
                # A name alone cannot authenticate a second address, or prove silence.
                if (item.SenderName.casefold() == sent.who.casefold() or message_id and parent == message_id) and result not in ("reply", "another"):
                    result = "unknown"
                continue
            if parent and message_id and parent != message_id:
                if result not in ("reply", "another"):
                    result = "unknown"
                continue
            headers = self._prop(item, "http://schemas.microsoft.com/mapi/proptag/0x007D001F") or ""
            if automatic(item.Subject or "", item.Body or "", headers) or "OOF" in item.MessageClass.upper():
                if result == "waiting":
                    result = "automatic"
            elif result != "another":
                result = "reply"
        return result if sent.entry in seen else "unknown"

    def mail_responses(self, sent: list[Sent]) -> list[str]:
        def get():
            self._connected()
            results = []
            for s in sent:
                try:
                    results.append(self._response(s))
                except Exception:  # a moved item mustn't hide the answer to another email
                    results.append("unknown")
            return results
        return self._call(get)

    def follow_up(self, sent: Sent, body: str) -> str:
        """After a yes only. Reply to the exact Sent item, replacing Outlook's default recipient (often the user)."""
        def send():
            self._connected()
            original = self._original(sent)
            mail = original.Reply()
            while mail.Recipients.Count:
                mail.Recipients.Remove(1)
            mail.Recipients.Add(sent.address)
            mail.Subject, mail.BodyFormat, mail.Body = sent.reply_subject, 1, body
            if self._resolve(mail):
                raise NotSent("I couldn't verify the recipient.")
            sending = self._prepare(mail)
            # Preparing can block on Outlook. Check the thread and the actual reply after it.
            if (self._response(sent) not in ("waiting", "automatic")
                    or getattr(mail, "ConversationID", sent.conversation) != sent.conversation
                    or mail.Recipients.Count != 1 or mail.Attachments.Count
                    or _address(mail.Recipients.Item(1).AddressEntry).lower() != sent.address.lower()
                    or mail.Subject != sent.reply_subject or mail.Body.replace("\r\n", "\n").strip() != body.strip()):
                raise NotSent("I couldn't verify the follow-up.")
            sending.follow_up = sent
            self._acting()
            self._last = sending
            mail.Send()
            self._push(sending)
            return sending.state
        return self._call(send)

    def unanswered(self, since: datetime, most: int = 20) -> list[dict]:
        """Emails that came after `since` and weren't replied to, the newest of each conversation, newest first, as {id, sender,
        address, subject, at, body}. Without mailing lists and senders that take no reply. None is marked as read."""
        prop, talk = self._prop, self._talk

        def get():
            self._catch_up()
            answered, seen, found = self._written(since), set(), []
            items = self._folder(INBOX).Items
            items.Sort("[ReceivedTime]", True)
            for i in range(1, min(items.Count, FAR_BACK) + 1):
                m = items.Item(i)
                if getattr(m, "Class", 43) != 43:
                    continue
                at, about = _naive(m.ReceivedTime), talk(m)
                if at < since or len(found) >= most:
                    break
                if about in seen:
                    continue
                seen.add(about)
                if answered.get(about, datetime.min) >= at or prop(m, LAST_VERB) in REPLIED or prop(m, LIST_UNSUBSCRIBE) or \
                        NO_REPLY.search(getattr(m, "SenderEmailAddress", "") or ""):
                    continue
                found.append(self._whole(m, at))
            return found
        return self._call(get)

    @staticmethod
    def _prop(m, name: str):
        try:
            return m.PropertyAccessor.GetProperty(name)
        except Exception:  # how Outlook says there isn't one
            return None

    @staticmethod
    def _talk(m) -> str:
        """Which conversation an email belongs to."""
        return getattr(m, "ConversationID", "") or re.sub(r"^(?:(?:re|fw|fwd)\s*:\s*)+", "", (m.Subject or "").strip().lower())

    def _written(self, since: datetime) -> dict:
        """The conversations the user has written in after `since`, and when they last did."""
        last, sent = {}, self._folder(SENT).Items
        sent.Sort("[SentOn]", True)
        for i in range(1, min(sent.Count, FAR_BACK) + 1):
            m = sent.Item(i)
            if getattr(m, "Class", 43) != 43:
                continue
            if _naive(m.SentOn) < since:
                break
            last.setdefault(self._talk(m), _naive(m.SentOn))
        return last

    # ---------- the whole inbox in one go (inbox.py) ----------
    def whole_inbox(self, since: datetime, most: int = 40) -> list[dict]:
        """The emails that came after `since`, newest first, as `unanswered` gives them and with {bulk, important, unread, answered, mine, newest, elsewhere}.
        bulk: from a mailing list. important: the sender or the user marked it so. mine: the user has written in that conversation.
        newest: nothing newer came in it. elsewhere: the address a reply would go to, if it isn't the sender's. None is marked as read."""
        def get():
            self._catch_up()
            wrote, seen, found = self._written(since), set(), []
            items = self._folder(INBOX).Items
            items.Sort("[ReceivedTime]", True)
            for i in range(1, min(items.Count, FAR_BACK) + 1):
                m = items.Item(i)
                if getattr(m, "Class", 43) != 43:
                    continue
                at, about = _naive(m.ReceivedTime), self._talk(m)
                if at < since or len(found) >= most:
                    break
                found.append({**self._whole(m, at), "bulk": bool(self._prop(m, LIST_UNSUBSCRIBE)), "important": getattr(m, "Importance", 1) == 2 or getattr(m, "FlagStatus", 0) == 2,
                              "unread": bool(getattr(m, "UnRead", False)), "answered": wrote.get(about, datetime.min) >= at or self._prop(m, LAST_VERB) in REPLIED,
                              "mine": about in wrote, "newest": about not in seen, "elsewhere": self._elsewhere(m)})
                seen.add(about)
            return found
        return self._reading(get)

    @staticmethod
    def _elsewhere(m) -> str:
        own = (getattr(m, "SenderEmailAddress", "") or "").lower()
        try:
            to = [m.ReplyRecipients.Item(i).Address or "" for i in range(1, m.ReplyRecipients.Count + 1)]
        except Exception:
            return ""  # _write_answer looks again
        return next((a for a in to if a.lower() != own), "")

    def _still_in_inbox(self, mail: dict):
        """The very email that was shown to the user, if it is still there."""
        m = self._by_id(mail["id"])
        if m.Parent.EntryID != self._folder(INBOX).EntryID or (m.Subject or "") != mail["subject"] or _naive(m.ReceivedTime) != mail["at"]:
            raise ActionError("it isn't in your inbox any more")
        return m

    def _newsletter_accounts(self):
        """Map a store to its sole SMTP account. COM objects never leave the Outlook thread."""
        accounts = self._outlook().GetNamespace("MAPI").Accounts
        by_store = {}
        for i in range(1, accounts.Count + 1):
            account = accounts.Item(i)
            store = account.DeliveryStore
            if store is not None:
                key = store.StoreID
                by_store[key] = account if key not in by_store else None
        return {(key, a.SmtpAddress.strip().lower()): a for key, a in by_store.items() if a and a.SmtpAddress}

    def newsletter_pages(self, since, most, go_on):
        """Read both folders on every account in short calls. Yield plain labels, never MailItems."""
        def page(account, which, offset, previous):
            store = self._newsletter_accounts()[account].DeliveryStore
            items = store.GetDefaultFolder(which).Items
            sent = which == SENT
            items.Sort("[SentOn]" if sent else "[ReceivedTime]", True)
            if offset and items.Item(offset).EntryID != previous:
                raise ActionError("Outlook changed during the scan")
            rows, end = [], min(offset + 50, most, items.Count)
            for i in range(offset + 1, end + 1):
                if not go_on():
                    return [], 0, ""
                m = items.Item(i)
                previous = m.EntryID
                if getattr(m, "Class", 43) != 43:
                    continue
                at = _naive(m.SentOn if sent else m.ReceivedTime)
                if at < since:
                    return rows, 0, ""
                if sent:
                    rows.append((self._talk(m), at))
                    continue
                raw = self._prop(m, "http://schemas.microsoft.com/mapi/proptag/0x007D001F") or ""
                rows.append({"id": previous, "at": at, "account": account, "topic": self._talk(m),
                             "address": m.SenderEmailAddress or "", "sender": _sender(m), "subject": m.Subject or "",
                             "headers": str(raw), "bulk": bool(self._prop(m, LIST_UNSUBSCRIBE)),
                             "important": m.Importance == 2 or m.FlagStatus == 2, "unread": bool(m.UnRead),
                             "answered": self._prop(m, LAST_VERB) in REPLIED})
            return rows, end if end < items.Count else 0, previous

        accounts = self._call(lambda: list(self._newsletter_accounts()))
        if not accounts:
            raise ActionError("No unambiguous Outlook account")
        for account in accounts:
            written, checked = set(), since
            for which in (SENT, INBOX):
                offset, previous = 0, ""
                while go_on():
                    rows, offset, previous = self._call(page, account, which, offset, previous)
                    if which == SENT:
                        written.update(topic for topic, at in rows)
                        if offset == most:  # don't act on mail beyond the part of Sent Items we could check
                            checked = rows[-1][1] if rows else datetime.now()
                    else:
                        for row in rows:
                            row["mine"] = row["topic"] in written or row["at"] <= checked
                        yield rows
                    if not offset or offset >= most:
                        break

    def _newsletter_item(self, row):
        store, address = row["account"]
        item = self._outlook().GetNamespace("MAPI").GetItemFromID(row["id"], store)
        folder = self._newsletter_accounts()[(store, address)].DeliveryStore.GetDefaultFolder(INBOX)
        if (item.Parent.EntryID != folder.EntryID or item.Parent.StoreID != store or item.EntryID != row["id"]
                or (item.Subject or "") != row["subject"] or _naive(item.ReceivedTime) != row["at"]
                or (item.SenderEmailAddress or "").lower() != row["address"].lower() or bool(item.UnRead) != row["unread"]):
            raise ActionError("the newsletter has changed")
        return item

    def newsletter_label(self, mail: dict) -> dict:
        """Read a candidate's full safety information without opening it or changing its read flag."""
        def get():
            m = self._newsletter_item(mail) if mail.get("account") else self._still_in_inbox(mail)
            if (not m.UnRead and mail.get("unread", True) or self._prop(m, LAST_VERB) in REPLIED
                    or getattr(m, "FlagStatus", 0) == 2 or getattr(m, "Importance", 1) == 2):
                raise ActionError("the newsletter has changed")
            label = self._label(m)
            if mail.get("account"):
                label["elsewhere"] = self._elsewhere(m)
                label["received_by"] = self._prop(m, "http://schemas.microsoft.com/mapi/proptag/0x5D07001F") or ""
            return label
        return self._call(get)

    def move_newsletter(self, row, *, junk):
        """Only this unread item, only in its own store. Never delete or move a conversation."""
        def move():
            m = self._newsletter_item(row)
            if (not m.UnRead or self._prop(m, LAST_VERB) in REPLIED or m.Importance == 2 or m.FlagStatus == 2
                    or (self._prop(m, "http://schemas.microsoft.com/mapi/proptag/0x007D001F") or "") != row["headers"]):
                raise ActionError("the newsletter has changed")
            self._acting()
            if junk:
                destination = self._newsletter_accounts()[row["account"]].DeliveryStore.GetDefaultFolder(23)  # olFolderJunk
            else:
                folders = m.Parent.Folders
                destination = next((f for f in folders if f.Name == "Newsletters"), None)
                if destination is None:
                    destination = folders.Add("Newsletters")
            if destination.StoreID != row["account"][0]:
                raise ActionError("wrong mailbox")
            m.Move(destination)
        self._call(move)

    def unsubscribe_email(self, address: str, account=None):
        """A separate plain message. Bind both the store and SMTP address and check them again after resolution."""
        from ..unsubscribe_headers import ADDRESS, public_address

        def send():
            app = self._outlook()
            # An Outlook session must always supply an explicit account. A standalone message
            # factory without MAPI has no account selector.
            if not account and (isinstance(self, Outlook) or hasattr(app, "GetNamespace")):
                raise ActionError("I couldn't verify which account received it")
            mail = app.CreateItem(MAIL_ITEM)
            if account:
                mail.SendUsingAccount = self._newsletter_accounts()[account]
            mail.Recipients.Add(address)
            mail.Subject = mail.Body = "unsubscribe"
            if self._resolve(mail) or mail.Recipients.Count != 1 or mail.Recipients.Item(1).Address.lower() != address.lower():
                raise ActionError("Outlook couldn't verify the unsubscribe address")
            if account:
                actual = mail.SendUsingAccount
                if (not actual or (actual.DeliveryStore.StoreID, actual.SmtpAddress.lower()) != account
                        or getattr(mail, "SentOnBehalfOfName", "") or mail.Subject != "unsubscribe" or mail.Body.strip() != "unsubscribe"):
                    raise ActionError("Outlook couldn't verify the sending account")
            self._acting()
            mail.Send()

        if not ADDRESS.fullmatch(address):
            raise ActionError("Invalid address")
        if account:
            public_address(address.split("@")[1])
        self._call(send)

    def answer(self, mail: dict, body: str) -> str:
        """Send this as the reply to that email, and to nobody but its sender: "sent", "waiting" (in the Outbox) or "" (not known).
        Another email being written is left alone. Raises ActionError when nothing has gone."""
        try:
            kept = self._call(self._write_answer, mail, body)
        except ActionError:
            raise
        except Exception as e:  # nothing goes before send_kept
            raise ActionError("Outlook wouldn't let me write it") from e
        try:
            return self.send_kept(kept)
        except NotSent as wrong:
            try:
                self._call(lambda: self._kept_mail(kept).Delete())  # one of his left in Drafts would look half-written by the user
            except Exception as e:
                print(f"[outlook] a reply that didn't go is still in Drafts: {e.__class__.__name__}")
                raise wrong
            raise NotSent("Outlook wouldn't send it, so I threw my draft away", again=False) from wrong

    def _write_answer(self, mail: dict, body: str) -> dict:
        m = self._still_in_inbox(mail)
        if self._prop(m, LAST_VERB) in REPLIED:
            raise ActionError("you've answered it since")
        r = m.Reply()
        to = [(r.Recipients.Item(i).Address or "").lower() for i in range(1, r.Recipients.Count + 1)]
        if to != [(m.SenderEmailAddress or "").lower()]:
            r.Close(1)
            raise ActionError("the reply would go to another address than it came from")
        self._above(r, body, r.HTMLBody if r.BodyFormat == 2 else r.Body)
        self._acting()
        r.Save()
        return {"kept": [r.EntryID, r.Parent.StoreID], "to": r.To or "", "subject": r.Subject or "", "all": r.Body or ""}

    def _place(self, name: str, make: bool = False):
        """The user's folder of this name, in the inbox or beside it. make: in the inbox, if there is none."""
        inbox = self._folder(INBOX)
        for folders in (inbox.Folders, inbox.Parent.Folders):
            for i in range(1, folders.Count + 1):
                if folders.Item(i).Name.strip().lower() == name.lower():
                    return folders.Item(i)
        return inbox.Folders.Add(name) if make else None

    def put_away(self, mails: list[dict], folder: str, go_on=lambda: True) -> tuple[list[dict], list[tuple[dict, str]], str]:
        """Move these out of the inbox, one by one while go_on(). Returns what put_back() needs for each one moved, (email, why) for each that wasn't,
        and where they are, in words. Nothing is deleted or marked as read."""
        def move(mail):
            m = self._still_in_inbox(mail)
            to = self._place(folder, make=True)
            self._acting()
            there = m.Move(to)
            return {"id": there.EntryID, "subject": mail["subject"], "at": mail["at"].isoformat(), "sender": mail["sender"]}
        moved, left = [], []
        for mail in mails:
            if not go_on():
                left.append((mail, "you stopped me"))
                continue
            if self.is_stuck:  # no use waiting for it once for each
                left.append((mail, "Outlook isn't answering"))
                continue
            try:
                moved.append(self._call(move, mail))
            except Exception as e:
                left.append((mail, "Outlook stopped answering, so I can't tell whether it moved" if self.is_stuck and not isinstance(e, NotSent) else
                             str(e) if isinstance(e, ActionError) else "Outlook wouldn't move it"))
        return moved, left, f"your {folder} folder"

    def put_back(self, moved: list[dict], folder: str) -> list[dict]:
        """Back into the inbox. Returns those that aren't where he put them any more."""
        def back(e):
            place = self._place(folder)
            fits = lambda x: _naive(x.ReceivedTime).isoformat() == e["at"] and _sender(x) == e["sender"]  # an id can change when Outlook syncs
            item = self._among(place, e["subject"], 43, fits) if place else None
            if item is None:
                return False
            self._acting()
            item.Move(self._folder(INBOX))
            return True
        left, done = [], 0
        for e in moved:
            try:
                there = self._call(back, e, undone=NOT_DONE)
            except ActionError:
                if not done:
                    raise
                there = False
            done += bool(there)
            left += [] if there else [e]
        return left

    def _find(self, query: str, count: int, which: int = INBOX):
        items = self._folder(which).Items
        q = _quoted(_TITLE.sub("", (query or "").strip())).replace("%", "")
        if q:
            fields = ("fromname", "subject", "fromemail") if which == INBOX else ("displayto", "displaycc", "subject")
            items = items.Restrict("@SQL=(" + " OR ".join(
                f"\"urn:schemas:httpmail:{f}\" LIKE '%{q}%'" for f in fields) + ")")
        items.Sort({INBOX: "[ReceivedTime]", SENT: "[SentOn]"}.get(which, "[LastModificationTime]"), True)
        found, whole = [], re.compile(rf"\b{re.escape(q.replace("''", "'"))}\b", re.I)
        who = _sender if which == INBOX else lambda m: m.To or ""
        for i in range(1, min(items.Count, count + SKIPPED) + 1):
            m = items.Item(i)
            if getattr(m, "Class", 43) != 43:  # olMail: skip meeting requests and receipts
                continue
            if len(found) < count:
                found.append(m)
            elif whole.search(who(m)):
                return [m]
            if len(found) == count and (count > 1 or not q or "@" in q or whole.search(f"{who(found[0])} {found[0].Subject}")):
                break  # the one that is wanted, unless it only has the name inside another: Ali in Khalil
        return found

    def _outbox(self, query: str, count: int) -> list[str]:
        """What is waiting to go. Read as a table: opening an email in the Outbox can stop it being sent."""
        q = _quoted(_TITLE.sub("", (query or "").strip())).replace("%", "")
        table = self._folder(OUTBOX).GetTable("@SQL=(" + " OR ".join(
            f"\"urn:schemas:httpmail:{f}\" LIKE '%{q}%'" for f in ("displayto", "displaycc", "subject")) + ")"
            if q else "")
        table.Columns.Add("To")
        lines = []
        while not table.EndOfTable and len(lines) < count:
            row = table.GetNextRow()
            lines.append(f"to {row.Item('To') or 'nobody yet'}, about {row.Item('Subject') or 'nothing'}")
        return lines

    def search(self, query: str, count: int = 5, where: str = "") -> str:
        """where: inbox, sent, outbox or drafts; anything else looks in all of them."""
        return self._reading(self._search, query, max(1, min(count or 5, 10)), where)

    def _search(self, query: str, count: int, where: str = "") -> str:
        where = (where or "").strip().lower()
        places = [where] if where in PLACES else list(PLACES)
        parts = []
        for place in places:
            which, name = PLACES[place]
            if which == OUTBOX:
                lines = self._outbox(query, count)
            else:
                found = self._find(query, count, which)
                if not found and query and "@" not in query and arabic_names.arabic(arabic_names.key(query)):
                    # A display-only search. Never use this fallback to address, move or delete mail.
                    from ..messages import named

                    for m in self._find("", 100, which):
                        who = _sender(m) if which == INBOX else m.To or ""
                        if named(f"{who} {m.Subject or ''}", query):
                            found.append(m)
                            if len(found) == count:
                                break
                if which == INBOX:
                    lines = [f"from {_sender(m)}, about {m.Subject or 'nothing'}, {_when(m.ReceivedTime)}" for m in found]
                else:
                    lines = [f"to {m.To or 'nobody yet'}, about {m.Subject or 'nothing'}"
                             + (f", {_when(m.SentOn)}" if which == SENT else "") for m in found]
            if lines:
                parts.append(f"In {name}: " + "; ".join(lines) + ".")
        if parts:
            return " ".join(parts)
        names = [PLACES[p][1] for p in places]
        looked = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " or " + names[-1]
        return f"I found no emails{f' matching {query}' if query else ''} in {looked}."

    def read(self, query: str = "") -> str:
        return self._reading(self._read, query)

    def _read(self, query: str) -> str:
        found = self._find(query, 1)
        if not found:
            return f"I found no email matching {query}." if query else "Your inbox is empty."
        m = found[0]
        m.UnRead = False
        self._last_read, self.read_at = m.EntryID, time.time()
        body = _clean_body(m.Body)
        return (f"From {_sender(m)}, {_when(m.ReceivedTime)}, subject {m.Subject or 'none'}. "
                f"It says: {body or 'nothing, apart from attachments.'}")

    def find_email(self, query: str = "") -> str:
        """ "from Sara about Lunch", kept for delete_email. No query: the one just read out, else the newest."""
        def find():
            recent = [m for m in self._find("", 50) if m.EntryID == self._last_read] if self._last_read and not (query or "").strip() else []
            found = recent or self._find(query, 1)
            if not found:
                raise ActionError(f"I couldn't find an email matching {query} in your inbox." if query else "Your inbox is empty.")
            self._doomed = found[0]
            return f"from {_sender(found[0])}, about {found[0].Subject or 'nothing'}"
        return self._call(find)

    def delete_email(self) -> str:
        def delete():
            mail, self._doomed = self._doomed, None
            if mail is None:
                raise ActionError("I've lost track of which email that was.")
            self._note("email_restore", lambda: {"about": f"from {_sender(mail)} about {mail.Subject or 'nothing'}", "subject": mail.Subject or "",
                                                 "at": _naive(mail.ReceivedTime).isoformat()})
            self._acting()
            mail.Delete()
            self._last_read = ""
            return "It's in your Deleted Items."
        return self._call(delete)

    # ---------- attachments ----------
    def save_attachments(self, query: str, where: str = "", only: str = "", folder: Path | None = None) -> tuple[str, list[Path]]:
        """Save what is attached to the newest email matching `query` that has something attached, never over another file.
        where: inbox, sent or drafts; anything else looks in all of them. only: words of the file's name.
        Returns whose email it was, and the files."""
        return self._call(self._save_attachments, query, where, only, folder or _downloads())

    def _save_attachments(self, query: str, where: str, only: str, folder: Path) -> tuple[str, list[Path]]:
        where = (where or "").strip().lower()
        places = [where] if where in ("inbox", "sent", "drafts") else ["inbox", "sent", "drafts"]
        want, best, matched = re.findall(r"\w+", (only or "").lower()), None, False
        for place in places:
            for m in self._find(query, 25, PLACES[place][0]):
                matched = True
                files = [a for a in _attached(m) if all(w in a.FileName.lower() for w in want)]
                if files:
                    at = _naive({"inbox": lambda: m.ReceivedTime, "sent": lambda: m.SentOn}.get(place, lambda: m.LastModificationTime)())
                    if best is None or at > best[0]:
                        best = (at, place, m, files)
                    break
        about = f" matching {query}" if query else ""
        if best is None:
            raise ActionError(f"I found no email{about} with {f'{only} attached' if only else 'anything attached'}." if matched or not query else
                              f"I couldn't find an email{about}.")
        _, place, mail, files = best
        folder.mkdir(parents=True, exist_ok=True)
        saved = []
        for a in files:
            path = _free(folder / _file_name(a.FileName))
            try:
                with file_io.staged(path) as part:
                    a.SaveAsFile(str(part))
            except OSError as e:
                raise ActionError(file_io.message(e)) from e
            saved.append(path)
        whose = f"from {_sender(mail)}" if place == "inbox" else f"to {mail.To or 'nobody yet'}"
        return f"{whose}, {_when(best[0])}", saved

    # ---------- writing ----------
    def draft(self, to: str, subject: str, body: str, again: bool = False, show: bool = False) -> str:
        """again: put it in the email already written, if that is still there and unsent. show: open it in a window."""
        if not IS_WINDOWS:
            raise ActionError("Email only works on Windows.")
        try:
            return self._call(self._draft_mail, to, subject, body, again, show)
        except ActionError as e:
            if str(e) not in WITHOUT:
                raise
        # No classic Outlook: hand a filled-in draft to the default mail app instead.
        webbrowser.open(f"mailto:{quote(to)}?subject={quote(subject)}&body={quote(body)}")
        self.has_draft = False
        return "The draft is open in your mail app. Have a look, and press send when you're happy."

    def _draft_mail(self, to: str, subject: str, body: str, again: bool = False, show: bool = False) -> str:
        mail = self._still_open() if again and not self._reply_of[0] else None
        if mail is None:
            mail, self._files = self._outlook().CreateItem(MAIL_ITEM), []
        while mail.Recipients.Count:
            mail.Recipients.Remove(1)
        people = [p.strip() for p in re.split(r"[;,]| and ", to or "") if p.strip()]
        for p in people:
            mail.Recipients.Add(p)
        mail.Subject = subject or ""
        mail.Body = body or ""
        unresolved = self._resolve(mail)
        self.which = self._several_of(unresolved)
        self._reply_of = ("", "")
        self._put(mail, show)
        seen = self._kept is None
        if not people:
            return "The draft is open on screen, but it needs someone to send it to." if seen else \
                "The email is written, but it needs someone to send it to. Who is it for?"
        if unresolved:
            who = f"I couldn't find {' or '.join(unresolved)} in your contacts"
            return (f"{who}, so please check the To line. The draft is open on screen. Say send it when it's ready.") if seen else \
                f"{who}. The email is written, so just tell me their address, or say show me the email."
        return "The draft is open on screen. Shall I send it?" if seen else \
            f"It's to {_names(mail)}{f', about {mail.Subject}' if mail.Subject else ''}. {_gist(body)} Shall I send it?"

    def _several_of(self, names: list[str]) -> WhichOne | None:
        """The first of these that fits several people who have written to the user, so that he can ask which."""
        for name in names:
            if "@" not in name:
                try:
                    self._whose(name)
                except WhichOne as e:
                    return e
                except Exception as e:  # then he says that he couldn't find them
                    print(f"[mail] {e.__class__.__name__}")
        return None

    @staticmethod
    def _resolve(mail) -> list[str]:
        try:
            mail.Recipients.ResolveAll()
        except Exception:
            pass
        bad = []
        for i in range(1, mail.Recipients.Count + 1):
            r = mail.Recipients.Item(i)
            if not r.Resolved:
                bad.append(r.Name)
        return bad

    def reply(self, query: str, body: str, everyone: bool = False, again: bool = False, show: bool = False, id: str = "") -> str:
        """id: the very email to answer, from unanswered() or newest_email(), rather than the newest that fits `query`."""
        return self._call(self._reply, query, body, everyone, again, show, id)

    def _reply(self, query: str, body: str, everyone: bool, again: bool = False, show: bool = False, id: str = "") -> str:
        found = [self._by_id(id)] if id else self._find(query, 1)
        if not found:
            raise ActionError(f"I couldn't find an email matching {query} to reply to.")
        m = found[0]
        r = self._still_open() if again and self._reply_of[0] == m.EntryID else None
        other = r if r is not None and self._reply_of[2:] == (not everyone,) else None  # it was to everyone and now is to one of them, or the other way round
        if r is None or other is not None:
            r = m.ReplyAll() if everyone else m.Reply()
            self._reply_of, self._files = (m.EntryID, r.HTMLBody if r.BodyFormat == 2 else r.Body, bool(everyone)), self._carry(other, r) if other is not None else []
        quoted = self._reply_of[1]
        self._above(r, body, quoted)
        self._put(r, show or (other is not None and self._kept is None))
        if other is not None:
            self._acting()
            other.Delete() if other.EntryID else other.Close(1)  # 1: without saving it
        if self._kept is None:
            return f"Your reply to {_sender(m)} is open on screen. Shall I send it?"
        return f"Your reply{' to everyone' if everyone else ''} to {_sender(m)}{f', about {m.Subject}' if m.Subject else ''}. {_gist(body)} Shall I send it?"

    @staticmethod
    def _above(r, body: str, quoted: str):
        """Put the reply above the email it answers."""
        if r.BodyFormat == 2:  # HTML
            text = html.escape(body).replace("\n", "<br>")
            r.HTMLBody = re.sub(r"(?i)(<body[^>]*>)", lambda b: f"{b.group(1)}<div>{text}</div><br>", quoted, count=1) \
                if re.search(r"(?i)<body", quoted) else f"<div>{text}</div><br>" + quoted
        else:
            r.Body = body + "\n\n" + quoted

    def _carry(self, old, new) -> list[str]:
        """Put the files Jarvis attached to one email on another. Returns their names."""
        with tempfile.TemporaryDirectory(prefix="jarvis-") as folder:
            for i in range(1, old.Attachments.Count + 1) if self._files else ():
                a = old.Attachments.Item(i)
                if a.FileName in self._files:
                    a.SaveAsFile(str(Path(folder, a.FileName)))
                    new.Attachments.Add(str(Path(folder, a.FileName)))
        return self._files

    def _put(self, mail, show: bool = False):
        """The email is written: keep it in Drafts, or in its window if it has one or should."""
        self._acting()
        if show or self.show or (mail is self._shown and self._kept is None):
            self._keep_open()
            mail.Display(False)
            self._kept = None
        else:
            mail.Save()
            self._kept = (mail.EntryID, mail.Parent.StoreID)
        self._draft, self.has_draft, self._shown = mail, True, mail
        self._drafted = self._out = self._prepare(mail)
        self._as_written = self._words_of(mail)

    def attach(self, paths: list[str]):
        """Put these files on the email Jarvis last wrote, which hasn't been sent. One that is on it already isn't added twice."""
        self._call(self._attach, paths)

    def _attach(self, paths: list[str]):
        mail = self._still_open()
        if mail is None:
            raise ActionError("There's no unsent email of mine to attach that to.")
        for path in paths:
            on = [mail.Attachments.Item(i) for i in range(mail.Attachments.Count, 0, -1)]
            for a in on:  # the same file again, perhaps changed since
                if a.FileName == Path(path).name:
                    a.Delete()
            self._put_on(mail, Path(path))
            self._files = [f for f in self._files if f != Path(path).name] + [Path(path).name]
        mail.Save()
        self._draft, self.has_draft, self._drafted = mail, True, self._prepare(mail)  # this is the one a yes sends
        self._out = self._drafted

    @staticmethod
    def _put_on(mail, path: Path):
        try:
            mail.Attachments.Add(str(path))
        except Exception:  # Word may have it locked: a copy of it as it was last saved
            with tempfile.TemporaryDirectory(prefix="jarvis-") as folder:
                mail.Attachments.Add(shutil.copy(path, folder))

    def detach(self, name: str = "") -> list[str]:
        """Take off the files Jarvis attached, or the one with these words in its name. Returns their names."""
        return self._call(self._detach, name)

    def _detach(self, name: str) -> list[str]:
        mail, words = self._still_open(), re.findall(r"\w+", name.lower())
        off = [f for f in self._files if all(w in f.lower() for w in words)] if mail else []
        for i in range(mail.Attachments.Count, 0, -1) if off else ():
            if mail.Attachments.Item(i).FileName in off:
                mail.Attachments.Item(i).Delete()
        if off:
            mail.Save()
            self._draft, self.has_draft, self._drafted = mail, True, self._prepare(mail)
            self._out = self._drafted
        self._files = [f for f in self._files if f not in off]
        return off

    def attached(self) -> list[str]:
        """The names of the files Jarvis put on the email he last wrote."""
        return list(self._files)

    def files_on(self) -> list[str]:
        """The names of all the files on the email send_draft would send, whoever put them there."""
        def names():
            mail = self._still_open() if self._kept and self._draft is self._shown else self._draft
            return [a.FileName for a in _attached(mail)] if mail is not None else []
        return self._call(names) if self._pool and self._draft is not None else []

    def show_draft(self) -> bool:
        """Open the email Jarvis last wrote in a window. False if there is none waiting."""
        return bool(self._pool and self._shown is not None and self._call(self._show_draft))

    def _show_draft(self) -> bool:
        mail = self._still_open()
        if mail is None:
            return False
        self._keep_open()
        mail.Display(False)
        self._kept = None
        if self._draft is not None:
            self._draft = mail
        return True

    def bin_draft(self) -> bool:
        """Throw away the email Jarvis last wrote, if it is only in Drafts. One in a window is the user's to close."""
        def throw():
            mail = self._still_open() if self._kept else None
            if mail is None:
                return False
            mail.Delete()
            self._shown = self._kept = self._out = None
            self.discard_draft()
            return True
        return bool(self._pool and self._kept and self._call(throw))

    def _still_open(self):
        """The email Jarvis last wrote, if it hasn't been sent, thrown away or, in a window, closed."""
        # One in Drafts is still there after Outlook has closed; a window isn't.
        app = None if self._shown is None else self._outlook() if self._kept else self._running()
        if app is None:
            return None
        try:
            if self._kept:  # read afresh: the user may have changed it in Drafts, sent it or deleted it
                mail = app.GetNamespace("MAPI").GetItemFromID(*self._kept)
                if mail.Sent or mail.Parent.EntryID != self._folder_of(mail, DRAFTS):
                    return None
                self._shown = mail
                return mail
            if self._shown.Sent:
                return None
            window = self._shown.GetInspector
            open_now = [app.Inspectors.Item(i).Caption for i in range(1, app.Inspectors.Count + 1)]
            return self._shown if window.Caption in open_now else None
        except Exception:
            return None  # closed or sent since

    def _folder_of(self, mail, which: int) -> str:
        """The id of the user's Drafts (or another such folder) in the account that `mail` is in."""
        try:
            return mail.Parent.Store.GetDefaultFolder(which).EntryID
        except Exception:
            return self._folder(which).EntryID

    def shown_draft(self) -> dict | None:
        """The new email Jarvis last wrote, as it stands now. None for a reply, or once it's gone."""
        return self._call(self._read_shown) if self._pool and self._shown is not None else None

    def _read_shown(self) -> dict | None:
        mail = self._still_open() if not self._reply_of[0] else None
        return {"to": mail.To or "", "subject": mail.Subject or "", "body": (mail.Body or "").strip()} if mail else None

    def addressed(self) -> dict | None:
        """Whom the email send_draft would send is to, and its subject, only to show them: nothing is picked or changed by asking."""
        return self._call(self._read_address) if self._pool and self._draft is not None else None

    def _read_address(self) -> dict | None:
        try:
            mail = self._still_open() if self._kept and self._draft is self._shown else self._draft
            copies = getattr(mail, "CC", "") or ""
            return {"to": mail.To or "", "subject": mail.Subject or "", **({"cc": copies} if isinstance(copies, str) and copies else {})}
        except Exception:  # as it was when he wrote it
            d = self._drafted
            return {"to": d.to, "subject": d.subject} if d else None

    def open_draft(self) -> dict | None:
        """The unsent email on screen, or the one Jarvis last wrote, as {to, subject, body}, ready for send_draft. None if there isn't one."""
        return self._call(self._open_draft) if self._pool else None

    def _open_draft(self) -> dict | None:
        app = self._outlook() if self._kept else self._running()
        if app is None:
            self.discard_draft()
            return None
        if self._draft is not None and self._kept:
            self._draft = self._still_open()
        mails = [self._draft] if self._draft is not None else []
        try:
            windows = [app.ActiveInspector()]
            windows += [app.Inspectors.Item(i) for i in range(1, app.Inspectors.Count + 1)]
            mails += [w.CurrentItem for w in windows if w is not None]
        except Exception:
            pass
        if self._draft is None and self._kept:  # after any the user has open
            mails.append(self._still_open())
        for mail in filter(None, mails):
            try:
                if mail.Class != 43 or mail.Sent:
                    continue
                found = {"to": mail.To or "", "subject": mail.Subject or "", "body": mail.Body or ""}
            except Exception:
                continue  # closed since
            self._draft, self.has_draft = mail, True
            self._drafted = self._prepare(mail)
            return found
        self.discard_draft()
        return None

    @staticmethod
    def _recipients(mail) -> str:
        """Display names can stay the same when an address or a copy recipient changes."""
        people = []
        for i in range(1, mail.Recipients.Count + 1):
            person = mail.Recipients.Item(i)
            if not person.Resolved:
                return ""  # the user still has to fill in the address
            # One of the user's own groups has no address, only its name.
            address = getattr(person, "Address", "") or _address(person.AddressEntry) or getattr(person, "Name", "") or ""
            people.append((getattr(person, "Type", 1), address.lower()))
        copies = [" ".join((getattr(mail, k, "") or "").split()) for k in ("CC", "BCC")]
        return hashlib.sha256(json.dumps((sorted(people), copies)).encode()).hexdigest() if people else ""

    def _same_people(self, mail, drafted):
        if drafted and drafted.recipients and self._recipients(mail) != drafted.recipients:
            self.discard_draft()
            raise NotSent("The recipients changed in Outlook. Check the draft and ask me again.", again=False)

    def send_draft(self) -> str:
        if not self.has_draft:
            raise ActionError("There's no draft waiting to be sent.")
        self.by_hand = None
        return self._call(self._send, late="Outlook isn't answering, so I can't tell whether that email went. I'll say so when I know. "
                                           "Check Sent Items and the Outbox before sending it again.", undone=NOT_SENT)

    def _send(self) -> str:
        mail, drafted = self._draft, self._drafted
        if self._kept and mail is self._shown:
            mail = self._still_open()
            if mail is None:
                return self._already_gone(drafted, None)
        try:
            bad = self._resolve(mail)
            if bad:
                raise ActionError(f"I still can't find {' or '.join(bad)}. Fix the To line, then say send it.")
            if not self._kept or mail is not self._shown:
                self._keep_open()
            sending = self._prepare(mail)
        except ActionError:
            raise
        except Exception as e:
            return self._already_gone(drafted, e)
        self._same_people(mail, drafted)
        self._acting()
        self._see_changes(mail if mail is self._shown else None)
        earlier = self._last
        # Known about before it goes, so if Outlook hangs now, Jarvis won't offer to send it twice.
        self._last, self._shown, self._kept, kept = sending, None, None, (self._shown, self._kept)
        self.discard_draft()
        try:
            mail.Send()
        except Exception as e:
            try:
                unsent = not mail.Sent
            except Exception:
                return self._already_gone(sending, e)
            if unsent and self._look(sending) == "unknown":
                self._last, (self._shown, self._kept) = earlier, kept
                raise ActionError("Outlook wouldn't send it. The email is still " + (
                    "in your Drafts. Say show me the email to look at it, or send it to try again." if self._kept else
                    "open, so check it for a warning, then say send it.")) from e
        self._out = None
        self._push(sending)
        if sending.state != "sent" and self._no_window():  # it may let the email go only once it has one
            self._keep_open()
            self._push(sending)
        return self._report(sending)

    def _push(self, sending: Sending | None = None):
        """Have Outlook send what is in the Outbox now, not at its next round, and watch this email go.
        One left there when Outlook closed can otherwise sit for minutes after it opens again."""
        try:
            self._outlook().GetNamespace("MAPI").SendAndReceive(False)
        except Exception:
            pass
        until = time.monotonic() + self.sent_check_seconds
        while sending and self._look(sending) != "sent" and time.monotonic() < until:
            time.sleep(0.3)

    def _already_gone(self, drafted: Sending | None, error: Exception | None) -> str:
        """The email can't be reached any more: the user closed it, or pressed Send themselves."""
        self.discard_draft()
        if drafted and self._look(drafted) != "unknown":
            self._last = drafted
            return self._report(drafted)
        raise ActionError("That email is no longer there, and I can't see it in Sent Items or the Outbox. "
                          "It may have been closed without sending.") from error

    def discard_draft(self):
        self._draft, self.has_draft = None, False  # left in its window or in Drafts for the user
        self._drafted = None

    # ---------- to go later (later.py) ----------
    def keep_for_later(self) -> dict:
        """The email that is waiting for "send it", which stays in Drafts until then: who it is to, what it says, and where it is."""
        return self._call(self._put_by)

    def keep_offline(self) -> dict:
        return self._call(self._put_by, True)

    @staticmethod
    def _exact(mail) -> dict:
        """An offline yes applies only to these addresses and this exact draft. Don't copy the quoted thread."""
        recipients = [mail.Recipients.Item(i).Address for i in range(1, mail.Recipients.Count + 1)]
        if not all(recipients) or getattr(mail, "CC", "") or getattr(mail, "BCC", "") or mail.Attachments.Count:
            raise NotSent("Please check this draft yourself before sending.", again=False)
        body = (mail.Body or "") + ("\0" + mail.HTMLBody if mail.BodyFormat == 2 else "")
        return {"addresses": recipients, "body_hash": hashlib.sha256(body.encode()).hexdigest()}

    def _delivery_mark(self, mail) -> str:
        """Bind a delayed send to the draft without keeping another copy of its contents."""
        files = getattr(mail, "Attachments", None)
        attached = []
        for i in range(1, files.Count + 1) if files is not None else ():
            part = files.Item(i)
            attached.append(part.FileName)
        # Outlook writes the HTML, the spaces and the sizes its own way once a draft is saved and opened again, so what is said counts, and where links lead.
        links = sorted({html.unescape(a) for a in re.findall(r"""href\s*=\s*["']?(https?:[^"'\s>]+)""", (mail.HTMLBody or "") if mail.BodyFormat == 2 else "", re.I)})
        data = (self._recipients(mail), *(" ".join((s or "").split()) for s in (mail.Subject, mail.Body)), links, attached)
        return hashlib.sha256(json.dumps(data).encode()).hexdigest()

    def _check_delivery(self, mail, kept):
        if "delivery" in kept and self._delivery_mark(mail) != kept["delivery"]:
            raise NotSent("The email changed in Drafts. Please review it in Outlook before sending.", again=False)

    def _put_by(self, offline=False) -> dict:
        mail = self._still_open() if self._draft is self._shown else self._draft
        if mail is None:
            raise ActionError("That email is no longer there, so nothing is set.")
        bad = self._resolve(mail)
        if bad or not mail.Recipients.Count:
            raise ActionError(f"I can't find {' or '.join(bad)}, so nothing is set. What is their address?" if bad else "That email needs someone to send it to first.")
        self._same_people(mail, self._drafted)
        mail.Save()
        exact = self._exact(mail) if offline else None
        body = self._own_words(mail.Body or "")
        self._see_changes(mail if mail is self._shown else None)
        self._out = None
        kept = {"kept": [mail.EntryID, mail.Parent.StoreID], "to": mail.To or "", "subject": mail.Subject or "", "all": mail.Body or "", "body": body, "reply_of": list(self._reply_of)}
        if offline:
            kept.pop("all")
            kept.pop("reply_of")
            kept["exact"] = exact
        else:
            kept["delivery"] = self._delivery_mark(mail)
        self.discard_draft()
        self._shown = self._kept = None
        self._files = []
        return kept

    def _own_words(self, body: str) -> str:
        """Without the email it answers, which is below it."""
        if not self._reply_of[0]:
            return body.strip()
        return re.split(r"\n\s*(?:_{10,}|-{3,} ?Original Message|From: |> )", body.replace("\r\n", "\n"), maxsplit=1)[0].strip()

    # ---------- what the user made of it (taste.py) ----------
    def _words_of(self, mail) -> str:
        try:
            return self._own_words(mail.Body or "")
        except Exception:  # only to learn from: the email goes all the same
            return ""

    def _see_changes(self, mail):
        """Note in by_hand how it differs from what he had written, if it does. None: it is an email of the user's own."""
        was, now = self._as_written, self._words_of(mail)
        flat = lambda s: " ".join(s.split())
        try:
            self.by_hand = (was, now, mail.To or "") if self._out and was and now and flat(was) != flat(now) else None
        except Exception:
            self.by_hand = None

    def sent_by_hand(self) -> tuple | None:
        """by_hand, once the user has sent the email he last wrote from Outlook themselves. It never starts Outlook."""
        if not (self._pool and self._out) or self.is_stuck:
            return None

        def look():
            app, out = self._running(), self._out
            if app is None or out is None or "sent" not in out.before or self._still_open() is not None:
                return None
            new = self._ids(out, "sent") - out.before["sent"]
            if not new:
                return None  # in the Outbox, or closed without sending
            self._see_changes(app.GetNamespace("MAPI").GetItemFromID(next(iter(new))))
            self._out, pair, self.by_hand = None, self.by_hand, None
            return pair
        return self._call(look)

    def _kept_mail(self, kept: dict):
        """That email in Drafts. Raises NotSent if it isn't there, or no longer as it was agreed to."""
        try:
            mail = self._outlook().GetNamespace("MAPI").GetItemFromID(*kept["kept"])
            there = not mail.Sent and mail.Parent.EntryID == self._folder_of(mail, DRAFTS)
        except ActionError as e:
            raise NotSent(str(e)) from e
        except Exception as e:
            if self._app is None or not self._alive(self._app):
                raise NotSent(LOST) from e
            there = False
        if not there:
            raise NotSent("It's no longer in your Drafts, so it was sent from there or thrown away, and I've sent nothing.", again=False)
        return mail

    def _as_agreed(self, kept: dict):
        mail = self._kept_mail(kept)
        if "exact" in kept:
            if (self._resolve(mail) or self._exact(mail) != kept["exact"]
                    or (mail.To, mail.Subject or "") != (kept["to"], kept["subject"])):
                raise NotSent("The draft changed. Please check it before sending.", again=False)
            return mail
        flat = lambda s: " ".join((s or "").split())
        if any(flat(a) != flat(b) for a, b in ((mail.To, kept["to"]), (mail.Subject, kept["subject"]), (mail.Body, kept["all"]))):
            raise NotSent("It has been changed in your Drafts since, so it's yours to look at and send from there.", again=False)
        bad = self._resolve(mail)
        self._check_delivery(mail, kept)
        if bad:
            raise NotSent(f"Outlook can't find {' or '.join(bad)} any more.", again=False)
        return mail

    def send_kept(self, kept: dict) -> str:
        """Send it, just as it was agreed to, leaving any other email being written alone: "sent", "waiting" (in the Outbox) or "" (not known).
        Raises NotSent when nothing has gone."""
        try:
            self._call(lambda: self._as_agreed(kept) and None)  # by itself, as Outlook may have to start first
        except NotSent:
            raise
        except Exception as e:
            raise NotSent(str(e) if isinstance(e, ActionError) else LOST) from e
        try:
            return self._call(self._send_kept, kept)
        except NotSent:
            raise
        except Exception as e:  # it may be going
            print(f"[outlook] {e.__class__.__name__}: {e}")
            return ""

    def _send_kept(self, kept: dict) -> str:
        mail = self._as_agreed(kept)
        try:
            sending = self._prepare(mail)
        except Exception as e:
            raise NotSent(LOST) from e
        # Collecting Sent Items can take time while Outlook is still editable.
        self._check_delivery(mail, kept)
        self._acting()
        try:
            mail.Send()
        except Exception as e:
            try:
                unsent = not mail.Sent and mail.Parent.EntryID == self._folder_of(mail, DRAFTS)
            except Exception:
                unsent = False
            if unsent and self._look(sending) == "unknown":
                raise NotSent("Outlook wouldn't send it. It's still in your Drafts.", again=False) from e
        self._push(sending)
        if sending.state != "sent" and self._no_window():
            self._keep_open()
            self._push(sending)
        return {"sent": "sent", "outbox": "waiting"}.get(sending.state, "")

    # ---------- written and sent by himself (errand_post.py) ----------
    def whose(self, name: str) -> tuple[str, str]:
        """(address, name) of someone, from the address book or the emails they have sent. Raises WhichOne when several fit."""
        return self._call(self._whose, name.strip())

    def _whose(self, name: str) -> tuple[str, str]:
        if "@" in name:
            return name, name
        space = self._outlook().GetNamespace("MAPI")
        if name.lower() in ("me", "myself"):
            return space.Accounts.Item(1).SmtpAddress, "you"
        who = space.CreateRecipient(name)
        if who.Resolve():
            return _address(who.AddressEntry), who.Name
        words = _TITLE.sub("", name).lower().split()
        people = {}
        for m in self._find(name, 10):
            if all(w in _sender(m).lower() for w in words) and not NO_REPLY.search(getattr(m, "SenderEmailAddress", "") or ""):
                people.setdefault(_address(m.Sender).lower(), _sender(m))
        if not people:
            raise ActionError(f"I couldn't find {name} in your contacts or emails. What is their address?")
        if len(people) > 1:
            raise WhichOne(name, list(people.items()))
        return next(iter(people.items()))

    def compose(self, to: tuple[str, str], subject: str, body: str, files=(), reply_to: str = "") -> dict:
        """An email in Drafts, for send_kept, that leaves the one being written with the user alone. reply_to: the id of the email it answers."""
        return self._call(self._compose, to, subject, body, files, reply_to)

    def _compose(self, to, subject, body, files, reply_to) -> dict:
        if reply_to:
            answered = self._by_id(reply_to)
            mail = answered.Reply()
            quoted = mail.HTMLBody if mail.BodyFormat == 2 else mail.Body
            self._above(mail, body, quoted)
            reply_of = [answered.EntryID, quoted, False]
        else:
            mail, reply_of = self._outlook().CreateItem(MAIL_ITEM), ["", ""]
            mail.Recipients.Add(to[0])
            mail.Subject, mail.Body = subject, body
        bad = self._resolve(mail)
        if bad:
            raise ActionError(f"Outlook can't find {' or '.join(bad)}.")
        for path in files:
            self._put_on(mail, Path(path))
        self._acting()
        mail.Save()
        return {"kept": [mail.EntryID, mail.Parent.StoreID], "to": mail.To or "", "subject": mail.Subject or "", "all": mail.Body or "",
                "body": body, "reply_of": reply_of, "delivery": self._delivery_mark(mail)}

    def take_back(self, kept: dict):
        """Make it the email being written again, to be changed in place."""
        def back():
            self._shown = self._kept_mail(kept)
            self._kept, self._reply_of = tuple(kept["kept"]), tuple(kept["reply_of"])
            self.discard_draft()
        self._call(back)

    # ---------- did it go? ----------
    def _prepare(self, mail) -> Sending:
        s = Sending(mail.To or "", mail.Subject or "", recipients=self._recipients(mail))
        for place, which in (("sent", SENT), ("outbox", OUTBOX)):
            try:
                folders = [self._folder(which)]
                account = mail.SendUsingAccount
                if account is not None:
                    folders.append(account.DeliveryStore.GetDefaultFolder(which))
                if place == "sent" and mail.SaveSentMessageFolder is not None:
                    folders.append(mail.SaveSentMessageFolder)
                s.folders[place] = list(dict.fromkeys((f.EntryID, f.StoreID) for f in folders))
                s.before[place] = self._ids(s, place)
            except Exception:
                s.before.pop(place, None)  # no "before" means nothing found later proves anything
        return s

    def _ids(self, s: Sending, place: str) -> set:
        """Ids of the emails with this subject in that place, read as a table so none is opened."""
        prop = '"urn:schemas:httpmail:subject"'
        test = f"{prop} = '{_quoted(s.subject)}'" if s.subject else f"{prop} IS NULL"
        ns, ids = self._outlook().GetNamespace("MAPI"), set()
        for folder in s.folders[place]:
            table = ns.GetFolderFromID(*folder).GetTable("@SQL=" + test)
            while not table.EndOfTable:
                ids.add(table.GetNextRow().Item("EntryID"))
        return ids

    def _look(self, s: Sending) -> str:
        """Where the email is now: "sent", "outbox", or "unknown" when it can't be seen in either."""
        s.state = "unknown"
        for place in ("sent", "outbox"):
            try:
                if place in s.before and (new := self._ids(s, place) - s.before[place]):
                    if s.follow_up and place == "sent":
                        if len(new) != 1:
                            continue
                        mail = self._by_id(new.pop())
                        if (not mail.Sent or getattr(mail, "ConversationID", s.follow_up.conversation) != s.follow_up.conversation
                                or mail.Recipients.Count != 1
                                or _address(mail.Recipients.Item(1).AddressEntry).lower() != s.follow_up.address.lower()):
                            continue
                    s.state = place
                    break
            except Exception:
                continue
        return s.state

    @staticmethod
    def _report(s: Sending, again: bool = False) -> str:
        who = f" to {s.to}" if s.to and not s.follow_up else ""
        if s.state == "sent":
            return f"That email{who} has already gone. It's in Sent Items, sent {_when(s.at)}." if again \
                else f"Sent{who}."
        if s.state == "outbox":
            return (f"The email{who} is in the Outbox but hasn't left yet. Outlook should send it once it's online, "
                    "so there's no need to send it again.")
        return (f"I told Outlook to send the email{who}, but I can't see it in Sent Items or the Outbox, so I can't "
                "confirm it went. Check Sent Items before sending it again.")

    def last_sent(self) -> Sending | None:
        """The last email Jarvis told Outlook to send: a new object for each."""
        return self._last

    def sent_since(self, seconds: float) -> bool:
        """Whether Jarvis told Outlook to send an email in the last so many seconds."""
        return self._last is not None and (datetime.now() - self._last.at).total_seconds() < seconds

    def email_status(self) -> str:
        """Look again for the last email Jarvis sent, and say where it is."""
        return self._reading(self._status)

    def _status(self) -> str:
        if self._last is None:  # sent before a restart, or by hand
            waiting = self._outbox("", 3)
            if not waiting:
                raise ActionError("Nothing is waiting in the Outbox, and I haven't sent an email since I started. "
                                  "I can search Sent Items if you tell me who it was to.")
            self._push()
            return f"Still in the Outbox: {'; '.join(waiting)}. I've told Outlook to send what's there now."
        if self._look(self._last) == "outbox":
            self._keep_open()
            self._push(self._last)
        return self._report(self._last, again=True)

    def about_last(self) -> str:
        """The last email sent, for a model's prompt. Empty if there is none. Doesn't ask Outlook."""
        s = self._last
        if s is None or s.follow_up:
            return ""
        state = {"sent": "It was seen in Sent Items, so it did go.",
                 "outbox": "When last checked it was in the Outbox and had not left yet.",
                 "unknown": "Outlook was told to send it, but it was not seen in Sent Items, so it isn't confirmed."}
        return f"The last email you sent was to {s.to or 'someone'}, subject \"{s.subject}\", {_when(s.at)}. {state[s.state]}"

    # ---------- calendar ----------
    def calendar(self, day: str = "today") -> str:
        return self._reading(self._calendar, day)

    def _events(self, start: datetime, end: datetime, words=(), most: int = 12) -> list:
        """What is on between the two, in order. words: only events with a word starting with each of these in the title."""
        items = self._folder(CALENDAR).Items
        items.IncludeRecurrences = True
        items.Sort("[Start]")
        events = []
        # Outlook reads dates in the PC's own date format, and takes 05/01 for the 5th of January or the 1st of May without
        # a word. So try the PC's own order first, then the others, and check each result's real times here.
        first, formats = _day_order(), ["%m/%d/%Y %I:%M %p", "%d/%m/%Y %H:%M", "%Y-%m-%d %H:%M"]
        for fmt in formats[first:first + 1] + formats[:first] + formats[first + 1:]:
            try:
                found = items.Restrict(f"[Start] < '{end.strftime(fmt)}' AND [End] > '{start.strftime(fmt)}'")
            except Exception:
                continue
            item = found.GetFirst()
            while item is not None and len(events) < most:
                if _naive(item.Start).timestamp() < end.timestamp() and _naive(item.End).timestamp() > start.timestamp() and \
                        all(re.search(rf"\b{re.escape(w)}", (item.Subject or "").lower()) for w in words):
                    events.append(item)
                item = found.GetNext()
            break
        return events

    @staticmethod
    def _told(e) -> dict:
        return {"id": e.EntryID, "subject": (e.Subject or "").strip() or "Something untitled",
                "start": _naive(e.Start), "end": _naive(e.End), "location": (e.Location or "").strip(),
                "all_day": bool(e.AllDayEvent)}

    def events(self, start: datetime, end: datetime, launch: bool = True) -> list[dict] | None:
        """What is on between the two, soonest first, as {id, subject, start, end, location, all_day}.
        launch=False: None if Outlook is closed, rather than starting it."""
        def get():
            if not launch and self._running() is None:
                return None
            if launch:
                self._catch_up()
            return [self._told(e) for e in self._events(start, end)]
        return self._reading(get)

    def look_up(self, query: str, day: str = "", launch: bool = True, days: int = 90) -> list[dict]:
        """The events still to come with that name, soonest first; with no name, the next one of all.
        launch=False: none if Outlook is closed, rather than starting it. days: how far ahead, with a name."""
        def get():
            if not launch and self._running() is None:
                return []
            words, now = _event_words(query), datetime.now()
            if query and not words:
                return []
            start, end = (_day(day), _day(day) + timedelta(days=1)) if day else (now, now + timedelta(days=days if words else 14))
            found = [self._told(e) for e in self._events(start, end, words)]
            return [e for e in found if not e["all_day"] and e["start"] > now][:1] if not words else found
        return self._reading(get)

    def _several(self, start: datetime, end: datetime, label: str) -> str:
        events = corrections.without(self._events(start, end, most=40), lambda e: e.Subject or "")
        if not events:
            return f"Nothing {'else ' if events.left_out else ''}on your calendar {label}."
        days: dict = {}
        for e in events:
            days.setdefault(max(_naive(e.Start), start).date(), []).append(
                e.Subject if e.AllDayEvent else f"{e.Subject} at {_naive(e.Start).strftime('%I:%M %p').lstrip('0').replace(':00 ', ' ')}")
        said = "; ".join(f"{'today' if d == datetime.now().date() else d.strftime('%A')}, {' and '.join(what)}" for d, what in days.items())
        return f"{label[:1].upper() + label[1:]} you have {_plural(len(events), 'event')}: {said}."

    def _calendar(self, day: str) -> str:
        d = (day or "").strip().lower()
        if d in _SPANS:
            return self._several(*_SPANS[d](_day("today"), (self.weekend() + 1) % 7), d)
        now = timing.now()
        start = _day(day, now)
        events = corrections.without(self._events(start + timedelta(hours=17 if d == "tonight" else 0), start + timedelta(days=1)), lambda e: e.Subject or "")
        label = "tonight" if d == "tonight" else "today" if start.date() == now.date() else \
            "tomorrow" if start.date() == now.date() + timedelta(days=1) else \
            f"on {start.strftime('%A')} the {start.day}"
        if label == "today" and now.hour < timing.SMALL_HOURS:
            label = "on " + timing.named(start.date())
        if not events:
            return f"Nothing {'else ' if events.left_out else ''}on your calendar {label}."
        parts = []
        for e in events:
            when = "all day" if e.AllDayEvent else \
                _naive(e.Start).strftime("%I:%M %p").lstrip("0").replace(":00 ", " ")
            where = f" in {e.Location}" if (e.Location or "").strip() else ""
            parts.append(f"{e.Subject} {'' if when == 'all day' else 'at '}{when}{where}")
        return f"{label[:1].upper() + label[1:]} you have {_plural(len(events), 'event')}: " + "; ".join(parts) + "."

    def has_event(self, subject: str, start: datetime) -> bool:
        """Whether one of that name starts just then already."""
        def look():
            return any((e.Subject or "").strip().lower() == subject.strip().lower() and _naive(e.Start) == start
                       for e in self._events(start - timedelta(minutes=1), start + timedelta(minutes=1), most=50))
        return self._call(look)

    def add_event(self, subject: str, start: str, minutes: int = 60, location: str = "", all_day: bool = False, until: datetime | None = None) -> str:
        """until: it is every week, up to and including that day."""
        when = _parse_start(start)
        when = when.replace(tzinfo=None) if all_day else timing.local(when)
        return self._call(self._add_event, subject, when, minutes or 60, location, all_day, until, late=CANT_TELL, undone=NOT_DONE)

    def _added(self, event, when: datetime, until: datetime | None) -> str:
        """Note it, so that it can be taken off again, and say it."""
        when = _naive(when)
        self._note("calendar_add", lambda: {"now": {**self._as_it_is(event), "start": when.isoformat(), **({"until": until.isoformat()} if until else {})}})
        day = f"on {when:%A} {when.day} {when:%B}" if event.AllDayEvent else _when(when)
        return f"Added {event.Subject} to your calendar {day}{f', and every week until {until.day} {until:%B}' if until else ''}."

    @staticmethod
    def _weekly(appt, when: datetime, minutes: int, until: datetime):
        """Make a new appointment one of every week. olRecursWeekly is 1, and in DayOfWeekMask Sunday is 1, Monday 2, Tuesday 4..."""
        p = appt.GetRecurrencePattern()
        p.RecurrenceType = 1
        p.DayOfWeekMask = 1 << (when.weekday() + 1) % 7
        p.Interval = 1
        p.PatternStartDate = _for_outlook(datetime(when.year, when.month, when.day))
        p.PatternEndDate = _for_outlook(until)
        p.StartTime = _for_outlook(when)
        p.Duration = int(minutes)

    def _add_event(self, subject, when: datetime, minutes: int, location: str, all_day: bool = False, until: datetime | None = None) -> str:
        appt = self._outlook().CreateItem(APPOINTMENT_ITEM)
        appt.Subject = subject or "Event"
        appt.Start = _for_outlook(when)
        appt.Duration = int(minutes)
        if location:
            appt.Location = location
        if all_day:
            appt.AllDayEvent = True
        else:
            appt.ReminderSet = True
            appt.ReminderMinutesBeforeStart = 15
        if until:
            self._weekly(appt, when, minutes, until)
        self._acting()
        appt.Save()
        return self._added(appt, when.astimezone() if when.tzinfo else when, until)

    # Finding one, then changing or cancelling it. A date that can't be read is looked for in all of them.
    def _event(self, query: str, day: str = ""):
        words = _event_words(query)
        if not words:
            raise ActionError("Which event do you mean?")
        start = datetime.now()  # not one that is over
        end = start + timedelta(days=90)
        if re.match(r"\d{4}-\d\d-\d\d", day or ""):
            start = _day(day)
            end = start + timedelta(days=1)
        found = self._events(start, end, words)
        if not found and not day:  # over, but still today's
            found = self._events(_day("today"), start, words)
        if not found:
            raise ActionError(f"I couldn't find {query} on your calendar.")
        repeats = all(e.IsRecurring for e in found) and len({(e.Subject, _naive(e.Start).time()) for e in found}) == 1
        if len(found) > 1 and not repeats:
            raise WhichEvent(found[:4])
        return self._ours(found[0])  # of a repeating event, the next one

    @staticmethod
    def _ours(event):
        if getattr(event, "MeetingStatus", 0):
            raise ActionError(f"{event.Subject} has other people invited, and they wouldn't be told if I changed it "
                              "here. That one is best done in Outlook.")
        return event

    def find_event(self, query: str, day: str = "") -> str:
        """ "Dentist tomorrow at 4 PM", kept for delete_event."""
        def find():
            self._found = self._event(query, day)
            return f"{self._found.Subject} {_when_on(self._found)}"
        return self._call(find)

    def choose_event(self, which: WhichEvent, n: int) -> str:
        """The nth of the events asked about, kept like find_event's."""
        def choose():
            self._found = self._ours(which.items[n])
            return f"{self._found.Subject} {_when_on(self._found)}"
        return self._call(choose)

    def found_event(self) -> dict:
        """The event find_event or choose_event settled on."""
        return self._call(lambda: self._told(self._found))

    def change_found(self, start: datetime | None = None, minutes: int = 0, subject: str = "") -> str:
        def change():
            event, self._found = self._found, None
            if event is None:
                raise ActionError("I've lost track of which event that was.")
            return self._noted_change(event, start, minutes, subject)
        return self._call(change, late=CANT_TELL, undone=NOT_DONE)

    def delete_event(self) -> str:
        def delete():
            event, self._found = self._found, None
            if event is None:
                raise ActionError("I've lost track of which event that was.")
            said = f"{event.Subject} {_when_on(event)} is cancelled."
            self._note("calendar_delete", lambda: {"was": self._as_it_is(event)})
            self._acting()
            event.Delete()
            return said
        return self._call(delete, late=CANT_TELL, undone=NOT_DONE)

    def change_event(self, query: str, day: str = "", start: str = "", minutes: int = 0, subject: str = "") -> str:
        when = _parse_start(start) if (start or "").strip() else None
        if when is None and not minutes and not (subject or "").strip():
            raise ActionError("I didn't catch what to change about it.")
        return self._call(self._change_event, query, day, when, minutes, subject, late=CANT_TELL, undone=NOT_DONE)

    def _change_event(self, query, day, when, minutes, subject) -> str:
        return self._noted_change(self._event(query, day), when, minutes, subject)

    def _noted_change(self, event, when, minutes, subject) -> str:
        self._note("calendar_change", lambda: {"was": self._as_it_is(event)})
        self._acting()
        said, was = self._apply(event, when, minutes, subject), self.last_change
        if was:
            self._note("calendar_change", lambda: {**was, "now": self._as_it_is(event)})
        return said

    @staticmethod
    def _apply(event, when, minutes, subject) -> str:
        length = int(minutes or event.Duration)
        if when:
            if event.AllDayEvent and (minutes or when.hour or when.minute):  # with no time given it is still all day
                event.AllDayEvent, length = False, int(minutes or 60)
            event.Start = _for_outlook(when)
        event.Duration = length  # setting the start alone can keep the old end
        if (subject or "").strip():
            event.Subject = subject.strip()
        event.Save()
        return f"{event.Subject} is now {_when_on(event)}" + (f", for {length} minutes." if minutes else ".")


    # ---------- taking back ----------
    def _note(self, do: str, what):
        """Keep how things were for undo_...(). If that can't be read, the change is made all the same."""
        self.last_change = None
        try:
            self.last_change = {"do": do, **what()}
        except Exception as e:
            print(f"(couldn't note that change in Outlook: {e.__class__.__name__})")

    @staticmethod
    def _as_it_is(e) -> dict:
        return {"subject": e.Subject or "", "start": _naive(e.Start).isoformat(), "minutes": int(e.Duration), "location": e.Location or "",
                "all_day": bool(e.AllDayEvent), "repeats": bool(e.IsRecurring), "notes": bool((e.Body or "").strip())}

    def _exactly(self, e: dict):
        """The event that is just as noted, by its name and start: an id can change when Outlook syncs."""
        start = datetime.fromisoformat(e["start"])
        found = [x for x in self._events(start - timedelta(minutes=1), start + timedelta(minutes=1), most=50)
                 if (x.Subject or "") == e["subject"] and _naive(x.Start) == start]
        if not found:
            raise ActionError(f"I can't find {e['subject'] or 'that event'} on your calendar where I left it, so I haven't touched anything.")
        return self._ours(found[0])

    def _deleted(self, subject: str, kind: int, fits):
        """The one in Deleted Items with this subject that fits, or None. kind: Outlook's Class, 43 an email, 26 an event."""
        return self._among(self._folder(DELETED), subject, kind, fits)

    @staticmethod
    def _among(folder, subject: str, kind: int, fits):
        items = folder.Items
        items = items.Restrict(f"@SQL=\"urn:schemas:httpmail:subject\" = '{_quoted(subject)}'") if subject else items
        for i in range(items.Count, 0, -1):
            item = items.Item(i)
            if getattr(item, "Class", 0) == kind and (item.Subject or "") == subject and fits(item):
                return item
        return None

    def undo_add(self, e: dict):
        def off():
            event = self._exactly(e)
            self._acting()
            (event.Parent if e.get("until") and event.IsRecurring else event).Delete()  # all the weeks of it, not only the first
        return self._call(off, undone=NOT_DONE)

    def undo_change(self, was: dict, now: dict):
        def back():
            event = self._exactly(now)
            if int(event.Duration) != now["minutes"]:
                raise ActionError(f"{now['subject']} has been changed since, so I've left it.")
            self._acting()
            event.Subject, event.AllDayEvent = was["subject"], was["all_day"]
            event.Start = _for_outlook(datetime.fromisoformat(was["start"]))
            event.Duration = was["minutes"]
            event.Save()
        return self._call(back, undone=NOT_DONE)

    def undo_delete(self, e: dict) -> str:
        """Out of Deleted Items, or made again if it isn't there: one day of a repeating event never is."""
        def back():
            start = datetime.fromisoformat(e["start"])
            item = None if e["repeats"] else self._deleted(e["subject"], 26, lambda x: _naive(x.Start) == start)
            if item is not None:
                self._acting()
                item.Move(self._folder(CALENDAR))
                return f"{e['subject']} is back on your calendar."
            appt = self._outlook().CreateItem(APPOINTMENT_ITEM)
            appt.Subject, appt.Location, appt.Start = e["subject"], e["location"], _for_outlook(start)
            appt.Duration = e["minutes"]
            if e["all_day"]:
                appt.AllDayEvent = True
            else:
                appt.ReminderSet, appt.ReminderMinutesBeforeStart = True, 15
            if e.get("until"):
                self._weekly(appt, start, e["minutes"], datetime.fromisoformat(e["until"]))
            self._acting()
            appt.Save()
            return f"{e['subject']} is back on your calendar. I had to add it afresh" + (", so the notes that were in it are lost." if e["notes"] else ".")
        return self._call(back, undone=NOT_DONE)

    def undo_delete_email(self, mail: dict):
        def back():
            item = self._deleted(mail["subject"], 43, lambda x: _naive(x.ReceivedTime).isoformat() == mail["at"])
            if item is None:
                raise ActionError("I can't find that email in your Deleted Items any more.")
            self._acting()
            item.Move(self._folder(INBOX))
        return self._call(back, undone=NOT_DONE)


_EVENT_WORDS = {"the", "my", "a", "an", "with", "at", "on", "event", "appointment", "of", "for"}


def _event_words(query: str) -> list[str]:
    return [w for w in re.findall(r"\w+", (query or "").lower()) if w not in _EVENT_WORDS]


# The week starts on Sunday, and the weekend is Friday and Saturday, as in Amman.
_SPANS = {
    "this week": lambda t, last: (t, t + timedelta(days=(last - t.weekday()) % 7 + 1)),
    "next week": lambda t, last: (t + timedelta(days=(last - t.weekday()) % 7 + 1), t + timedelta(days=(last - t.weekday()) % 7 + 8)),
    "this weekend": lambda t, last: (max(t, t + timedelta(days=(last - t.weekday()) % 7 - 1)), t + timedelta(days=(last - t.weekday()) % 7 + 1)),
    "next weekend": lambda t, last: (t + timedelta(days=(last - t.weekday()) % 7 + 6), t + timedelta(days=(last - t.weekday()) % 7 + 8)),
}


def _day_order() -> int:
    """How this PC writes a date: 0 month first, 1 day first, 2 year first."""
    try:
        import win32api

        return min(int(win32api.GetLocaleInfo(0x400, 0x21)), 2)  # the user's own, LOCALE_IDATE
    except Exception:
        return 0


def _naive(dt) -> datetime:
    """Outlook times arrive as local wall-clock times; drop any timezone label."""
    return datetime(dt.year, dt.month, dt.day, dt.hour, dt.minute, fold=getattr(dt, "fold", 0))


def _for_outlook(when: datetime) -> datetime:
    """A local time to hand to Outlook. pywin32 turns a plain datetime into UTC on the way, and Outlook takes that as
    the time on the clock, so 5 PM in Amman became 2 PM. Labelled UTC already, it arrives as it is."""
    if when.tzinfo:  # "...T17:00+03:00" from a model
        when = when.astimezone().replace(tzinfo=None)
    return when.replace(tzinfo=timezone.utc)


def _setup_problem() -> str | None:
    """Why classic Outlook can't be used right now (a speakable reason), or None if it can."""
    try:
        import winreg
    except ImportError:
        return None
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"Software\Microsoft\Windows\CurrentVersion\App Paths\OUTLOOK.EXE"):
            pass
    except OSError:
        return NO_CLASSIC
    from ..headsup import _new_outlook

    if _new_outlook() and not _has_window():  # starting it would open the new one, and never answer
        return NEW_OUTLOOK
    for version in ("16.0", "15.0"):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                rf"Software\Microsoft\Office\{version}\Outlook\Profiles") as k:
                if winreg.QueryInfoKey(k)[0] > 0:
                    return None
        except OSError:
            continue
    return NO_ACCOUNT


HIDDEN, CONTENT_ID = "http://schemas.microsoft.com/mapi/proptag/0x7FFE000B", "http://schemas.microsoft.com/mapi/proptag/0x3712001F"


def _attached(mail) -> list:
    """The files attached to an email, without the pictures that are part of its text, such as a logo in a signature."""
    found, page = [], None
    for i in range(1, mail.Attachments.Count + 1):
        a = mail.Attachments.Item(i)
        if a.Type not in (1, 5):  # a file, or another email; not a link or an embedded object
            continue

        def prop(name):
            try:
                return a.PropertyAccessor.GetProperty(name)
            except Exception:  # how Outlook says there isn't one
                return None
        inside = prop(CONTENT_ID)
        if inside and page is None:
            page = mail.HTMLBody or ""
        if not (prop(HIDDEN) or (inside and f"cid:{inside}".lower() in page.lower())):
            found.append(a)
    return found


def _file_name(name: str) -> str:
    """An attachment's name, which whoever sent it chose, as a plain file name."""
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name or "").strip(" .")[-150:] or "attachment"


def _free(path: Path) -> Path:
    """`path`, or "name (2)" if there is a file of that name."""
    n, free = 2, path
    while free.exists():
        free, n = path.with_name(f"{path.stem} ({n}){path.suffix}"), n + 1
    return free


def _downloads() -> Path:
    """The user's Downloads, wherever Windows keeps it: what the registry says comes after the usual place."""
    from ..files import usual_folders

    return next((f for f in reversed(usual_folders()) if f.name.lower() == "downloads"), Path.home() / "Downloads")


def _com_init():
    import pythoncom

    pythoncom.CoInitialize()


def _has_window() -> bool:
    """Whether classic Outlook has a window open (its main one or an email)."""
    import win32gui  # pywin32

    return bool(win32gui.FindWindow("rctrl_renwnd32", None))


def _day(day: str, now: datetime | None = None) -> datetime:
    now = now or timing.now()
    today = datetime.combine(now.date(), datetime.min.time())
    d = (day or "today").strip().lower()
    if d in ("", "today", "tonight"):
        return today
    if d == "tomorrow":
        return datetime.combine(timing.tomorrow(now), datetime.min.time())
    if d == "yesterday":
        return today - timedelta(days=1)
    weekdays = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
    if d.removeprefix("next ") in weekdays:
        ahead = (weekdays.index(d.removeprefix("next ")) - today.weekday()) % 7 or 7
        return today + timedelta(days=ahead)
    try:
        return datetime.fromisoformat(d[:10])
    except ValueError:
        return today


def _parse_start(start: str) -> datetime:
    try:
        return datetime.fromisoformat(start.strip())
    except (ValueError, AttributeError) as e:
        raise ActionError("I didn't catch when that should be.") from e
