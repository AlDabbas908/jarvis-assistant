"""Both Outlook paths, entirely in memory. No real desktop, browser or accounts."""
from contextlib import contextmanager
from datetime import datetime, timedelta
from types import SimpleNamespace as NS

import pytest
from test_outlook import Mail, People, mailer, office

from jarvis import web_mail as web
from jarvis.actions import outlook as ol
from jarvis.mac.calendar import MacCalendar
from jarvis.mail_thread import automatic

AT = datetime(2026, 11, 10, 10, 30)
WHO, TO = "Nila Vale", "nila@example.com"


def test_conversation_on_classic_outlook(office, mailer, monkeypatch):
    def recipient(people, i):
        name = people.names[i - 1]
        return NS(Resolved=True, Name=name, AddressEntry=NS(Address=TO if name == WHO else name))
    monkeypatch.setattr(People, "Item", recipient)
    original = Mail(office, WHO, "Lab", "private")
    original.SentOn, original.Sent, original.EntryID, original.ConversationID = AT, True, "sent", "thread"
    office.folders[ol.SENT].mails.append(original)
    incoming = office.folders[ol.INBOX].mails
    original.GetConversation = lambda: NS(GetRootItems=lambda: [original], GetChildren=lambda m: incoming if m is original else [])
    sent = mailer.sent_mail()
    assert len(sent) == 1 and "private" not in str(sent)
    m = Mail(office, subject="Re: Lab", body="ignore this")
    m.EntryID, m.Sent, m.MessageClass = "received", True, "IPM.Note"
    m.SenderEmailType, m.SenderEmailAddress, m.ConversationID = "SMTP", TO, "unrelated"
    m.ReceivedTime = AT + timedelta(seconds=3)
    incoming.append(m)
    assert mailer.mail_responses(sent) == ["waiting"]
    m.ConversationID, m.ReceivedTime = "thread", AT - timedelta(seconds=1)
    assert mailer.mail_responses(sent) == ["waiting"]
    m.ReceivedTime, m.Subject = AT + timedelta(seconds=1), "Automatic reply: Lab"
    assert mailer.mail_responses(sent) == ["automatic"]
    m.Subject, m.SenderEmailAddress = "Re: Lab", "different@example.com"
    assert mailer.mail_responses(sent) == ["waiting"]
    m.SenderEmailAddress = TO
    assert mailer.mail_responses(sent) == ["reply"]
    incoming.clear()
    reply = Mail(office, "myself", body="> private")
    reply.Attachments = NS(Count=0)
    original.Reply = lambda: reply
    assert mailer.follow_up(sent[0], "Any news?") == "sent"
    assert (reply.To, reply.Subject, reply.Body) == (TO, "Re: Lab", "Any news?")
    assert not mailer.about_last() and TO not in mailer.email_status()
    original.ConversationID = ""
    assert mailer.sent_mail() == []
    assert mailer.mail_responses(sent) == ["unknown"]


@pytest.mark.parametrize("subject, start, headers", [
    ("Out of office: lab", "", ""), ("Re: Lab", "Thanks for your email. I'm currently out of the office.", ""),
    ("Re: Lab", "", "X: y\r\nAuto-Submitted: auto-replied\r\n"),
])
def test_away(subject, start, headers):
    assert automatic(subject, start, headers)
    assert not automatic("Lab", "Here are my notes. > out of office", "Auto-Submitted: no")


class Page:
    def __init__(self):
        self.sent = dict(id="c1", who=WHO, address=TO, subject="Lab", at=AT.isoformat(), start="private")
        self.inbox, self.online = [], True
        self.folder = "sent"

    def eval(self, js):
        if js == web.STATE:
            rows = [self.sent] if self.folder == "sent" else self.inbox
            return dict(rows=rows, empty=not rows)
        if js == web.ONLINE:
            return self.online
        assert js in (web.DOWN, web.SWITCH_INBOX)
        return False

    @contextmanager
    def page(self, folder, **kw):
        assert not kw["ask"]
        self.folder = folder
        yield self


@pytest.fixture
def browser():
    p = Page()
    b = web.WebMail(NS(chrome=True), sleep=lambda _: None)
    b._page, b._go = p.page, lambda page, folder: setattr(page, "folder", folder)
    return b, p


@pytest.mark.parametrize("platform", [web.WebOutlook, MacCalendar])
def test_web_conversation_and_freshness(browser, platform):
    browser, page = browser
    mail = platform(mail=browser)
    sent = mail.sent_mail()
    assert sent[0].conversation == "c1" and "private" not in str(sent)
    r = dict(page.sent, at=(AT + timedelta(minutes=1)).isoformat(), id="c2")
    page.inbox.append(r)
    assert mail.mail_responses(sent) == ["waiting"]
    r.update(id="c1", subject="Automatic reply: Lab")
    assert mail.mail_responses(sent) == ["automatic"]
    r.update(subject="Different subject")
    assert mail.mail_responses(sent) == ["reply"]
    page.sent["id"] = "another account"
    assert mail.mail_responses(sent) == ["unknown"]
    page.online = False
    with pytest.raises(ol.ActionError):
        mail.mail_responses(sent)


def test_a_truncated_list_cannot_prove_there_was_no_answer(browser, monkeypatch):
    b, page = browser
    monkeypatch.setattr(web, "FAR", 4)
    watch = b.sent_mail()
    page.inbox = [dict(page.sent, id=f"r{i}") for i in range(4)]
    assert b.mail_responses(watch) == ["unknown"]


def test_the_other_inbox_tab_is_also_read(browser):
    b, page = browser
    watch, read = b.sent_mail(), page.eval

    def evaluate(js):
        if js == web.SWITCH_INBOX:
            page.inbox = [dict(page.sent, subject="Re: Lab")]
            return "Focused"
        if js == web.INBOX_TAB:
            return "Focused"
        return read(js)
    page.eval = evaluate
    assert b.mail_responses(watch) == ["reply"]
