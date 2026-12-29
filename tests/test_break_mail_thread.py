"""Adversarial Outlook conversations, using only the local COM and web stand-ins."""
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace as NS

import pytest
import test_web_mail
from test_web_mail import SITE, mail, needs_chrome
from test_mail_thread import AT, TO, WHO, browser
from test_outlook import Mail, People, mailer, office

from jarvis import web_mail as web
from jarvis.actions import outlook as ol
from jarvis.mail_thread import automatic


@pytest.fixture
def classic(office, mailer, monkeypatch):
    def recipient(people, i):
        name = people.names[i - 1]
        return NS(Resolved=True, Name=name, AddressEntry=NS(Address=TO if name == WHO else name))
    monkeypatch.setattr(People, "Item", recipient)
    original = Mail(office, WHO, "Lab", "Do not quote this")
    original.EntryID, original.ConversationID, original.Sent, original.SentOn = "sent", "thread", True, AT
    office.folders[ol.SENT].mails.append(original)
    items = [original]
    original.GetConversation = lambda: NS(GetRootItems=lambda: items, GetChildren=lambda m: [])
    outgoing = Mail(office, "elsewhere@example.com", "Re: Lab", "> original")
    outgoing.Attachments = NS(Count=0)
    outgoing.ConversationID = "thread"
    original.Reply = lambda: outgoing
    incoming = Mail(office, subject="Re: Lab", body="Yes, send it")
    incoming.EntryID, incoming.ConversationID, incoming.Sent = "reply", "thread", True
    incoming.SenderEmailType, incoming.SenderEmailAddress, incoming.SenderName = "SMTP", TO, WHO
    incoming.MessageClass, incoming.ReceivedTime = "IPM.Note", AT + timedelta(minutes=1)
    office.folders[ol.INBOX].Folders.Add("Filed").mails.append(incoming)
    return NS(box=mailer, original=original, incoming=incoming, items=items, reply=outgoing, sent=mailer.sent_mail())


def test_incomplete_or_forged_conversation_cannot_end_a_watch(classic):
    c = classic
    c.items[:] = [c.incoming]  # a matching ID on an orphan is not proof
    assert c.box.mail_responses(c.sent) == ["unknown"]
    c.items.append(c.original)
    assert c.box.mail_responses(c.sent) == ["reply"]  # already filed
    c.original.Sent = False  # an unsent item moved to Sent Items
    assert not c.box.sent_mail()
    assert c.box.mail_responses(c.sent) == ["unknown"]


@pytest.mark.parametrize("change", ["alias", "other parent"])
def test_conflicting_identity_is_neither_a_reply_nor_permission_to_chase(classic, change):
    c = classic
    c.items.append(c.incoming)
    if change == "alias":
        c.incoming.SenderEmailAddress = "second@example.com"
    else:
        c.original.PropertyAccessor = NS(GetProperty=lambda key: "<lab@example.com>")
        c.incoming.PropertyAccessor = NS(GetProperty=lambda key: "<other@example.com>" if "1042" in key else "")
    assert c.box.mail_responses(c.sent) == ["unknown"]


@pytest.mark.parametrize("change", ["reply", "who", "thread", "cc", "file", "text", "subject", "sent again", "none"])
def test_classic_checks_again_after_preparing_to_send(classic, change):
    c = classic
    prepare = c.box._prepare

    def race(mail):
        sending = prepare(mail)
        if change == "reply":
            c.items.append(c.incoming)
        elif change == "who":
            mail.names[:] = ["other@example.com"]
        elif change == "thread":
            mail.ConversationID = "another"
        elif change == "cc":
            mail.names.append("extra@example.com")
        elif change == "file":
            mail.Attachments.Count = 1
        elif change == "text":
            mail.Body += " Send the file."
        elif change == "subject":
            mail.Subject = "Something else"
        elif change == "sent again":
            c.incoming.Move(c.original.office.folders[ol.SENT])
            c.incoming.SentOn = AT + timedelta(hours=1)
            c.items.append(c.incoming)
        return sending

    c.box._prepare = race
    if change == "none":
        # Reply-To differs. Replace it, never reply-all.
        c.original.names.append("extra@example.com")
        assert c.box.follow_up(c.sent[0], "Any news?") == "sent"
        assert c.reply.names == [TO] and c.reply.Body == "Any news?"
    else:
        with pytest.raises(ol.NotSent):
            c.box.follow_up(c.sent[0], "Any news?")
        assert not c.reply.Sent


@pytest.mark.parametrize("change", ["thread", "recipient"])
def test_another_sent_item_with_the_same_subject_is_not_a_receipt(classic, change):
    c = classic
    other = Mail(c.original.office, TO if change == "thread" else "other@example.com", "Re: Lab")
    other.ConversationID = "unrelated" if change == "thread" else "thread"
    c.reply.Send = other.Send
    assert c.box.follow_up(c.sent[0], "Any news?") == "unknown"


def test_another_web_recipient_is_not_a_receipt(browser):
    b, page = browser
    sent, = b.sent_mail()
    page.sent.update(address="other@example.com", subject="Re: Lab", at=(AT + timedelta(hours=1)).isoformat())
    sending = ol.Sending(WHO, "Re: Lab", AT, follow_up=sent)
    assert b._look(page, sending) == "unknown"


@pytest.mark.parametrize("subject, start, headers, away", [
    ("Re: Lab", "Looks great!", "X-Autoreply: yes\r\n", True),
    ("Re: Lab", "OK", "Auto-Submitted: auto-generated; owner-email=x@example.com", True),
    ("رد تلقائي: المختبر", "", "", True),
    ("Réponse automatique : labo", "", "", True),
    ("Re: Out of office rota", "Done", "", False),
    ("Re: Lab", "I'm out of the office, but yes, I approve.", "Auto-Submitted: no", False),
    ("Re: Lab", "I'm on vacation but I can help.", "", False),
    ("Re: Lab", "Here you go.\n> I'm out of the office.", "", False),
])
def test_a_human_can_discuss_absence_and_a_robot_can_say_yes(subject, start, headers, away):
    assert automatic(subject, start, headers) is away


@pytest.mark.parametrize("gap", ["truncated", "ambiguous", "stale tab"])
def test_web_cannot_prove_silence_from_partial_evidence(browser, monkeypatch, gap):
    b, page = browser
    watch = b.sent_mail()
    page.inbox = [dict(page.sent, subject="Automatic reply: Lab")]
    if gap == "truncated":
        monkeypatch.setattr(web, "FAR", 4)
        page.inbox.extend(dict(page.sent, id=f"r{i}") for i in range(3))
    else:
        read = page.eval
        def evaluate(js):
            if js == web.SWITCH_INBOX:
                if gap == "ambiguous":
                    page.inbox = [dict(page.sent, subject="Automatic reply: Lab")]
                return "Other"
            if js == web.INBOX_TAB:
                return "Other"
            return read(js)
        if gap == "ambiguous":
            page.inbox = [dict(page.sent, address="second@example.com")]
        page.eval = evaluate
        b._settled = lambda page, *a, **kw: page.eval(web.STATE)  # timeout, old list may still be there
    try:
        status = b.mail_responses(watch)
    except ol.ActionError:
        status = ["unknown"]
    assert status == ["unknown"]


def test_web_lost_click_response_must_never_repeat_send(browser, monkeypatch):
    b, page = browser
    sent, = b.sent_mail()
    clicks = []
    read = page.eval

    def evaluate(js):
        if "^send" in js and js != web.WRITING:
            clicks.append(js)
            if len(clicks) == 1:
                raise web.PageError("connection lost after Send")
            return True
        if js == web.WRITING:
            return {"body": None}
        return read(js)

    page.eval = evaluate
    monkeypatch.setattr(b, "_write", lambda page, d: None)
    with pytest.raises((ol.ActionError, web.PageError, ConnectionError)) as error:
        b.follow_up(sent, "Any news?")
    assert not isinstance(error.value, ol.NotSent)
    assert len(clicks) == 1


@needs_chrome
@pytest.mark.parametrize("edit", [
    "body.innerText = 'Different words'",
    "document.querySelector('input[aria-label=Subject]').value = 'Another subject'",
    "const chip = document.querySelector('[contenteditable=false]'); chip.after(chip.cloneNode(true))",
    "document.querySelector('[contenteditable=false]').title = 'different@example.com'",
    "document.querySelector('[data-convid]').dataset.convid = 'wrong'",
    "body.insertAdjacentHTML('beforebegin', '<div role=option aria-label=Attachment>notes.txt</div>')",
])
def test_web_edits_after_verification(mail, monkeypatch, tmp_path, edit):
    site = SITE.read_text(encoding="utf-8").replace("Omar Khalil", WHO).replace("omar.k@school.edu", TO)
    path = tmp_path / "site.html"
    path.write_text(site, encoding="utf-8")
    monkeypatch.setattr(test_web_mail, "SITE", path)
    sent, = mail.sent_mail()
    write = mail._write

    def race(page, d):
        checked = write(page, d)
        page.eval("(() => { const body = document.querySelector('[role=textbox]'); " + edit + "; })()")
        return checked

    monkeypatch.setattr(mail, "_write", race)
    with pytest.raises(ol.NotSent):
        mail.follow_up(sent, "Any news?")
    assert not mail.sent


@pytest.mark.parametrize("address, status", [("alias@example.com", "unknown"), ("", "unknown"), (TO, "another")])
def test_web_reused_id_in_another_mailbox_cannot_retire_the_watch(browser, address, status):
    b, page = browser
    sent = b.sent_mail()
    page.sent.update(address=address, at=(AT + timedelta(minutes=1)).isoformat())
    assert b.mail_responses(sent) == [status]


def test_forged_watch_for_a_non_recipient_cannot_send(classic, browser):
    c = classic
    wrong = "not-in-lab@example.com"
    with pytest.raises(ol.ActionError):
        c.box.follow_up(replace(c.sent[0], address=wrong), "Any news?")
    assert not c.reply.Sent
    b, _ = browser
    with pytest.raises(ol.NotSent):
        b.follow_up(replace(b.sent_mail()[0], address=wrong), "Any news?")


@pytest.mark.parametrize("change", ["duplicate name", "reply-to", "added bcc", "hidden subject", "invisible address", "good"])
def test_web_reply_has_to_identify_one_recipient_and_the_read_subject(browser, change):
    b, page = browser
    other = "other@example.com"
    duplicate = dict(page.sent, id="other", address=other)
    state = {"body": None, "send": True, "people": [[TO, WHO]], "subject": "Re: Lab"}
    if change == "duplicate name":
        state["people"] = [[WHO]]
    if change == "reply-to":
        state["people"] = [[other, WHO]]
    if change == "added bcc":
        state["people"].append([other])
    if change == "hidden subject":
        state["subject"] = None
    if change == "invisible address":
        state["people"] = [["nil\ue000a@example.com", WHO]]

    def evaluate(js):
        if js == web.STATE:
            return dict(rows=[page.sent, duplicate])
        if js == web.REPLACE_BODY:
            return True
        assert js in (web.WRITING, web.FOLLOW_UP)
        return state

    page.eval = evaluate
    page.call = lambda cmd, text: state.update(body=text)
    b._open = lambda *args: page.sent
    b._press = lambda *args: True
    b._until = lambda f, t: f()
    draft = dict(people=[(TO, WHO)], subject="Re: Lab", body="Any news?", reply=page.sent, everyone=False, follow_up=True)
    if change == "good":
        assert b._write(page, draft)["body"] == draft["body"]
    else:
        with pytest.raises(ol.ActionError):
            b._write(page, draft)
