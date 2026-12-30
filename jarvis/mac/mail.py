"""Mail.app as the mail half of MacCalendar. No mail database, credentials or UI scripting."""
from __future__ import annotations

import json
import os
import re
import tempfile
import threading
import time
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from email.utils import parseaddr
from pathlib import Path

from .. import file_io
from ..actions.outlook import NO_REPLY, Sending, _clean_body, _downloads, _file_name, _when
from ..actions.pc import ActionError, NotSent, WhichOne
from ..conversation import hidden, shown, unkept
from ..phone_outbox import private_question
from ..web_mail import WebMail, fits
from . import mail_scripts as script
from . import osa

PAGE_SIZE, PAGES, DAYS = 25, 6, 90
SECONDS = 8
SLOW = "Mail hasn't finished loading. It may be offline. Try again when it's caught up."
MISSING = "I couldn't find that message in recent Mail. I haven't used another one."
UNSURE = "I'm not sure it went. I couldn't verify it in Sent in Mail. Check there before sending again."
LIVE_ONLY = "With Apple Mail I need to read it back and have your yes for this email now."

NO_WATCH = "I can't watch for replies in Mail."


def _call(end, request, *args):
    left = end - time.monotonic()
    if left <= 0:
        raise ActionError(SLOW)
    try:
        return json.loads(osa(request, *map(str, args), timeout=min(5, left), own_handler=True, private=True))
    except (ValueError, OSError):
        raise ActionError(SLOW) from None


def _text(value):
    # A sender can't close an unkept span, insert a display command or reverse an address.
    return re.sub(r"[\x00-\x08\x0b-\x1f\u202a-\u202e\u2066-\u2069]", "", shown(value or "")).replace("[[", "[ [")


def _address(value):
    return bool(re.fullmatch(r"[\w.+%'-]+@[\w.-]+\.[\w-]+", value or ""))


def _person(raw):
    name, address = parseaddr(raw)
    if not _address(address):
        return _text(raw), ""
    return _text(name) or address, address


@dataclass(frozen=True)
class Account:
    key: str
    name: str
    address: str


@dataclass(frozen=True)
class Draft:
    people: tuple[tuple[str, str], ...]
    subject: str
    body: str
    account: Account | None
    reply: str = ""

    @property
    def to(self):
        return ", ".join(a if a == n else f"{n} at {a}" for a, n in self.people)

    def readback(self):
        kind = "Your reply" if self.reply else "Your email"
        return unkept(f"{kind} in Mail is to {self.to}, from {self.account.address}. "
                      f"Subject, {self.subject or 'none'}. It says, “{self.body}”") + " Shall I send it?"

    def args(self, key):
        return self.account.key, self.account.address, key, self.subject, self.body, *(a for a, _ in self.people)


class AppleMail:
    def __init__(self, usual=""):
        self.usual = usual.strip().lower()
        self.accounts = ()
        self.read_at = 0.0
        self._read = ""
        self._draft = self._shown = None
        self._last = self._proof = None
        self._alert = ""
        self._lock = threading.Lock()

    @property
    def configured(self):
        return bool(self.accounts)

    def check(self, launch=True):
        rows = _call(time.monotonic() + SECONDS, script.ACCOUNTS, "launch" if launch else "running")
        if rows is None:
            return False
        self.accounts = tuple(Account(key, _text(name), addresses[0]) for key, name, addresses in rows
                              if addresses and _address(addresses[0]))
        return bool(self.accounts)

    def _in(self):
        return "In Mail" + (" for " + " and ".join(a.address for a in self.accounts) if len(self.accounts) > 1 else "")

    def _rows(self, end, query="", most=5, place="inbox", since=None, unread=False, sender=False, ident="", whole=False):
        """A single deadline across pages, folders and follow-up reads. Newest local messages first."""
        if place not in ("inbox", "sent", "drafts"):
            raise ActionError("In Mail I can check the inbox, Sent or Drafts.")
        earliest = datetime.now() - timedelta(days=DAYS)
        since = max(since, earliest) if since else earliest
        people = {a.key: a for a in self.accounts}
        found = {}
        query = query.strip()
        if query.lower().startswith("from "):
            sender, query = True, query[5:].strip()
        if not query and sender:
            raise ActionError("Please say the sender's name or address.")
        # Pass a simple sender token down to Mail before asking for subjects. The final match
        # uses the same whole words, Arabic folding and title handling as Outlook on the web.
        token = query if sender and re.fullmatch(r"[A-Za-z0-9.@_+-]+", query) else ""
        for page in range(1 if ident else PAGES):
            now = datetime.now().replace(microsecond=0)
            age = max(0, int((now - since).total_seconds()) + 1)
            limit = PAGE_SIZE if query else min(PAGE_SIZE, most - len(found))
            offset = ident.rsplit(":", 1)[1] if ident else page * PAGE_SIZE
            mode = "one" if ident else "unread" if unread else "any"
            rows, more, incomplete = _call(end, script.PAGE, place, offset, PAGE_SIZE, age, mode, token, limit)
            for key, uid, seconds, raw, subject, unseen, important, answered in rows:
                account = people.get(key)
                at = now - timedelta(seconds=seconds)
                if ident and f"{key}:{uid}" != ident:
                    continue
                if not account or at < since or (unread and not unseen):
                    continue
                name, address = _person(raw)
                subject = _text(subject)
                if query and not fits(dict(who=name, address=address, subject="" if sender else subject), query, whole=sender or whole):
                    continue
                if "@" in query and address.lower() != query.lower():
                    continue
                row_id = f"{key}:{uid}"
                found[row_id] = dict(id=row_id, sender=name, address=address, subject=subject, at=at, important=important,
                                    bulk=bool(NO_REPLY.search(address)), unread=unseen, answered=answered, account=account.address,
                                    source="Mail")
                if len(found) >= most:
                    break
            if incomplete and not found:
                raise ActionError(SLOW)
            if not more or len(found) >= most:
                break
        return sorted(found.values(), key=lambda r: r["at"], reverse=True)[:most]

    @staticmethod
    def _describe(m, place="inbox"):
        direction = "from" if place == "inbox" else "to"
        return f"{direction} {m['sender'] or 'someone'}, about {m['subject'] or 'nothing in particular'}, {_when(m['at'])}"

    def unread(self, count=5):
        rows = self._rows(time.monotonic() + SECONDS, most=max(1, min(count or 5, 10)), unread=True)
        what = "; ".join(self._describe(m) for m in rows) or "no unread mail"
        return unkept(f"{self._in()}, among recent messages on this Mac, {what}.")

    def unread_since(self, since, most=40, launch=True):
        try:
            return self._rows(time.monotonic() + SECONDS, since=since, most=min(most, 100), unread=True)
        except ActionError:
            return None  # no claim the inbox is empty when Mail didn't answer

    def search(self, query, count=5, where=""):
        end = time.monotonic() + SECONDS
        places = [where.lower()] if where else ["inbox", "sent"]
        parts = []
        for place in places:
            rows = self._rows(end, query, max(1, min(count or 5, 10)), place)
            if rows:
                parts.append(f"{place}, " + "; ".join(self._describe(m, place) for m in rows))
        return unkept(f"{self._in()}, among recent messages on this Mac, " + (". ".join(parts) or "no match") + ".")

    def _one(self, end, query, place="inbox", attachments=False):
        if query == "the announced email" and self._alert:
            return [self._by_id(end, self._alert)]
        rows = self._rows(end, query, 15 if query or attachments else 1, place, whole=True)
        if not rows:
            raise ActionError(MISSING)
        if query:
            name = re.sub(r"^from +", "", query.strip(), flags=re.I)
            by_sender = [r for r in rows if fits(dict(who=r["sender"], address=r["address"], subject=""), name, whole=True)]
            if by_sender:
                self._unique(query, by_sender)
                rows = by_sender
        return rows

    @staticmethod
    def _unique(name, rows):
        people = {m["address"].lower(): m["sender"] for m in rows if m["address"]}
        if len(people) > 1:
            # Other consumers may log an ActionError. Only ask_person may display these names.
            choice = WhichOne(name, list(people.items())[:4])
            choice.args = ("Several people match. Please give the full email address.",)
            raise choice
        if not people:
            raise ActionError("I couldn't verify an address in recent Mail. Please give the full email address.")
        return next(iter(people.items()))

    @staticmethod
    def _detail(end, m, mode="read", place="inbox"):
        text, files, partial = _call(end, script.DETAIL, place, *m["id"].rsplit(":", 1), mode)
        return _clean_body(_text(text), 1500), files, partial

    def read(self, query=""):
        end = time.monotonic() + SECONDS
        self._read, self.read_at = "", 0.0
        m = self._one(end, query)[0]
        body, files, partial = self._detail(end, m)
        self._read, self.read_at = m["id"], time.time()
        what = f"It says, {body}" if body else ""
        if partial or not body and not files:
            what += " Mail hasn't loaded all of this message."
        if files:
            what += " Attached, " + ", ".join(f"{_text(name)}, {size} bytes" + ("" if ready else ", still loading")
                                               for _, name, size, ready in files) + "."
        return unkept(f"In Mail for {m['account']}, {self._describe(m)}. {what}")

    def save_attachments(self, query, where="", only="", folder=None):
        place, end = where or "inbox", time.monotonic() + SECONDS
        words = re.findall(r"\w+", only.lower())
        selected = self._read if not query and place == "inbox" else ""
        rows = [self._by_id(end, selected)] if selected else self._one(end, query, place, attachments=True)
        for m in rows:
            _, files, partial = self._detail(end, m, "files", place)
            if partial:
                raise ActionError(SLOW)
            if files:
                break
        chosen = [f for f in files if all(w in f[1].lower() for w in words)]
        if not chosen:
            raise ActionError("I couldn't find a matching attachment in recent Mail.")
        if not all(f[3] and isinstance(f[2], int) and f[2] >= 0 for f in chosen):
            raise ActionError(SLOW)
        try:
            saved = self._save_files(end, m, place, chosen, folder or _downloads())
        except OSError:
            # An OS error can include a sender-controlled filename. Don't put it in the trace.
            raise ActionError("I couldn't save all of those files. Check Downloads before trying again.") from None
        return f"from {m['sender']} in Mail", saved

    @staticmethod
    def _save_files(end, m, place, chosen, folder):
        folder.mkdir(parents=True, exist_ok=True)
        saved = []
        # Mail only writes a fixed path in a private directory. Link a complete regular file
        # into Downloads without following a sender's path or overwriting even a broken link.
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            for ix, name, size, _ in chosen:
                src = Path(tmp) / str(ix)
                if not _call(end, script.SAVE, place, *m["id"].rsplit(":", 1), ix, name, size, src):
                    raise ActionError(SLOW)
                if src.is_symlink() or not src.is_file() or src.stat().st_size != size:
                    raise ActionError(SLOW)
                file_io.sync(src)
                target = folder / (_file_name(_text(name)).strip(" .") or "attachment")
                for n in range(1, 101):
                    dest = target if n == 1 else target.with_name(f"{target.stem} ({n}){target.suffix}")
                    try:
                        os.link(src, dest)
                    except FileExistsError:
                        continue
                    saved.append(dest)
                    break
                else:
                    raise ActionError("Too many attachments with that name in Downloads.")
        return saved

    def _whole(self, end, row, place="inbox"):
        body, _, partial = self._detail(end, row, "preview", place)
        return {**row, "body": "" if partial else body}

    def newest_email(self, query=""):
        end = time.monotonic() + SECONDS
        if not query and self._read:
            return self._whole(end, self._by_id(end, self._read))
        try:
            return self._whole(end, self._one(end, query)[0])
        except ActionError as e:
            if str(e) != MISSING:
                raise
            return None

    def between(self, name, most=4):
        end = time.monotonic() + SECONDS
        found = []
        matches = [(place, m) for place in ("inbox", "sent")
                   for m in self._rows(end, name, min(most, 5), place, sender=True)]
        if len({m["address"].lower() for _, m in matches}) > 1:
            raise ActionError("Several people match in Mail. Please give the full email address.")
        for place, m in matches:
            found.append(dict(mine=place == "sent", who=[m["sender"]], subject=m["subject"], at=m["at"],
                              body=self._whole(end, m, place)["body"]))
        return found

    def _review(self, since, most, waiting):
        end = time.monotonic() + SECONDS
        rows = self._rows(end, since=since, most=min(most, 40))
        seen, found = set(), []
        for m in rows:
            key = m["account"], m["address"], WebMail._talk(m)
            if not waiting or key not in seen and not m["answered"] and not m["bulk"] and m["address"]:
                found.append(dict(m, newest=key not in seen, mine=m["answered"], elsewhere=""))
            seen.add(key)
        for i in range(0, len(found), 8):
            batch = found[i:i + 8]
            ids = [part for m in batch for part in m["id"].rsplit(":", 1)]
            previews = _call(end, script.PREVIEWS, *ids)
            if len(previews) != len(batch):
                raise ActionError(SLOW)
            for m, text in zip(batch, previews):
                m["body"] = _clean_body(_text(text), 1500)
        return found

    def whole_inbox(self, since, most=40):
        return self._review(since, most, False)

    def unanswered(self, since, most=20):
        return [m for m in self._review(since, most, True) if m["body"]]

    def _by_id(self, end, ident):
        # Never silently fall back to another mail when the intended one has gone.
        rows = self._rows(end, most=1, ident=ident)
        if not rows:
            raise ActionError(MISSING)
        return rows[0]

    def announced(self, m):
        self._alert = m["id"]
        return "the announced email"

    def _resolve(self, end, name):
        if name.lower() in ("me", "myself"):
            raise ActionError("Please give your own email address.")
        if "@" in name:
            if _address(name):
                return name, name
            raise ActionError("That doesn't look like a single email address.")
        return self._unique(name, [m for m in self._rows(end, name, 25, sender=True) if not m["bulk"]])

    def whose(self, name):
        return self._resolve(time.monotonic() + SECONDS, name.strip())

    # ---------- unsent, in memory ----------
    def _prepare(self, draft):
        if not draft.body.strip() or not draft.people or any(not _address(a) for a, _ in draft.people):
            raise ActionError("I need the words and a verified address first.")
        if len(draft.body) > 8000 or len(draft.subject) > 512 or len(draft.people) > 10:
            raise ActionError("That email is too long for me to read back safely.")
        if "\n" in draft.subject or any(_text(s) != s for s in (draft.body, draft.subject)):
            raise ActionError("I can't read that email back exactly. Please check it in Mail.")
        self._draft = self._shown = draft
        return draft.readback() if draft.account else "Which account in Mail should I use?"

    def draft(self, to, subject, body, again=False, show=False):
        old = self._shown if again else None
        self._draft = self._shown = None
        if old and old.reply:
            raise ActionError("Please ask me to change the reply in its original conversation.")
        end = time.monotonic() + SECONDS
        asked = [s.strip() for s in re.split(r"[,;]| and ", to) if s.strip()]
        if len(asked) > 10:
            raise ActionError("That's too many addresses for me to read back safely.")
        people = tuple(self._resolve(end, name) for name in asked)
        if not people and old:
            people = old.people
        account = old.account if old else next((a for a in self.accounts if a.address.lower() == self.usual), None)
        if not account and len(self.accounts) == 1 and not self.usual:
            account = self.accounts[0]
        return self._prepare(Draft(people, subject, body.replace("\r\n", "\n"), account))

    def reply(self, query, body, everyone=False, again=False, show=False, id=""):
        old = self._shown if again else None
        self._draft = self._shown = None
        if everyone:
            raise ActionError("I can only reply to the sender in Mail. I haven't written a reply to everyone.")
        end = time.monotonic() + SECONDS
        ident = id or (f"{old.account.key}:{old.reply}" if old and old.reply else "") or (self._read if not query else "")
        m = self._by_id(end, ident) if ident else self._one(end, query)[0]
        key, uid = m["id"].rsplit(":", 1)
        account = next((a for a in self.accounts if a.key == key), None)
        if not account or not m["address"] or m["subject"].endswith("…"):
            raise ActionError(SLOW)
        subject = re.sub(r"^(?:re:\s*)*", "Re: ", m["subject"], count=1, flags=re.I)
        return self._prepare(Draft(((m["address"], m["sender"]),), subject, body.replace("\r\n", "\n"), account, uid))

    @property
    def has_draft(self):
        return self._draft is not None

    out_of_sight = False  # no copy in Mail's Drafts to promise after a no

    def discard_draft(self):
        self._draft = None

    def bin_draft(self):
        had = bool(self._shown)
        self._draft = self._shown = None
        return had

    def show_draft(self):
        raise ActionError("The draft is here with me. I can't open it in Mail.")

    def shown_draft(self):
        return None  # nothing the user can have edited by hand

    def addressed(self):
        d = self._draft
        return {"to": d.to, "subject": d.subject, "body": d.body} if d else None

    def open_draft(self):
        self._draft = self._shown
        return self.addressed()

    @staticmethod
    def ask_words(runner, action):
        """A bare 'write to Sara' supplies neither subject nor words. Dictate both, without a model."""
        from ..actions.yes_no import confirm_reply

        def answer(said):
            if not said.strip() or confirm_reply(said) in ("yes", "no"):
                return None
            if not action.subject:
                return lambda: AppleMail.ask_words(runner, replace(action, subject=said))[1]
            return lambda: runner._do(replace(action, target="", text=said))[1]

        question = "What should it say?" if action.subject else f"What's the subject of the email to {action.to}?"
        runner._ask(question, None)
        runner.pending.answer, runner.pending.needs = answer, True
        return "ask", question

    @staticmethod
    def ask_person(runner, action, people):
        from ..messages import pick

        if action.tool == "email_draft" and re.search(r"[,;]| and ", action.to):
            raise ActionError("More than one address fits. Please give each full email address.")
        names = [f"{name}, {addr}" for addr, name in people]

        def answer(said):
            i = pick(said, names)
            if i is not None:
                field = "to" if action.tool == "email_draft" else "target"
                return lambda: runner._do(replace(action, **{field: people[i][0]}))[1]

        runner._ask("Which person in Mail?", None)
        runner.pending.answer, runner.pending.needs = answer, True
        return "ask", f"Which person in Mail, {unkept(' or '.join(names))}?"

    def confirm(self, runner, at):
        """Every entry point, including 'send it' after a no, gets the same complete readback."""
        from ..messages import pick

        d = self._draft
        if at or getattr(runner._job, "on", False):
            self.bin_draft()
            raise ActionError(LIVE_ONLY)
        if not d.account:
            choices = self.accounts
            names = [f"{a.name}, {a.address}" for a in choices]

            def choose(i):
                if self._draft is not d:
                    raise ActionError("The draft has changed. Please ask again.")
                self._prepare(replace(d, account=choices[i]))
                return self.confirm(runner, None)[1]

            def answer(said):
                i = pick(said, names)
                return None if i is None else lambda: choose(i)

            runner._ask("Which Mail account should I use?", None)
            runner.pending.answer, runner.pending.needs = answer, True
            return "ask", f"Which Mail account should I use, {unkept(' or '.join(names))}?"

        def send():
            return runner._send_draft(lambda: self.send_draft(d))

        question = runner._ask(d.readback(), send, sending=True, leaving=runner._email_leaving,
                               going=runner._email_going(self.addressed()))
        # The usual last checks can also quote a sender's display name or the subject.
        question = unkept(question.removesuffix(" Shall I send it?")) + " Shall I send it?"
        runner.pending.question = hidden(question)
        runner.bind_message()
        private_question(runner.pending, question)
        runner.pending.whole = question
        return "ask", question

    # ---------- send once and check the copy in Sent ----------
    def _sent(self, end, d, s):
        age = max(1, int((datetime.now() - s.at).total_seconds()) + 1)
        return set(_call(end, script.SENT, *d.args(age)))

    def send_draft(self, expected=None):
        with self._lock:
            d = self._draft
            if not d or d is not expected or not d.account:
                raise ActionError("That isn't the draft I read back. Please ask again.")
            self._draft = self._shown = None
            end = time.monotonic() + SECONDS
            before = set(_call(end, script.SENT, *d.args(0)))
            # Don't record someone else's subject in deeds, the planner's last email or the log.
            s = Sending("", "")
            self._last, self._proof = s, (d, before)
        try:
            if _call(end, script.SEND, *d.args(d.reply)) is False:
                self._proof = self._last = None
                raise NotSent("Mail didn't match the account, recipients or words I read back. I didn't send it.", again=False)
            for delay in (0, .5, 1):
                if time.monotonic() + delay >= end:
                    break
                time.sleep(delay)
                if self._sent(end, d, s) - before:
                    s.state = "sent"
                    self._proof = None
                    break
        except NotSent:
            raise
        except ActionError:
            pass  # even a timeout during Send can mean the message has left. Never retry.
        return "Sent. I saw it in Sent in Mail." if s.state == "sent" else UNSURE

    def last_sent(self):
        return self._last

    def sent_since(self, seconds):
        return bool(self._last and (datetime.now() - self._last.at).total_seconds() < seconds)

    def email_status(self):
        s, proof = self._last, self._proof
        if not s:
            return "I haven't sent an email in Mail since I started."
        if proof and not self.sent_since(600):
            self._proof = None
        elif proof:
            d, before = proof
            try:
                if self._sent(time.monotonic() + SECONDS, d, s) - before:
                    s.state = "sent"
                    self._proof = None
            except ActionError:
                pass
        return "It's in Sent in Mail." if s.state == "sent" else UNSURE

    def about_last(self):
        return "" if not self._last else "The last email was seen in Sent." if self._last.state == "sent" else UNSURE

    def put_away(self, *args):
        raise ActionError("I don't move messages in Mail.")

    put_back = put_away

    def newsletter_pages(self, *args):
        raise ActionError("I can't sort newsletters in Mail.")

    def sent_mail(self):
        raise ActionError(NO_WATCH)

    def mail_responses(self, sent):
        raise ActionError(NO_WATCH)

    def follow_up(self, sent, body):
        raise ActionError(LIVE_ONLY)

    def send_kept(self, *args):
        raise NotSent(LIVE_ONLY, again=False)

    # No autonomous, batch or delayed sending with a different confirmation.
    keep_for_later = answer = compose = take_back = send_kept
