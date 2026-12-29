"""Newsletter reviews, with local Outlook and web stand-ins only."""
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta
from types import SimpleNamespace as NS

import pytest
import together
from test_inbox import Mailbox, email
from test_unsubscribe import REQUEST, review

from jarvis import unsubscribe as lists, unsubscribe_review
from jarvis.actions.outlook import Outlook, INBOX, SENT, LAST_VERB
from jarvis.actions.pc import ActionError
from jarvis.conversation import hidden
from jarvis.unsubscribe_history import History
from jarvis.unsubscribe_rules import Rules
from jarvis.web_mail import OnTheWeb, WebMail, STATE, DOWN

from jarvis import unsubscribe_headers as headers
from test_unsubscribe import ADDRESS, URL, mail, music, patient  # noqa: F401


def test_list_fields_are_evidence_even_without_an_exit():
    for field in ("List-Id: Book news <weekly.books.example.com>", "List-Unsubscribe-Post: List-Unsubscribe=One-Click",
                  "List-Unsubscribe: broken", "Precedence: bulk"):
        seen = headers.evidence({"headers": field, "address": ADDRESS})
        assert seen.listed or seen.bulk
        assert seen.exit == headers.MANUAL
    assert headers.evidence({"headers": "List-Id: <Weekly.Books.example.com>"}).list_id == "weekly.books.example.com"


@pytest.mark.parametrize("extra", ["?cc=hidden@example.com", "?subject=unsubscribe%26bcc=any", "?subject=unsubscribe&Bcc=other",
                                   "?subject=unsubscribe%250d%250aBcc:other", "?body=anything", "%3Fbcc=other", "#fragment"])
def test_other_mail_fields_are_never_honoured(extra):
    row = music()[0]
    row["headers"] = row["headers"].replace(ADDRESS, ADDRESS + extra)
    assert headers.method(row) == headers.MANUAL


def test_both_ways_prefer_signed_post_but_never_try_another_after_failure():
    row = mail(link=URL + ">, <mailto:leave@books.example.com?subject=unsubscribe")[0]
    assert headers.method(row) == ("post", URL)
    assert headers.method(dict(row, headers=row["headers"].replace("dkim=pass", "dkim=fail"))) == headers.MANUAL
    assert headers.method(dict(row, headers=row["headers"].replace("One-Click", "bad"))) == headers.MANUAL
    assert headers.method(dict(row, headers=row["headers"].replace("subject=unsubscribe", "bcc=other"))) == headers.MANUAL
    ordinary = music()[0]
    ordinary["headers"] = ordinary["headers"].replace("<mailto:", "<https://music.example.com/leave>, <mailto:")
    assert headers.method(ordinary) == ("email", ADDRESS)


@pytest.mark.parametrize("flag", ["X-Spam-Flag: YES", "X-MS-Exchange-Organization-SCL: 6", "X-Forefront-Antispam-Report: SCL:9;"])
def test_spam_is_never_answered(flag):
    row = mail()[0]
    row["headers"] += "\r\n" + flag
    seen = headers.evidence(row)
    assert seen.spam and seen.exit == headers.MANUAL


@pytest.mark.parametrize("said, expected", together.NEWSLETTERS)
def test_newsletters_beside_everything(tmp_path, monkeypatch, said, expected):
    brain, _ = together.everything(tmp_path, monkeypatch)
    assert expected in together.owner(brain, said)


class Items(list):
    @property
    def Count(self):
        return len(self)

    def Item(self, n):
        return self[n-1]

    def Sort(self, key, reverse):
        self.sort(key=lambda m: getattr(m, key.strip("[]")), reverse=reverse)

    def Add(self, name):
        self.append(NS(Name=name, StoreID=self.store))
        return self[-1]


class Classic(Outlook):
    """Two stores, a COM-style collection and the real Outlook reader and sender against them."""
    def __init__(self):
        self.sent, self.moved, self.accounts = [], [], Items()
        self.has_draft = False
        self.switch = False
        for key in ("blue", "green"):
            folders = {n: NS(EntryID=f"{key}{n}", StoreID=key, Items=Items(), Folders=Items(), Name=str(n))
                       for n in (INBOX, SENT, 23)}
            folders[INBOX].Folders.store = key
            store = NS(StoreID=key, GetDefaultFolder=folders.get)
            self.accounts.append(NS(SmtpAddress=f"{key}@reader.example.com", DeliveryStore=store))

    def add(self, i, row, *, to="", extra=""):
        account = self.accounts[i]
        folder = account.DeliveryStore.GetDefaultFolder(INBOX)
        raw = row["headers"] + "\r\nTo: " + (to or account.SmtpAddress) + extra
        m = NS(EntryID=row["id"], Parent=folder, ReceivedTime=row["at"], ConversationID=row["id"], Subject=row["subject"],
               SenderName=row["sender"], SenderEmailAddress=row["address"], Body=row["body"], HTMLBody="", UnRead=row["unread"],
               Importance=1, FlagStatus=0, verb=None, headers=raw, ReplyRecipients=Items(), Attachments=Items())
        m.PropertyAccessor = NS(GetProperty=lambda field: self._prop(m, field))
        m.Move = lambda f: self.moved.append((m.EntryID, f.Name, f.StoreID))
        folder.Items.append(m)
        return m

    @staticmethod
    def _prop(m, field):
        if field == LAST_VERB:
            return m.verb
        if "007D001F" in field:
            return m.headers

    def _outlook(self):
        def get(key, store):
            account = next(a for a in self.accounts if a.DeliveryStore.StoreID == store)
            return next(m for m in account.DeliveryStore.GetDefaultFolder(INBOX).Items if m.EntryID == key)

        def create(kind):
            contacts = Items()
            contacts.Add = lambda a: contacts.append(NS(Address=a, Resolved=True))
            m = NS(Recipients=contacts, SendUsingAccount=self.accounts[0])
            m.Send = lambda: self.sent.append((m.SendUsingAccount.SmtpAddress, contacts[0].Address, m.Subject, m.Body))
            return m
        return NS(CreateItem=create, GetNamespace=lambda _: NS(Accounts=self.accounts, GetItemFromID=get))

    def _resolve(self, msg):
        if self.switch:
            msg.SendUsingAccount = self.accounts[0]
        return super()._resolve(msg)

    def _call(self, fn, *args):
        return fn(*args)

    def _acting(self):
        pass


@pytest.fixture
def classic(tmp_path, monkeypatch):
    brain, _ = review(tmp_path, *music())
    box = brain.actions.outlook = Classic()
    brain.cfg = NS(raw={}, path=lambda _: tmp_path, codex={})
    brain.newsletter_rules = Rules(brain)
    monkeypatch.setattr(headers, "public_address", lambda host: None)
    monkeypatch.setattr(headers, "post", lambda url: pytest.fail("no POST expected"))
    return brain, box


def test_two_accounts_one_yes_and_no_default(classic):
    brain, box = classic
    for i in (0, 1):
        for row in music():
            box.add(i, row)
    said = lists.handle(brain, REQUEST)
    assert "green@reader.example.com" in said and "blue@reader.example.com" in said
    assert "example.com" not in hidden(said) and "example.com" not in brain.actions.pending.question
    assert "example.com" not in brain.actions.display.card["about"]
    assert "Which sender" in brain.actions.answer_pending("not music weekly")
    assert "green@" in brain.actions.answer_pending("not newsletter 1")
    assert not box.sent
    assert "sent" in brain.actions.answer_pending("yes")
    assert box.sent == [("green@reader.example.com", ADDRESS, "unsubscribe", "unsubscribe")]
    assert "example.com" not in str(brain.actions.trace)
    with pytest.raises(ActionError):
        box.unsubscribe_email(ADDRESS)
    box.switch = True
    with pytest.raises(ActionError):
        box.unsubscribe_email(ADDRESS, ("green", "green@reader.example.com"))
    assert len(box.sent) == 1


@pytest.mark.parametrize("to", ["blue@reader.example.com", "alias@reader.example.com", "green@reader.example.com, blue@reader.example.com"])
def test_uncertain_receiving_address_cannot_be_ticked(classic, to):
    brain, box = classic
    for row in music():
        box.add(1, row, to=to)
    lists.handle(brain, REQUEST)
    assert "Not sure" in brain.actions.display.card["text"] and not brain.actions.pending
    lists.handle(brain, "tick newsletter 1")
    assert not box.sent and not brain.actions.pending


def test_scan_past_a_thousand_and_protect_a_deep_reply(classic):
    brain, box = classic
    for i in range(1050):
        box.add(0, email(i, "Mila Vale", "Hi", address="mila@vale.example.com", headers="From: mila@vale.example.com"))
    for row in music():
        m = box.add(0, dict(row, at=datetime.now() - timedelta(days=140)))
    assert len(lists.choices(box)) == 1
    sent = box.accounts[0].DeliveryStore.GetDefaultFolder(SENT).Items
    sent.extend(NS(EntryID=str(i), SentOn=datetime.now(), ConversationID=str(i)) for i in range(201))
    sent.append(NS(EntryID="answer", SentOn=datetime.now() - timedelta(days=110), ConversationID=m.EntryID))
    assert not lists.choices(box)


def test_group_by_list_and_count_opens(classic):
    brain, box = classic
    for name in ("daily", "weekly"):
        for i, row in enumerate(music()):
            box.add(1, dict(row, id=name + str(i), unread=bool(i or name == "daily")), extra=f"\r\nList-Id: <{name}.music.example.com>")
    lists.handle(brain, REQUEST)
    card = brain.actions.display.card["text"]
    assert card.count("☑") == 1 and "daily.music.example.com" in card
    assert "weekly.music.example.com" in card.partition("Not sure")[2] and "2 received, 1 read" in card
    brain.actions.answer_pending("yes")
    assert len(box.sent) == 1


@pytest.mark.parametrize("change", ["List-Id: <new.books.example.com>", "List-Unsubscribe-Post: List-Unsubscribe=One-Click", "Precedence: bulk", ""])
def test_sender_patterns_and_incomplete_headers(change):
    rows = [email(i, "Cloud Weekly", "Your newsletter", address="no-reply@cloud.example.com", headers=change) for i in range(5)]
    assert lists.choices(Mailbox(*rows))[0].how == "manual"
    for subject in ("Your sign-in code", "Bills", "Your statement", "School timetable", "Your order"):
        assert not lists.scan(Mailbox(*rows, dict(rows[0], id="other", subject=subject)))


def test_refused_and_unknown_are_not_retried_across_restart(classic, monkeypatch):
    brain, box = classic
    for row in mail():
        box.add(1, row)
    attempts = []
    monkeypatch.setattr(headers, "post", lambda url: attempts.append(url) or False)
    lists.handle(brain, REQUEST)
    assert "refused" in brain.actions.answer_pending("yes")
    brain.newsletter_history = History(brain.cfg)
    assert "refused" in lists.handle(brain, REQUEST)
    assert not brain.actions.pending and attempts == [URL]
    data = brain.newsletter_history.path.read_bytes()
    assert b"example.com" not in data and b"abc%2B123" not in data
    first = lists.choices(box)[0]
    brain.newsletter_history.forget()
    assert brain.newsletter_history.claim(first.key)
    brain.newsletter_history = History(brain.cfg)
    assert "unconfirmed" in lists.handle(brain, REQUEST)
    assert not brain.actions.pending


def test_after_a_week_only_new_mail_from_the_right_account(classic, monkeypatch):
    brain, box = classic
    for row in music():
        box.add(1, dict(row, at=datetime.now() - timedelta(days=10)))
    import time
    then = time.time() - 8 * 86400
    with monkeypatch.context() as old:
        old.setattr(time, "time", lambda: then)
        lists.handle(brain, REQUEST)
        brain.actions.answer_pending("yes")
    brain.newsletter_history = History(brain.cfg)
    ask = "Which newsletters still write to me?"
    box.add(0, dict(music()[0], id="other"))
    assert "didn't find" in lists.handle(brain, ask)
    box.add(1, dict(music()[0], id="new"))
    said = lists.handle(brain, ask)
    assert "green@reader" in said and "blue@" not in said and "green@" not in hidden(said)
    assert len(box.sent) == 1


@pytest.mark.parametrize("junk", [False, True])
def test_rules_are_opt_in_and_protect_important_mail(classic, junk):
    brain, box = classic
    def incoming(n, subject="New music", account=1):
        row = music()[0]
        raw = row["headers"].replace("dkim=pass", "dkim=fail") if junk else "List-Id: <radio.music.example.com>"
        return box.add(account, dict(row, id=str(n), subject=subject, headers=raw, at=datetime.now() + timedelta(minutes=n)))

    incoming(1)
    incoming(2)
    verb = "block" if junk else "move"
    assert verb in lists.handle(brain, REQUEST)
    assert not brain.actions.pending
    lists.handle(brain, f"{verb} newsletter 1")
    assert not brain.newsletter_rules.mail_since()
    brain.actions.answer_pending("no")
    assert not brain.newsletter_rules.mail_since()
    lists.handle(brain, REQUEST)
    lists.handle(brain, f"{verb} newsletter 1")
    assert "rule on" in brain.actions.answer_pending("yes")
    assert brain.newsletter_rules.mail_since()
    incoming(3, "Your invoice")
    incoming(4, account=0)
    incoming(5).verb = 102
    incoming(6, "School news")
    brain.newsletter_rules.mailed([])
    assert sorted(box.moved) == [(str(i), "23" if junk else "Newsletters", "green") for i in (1, 2)]
    assert not box.sent
    brain.newsletter_history.forget()
    assert not brain.newsletter_rules.mail_since()


def test_stopping_before_the_next_page_cannot_offer_a_partial_scan(tmp_path, monkeypatch):
    brain, box = review(tmp_path, *mail())
    entered, release, done = threading.Event(), threading.Event(), threading.Event()

    def pages(since, most, go_on):
        yield mail()
        entered.set()
        release.wait(5)
        assert not go_on()
    box.newsletter_pages = pages
    brain.inbox.ready = lambda finish: (finish(), done.set())
    monkeypatch.setattr(unsubscribe_review, "QUICK", 0.02)
    assert "background" in lists.handle(brain, REQUEST)
    assert entered.wait(2)
    assert "Stopped" in lists.handle(brain, "stop the newsletter scan")
    release.set()
    assert done.wait(2) and not brain.actions.pending


def test_web_scrolls_past_150_without_opening_or_signing_in(tmp_path):
    brain, _ = review(tmp_path, *mail())
    web = WebMail(NS(chrome=True))
    rows = [dict(id=str(i), at=datetime.now().isoformat(), who="Cloud Weekly", address="no-reply@cloud.example.com",
                 unread=True, important=False, start="News", subject="Cloud weekly") for i in range(180)]
    pages = [rows[i:i+30] for i in range(0, len(rows), 30)]

    class Page:
        page = 0
        sent = True

        def eval(self, what):
            if what == DOWN:
                self.page = min(len(pages)-1, self.page + 1)
                return True
            assert what == STATE
            return {"rows": [] if self.sent else pages[self.page]}

    @contextmanager
    def visit(folder, ask):
        assert folder == "sent" and not ask
        yield Page()
    web._page = visit
    web._go = lambda page, folder: setattr(page, "sent", False)
    web._settled = lambda page, **kw: page.eval(STATE)
    brain.actions.outlook = outlook = OnTheWeb()
    outlook.mail = web
    assert "180 received" in lists.handle(brain, REQUEST)
    assert not brain.actions.pending and not hasattr(outlook, "unsubscribe_email")


def test_stop_mid_delivery_reports_what_left_and_never_starts_next(classic, monkeypatch):
    brain, box = classic
    for row in mail():
        box.add(1, row)
    for row in music():
        box.add(1, dict(row, at=row["at"] - timedelta(days=1)))  # guarantee that this one comes second
    began, release, done = threading.Event(), threading.Event(), threading.Event()
    reports = []

    def slow(url):
        began.set()
        release.wait(5)
        return True

    monkeypatch.setattr(headers, "post", slow)
    lists.handle(brain, REQUEST)
    monkeypatch.setattr(unsubscribe_review, "QUICK", 0.01)
    brain.inbox.ready = lambda finish: (reports.append(finish()), done.set())
    brain.actions.answer_pending("yes")
    assert began.wait(2)
    lists.handle(brain, "stop unsubscribing")
    release.set()
    assert done.wait(2)
    assert not box.sent and "request sent" in reports[0] and "stopped before" in reports[0]
    assert "Book Shop" not in hidden(reports[0])


def test_late_result_never_replaces_a_new_question(tmp_path, monkeypatch):
    brain, box = review(tmp_path, *music())
    ready, done = [], threading.Event()
    brain.inbox.ready = lambda finish: (ready.append(finish), done.set())
    monkeypatch.setattr(unsubscribe_review, "QUICK", 0)
    release = threading.Event()
    def pages(since, most, go_on):
        release.wait(5)
        yield music()
    box.newsletter_pages = pages
    lists.handle(brain, REQUEST)
    brain.actions._ask("Keep that?", lambda: "kept")
    release.set()
    assert done.wait(2) and "after the other question" in ready[0]()
    assert "kept" in brain.actions.answer_pending("yes")
    assert "Music Weekly" in lists.handle(brain, "review my newsletters")


def test_phone_and_standing_approval_never_work(classic):
    brain, box = classic
    for row in music():
        box.add(0, row)
    brain.actions.last_moment.source = "phone"
    assert "directly" in lists.handle(brain, REQUEST)
    brain.actions.last_moment.source = "voice"
    lists.handle(brain, REQUEST)
    brain.away_speaker = NS(computer=False)
    brain.actions.answer_pending("yes")
    assert not box.sent
    brain.away_speaker = None
    brain.always_allow = NS(standing_in=True)
    brain.actions.answer_pending("yes")
    assert not box.sent


def test_many_newsletters_remain_private_when_the_card_is_long(tmp_path):
    rows = [m for i in range(140) for m in mail(f"Shop {i}", f"shop{i}.example.com", one=False)]
    brain, box = review(tmp_path, *rows)
    done = threading.Event()
    replies = []
    brain.inbox.ready = lambda finish: (replies.append(finish()), done.set())
    said = lists.handle(brain, REQUEST)
    if "background" in said:
        assert done.wait(15)
        said, = replies
    card = brain.actions.display.card
    assert len(card["text"]) > 12000 and "Shop 139" in card["text"]
    assert "Shop" not in card["about"] and "Shop" not in hidden(said)


@pytest.mark.parametrize("only", ["ChatGPT", "Claude"])
def test_both_single_service_setups_review_locally(tmp_path, monkeypatch, only):
    brain, _ = together.everything(tmp_path, monkeypatch)
    brain.services.only = only
    brain.services.chatgpt = only == "ChatGPT"
    brain.services.claude = NS() if only == "Claude" else None
    brain.services.ask = lambda *a, **kw: pytest.fail("no model sees the email")
    box = brain.actions.outlook = Classic()
    for row in music():
        box.add(1, row)
    monkeypatch.setattr(headers, "public_address", lambda _: None)
    assert "green@reader" in brain.instant(REQUEST).text
    assert not box.sent
    assert "sent" in brain.instant("yes").text
    assert box.sent == [("green@reader.example.com", ADDRESS, "unsubscribe", "unsubscribe")]
    assert "green@reader" not in str(list(brain.history))


def test_unticked_uncertain_exit_needs_explicit_inclusion(classic):
    brain, box = classic
    for row in music():
        # A non-personal single brand name without list words or an automated sender pattern.
        row["sender"] = "Mistralia"
        row["headers"] = row["headers"].replace("Music Weekly", "Mistralia").replace("news@", "hello@")
        row["address"] = row["address"].replace("news@", "hello@")
        box.add(1, row)
    lists.handle(brain, REQUEST)
    assert "Not sure" in brain.actions.display.card["text"] and not brain.actions.pending
    lists.handle(brain, "tick newsletter 1")
    assert not box.sent and "☑" in brain.actions.display.card["text"]
    brain.actions.answer_pending("yes")
    assert len(box.sent) == 1
